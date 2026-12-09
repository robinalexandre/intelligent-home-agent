"""The hub's own handoff key, so a note written in Lineup (or by the assistant) for one of the
user's computers runs there by itself (docs/hub.md, "Handoffs that run by themselves").

The handoff runner of claude-code-kit (``skills/handoff/handoff.sh``) runs a note on its own
only when a key that computer trusts signed it: ``ssh-keygen -Y sign``, namespace
``handoff``, over the note's canonical text. With ``HUB_SIGNING`` the hub signs the run notes
it writes the same way, as the signer ``lineup``: its private key stays in
``<HUB_DIR>/handoff-key`` (never in the notes repository), its public half is published next
to the computers' keys (``machines/lineup.pub``), and each computer trusts it once, from the
fingerprint the server prints (``handoff.sh trust lineup <fingerprint>``).

``canonical`` mirrors the runner's ``canonical``, ``field`` and ``signed_body`` line for line:
a difference there is a signature no computer accepts.

The hub only ever signs a note again when it signed the note as it is now (``signs``), and
only with a new line under its Replies: the runner counts those lines as attempts and runs
each attempt once, so a signature the hub makes never replays a run.

``python -m lineup_agent.hub_signing`` prints the key's fingerprint and the command
each computer runs once to trust it.
"""

from __future__ import annotations

import base64
import hashlib
import os
import re
import struct
import sys
from collections.abc import Awaitable, Callable
from datetime import datetime
from pathlib import Path
from typing import Any

try:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey,
        Ed25519PublicKey,
    )
    from cryptography.hazmat.primitives.serialization import (
        Encoding,
        NoEncryption,
        PrivateFormat,
        PublicFormat,
    )
except ImportError:  # the "hub" extra: only HUB_SIGNING needs it
    Ed25519PrivateKey = None  # type: ignore[assignment,misc]

from lineup_agent.i18n import strings
from lineup_agent.tools.assistant_notes import (
    RUN_SCOPES,
    NoteRefused,
    NotesRepo,
    has_front_matter,
    holds_secret,
    machines_folder,
    one_line,
    redact,
    with_field,
    with_reply,
    without_field,
)
from lineup_agent.tools.assistant_reminders import parse
from lineup_agent.tools.base import ToolError

SIGNER = "lineup"
NAMESPACE = "handoff"
KEY_FILE = "handoff-key"
TRUST_COMMAND = "bash ~/.claude/skills/handoff/handoff.sh trust {signer} {fingerprint}"
# What a signature covers, in the runner's order; ``pr`` only when the note names one.
SIGNED_KEYS = ("for", "from", "run", "scope", "repo", "branch", "title")
OPTIONAL_SIGNED_KEYS = ("pr",)
# The runner's reading of a note without scope.
DEFAULT_SCOPE = "edit"
# A run that came back on these takes a new scope, repo or branch; one under way or done does
# not.
RESCOPABLE = frozenset({"needs-you", "failed"})
# What a computer writes on a run; a note that runs anew carries none of them.
COMPUTER_FIELDS = ("status", "run_by", "started", "ended", "session")
# The fields a signed note must read the same on a computer and in the apps.
AMBIGUITY_KEYS = (*SIGNED_KEYS, *OPTIONAL_SIGNED_KEYS, "signed_by", "signature")
NOTE_REPO = re.compile(r"\A[\w.-]+/[\w.-]+\Z")
NOTE_BRANCH = re.compile(r"\A(?!-)(?!.*\.\.)[\w./+-]{1,200}\Z")
STAMP = "%Y-%m-%d %H:%M"
_MAGIC = b"SSHSIG"
_HASH = "sha512"
_KEY_TYPE = b"ssh-ed25519"
_RUN_REPORT = re.compile(r"^## Run on [^ ,]+, [0-9]{4}-")


def _string(data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + data


def _strings(blob: bytes) -> list[bytes]:
    out: list[bytes] = []
    while blob:
        (size,) = struct.unpack(">I", blob[:4])
        out.append(blob[4 : 4 + size])
        blob = blob[4 + size :]
    return out


def _lines(text: str) -> list[str]:
    """The file's lines as awk reads them, each without its ``\\r``."""
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return [line.removesuffix("\r") for line in lines]


def field(text: str, key: str) -> str:
    """The runner's ``field``: the first ``key:`` in the front matter, spaces trimmed."""
    lines = _lines(text)
    if not lines or lines[0] != "---":
        return ""
    for line in lines[1:]:
        if line == "---":
            return ""
        i = line.find(":")
        if i > 0 and line[:i] == key:
            return line[i + 1 :].strip(" ")
    return ""


def _body(text: str) -> list[str]:
    out: list[str] = []
    in_front = False
    for n, line in enumerate(_lines(text)):
        if n == 0 and line == "---":
            in_front = True
            continue
        if in_front and line == "---":
            in_front = False
            continue
        if not in_front:
            out.append(line)
    return out


def signed_body(text: str) -> list[str]:
    """The body without the runner's own reports, as the runner's ``signed_body``."""
    out: list[str] = []
    skip = False
    for line in _body(text):
        if _RUN_REPORT.match(line):
            skip = True
            continue
        if line == "## Replies":
            skip = False
        if not skip:
            out.append(line)
    return out


def canonical(text: str) -> bytes:
    """What a signature covers: the fields that say what runs where and how, then the signed
    body's non-blank lines."""
    out = [f"{key}: {field(text, key)}" for key in SIGNED_KEYS]
    out += [f"{key}: {value}" for key in OPTIONAL_SIGNED_KEYS if (value := field(text, key))]
    out.append("---")
    out += [line for line in signed_body(text) if line.strip(" \t")]
    return ("\n".join(out) + "\n").encode()


class HandoffKey:
    """An ed25519 key made the first time, kept in ``path`` (mode 600)."""

    def __init__(self, path: Path) -> None:
        if Ed25519PrivateKey is None:
            raise RuntimeError(
                "HUB_SIGNING needs the cryptography package: install the hub extra "
                '(pip install ".[hub]").'
            )
        self.path = path
        if path.exists():
            loaded = Ed25519PrivateKey.from_private_bytes(base64.b64decode(path.read_text()))
        else:
            loaded = Ed25519PrivateKey.generate()
            path.parent.mkdir(parents=True, exist_ok=True)
            raw = loaded.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
            try:
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError:
                # Made meanwhile by another process of the server: that one is the key.
                loaded = Ed25519PrivateKey.from_private_bytes(base64.b64decode(path.read_text()))
            else:
                with os.fdopen(fd, "w") as handle:
                    handle.write(base64.b64encode(raw).decode())
        self._key = loaded
        raw_public = loaded.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        self._blob = _string(_KEY_TYPE) + _string(raw_public)

    @property
    def public_line(self) -> str:
        """The key as an OpenSSH public key file holds it."""
        return f"ssh-ed25519 {base64.b64encode(self._blob).decode()} handoff {SIGNER}\n"

    @property
    def fingerprint(self) -> str:
        """As ``ssh-keygen -lf`` prints it, the one ``handoff.sh trust`` compares."""
        digest = base64.b64encode(hashlib.sha256(self._blob).digest()).decode().rstrip("=")
        return f"SHA256:{digest}"

    @property
    def trust_command(self) -> str:
        return TRUST_COMMAND.format(signer=SIGNER, fingerprint=self.fingerprint)

    def _signed_data(self, message: bytes) -> bytes:
        digest = hashlib.new(_HASH, message).digest()
        return (
            _MAGIC
            + _string(NAMESPACE.encode())
            + _string(b"")
            + _string(_HASH.encode())
            + _string(digest)
        )

    def sign(self, message: bytes) -> str:
        """An SSH signature of ``message``, its armor dropped and on one line, as the runner
        writes it into the note."""
        signature = self._key.sign(self._signed_data(message))
        blob = (
            _MAGIC
            + struct.pack(">I", 1)
            + _string(self._blob)
            + _string(NAMESPACE.encode())
            + _string(b"")
            + _string(_HASH.encode())
            + _string(_string(_KEY_TYPE) + _string(signature))
        )
        return base64.b64encode(blob).decode()

    def verifies(self, message: bytes, signature: str) -> bool:
        """Whether ``signature`` is this key's over ``message``."""
        return _verifies(self._blob, message, signature)

    def signs(self, text: str) -> bool:
        """Whether the note ``text`` carries this key's valid signature."""
        return field(text, "signed_by") == SIGNER and self.verifies(
            canonical(text), field(text, "signature")
        )


def _signed_data(message: bytes) -> bytes:
    digest = hashlib.new(_HASH, message).digest()
    return (
        _MAGIC
        + _string(NAMESPACE.encode())
        + _string(b"")
        + _string(_HASH.encode())
        + _string(digest)
    )


def _verifies(public_blob: bytes, message: bytes, signature: str) -> bool:
    """Whether ``signature`` (an SSH signature, armor dropped) is the ed25519 key
    ``public_blob``'s over ``message``, in the ``handoff`` namespace."""
    if Ed25519PrivateKey is None:
        return False
    try:
        blob = base64.b64decode(signature, validate=True)
    except ValueError:
        return False
    if not blob.startswith(_MAGIC) or len(blob) < len(_MAGIC) + 4:
        return False
    try:
        parts = _strings(blob[len(_MAGIC) + 4 :])
        public, namespace, _reserved, algorithm, wrapped = parts
        kind, raw = _strings(wrapped)
        key_kind, key_raw = _strings(public_blob)
    except (ValueError, struct.error):
        return False
    if public != public_blob or namespace != NAMESPACE.encode() or kind != _KEY_TYPE:
        return False
    if algorithm != _HASH.encode() or key_kind != _KEY_TYPE or len(key_raw) != 32:
        return False
    try:
        Ed25519PublicKey.from_public_bytes(key_raw).verify(raw, _signed_data(message))
    except (InvalidSignature, ValueError):
        return False
    return True


def public_blob(line: str) -> bytes | None:
    """The key of an OpenSSH public key line (``ssh-ed25519 <base64> <comment>``), None for
    anything else."""
    fields = line.strip().split()
    if len(fields) < 2 or fields[0] != _KEY_TYPE.decode():
        return None
    try:
        blob = base64.b64decode(fields[1], validate=True)
        kind, raw = _strings(blob)
    except (ValueError, struct.error):
        return None
    return blob if kind == _KEY_TYPE and len(raw) == 32 else None


def signed_by_key(text: str, line: str) -> bool:
    """Whether the note ``text`` carries a valid signature of the key in the public key
    ``line`` (a computer's ``machines/<name>.pub``), as ``handoff.sh sign`` makes it."""
    blob = public_blob(line)
    return blob is not None and _verifies(blob, canonical(text), field(text, "signature"))


_LOADED: dict[Path, HandoffKey] = {}


def load_key(hub_dir: str | Path) -> HandoffKey:
    """The hub's key in ``hub_dir``, made the first time: one instance for the Lineup routes
    and the assistant's ``create_handoff``, which both sign as ``lineup``."""
    path = (Path(hub_dir) / KEY_FILE).resolve()
    if path not in _LOADED:
        _LOADED[path] = HandoffKey(path)
    return _LOADED[path]


# --- Run notes ---------------------------------------------------------------------------


def public_path(handoffs_path: str) -> str:
    """Where the runner finds the hub's public key."""
    return f"{machines_folder(handoffs_path)}/{SIGNER}.pub"


class AmbiguousNote(NoteRefused):
    """The note's front matter could read one way to the runner and another to the hub and
    the apps: the hub never signs it."""


def ambiguity(text: str) -> str | None:
    """Why the runner (``field``) could read ``text``'s front matter otherwise than ``parse``
    and ``with_field`` do, which the apps and the hub go by; None when both read it the same."""
    lines = text.replace("\r\n", "\n").split("\n")
    if lines[0] != "---":
        return "its front matter does not open with a line of exactly ---"
    seen: set[str] = set()
    for line in lines[1:]:
        if line == "---":
            break
        if line.strip().startswith("---"):
            return "a line of its front matter starts with --- without being exactly ---"
        name, sep, _ = line.partition(":")
        if sep:
            if name.strip() in seen:
                return f"the field {name.strip()} appears more than once"
            seen.add(name.strip())
    else:
        return "its front matter never ends with a line of exactly ---"
    meta, _ = parse(text)
    for key in AMBIGUITY_KEYS:
        if field(text, key) != meta.get(key, ""):
            return f"its field {key} reads one way on a computer and another in the apps"
    return None


def signed_note(key: HandoffKey, note: str) -> str:
    """``note`` signed by the hub's key, as a computer signs one with ``handoff.sh sign``.
    A note the runner could read otherwise than the apps is refused (``AmbiguousNote``)."""
    note = without_field(without_field(note, "signed_by"), "signature")
    signature = key.sign(canonical(note))
    signed = with_field(with_field(note, "signed_by", SIGNER), "signature", signature)
    if (why := ambiguity(signed)) is not None:
        raise AmbiguousNote(
            f"The hub won't sign this handoff: {why}. Fix its front matter on a computer."
        )
    return signed


async def publish_key(repo: NotesRepo, key: HandoffKey, handoffs_path: str) -> None:
    """The public key where ``handoff.sh trust`` finds it, written when it is not already
    there. The copy there is only a claim: a computer trusts it with the fingerprint the
    server prints."""
    path = public_path(handoffs_path)
    found = await repo.read_if_any(path)
    if found is None or found[1] != key.public_line:
        await repo.put(path, key.public_line, "publish the hub's handoff key")


NoteSigner = Callable[[str], Awaitable[str]]
Reachable = Callable[[], Awaitable[list[dict[str, Any]]]]


async def reachable_repo(value: str, reachable: Reachable | None) -> str:
    """``value`` checked as ``owner/name`` (or ``none``) and, when the user's GitHub repos
    can be read, as one of them, spelled as GitHub does: a run only ever works there."""
    found = repo_value(value)
    if found == "none" or reachable is None:
        return found
    known = [r["repo"] for r in await reachable() if isinstance(r.get("repo"), str)]
    match = next((r for r in known if r.casefold() == found.casefold()), None)
    if match is None:
        raise ToolError(
            f"{found} is not one of the user's GitHub repositories"
            + (f" ({', '.join(known[:30])})." if known else ".")
        )
    return match


def note_signer(
    key: Callable[[], HandoffKey],
    repo: NotesRepo,
    handoffs_path: str,
    reachable: Reachable | None = None,
) -> NoteSigner:
    """What signs a note the assistant writes (``create_handoff`` with ``run_now``): the
    hub's key, its public half published first. Its ``repo`` and ``branch`` are checked
    first, the repo against the user's own (``reachable``) when they can be read."""

    async def sign(note: str) -> str:
        meta, _ = parse(note)
        branch_value(meta.get("branch"))
        checked = await reachable_repo(meta.get("repo") or "none", reachable)
        if checked != (meta.get("repo") or "none"):
            note = with_field(note, "repo", checked)
        loaded = key()
        await publish_key(repo, loaded, handoffs_path)
        return signed_note(loaded, note)

    return sign


class NotRescopable(ToolError):
    """The scope of this note can't change here; ``field`` names the argument at fault, None
    when it is the note itself."""

    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(message)
        self.field = field


class NotCopyable(NotRescopable):
    """This note can't be copied for another repo here."""


def scope_of(meta: dict[str, str]) -> str:
    """A note's scope as the runner reads it: a missing or unknown one is edit."""
    scope = (meta.get("scope") or "").strip()
    return scope if scope in (*RUN_SCOPES, "review") else DEFAULT_SCOPE


def checkout_of(meta: dict[str, str]) -> tuple[str, str]:
    """The note's ``repo`` and ``branch``, ``none`` when missing, as the runner reads them."""
    return (meta.get("repo") or "").strip() or "none", (meta.get("branch") or "").strip() or "none"


def repo_value(value: Any, field: str = "repo") -> str:
    """``owner/name``, or ``none`` for a note that works in an empty folder."""
    repo = value.strip() if isinstance(value, str) else ""
    if repo.casefold() == "none":
        return "none"
    if not NOTE_REPO.fullmatch(repo):
        raise NotRescopable('repo is GitHub\'s "owner/name", or "none".', field)
    return repo


def branch_value(value: Any, field: str = "branch") -> str:
    """A plain git branch name, or ``none`` (the repo's default branch)."""
    branch = value.strip() if isinstance(value, str) else ""
    if not branch or branch.casefold() == "none":
        return "none"
    if not NOTE_BRANCH.fullmatch(branch):
        raise NotRescopable("branch is a plain git branch name, or none.", field)
    return branch


def starts_over(before: str, after: str) -> bool:
    """Whether ``after`` works in another checkout than ``before``: the runner keeps a note's
    worktree and session by its id, so such a note runs under a new id."""
    return checkout_of(parse(before)[0]) != checkout_of(parse(after)[0])


def _rerun_line(old: dict[str, str], new: dict[str, str], language: str) -> str:
    s = strings(language)
    changed = [k for k in ("repo", "branch", "scope") if new[k] != old[k]]
    if changed == ["scope"]:
        return s.handoff_rescoped.format(old=old["scope"], new=new["scope"])
    parts = ", ".join(s.handoff_rerun_parts[k].format(new=new[k], old=old[k]) for k in changed)
    return s.handoff_rerun_signed.format(changes=parts)


def rescoped_note(
    key: HandoffKey,
    text: str,
    scope: str | None,
    stamp: datetime,
    author: str,
    words: str = "",
    *,
    repo: str | None = None,
    branch: str | None = None,
    language: str = "en",
) -> str:
    """A run note the hub signed that came back (needs-you or failed), signed again with
    ``scope``, ``repo`` and ``branch`` (each None to keep it) and queued: what the user's go
    on a run that asked for wider rights or another checkout writes, since a reply alone
    never changes them. A new ``repo`` without ``branch`` starts from its default branch.

    The change goes under the Replies as one line by ``author``, with ``words`` when given:
    the runner counts those lines as attempts, so the new line opens exactly one more run on
    the computer, which then stops again on its own status. A note in another checkout
    (``starts_over``) leaves the run fields the computer wrote behind, as it runs anew. A
    note the hub did not sign, or one changed since, is refused: the hub never vouches for
    text it did not check by widening what it may do."""
    meta, _ = parse(text)
    if not (meta and has_front_matter(text)) or not (meta.get("run") or "").strip():
        raise NotRescopable("This handoff does not run by itself: launch it first.")
    if (meta.get("status") or "").strip() not in RESCOPABLE:
        raise NotRescopable(
            "Only a run that came back asking or failed runs again with other settings: "
            "this one has not."
        )
    if not key.signs(text):
        raise NotRescopable(
            "This handoff was not signed by the hub, or changed since: change it on a computer "
            "(handoff.sh sign)."
        )
    old_repo, old_branch = checkout_of(meta)
    old = {"scope": scope_of(meta), "repo": old_repo, "branch": old_branch}
    new = dict(old)
    if scope is not None:
        if scope not in (*RUN_SCOPES, "review"):
            raise NotRescopable(f"scope is one of {', '.join((*RUN_SCOPES, 'review'))}.", "scope")
        new["scope"] = scope
    if repo is not None:
        new["repo"] = repo_value(repo)
        if new["repo"] != old["repo"]:
            new["branch"] = "none"
    if branch is not None:
        new["branch"] = branch_value(branch)
    if new == old:
        if scope is not None and repo is None and branch is None:
            raise NotRescopable(f"This handoff already runs with scope {scope}.", "scope")
        raise NotRescopable("This handoff already runs with these settings.", "repo")
    if new["scope"] == "review" and not (meta.get("pr") or "").strip():
        raise NotRescopable("scope review needs the note's pull request (pr).", "scope")
    said = one_line(redact(words))
    if holds_secret(said):
        raise NotRescopable("text still reads as holding a secret once masked.", "text")
    entry = f"- {stamp:{STAMP}} · {author}: {_rerun_line(old, new, language)}" + (
        f" {said}" if said else ""
    )
    note = with_reply(text, entry)
    for name in ("scope", "repo", "branch"):
        note = with_field(note, name, new[name])
    if (new["repo"], new["branch"]) != (old["repo"], old["branch"]):
        for name in COMPUTER_FIELDS:
            note = without_field(note, name)
    return signed_note(key, with_field(note, "status", "queued"))


def continued_note(text: str, new_id: str, stamp: datetime, author: str, language: str) -> str:
    """The note a run left once it goes on under ``new_id`` in another checkout: closed, with
    one line saying where it went."""
    line = strings(language).handoff_continued.format(id=new_id)
    entry = f"- {stamp:{STAMP}} · {author}: {line}"
    return with_field(with_reply(text, entry), "closed", f"{stamp:{STAMP}}")


def main() -> None:
    """Prints the hub's key fingerprint and the command each computer runs once to trust it,
    making the key when there is none yet."""
    from lineup_agent.config import get_settings

    settings = get_settings()
    if not settings.hub_signing:
        sys.exit("HUB_SIGNING is off: the hub signs no handoff (docs/hub.md).")
    key = load_key(settings.hub_path)
    print(f"Signer: {SIGNER}")
    print(f"Fingerprint: {key.fingerprint}")
    print(f"On each computer that runs the notes, once: {key.trust_command}")


if __name__ == "__main__":
    main()
