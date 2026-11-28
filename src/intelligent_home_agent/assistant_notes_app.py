"""The reminders and handoff notes for the user's coding sessions in the guides app
(docs/guides.md): seen, changed, added, closed and deleted from the phone, in the notes
repository (NOTES_REPO), in the formats the reminders and handoff skills read: the same
files the agent's own tools write (tools/assistant_notes.py).

On only with GUIDES_NOTES_ENABLED and a notes repository the agent may write to
(NOTES_WRITE): the app's token is then also a key to notes every coding session reads at
its start. A handoff that runs by itself on a computer (``run:``) is shown but never
changed here: it is signed on the computer that wrote it, and any change would only stop
it from running.
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Request, Response, status

from intelligent_home_agent.guides import HEADERS, ROUTE, _store_of, registry_of
from intelligent_home_agent.tools.assistant_notes import (
    NotesRepo,
    front_matter,
    one_line,
    with_body,
    with_field,
)
from intelligent_home_agent.tools.assistant_reminders import is_due, parse
from intelligent_home_agent.tools.base import ToolError

# Who a handoff written in the app comes from, as the handoff skill shows it.
APP_AUTHOR = "phone"
MAX_BODY_BYTES = 32 * 1024
_ID = re.compile(r"^\w[\w.-]{0,120}$")
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MOMENT = re.compile(r"^\d{4}-\d{2}-\d{2}( \d{2}:\d{2})?$")
_WEEKDAY = r"(mon|tue|wed|thu|fri|sat|sun)[a-z]*"
_EVERY = re.compile(
    rf"^(day|daily|weekdays?|month|monthly|\d+\s*days?|{_WEEKDAY}(\s*,\s*{_WEEKDAY})*)$"
)
_REPO = re.compile(r"^[\w.-]+/[\w.-]+$")
HANDOFF_FIELDS = ("from", "date", "repo", "branch", "for", "run", "scope", "status")


@dataclass
class NotesApp:
    """The notes repository as the app sees it: where its two folders are, and the
    user's time zone for the days."""

    repo: NotesRepo
    reminders: str = "reminders"
    handoffs: str = "handoffs"
    timezone: str = "UTC"


def without_field(text: str, key: str) -> str:
    """``text`` without ``key`` in its front matter; unchanged when it has none."""
    if not text.startswith("---\n") or "\n---" not in text[3:]:
        return text
    end = text.index("\n---", 3)
    head = [line for line in text[4:end].splitlines() if not line.startswith(f"{key}:")]
    return "---\n" + "\n".join(head) + text[end:]


def reminder_note(
    title: str,
    start: str,
    details: str,
    stamp: datetime,
    *,
    until: str | None = None,
    every: str | None = None,
    group: str | None = None,
) -> str:
    """A reminder in the reminders skill's format."""
    head = front_matter(
        {
            "title": title,
            "on": start,
            "until": until,
            "every": every,
            "group": group,
            "created": stamp.strftime("%Y-%m-%d %H:%M"),
        }
    )
    return f"{head}\n{details}\n"


def handoff_note(
    title: str,
    sections: dict[str, str],
    stamp: datetime,
    *,
    author: str,
    repo: str | None = None,
    branch: str | None = None,
) -> str:
    """A handoff in the handoff skill's format, its sections in the order given."""
    body = "\n".join(f"## {name}\n\n{value.strip()}\n" for name, value in sections.items() if value)
    head = front_matter(
        {
            "title": title,
            "from": author,
            "date": stamp.strftime("%Y-%m-%d %H:%M"),
            "repo": repo or "none",
            "branch": branch or "none",
        }
    )
    return f"{head}\n{body}"


router = APIRouter(prefix=ROUTE + "/{token}", include_in_schema=False)


def _json(content: Any, code: int = 200) -> Response:
    return Response(
        json.dumps(content, ensure_ascii=False),
        status_code=code,
        media_type="application/json",
        headers={**HEADERS, "Cache-Control": "no-store"},
    )


def _notes_of(request: Request, token: str) -> tuple[NotesApp, ZoneInfo]:
    _store_of(request, token)
    notes: NotesApp | None = getattr(registry_of(request), "notes_app", None)
    if notes is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return notes, ZoneInfo(notes.timezone)


def _bad(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)


def _unreachable(exc: ToolError) -> HTTPException:
    return HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc))


async def _body(request: Request) -> dict[str, Any]:
    raw = await request.body()
    if len(raw) > MAX_BODY_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE)
    try:
        body = json.loads(raw or b"null")
    except ValueError as exc:
        raise _bad("The body must be JSON.") from exc
    if not isinstance(body, dict):
        raise _bad("The body must be an object.")
    return body


def _line(body: dict[str, Any], key: str, limit: int, required: bool = False) -> str:
    value = body.get(key)
    if value is not None and not isinstance(value, str):
        raise _bad(f"{key} must be text.")
    text = one_line(value or "")
    if required and not text:
        raise _bad(f"{key} is required.")
    if len(text) > limit:
        raise _bad(f"{key} is too long (at most {limit} characters).")
    return text


def _text(body: dict[str, Any], key: str, limit: int) -> str:
    value = body.get(key)
    if value is not None and not isinstance(value, str):
        raise _bad(f"{key} must be text.")
    text = (value or "").strip()
    if len(text) > limit:
        raise _bad(f"{key} is too long (at most {limit} characters).")
    return text


def _checked(value: str, pattern: re.Pattern[str], message: str) -> str:
    if value and not pattern.match(value):
        raise _bad(message)
    return value


def _note_id(value: str) -> str:
    if not _ID.match(value):
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return value


async def _notes(repo: NotesRepo, folder: str) -> list[tuple[str, dict[str, str], str]]:
    """The open notes of a folder (not its ``past``), as id, front matter and body."""
    try:
        paths = await repo.files(folder, recursive=False)
        texts = await asyncio.gather(*(repo.text(path) for path in paths))
    except ToolError as exc:
        raise _unreachable(exc) from exc
    return [
        (path.rpartition("/")[2].removesuffix(".md"), *parse(text))
        for path, text in zip(paths, texts, strict=True)
    ]


async def _note(repo: NotesRepo, path: str) -> str:
    try:
        text = await repo.text_if_any(path)
    except ToolError as exc:
        raise _unreachable(exc) from exc
    if text is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return text


async def _write(action: Any) -> Any:
    """A write to the repository; what GitHub or the secret check refused, as a 502 or a
    422 with the reason."""
    try:
        return await action
    except ToolError as exc:
        if "key or token" in str(exc):
            raise _bad(str(exc)) from exc
        raise _unreachable(exc) from exc


# --- Reminders ---------------------------------------------------------------------------


def _reminder(note_id: str, meta: dict[str, str], body: str, now: datetime) -> dict[str, Any]:
    return {
        "id": note_id,
        "title": meta.get("title") or note_id,
        "on": meta.get("on", ""),
        "until": meta.get("until") or None,
        "every": meta.get("every") or None,
        "times": meta.get("times") or None,
        "where": meta.get("where") or None,
        "machine": meta.get("machine") or None,
        "group": meta.get("group") or None,
        "done": meta.get("done") or None,
        "due": is_due(meta, now),
        # Past its last day without being closed: it no longer shows anywhere else.
        "expired": bool(meta.get("until")) and meta["until"] < f"{now:%Y-%m-%d}",
        "details": body,
    }


def _reminder_fields(body: dict[str, Any]) -> dict[str, str]:
    return {
        "title": _line(body, "title", 200, required=True),
        "on": _checked(
            _line(body, "on", 16, required=True),
            _MOMENT,
            'on must be "YYYY-MM-DD" or "YYYY-MM-DD HH:MM".',
        ),
        "until": _checked(_line(body, "until", 16), _DAY, 'until must be "YYYY-MM-DD".'),
        "every": _checked(
            _line(body, "every", 60).lower(),
            _EVERY,
            'every is "day", "weekday", "month", "3 days" or week days ("monday, thursday").',
        ),
        "group": _line(body, "group", 80),
    }


@router.get("/api/reminders")
async def list_reminders(token: str, request: Request) -> Response:
    notes, zone = _notes_of(request, token)
    now = datetime.now(zone)
    reminders = [_reminder(*note, now) for note in await _notes(notes.repo, notes.reminders)]
    reminders.sort(key=lambda r: (not r["due"], r["expired"], r["on"], r["title"]))
    return _json({"reminders": reminders})


@router.get("/api/reminders/{note_id}")
async def get_reminder(token: str, note_id: str, request: Request) -> Response:
    notes, zone = _notes_of(request, token)
    meta, body = parse(await _note(notes.repo, f"{notes.reminders}/{_note_id(note_id)}.md"))
    return _json({"reminder": _reminder(note_id, meta, body, datetime.now(zone))})


@router.post("/api/reminders")
async def add_reminder(token: str, request: Request) -> Response:
    notes, zone = _notes_of(request, token)
    body = await _body(request)
    fields = _reminder_fields(body)
    details = _text(body, "details", 4000) or fields["title"]
    stamp = datetime.now(zone)
    text = reminder_note(
        fields["title"],
        fields["on"],
        details,
        stamp,
        until=fields["until"] or None,
        every=fields["every"] or None,
        group=fields["group"] or None,
    )
    path = await _write(
        notes.repo.create(notes.reminders, fields["title"], text, f"{stamp:%Y-%m-%d}")
    )
    note_id = path.rpartition("/")[2].removesuffix(".md")
    return _json({"reminder": _reminder(note_id, *parse(text), stamp)}, 201)


@router.put("/api/reminders/{note_id}")
async def update_reminder(token: str, note_id: str, request: Request) -> Response:
    notes, zone = _notes_of(request, token)
    path = f"{notes.reminders}/{_note_id(note_id)}.md"
    body = await _body(request)
    fields = _reminder_fields(body)
    text = await _note(notes.repo, path)
    if not parse(text)[0]:
        raise _bad("This reminder has no front matter: change it on a computer.")
    for key, value in fields.items():
        text = with_field(text, key, value) if value else without_field(text, key)
    if not fields["every"]:
        # What only a repeating reminder has goes with its repeat.
        text = without_field(without_field(text, "times"), "done")
    text = with_body(text, _text(body, "details", 4000) or fields["title"])
    await _write(notes.repo.put(path, text, "update"))
    return _json({"reminder": _reminder(note_id, *parse(text), datetime.now(zone))})


@router.post("/api/reminders/{note_id}/done")
async def close_reminder(token: str, note_id: str, request: Request) -> Response:
    """Done: a one-off one moves to ``past``; a repeating one is closed for today, unless
    ``stop`` ends it for good. As the reminders skill and the agent close them."""
    notes, zone = _notes_of(request, token)
    path = f"{notes.reminders}/{_note_id(note_id)}.md"
    stop = bool((await _body(request)).get("stop"))
    meta, _ = parse(await _note(notes.repo, path))
    stamp = datetime.now(zone)
    if meta.get("every") and not stop:
        await _write(notes.repo.close_for_day(path, f"{stamp:%Y-%m-%d}"))
        return _json({"closed_for_today": note_id})
    return _json({"closed": await _write(notes.repo.close(path, f"{stamp:%Y-%m-%d %H:%M}"))})


@router.delete("/api/reminders/{note_id}")
async def delete_reminder(token: str, note_id: str, request: Request) -> Response:
    notes, _ = _notes_of(request, token)
    deleted = await _write(notes.repo.delete(f"{notes.reminders}/{_note_id(note_id)}.md"))
    if not deleted:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return Response(status_code=204, headers={**HEADERS, "Cache-Control": "no-store"})


# --- Handoffs ----------------------------------------------------------------------------


def _handoff(note_id: str, meta: dict[str, str], body: str) -> dict[str, Any]:
    fields = {key: meta.get(key) or None for key in HANDOFF_FIELDS}
    for key in ("repo", "branch"):
        if fields[key] == "none":
            fields[key] = None
    return {
        "id": note_id,
        "title": meta.get("title") or note_id,
        **fields,
        # A note that runs by itself is signed where it was written: changing it here
        # would only stop it from running.
        "editable": not meta.get("run"),
        "body": body,
    }


@router.get("/api/handoffs")
async def list_handoffs(token: str, request: Request) -> Response:
    notes, _ = _notes_of(request, token)
    handoffs = [_handoff(*note) for note in await _notes(notes.repo, notes.handoffs)]
    handoffs.sort(key=lambda h: h["date"] or h["id"], reverse=True)
    return _json({"handoffs": handoffs})


@router.get("/api/handoffs/{note_id}")
async def get_handoff(token: str, note_id: str, request: Request) -> Response:
    notes, _ = _notes_of(request, token)
    text = await _note(notes.repo, f"{notes.handoffs}/{_note_id(note_id)}.md")
    return _json({"handoff": _handoff(note_id, *parse(text))})


@router.post("/api/handoffs")
async def add_handoff(token: str, request: Request) -> Response:
    notes, zone = _notes_of(request, token)
    body = await _body(request)
    title = _line(body, "title", 200, required=True)
    repo = _checked(_line(body, "repo", 140), _REPO, 'repo is GitHub\'s "owner/name".')
    branch = _line(body, "branch", 200)
    sections = {
        "Goal": _text(body, "goal", 6000),
        "Where it stands": _text(body, "where_it_stands", 6000),
        "Next steps": _text(body, "next_steps", 6000),
    }
    if not sections["Goal"] or not sections["Next steps"]:
        raise _bad("A handoff needs its goal and its next steps.")
    stamp = datetime.now(zone)
    # Unsigned: it never runs by itself, a session picks it up like any other note.
    text = handoff_note(title, sections, stamp, author=APP_AUTHOR, repo=repo, branch=branch)
    path = await _write(notes.repo.create(notes.handoffs, title, text, f"{stamp:%Y-%m-%d}"))
    note_id = path.rpartition("/")[2].removesuffix(".md")
    return _json({"handoff": _handoff(note_id, *parse(text))}, 201)


@router.put("/api/handoffs/{note_id}")
async def update_handoff(token: str, note_id: str, request: Request) -> Response:
    notes, _ = _notes_of(request, token)
    path = f"{notes.handoffs}/{_note_id(note_id)}.md"
    body = await _body(request)
    title = _line(body, "title", 200, required=True)
    text_body = _text(body, "body", 20000)
    if not text_body:
        raise _bad("body is required.")
    text = await _note(notes.repo, path)
    meta, _ = parse(text)
    if not meta:
        raise _bad("This handoff has no front matter: change it on a computer.")
    if meta.get("run"):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This handoff runs by itself on a computer: change it there.",
        )
    text = with_body(with_field(text, "title", title), text_body)
    await _write(notes.repo.put(path, text, "update"))
    return _json({"handoff": _handoff(note_id, *parse(text))})


@router.delete("/api/handoffs/{note_id}")
async def delete_handoff(token: str, note_id: str, request: Request) -> Response:
    notes, _ = _notes_of(request, token)
    deleted = await _write(notes.repo.delete(f"{notes.handoffs}/{_note_id(note_id)}.md"))
    if not deleted:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return Response(status_code=204, headers={**HEADERS, "Cache-Control": "no-store"})
