"""Claude Code sessions for the Hub (docs/hub-api.md §8): the uploaders' ingest by line
offsets, the server's own redaction pass, and the list, transcript and full-text search the
app reads, over ``<HUB_DIR>/sessions.sqlite`` (SQLite, WAL, FTS5).

Session text is free text written by people and models. It is data: the search is not an
agent tool, and nothing read here is ever treated as an instruction.
"""

from __future__ import annotations

import base64
import binascii
import json
import logging
import re
import sqlite3
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, FastAPI, Request, Response
from starlette.concurrency import run_in_threadpool

from lineup_agent.hub import (
    ROUTE,
    HubError,
    _machine,
    bad_request,
    invalid,
    not_found,
    read_json,
    require_device,
    respond,
)
from lineup_agent.hub import visible as _visible
from lineup_agent.hub_store import Device, iso
from lineup_agent.redaction import bounded, holds_secret, redact

log = logging.getLogger(__name__)

MAX_TEXT = 20_000
LABEL_LIMIT = 120
TITLE_LIMIT = 120
LAST_PROMPT_LIMIT = 140
OUTLINE_LIMIT = 140
AGENT_LIMIT = 300
INGEST_RAW_LIMIT = 8 * 1024 * 1024
INGEST_LIMIT = 32 * 1024 * 1024
MAX_MESSAGES = 2000
MAX_PRS = 50
MAX_OPEN = 200
MAX_LINE = 10**9
MAX_PR_NUMBER = 10**9
EARLIEST_INSTANT = datetime(2000, 1, 1, tzinfo=UTC)
LATEST_AHEAD = timedelta(days=1)
# An open session the computer stopped reporting, with no upload since, is closed.
OPEN_LIFETIME = timedelta(hours=12)
# Where each session of a computer stands, as the coder reports it every minute
# (``states`` on PUT /sessions/open); a report this old says nothing any more.
SESSION_STATES = ("running", "waiting", "silent", "cut")
STATE_LIFETIME = timedelta(minutes=10)
MAX_STATES = 500
LIST_LIMIT = (50, 200)
MESSAGES_LIMIT = (100, 500)
SEARCH_LIMIT = (20, 200)
QUERY_LIMIT = 200
HITS_PER_SESSION = 3
SNIPPET_TOKENS = 16
# A title hit outranks a message hit of the same bm25 score.
TITLE_WEIGHT = 2.0
INTERACTIVE_ENTRYPOINTS = ("cli", "claude-desktop")
SESSION_KINDS = ("interactive", "automation", "all")
SEARCH_SCOPES = ("all", "titles", "messages")
SPACES = ("all", "pro", "perso")
ORIGINS = ("human", "system", "sdk")
MAIN = "main"
# What the uploader may send (API §8.1); a pair outside it is skipped, never refused, so an
# uploader newer than the server keeps its offsets moving.
MESSAGE_KINDS = {
    "user": ("prompt", "command", "shell"),
    "tool": ("result",),
    "assistant": ("text", "tool", "question", "plan"),
    "marker": ("compact", "turn", "away"),
}
TOOL_KINDS = ("tool", "question", "plan")
# Private-use characters mark the hits inside SQLite; the answer uses « and ».
_HIT_OPEN, _HIT_CLOSE = "", ""

_SESSION_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
# Claude Code names each transcript by a lower-case UUID; nothing else is ingested.
_INGEST_SESSION_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_STREAM = re.compile(r"main|agent-[A-Za-z0-9_-]{1,80}")
_OPAQUE_ID = re.compile(r"[\x21-\x7e]{1,200}")
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_QUERY_INT = re.compile(r"[0-9]{1,10}")
_URL_TEXT = re.compile(r"[\x21-\x7e]+")

router = APIRouter(prefix=ROUTE, include_in_schema=False)


# --- Redaction: the last guard (API §8.1), the rules the uploader runs first -----------


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


# The search marks its hits with these inside SQLite, so stored text never holds them.
_NO_MARKERS = str.maketrans("", "", _HIT_OPEN + _HIT_CLOSE)


# The ASCII characters `_visible` drops: controls that are not whitespace.
_ASCII_HIDDEN = re.compile(r"[\x00-\x08\x0e-\x1b\x7f]")
# A colour or cursor sequence, dropped whole: dropping its ESC alone would leave `[0m`
# between a name and its sign.
_ANSI_SEQUENCE = re.compile(r"\x1b\[[0-9;?]{0,32}[ -/]{0,4}[@-~]")


def _stored(value: str, limit: int) -> str:
    """Colour sequences, invisible characters and hit markers dropped, then redacted. A huge
    paste is bounded well past the cut before the patterns run, the run the bound fell in
    dropped too."""
    value = bounded(value, limit + 16_384)
    if not value.isascii() or _ASCII_HIDDEN.search(value):
        value = _visible(_ANSI_SEQUENCE.sub("", value)).translate(_NO_MARKERS)
    return redact(value)


def clean_text(value: str, limit: int = MAX_TEXT) -> str:
    """Cleaned, redacted, then cut: redacting first never leaves half a secret at the cut."""
    return _cut(_stored(value, limit), limit)


def clean_line(value: str, limit: int) -> str:
    """``clean_text`` on one line, its whitespace folded."""
    return _cut(" ".join(_stored(value, limit).split()), limit)


# --- The ingest batch, validated -----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SessionMeta:
    id: str
    stream: str
    parent_id: str | None
    agent_type: str | None
    agent_description: str | None
    agent_tool_use_id: str | None
    cwd: str | None
    repo: str | None
    worktree: str | None
    branch: str | None
    entrypoint: str | None
    version: str | None
    title: str | None
    title_source: str | None
    last_prompt: str | None
    prs: tuple[tuple[str | None, int, str | None], ...]
    scripted: bool


def session_kind(entrypoint: str | None, scripted: bool) -> str:
    interactive = entrypoint in INTERACTIVE_ENTRYPOINTS and not scripted
    return "interactive" if interactive else "automation"


@dataclass(frozen=True, slots=True)
class Incoming:
    line: int
    uuid: str | None
    ts: str | None
    role: str
    kind: str
    text: str | None
    origin: str | None
    images: int
    message_id: str | None
    block: int | None
    tool_id: str | None
    tool_name: str | None
    tool_label: str | None
    ok: bool | None
    tool_use_id: str | None
    duration_ms: int | None


@dataclass(frozen=True, slots=True)
class Batch:
    machine: str
    session: SessionMeta
    from_line: int
    to_line: int
    reset: bool
    messages: tuple[Incoming, ...]


def _object(value: Any, field: str, *, required: bool = True) -> dict[str, Any] | None:
    if value is None and not required:
        return None
    if not isinstance(value, dict):
        raise invalid(field, f"{field} must be an object.")
    return value


def _string(obj: dict[str, Any], key: str, field: str) -> str | None:
    value = obj.get(key)
    if value is not None and not isinstance(value, str):
        raise invalid(field, f"{field} must be a string.")
    return value


def _line_field(obj: dict[str, Any], key: str, field: str, limit: int) -> str | None:
    """A one-line metadata string: folded, redacted and cut, never refused for its length,
    so an uploader's stream never stalls on a long branch name."""
    value = _string(obj, key, field)
    text = clean_line(value, limit) if value else ""
    return text or None


def _id_field(obj: dict[str, Any], key: str, field: str) -> str | None:
    """An identifier as sent; one the redaction would touch is dropped, never stored."""
    value = _string(obj, key, field)
    if not value:
        return None
    if not _OPAQUE_ID.fullmatch(value):
        raise invalid(field, f"{field} is an identifier: 1 to 200 visible ASCII characters.")
    return None if holds_secret(value) else value


def _integer(obj: dict[str, Any], key: str, field: str, low: int, high: int) -> int | None:
    value = obj.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise invalid(field, f"{field} must be an integer from {low} to {high}.")
    return value


def _flag(obj: dict[str, Any], key: str, field: str) -> bool | None:
    value = obj.get(key)
    if value is not None and not isinstance(value, bool):
        raise invalid(field, f"{field} must be true or false.")
    return value


def _instant(value: Any, field: str) -> str | None:
    """An ISO 8601 instant as stored (UTC, seconds); an unreadable one, or one outside
    2000 to tomorrow, is dropped rather than refused, so one odd line never blocks a
    transcript, and the stored text always sorts and parses as a four-digit year."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise invalid(field, f"{field} must be an ISO 8601 instant.")
    try:
        moment = datetime.fromisoformat(value)
        moment = moment if moment.tzinfo else moment.replace(tzinfo=UTC)
        if not EARLIEST_INSTANT <= moment <= datetime.now(UTC) + LATEST_AHEAD:
            return None
        return iso(moment)
    except (ValueError, OverflowError):
        return None


def _pr_url(value: Any) -> str | None:
    """A PR link as sent, or None when it is not a plain https URL: credentials, spaces,
    control or invisible characters, or anything the redaction would touch drop it."""
    if not isinstance(value, str) or len(value) > 500 or not _URL_TEXT.fullmatch(value):
        return None
    try:
        parts = urlsplit(value)
    except ValueError:
        return None
    if parts.scheme != "https" or not parts.hostname or "@" in parts.netloc:
        return None
    return None if holds_secret(value) else value


def _prs(value: Any) -> tuple[tuple[str | None, int, str | None], ...]:
    """The session's PR links; an entry without a sane number is skipped."""
    if value is None:
        return ()
    if not isinstance(value, list):
        raise invalid("session.prs", "session.prs must be a list.")
    found: dict[tuple[str | None, int], str | None] = {}
    for entry in value[:MAX_PRS]:
        if not isinstance(entry, dict):
            continue
        number = entry.get("number")
        if isinstance(number, bool) or not isinstance(number, int):
            continue
        if not 1 <= number <= MAX_PR_NUMBER:
            continue
        repo = entry.get("repo") if isinstance(entry.get("repo"), str) else None
        repo = clean_line(repo, 200) or None if repo else None
        url = _pr_url(entry.get("url"))
        found[(repo, number)] = url or found.get((repo, number))
    return tuple((repo, number, url) for (repo, number), url in found.items())


def is_session_id(value: str) -> bool:
    """A transcript's session id, as the ingest takes it."""
    return bool(_SESSION_ID.fullmatch(value))


def _session_meta(value: Any) -> SessionMeta:
    session = _object(value, "session")
    assert session is not None
    session_id = _string(session, "id", "session.id")
    if not session_id or not _INGEST_SESSION_ID.fullmatch(session_id):
        raise invalid("session.id", "session.id is the transcript's session id, a UUID.")
    stream = _string(session, "stream", "session.stream") or MAIN
    if not _STREAM.fullmatch(stream):
        raise invalid("session.stream", "session.stream is main or agent-<agentId>.")
    agent = _object(session.get("agent"), "session.agent", required=False) or {}
    title_source = _string(session, "title_source", "session.title_source")
    if title_source not in (None, "custom", "ai"):
        raise invalid("session.title_source", "session.title_source is custom, ai or null.")
    return SessionMeta(
        id=session_id,
        stream=stream,
        parent_id=_id_field(session, "parent_id", "session.parent_id"),
        agent_type=_line_field(agent, "type", "session.agent.type", 60),
        agent_description=_line_field(agent, "description", "session.agent.description", 300),
        agent_tool_use_id=_id_field(agent, "tool_use_id", "session.agent.tool_use_id"),
        cwd=_line_field(session, "cwd", "session.cwd", 1000),
        repo=_line_field(session, "repo", "session.repo", 200),
        worktree=_line_field(session, "worktree", "session.worktree", 200),
        branch=_line_field(session, "branch", "session.branch", 250),
        entrypoint=_line_field(session, "entrypoint", "session.entrypoint", 40),
        version=_line_field(session, "version", "session.version", 40),
        title=_line_field(session, "title", "session.title", TITLE_LIMIT),
        title_source=title_source,
        last_prompt=_line_field(session, "last_prompt", "session.last_prompt", LAST_PROMPT_LIMIT),
        prs=_prs(session.get("prs")),
        scripted=bool(_flag(session, "scripted_hint", "session.scripted_hint")),
    )


def _message(value: Any, index: int, from_line: int, to_line: int) -> Incoming | None:
    where = f"messages[{index}]"
    message = _object(value, where)
    assert message is not None
    line = _integer(message, "line", f"{where}.line", 1, MAX_LINE)
    if line is None or not from_line < line <= to_line:
        raise invalid(f"{where}.line", f"{where}.line must be within from_line and to_line.")
    role = _string(message, "role", f"{where}.role")
    kind = _string(message, "kind", f"{where}.kind")
    if kind not in MESSAGE_KINDS.get(role or "", ()):
        return None
    tool = _object(message.get("tool"), f"{where}.tool", required=False) or {}
    text = _string(message, "text", f"{where}.text")
    origin = _string(message, "origin", f"{where}.origin")
    ok = _flag(message, "ok", f"{where}.ok")
    return Incoming(
        line=line,
        uuid=_id_field(message, "uuid", f"{where}.uuid"),
        ts=_instant(message.get("ts"), f"{where}.ts"),
        role=role or "",
        kind=kind or "",
        # A tool result carries no content (API §8): only whether it succeeded.
        text=clean_text(text) if text is not None and role != "tool" else None,
        origin=origin if origin in ORIGINS else None,
        images=_integer(message, "images", f"{where}.images", 0, 10_000) or 0,
        message_id=_id_field(message, "message_id", f"{where}.message_id"),
        block=_integer(message, "block", f"{where}.block", 0, 100_000),
        tool_id=_id_field(tool, "id", f"{where}.tool.id"),
        tool_name=_line_field(tool, "name", f"{where}.tool.name", 100),
        tool_label=_line_field(tool, "label", f"{where}.tool.label", LABEL_LIMIT),
        ok=ok,
        tool_use_id=_id_field(message, "tool_use_id", f"{where}.tool_use_id"),
        duration_ms=_integer(message, "duration_ms", f"{where}.duration_ms", 0, 10**10),
    )


def uploader_machine(body: dict[str, Any], device: Device) -> str:
    """The batch's computer, which must be the one the uploader was paired with."""
    machine = _machine(body)
    if machine is None:
        raise invalid("machine", "machine is required.")
    if not device.machine:
        raise invalid("machine", "Pair this uploader with its computer's machine name.")
    if machine != device.machine:
        raise invalid("machine", f"This uploader sends for {device.machine}.")
    return machine


def parse_batch(body: dict[str, Any], device: Device) -> Batch:
    machine = uploader_machine(body, device)
    session = _session_meta(body.get("session"))
    from_line = _integer(body, "from_line", "from_line", 0, MAX_LINE)
    to_line = _integer(body, "to_line", "to_line", 0, MAX_LINE)
    if from_line is None:
        raise invalid("from_line", "from_line is required.")
    if to_line is None or to_line < from_line:
        raise invalid("to_line", "to_line is required and at least from_line.")
    reset = bool(_flag(body, "reset", "reset"))
    if reset and from_line != 0:
        raise invalid("from_line", "A reset starts from line 0.")
    raw = body.get("messages", [])
    if not isinstance(raw, list):
        raise invalid("messages", "messages must be a list.")
    if len(raw) > MAX_MESSAGES:
        raise HubError(413, "too_large", f"At most {MAX_MESSAGES} messages per request.")
    by_line: dict[int, Incoming] = {}
    for index, value in enumerate(raw):
        message = _message(value, index, from_line, to_line)
        if message is not None:
            by_line[message.line] = message
    messages = tuple(by_line[line] for line in sorted(by_line))
    return Batch(machine, session, from_line, to_line, reset, messages)


# --- Query values ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Filters:
    kind: str = "interactive"
    repo: str | None = None
    machine: str | None = None
    branch: str | None = None
    start: str | None = None
    end: str | None = None
    space: str = "all"
    # The space every session is in under the user's rule set (API §3: the kind
    # ``session``, Pro when HUB_PRO_KINDS names it, else Perso).
    sessions_space: str = "pro"

    def sql(self, alias: str = "s") -> tuple[str, list[Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if self.space not in ("all", self.sessions_space):
            clauses.append("0")
        if self.kind != "all":
            clauses.append(f"{alias}.kind = ?")
            params.append(self.kind)
        for column, value in (("repo", self.repo), ("machine", self.machine)):
            if value is not None:
                clauses.append(f"{alias}.{column} = ?")
                params.append(value)
        if self.branch is not None:
            clauses.append(f"{alias}.branch = ?")
            params.append(self.branch)
        if self.start is not None:
            clauses.append(f"{alias}.last_at >= ?")
            params.append(self.start)
        if self.end is not None:
            clauses.append(f"{alias}.started_at < ?")
            params.append(self.end)
        return (" AND ".join(clauses) or "1"), params


def _query_choice(request: Request, key: str, allowed: tuple[str, ...], default: str) -> str:
    value = request.query_params.get(key, default)
    if value not in allowed:
        raise bad_request(f"{key} must be one of: {', '.join(allowed)}.")
    return value


def _query_int(request: Request, key: str, default: int | None, low: int, high: int) -> int | None:
    value = request.query_params.get(key)
    if value is None:
        return default
    if not _QUERY_INT.fullmatch(value) or not low <= int(value) <= high:
        raise bad_request(f"{key} must be an integer from {low} to {high}.")
    return int(value)


def _query_text(request: Request, key: str, limit: int) -> str | None:
    value = request.query_params.get(key)
    if value is None or not value.strip():
        return None
    if len(value) > limit:
        raise bad_request(f"{key} is too long.")
    return value.strip()


def _zone(request: Request) -> ZoneInfo:
    try:
        return ZoneInfo(request.app.state.settings.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def _query_day(request: Request, key: str) -> date | None:
    value = request.query_params.get(key)
    if value is None or value == "":
        return None
    try:
        if not _DAY.fullmatch(value):
            raise ValueError(value)
        return date.fromisoformat(value)
    except ValueError:
        raise bad_request(f"{key} is a day, YYYY-MM-DD.") from None


def _filters(request: Request) -> Filters:
    zone = _zone(request)
    start_day, end_day = _query_day(request, "from"), _query_day(request, "to")
    if start_day and end_day and end_day < start_day:
        raise bad_request("to is before from.")
    try:
        start = iso(datetime.combine(start_day, time(), zone)) if start_day else None
        end = iso(datetime.combine(end_day + timedelta(days=1), time(), zone)) if end_day else None
    except (OverflowError, ValueError):
        raise bad_request("from and to must be days within the calendar.") from None
    return Filters(
        kind=_query_choice(request, "kind", SESSION_KINDS, "interactive"),
        repo=_query_text(request, "repo", 200),
        machine=_query_text(request, "machine", 40),
        branch=_query_text(request, "branch", 250),
        start=start,
        end=end,
        space=_query_choice(request, "space", SPACES, "all"),
        sessions_space=session_store(request).space(),
    )


def _encode_cursor(value: Any) -> str:
    raw = json.dumps(value, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode_cursor(request: Request) -> Any:
    value = request.query_params.get("cursor")
    if not value:
        return None
    try:
        raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
        return json.loads(raw)
    except (binascii.Error, ValueError, RecursionError):
        raise bad_request("This cursor is not one the server gave.") from None


def match_query(q: str) -> str:
    """The FTS5 query for what the user typed: each word a quoted prefix term, so no FTS
    operator, column filter or wildcard can come from the user, and no control character
    (a NUL ends an FTS5 string). Every word must match."""
    terms = []
    for word in _visible(q).split():
        if any(ch.isalnum() for ch in word):
            terms.append('"' + word.replace('"', '""') + '"*')
    return " ".join(terms)


def _snippet(raw: str) -> str:
    """One line, the source's own « and » swapped for quotes so the only guillemets left
    are the hit markers the app turns into a highlight."""
    text = " ".join(raw.split()).replace("«", "“").replace("»", "”")
    return text.replace(_HIT_OPEN, "«").replace(_HIT_CLOSE, "»")


# --- The store ---------------------------------------------------------------------------

_SCHEMA = (
    """
    CREATE TABLE sessions (
        id TEXT PRIMARY KEY,
        machine TEXT NOT NULL,
        parent_id TEXT,
        cwd TEXT,
        repo TEXT,
        worktree TEXT,
        branch TEXT,
        entrypoint TEXT,
        version TEXT,
        custom_title TEXT,
        ai_title TEXT,
        sent_last_prompt TEXT,
        prs TEXT NOT NULL DEFAULT '[]',
        scripted INTEGER NOT NULL DEFAULT 0,
        kind TEXT NOT NULL,
        first_prompt TEXT,
        last_prompt TEXT,
        started_at TEXT NOT NULL,
        last_at TEXT NOT NULL,
        messages INTEGER NOT NULL DEFAULT 0,
        prompts INTEGER NOT NULL DEFAULT 0,
        agents INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        ingested_at TEXT NOT NULL
    );
    CREATE INDEX sessions_recent ON sessions (last_at DESC, id DESC);
    CREATE TABLE streams (
        session_id TEXT NOT NULL,
        stream TEXT NOT NULL,
        next_line INTEGER NOT NULL DEFAULT 0,
        agent_type TEXT,
        agent_description TEXT,
        tool_use_id TEXT,
        PRIMARY KEY (session_id, stream)
    );
    CREATE INDEX streams_launch ON streams (session_id, tool_use_id);
    CREATE TABLE messages (
        id INTEGER PRIMARY KEY,
        session_id TEXT NOT NULL,
        stream TEXT NOT NULL,
        line INTEGER NOT NULL,
        idx INTEGER,
        uuid TEXT,
        ts TEXT,
        role TEXT NOT NULL,
        kind TEXT NOT NULL,
        text TEXT,
        origin TEXT,
        images INTEGER NOT NULL DEFAULT 0,
        message_id TEXT,
        block INTEGER,
        tool_id TEXT,
        tool_name TEXT,
        tool_label TEXT,
        ok INTEGER,
        tool_use_id TEXT,
        duration_ms INTEGER,
        UNIQUE (session_id, stream, line)
    );
    CREATE INDEX messages_folded ON messages (session_id, stream, idx);
    CREATE INDEX messages_tool ON messages (session_id, stream, tool_id);
    CREATE INDEX messages_result ON messages (session_id, stream, tool_use_id);
    CREATE VIRTUAL TABLE messages_fts USING fts5(
        text, content='messages', content_rowid='id',
        tokenize='unicode61 remove_diacritics 2'
    );
    CREATE TRIGGER messages_fts_insert AFTER INSERT ON messages BEGIN
        INSERT INTO messages_fts (rowid, text) VALUES (new.id, new.text);
    END;
    CREATE TRIGGER messages_fts_delete AFTER DELETE ON messages BEGIN
        INSERT INTO messages_fts (messages_fts, rowid, text) VALUES ('delete', old.id, old.text);
    END;
    CREATE TRIGGER messages_fts_update AFTER UPDATE OF text ON messages BEGIN
        INSERT INTO messages_fts (messages_fts, rowid, text) VALUES ('delete', old.id, old.text);
        INSERT INTO messages_fts (rowid, text) VALUES (new.id, new.text);
    END;
    CREATE VIRTUAL TABLE titles_fts USING fts5(
        session_id UNINDEXED, title, tokenize='unicode61 remove_diacritics 2'
    );
    CREATE TABLE open_sessions (
        machine TEXT NOT NULL,
        session_id TEXT NOT NULL,
        opened_at TEXT NOT NULL,
        PRIMARY KEY (machine, session_id)
    );
    CREATE TABLE uploads (
        machine TEXT PRIMARY KEY,
        last_upload_at TEXT NOT NULL
    );
    """,
    """
    CREATE TABLE session_states (
        machine TEXT NOT NULL,
        session_id TEXT NOT NULL,
        state TEXT NOT NULL,
        reported_at TEXT NOT NULL,
        PRIMARY KEY (machine, session_id)
    );
    """,
    # Driving a session from the app (hub_sessions_remote.py, docs/hub-api.md §8.4).
    """
    CREATE TABLE remote_machines (
        machine TEXT PRIMARY KEY,
        enabled INTEGER NOT NULL DEFAULT 0,
        changed_at TEXT,
        changed_by TEXT,
        computer TEXT,
        repos TEXT NOT NULL DEFAULT '[]',
        runner_version TEXT,
        coder INTEGER NOT NULL DEFAULT 0,
        last_poll_at TEXT
    );
    CREATE TABLE remote_commands (
        id TEXT PRIMARY KEY,
        machine TEXT NOT NULL,
        kind TEXT NOT NULL,
        session_id TEXT NOT NULL,
        repo TEXT,
        branch TEXT,
        text TEXT,
        permission_mode TEXT NOT NULL,
        state TEXT NOT NULL,
        held TEXT,
        stop_requested INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        created_by TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        run_id TEXT,
        started_at TEXT,
        seen_at TEXT,
        finished_at TEXT,
        detail TEXT
    );
    CREATE INDEX remote_commands_queue ON remote_commands (machine, state, created_at);
    CREATE INDEX remote_commands_session ON remote_commands (session_id, created_at);
    CREATE TABLE remote_prompts (
        id TEXT PRIMARY KEY,
        command_id TEXT NOT NULL,
        session_id TEXT NOT NULL,
        machine TEXT NOT NULL,
        kind TEXT NOT NULL,
        tool TEXT,
        summary TEXT,
        detail TEXT,
        questions TEXT,
        state TEXT NOT NULL,
        decision TEXT,
        message TEXT,
        answers TEXT,
        created_at TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        answered_at TEXT,
        answered_by TEXT
    );
    CREATE INDEX remote_prompts_command ON remote_prompts (command_id, state);
    CREATE TABLE session_rights (
        session_id TEXT PRIMARY KEY,
        machine TEXT NOT NULL,
        command_id TEXT NOT NULL,
        reported_at TEXT NOT NULL,
        rights TEXT NOT NULL
    );
    """,
    # Each message delivered once (stream-json input): its uuid, its claims, its images.
    """
    ALTER TABLE remote_commands ADD COLUMN message_uuid TEXT;
    ALTER TABLE remote_commands ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE remote_commands ADD COLUMN send_now INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE remote_commands ADD COLUMN attachments TEXT NOT NULL DEFAULT '[]';
    CREATE TABLE remote_attachments (
        command_id TEXT NOT NULL,
        idx INTEGER NOT NULL,
        media_type TEXT NOT NULL,
        data BLOB NOT NULL,
        PRIMARY KEY (command_id, idx)
    );
    """,
    # What a run from the app is doing, live (API §8.4, "Live activity").
    """
    CREATE TABLE remote_activity (
        seq INTEGER PRIMARY KEY AUTOINCREMENT,
        command_id TEXT NOT NULL,
        session_id TEXT NOT NULL,
        machine TEXT NOT NULL,
        kind TEXT NOT NULL,
        tool TEXT,
        key TEXT,
        text TEXT,
        created_at TEXT NOT NULL
    );
    CREATE INDEX remote_activity_session ON remote_activity (session_id, seq);
    CREATE INDEX remote_activity_command ON remote_activity (command_id, seq);
    """,
    # Richer prompts: their risk, "always for this session", and the push once unseen.
    """
    ALTER TABLE remote_prompts ADD COLUMN risk TEXT;
    ALTER TABLE remote_prompts ADD COLUMN session_rules TEXT;
    ALTER TABLE remote_prompts ADD COLUMN scope TEXT;
    ALTER TABLE remote_prompts ADD COLUMN session_digest TEXT;
    ALTER TABLE remote_prompts ADD COLUMN pushed_at TEXT;
    """,
)

_SUMMARY_COLUMNS = (
    "s.id, s.kind, s.machine, s.repo, s.worktree, s.branch, s.custom_title, s.ai_title, "
    "s.first_prompt, s.last_prompt, s.sent_last_prompt, s.entrypoint, s.version, "
    "s.started_at, s.last_at, s.messages, s.prompts, s.prs, s.agents"
)


class Gap(Exception):
    """The batch starts past what the server holds for its stream."""

    def __init__(self, expected: int) -> None:
        super().__init__(f"expected from line {expected}")
        self.expected = expected


class OtherMachine(Exception):
    """The session was uploaded by another computer: only that one may change it."""

    def __init__(self, machine: str) -> None:
        super().__init__(f"session of {machine}")
        self.machine = machine


@dataclass(frozen=True, slots=True)
class Ingested:
    session_id: str
    stream: str
    next_line: int
    stored: int

    def as_json(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "stream": self.stream,
            "next_line": self.next_line,
            "stored": self.stored,
        }


def _title(row: sqlite3.Row) -> str | None:
    return row["custom_title"] or row["ai_title"] or row["first_prompt"]


def _summary(
    row: sqlite3.Row,
    open_ids: set[str],
    states: dict[str, str] | None = None,
    space: str = "pro",
) -> dict[str, Any]:
    return {
        "id": row["id"],
        "space": space,
        "kind": row["kind"],
        "machine": row["machine"],
        "repo": row["repo"],
        "worktree": row["worktree"],
        "branch": row["branch"],
        "title": _title(row),
        "last_prompt": row["last_prompt"] or row["sent_last_prompt"],
        "entrypoint": row["entrypoint"],
        "version": row["version"],
        "started_at": row["started_at"],
        "last_at": row["last_at"],
        "messages": row["messages"],
        "prompts": row["prompts"],
        "prs": json.loads(row["prs"]),
        "open": row["id"] in open_ids,
        "state": (states or {}).get(row["id"]),
        "agents": row["agents"],
    }


def _local_day(instant: str | None, zone: ZoneInfo) -> str | None:
    """The local day of a stored instant; None for one written before ingest checked the
    year range, so a single odd row never breaks the facets."""
    if not instant:
        return None
    try:
        return datetime.fromisoformat(instant).astimezone(zone).date().isoformat()
    except (ValueError, OverflowError):
        return None


def _placeholders(values: Iterable[Any]) -> str:
    return ", ".join("?" for _ in values)


class SessionStore:
    def __init__(
        self,
        db_file: Path,
        now: Callable[[], datetime] | None = None,
        space: Callable[[], str] | None = None,
    ) -> None:
        self.now = now or (lambda: datetime.now(UTC))
        # The space of every session under the rule set of the moment (``open_sessions``).
        self.space = space or (lambda: "pro")
        # Run under the lock before each read of the list (hub_sessions_remote.py sets it).
        self.upkeep: Callable[[], None] | None = None
        self._lock = threading.Lock()
        db_file.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(db_file, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=NORMAL")
        self._migrate()

    def _migrate(self) -> None:
        version = self._db.execute("PRAGMA user_version").fetchone()[0]
        for number, script in enumerate(_SCHEMA[version:], start=version + 1):
            try:
                self._db.executescript(
                    f"BEGIN;\n{script}\nPRAGMA user_version = {number};\nCOMMIT;"
                )
            except sqlite3.Error:
                if self._db.in_transaction:
                    self._db.rollback()
                raise

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # --- Ingest (API §8.2) -----------------------------------------------------------

    def ingest(self, batch: Batch) -> Ingested:
        """Stores a batch by line offsets: idempotent (lines are upserted), refused with
        ``Gap`` when it starts past the stream's offset, and a reset drops the stream.
        A session belongs to the computer that first sent it (``OtherMachine``)."""
        meta = batch.session
        stamp = iso(self.now())
        with self._lock, self._db:
            db = self._db
            owner = db.execute("SELECT machine FROM sessions WHERE id = ?", (meta.id,)).fetchone()
            if owner is not None and owner["machine"] != batch.machine:
                raise OtherMachine(owner["machine"])
            row = db.execute(
                "SELECT next_line FROM streams WHERE session_id = ? AND stream = ?",
                (meta.id, meta.stream),
            ).fetchone()
            offset = row["next_line"] if row else 0
            if batch.reset:
                db.execute(
                    "DELETE FROM messages WHERE session_id = ? AND stream = ?",
                    (meta.id, meta.stream),
                )
                offset = 0
            elif batch.from_line > offset:
                raise Gap(offset)
            self._upsert_session(meta, batch.machine, stamp, reset=batch.reset)
            next_line = max(offset, batch.to_line)
            db.execute(
                "INSERT INTO streams (session_id, stream, next_line, agent_type, "
                "agent_description, tool_use_id) VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (session_id, stream) DO UPDATE SET next_line = excluded.next_line, "
                "agent_type = COALESCE(excluded.agent_type, agent_type), "
                "agent_description = COALESCE(excluded.agent_description, agent_description), "
                "tool_use_id = COALESCE(excluded.tool_use_id, tool_use_id)",
                (
                    meta.id,
                    meta.stream,
                    next_line,
                    meta.agent_type,
                    meta.agent_description,
                    meta.agent_tool_use_id,
                ),
            )
            for message in batch.messages:
                self._upsert_message(meta.id, meta.stream, message)
            if batch.messages or batch.reset:
                start = 0 if batch.reset else batch.messages[0].line
                self._fold(meta.id, meta.stream, start)
            self._refresh(meta.id, stamp)
            db.execute(
                "INSERT INTO uploads (machine, last_upload_at) VALUES (?, ?) "
                "ON CONFLICT (machine) DO UPDATE SET last_upload_at = excluded.last_upload_at",
                (batch.machine, stamp),
            )
        return Ingested(meta.id, meta.stream, next_line, len(batch.messages))

    def _upsert_session(
        self, meta: SessionMeta, machine: str, stamp: str, *, reset: bool = False
    ) -> None:
        """A main stream sets the session's facts; a sub-agent's stream only creates the
        row when its parent has not been seen yet (its own hints describe the sub-agent).
        The kind follows the entrypoint that ends up stored, and a scripted session stays
        scripted until a reset."""
        db = self._db
        known = db.execute(
            "SELECT prs, entrypoint, scripted FROM sessions WHERE id = ?", (meta.id,)
        ).fetchone()
        main = meta.stream == MAIN
        if known is not None and not main:
            return
        prs: dict[tuple[str | None, int], str | None] = {}
        for pr in json.loads(known["prs"]) if known else []:
            prs[(pr["repo"], pr["number"])] = pr["url"]
        for repo, number, url in meta.prs:
            prs[(repo, number)] = url or prs.get((repo, number))
        prs_json = json.dumps(
            [{"repo": repo, "number": number, "url": url} for (repo, number), url in prs.items()]
        )
        custom = meta.title if meta.title_source == "custom" else None
        ai = meta.title if meta.title_source != "custom" else None
        # A sub-agent's prompts come from its parent, so its scripted hint says nothing
        # about the session.
        scripted = meta.scripted and main
        entrypoint = meta.entrypoint
        if known is not None:
            entrypoint = entrypoint or known["entrypoint"]
            scripted = scripted or (bool(known["scripted"]) and not reset)
        kind = session_kind(entrypoint, scripted)
        # A headless run the user drives from the app is a conversation of theirs.
        if main and self.driven_from_app(meta.id):
            kind = "interactive"
        db.execute(
            "INSERT INTO sessions (id, machine, parent_id, cwd, repo, worktree, branch, "
            "entrypoint, version, custom_title, ai_title, sent_last_prompt, prs, scripted, "
            "kind, started_at, last_at, created_at, ingested_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (id) DO UPDATE SET "
            "parent_id = COALESCE(excluded.parent_id, parent_id), "
            "cwd = COALESCE(excluded.cwd, cwd), repo = COALESCE(excluded.repo, repo), "
            "worktree = excluded.worktree, branch = COALESCE(excluded.branch, branch), "
            "entrypoint = COALESCE(excluded.entrypoint, entrypoint), "
            "version = COALESCE(excluded.version, version), "
            "custom_title = COALESCE(excluded.custom_title, custom_title), "
            "ai_title = COALESCE(excluded.ai_title, ai_title), "
            "sent_last_prompt = COALESCE(excluded.sent_last_prompt, sent_last_prompt), "
            "prs = excluded.prs, scripted = excluded.scripted, kind = excluded.kind",
            (
                meta.id,
                machine,
                meta.parent_id if main else None,
                meta.cwd,
                meta.repo,
                meta.worktree,
                meta.branch,
                meta.entrypoint,
                meta.version,
                custom,
                ai,
                meta.last_prompt if main else None,
                prs_json,
                int(scripted),
                kind,
                stamp,
                stamp,
                stamp,
                stamp,
            ),
        )

    def _upsert_message(self, session_id: str, stream: str, message: Incoming) -> None:
        db = self._db
        ok = message.ok
        if message.kind in TOOL_KINDS and message.tool_id:
            result = db.execute(
                "SELECT ok FROM messages WHERE session_id = ? AND stream = ? "
                "AND role = 'tool' AND tool_use_id = ?",
                (session_id, stream, message.tool_id),
            ).fetchone()
            ok = None if result is None else bool(result["ok"])
        db.execute(
            "INSERT INTO messages (session_id, stream, line, uuid, ts, role, kind, text, "
            "origin, images, message_id, block, tool_id, tool_name, tool_label, ok, "
            "tool_use_id, duration_ms) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
            "?, ?, ?) ON CONFLICT (session_id, stream, line) DO UPDATE SET "
            "uuid = excluded.uuid, ts = excluded.ts, role = excluded.role, "
            "kind = excluded.kind, text = excluded.text, origin = excluded.origin, "
            "images = excluded.images, message_id = excluded.message_id, "
            "block = excluded.block, tool_id = excluded.tool_id, "
            "tool_name = excluded.tool_name, tool_label = excluded.tool_label, "
            "ok = COALESCE(excluded.ok, ok), tool_use_id = excluded.tool_use_id, "
            "duration_ms = excluded.duration_ms",
            (
                session_id,
                stream,
                message.line,
                message.uuid,
                message.ts,
                message.role,
                message.kind,
                message.text,
                message.origin,
                message.images,
                message.message_id,
                message.block,
                message.tool_id,
                message.tool_name,
                message.tool_label,
                None if ok is None else int(ok),
                message.tool_use_id,
                message.duration_ms,
            ),
        )
        if message.role == "tool" and message.tool_use_id and message.ok is not None:
            db.execute(
                "UPDATE messages SET ok = ? WHERE session_id = ? AND stream = ? "
                "AND role = 'assistant' AND tool_id = ?",
                (int(message.ok), session_id, stream, message.tool_use_id),
            )

    def _fold(self, session_id: str, stream: str, start_line: int) -> None:
        """Numbers the stream's folded view from ``start_line`` on: consecutive tool calls
        share one index, a tool result has none. Lines only append, so earlier indexes
        never move."""
        db = self._db
        before = db.execute(
            "SELECT idx, kind FROM messages WHERE session_id = ? AND stream = ? "
            "AND line < ? AND role != 'tool' ORDER BY line DESC LIMIT 1",
            (session_id, stream, start_line),
        ).fetchone()
        index = before["idx"] if before else -1
        in_tools = bool(before) and before["kind"] == "tool"
        rows = db.execute(
            "SELECT id, idx, kind FROM messages WHERE session_id = ? AND stream = ? "
            "AND line >= ? AND role != 'tool' ORDER BY line",
            (session_id, stream, start_line),
        ).fetchall()
        changes = []
        for row in rows:
            tool = row["kind"] == "tool"
            if not (tool and in_tools):
                index += 1
            in_tools = tool
            if row["idx"] != index:
                changes.append((index, row["id"]))
        db.executemany("UPDATE messages SET idx = ? WHERE id = ?", changes)

    def _refresh(self, session_id: str, stamp: str) -> None:
        """The session's counts, times and prompts, recomputed from its stored lines."""
        db = self._db
        times = db.execute(
            "SELECT MIN(ts) AS first, MAX(ts) AS last FROM messages WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        main = db.execute(
            "SELECT COALESCE(MAX(idx) + 1, 0) AS folded, "
            "SUM(kind = 'prompt') AS prompts FROM messages "
            "WHERE session_id = ? AND stream = 'main'",
            (session_id,),
        ).fetchone()
        agents = db.execute(
            "SELECT COUNT(*) AS n FROM streams WHERE session_id = ? AND stream != 'main'",
            (session_id,),
        ).fetchone()["n"]
        prompt_rows = "SELECT text FROM messages WHERE session_id = ? AND stream = 'main' "
        first = db.execute(
            prompt_rows + "AND kind IN ('prompt', 'command', 'shell') AND text != '' "
            "ORDER BY kind != 'prompt', line LIMIT 1",
            (session_id,),
        ).fetchone()
        last = db.execute(
            prompt_rows + "AND kind = 'prompt' AND text != '' ORDER BY line DESC LIMIT 1",
            (session_id,),
        ).fetchone()
        current = db.execute(
            "SELECT started_at, last_at, custom_title, ai_title FROM sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
        first_prompt = clean_line(first["text"], TITLE_LIMIT) if first else None
        db.execute(
            "UPDATE sessions SET started_at = ?, last_at = ?, messages = ?, prompts = ?, "
            "agents = ?, first_prompt = ?, last_prompt = ?, ingested_at = ? WHERE id = ?",
            (
                times["first"] or current["started_at"],
                times["last"] or current["last_at"],
                main["folded"],
                main["prompts"] or 0,
                agents,
                first_prompt,
                clean_line(last["text"], LAST_PROMPT_LIMIT) if last else None,
                stamp,
                session_id,
            ),
        )
        db.execute("DELETE FROM titles_fts WHERE session_id = ?", (session_id,))
        title = current["custom_title"] or current["ai_title"] or first_prompt
        if title:
            db.execute(
                "INSERT INTO titles_fts (session_id, title) VALUES (?, ?)", (session_id, title)
            )

    # --- Open sessions (PUT /sessions/open) ------------------------------------------

    def set_open(
        self, machine: str, session_ids: list[str], states: dict[str, str] | None = None
    ) -> list[str]:
        """Replaces the computer's open sessions and, when ``states`` is given, where its
        sessions stand; without it, the states reported before are kept."""
        stamp = iso(self.now())
        with self._lock, self._db:
            self._db.execute("DELETE FROM open_sessions WHERE machine = ?", (machine,))
            self._db.executemany(
                "INSERT INTO open_sessions (machine, session_id, opened_at) VALUES (?, ?, ?)",
                [(machine, session_id, stamp) for session_id in session_ids],
            )
            if states is not None:
                self._db.execute("DELETE FROM session_states WHERE machine = ?", (machine,))
                self._db.executemany(
                    "INSERT INTO session_states (machine, session_id, state, reported_at) "
                    "VALUES (?, ?, ?, ?)",
                    [(machine, sid, state, stamp) for sid, state in states.items()],
                )
        return session_ids

    def _states(self) -> dict[str, str]:
        """The state each session's own computer reported lately."""
        rows = self._db.execute(
            "SELECT t.session_id, t.state FROM session_states t JOIN sessions s "
            "ON s.id = t.session_id AND s.machine = t.machine WHERE t.reported_at >= ?",
            (iso(self.now() - STATE_LIFETIME),),
        ).fetchall()
        return {row["session_id"]: row["state"] for row in rows}

    def _open_ids(self) -> set[str]:
        cutoff = iso(self.now() - OPEN_LIFETIME)
        with self._db:
            if self.upkeep is not None:
                self.upkeep()
            self._db.execute(
                "DELETE FROM open_sessions WHERE opened_at < ? AND NOT EXISTS ("
                "SELECT 1 FROM sessions WHERE sessions.id = open_sessions.session_id "
                "AND sessions.ingested_at >= ?)",
                (cutoff, cutoff),
            )
        rows = self._db.execute(
            "SELECT DISTINCT o.session_id FROM open_sessions o JOIN sessions s "
            "ON s.id = o.session_id AND s.machine = o.machine"
        ).fetchall()
        # Driven from the app: a message waiting or running, or a run ended lately.
        driven = self._db.execute(
            "SELECT DISTINCT c.session_id FROM remote_commands c JOIN sessions s "
            "ON s.id = c.session_id AND s.machine = c.machine "
            "WHERE c.state IN ('queued', 'running') "
            "OR (c.state IN ('done', 'failed') AND c.finished_at >= ?)",
            (cutoff,),
        ).fetchall()
        return {row["session_id"] for row in rows} | {row["session_id"] for row in driven}

    def driven_from_app(self, session_id: str) -> bool:
        """Whether a message from the app ever went to this session (hub_sessions_remote)."""
        row = self._db.execute(
            "SELECT 1 FROM remote_commands WHERE session_id = ? AND state != 'canceled' LIMIT 1",
            (session_id,),
        ).fetchone()
        return row is not None

    # --- What the remote queue shares (hub_sessions_remote.py) -------------------------

    @property
    def db(self) -> sqlite3.Connection:
        return self._db

    @property
    def lock(self) -> threading.Lock:
        return self._lock

    # --- Reads (API §8.3) --------------------------------------------------------------

    def uploads(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute(
                "SELECT machine, last_upload_at FROM uploads ORDER BY last_upload_at DESC"
            ).fetchall()
        return [dict(row) for row in rows]

    def summaries(
        self, filters: Filters, limit: int, after: tuple[str, str] | None = None
    ) -> tuple[list[dict[str, Any]], tuple[str, str] | None]:
        """Newest ``last_at`` first; the second value is where the next page starts."""
        where, params = filters.sql()
        if after is not None:
            where += " AND (s.last_at < ? OR (s.last_at = ? AND s.id < ?))"
            params += [after[0], after[0], after[1]]
        with self._lock:
            open_ids = self._open_ids()
            states = self._states()
            rows = self._db.execute(
                f"SELECT {_SUMMARY_COLUMNS} FROM sessions s WHERE {where} "  # noqa: S608
                "ORDER BY s.last_at DESC, s.id DESC LIMIT ?",
                (*params, limit + 1),
            ).fetchall()
        space = self.space()
        page = [_summary(row, open_ids, states, space) for row in rows[:limit]]
        more = len(rows) > limit and page
        return page, ((page[-1]["last_at"], page[-1]["id"]) if more else None)

    def _summaries_of(self, session_ids: list[str]) -> dict[str, dict[str, Any]]:
        if not session_ids:
            return {}
        open_ids = self._open_ids()
        states = self._states()
        rows = self._db.execute(
            f"SELECT {_SUMMARY_COLUMNS} FROM sessions s "  # noqa: S608
            f"WHERE s.id IN ({_placeholders(session_ids)})",
            session_ids,
        ).fetchall()
        space = self.space()
        return {row["id"]: _summary(row, open_ids, states, space) for row in rows}

    def worked_in(self, limit: int = 200) -> list[tuple[str, list[str]]]:
        """The working folders of the latest sessions, each with the ``owner/name`` repos of
        the pull requests it opened: how a folder maps to its repos."""
        with self._lock:
            rows = self._db.execute(
                "SELECT cwd, prs FROM sessions WHERE cwd IS NOT NULL ORDER BY last_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        found = []
        for row in rows:
            prs = json.loads(row["prs"])
            repos = [
                p["repo"] for p in prs if isinstance(p, dict) and isinstance(p.get("repo"), str)
            ]
            found.append((row["cwd"], repos))
        return found

    def facets(self, zone: ZoneInfo) -> dict[str, Any]:
        with self._lock:
            repos = self._db.execute(
                "SELECT repo, COUNT(*) AS n FROM sessions WHERE repo IS NOT NULL "
                "GROUP BY repo ORDER BY n DESC, repo"
            ).fetchall()
            machines = self._db.execute(
                "SELECT DISTINCT machine FROM sessions ORDER BY machine"
            ).fetchall()
            totals = self._db.execute(
                "SELECT COUNT(*) AS n, MIN(started_at) AS since FROM sessions"
            ).fetchone()
        return {
            "repos": [{"repo": row["repo"], "sessions": row["n"]} for row in repos],
            "machines": [row["machine"] for row in machines],
            "indexed_since": _local_day(totals["since"], zone),
            "sessions": totals["n"],
        }

    def detail(self, session_id: str) -> dict[str, Any] | None:
        with self._lock:
            summary = self._summaries_of([session_id]).get(session_id)
            if summary is None:
                return None
            prompts = self._db.execute(
                "SELECT idx, ts, text FROM messages WHERE session_id = ? AND stream = 'main' "
                "AND kind = 'prompt' ORDER BY line",
                (session_id,),
            ).fetchall()
            agents = self._db.execute(
                "SELECT st.stream, st.agent_type, st.agent_description, "
                "(SELECT m.idx FROM messages m WHERE m.session_id = st.session_id "
                " AND m.stream = 'main' AND m.tool_id = st.tool_use_id LIMIT 1) AS launched, "
                "(SELECT COALESCE(MAX(m.idx) + 1, 0) FROM messages m "
                " WHERE m.session_id = st.session_id AND m.stream = st.stream) AS folded "
                "FROM streams st WHERE st.session_id = ? AND st.stream != 'main' "
                "ORDER BY launched IS NULL, launched, st.stream",
                (session_id,),
            ).fetchall()
        return {
            "session": summary,
            "outline": [
                {
                    "index": row["idx"],
                    "ts": row["ts"],
                    "text": clean_line(row["text"] or "", OUTLINE_LIMIT),
                }
                for row in prompts
            ],
            "agents": [
                {
                    "stream": row["stream"],
                    "type": row["agent_type"],
                    "description": row["agent_description"],
                    "launched_at_index": row["launched"],
                    "messages": row["folded"],
                }
                for row in agents
            ],
        }

    def messages(
        self,
        session_id: str,
        stream: str,
        anchor: tuple[str, int] | None,
        limit: int,
    ) -> dict[str, Any] | None:
        """A page of the stream's folded view: after, before or around an index."""
        with self._lock:
            known = self._db.execute(
                "SELECT 1 FROM sessions WHERE id = ? AND (? = 'main' OR EXISTS ("
                "SELECT 1 FROM streams WHERE session_id = ? AND stream = ?))",
                (session_id, stream, session_id, stream),
            ).fetchone()
            if known is None:
                return None
            total = self._db.execute(
                "SELECT COALESCE(MAX(idx) + 1, 0) AS n FROM messages "
                "WHERE session_id = ? AND stream = ?",
                (session_id, stream),
            ).fetchone()["n"]
            low, high = _window(anchor, limit)
            rows = self._db.execute(
                "SELECT idx, ts, role, kind, text, origin, images, tool_id, tool_name, "
                "tool_label, ok, duration_ms FROM messages WHERE session_id = ? "
                "AND stream = ? AND idx BETWEEN ? AND ? ORDER BY line",
                (session_id, stream, low, high),
            ).fetchall()
            tool_ids = [row["tool_id"] for row in rows if row["kind"] == "tool" and row["tool_id"]]
            launched = self._launched(session_id, tool_ids)
        folded = _folded(rows, launched)
        return {
            "messages": folded,
            "first_index": folded[0]["index"] if folded else None,
            "last_index": folded[-1]["index"] if folded else None,
            "total": total,
        }

    def _launched(self, session_id: str, tool_ids: list[str]) -> dict[str, dict[str, Any]]:
        if not tool_ids:
            return {}
        sql = (
            "SELECT stream, agent_type, agent_description, tool_use_id FROM streams "  # noqa: S608
            f"WHERE session_id = ? AND tool_use_id IN ({_placeholders(tool_ids)})"
        )
        rows = self._db.execute(sql, (session_id, *tool_ids)).fetchall()
        return {
            row["tool_use_id"]: {
                "stream": row["stream"],
                "type": row["agent_type"],
                "description": row["agent_description"],
            }
            for row in rows
        }

    def search(
        self, q: str, scope: str, filters: Filters, limit: int, offset: int
    ) -> dict[str, Any]:
        """Sessions ordered by their best hit (bm25), then recency; each with at most
        three hits, best first, shown in transcript order."""
        query = match_query(q)
        where, params = filters.sql()
        message_where, message_params = where, list(params)
        if filters.start is not None:
            message_where += " AND m.ts >= ?"
            message_params.append(filters.start)
        if filters.end is not None:
            message_where += " AND m.ts < ?"
            message_params.append(filters.end)
        by_messages = (
            "SELECT m.session_id AS id, s.last_at, MIN(messages_fts.rank) AS best, "  # noqa: S608
            "COUNT(*) AS hits FROM messages_fts JOIN messages m ON m.id = messages_fts.rowid "
            "JOIN sessions s ON s.id = m.session_id "
            f"WHERE messages_fts MATCH ? AND m.idx IS NOT NULL AND {message_where} "
            "GROUP BY m.session_id"
        )
        by_titles = (
            "SELECT s.id, s.last_at, MIN(titles_fts.rank) AS best FROM titles_fts "  # noqa: S608
            "JOIN sessions s ON s.id = titles_fts.session_id "
            f"WHERE titles_fts MATCH ? AND {where} GROUP BY s.id"
        )
        ranked: dict[str, list[Any]] = {}
        with self._lock:
            if scope in ("all", "messages"):
                for row in self._db.execute(by_messages, (query, *message_params)):
                    ranked[row["id"]] = [row["best"], row["hits"], row["last_at"]]
            if scope in ("all", "titles"):
                for row in self._db.execute(by_titles, (query, *params)):
                    score = row["best"] * TITLE_WEIGHT
                    entry = ranked.setdefault(row["id"], [score, 0, row["last_at"]])
                    entry[0] = min(entry[0], score)
            ordered = sorted(ranked, key=lambda sid: ranked[sid][2], reverse=True)
            ordered.sort(key=lambda sid: ranked[sid][0])
            page_ids = ordered[offset : offset + limit]
            summaries = self._summaries_of(page_ids)
            results = []
            for session_id in page_ids:
                hits = []
                if scope in ("all", "messages") and ranked[session_id][1]:
                    hits = self._hits(session_id, query, filters)
                results.append({"session": summaries[session_id], "hits": hits})
        more = offset + limit < len(ordered)
        return {
            "q": q,
            "total_messages": sum(entry[1] for entry in ranked.values()),
            "total_sessions": len(ranked),
            "results": results,
            "next_cursor": _encode_cursor({"offset": offset + limit}) if more else None,
        }

    def _hits(self, session_id: str, query: str, filters: Filters) -> list[dict[str, Any]]:
        extra, params = "", []
        if filters.start is not None:
            extra += " AND m.ts >= ?"
            params.append(filters.start)
        if filters.end is not None:
            extra += " AND m.ts < ?"
            params.append(filters.end)
        sql = (
            "SELECT m.idx, m.stream, m.role, m.ts, m.line, "  # noqa: S608
            "snippet(messages_fts, 0, ?, ?, '…', ?) AS snippet FROM messages_fts "
            "JOIN messages m ON m.id = messages_fts.rowid "
            "WHERE messages_fts MATCH ? AND m.session_id = ? AND m.idx IS NOT NULL"
            f"{extra} ORDER BY messages_fts.rank LIMIT ?"
        )
        values = (_HIT_OPEN, _HIT_CLOSE, SNIPPET_TOKENS, query, session_id, *params)
        rows = self._db.execute(sql, (*values, HITS_PER_SESSION)).fetchall()
        rows = sorted(rows, key=lambda row: (row["stream"] != MAIN, row["stream"], row["line"]))
        return [
            {
                "index": row["idx"],
                "stream": row["stream"],
                "role": row["role"],
                "ts": row["ts"],
                "snippet": _snippet(row["snippet"] or ""),
            }
            for row in rows
        ]


def _window(anchor: tuple[str, int] | None, limit: int) -> tuple[int, int]:
    if anchor is None:
        return 0, limit - 1
    where, index = anchor
    if where == "after":
        return index + 1, index + limit
    if where == "before":
        return max(0, index - limit), index - 1
    low = max(0, index - limit // 2)
    return low, low + limit - 1


def _folded(rows: list[sqlite3.Row], launched: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = []
    for row in rows:
        if messages and messages[-1]["index"] == row["idx"] and messages[-1]["kind"] == "tools":
            messages[-1]["tools"].append(_tool(row, launched))
            if messages[-1]["agent"] is None:
                messages[-1]["agent"] = messages[-1]["tools"][-1]["agent"]
            continue
        if row["kind"] == "tool":
            tool = _tool(row, launched)
            messages.append(
                {
                    "index": row["idx"],
                    "ts": row["ts"],
                    "role": "assistant",
                    "kind": "tools",
                    "text": None,
                    "origin": None,
                    "images": 0,
                    "tools": [tool],
                    "agent": tool["agent"],
                    "duration_ms": None,
                }
            )
            continue
        messages.append(
            {
                "index": row["idx"],
                "ts": row["ts"],
                "role": row["role"],
                "kind": row["kind"],
                "text": row["text"],
                "origin": row["origin"],
                "images": row["images"],
                "tools": None,
                "agent": None,
                "duration_ms": row["duration_ms"],
            }
        )
    return messages


def _tool(row: sqlite3.Row, launched: dict[str, dict[str, Any]]) -> dict[str, Any]:
    return {
        "name": row["tool_name"],
        "label": row["tool_label"],
        "ok": None if row["ok"] is None else bool(row["ok"]),
        "agent": launched.get(row["tool_id"]) if row["tool_id"] else None,
    }


# --- Routes ------------------------------------------------------------------------------

UploaderDevice = Annotated[Device, Depends(require_device("uploader"))]
AppDevice = Annotated[Device, Depends(require_device("app"))]


def session_store(request: Request) -> SessionStore:
    """The sessions' store; 404 while HUB_SESSIONS is off."""
    store: SessionStore | None = getattr(request.app.state, "hub_sessions", None)
    if store is None:
        raise not_found("Coding sessions are off on this hub (HUB_SESSIONS).")
    return store


def _sources(store: SessionStore) -> dict[str, Any]:
    return {"sessions": {"machines": store.uploads()}}


@router.post("/sessions/ingest")
async def ingest_sessions(request: Request, device: UploaderDevice) -> Response:
    body = await read_json(request, INGEST_LIMIT, INGEST_RAW_LIMIT)
    # Validation redacts every message, off the loop but holding the GIL in slices. A full
    # batch (2000 messages of 16 000 characters) costs about 1 s of CPU for plain prose,
    # 6 to 11 s when every message is a secret's name then blanks (3 to 5 ms each), and up
    # to about 160 s for the costliest shapes tests/test_redaction.py times (`curl -u a:b`
    # repeated, 80 ms a message; a strong name and an open bracket on every line, 75 ms):
    # linear, but a crafted batch is still slow.
    batch = await run_in_threadpool(parse_batch, body, device)
    try:
        done = await run_in_threadpool(session_store(request).ingest, batch)
    except OtherMachine:
        raise invalid("machine", "This session was uploaded by another computer.") from None
    except Gap as gap:
        raise HubError(
            409,
            "gap",
            f"The server holds this stream up to line {gap.expected}: resend from there.",
            extra={"expected_from_line": gap.expected},
        ) from None
    log.info(
        "Hub sessions: %s sent %d lines of %s (%s), up to line %d",
        batch.machine,
        done.stored,
        done.session_id,
        done.stream,
        done.next_line,
    )
    return respond(request, done.as_json())


@router.put("/sessions/open")
async def put_open_sessions(request: Request, device: UploaderDevice) -> Response:
    body = await read_json(request)
    machine = uploader_machine(body, device)
    ids = body.get("open")
    if not isinstance(ids, list) or len(ids) > MAX_OPEN:
        raise invalid("open", f"open is a list of at most {MAX_OPEN} session ids.")
    if not all(isinstance(value, str) and _INGEST_SESSION_ID.fullmatch(value) for value in ids):
        raise invalid("open", "open holds session ids.")
    unique = list(dict.fromkeys(ids))
    states = _reported_states(body.get("states"))
    stored = await run_in_threadpool(session_store(request).set_open, machine, unique, states)
    return respond(request, {"machine": machine, "open": stored})


def _reported_states(value: Any) -> dict[str, str] | None:
    """``states`` of PUT /sessions/open: where each session of the computer stands."""
    if value is None:
        return None
    if not isinstance(value, dict) or len(value) > MAX_STATES:
        raise invalid("states", f"states maps at most {MAX_STATES} session ids to a state.")
    for key, state in value.items():
        if not _INGEST_SESSION_ID.fullmatch(key) or state not in SESSION_STATES:
            raise invalid("states", f"states maps session ids to one of {SESSION_STATES}.")
    return dict(value)


@router.get("/sessions")
def list_sessions(request: Request, _: AppDevice) -> Response:
    filters = _filters(request)
    limit = _query_int(request, "limit", LIST_LIMIT[0], 1, LIST_LIMIT[1])
    assert limit is not None
    cursor = _decode_cursor(request)
    after = None
    if cursor is not None:
        if not (
            isinstance(cursor, list)
            and len(cursor) == 2
            and all(isinstance(part, str) for part in cursor)
        ):
            raise bad_request("This cursor is not one the server gave.")
        after = (cursor[0], cursor[1])
    store = session_store(request)
    page, next_after = store.summaries(filters, limit, after)
    return respond(
        request,
        {
            "sessions": page,
            "next_cursor": _encode_cursor(list(next_after)) if next_after else None,
            "sources": _sources(store),
        },
    )


@router.get("/sessions/facets")
def session_facets(request: Request, _: AppDevice) -> Response:
    return respond(request, session_store(request).facets(_zone(request)))


@router.get("/sessions/search")
def search_sessions(request: Request, _: AppDevice) -> Response:
    q = request.query_params.get("q", "")
    if not q.strip():
        raise invalid("q", "q is required.")
    if len(q) > QUERY_LIMIT:
        raise invalid("q", f"q is at most {QUERY_LIMIT} characters.")
    if not match_query(q):
        raise invalid("q", "q needs at least one letter or digit.")
    scope = _query_choice(request, "in", SEARCH_SCOPES, "all")
    filters = _filters(request)
    limit = _query_int(request, "limit", SEARCH_LIMIT[0], 1, SEARCH_LIMIT[1])
    assert limit is not None
    cursor = _decode_cursor(request)
    offset = 0
    if cursor is not None:
        value = cursor.get("offset") if isinstance(cursor, dict) else None
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise bad_request("This cursor is not one the server gave.")
        offset = value
    found = session_store(request).search(q.strip(), scope, filters, limit, offset)
    return respond(request, found)


@router.get("/sessions/{session_id}")
def get_session(session_id: str, request: Request, _: AppDevice) -> Response:
    detail = (
        session_store(request).detail(session_id) if _SESSION_ID.fullmatch(session_id) else None
    )
    if detail is None:
        raise not_found("No such session.")
    return respond(request, detail)


@router.get("/sessions/{session_id}/messages")
def get_session_messages(session_id: str, request: Request, _: AppDevice) -> Response:
    stream = request.query_params.get("stream", MAIN)
    anchors = [key for key in ("after", "before", "around") if key in request.query_params]
    if len(anchors) > 1:
        raise bad_request("Send one of after, before or around.")
    anchor = None
    if anchors:
        index = _query_int(request, anchors[0], None, 0, MAX_LINE)
        assert index is not None
        anchor = (anchors[0], index)
    limit = _query_int(request, "limit", MESSAGES_LIMIT[0], 1, MESSAGES_LIMIT[1])
    assert limit is not None
    page = None
    if _SESSION_ID.fullmatch(session_id) and _STREAM.fullmatch(stream):
        page = session_store(request).messages(session_id, stream, anchor, limit)
    if page is None:
        raise not_found("No such session or stream.")
    return respond(request, page)


def open_sessions(
    app: FastAPI, hub_dir: str, space: Callable[[], str] | None = None
) -> SessionStore:
    """Opens ``sessions.sqlite`` for the app's lifetime; ``space`` gives the sessions'
    space under the rule set of the moment."""
    store = SessionStore(Path(hub_dir) / "sessions.sqlite", space=space)
    app.state.hub_sessions = store
    return store
