"""Pro or Perso (docs/hub-api.md §3): which space an item belongs to, the ``?space=`` scope
of the list routes, and the user's rule set they depend on (``GET``/``PUT /settings``, kept
in ``<HUB_DIR>/settings.json``).

The rule set is the user's own and starts empty, so everything is Perso until they say
otherwise: the kinds of items that are always Pro (``HUB_PRO_KINDS``), the reminder groups
that are Pro (``HUB_PRO_GROUPS``), and two topic lists for the notes of the knowledge base
(``HUB_KB_PRO_TOPICS``, ``HUB_KB_PERSO_TOPICS``). A note may always say otherwise with its
own ``space:`` key.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import re
import tempfile
import threading
from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import unquote, urlsplit

from fastapi import APIRouter, Depends, FastAPI, Request, Response

from lineup_agent.hub import (
    ROUTE,
    AppDevice,
    bad_request,
    folded,
    invalid,
    read_json,
    respond,
)
from lineup_agent.hub_store import iso

log = logging.getLogger(__name__)

Space = Literal["pro", "perso"]
Scope = Literal["all", "pro", "perso"]
SPACES: tuple[Space, ...] = ("pro", "perso")
SCOPES: tuple[Scope, ...] = ("all", "pro", "perso")

# Every kind of item the hub serves or will serve; the rule set may make any of them Pro.
KINDS = frozenset(
    {
        "reminder",
        "handoff",
        "task",
        "note",
        "pr",
        "review",
        "build",
        "issue",
        "session",
        "guide",
        "log",
        "meal",
        "followup",
        "chat",
    }
)
# The notes of the notes repository, whose front matter may carry ``space:``.
NOTE_KINDS = frozenset({"reminder", "handoff", "task"})
# A note of the knowledge base (API §14): its rule reads the knowledge base's node.
KB_NOTE = "note"
# The assistant's memory as notes (tools/memory_notes.py): kb names the root after its
# folder ("facts"), the hub serves it as "assistant".
ASSISTANT_ROOTS = frozenset({"assistant", "facts"})
# What a reminder carries when it is about work: the repository folder it was written in,
# the computer it waits for (HUB_PRO_REMINDER_FIELDS).
WORK_FIELDS = ("where", "machine")
_NAME_WORDS = re.compile(r"[a-z0-9]+")
# A run of characters a host name is made of, as found in a link or a remote.
_HOST_RUN = re.compile(r"[a-z0-9.-]+")
# The front matter keys that name a computer: where a note was written, who it is for,
# who runs it, a reminder's own machine.
MACHINE_KEYS = ("from", "for", "run_by", "machine")

SETTINGS_FILE = "settings.json"
GROUP_LIMIT = 80
MAX_GROUPS = 50
TOPIC_LIMIT = 60
MAX_TOPICS = 100
NAME_LIMIT = 200
MAX_NAMES = 50
# The confidential hosts, repositories and computers: what names one is Pro.
NAME_LISTS = ("pro_hosts", "pro_repos", "pro_machines")
LISTS = ("pro_groups", "pro_kinds", "kb_pro_topics", "kb_perso_topics", *NAME_LISTS)
TOPIC_LISTS = ("kb_pro_topics", "kb_perso_topics")


# --- The rule ----------------------------------------------------------------------------


def _present(value: Any) -> bool:
    """A field that says something: the note skills write ``none`` for an empty one."""
    return isinstance(value, str) and folded(value).lower() not in ("", "none")


def group_key(group: str) -> str:
    """How groups compare: case and spacing aside."""
    return folded(group).casefold()


def explicit_space(item: Mapping[str, Any]) -> Space | None:
    """The note's own ``space:``, when it names one of the two spaces."""
    value = item.get("space")
    if isinstance(value, str):
        value = value.strip().lower()
        if value in SPACES:
            return value  # type: ignore[return-value]
    return None


def _topic_matches(terms: Iterable[str], topics: set[str], name: str) -> int:
    """How many of ``terms`` the note carries: as one of its topics, as a word of its
    name, or, for a term of several words (``home-lab``), as a run of words of its name."""
    words = set(_NAME_WORDS.findall(name))
    dashed = f"-{'-'.join(_NAME_WORDS.findall(name))}-"
    count = 0
    for term in {t.strip().lower() for t in terms if t.strip()}:
        parts = _NAME_WORDS.findall(term)
        if (
            term in topics
            or (len(parts) == 1 and parts[0] in words)
            or (len(parts) > 1 and f"-{'-'.join(parts)}-" in dashed)
        ):
            count += 1
    return count


def note_space(
    node: Mapping[str, Any],
    pro_topics: Iterable[str],
    perso_topics: Iterable[str],
    pro_roots: Iterable[str] = (),
) -> Space:
    """A knowledge base note's space (API §3, §14), from the knowledge base's node. First
    match wins:

    1. its front matter's own ``space:``, which the knowledge base passes in ``extra``;
    2. a note under one of ``pro_roots`` (``HUB_KB_PRO_ROOTS``: the coding tool's memory of
       a repository or a folder, say) is Pro, whatever it says;
    3. its topics and the words of its name against the two topic lists: more Pro
       matches, or as many with at least one, is Pro; more Perso matches is Perso. A note
       of the assistant's memory (``ASSISTANT_ROOTS``) is matched by its topics only: every
       one is named ``assistant-…``, which says nothing about its subject;
    4. anything else is Perso.
    """
    extra = node.get("extra")
    if isinstance(extra, Mapping) and (space := explicit_space(extra)) is not None:
        return space
    if node.get("root") in set(pro_roots):
        return "pro"
    raw = node.get("topics")
    topics = (
        {t.strip().lower() for t in raw if isinstance(t, str)} if isinstance(raw, list) else set()
    )
    name = str(node.get("name") or node.get("id") or "").lower()
    if node.get("root") in ASSISTANT_ROOTS:
        name = ""
    pro = _topic_matches(pro_topics, topics, name)
    perso = _topic_matches(perso_topics, topics, name)
    return "pro" if pro and pro >= perso else "perso"


def host_key(host: str) -> str:
    """How confidential hosts compare: lower case, no scheme, port, path or ``www.``."""
    text = folded(host).lower()
    text = text.split("://", 1)[-1].split("/", 1)[0].rsplit("@", 1)[-1].split(":", 1)[0]
    return text.strip(".").removeprefix("www.")


def _path_key(host: str, path: str) -> str:
    """``owner/name`` (``project/name`` on Azure DevOps) of a repository's address."""
    clone = path.rstrip("/").endswith(".git")
    parts = [p.removesuffix(".git") for p in path.split("/") if p]
    if "_git" in parts:
        # Azure DevOps: …/<project>/_git/<name>/…
        at = parts.index("_git")
        return f"{parts[at - 1]}/{parts[at + 1]}" if 0 < at < len(parts) - 1 else ""
    if host.endswith("dev.azure.com") and parts[:1] == ["v3"]:
        # Its SSH remote: v3/<organization>/<project>/<name>.
        return "/".join(parts[2:4]) if len(parts) >= 4 else ""
    if "-" in parts:
        # GitLab: the project's path ends where "/-/" starts.
        parts = parts[: parts.index("-")]
        clone = True
    if len(parts) < 2:
        return ""
    # A clone address or a GitLab page is the project's whole path (subgroups first); any
    # other page starts with the owner and the name (GitHub, Gitea, Bitbucket).
    return "/".join(parts[-2:] if clone else parts[:2])


# A repository's address in a text: a link, an SSH remote (git@host:owner/name.git), or a
# host and its path written without a scheme (dev.azure.com/org/project/_git/name).
_CHARS = r"[^\s<>\"'()\[\]{}`]"
_ADDRESS = re.compile(
    rf"(?:https?|ssh|git)://{_CHARS}+"
    rf"|[\w.-]+@[\w.-]+:{_CHARS}+"
    rf"|(?<![\w@./-])[\w-]+(?:\.[\w-]+)+/{_CHARS}+"
)
# What ends a sentence after an address, never part of it.
_TRAILING = ".,;:!?*`"


def _address_key(address: str) -> str:
    """The repository key of one address, or "" when it holds none or cannot be read."""
    address = address.rstrip(_TRAILING)
    try:
        if "://" in address:
            parts = urlsplit(address)
            return _path_key((parts.hostname or "").lower(), unquote(parts.path))
        user_host, at, path = address.partition(":")
        if at and "@" in user_host:
            return _path_key(user_host.rpartition("@")[2].lower(), path)
        host, _, path = address.partition("/")
        return _path_key(host.lower(), path)
    except ValueError:
        return ""


def _legacy_key(text: str) -> str:
    """A name whose layout no forge rule reads (``_git/app``): its last two parts, as the
    first rule set kept it, so a stored name never stops matching."""
    parts = [p for p in text.strip("/").split("/") if p]
    return "/".join(parts[-2:]) if parts else text


def repo_key(repo: str, *, warn: bool = False) -> str:
    """How confidential repositories compare: ``owner/name`` in lower case
    (``project/name`` on Azure DevOps), read from a repository's address the way the forge
    lays it out, or from a name typed as ``owner/name`` (``group/subgroup/name`` and
    ``organization/project/name`` keep their last two parts). A name given is never lost:
    one no rule reads keeps its last two parts (``warn`` logs it)."""
    text = folded(repo).lower().strip()
    if not text:
        return ""
    if _ADDRESS.fullmatch(text):
        key = _address_key(text)
    else:
        plain = text.strip("/").removesuffix(".git")
        key = _path_key("", f"{plain}.git") if "/" in plain else plain
    if key:
        return key
    kept = _legacy_key(text)
    if warn:
        log.warning(
            "Confidential repository %r has no layout the hub reads: kept as %r", repo, kept
        )
    return kept


def text_leaves(value: Any) -> list[str]:
    """Every string inside ``value`` (a mapping, a list, nested), in order."""
    if isinstance(value, str):
        return [value] if value else []
    if isinstance(value, Mapping):
        return [leaf for item in value.values() for leaf in text_leaves(item)]
    if isinstance(value, list | tuple):
        return [leaf for item in value for leaf in text_leaves(item)]
    return []


def _strings(item: Mapping[str, Any]) -> list[str]:
    return text_leaves(item)


def _names_host(text: str, hosts: set[str]) -> bool:
    """A host of ``hosts``, or one of its subdomains, anywhere in the text: in a link, an
    SSH remote (``git@ssh.example.com:org/repo``) or a bare mention."""
    for run in _HOST_RUN.findall(text.lower()):
        name = run.strip("._-").removeprefix("www.")
        if any(name == host or name.endswith(f".{host}") for host in hosts):
            return True
    return False


def _names_repo(text: str, repos: set[str]) -> bool:
    """A repository of ``repos`` in the text: an address of it, parsed as its forge lays it
    out, or its ``owner/name`` written as a whole name."""
    lowered = folded(text).lower()
    if any(_address_key(address) in repos for address in _ADDRESS.findall(lowered)):
        return True
    for repo in repos:
        needles = [repo]
        owner, slash, name = repo.partition("/")
        if slash and "/" not in name and owner != "_git":
            # An Azure DevOps project/name also shows as project/_git/name.
            needles.append(f"{owner}/_git/{name}")
        if any(_names_whole(lowered, needle) for needle in needles):
            return True
    return False


def _names_whole(text: str, needle: str) -> bool:
    """``needle`` in the text as a whole name: no name character right before or after."""
    start = text.find(needle)
    while start >= 0:
        before = text[start - 1] if start else " "
        end = start + len(needle)
        after = text[end] if end < len(text) else " "
        if not (before.isalnum() or before in "-_.") and not (after.isalnum() or after in "-_"):
            return True
        start = text.find(needle, start + 1)
    return False


def confidential(
    item: Mapping[str, Any],
    pro_hosts: Iterable[str] = (),
    pro_repos: Iterable[str] = (),
    pro_machines: Iterable[str] = (),
) -> bool:
    """Whether the item names one of the user's confidential hosts (a link or a remote on
    it), repositories (``owner/name``) or computers (the machine a note is from, is for or
    runs on). Every text of the item is read, its ``body`` too when the caller adds it."""
    hosts = {host_key(h) for h in pro_hosts} - {""}
    repos = {repo_key(r) for r in pro_repos} - {""}
    machines = {m.strip().lower() for m in pro_machines} - {""}
    if not (hosts or repos or machines):
        return False
    texts = _strings(item)
    if hosts and any(_names_host(text, hosts) for text in texts):
        return True
    if repos and any(_names_repo(text, repos) for text in texts):
        return True
    return any(str(item.get(key) or "").strip().lower() in machines for key in MACHINE_KEYS)


def space_of(
    kind: str,
    item: Mapping[str, Any],
    pro_groups: Iterable[str] = (),
    *,
    pro_kinds: Iterable[str] = (),
    pro_topics: Iterable[str] = (),
    perso_topics: Iterable[str] = (),
    pro_roots: Iterable[str] = (),
    work_fields: bool = False,
    pro_hosts: Iterable[str] = (),
    pro_repos: Iterable[str] = (),
    pro_machines: Iterable[str] = (),
) -> Space:
    """The space of an item of ``kind``. First match wins (API §3):

    1. a note's own ``space: pro`` or ``space: perso``;
    2. a kind the user made Pro (``pro_kinds``);
    3. a reminder in one of the Pro groups, or, with ``work_fields``
       (``HUB_PRO_REMINDER_FIELDS``), one that names the repository folder it was written in
       or the computer it waits for (``where``, ``machine``);
    4. an item that names a confidential host, repository or computer (``confidential``);
    5. anything else is Perso.

    A note of the knowledge base (``note``) has its own rule, ``note_space``, with the two
    topic lists and ``pro_roots``.

    ``item`` is the note's front matter or the stored record, never an item already
    served: its computed ``space`` would read as the note's own key and pin it, so a later
    change of the rule set would no longer move it.
    """
    if kind not in KINDS:
        raise ValueError(f"No space rule for {kind!r} items.")
    lists = (pro_groups, pro_kinds, pro_topics, perso_topics, pro_roots)
    if any(isinstance(named, str) for named in (*lists, pro_hosts, pro_repos, pro_machines)):
        raise TypeError("The rule set's lists are collections of names, not one string.")
    if kind in NOTE_KINDS and (space := explicit_space(item)) is not None:
        return space
    if kind == KB_NOTE:
        if kind in set(pro_kinds) and explicit_space(item.get("extra") or {}) is None:
            return "pro"
        return note_space(item, pro_topics, perso_topics, pro_roots)
    if kind in set(pro_kinds):
        return "pro"
    if kind == "reminder":
        if work_fields and any(_present(item.get(key)) for key in WORK_FIELDS):
            return "pro"
        group = item.get("group")
        if _present(group) and group_key(group) in {group_key(g) for g in pro_groups}:
            return "pro"
    if confidential(item, pro_hosts, pro_repos, pro_machines):
        return "pro"
    return "perso"


def in_scope(space: Space, scope: Scope) -> bool:
    return scope == "all" or space == scope


# --- Request helpers ---------------------------------------------------------------------


def space_scope(request: Request) -> Scope:
    """The ``?space=`` of a list route; ``all`` when absent (API §3)."""
    value = request.query_params.get("space")
    if value is None or value == "":
        return "all"
    if value not in SCOPES:
        raise bad_request(f"space must be one of: {', '.join(SCOPES)}.")
    return value  # type: ignore[return-value]


SpaceScope = Annotated[Scope, Depends(space_scope)]


def space_field(body: Mapping[str, Any]) -> Space | None:
    """The ``space`` a note write asks for; None when it leaves it out."""
    value = body.get("space")
    if value is None:
        return None
    if value not in SPACES:
        raise invalid("space", f"space must be one of: {', '.join(SPACES)}.")
    return value


def pro_groups_field(body: Mapping[str, Any]) -> list[str] | None:
    """The ``pro_groups`` of a settings write: folded, each one once (the first spelling
    kept), in the order sent; None when the write leaves it out."""
    if "pro_groups" not in body:
        return None
    values = body["pro_groups"]
    if not isinstance(values, list):
        raise invalid("pro_groups", "pro_groups must be a list of group names.")
    groups: dict[str, str] = {}
    for value in values:
        if not isinstance(value, str):
            raise invalid("pro_groups", "Each Pro group must be a string.")
        name = folded(value)
        if not name:
            raise invalid("pro_groups", "A Pro group may not be blank.")
        if len(name) > GROUP_LIMIT:
            raise invalid("pro_groups", f"A Pro group has at most {GROUP_LIMIT} characters.")
        groups.setdefault(group_key(name), name)
    if len(groups) > MAX_GROUPS:
        raise invalid("pro_groups", f"At most {MAX_GROUPS} Pro groups.")
    return list(groups.values())


def pro_kinds_field(body: Mapping[str, Any]) -> list[str] | None:
    """The ``pro_kinds`` of a settings write, each once, in the order sent; None when the
    write leaves it out."""
    if "pro_kinds" not in body:
        return None
    values = body["pro_kinds"]
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        raise invalid("pro_kinds", "pro_kinds must be a list of item kinds.")
    unknown = [v for v in values if v not in KINDS]
    if unknown:
        raise invalid(
            "pro_kinds", f"Unknown kind {unknown[0]!r}: one of {', '.join(sorted(KINDS))}."
        )
    return list(dict.fromkeys(values))


def topics_field(body: Mapping[str, Any], key: str) -> list[str] | None:
    """One of the two topic lists of a settings write, lower-cased, each topic once, in the
    order sent; None when the write leaves it out."""
    if key not in body:
        return None
    values = body[key]
    if not isinstance(values, list):
        raise invalid(key, f"{key} must be a list of topics.")
    topics: list[str] = []
    for value in values:
        if not isinstance(value, str):
            raise invalid(key, "Each topic must be a string.")
        topic = folded(value).lower()
        if not topic:
            raise invalid(key, "A topic may not be blank.")
        if len(topic) > TOPIC_LIMIT:
            raise invalid(key, f"A topic has at most {TOPIC_LIMIT} characters.")
        if topic not in topics:
            topics.append(topic)
    if len(topics) > MAX_TOPICS:
        raise invalid(key, f"At most {MAX_TOPICS} topics.")
    return topics


_NAME_KEYS: dict[str, Callable[[str], str]] = {
    "pro_hosts": host_key,
    "pro_repos": lambda name: repo_key(name, warn=True),
    "pro_machines": lambda name: folded(name).lower(),
}


def names_field(body: Mapping[str, Any], key: str) -> list[str] | None:
    """One of ``NAME_LISTS`` in a settings write, each name in its compared form, once, in
    the order sent; None when the write leaves it out."""
    if key not in body:
        return None
    values = body[key]
    if not isinstance(values, list):
        raise invalid(key, f"{key} must be a list of names.")
    names: list[str] = []
    for value in values:
        if not isinstance(value, str):
            raise invalid(key, "Each name must be a string.")
        if len(value) > NAME_LIMIT:
            raise invalid(key, f"A name has at most {NAME_LIMIT} characters.")
        name = _NAME_KEYS[key](value)
        if not name:
            raise invalid(key, "A name may not be blank.")
        if name not in names:
            names.append(name)
    if len(names) > MAX_NAMES:
        raise invalid(key, f"At most {MAX_NAMES} names.")
    return names


# --- The rule set ------------------------------------------------------------------------


def _seeded_groups(seed: Iterable[str]) -> list[str]:
    """``HUB_PRO_GROUPS`` as a list of groups; what a write would refuse is left out."""
    groups: dict[str, str] = {}
    for value in seed:
        name = folded(value)
        if name and len(name) <= GROUP_LIMIT:
            groups.setdefault(group_key(name), name)
    return list(groups.values())[:MAX_GROUPS]


def _seeded_kinds(seed: Iterable[str]) -> list[str]:
    kinds = [k.strip().lower() for k in seed]
    unknown = [k for k in kinds if k and k not in KINDS]
    if unknown:
        log.warning("HUB_PRO_KINDS names unknown kinds, left out: %s", ", ".join(unknown))
    return list(dict.fromkeys(k for k in kinds if k in KINDS))


def _seeded_topics(seed: Iterable[str]) -> list[str]:
    """``HUB_KB_PRO_TOPICS`` or ``HUB_KB_PERSO_TOPICS`` as a list; what a write would refuse
    is left out."""
    topics: list[str] = []
    for value in seed:
        topic = folded(value).lower()
        if topic and len(topic) <= TOPIC_LIMIT and topic not in topics:
            topics.append(topic)
    return topics[:MAX_TOPICS]


def _seeded_names(key: str) -> Callable[[Iterable[str]], list[str]]:
    """``HUB_PRO_HOSTS``, ``HUB_PRO_REPOS`` or ``HUB_PRO_MACHINES`` as a list; what a write
    would refuse is left out."""

    def seeded(seed: Iterable[str]) -> list[str]:
        names: list[str] = []
        for value in seed:
            name = _NAME_KEYS[key](value) if len(value) <= NAME_LIMIT else ""
            if name and name not in names:
                names.append(name)
        return names[:MAX_NAMES]

    return seeded


_SEEDERS: dict[str, Callable[[Iterable[str]], list[str]]] = {
    "pro_groups": _seeded_groups,
    "pro_kinds": _seeded_kinds,
    "kb_pro_topics": _seeded_topics,
    "kb_perso_topics": _seeded_topics,
    **{key: _seeded_names(key) for key in NAME_LISTS},
}


def _sync_directory(path: Path) -> None:
    """Makes a rename in ``path`` survive a power loss, where the system allows it (Windows
    cannot open a directory)."""
    if not hasattr(os, "O_DIRECTORY"):
        return
    with contextlib.suppress(OSError):
        handle = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(handle)
        finally:
            os.close(handle)


class SpaceSettings:
    """The user's rule set, shared by every device. Each list is its setting
    (``HUB_PRO_GROUPS``...) until the app changes it; from then on it lives in
    ``settings.json``, written atomically and flushed to disk. A file that cannot be parsed
    is kept aside as ``settings.json.broken`` by the next write rather than erased."""

    def __init__(
        self,
        path: Path,
        timezone: str,
        *,
        pro_groups: Iterable[str] = (),
        pro_kinds: Iterable[str] = (),
        kb_pro_topics: Iterable[str] = (),
        kb_perso_topics: Iterable[str] = (),
        kb_pro_roots: Iterable[str] = (),
        reminder_work_fields: bool = False,
        pro_hosts: Iterable[str] = (),
        pro_repos: Iterable[str] = (),
        pro_machines: Iterable[str] = (),
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self.path = path
        # Two rules of the server's settings only, never written by the app.
        self.kb_pro_roots = list(dict.fromkeys(r.strip() for r in kb_pro_roots if r.strip()))
        self.reminder_work_fields = reminder_work_fields
        self.broken_path = path.with_name(f"{path.name}.broken")
        self.timezone = timezone
        self.now = now or (lambda: datetime.now(UTC))
        self._lock = threading.Lock()
        self._broken = False
        seeds = {
            "pro_groups": pro_groups,
            "pro_kinds": pro_kinds,
            "kb_pro_topics": kb_pro_topics,
            "kb_perso_topics": kb_perso_topics,
            "pro_hosts": pro_hosts,
            "pro_repos": pro_repos,
            "pro_machines": pro_machines,
        }
        self._lists = {key: _SEEDERS[key](seeds[key]) for key in LISTS}
        # The lists the app wrote: they stay as written whatever the settings say.
        self._set: set[str] = set()
        self._load()

    def _load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except OSError as exc:
            log.warning("Hub settings %s unreadable (%s): using the settings", self.path, exc)
            return
        except ValueError as exc:
            self._broken = True
            log.warning("Hub settings %s unreadable (%s): using the settings", self.path, exc)
            return
        if not isinstance(data, dict):
            self._broken = True
            log.warning("Hub settings %s holds no object: using the settings", self.path)
            return
        for key in LISTS:
            if key not in data:
                continue
            value = data[key]
            if isinstance(value, list) and all(isinstance(v, str) for v in value):
                self._lists[key] = _SEEDERS[key](value)
                self._set.add(key)
            else:
                self._broken = True
                log.warning("Hub settings %s: %s unreadable, using the setting", self.path, key)

    def list(self, key: str) -> list[str]:
        with self._lock:
            return list(self._lists[key])

    def pro_groups(self) -> list[str]:
        return self.list("pro_groups")

    def pro_kinds(self) -> list[str]:
        return self.list("pro_kinds")

    def kb_topics(self) -> tuple[list[str], list[str]]:
        """The Pro and the Perso topic lists of the knowledge base's space rule."""
        with self._lock:
            return list(self._lists["kb_pro_topics"]), list(self._lists["kb_perso_topics"])

    def confidential(self) -> dict[str, list[str]]:
        """The confidential hosts, repositories and computers, as ``space_of`` takes them."""
        with self._lock:
            return {key: list(self._lists[key]) for key in NAME_LISTS}

    def rules(self) -> dict[str, Any]:
        """The keyword arguments of ``space_of`` but ``pro_groups``."""
        pro, perso = self.kb_topics()
        return {
            "pro_kinds": self.pro_kinds(),
            "pro_topics": pro,
            "perso_topics": perso,
            "pro_roots": list(self.kb_pro_roots),
            "work_fields": self.reminder_work_fields,
            **self.confidential(),
        }

    def space(self, kind: str, item: Mapping[str, Any]) -> Space:
        return space_of(kind, item, self.pro_groups(), **self.rules())

    def rev(self) -> str:
        """A short hash of the rule set: what an ETag carries for a list whose items move
        between the spaces when it changes."""
        with self._lock:
            lists: list[Any] = [self._lists[key] for key in LISTS]
        lists += [self.kb_pro_roots, self.reminder_work_fields]
        digest = hashlib.sha256(json.dumps(lists, ensure_ascii=False).encode())
        return digest.hexdigest()[:8]

    def update(self, changes: Mapping[str, list[str]], by: str) -> None:
        """Replaces the lists ``changes`` names; the others stay."""
        with self._lock:
            lists = {**self._lists, **{k: list(v) for k, v in changes.items()}}
            written = self._set | set(changes)
            content: dict[str, Any] = {key: lists[key] for key in LISTS if key in written}
            content.update({"updated_at": iso(self.now()), "updated_by": by})
            self.path.parent.mkdir(parents=True, exist_ok=True)
            handle, temporary = tempfile.mkstemp(dir=self.path.parent, prefix=".settings-")
            try:
                with os.fdopen(handle, "w", encoding="utf-8") as file:
                    json.dump(content, file, ensure_ascii=False, indent=2)
                    file.write("\n")
                    file.flush()
                    os.fsync(file.fileno())
                if self._broken:
                    with contextlib.suppress(FileNotFoundError):
                        os.replace(self.path, self.broken_path)
                    self._broken = False
                os.replace(temporary, self.path)
            except BaseException:
                Path(temporary).unlink(missing_ok=True)
                raise
            _sync_directory(self.path.parent)
            self._lists, self._set = lists, written

    def as_json(self) -> dict[str, Any]:
        with self._lock:
            lists = {key: list(self._lists[key]) for key in LISTS}
        return {**lists, "timezone": self.timezone}


def space_settings(request: Request) -> SpaceSettings:
    return request.app.state.hub_space


def open_space_settings(app: FastAPI, hub_dir: str, timezone: str, **rules: Any) -> None:
    app.state.hub_space = SpaceSettings(Path(hub_dir) / SETTINGS_FILE, timezone, **rules)


# --- Routes ------------------------------------------------------------------------------

router = APIRouter(prefix=ROUTE, include_in_schema=False)


@router.get("/settings")
async def read_settings(request: Request, me: AppDevice) -> Response:
    return respond(request, space_settings(request).as_json())


@router.put("/settings")
async def write_settings(request: Request, me: AppDevice) -> Response:
    """Replaces the lists a body sends and keeps the others. ``timezone`` is the server's
    own (``TIMEZONE``): a body may send it back as it was read, never change it."""
    settings = space_settings(request)
    body = await read_json(request)
    changes: dict[str, list[str]] = {}
    if (groups := pro_groups_field(body)) is not None:
        changes["pro_groups"] = groups
    if (kinds := pro_kinds_field(body)) is not None:
        changes["pro_kinds"] = kinds
    for key in TOPIC_LISTS:
        if (topics := topics_field(body, key)) is not None:
            changes[key] = topics
    for key in NAME_LISTS:
        if (names := names_field(body, key)) is not None:
            changes[key] = names
    if "timezone" in body and body["timezone"] != settings.timezone:
        raise invalid("timezone", "The time zone is the server's TIMEZONE setting.")
    before = settings.as_json()
    settings.update(changes, me.id)
    moved = [key for key in LISTS if settings.list(key) != before[key]]
    if moved:
        log.info("Hub rule set changed by %s: %s", me.id, ", ".join(moved))
    return respond(request, settings.as_json())
