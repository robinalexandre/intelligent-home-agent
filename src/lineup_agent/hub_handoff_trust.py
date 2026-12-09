"""Asking a computer to run by itself what the hub signs (docs/hub.md, "Handoffs that run by
themselves"; hub-api.md §6.2): from the app, the user can only ask. Only that computer says
yes, there.

A computer runs a signed note by itself only once it trusts the signer, with
``handoff.sh trust`` on that computer: a pin kept in a file the sync never carries, which
neither the phone nor the server can write. So the app's request is a plain handoff note for
that computer (``kind: trust-request``, never a ``run``), which its handoff skill lists at
the next session, with the one line to run there:

    handoff.sh trust lineup <fingerprint> && handoff.sh sign <id> && handoff.sh done <id>

``sign`` signs the request with the computer's own key, which never leaves it: the hub reads
"approved" only from that signature, checked against the key the computer published
(``machines/<computer>.pub``), over a body that names the hub's fingerprint. Nothing the app
or the hub writes can make one, and the status is only what the app shows: the trust itself
lives on the computer, which the hub never reaches.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from fastapi import APIRouter, Request, Response

from lineup_agent.hub import ROUTE, AppDevice, HubError, idempotent, not_found, read_json, respond
from lineup_agent.hub_cache import cache_of
from lineup_agent.hub_notes import (
    DONE,
    TRUST_REQUEST,
    _checked_id,
    _machine_field,
    _now,
    _publish_key,
    _written,
    handoff_key,
    handoff_note,
    taken_in,
    who,
    write_note,
)
from lineup_agent.hub_signing import SIGNER, field, signed_body, signed_by_key
from lineup_agent.tools.assistant_notes import machines_folder, with_field
from lineup_agent.tools.assistant_reminders import parse
from lineup_agent.tools.base import ToolError

log = logging.getLogger(__name__)

router = APIRouter(prefix=ROUTE, include_in_schema=False)

KIND = TRUST_REQUEST
RUNNER = "bash ~/.claude/skills/handoff/handoff.sh"
_FINGERPRINT = re.compile(r"\AFingerprint: (SHA256:[A-Za-z0-9+/]{43})\Z")
STAMP = "%Y-%m-%d %H:%M"


def approve_command(fingerprint: str, note_id: str) -> str:
    """The one line the computer runs to say yes: trust the hub's key, sign the request with
    its own key, close it. Written into the note only: the API never serves a command, so a
    server can't hand the apps a line to paste; they build theirs from the id and the
    fingerprint, checked, with this same template."""
    return (
        f"{RUNNER} trust {SIGNER} '{fingerprint}' && {RUNNER} sign '{note_id}' && "
        f"{RUNNER} done '{note_id}'"
    )


def refuse_command(note_id: str) -> str:
    return f"{RUNNER} cancel '{note_id}'"


def request_note(computer: str, fingerprint: str, author: str, now: Any, note_id: str) -> str:
    """The request as a plain handoff for ``computer``: never a ``run``, so nothing runs it."""
    title = f"{computer}: allow Lineup handoffs to self-run?"
    sections = {
        "Goal": (
            f"Lineup asks this computer ({computer}) to run by itself the handoffs its hub "
            f"signs as `{SIGNER}`. Only this computer can allow it: nothing changes until you "
            "run the line below here. The app and the server cannot."
        ),
        "Next steps": (
            "To allow it, run once on this computer:\n\n"
            f"    {approve_command(fingerprint, note_id)}\n\n"
            "To refuse:\n\n"
            f"    {refuse_command(note_id)}\n\n"
            "To take it back later, remove the `lineup` line of "
            "`~/.claude/handoff-runs/trusted` on this computer.\n\n"
            f"Signer: {SIGNER}\n"
            f"Fingerprint: {fingerprint}"
        ),
    }
    note = handoff_note(title, sections, now, author=author)
    return with_field(with_field(note, "for", computer), "kind", KIND)


def _fingerprint(text: str) -> str | None:
    """The fingerprint the request names, read from its body: what a computer's signature
    covers (the front matter's other fields are not signed)."""
    for line in signed_body(text):
        if found := _FINGERPRINT.match(line.strip()):
            return found.group(1)
    return None


def status_of(text: str, done: bool, fingerprint: str, public_line: str | None) -> str:
    """What became of a request: ``approved`` only with the computer's own valid signature
    over a body naming the hub's current key; ``outdated`` for an older key; ``refused``,
    ``withdrawn`` or ``waiting`` otherwise."""
    computer = field(text, "for")
    named = _fingerprint(text)
    signed = (
        field(text, "signed_by") == computer
        and computer != SIGNER
        and public_line is not None
        and signed_by_key(text, public_line)
    )
    if named != fingerprint:
        return "outdated" if signed or not done else "refused"
    if signed:
        return "approved"
    if not done:
        return "waiting"
    meta, _ = parse(text)
    return "withdrawn" if meta.get("withdrawn_by") else "refused"


def _requests(request: Request) -> list[tuple[str, str, bool]]:
    """Every request note, open and done: ``(id, text, done)``."""
    cache = cache_of(request)
    found = []
    for folder, done in ((cache.handoffs, False), (f"{cache.handoffs}/{DONE}", True)):
        for cached in cache.folder(folder):
            if cached.text is None:
                continue
            meta, _ = parse(cached.text)
            if meta.get("kind") == KIND and meta.get("for"):
                found.append(
                    (cached.path.rpartition("/")[2].removesuffix(".md"), cached.text, done)
                )
    return found


async def _public_keys(request: Request) -> dict[str, str | None]:
    """The computers that published a key, by name, with it (``machines/<name>.pub``)."""
    cache = cache_of(request)
    folder = machines_folder(cache.handoffs)
    try:
        listed = await cache.writer.list_paths(folder, ".pub", recursive=False)
    except ToolError as exc:
        raise HubError(502, "upstream", str(exc)) from exc
    names = {
        path.rpartition("/")[2].removesuffix(".pub"): path
        for path in listed
        if path.rpartition("/")[2].removesuffix(".pub") != SIGNER
    }
    keys: dict[str, str | None] = {}
    for name, path in names.items():
        try:
            found = await cache.writer.read_if_any(path)
        except ToolError:
            found = None
        keys[name] = found[1] if found else None
    return keys


def _computer(
    name: str,
    requests: list[tuple[str, str, bool]],
    fingerprint: str,
    public_line: str | None,
) -> dict[str, Any]:
    mine = [(i, t, d) for i, t, d in requests if field(t, "for") == name]
    latest = max(mine, key=lambda r: (field(r[1], "date"), r[0]), default=None)
    if latest is None:
        return {
            "computer": name,
            "status": "none",
            "request": None,
            "published": public_line is not None,
        }
    note_id, text, done = latest
    meta, _ = parse(text)
    return {
        "computer": name,
        "status": status_of(text, done, fingerprint, public_line),
        "published": public_line is not None,
        "request": {
            "id": note_id,
            "requested_at": meta.get("date") or None,
            "requested_by": meta.get("from") or None,
            "closed_at": meta.get("closed") or None,
        },
    }


async def _state(request: Request) -> dict[str, Any]:
    key = handoff_key(request)
    await _publish_key(request, key)
    requests = _requests(request)
    keys = await _public_keys(request)
    names = set(keys) | {field(t, "for") for _, t, _ in requests}
    computers = [
        _computer(name, requests, key.fingerprint, keys.get(name))
        for name in sorted(n for n in names if n and n != SIGNER)
    ]
    return {"signer": SIGNER, "fingerprint": key.fingerprint, "computers": computers}


@router.get("/handoff-trust")
async def read_trust(request: Request, me: AppDevice) -> Response:
    """Each computer, and whether it runs by itself what the hub signs."""
    return respond(request, await _state(request))


@router.post("/handoff-trust/requests")
async def ask(request: Request, me: AppDevice) -> Response:
    """Asks one computer: a request note for it, nothing else. A request still waiting for
    the hub's current key is answered as it is."""
    key = handoff_key(request)
    cache = cache_of(request)
    body = await read_json(request)
    computer = _machine_field(body, "for")
    if computer is None or computer == SIGNER:
        raise HubError(422, "invalid", "for is a computer's sync name, such as mac.", field="for")

    async def create() -> tuple[int, Any]:
        state = await _state(request)
        current = next((c for c in state["computers"] if c["computer"] == computer), None)
        if current is not None and current["status"] == "approved":
            raise HubError(409, "approved", f"{computer} already runs what the hub signs.")
        if current is not None and current["status"] == "waiting":
            return 200, {"computer": current}
        now = _now(request)
        draft = request_note(computer, key.fingerprint, who(me), now, "ID")
        try:
            path = await cache.writer.create(
                cache.handoffs,
                parse(draft)[0]["title"],
                draft,
                f"{now:%Y-%m-%d}",
                taken_in(cache, f"{cache.handoffs}/{DONE}"),
            )
            note_id = path.rpartition("/")[2].removesuffix(".md")
            final = request_note(computer, key.fingerprint, who(me), now, note_id)
            written = await cache.writer.get(path)
            if written is not None:
                await cache.writer.replace(written, final, "update")
        except ToolError as exc:
            raise HubError(502, "upstream", str(exc)) from exc
        _written(cache, path, final)
        log.info("Self-running handoffs asked of %s by %s", computer, me.id)
        state = await _state(request)
        made = next(c for c in state["computers"] if c["computer"] == computer)
        return 201, {"computer": made}

    return await idempotent(request, me.id, create, body)


@router.delete("/handoff-trust/requests/{note_id}")
async def withdraw(note_id: str, request: Request, me: AppDevice) -> Response:
    """Withdraws a request still waiting: closed as cancelled, with who withdrew it. One the
    computer already answered stays as it is."""
    handoff_key(request)
    cache = cache_of(request)
    path = f"{cache.handoffs}/{_checked_id(note_id, 'request')}.md"
    cached = cache.file(path)
    if cached is None or parse(cached.text)[0].get("kind") != KIND:
        raise not_found("No such request waiting.")
    now = _now(request)

    async def change(current: Any) -> tuple[str, str]:
        if field(current.text, "signed_by"):
            raise HubError(409, "answered", "The computer already answered this request.")
        note = with_field(current.text, "closed", f"{now:{STAMP}}")
        note = with_field(with_field(note, "canceled", "yes"), "withdrawn_by", who(me))
        taken = taken_in(cache, cache.handoffs, but=path)
        return await cache.writer.move(
            current, f"{cache.handoffs}/{DONE}", note, "cancel", taken
        ), note

    await write_note(request, path, "request", lambda cached: {}, change)
    state = await _state(request)
    computer = field(cached.text, "for")
    return respond(
        request, {"computer": next(c for c in state["computers"] if c["computer"] == computer)}
    )
