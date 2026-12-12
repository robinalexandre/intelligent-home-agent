"""Driving a coding session from the app (docs/hub-api.md §8.4, docs/sessions.md).

The app sends a message to a session, or starts a new one on a computer; a runner on that
computer (clients/session_upload/session_remote.py) fetches it through a channel it opens
itself, runs Claude Code headless, relays its permission prompts and questions here, and
the reply comes back through the uploader like any transcript.

Three rules hold it:

- **Only the user's own request queues anything.** The routes that queue (send, start)
  take an ``app`` token only. No agent tool, chat, mail or page reaches them: nothing but
  this module's routes writes ``remote_commands``, and tests/test_hub_sessions_remote.py
  checks that no other module imports it.
- **Both switches on.** The hub's switch per computer (the app's) and the computer's own
  (``session_remote.py on``, a local file the hub never writes). A computer turned off
  in the app gets nothing; one turned off locally never asks.
- **A runner token reads its own queue and nothing else.** Kind ``runner``, bound to its
  machine; an ``uploader`` token never gets a command.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import re
import secrets
from datetime import datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from starlette.concurrency import run_in_threadpool

from lineup_agent.hub import (
    _MACHINE,
    ROUTE,
    HubError,
    bad_request,
    hub_store,
    idempotent,
    invalid,
    not_found,
    read_json,
    require_device,
    respond,
    visible,
)
from lineup_agent.hub_passkeys import positions_refusal
from lineup_agent.hub_push import Event
from lineup_agent.hub_sessions import (
    TITLE_LIMIT,
    SessionStore,
    clean_line,
    clean_text,
    session_store,
)
from lineup_agent.hub_store import Device, iso
from lineup_agent.i18n import strings

router = APIRouter(prefix=ROUTE, include_in_schema=False)

COMMAND_KINDS = ("send", "start")
STATES = ("queued", "running", "done", "failed", "canceled", "expired")
ACTIVE = ("queued", "running")
FINAL = ("done", "failed", "canceled", "expired")
HELD = ("open_in_terminal", "busy")
PERMISSION_MODES = ("default", "acceptEdits", "plan")
PROMPT_KINDS = ("permission", "question", "plan")
PROMPT_STATES = ("pending", "answered", "expired", "canceled")
DECISIONS = ("allow", "deny")
SCOPES = ("once", "session")
RISK_LEVELS = ("normal", "high")
MAX_REASONS = 5
MAX_SESSION_RULES = 10
# A prompt pushes once when it waited this long and no app read its session meanwhile.
PUSH_AFTER = 20.0
# An app that asked about a session within this long is looking at it.
WATCH_WINDOW = timedelta(seconds=30)
EVENTS = ("started", "progress", "activity", "done", "failed", "canceled")
ACTIVITY_KINDS = ("tool", "text", "turn_end")
# Items in one activity event, rows kept per command, and their sizes.
MAX_ACTIVITY_ITEMS = 50
MAX_ACTIVITY_ROWS = 300
ACTIVITY_TEXT_LIMIT = 4_000
ACTIVITY_LINE_LIMIT = 300
MAX_ACTIVITY_READ = 200
_ACTIVITY_KEY = re.compile(r"[A-Za-z0-9_:.-]{1,100}")
_DIGEST = re.compile(r"[0-9a-f]{64}")
RIGHT_SOURCES = ("project", "local", "runner")
RIGHT_KINDS = ("allow", "ask", "deny")
MAX_RULES = 200
MAX_HOOKS = 50
EVENT_LIMIT = 256 * 1024
COMPUTER = ("on", "off")

# A message waits this long for its computer by default, at most MAX_QUEUE_HOURS.
QUEUE_HOURS = 48
MAX_QUEUE_HOURS = 168
# A permission prompt or a question waits this long for the user, then is denied.
PROMPT_LIFETIME = timedelta(minutes=30)
# A run whose computer stopped reporting for this long failed.
LOST_AFTER = timedelta(hours=6)
# A running command its runner's poll leaves out after this long goes back to the queue:
# the runner restarted, and its next claim checks whether Claude already took the message.
CLAIM_GRACE = timedelta(minutes=2)
# Claims of one command at most; past them it failed.
MAX_ATTEMPTS = 3
# A command back in the queue waits at least this long for its computer.
REQUEUE_WAIT = timedelta(hours=1)
# Images sent with a message: a few, each within what Claude takes (5 MB in base64).
MAX_IMAGES = 4
MAX_IMAGE_BYTES = 3_750_000
IMAGE_TYPES = ("image/png", "image/jpeg", "image/gif", "image/webp")
SEND_LIMIT = 64 * 1024 + MAX_IMAGES * (MAX_IMAGE_BYTES // 3 + 1) * 4
# A runner that asked within this long is online.
ONLINE_WITHIN = timedelta(seconds=90)
# Finished commands and their prompts are forgotten after this long.
KEPT_FOR = timedelta(days=30)
MAX_WAIT = 25
MAX_TEXT = 20_000
MAX_REPOS = 100
MAX_LIST = 200
DETAIL_LIMIT = 500
PROMPT_DETAIL_LIMIT = 4_000
ANSWER_LIMIT = 1_000
MAX_QUESTIONS = 4
MAX_OPTIONS = 10

_SESSION = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_COMMAND_ID = re.compile(r"rc_[0-9a-f]{16}")
_PROMPT_ID = re.compile(r"rp_[0-9a-f]{16}")
_RUN_ID = re.compile(r"[A-Za-z0-9-]{8,64}")
REPO_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
# A plain branch name: no option, no range, no reflog, nothing git would refuse.
_BRANCH = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._/-]{0,199}")


def valid_branch(name: str) -> bool:
    """A branch the runner may check out: letters, digits and ``. _ / -``, never an option,
    ``..``, ``//``, a ``.lock`` part, nor a part starting with a dot."""
    if not _BRANCH.fullmatch(name) or ".." in name or "//" in name or name.endswith("/"):
        return False
    parts = name.split("/")
    return not any(p.startswith(".") or p.endswith(".lock") or not p for p in parts)


def _new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(8)}"


def _session_uuid() -> str:
    raw = bytearray(secrets.token_bytes(16))
    raw[6] = (raw[6] & 0x0F) | 0x40
    raw[8] = (raw[8] & 0x3F) | 0x80
    text = raw.hex()
    return f"{text[:8]}-{text[8:12]}-{text[12:16]}-{text[16:20]}-{text[20:]}"


# --- Request fields ----------------------------------------------------------------------


def _text(body: dict[str, Any], key: str = "text", limit: int = MAX_TEXT) -> str:
    """The user's message as typed: line breaks kept, invisible characters dropped."""
    value = body.get(key)
    if not isinstance(value, str):
        raise invalid(key, f"{key} is required.")
    text = visible(value).strip()
    if not text:
        raise invalid(key, f"{key} is required.")
    if len(text) > limit:
        raise invalid(key, f"{key} is at most {limit} characters.")
    return text


def _mode(body: dict[str, Any]) -> str:
    value = body.get("permission_mode", "default")
    if value not in PERMISSION_MODES:
        raise invalid("permission_mode", f"permission_mode is one of {PERMISSION_MODES}.")
    return value


def _hours(body: dict[str, Any]) -> int:
    value = body.get("expires_in_hours", QUEUE_HOURS)
    ok = isinstance(value, int) and not isinstance(value, bool)
    if not ok or not 1 <= value <= MAX_QUEUE_HOURS:
        raise invalid("expires_in_hours", f"expires_in_hours is 1 to {MAX_QUEUE_HOURS}.")
    return value


def _machine_name(value: Any, field: str = "machine") -> str:
    if not isinstance(value, str) or not _MACHINE.fullmatch(value):
        raise invalid(field, "machine is the computer's sync name, such as mac or windows.")
    return value


def _optional(body: dict[str, Any], key: str) -> str | None:
    value = body.get(key)
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise invalid(key, f"{key} must be a string.")
    return value


def _run_id(body: dict[str, Any]) -> str:
    value = body.get("run_id")
    if not isinstance(value, str) or not _RUN_ID.fullmatch(value):
        raise invalid("run_id", "run_id is 8 to 64 letters, digits or dashes.")
    return value


def image_type(data: bytes) -> str | None:
    """The image type its first bytes say, whatever the name or the declared type."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _attachments(body: dict[str, Any]) -> list[tuple[str, bytes]]:
    """The images of a message: base64, each a PNG, JPEG, GIF or WebP by its own bytes
    (the declared type must agree), at most MAX_IMAGES of MAX_IMAGE_BYTES each."""
    raw = body.get("attachments")
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > MAX_IMAGES:
        raise invalid("attachments", f"attachments holds at most {MAX_IMAGES} images.")
    kept = []
    for i, item in enumerate(raw):
        where = f"attachments[{i}]"
        if not isinstance(item, dict) or item.get("type") != "image":
            raise invalid(where, 'An attachment is {"type": "image", "media_type", "data"}.')
        declared, data = item.get("media_type"), item.get("data")
        if declared not in IMAGE_TYPES:
            raise invalid(where, f"media_type is one of {IMAGE_TYPES}.")
        if not isinstance(data, str) or len(data) > (MAX_IMAGE_BYTES // 3 + 1) * 4:
            raise invalid(where, f"An image is at most {MAX_IMAGE_BYTES} bytes.")
        try:
            decoded = base64.b64decode(data, validate=True)
        except (binascii.Error, ValueError):
            raise invalid(where, "data is the image in base64.") from None
        if not decoded or len(decoded) > MAX_IMAGE_BYTES:
            raise invalid(where, f"An image is 1 to {MAX_IMAGE_BYTES} bytes.")
        if image_type(decoded) != declared:
            raise invalid(where, "The image's bytes are not the media_type it says.")
        kept.append((declared, decoded))
    return kept


# --- The queue ---------------------------------------------------------------------------


class Refused(Exception):
    """A request the queue cannot take: ``status``, ``code`` and a sentence for the app."""

    def __init__(self, status: int, code: str, detail: str, field: str | None = None):
        super().__init__(detail)
        self.status, self.code, self.detail, self.field = status, code, detail, field

    def error(self) -> HubError:
        return HubError(self.status, self.code, self.detail, field=self.field)


def _repos(raw: str | None) -> list[dict[str, Any]]:
    try:
        value = json.loads(raw or "[]")
    except ValueError:
        return []
    return value if isinstance(value, list) else []


class RemoteQueue:
    """The remote queue over the sessions' database (``sessions.sqlite``)."""

    def __init__(self, store: SessionStore) -> None:
        self.store = store
        # When an app last asked about each session (prompts, commands, activity): a prompt
        # nobody is looking at pushes.
        self.watched: dict[str, datetime] = {}
        # The sessions' own reads expire the queue first: a start that never ran leaves
        # the list, a message past its time stops marking its session open.
        store.upkeep = self._expire

    @property
    def now(self) -> datetime:
        return self.store.now()

    # --- Upkeep ----------------------------------------------------------------------

    def _expire(self) -> None:
        """Queued commands past their time expire, prompts nobody answered expire, runs whose
        computer went quiet fail, and what ended long ago is forgotten. Called by every
        route, under the lock."""
        db, now = self.store.db, self.now
        stamp = iso(now)
        expired = db.execute(
            "SELECT id, kind, session_id, attempts FROM remote_commands "
            "WHERE state = 'queued' AND expires_at < ?",
            (stamp,),
        ).fetchall()
        for row in expired:
            why = (
                "Its computer did not come back in time; Claude may have taken it."
                if row["attempts"]
                else "Not delivered in time."
            )
            self._finish(row["id"], "expired", why, stamp)
            if row["kind"] == "start":
                self._drop_placeholder(row["session_id"])
        lost = db.execute(
            "SELECT id FROM remote_commands WHERE state = 'running' AND seen_at < ?",
            (iso(now - LOST_AFTER),),
        ).fetchall()
        for row in lost:
            self._finish(row["id"], "failed", "The computer stopped reporting.", stamp)
        db.execute(
            "UPDATE remote_prompts SET state = 'expired' WHERE state = 'pending' "
            "AND expires_at < ?",
            (stamp,),
        )
        old = iso(now - KEPT_FOR)
        for table in ("remote_prompts", "remote_activity"):
            db.execute(
                f"DELETE FROM {table} WHERE command_id IN (SELECT id FROM "  # noqa: S608
                "remote_commands WHERE state IN ('done', 'failed', 'canceled', 'expired') "
                "AND finished_at < ?)",
                (old,),
            )
        db.execute(
            "DELETE FROM remote_commands WHERE state IN ('done', 'failed', 'canceled', "
            "'expired') AND finished_at < ?",
            (old,),
        )

    def _finish(self, command_id: str, state: str, detail: str | None, stamp: str) -> None:
        """Ends a command; the message it carried is not kept past its run."""
        self.store.db.execute(
            "UPDATE remote_commands SET state = ?, finished_at = ?, text = NULL, held = NULL, "
            "detail = COALESCE(?, detail) WHERE id = ?",
            (state, stamp, detail, command_id),
        )
        self.store.db.execute("DELETE FROM remote_attachments WHERE command_id = ?", (command_id,))
        self.store.db.execute(
            "UPDATE remote_prompts SET state = 'canceled' WHERE command_id = ? "
            "AND state = 'pending'",
            (command_id,),
        )

    def _requeue(self, row: Any, stamp: str) -> None:
        """A run its computer no longer runs goes back to the queue under the same message
        uuid: the next claim looks for that uuid in the session's transcript first, so a
        message Claude already took is never sent twice. Failed past MAX_ATTEMPTS."""
        if row["stop_requested"]:
            self._finish(row["id"], "canceled", "Stopped from the app.", stamp)
            return
        if row["attempts"] >= MAX_ATTEMPTS:
            self._finish(row["id"], "failed", "The computer no longer runs it.", stamp)
            return
        expires = max(row["expires_at"], iso(self.now + REQUEUE_WAIT))
        self.store.db.execute(
            "UPDATE remote_commands SET state = 'queued', run_id = NULL, held = NULL, "
            "expires_at = ?, detail = ? WHERE id = ?",
            (expires, "Its computer's runner restarted: checking what Claude took.", row["id"]),
        )
        self.store.db.execute(
            "UPDATE remote_prompts SET state = 'canceled' WHERE command_id = ? "
            "AND state = 'pending'",
            (row["id"],),
        )

    def _drop_placeholder(self, session_id: str) -> None:
        """A session started from the app that never ran leaves no empty row behind."""
        db = self.store.db
        if db.execute(
            "SELECT 1 FROM messages WHERE session_id = ? UNION SELECT 1 FROM streams "
            "WHERE session_id = ? LIMIT 1",
            (session_id, session_id),
        ).fetchone():
            return
        others = db.execute(
            "SELECT 1 FROM remote_commands WHERE session_id = ? AND state IN ('queued', "
            "'running') LIMIT 1",
            (session_id,),
        ).fetchone()
        if others:
            return
        db.execute("DELETE FROM sessions WHERE id = ? AND messages = 0", (session_id,))
        db.execute("DELETE FROM titles_fts WHERE session_id = ?", (session_id,))

    def _locked(self, work: Any) -> Any:
        with self.store.lock, self.store.db:
            self._expire()
            return work()

    # --- Machines --------------------------------------------------------------------

    def _machine_row(self, machine: str) -> Any:
        return self.store.db.execute(
            "SELECT * FROM remote_machines WHERE machine = ?", (machine,)
        ).fetchone()

    def _machine_json(self, machine: str, row: Any, runners: set[str]) -> dict[str, Any]:
        last = row["last_poll_at"] if row else None
        online = bool(last) and last >= iso(self.now - ONLINE_WITHIN)
        enabled = bool(row and row["enabled"])
        computer = row["computer"] if row else None
        return {
            "machine": machine,
            "enabled": enabled,
            "computer": computer,
            "runner": machine in runners,
            "online": online and machine in runners,
            "last_poll_at": last,
            "repos": _repos(row["repos"]) if row else [],
            "coder": bool(row and row["coder"]),
            "runner_version": row["runner_version"] if row else None,
            "ready": enabled and computer == "on" and machine in runners,
        }

    def machines(self, runners: set[str], known: set[str]) -> list[dict[str, Any]]:
        def work() -> list[dict[str, Any]]:
            rows = {
                row["machine"]: row
                for row in self.store.db.execute("SELECT * FROM remote_machines").fetchall()
            }
            names = sorted(set(rows) | runners | known)
            return [self._machine_json(name, rows.get(name), runners) for name in names]

        return self._locked(work)

    def set_enabled(
        self, machine: str, enabled: bool, by: str, runners: set[str]
    ) -> dict[str, Any]:
        def work() -> dict[str, Any]:
            db, stamp = self.store.db, iso(self.now)
            db.execute(
                "INSERT INTO remote_machines (machine, enabled, changed_at, changed_by) "
                "VALUES (?, ?, ?, ?) ON CONFLICT (machine) DO UPDATE SET "
                "enabled = excluded.enabled, changed_at = excluded.changed_at, "
                "changed_by = excluded.changed_by",
                (machine, int(enabled), stamp, by),
            )
            if not enabled:
                self._stop_all(machine, "Turned off in the app.", stamp)
            return self._machine_json(machine, self._machine_row(machine), runners)

        return self._locked(work)

    def _stop_all(self, machine: str, why: str, stamp: str) -> None:
        db = self.store.db
        queued = db.execute(
            "SELECT id, kind, session_id FROM remote_commands WHERE machine = ? "
            "AND state = 'queued'",
            (machine,),
        ).fetchall()
        for row in queued:
            self._finish(row["id"], "canceled", why, stamp)
            if row["kind"] == "start":
                self._drop_placeholder(row["session_id"])
        db.execute(
            "UPDATE remote_commands SET stop_requested = 1 WHERE machine = ? AND state = 'running'",
            (machine,),
        )

    def _ready(self, machine: str, runners: set[str]) -> Any:
        row = self._machine_row(machine)
        if not row or not row["enabled"]:
            raise Refused(409, "remote_off", f"Turn on sessions from the app for {machine}.")
        if machine not in runners:
            raise Refused(409, "no_runner", f"{machine} has no session runner paired.")
        if row["computer"] == "off":
            raise Refused(409, "computer_off", f"{machine} turned sessions from the app off.")
        return row

    # --- The app's requests ----------------------------------------------------------

    def send(
        self,
        session_id: str,
        text: str,
        mode: str,
        hours: int,
        by: str,
        runners: set[str],
        images: list[tuple[str, bytes]] | None = None,
        now: bool = False,
    ) -> dict[str, Any]:
        def work() -> dict[str, Any]:
            row = self.store.db.execute(
                "SELECT machine FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
            if row is None:
                raise Refused(404, "not_found", "No such session.")
            machine = row["machine"]
            self._ready(machine, runners)
            return self._add(
                machine, "send", session_id, None, None, text, mode, hours, by, images, now
            )

        return self._locked(work)

    def start(
        self,
        machine: str,
        repo: str | None,
        branch: str | None,
        text: str,
        mode: str,
        hours: int,
        by: str,
        runners: set[str],
        images: list[tuple[str, bytes]] | None = None,
    ) -> dict[str, Any]:
        def work() -> dict[str, Any]:
            row = self._ready(machine, runners)
            offered = {r.get("id") for r in _repos(row["repos"]) if isinstance(r, dict)}
            if repo is not None and repo not in offered:
                raise Refused(422, "invalid", f"{machine} does not offer {repo}.", "repo")
            if repo is None and not offered:
                raise Refused(409, "no_repo", f"{machine} offers no folder to start in yet.")
            session_id = _session_uuid()
            self._placeholder(session_id, machine, repo, branch, text)
            return self._add(
                machine, "start", session_id, repo, branch, text, mode, hours, by, images
            )

        return self._locked(work)

    def _placeholder(
        self, session_id: str, machine: str, repo: str | None, branch: str | None, text: str
    ) -> None:
        """The new session listed at once, open, before its computer even runs it; the
        uploader's first batch fills it in (it comes from the same computer)."""
        stamp = iso(self.now)
        first = clean_line(text, TITLE_LIMIT) or None
        self.store.db.execute(
            "INSERT INTO sessions (id, machine, repo, branch, kind, first_prompt, last_prompt, "
            "started_at, last_at, created_at, ingested_at) "
            "VALUES (?, ?, ?, ?, 'interactive', ?, ?, ?, ?, ?, ?)",
            (session_id, machine, repo, branch, first, first, stamp, stamp, stamp, stamp),
        )
        if first:
            self.store.db.execute(
                "INSERT INTO titles_fts (session_id, title) VALUES (?, ?)", (session_id, first)
            )

    def _add(
        self,
        machine: str,
        kind: str,
        session_id: str,
        repo: str | None,
        branch: str | None,
        text: str,
        mode: str,
        hours: int,
        by: str,
        images: list[tuple[str, bytes]] | None = None,
        send_now: bool = False,
    ) -> dict[str, Any]:
        command_id, now = _new_id("rc"), self.now
        images = images or []
        listed = [{"type": "image", "media_type": t, "bytes": len(d)} for t, d in images]
        self.store.db.execute(
            "INSERT INTO remote_commands (id, machine, kind, session_id, repo, branch, text, "
            "permission_mode, state, created_at, created_by, expires_at, message_uuid, "
            "send_now, attachments) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?, ?, ?, ?, ?)",
            (
                command_id,
                machine,
                kind,
                session_id,
                repo,
                branch,
                text,
                mode,
                iso(now),
                by,
                iso(now + timedelta(hours=hours)),
                _session_uuid(),
                int(send_now),
                json.dumps(listed),
            ),
        )
        for index, (media_type, data) in enumerate(images):
            self.store.db.execute(
                "INSERT INTO remote_attachments (command_id, idx, media_type, data) "
                "VALUES (?, ?, ?, ?)",
                (command_id, index, media_type, data),
            )
        self.store.db.execute(
            "UPDATE sessions SET kind = 'interactive' WHERE id = ?", (session_id,)
        )
        return self._command_json(self._command(command_id))

    def _command(self, command_id: str) -> Any:
        return self.store.db.execute(
            "SELECT * FROM remote_commands WHERE id = ?", (command_id,)
        ).fetchone()

    def _command_json(self, row: Any) -> dict[str, Any]:
        pending = self.store.db.execute(
            "SELECT * FROM remote_prompts WHERE command_id = ? AND state = 'pending' "
            "ORDER BY created_at LIMIT 1",
            (row["id"],),
        ).fetchone()
        return {
            "id": row["id"],
            "machine": row["machine"],
            "kind": row["kind"],
            "session_id": row["session_id"],
            "repo": row["repo"],
            "branch": row["branch"],
            "permission_mode": row["permission_mode"],
            "text": row["text"],
            "state": row["state"],
            "held": row["held"],
            "stop_requested": bool(row["stop_requested"]),
            "created_at": row["created_at"],
            "expires_at": row["expires_at"],
            "started_at": row["started_at"],
            "finished_at": row["finished_at"],
            "detail": row["detail"],
            "prompt": _prompt_json(pending) if pending else None,
            "now": bool(row["send_now"]),
            "attachments": _listed(row),
            "attempts": row["attempts"],
        }

    def commands(
        self, session_id: str | None, machine: str | None, active: bool, limit: int
    ) -> list[dict[str, Any]]:
        def work() -> list[dict[str, Any]]:
            clauses, params = ["1"], []
            if session_id:
                clauses.append("session_id = ?")
                params.append(session_id)
            if machine:
                clauses.append("machine = ?")
                params.append(machine)
            if active:
                clauses.append("state IN ('queued', 'running')")
            rows = self.store.db.execute(
                f"SELECT * FROM remote_commands WHERE {' AND '.join(clauses)} "  # noqa: S608
                "ORDER BY created_at DESC, id DESC LIMIT ?",
                (*params, limit),
            ).fetchall()
            return [self._command_json(row) for row in rows]

        return self._locked(work)

    def command(self, command_id: str) -> dict[str, Any] | None:
        def work() -> dict[str, Any] | None:
            row = self._command(command_id)
            return self._command_json(row) if row else None

        return self._locked(work)

    def cancel(self, command_id: str) -> dict[str, Any]:
        def work() -> dict[str, Any]:
            row = self._command(command_id)
            if row is None:
                raise Refused(404, "not_found", "No such command.")
            if row["state"] == "queued":
                self._finish(command_id, "canceled", "Canceled in the app.", iso(self.now))
                if row["kind"] == "start":
                    self._drop_placeholder(row["session_id"])
            elif row["state"] == "running":
                self.store.db.execute(
                    "UPDATE remote_commands SET stop_requested = 1 WHERE id = ?", (command_id,)
                )
            else:
                raise Refused(409, "finished", "This command already ended.")
            return self._command_json(self._command(command_id))

        return self._locked(work)

    def prompts(self, state: str | None, session_id: str | None) -> list[dict[str, Any]]:
        def work() -> list[dict[str, Any]]:
            clauses, params = ["1"], []
            if state:
                clauses.append("state = ?")
                params.append(state)
            if session_id:
                clauses.append("session_id = ?")
                params.append(session_id)
            rows = self.store.db.execute(
                f"SELECT * FROM remote_prompts WHERE {' AND '.join(clauses)} "  # noqa: S608
                "ORDER BY created_at DESC LIMIT ?",
                (*params, MAX_LIST),
            ).fetchall()
            return [_prompt_json(row) for row in rows]

        return self._locked(work)

    def watch(self, session_id: str) -> None:
        """An app asked about this session now."""
        self.watched[session_id] = self.now
        if len(self.watched) > 1000:
            cutoff = self.now - WATCH_WINDOW
            self.watched = {k: v for k, v in self.watched.items() if v >= cutoff}

    def unseen(self, prompt_id: str) -> dict[str, Any] | None:
        """The prompt to push now, once: still pending, never pushed, and no app asked
        about its session within WATCH_WINDOW. Marks it pushed."""

        def work() -> dict[str, Any] | None:
            db = self.store.db
            row = db.execute("SELECT * FROM remote_prompts WHERE id = ?", (prompt_id,)).fetchone()
            if row is None or row["state"] != "pending" or row["pushed_at"]:
                return None
            seen = self.watched.get(row["session_id"])
            if seen is not None and seen >= self.now - WATCH_WINDOW:
                return None
            db.execute(
                "UPDATE remote_prompts SET pushed_at = ? WHERE id = ?", (iso(self.now), prompt_id)
            )
            session = db.execute(
                "SELECT repo, worktree, branch, cwd, custom_title, ai_title, first_prompt "
                "FROM sessions WHERE id = ?",
                (row["session_id"],),
            ).fetchone()
            found = _prompt_json(row)
            # What the space rule reads of the session (its repository, folder, title).
            found["session"] = {k: session[k] for k in session.keys()} if session else {}
            return found

        return self._locked(work)

    def answer(
        self,
        prompt_id: str,
        decision: str,
        message: str | None,
        answers: dict[str, Any] | None,
        by: str,
        scope: str | None = None,
        digest: str | None = None,
    ) -> dict[str, Any]:
        def work() -> dict[str, Any]:
            db = self.store.db
            row = db.execute("SELECT * FROM remote_prompts WHERE id = ?", (prompt_id,)).fetchone()
            if row is None:
                raise Refused(404, "not_found", "No such prompt.")
            if row["state"] != "pending":
                code = "answered" if row["state"] == "answered" else row["state"]
                raise Refused(409, code, f"This prompt is {row['state']}.")
            kept = None
            if row["kind"] == "question" and decision == "allow":
                _check_answers(answers, json.loads(row["questions"] or "[]"))
                kept = answers
            if scope == "session" and (
                decision != "allow" or not _loads(row["session_rules"]) or not row["session_digest"]
            ):
                raise Refused(
                    422,
                    "invalid",
                    "Always for this session is an allow, for a prompt that offers it.",
                    "scope",
                )
            if scope == "session" and digest != row["session_digest"]:
                # The app confirms the very rules it showed.
                raise Refused(
                    422,
                    "invalid",
                    "session_digest is the prompt's own: the rules shown.",
                    "session_digest",
                )
            db.execute(
                "UPDATE remote_prompts SET state = 'answered', decision = ?, message = ?, "
                "answers = ?, answered_at = ?, answered_by = ?, scope = ? WHERE id = ?",
                (
                    decision,
                    message,
                    json.dumps(kept) if kept is not None else None,
                    iso(self.now),
                    by,
                    scope if decision == "allow" else None,
                    prompt_id,
                ),
            )
            return _prompt_json(
                db.execute("SELECT * FROM remote_prompts WHERE id = ?", (prompt_id,)).fetchone()
            )

        return self._locked(work)

    # --- The runner's requests -------------------------------------------------------

    def poll(self, machine: str, report: dict[str, Any]) -> dict[str, Any]:
        def work() -> dict[str, Any]:
            db, stamp = self.store.db, iso(self.now)
            db.execute(
                "INSERT INTO remote_machines (machine, computer, repos, runner_version, coder, "
                "last_poll_at) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (machine) DO UPDATE SET "
                "computer = excluded.computer, repos = excluded.repos, "
                "runner_version = excluded.runner_version, coder = excluded.coder, "
                "last_poll_at = excluded.last_poll_at",
                (
                    machine,
                    report["computer"],
                    json.dumps(report["repos"]),
                    report["version"],
                    int(report["coder"]),
                    stamp,
                ),
            )
            running = report["running"]
            if running:
                db.execute(
                    f"UPDATE remote_commands SET seen_at = ? WHERE machine = ? "  # noqa: S608
                    f"AND state = 'running' AND id IN ({', '.join('?' for _ in running)})",
                    (stamp, machine, *running),
                )
            # A run its computer no longer runs (the runner restarted, or never got the
            # answer to its claim) ended there; the grace covers a claim and the next poll.
            # Only a runner's loop says what runs; a switch said by hand leaves it out.
            forgotten = []
            if report["runs_listed"]:
                forgotten = db.execute(
                    "SELECT * FROM remote_commands WHERE machine = ? AND state = 'running' "
                    "AND started_at < ?",
                    (machine, iso(self.now - CLAIM_GRACE)),
                ).fetchall()
            for lost in forgotten:
                if lost["id"] not in running:
                    self._requeue(lost, stamp)
            db.execute(
                "UPDATE remote_commands SET held = NULL WHERE machine = ? AND state = 'queued'",
                (machine,),
            )
            for command_id, why in report["held"].items():
                db.execute(
                    "UPDATE remote_commands SET held = ? WHERE id = ? AND machine = ? "
                    "AND state = 'queued'",
                    (why, command_id, machine),
                )
            row = self._machine_row(machine)
            enabled = bool(row["enabled"])
            stop = [
                r["id"]
                for r in db.execute(
                    "SELECT id FROM remote_commands WHERE machine = ? AND state = 'running' "
                    "AND stop_requested = 1",
                    (machine,),
                ).fetchall()
            ]
            commands: list[dict[str, Any]] = []
            if enabled and report["computer"] == "on":
                rows = db.execute(
                    "SELECT * FROM remote_commands WHERE machine = ? AND state = 'queued' "
                    "ORDER BY created_at, id LIMIT 20",
                    (machine,),
                ).fetchall()
                commands = [_runner_command(r) for r in rows]
            return {"enabled": enabled, "commands": commands, "stop": stop}

        return self._locked(work)

    def _own(self, machine: str, command_id: str) -> Any:
        row = self._command(command_id)
        if row is None or row["machine"] != machine:
            raise Refused(404, "not_found", "No such command for this computer.")
        return row

    def claim(self, machine: str, command_id: str, run_id: str) -> dict[str, Any]:
        """Once per command: a second claim with the same ``run_id`` answers the same, any
        other is refused, so a replayed or doubled delivery never runs twice."""

        def work() -> dict[str, Any]:
            row = self._own(machine, command_id)
            if row["state"] == "running" and row["run_id"] == run_id:
                return _runner_command(row, self._images(command_id))
            if row["state"] != "queued":
                raise Refused(409, "not_queued", f"This command is {row['state']}.")
            machine_row = self._machine_row(machine)
            if not machine_row or not machine_row["enabled"]:
                raise Refused(409, "remote_off", "Turned off in the app.")
            if machine_row["computer"] != "on":
                raise Refused(409, "computer_off", "Turned off on this computer.")
            stamp = iso(self.now)
            self.store.db.execute(
                "UPDATE remote_commands SET state = 'running', run_id = ?, started_at = ?, "
                "seen_at = ?, held = NULL, attempts = attempts + 1, "
                "message_uuid = COALESCE(message_uuid, ?) WHERE id = ? AND state = 'queued'",
                (run_id, stamp, stamp, _session_uuid(), command_id),
            )
            return _runner_command(self._command(command_id), self._images(command_id))

        return self._locked(work)

    def _images(self, command_id: str) -> list[dict[str, Any]]:
        rows = self.store.db.execute(
            "SELECT media_type, data FROM remote_attachments WHERE command_id = ? ORDER BY idx",
            (command_id,),
        ).fetchall()
        return [
            {
                "type": "image",
                "media_type": row["media_type"],
                "data": base64.b64encode(row["data"]).decode("ascii"),
            }
            for row in rows
        ]

    def _running(self, machine: str, command_id: str, run_id: str) -> Any:
        row = self._own(machine, command_id)
        if row["run_id"] != run_id:
            raise Refused(409, "not_yours", "Another run holds this command.")
        return row

    def event(
        self,
        machine: str,
        command_id: str,
        run_id: str,
        event: str,
        detail: str | None,
        rights: dict[str, Any] | None = None,
        items: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        def work() -> dict[str, Any]:
            row = self._running(machine, command_id, run_id)
            stamp = iso(self.now)
            if items and row["state"] == "running":
                self._add_activity(row, items, stamp)
            if rights is not None and row["state"] == "running":
                self.store.db.execute(
                    "INSERT INTO session_rights (session_id, machine, command_id, reported_at, "
                    "rights) VALUES (?, ?, ?, ?, ?) ON CONFLICT (session_id) DO UPDATE SET "
                    "machine = excluded.machine, command_id = excluded.command_id, "
                    "reported_at = excluded.reported_at, rights = excluded.rights",
                    (row["session_id"], machine, command_id, stamp, json.dumps(rights)),
                )
            if row["state"] != "running":
                if event in FINAL and row["state"] == event:
                    return {"state": row["state"], "stop": False}
                if row["state"] == "failed" and event in ("done", "failed", "canceled"):
                    # Reported lost while the computer slept: its own word wins.
                    self._finish(command_id, event, detail, stamp)
                    return {"state": event, "stop": False}
                raise Refused(409, "finished", "This command already ended.")
            if event in ("started", "progress", "activity"):
                self.store.db.execute(
                    "UPDATE remote_commands SET seen_at = ?, detail = COALESCE(?, detail) "
                    "WHERE id = ?",
                    (stamp, detail, command_id),
                )
            else:
                self._finish(command_id, event, detail, stamp)
            after = self._command(command_id)
            return {"state": after["state"], "stop": bool(after["stop_requested"])}

        return self._locked(work)

    def _add_activity(self, row: Any, items: list[dict[str, Any]], stamp: str) -> None:
        """A run's activity kept for the app: tool lines and turn ends as they come, a
        reply's text replaced under its key (a new ``seq`` each time, so a reader after the
        old one sees it again), the oldest rows past MAX_ACTIVITY_ROWS per command left out."""
        db = self.store.db
        for item in items:
            if item["kind"] == "text":
                db.execute(
                    "DELETE FROM remote_activity WHERE command_id = ? AND key = ?",
                    (row["id"], item["key"]),
                )
            db.execute(
                "INSERT INTO remote_activity (command_id, session_id, machine, kind, tool, key, "
                "text, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    row["id"],
                    row["session_id"],
                    row["machine"],
                    item["kind"],
                    item.get("tool"),
                    item.get("key"),
                    item.get("text"),
                    stamp,
                ),
            )
        db.execute(
            "DELETE FROM remote_activity WHERE command_id = ? AND seq NOT IN (SELECT seq FROM "
            "remote_activity WHERE command_id = ? ORDER BY seq DESC LIMIT ?)",
            (row["id"], row["id"], MAX_ACTIVITY_ROWS),
        )

    def activity(self, session_id: str, after: int) -> dict[str, Any] | None:
        """What runs from the app did in a session after ``after`` (oldest first, at most
        MAX_ACTIVITY_READ); from 0, the latest ones. None for an unknown session."""

        def work() -> dict[str, Any] | None:
            db = self.store.db
            if db.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,)).fetchone() is None:
                return None
            if after > 0:
                rows = db.execute(
                    "SELECT * FROM remote_activity WHERE session_id = ? AND seq > ? "
                    "ORDER BY seq LIMIT ?",
                    (session_id, after, MAX_ACTIVITY_READ),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM (SELECT * FROM remote_activity WHERE session_id = ? "
                    "ORDER BY seq DESC LIMIT ?) ORDER BY seq",
                    (session_id, MAX_ACTIVITY_READ),
                ).fetchall()
            running = db.execute(
                "SELECT 1 FROM remote_commands WHERE session_id = ? AND state IN "
                "('queued', 'running') LIMIT 1",
                (session_id,),
            ).fetchone()
            return {
                "items": [
                    {
                        "seq": r["seq"],
                        "command_id": r["command_id"],
                        "kind": r["kind"],
                        "tool": r["tool"],
                        "key": r["key"],
                        "text": r["text"],
                        "at": r["created_at"],
                    }
                    for r in rows
                ],
                "last": rows[-1]["seq"] if rows else after,
                "active": running is not None,
            }

        return self._locked(work)

    def add_prompt(
        self, machine: str, command_id: str, run_id: str, prompt: dict[str, Any]
    ) -> dict[str, Any]:
        def work() -> dict[str, Any]:
            row = self._running(machine, command_id, run_id)
            if row["state"] != "running":
                raise Refused(409, "finished", "This command already ended.")
            prompt_id, now = _new_id("rp"), self.now
            self.store.db.execute(
                "INSERT INTO remote_prompts (id, command_id, session_id, machine, kind, tool, "
                "summary, detail, questions, state, created_at, expires_at, risk, "
                "session_rules, session_digest) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?)",
                (
                    prompt_id,
                    command_id,
                    row["session_id"],
                    machine,
                    prompt["kind"],
                    prompt["tool"],
                    prompt["summary"],
                    prompt["detail"],
                    json.dumps(prompt["questions"]) if prompt["questions"] is not None else None,
                    iso(now),
                    iso(now + PROMPT_LIFETIME),
                    json.dumps(prompt["risk"]),
                    json.dumps(prompt["session_rules"]),
                    prompt["session_digest"],
                ),
            )
            self.store.db.execute(
                "UPDATE remote_commands SET seen_at = ? WHERE id = ?", (iso(now), command_id)
            )
            return _prompt_json(
                self.store.db.execute(
                    "SELECT * FROM remote_prompts WHERE id = ?", (prompt_id,)
                ).fetchone()
            )

        return self._locked(work)

    def rights(self, session_id: str) -> dict[str, Any] | None:
        """The rights its latest run from the app reported; None for an unknown session."""

        def work() -> dict[str, Any] | None:
            db = self.store.db
            if db.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,)).fetchone() is None:
                return None
            row = db.execute(
                "SELECT * FROM session_rights WHERE session_id = ?", (session_id,)
            ).fetchone()
            return {
                "session_id": session_id,
                "machine": row["machine"] if row else None,
                "command_id": row["command_id"] if row else None,
                "reported_at": row["reported_at"] if row else None,
                "rights": json.loads(row["rights"]) if row else None,
            }

        return self._locked(work)

    def runner_prompt(self, machine: str, prompt_id: str) -> dict[str, Any]:
        def work() -> dict[str, Any]:
            row = self.store.db.execute(
                "SELECT * FROM remote_prompts WHERE id = ? AND machine = ?", (prompt_id, machine)
            ).fetchone()
            if row is None:
                raise Refused(404, "not_found", "No such prompt for this computer.")
            return _prompt_json(row)

        return self._locked(work)


def _loads(raw: str | None) -> Any:
    try:
        return json.loads(raw) if raw else None
    except ValueError:
        return None


def _prompt_json(row: Any) -> dict[str, Any]:
    answers = json.loads(row["answers"]) if row["answers"] else None
    risk = _loads(row["risk"])
    risk = risk if isinstance(risk, dict) else {"level": "normal", "reasons": []}
    rules = _loads(row["session_rules"])
    return {
        "risk": risk,
        # What the app preselects: Deny for a risky prompt, Allow otherwise.
        "default_decision": "deny" if risk.get("level") == "high" else "allow",
        "session_rules": rules if isinstance(rules, list) else [],
        "session_digest": row["session_digest"],
        "scope": row["scope"],
        "pushed": bool(row["pushed_at"]),
        "id": row["id"],
        "command_id": row["command_id"],
        "session_id": row["session_id"],
        "machine": row["machine"],
        "kind": row["kind"],
        "tool": row["tool"],
        "summary": row["summary"],
        "detail": row["detail"],
        "questions": json.loads(row["questions"]) if row["questions"] else None,
        "state": row["state"],
        "decision": row["decision"],
        "message": row["message"],
        "answers": answers,
        "created_at": row["created_at"],
        "expires_at": row["expires_at"],
        "answered_at": row["answered_at"],
    }


def _listed(row: Any) -> list[dict[str, Any]]:
    try:
        value = json.loads(row["attachments"] or "[]")
    except ValueError:
        return []
    return value if isinstance(value, list) else []


def _runner_command(row: Any, images: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """What a runner gets of a command: in a poll, the images listed; in its claim, their
    data too. ``attempt`` is the claim this is (above 1 once its runner restarted)."""
    queued = row["state"] == "queued"
    return {
        "id": row["id"],
        "kind": row["kind"],
        "session_id": row["session_id"],
        "repo": row["repo"],
        "branch": row["branch"],
        "text": row["text"],
        "permission_mode": row["permission_mode"],
        "expires_at": row["expires_at"],
        "message_uuid": row["message_uuid"],
        "attempt": row["attempts"] + 1 if queued else row["attempts"],
        "now": bool(row["send_now"]),
        "attachments": images if images is not None else _listed(row),
    }


def _check_answers(answers: Any, questions: list[dict[str, Any]]) -> None:
    """An answer for each question asked, by its text: a label, several for a multiple
    choice, or the user's own words."""
    if not isinstance(answers, dict):
        raise Refused(422, "invalid", "answers maps each question to its answer.", "answers")
    asked = {q.get("question") for q in questions if isinstance(q, dict)}
    if set(answers) != asked:
        raise Refused(422, "invalid", "answers holds one answer per question.", "answers")
    for value in answers.values():
        values = value if isinstance(value, list) else [value]
        if not values or not all(
            isinstance(v, str) and v.strip() and len(v) <= ANSWER_LIMIT for v in values
        ):
            raise Refused(422, "invalid", "Each answer is a label or a short text.", "answers")


# --- What a runner reports ---------------------------------------------------------------


def _report(body: dict[str, Any]) -> dict[str, Any]:
    computer = body.get("computer")
    if computer not in COMPUTER:
        raise invalid("computer", "computer is on or off: this computer's own switch.")
    raw_repos = body.get("repos", [])
    if not isinstance(raw_repos, list) or len(raw_repos) > MAX_REPOS:
        raise invalid("repos", f"repos is a list of at most {MAX_REPOS} folders.")
    repos = []
    for entry in raw_repos:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            raise invalid("repos", 'Each repo is {"id": name, "default"?: bool}.')
        if not REPO_ID.fullmatch(entry["id"]):
            raise invalid("repos", "A repo id is letters, digits and . _ - (at most 100).")
        repos.append({"id": entry["id"], "default": entry.get("default") is True})
    listed = "running" in body
    running = body.get("running", [])
    if (
        not isinstance(running, list)
        or len(running) > MAX_LIST
        or not all(isinstance(v, str) and _COMMAND_ID.fullmatch(v) for v in running)
    ):
        raise invalid("running", "running lists the command ids running on the computer.")
    held = body.get("held", {})
    if not isinstance(held, dict) or not all(
        _COMMAND_ID.fullmatch(k) and v in HELD for k, v in held.items()
    ):
        raise invalid("held", f"held maps command ids to one of {HELD}.")
    version = body.get("version")
    version = clean_line(version, 40) if isinstance(version, str) else None
    return {
        "computer": computer,
        "repos": repos,
        "running": running,
        "runs_listed": listed,
        "held": dict(list(held.items())[:50]),
        "coder": body.get("coder") is True,
        "version": version,
    }


def _prompt_body(body: dict[str, Any]) -> dict[str, Any]:
    """What a runner says of a prompt, redacted here again (the runner redacted it first):
    the command it would run or the file it would write may hold a secret."""
    kind = body.get("kind")
    if kind not in PROMPT_KINDS:
        raise invalid("kind", f"kind is one of {PROMPT_KINDS}.")
    tool = _optional(body, "tool")
    summary = _optional(body, "summary")
    detail = _optional(body, "detail")
    questions = None
    if kind == "question":
        raw = body.get("questions")
        if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_QUESTIONS:
            raise invalid("questions", f"questions holds 1 to {MAX_QUESTIONS} questions.")
        questions = [_question(q, i) for i, q in enumerate(raw)]
    rules = _session_rules(body.get("session_rules")) if kind == "permission" else []
    digest = body.get("session_digest")
    if digest is not None and (not isinstance(digest, str) or not _DIGEST.fullmatch(digest)):
        raise invalid("session_digest", "session_digest is 64 hex digits.")
    if rules and digest is None:
        # Nothing to bind an answer to: "always for this session" is not offered.
        rules = []
    return {
        "kind": kind,
        "tool": clean_line(tool, 100) or None if tool else None,
        "summary": clean_line(summary, 200) or None if summary else None,
        "detail": clean_text(detail, PROMPT_DETAIL_LIMIT) or None if detail else None,
        "questions": questions,
        "risk": _risk(body.get("risk")),
        "session_rules": rules,
        "session_digest": digest if rules else None,
    }


def _risk(value: Any) -> dict[str, Any]:
    """How risky the runner judged the call (a runner older than this sends none)."""
    if value is None:
        return {"level": "normal", "reasons": []}
    if not isinstance(value, dict) or value.get("level") not in RISK_LEVELS:
        raise invalid("risk", f"risk is {{level: one of {RISK_LEVELS}, reasons}}.")
    reasons = value.get("reasons", [])
    if not isinstance(reasons, list) or len(reasons) > MAX_REASONS:
        raise invalid("risk", f"risk.reasons holds at most {MAX_REASONS} short reasons.")
    kept = [clean_line(r, 80) for r in reasons if isinstance(r, str) and r.strip()]
    return {"level": value["level"], "reasons": [r for r in kept if r]}


def _session_rules(value: Any) -> list[str]:
    """What "always for this session" would allow, as the runner shows it (redacted)."""
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > MAX_SESSION_RULES:
        raise invalid("session_rules", f"session_rules holds at most {MAX_SESSION_RULES}.")
    kept = [clean_line(r, 300) for r in value if isinstance(r, str) and r.strip()]
    return [r for r in kept if r]


def _question(value: Any, index: int) -> dict[str, Any]:
    where = f"questions[{index}]"
    if not isinstance(value, dict) or not isinstance(value.get("question"), str):
        raise invalid(where, f"{where} needs its question.")
    options = value.get("options", [])
    if not isinstance(options, list) or len(options) > MAX_OPTIONS:
        raise invalid(f"{where}.options", f"At most {MAX_OPTIONS} options.")
    kept = []
    for option in options:
        if not isinstance(option, dict) or not isinstance(option.get("label"), str):
            raise invalid(f"{where}.options", "Each option has a label.")
        description = option.get("description")
        kept.append(
            {
                "label": clean_line(option["label"], 200),
                "description": clean_line(description, 500)
                if isinstance(description, str)
                else None,
            }
        )
    header = value.get("header")
    return {
        # The question is the key its answer is given under: as the runner sent it.
        "question": clean_line(value["question"], ANSWER_LIMIT),
        "header": clean_line(header, 60) if isinstance(header, str) else None,
        "multi_select": value.get("multi_select") is True,
        "options": kept,
    }


# --- Routes ------------------------------------------------------------------------------

AppDevice = Annotated[Device, Depends(require_device("app"))]
RunnerDevice = Annotated[Device, Depends(require_device("runner"))]


def remote_queue(request: Request) -> RemoteQueue:
    store = session_store(request)
    queue = getattr(request.app.state, "hub_sessions_remote", None)
    if queue is None or queue.store is not store:
        queue = request.app.state.hub_sessions_remote = RemoteQueue(store)
    return queue


def _runners(request: Request) -> set[str]:
    """The computers with a live runner token."""
    return {
        device.machine
        for device in hub_store(request).devices()
        if device.kind == "runner" and device.revoked_at is None and device.machine
    }


def _known_machines(request: Request) -> set[str]:
    """Computers that sent sessions: the app may turn them on before a runner is paired."""
    return {row["machine"] for row in session_store(request).uploads()}


def _runner_machine(body: dict[str, Any], device: Device) -> str:
    machine = _machine_name(body.get("machine"))
    if not device.machine:
        raise invalid("machine", "Pair this runner with its computer's machine name.")
    if machine != device.machine:
        raise invalid("machine", f"This runner works for {device.machine}.")
    return machine


_UNTRUSTED = {
    "untrusted_pairing": "This device was paired with a code from a browser: it never drives "
    "a session. Use the iPhone or Mac app.",
    "no_passkey": "This browser has no passkey: driving a session stays in the Apple app.",
    "passkey_required": "Driving a session needs a passkey check on this browser.",
}


def check_trusted(request: Request, device: Device) -> None:
    """The positions' bar (hub_passkeys.positions_refusal): a trusted native app, or a
    browser with a live passkey check. A stolen web token alone runs nothing on a computer."""
    refusal = positions_refusal(request, device)
    if refusal is not None:
        raise HubError(403, refusal.code, _UNTRUSTED.get(refusal.code, refusal.detail))


async def _call(work: Any, *args: Any) -> Any:
    try:
        return await run_in_threadpool(work, *args)
    except Refused as refused:
        raise refused.error() from None


def _wait(request: Request) -> int:
    value = request.query_params.get("wait", "0")
    if not value.isdigit() or int(value) > MAX_WAIT:
        raise bad_request(f"wait is 0 to {MAX_WAIT} seconds.")
    return int(value)


@router.get("/sessions/remote")
async def remote_overview(request: Request, _: AppDevice) -> Response:
    queue = remote_queue(request)
    machines = await _call(queue.machines, _runners(request), _known_machines(request))
    return respond(
        request,
        {
            "machines": machines,
            "queue_hours": {"default": QUEUE_HOURS, "max": MAX_QUEUE_HOURS},
            "prompt_minutes": int(PROMPT_LIFETIME.total_seconds() // 60),
            "permission_modes": list(PERMISSION_MODES),
        },
    )


@router.put("/sessions/remote/machines/{machine}")
async def switch_machine(machine: str, request: Request, device: AppDevice) -> Response:
    _machine_name(machine)
    body = await read_json(request)
    enabled = body.get("enabled")
    if not isinstance(enabled, bool):
        raise invalid("enabled", "enabled is true or false.")
    # Any paired app may turn a computer off; only a trusted one turns it on.
    if enabled:
        check_trusted(request, device)
    queue = remote_queue(request)
    found = await _call(queue.set_enabled, machine, enabled, device.id, _runners(request))
    return respond(request, {"machine": found})


@router.post("/sessions/remote/send")
async def send_message(request: Request, device: AppDevice) -> Response:
    check_trusted(request, device)
    body = await read_json(request, SEND_LIMIT)
    session_id = body.get("session_id")
    if not isinstance(session_id, str) or not _SESSION.fullmatch(session_id):
        raise invalid("session_id", "session_id is the session's id, a UUID.")
    text, mode, hours = _text(body), _mode(body), _hours(body)
    now = body.get("now", False)
    if not isinstance(now, bool):
        raise invalid("now", "now is true or false.")
    images = await run_in_threadpool(_attachments, body)
    queue = remote_queue(request)

    async def create() -> tuple[int, Any]:
        command = await _call(
            queue.send, session_id, text, mode, hours, device.id, _runners(request), images, now
        )
        return 201, {"command": command}

    return await idempotent(request, "sessions.remote", create, body)


@router.post("/sessions/remote/start")
async def start_session(request: Request, device: AppDevice) -> Response:
    check_trusted(request, device)
    body = await read_json(request, SEND_LIMIT)
    machine = _machine_name(body.get("machine"))
    repo = _optional(body, "repo")
    if repo is not None and not REPO_ID.fullmatch(repo):
        raise invalid("repo", "repo is one of the folders the computer offers.")
    branch = _optional(body, "branch")
    if branch is not None and not valid_branch(branch):
        raise invalid("branch", "branch is a plain branch name (letters, digits, . _ / -).")
    text, mode, hours = _text(body), _mode(body), _hours(body)
    images = await run_in_threadpool(_attachments, body)
    queue = remote_queue(request)

    async def create() -> tuple[int, Any]:
        command = await _call(
            queue.start,
            machine,
            repo,
            branch,
            text,
            mode,
            hours,
            device.id,
            _runners(request),
            images,
        )
        return 201, {"command": command}

    return await idempotent(request, "sessions.remote", create, body)


@router.get("/sessions/remote/commands")
async def list_commands(request: Request, _: AppDevice) -> Response:
    session_id = request.query_params.get("session_id")
    if session_id is not None and not _SESSION.fullmatch(session_id):
        raise bad_request("session_id is a session's id.")
    machine = request.query_params.get("machine")
    if machine is not None and not _MACHINE.fullmatch(machine):
        raise bad_request("machine is a computer's sync name.")
    active = request.query_params.get("active", "false")
    if active not in ("true", "false"):
        raise bad_request("active is true or false.")
    limit = request.query_params.get("limit", "50")
    if not limit.isdigit() or not 1 <= int(limit) <= MAX_LIST:
        raise bad_request(f"limit is 1 to {MAX_LIST}.")
    queue = remote_queue(request)
    if session_id:
        queue.watch(session_id)
    found = await _call(queue.commands, session_id, machine, active == "true", int(limit))
    return respond(request, {"commands": found})


@router.get("/sessions/remote/commands/{command_id}")
async def get_command(command_id: str, request: Request, _: AppDevice) -> Response:
    found = None
    if _COMMAND_ID.fullmatch(command_id):
        found = await _call(remote_queue(request).command, command_id)
    if found is None:
        raise not_found("No such command.")
    remote_queue(request).watch(found["session_id"])
    return respond(request, {"command": found})


@router.post("/sessions/remote/commands/{command_id}/cancel")
async def cancel_command(command_id: str, request: Request, _: AppDevice) -> Response:
    if not _COMMAND_ID.fullmatch(command_id):
        raise not_found("No such command.")
    found = await _call(remote_queue(request).cancel, command_id)
    return respond(request, {"command": found})


@router.get("/sessions/remote/prompts")
async def list_prompts(request: Request, _: AppDevice) -> Response:
    state = request.query_params.get("state")
    if state is not None and state not in PROMPT_STATES:
        raise bad_request(f"state is one of {PROMPT_STATES}.")
    session_id = request.query_params.get("session_id")
    if session_id is not None and not _SESSION.fullmatch(session_id):
        raise bad_request("session_id is a session's id.")
    queue = remote_queue(request)
    if session_id:
        queue.watch(session_id)
    found = await _call(queue.prompts, state, session_id)
    return respond(request, {"prompts": found})


@router.post("/sessions/remote/prompts/{prompt_id}/answer")
async def answer_prompt(prompt_id: str, request: Request, device: AppDevice) -> Response:
    if not _PROMPT_ID.fullmatch(prompt_id):
        raise not_found("No such prompt.")
    check_trusted(request, device)
    body = await read_json(request)
    decision = body.get("decision")
    if decision not in DECISIONS:
        raise invalid("decision", "decision is allow or deny.")
    message = None
    if body.get("message") is not None:
        message = _text(body, "message", ANSWER_LIMIT)
    answers = body.get("answers")
    scope = body.get("scope", "once")
    if scope not in SCOPES:
        raise invalid("scope", f"scope is one of {SCOPES}.")
    found = await _call(
        remote_queue(request).answer,
        prompt_id,
        decision,
        message,
        answers,
        device.id,
        scope,
        body.get("session_digest"),
    )
    return respond(request, {"prompt": found})


# --- The runner's routes -----------------------------------------------------------------


@router.post("/sessions/remote/runner/poll")
async def runner_poll(request: Request, device: RunnerDevice) -> Response:
    """Long-polls the computer's queue: answers at once when something waits (or to stop),
    else after ``wait`` seconds with nothing."""
    body = await read_json(request)
    machine = _runner_machine(body, device)
    report = _report(body)
    wait = body.get("wait", 0)
    if not isinstance(wait, int) or isinstance(wait, bool) or not 0 <= wait <= MAX_WAIT:
        raise invalid("wait", f"wait is 0 to {MAX_WAIT} seconds.")
    queue = remote_queue(request)
    loop = asyncio.get_running_loop()
    deadline = loop.time() + wait
    while True:
        found = await _call(queue.poll, machine, report)
        if found["commands"] or found["stop"] or loop.time() >= deadline:
            return respond(request, found)
        if await request.is_disconnected():
            return respond(request, found)
        await asyncio.sleep(min(1.0, max(0.0, deadline - loop.time())))


@router.post("/sessions/remote/runner/commands/{command_id}/claim")
async def runner_claim(command_id: str, request: Request, device: RunnerDevice) -> Response:
    body = await read_json(request)
    machine = _runner_machine(body, device)
    if not _COMMAND_ID.fullmatch(command_id):
        raise not_found("No such command.")
    found = await _call(remote_queue(request).claim, machine, command_id, _run_id(body))
    return respond(request, {"command": found})


@router.post("/sessions/remote/runner/commands/{command_id}/events")
async def runner_event(command_id: str, request: Request, device: RunnerDevice) -> Response:
    body = await read_json(request, EVENT_LIMIT)
    machine = _runner_machine(body, device)
    if not _COMMAND_ID.fullmatch(command_id):
        raise not_found("No such command.")
    event = body.get("event")
    if event not in EVENTS:
        raise invalid("event", f"event is one of {EVENTS}.")
    detail = _optional(body, "detail")
    detail = clean_line(detail, DETAIL_LIMIT) or None if detail else None
    rights = None
    if body.get("rights") is not None:
        if event != "started":
            raise invalid("rights", "rights come with the started event.")
        rights = await run_in_threadpool(_rights, body["rights"])
    items = None
    if body.get("items") is not None or event == "activity":
        if event != "activity":
            raise invalid("items", "items come with the activity event.")
        items = await run_in_threadpool(_activity_items, body.get("items"))
    found = await _call(
        remote_queue(request).event,
        machine,
        command_id,
        _run_id(body),
        event,
        detail,
        rights,
        items,
    )
    return respond(request, found)


def _activity_items(value: Any) -> list[dict[str, Any]]:
    """What a runner says its run is doing, checked and redacted here again."""
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_ACTIVITY_ITEMS:
        raise invalid("items", f"items holds 1 to {MAX_ACTIVITY_ITEMS} entries.")
    kept = []
    for i, item in enumerate(value):
        where = f"items[{i}]"
        if not isinstance(item, dict) or item.get("kind") not in ACTIVITY_KINDS:
            raise invalid(where, f"kind is one of {ACTIVITY_KINDS}.")
        text = item.get("text")
        if text is not None and not isinstance(text, str):
            raise invalid(where, "text is a string.")
        kind = item["kind"]
        entry: dict[str, Any] = {"kind": kind, "tool": None, "key": None, "text": None}
        if kind == "tool":
            tool = item.get("tool")
            entry["tool"] = clean_line(tool, 100) or None if isinstance(tool, str) else None
            entry["text"] = clean_line(text or "", ACTIVITY_LINE_LIMIT) or None
        elif kind == "text":
            key = item.get("key")
            if not isinstance(key, str) or not _ACTIVITY_KEY.fullmatch(key):
                raise invalid(where, "A text has its key: letters, digits and _ : . -")
            entry["key"] = key
            entry["text"] = clean_text(text or "", ACTIVITY_TEXT_LIMIT) or None
        else:
            entry["text"] = clean_line(text, ACTIVITY_LINE_LIMIT) or None if text else None
        kept.append(entry)
    return kept


@router.get("/sessions/remote/activity")
async def session_activity(request: Request, _: AppDevice) -> Response:
    """What runs from the app are doing in a session, live (API §8.4): a long poll that
    answers at once when something newer than ``after`` is there, else after ``wait``."""
    session_id = request.query_params.get("session_id") or ""
    if not _SESSION.fullmatch(session_id):
        raise bad_request("session_id is a session's id.")
    after = request.query_params.get("after", "0")
    if not after.isdigit() or len(after) > 18:
        raise bad_request("after is the last seq read, 0 for the latest.")
    wait = _wait(request)
    queue = remote_queue(request)
    loop = asyncio.get_running_loop()
    deadline = loop.time() + wait
    while True:
        found = await _call(queue.activity, session_id, int(after))
        if found is None:
            raise not_found("No such session.")
        # An app waiting here is looking at the session: its prompts need no push.
        queue.watch(session_id)
        if found["items"] or loop.time() >= deadline or await request.is_disconnected():
            return respond(request, found)
        await asyncio.sleep(min(1.0, max(0.0, deadline - loop.time())))


@router.get("/sessions/{session_id}/rights")
async def session_rights(session_id: str, request: Request, _: AppDevice) -> Response:
    """The rights the latest run from the app had in its folder (API §8.4)."""
    found = None
    if _SESSION.fullmatch(session_id):
        found = await _call(remote_queue(request).rights, session_id)
    if found is None:
        raise not_found("No such session.")
    return respond(request, found)


def _rights(value: Any) -> dict[str, Any]:
    """What a runner says of a run's rights, checked and redacted here again."""
    if not isinstance(value, dict):
        raise invalid("rights", "rights is an object.")
    mode = value.get("permission_mode")
    if mode not in PERMISSION_MODES:
        raise invalid("rights.permission_mode", f"permission_mode is one of {PERMISSION_MODES}.")

    def source(item: dict[str, Any], field: str) -> str:
        if item.get("source") not in RIGHT_SOURCES:
            raise invalid(field, f"source is one of {RIGHT_SOURCES}.")
        return item["source"]

    def line(item: dict[str, Any], key: str, limit: int) -> str | None:
        text = item.get(key)
        return clean_line(text, limit) or None if isinstance(text, str) else None

    default = value.get("default_mode")
    if default is not None:
        if not isinstance(default, dict) or not isinstance(default.get("value"), str):
            raise invalid("rights.default_mode", "default_mode is {value, source} or null.")
        default = {
            "value": line(default, "value", 40),
            "source": source(default, "rights.default_mode"),
        }
    raw_rules = value.get("permissions") or []
    raw_hooks = value.get("hooks") or []
    raw_files = value.get("files") or []
    if not all(isinstance(v, list) for v in (raw_rules, raw_hooks, raw_files)):
        raise invalid("rights", "permissions, hooks and files are lists.")
    if len(raw_rules) > MAX_RULES or len(raw_hooks) > MAX_HOOKS or len(raw_files) > 10:
        raise invalid("rights", f"At most {MAX_RULES} rules, {MAX_HOOKS} hooks, 10 files.")
    rules = []
    for i, rule in enumerate(raw_rules):
        where = f"rights.permissions[{i}]"
        if not isinstance(rule, dict) or rule.get("kind") not in RIGHT_KINDS:
            raise invalid(where, f"kind is one of {RIGHT_KINDS}.")
        rules.append(
            {"kind": rule["kind"], "rule": line(rule, "rule", 300), "source": source(rule, where)}
        )
    hooks = []
    for i, hook in enumerate(raw_hooks):
        where = f"rights.hooks[{i}]"
        if not isinstance(hook, dict) or not isinstance(hook.get("event"), str):
            raise invalid(where, "A hook has its event.")
        hooks.append(
            {
                "event": line(hook, "event", 60),
                "matcher": line(hook, "matcher", 200),
                "type": line(hook, "type", 20) or "command",
                "command": line(hook, "command", 500),
                "source": source(hook, where),
            }
        )
    files = []
    for i, entry in enumerate(raw_files):
        where = f"rights.files[{i}]"
        if not isinstance(entry, dict):
            raise invalid(where, "A file is {source, path, found}.")
        files.append(
            {
                "source": source(entry, where),
                "path": line(entry, "path", 200),
                "found": entry.get("found") is True,
            }
        )
    return {
        "permission_mode": mode,
        "default_mode": default,
        "permissions": rules,
        "hooks": hooks,
        "files": files,
        "truncated": value.get("truncated") is True,
    }


@router.post("/sessions/remote/runner/commands/{command_id}/prompts")
async def runner_prompt(command_id: str, request: Request, device: RunnerDevice) -> Response:
    body = await read_json(request, 64 * 1024)
    machine = _runner_machine(body, device)
    if not _COMMAND_ID.fullmatch(command_id):
        raise not_found("No such command.")
    prompt = await run_in_threadpool(_prompt_body, body)
    queue = remote_queue(request)
    found = await _call(queue.add_prompt, machine, command_id, _run_id(body), prompt)
    push_later(request.app, queue, found)
    return respond(request, {"prompt": found}, 201)


# --- One push for a prompt nobody looks at ------------------------------------------------

_PUSHES: set[asyncio.Task] = set()


def push_later(app: Any, queue: RemoteQueue, prompt: dict[str, Any]) -> None:
    """In PUSH_AFTER seconds, one push for this prompt if it still waits and no app read its
    session meanwhile (RemoteQueue.unseen). Through the hub's own pushes (§11): nothing
    when they are off. A restart of the server forgets the wait: the prompt still waits in
    the app, without its push."""
    center = getattr(app.state, "hub_push", None)
    if center is None or not getattr(center, "enabled", False):
        return

    async def later() -> None:
        await asyncio.sleep(PUSH_AFTER)
        found = await run_in_threadpool(queue.unseen, prompt["id"])
        if found is not None:
            center.notify(prompt_event(app, found))

    task = asyncio.get_running_loop().create_task(later())
    _PUSHES.add(task)
    task.add_done_callback(_PUSHES.discard)


def prompt_space(app: Any, item: dict[str, Any]) -> str:
    """The push's space from the session's own fields (machine, repository, folder, title)
    and the prompt's words, by the user's rule set; Pro when there is no rule or it fails,
    so confidential work never reaches a lock screen as Perso."""
    rule = getattr(app.state, "hub_space", None)
    if rule is None:
        return "pro"
    try:
        return "perso" if rule.space("session", item) == "perso" else "pro"
    except Exception:  # noqa: BLE001 (a rule that cannot judge keeps it off the lock screen)
        return "pro"


def prompt_event(app: Any, prompt: dict[str, Any]) -> Event:
    """The push of a prompt: who asks, on which computer, and what about (redacted already).
    Sessions are in the space the rule set gives them, and the push center judges its words
    again; a Pro one carries the generic text."""
    settings = getattr(app.state, "settings", None)
    s = strings(getattr(settings, "language", None) or "en")
    machine = prompt["machine"]
    if prompt["kind"] == "question":
        questions = prompt.get("questions") or [{}]
        title = s.hub_push_session_question.format(machine=machine)
        body = str(questions[0].get("question") or "")
    elif prompt["kind"] == "plan":
        title, body = s.hub_push_session_plan.format(machine=machine), ""
    else:
        title = s.hub_push_session_prompt.format(machine=machine)
        body = ": ".join(p for p in (prompt.get("tool"), prompt.get("summary")) if p)
    if prompt.get("risk", {}).get("level") == "high":
        body = f"⚠ {body}" if body else "⚠"
    item = {
        **{k: v for k, v in (prompt.get("session") or {}).items() if isinstance(v, str)},
        "machine": machine,
        "tool": prompt.get("tool") or "",
        "summary": prompt.get("summary") or "",
        "detail": prompt.get("detail") or "",
        "title": title,
        "body": body,
    }
    return Event(
        kind="session.prompt",
        item_id=prompt["id"],
        space=prompt_space(app, item),
        title=title,
        body=clean_line(body, 140),
        thread="sessions",
        url=f"hub://sessions/{prompt['session_id']}",
        occurrence=prompt["id"],
    )


@router.get("/sessions/remote/runner/prompts/{prompt_id}")
async def runner_answer(prompt_id: str, request: Request, device: RunnerDevice) -> Response:
    """Long-polls the user's answer: at once when there is one (or the prompt ended), else
    after ``wait`` seconds with the prompt still pending."""
    if not _PROMPT_ID.fullmatch(prompt_id) or not device.machine:
        raise not_found("No such prompt.")
    wait = _wait(request)
    queue = remote_queue(request)
    loop = asyncio.get_running_loop()
    deadline = loop.time() + wait
    while True:
        found = await _call(queue.runner_prompt, device.machine, prompt_id)
        if found["state"] != "pending" or loop.time() >= deadline:
            return respond(request, {"prompt": found})
        if await request.is_disconnected():
            return respond(request, {"prompt": found})
        await asyncio.sleep(min(1.0, max(0.0, deadline - loop.time())))
