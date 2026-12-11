"""The chat inside the Lineup app (docs/hub-api.md §20).

The app is a chat channel of its own, ``lineup`` (``chat.ChatChannel``), run by the same
``chat_session.ChatSession`` as WhatsApp and Telegram: the registry, the taint guard and
what waits for the user's go are exactly theirs. What this module adds is where the
messages live (``ChatLog``, in the hub's folder), how they reach the apps (an event
stream, pushes), the turns the apps start and stop, and the routes.

One rule is stricter than in the other chats: in the app's thread, only the user's
explicit action on a card (a paired app naming each action by number and ``rev``) runs
what waits. Words in a message never do (``Conversation.taps_only``).
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import json
import logging
import os
import re
import secrets
import sqlite3
import threading
import time
from collections import OrderedDict
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.responses import StreamingResponse

from lineup_agent.chat import (
    NO_CAPTION,
    Speaker,
    Transcribe,
    quote_note,
    send_answer,
    transcribed,
    voice_note,
)
from lineup_agent.chat_session import ChatSession, Go
from lineup_agent.conversations import PROPOSAL_DAYS, Attachment, Conversation, Proposal
from lineup_agent.hub import (
    HEADERS,
    ROUTE,
    AppDevice,
    HubError,
    RateLimiter,
    hub_store,
    idempotent,
    invalid,
    not_found,
    read_json,
    respond,
    visible,
)
from lineup_agent.hub_passkeys import as_device, positions_locked_for
from lineup_agent.hub_push import Event
from lineup_agent.hub_space import text_leaves
from lineup_agent.hub_store import hide_pairing_codes
from lineup_agent.i18n import strings
from lineup_agent.tools.base import (
    positions_locked,
    read_level,
    request_context,
    strictest_read,
)
from lineup_agent.transcription import MAX_MINUTES

log = logging.getLogger(__name__)

# A spoken reply, in speech.APP_OUTPUT_FORMAT.
APP_VOICE_FILENAME = "reply.mp3"
APP_VOICE_MIMETYPE = "audio/mpeg"

LINEUP = "lineup"
LABELS = {LINEUP: "Lineup", "whatsapp": "WhatsApp", "telegram": "Telegram"}
TEXT_LIMIT = 4000
FILES_PER_MESSAGE = 4
FILE_BYTES = 10 * 1024 * 1024
FILES_BYTES = 15 * 1024 * 1024
# Base64 makes the files a third larger; the rest of the body is small.
BODY_LIMIT = FILES_BYTES * 4 // 3 + 64 * 1024
KEPT_MESSAGES = 2000
KEPT_TURNS = 100
MAX_QUEUED = 5
MESSAGES_PER_MINUTE = 20
DECISIONS_PER_MINUTE = 30
STREAMS_PER_DEVICE = 3
KEEPALIVE_SECONDS = 15.0
# A stream is closed after this long, and the app opens it again: proxies keep none forever.
STREAM_SECONDS = 600.0
# How long an approval waits for a turn running in its thread before 409 busy.
BUSY_SECONDS = 30.0
PAGE = 50
PUSH_EXCERPT = 140
SUBSCRIBER_BACKLOG = 500
_SHA = re.compile(r"[0-9a-f]{64}")
_MIMETYPE = re.compile(r"[a-z]+/[a-z0-9.+-]+")
_REV = re.compile(r"[0-9a-f]{16}")
_DIGEST = re.compile(r"[0-9a-f]{64}")
_ITEM_KEYS = {"number", "rev", "email"}
# Kept on a card's email item once its send ended, never shown: the go's own update, which
# may come after it, leaves it as it is.
SETTLED = "_settled"
# Kinds of the assistant's messages that push while no app has the stream open.
PUSHED = frozenset({"text", "voice", "report", "result", "choice", "proposals"})
# Kept on a message for the server alone: which chat's question a copy answers, and an
# answer taken here that has not started yet.
HIDDEN = frozenset({"answers", "to_run"})
# An answer a restart stopped runs after it only this soon: later, the user has moved on.
RESUME_SECONDS = 600


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _iso(timestamp: float) -> str:
    moment = datetime.fromtimestamp(timestamp, UTC).replace(microsecond=0)
    return moment.isoformat().replace("+00:00", "Z")


def proposal_rev(thread: str, proposal: Proposal) -> str:
    """The version of a waiting write the app approves: a number reused by another write
    has another rev."""
    material = json.dumps(
        [thread, proposal.number, proposal.tool, proposal.args, proposal.summary],
        sort_keys=True,
        ensure_ascii=False,
        default=str,
    )
    stamp = repr(float(proposal.created_at))
    return hashlib.sha256(f"{material}|{stamp}".encode()).hexdigest()[:16]


def sse(event: str, data: Any, event_id: int | None = None) -> str:
    """One event of the stream; JSON keeps it on one ``data:`` line."""
    head = f"id: {event_id}\n" if event_id is not None else ""
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"{head}event: {event}\ndata: {body}\n\n"


# --- What the app shows ------------------------------------------------------------------


class ChatLog:
    """The thread as the apps show it, in ``HUB_DIR/chat.sqlite`` (mode 600): the latest
    ``keep`` messages, and their files by hash in ``chat-files/``. The model's own
    conversation is kept elsewhere, with its own lifetime."""

    def __init__(self, directory: Path, keep: int = KEPT_MESSAGES) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "chat.sqlite"
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        os.chmod(path, 0o600)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS messages (seq INTEGER PRIMARY KEY AUTOINCREMENT, "
            "id TEXT UNIQUE NOT NULL, ref TEXT, body TEXT NOT NULL)"
        )
        self._db.execute("CREATE INDEX IF NOT EXISTS messages_ref ON messages(ref)")
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS files (sha256 TEXT PRIMARY KEY, name TEXT NOT NULL, "
            "mimetype TEXT NOT NULL, size INTEGER NOT NULL, saved_at REAL NOT NULL)"
        )
        self._files = directory / "chat-files"
        self._keep = keep
        self._lock = threading.Lock()

    def close(self) -> None:
        self._db.close()

    @staticmethod
    def _row(row: tuple[int, str] | None) -> dict[str, Any] | None:
        if row is None:
            return None
        return {**json.loads(row[1]), "seq": row[0]}

    def add(self, message: dict[str, Any], ref: str | None = None) -> dict[str, Any]:
        body = json.dumps({k: v for k, v in message.items() if k != "seq"}, ensure_ascii=False)
        with self._lock:
            cursor = self._db.execute(
                "INSERT INTO messages (id, ref, body) VALUES (?, ?, ?)",
                (message["id"], ref, body),
            )
            seq = int(cursor.lastrowid or 0)
            self._db.execute("DELETE FROM messages WHERE seq <= ?", (seq - self._keep,))
        return {**message, "seq": seq}

    def update(self, message_id: str, **changes: Any) -> dict[str, Any] | None:
        with self._lock:
            row = self._db.execute(
                "SELECT seq, body FROM messages WHERE id = ?", (message_id,)
            ).fetchone()
            if row is None:
                return None
            message = {**json.loads(row[1]), **changes}
            self._db.execute(
                "UPDATE messages SET body = ? WHERE id = ?",
                (json.dumps(message, ensure_ascii=False), message_id),
            )
        return {**message, "seq": row[0]}

    def get(self, message_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._db.execute(
                "SELECT seq, body FROM messages WHERE id = ?", (message_id,)
            ).fetchone()
        return self._row(row)

    def by_ref(self, ref: str) -> dict[str, Any] | None:
        """The message a session knows by another id (a choice's)."""
        if not ref:
            return None
        with self._lock:
            row = self._db.execute(
                "SELECT seq, body FROM messages WHERE ref = ? OR id = ? ORDER BY seq LIMIT 1",
                (ref, ref),
            ).fetchone()
        return self._row(row)

    def waiting_answers(self) -> list[dict[str, Any]]:
        """The answers taken here that never started (AppChat.take_answer)."""
        with self._lock:
            rows = self._db.execute(
                "SELECT seq, body FROM messages "
                "WHERE json_extract(body, '$.to_run') IS NOT NULL ORDER BY seq"
            ).fetchall()
        return [m for row in rows if (m := self._row(row))]

    def last_seq(self) -> int:
        with self._lock:
            row = self._db.execute("SELECT MAX(seq) FROM messages").fetchone()
        return int(row[0] or 0)

    def page(
        self, before: int | None, after: int | None, limit: int
    ) -> tuple[list[dict[str, Any]], int | None]:
        """Oldest first: what came after ``after``, else the ``limit`` before ``before`` (the
        latest without it), with the cursor of the page before them (None at the start)."""
        with self._lock:
            if after is not None:
                rows = self._db.execute(
                    "SELECT seq, body FROM messages WHERE seq > ? ORDER BY seq LIMIT ?",
                    (after, limit),
                ).fetchall()
                return [m for row in rows if (m := self._row(row))], None
            rows = self._db.execute(
                "SELECT seq, body FROM messages WHERE seq < ? ORDER BY seq DESC LIMIT ?",
                (before if before is not None else 2**62, limit + 1),
            ).fetchall()
        more = len(rows) > limit
        rows = list(reversed(rows[:limit]))
        messages = [m for row in rows if (m := self._row(row))]
        return messages, (messages[0]["seq"] if more and messages else None)

    def keep_file(self, name: str, mimetype: str, data: bytes) -> dict[str, Any]:
        digest = hashlib.sha256(data).hexdigest()
        self._files.mkdir(parents=True, exist_ok=True)
        path = self._files / digest
        if not path.exists():
            temporary = path.with_suffix(".tmp")
            temporary.write_bytes(data)
            os.chmod(temporary, 0o600)
            temporary.replace(path)
        with self._lock:
            self._db.execute(
                "INSERT OR REPLACE INTO files VALUES (?, ?, ?, ?, ?)",
                (digest, name, mimetype, len(data), time.time()),
            )
        return {"name": name, "mimetype": mimetype, "size": len(data), "sha256": digest}

    def file(self, digest: str) -> tuple[bytes, str, str] | None:
        with self._lock:
            row = self._db.execute(
                "SELECT name, mimetype FROM files WHERE sha256 = ?", (digest,)
            ).fetchone()
        path = self._files / digest
        if row is None or not path.exists():
            return None
        return path.read_bytes(), row[1], row[0]

    def prune_files(self, keep_days: float) -> None:
        cutoff = time.time() - keep_days * 86400
        with self._lock:
            gone = self._db.execute(
                "SELECT sha256 FROM files WHERE saved_at < ?", (cutoff,)
            ).fetchall()
            self._db.execute("DELETE FROM files WHERE saved_at < ?", (cutoff,))
        for (digest,) in gone:
            (self._files / digest).unlink(missing_ok=True)


# --- Turns ---------------------------------------------------------------------------------


@dataclass
class Turn:
    """One piece of work in the thread: a message answered, a choice answered, the request
    picking up after a go. They run one at a time, in order."""

    id: str
    message: str | None
    run: Callable[[Turn], Awaitable[None]] = field(repr=False)
    status: str = "queued"
    reply: str | None = None
    created_at: str = field(default_factory=_now)
    started_at: str | None = None
    finished_at: str | None = None
    cancel_requested: bool = False
    counted: bool = True
    # The choice message whose answer this turn runs (AppChat.take_answer), if any.
    answer: str | None = None
    ended: asyncio.Event = field(default_factory=asyncio.Event, repr=False)

    def as_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "status": self.status,
            "message": self.message,
            "reply": self.reply,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
        }


class AppSession(ChatSession):
    """The session of the app's thread: the same as every chat's, telling the thread when
    the assistant works, so the apps show it and its lines read as progress."""

    async def ask(self, text: str, *args: Any, **kwargs: Any) -> str | None:
        chat: AppChat = self.channel  # type: ignore[assignment]
        chat.begin_work()
        try:
            return await super().ask(text, *args, **kwargs)
        finally:
            chat.end_work()


class _Changed(Exception):
    """An action the app named no longer waits as it was shown."""


class _Unseen(Exception):
    """An email approved by an app that did not show its card."""


# --- The channel ---------------------------------------------------------------------------


class AppChat:
    """The ``lineup`` chat channel (``chat.ChatChannel``), its turns and its event stream."""

    name = LINEUP
    # One card holds every action listed under a reply, each line written out whole.
    max_options = 50
    option_chars = 2000
    # A tap in the app is sent once, on purpose: no grace to change it.
    vote_grace_seconds = 0.0
    session_class = AppSession

    def __init__(
        self,
        chat_log: ChatLog,
        *,
        language: str = "en",
        assistant_name: str = "",
        transcribe: Transcribe | None = None,
        speaker: Speaker | None = None,
        push: Callable[[], Any] = lambda: None,
        # The space of a reply, from its words: Pro when they name a confidential host,
        # repository or computer, so they never travel in a push.
        space: Callable[[str], str] = lambda words: "perso",
        sessions: Callable[[], dict[str, ChatSession]] = dict,
    ) -> None:
        self.log = chat_log
        # Every chat's session, this one's included (main.build_sessions).
        self.sessions = sessions
        self.session: ChatSession | None = None
        self.language = language
        self._s = strings(language)
        self.assistant_name = assistant_name
        self.transcribe = transcribe
        self.speaker = speaker
        self._push = push
        self._space = space
        self._queue: asyncio.Queue[Turn] = asyncio.Queue()
        self._turns: OrderedDict[str, Turn] = OrderedDict()
        self._current: Turn | None = None
        self._task: asyncio.Task[None] | None = None
        self._worker: asyncio.Task[None] | None = None
        self._background: set[asyncio.Task[Any]] = set()
        self.asking = 0
        self.since: str | None = None
        self.progress: str | None = None
        # The progress line was said after a location tool (hidden_positions).
        self.progress_positions = False
        self._streams: dict[asyncio.Queue[tuple[str, Any, int | None]], str] = {}
        self.message_limiter = RateLimiter(MESSAGES_PER_MINUTE, 60)
        self.decision_limiter = RateLimiter(DECISIONS_PER_MINUTE, 60)

    # --- chat.ChatChannel -------------------------------------------------------------

    def bind(self, handler: Any) -> None:
        self.session = handler

    def tasks(self) -> list[Any]:
        return []

    async def send(self, text: str, reply_to: str | None = None) -> str | None:
        under = self.log.by_ref(reply_to) if reply_to else None
        if under is not None and under.get("kind") == "proposals":
            kind = "result"
        elif self.asking and under is None:
            kind = "progress"
            self.progress = text[:200]
            request = request_context.get()
            self.progress_positions = request is not None and bool(
                request.position_words or request.tells_positions
            )
            self.publish("state", self.state())
        else:
            kind = "text"
        message = self.add("assistant", kind, text=text, reply_to=under["id"] if under else None)
        return message["id"]

    async def send_report(self, title: str, text: str) -> None:
        self.add("assistant", "report", text=f"**{title}**\n\n{text}".strip())

    async def send_file(self, file: Attachment) -> None:
        kept = self.log.keep_file(file.filename, file.mimetype, file.data)
        self.add("assistant", "text", files=[kept])

    async def send_voice(self, audio: bytes, reply_to: str | None, said: str) -> str | None:
        kept = self.log.keep_file(APP_VOICE_FILENAME, APP_VOICE_MIMETYPE, audio)
        return self.add("assistant", "voice", files=[kept], transcript=said)["id"]

    async def send_choices(
        self, question: str, options: list[str], multiple: bool = True
    ) -> str | None:
        choice_id = "c_" + secrets.token_hex(6)
        s = self._s
        if question == s.poll_name and options[-2:] == [s.poll_validate, s.poll_cancel]:
            self.add("assistant", "proposals", items=self._card(len(options) - 2), ref=choice_id)
            return choice_id
        shown = [o for o in options if not (multiple and o == s.poll_validate)]
        choice = {
            "id": choice_id,
            "question": question,
            "options": shown,
            "multiple": multiple,
            "answered": None,
        }
        self.add("assistant", "choice", text=question, choice=choice, ref=choice_id)
        return choice_id

    async def mark(self, message_id: str, status: str) -> None:
        message = self.log.by_ref(message_id)
        if message is not None:
            self.changed(self.log.update(message["id"], mark=status))

    def close_choice(self, choice_id: str, selected: list[str]) -> None:
        """A question answered in another chat first (main_channels.py): its copy here
        shows that answer and takes no other (409 answered)."""
        message = self.log.by_ref(choice_id)
        choice = message.get("choice") if message is not None else None
        if message is None or not choice or choice.get("answered") is not None:
            return
        picked = [o for o in selected if o in choice["options"]]
        self.changed(self.log.update(message["id"], choice={**choice, "answered": picked}))

    def copy_choice(
        self, question: str, options: list[str], multiple: bool, *, thread: str, answers: str
    ) -> str:
        """A question the agent asked in another chat (``thread``: whatsapp, telegram),
        shown here as a choice too: a tap answers that chat's own (``answers``, its id
        there, kept out of what the apps get), and the reply comes in that chat. No push:
        the other chat already told the user."""
        choice_id = "c_" + secrets.token_hex(6)
        choice = {
            "id": choice_id,
            "question": question,
            "options": list(options),
            "multiple": multiple,
            "answered": None,
            "thread": thread,
        }
        message = self.add(
            "assistant", "choice", text=question, choice=choice, ref=choice_id, push=False
        )
        self.log.update(message["id"], answers={"thread": thread, "id": answers})
        return choice_id

    def announce_elsewhere(self, thread: str) -> None:
        """New writes wait in another chat for the user's go: the apps' count of that chat
        follows at once, and a push says so while no app has the stream open."""
        session = self.sessions().get(thread)
        if session is None:
            return
        proposals = waiting_in(self, session, thread)
        self.publish("proposals", {"thread": thread, "proposals": proposals})
        center = self._push()
        if center is None or not getattr(center, "enabled", False) or not proposals:
            return
        center.refresh_devices({"chat"}, [])
        if self._streams:
            return
        s, count, label = self._s, len(proposals), LABELS.get(thread, thread)
        body = (
            s.hub_chat_elsewhere_one.format(channel=label)
            if count == 1
            else s.hub_chat_elsewhere_many.format(count=count, channel=label)
        )
        center.notify(
            Event(
                kind="chat.proposal",
                item_id=f"{thread}-{secrets.token_hex(4)}",
                space=self._space("\n".join([*text_leaves(proposals), body])),
                title=self.assistant_name or "Lineup",
                body=body,
                thread="chat",
                url="hub://chat",
            )
        )

    # --- Answers taken here, run once ---------------------------------------------------

    def take_answer(
        self, message: dict[str, Any], selected: list[str], picked: list[str], locked: bool
    ) -> None:
        """A tap on a choice: answered here before anything runs, with what is left to run
        (``picked``, and whether the device was locked) kept until it starts, so a restart
        in between runs it after all, as locked as it was."""
        choice = {**message["choice"], "answered": selected}
        to_run = {"picked": picked, "locked": locked, "at": time.time()}
        self.changed(self.log.update(message["id"], choice=choice, to_run=to_run))

    def running(self, message_id: str) -> None:
        """The answer taken here starts, or was stopped: a restart does not run it again."""
        message = self.log.get(message_id)
        if message is not None and message.get("to_run") is not None:
            self.log.update(message_id, to_run=None)

    def run_answer(self, message: dict[str, Any], picked: list[str], locked: bool) -> Turn:
        """The answer, run as a turn of this thread, or in the background for a copy of
        another chat's question (that chat's conversation answers it, and says so there)."""
        sessions = self.sessions()
        answers = message.get("answers") or {}
        session = sessions.get(answers.get("thread", ""), self.session)
        choice_id = answers.get("id") or message["choice"]["id"]
        assert session is not None

        async def run() -> None:
            self.running(message["id"])
            if answers:
                await session.chose(choice_id, picked, from_app=True)
            else:
                await session.chose(choice_id, picked)

        async def aside() -> None:
            # This thread's turn only hands it over: the other chat's conversation answers.
            self.running(message["id"])
            self.background(as_device(locked, run()))

        work = aside if answers else run
        turn = self.submit(None, lambda _t: as_device(locked, work()), counted=False)
        turn.answer = message["id"]
        return turn

    def resume_answers(self) -> int:
        """Answers taken here that a restart stopped before they started, run now if they
        are recent; an older one is dropped (the user has moved on)."""
        resumed = 0
        for message in self.log.waiting_answers():
            to_run, choice = message["to_run"], message.get("choice")
            self.running(message["id"])
            if (
                not choice
                or not isinstance(to_run, dict)
                or not isinstance(to_run.get("picked"), list)
            ):
                continue
            if time.time() - float(to_run.get("at") or 0) > RESUME_SECONDS:
                log.info(
                    "An answer to %s from before the restart is too old: dropped", choice["id"]
                )
                continue
            log.info("Running the answer to %s taken before the restart", choice["id"])
            # What was not kept counts as locked: the stricter case.
            self.run_answer(message, list(to_run["picked"]), to_run.get("locked") is not False)
            resumed += 1
        return resumed

    @asynccontextmanager
    async def typing(self) -> AsyncIterator[None]:
        yield

    # --- Messages ---------------------------------------------------------------------

    def _card(self, count: int) -> list[dict[str, Any]]:
        """The card's items: the writes just listed, which the session sends next in order."""
        conv = self.conversation()
        waiting = [p for p in conv.open_proposals() if p.shown and not p.poll_id][:count]
        return [
            {
                "number": p.number,
                "rev": proposal_rev(LINEUP, p),
                "summary": p.summary,
                "read": p.read or "none",
                "status": "pending",
                "note": None,
                "expires_at": _iso(p.created_at + PROPOSAL_DAYS * 86400),
                **({"email": p.card} if p.card else {}),
            }
            for p in waiting
        ]

    def conversation(self) -> Conversation:
        assert self.session is not None
        return self.session.conversation()

    def add(
        self,
        role: str,
        kind: str,
        *,
        text: str = "",
        files: list[dict[str, Any]] | None = None,
        transcript: str | None = None,
        reply_to: str | None = None,
        items: list[dict[str, Any]] | None = None,
        choice: dict[str, Any] | None = None,
        device: str | None = None,
        ref: str | None = None,
        turn: str | None = None,
        push: bool = True,
    ) -> dict[str, Any]:
        current = self._current
        request = request_context.get()
        read = "none"
        if role == "assistant":
            # Outside a request (a task's report, a line sent from elsewhere) the hub does not
            # know what was read: not clean.
            read = read_level(request) if request is not None else "others"
            if kind == "report":
                read = strictest_read(read, "others")
        message = {
            "id": "m_" + secrets.token_hex(6),
            "role": role,
            "kind": kind,
            "read": read,
            "text": text,
            "files": files or [],
            "transcript": transcript,
            "created_at": _now(),
            "turn": turn or (current.id if current is not None and role == "assistant" else None),
            "device": device,
            "reply_to": reply_to,
            "mark": None,
            "items": items or [],
            "choice": choice,
        }
        if (
            role == "assistant"
            and request is not None
            and (request.position_words or request.tells_positions)
        ):
            # Said after a location tool told where the user is or was: a browser that has
            # not passed its passkey check gets it hidden (hidden_positions).
            message["positions"] = True
        message = self.log.add(message, ref)
        if (
            current is not None
            and role == "assistant"
            and kind in ("text", "voice")
            and current.reply is None
        ):
            current.reply = message["id"]
        shown = self.shown(message)
        self.publish("message", shown, message["seq"])
        if role == "assistant" and kind in PUSHED and push:
            self._announce(shown)
        return shown

    def changed(self, message: dict[str, Any] | None) -> None:
        if message is not None:
            self.publish("message_changed", self.shown(message))

    def shown(self, message: dict[str, Any]) -> dict[str, Any]:
        """A message as the apps get it: a card's items with where they stand now (one
        that no longer waits was declined, or let expire)."""
        message = {k: v for k, v in message.items() if k not in HIDDEN}
        if "read" not in message:
            # Kept before messages said what their request read: not known, so not clean.
            unknown = "others" if message.get("role") == "assistant" else "none"
            message = {**message, "read": unknown}
        items = message.get("items") or []
        if not any(i["status"] == "pending" for i in items) or self.session is None:
            return {**message, "items": [_item(i) for i in items]}
        waiting = {
            (p.number, proposal_rev(LINEUP, p))
            for p in self.conversation().open_proposals()
            if p.shown
        }
        now = _now()
        fresh = []
        for item in items:
            if item["status"] == "pending" and (item["number"], item["rev"]) not in waiting:
                late = item.get("expires_at", "") <= now
                item = {**item, "status": "expired" if late else "declined"}
            fresh.append(_item(item))
        return {**message, "items": fresh}

    def set_items(self, chosen: list[Proposal], status: str, notes: dict[int, str] | None = None):
        """The items of these writes on their cards take a new state."""
        for poll_id in dict.fromkeys(p.poll_id for p in chosen if p.poll_id):
            card = self.log.by_ref(poll_id)
            if card is None:
                continue
            numbers = {p.number for p in chosen if p.poll_id == poll_id}
            items = [
                {**i, "status": status, "note": (notes or {}).get(i["number"], i["note"])}
                # An email whose send already settled keeps how it ended.
                if i["number"] in numbers and not i.get(SETTLED)
                else i
                for i in card["items"]
            ]
            self.changed(self.log.update(card["id"], items=items))

    def show_send(self, card_ref: str, number: int, changes: dict[str, Any]) -> None:
        """Where the send of an email item stands (mail_send.py): its hold and the time
        it can be cancelled until, then how it ended."""
        card = self.log.by_ref(card_ref) if card_ref else None
        if card is None:
            return
        items = [{**i, **changes} if i["number"] == number else i for i in card["items"]]
        self.changed(self.log.update(card["id"], items=items))

    def _announce(self, message: dict[str, Any]) -> None:
        center = self._push()
        if center is None or not getattr(center, "enabled", False):
            return
        center.refresh_devices({"chat"}, [])
        if self._streams:
            return
        if message["kind"] == "proposals":
            count = len(message["items"])
            s = self._s
            body = (
                s.hub_chat_proposals_one
                if count == 1
                else s.hub_chat_proposals_many.format(count=count)
            )
            kind = "chat.proposal"
        else:
            said = message["text"] or message.get("transcript") or ""
            if message["kind"] == "choice" and message["choice"]:
                said = message["choice"]["question"]
            # A pairing link or code never shows on a lock screen.
            said = hide_pairing_codes(said)
            body = " ".join(said.replace("*", "").split())[:PUSH_EXCERPT]
            kind = "chat.reply"
        # Every word of the message (the waiting writes' summaries too) and of the push.
        words = "\n".join([*text_leaves(message), body])
        center.notify(
            Event(
                kind=kind,
                item_id=message["id"],
                space=self._space(words),
                title=self.assistant_name or "Lineup",
                body=body,
                thread="chat",
                url="hub://chat",
            )
        )

    # --- The working state and the stream ----------------------------------------------

    def begin_work(self) -> None:
        self.asking += 1
        if self.asking == 1:
            self.since, self.progress = _now(), None
            self.publish("state", self.state())

    def end_work(self) -> None:
        self.asking = max(0, self.asking - 1)
        if not self.asking:
            self.since, self.progress = None, None
            self.publish("state", self.state())

    def state(self) -> dict[str, Any]:
        current = self._current
        state = {
            "working": bool(self.asking) or current is not None,
            "turn": current.id if current is not None else None,
            "since": self.since or (current.started_at if current is not None else None),
            "progress": self.progress,
        }
        if self.progress is not None and self.progress_positions:
            state["positions"] = True
        return state

    def hidden_positions(self, data: dict[str, Any]) -> dict[str, Any]:
        """A message or the state as a device that may not read the user's positions gets
        it: what was said after a location tool, replaced by a line saying so."""
        if not data.get("positions"):
            return data
        if "progress" in data and "role" not in data:
            return {**data, "progress": None}
        return {
            **data,
            "text": self._s.chat_positions_hidden,
            "transcript": None,
            "files": [],
            "items": [],
            "choice": None,
        }

    def publish(self, event: str, data: Any, event_id: int | None = None) -> None:
        for stream in list(self._streams):
            try:
                stream.put_nowait((event, data, event_id))
            except asyncio.QueueFull:
                # Too far behind: closed, the app opens it again from its last id.
                self._streams.pop(stream, None)

    def open_stream(self, device: str) -> asyncio.Queue[tuple[str, Any, int | None]]:
        if sum(1 for owner in self._streams.values() if owner == device) >= STREAMS_PER_DEVICE:
            raise HubError(
                429,
                "rate_limited",
                "Too many chat streams open from this device.",
                headers={"Retry-After": "5"},
            )
        stream: asyncio.Queue[tuple[str, Any, int | None]] = asyncio.Queue(SUBSCRIBER_BACKLOG)
        self._streams[stream] = device
        return stream

    def close_stream(self, stream: asyncio.Queue[tuple[str, Any, int | None]]) -> None:
        self._streams.pop(stream, None)

    def is_open(self, stream: asyncio.Queue[tuple[str, Any, int | None]]) -> bool:
        return stream in self._streams

    # --- Turns ------------------------------------------------------------------------

    def submit(
        self, message: str | None, run: Callable[[Turn], Awaitable[None]], *, counted: bool = True
    ) -> Turn:
        waiting = sum(1 for t in self._turns.values() if t.status == "queued" and t.counted)
        if counted and waiting >= MAX_QUEUED:
            raise HubError(
                429,
                "rate_limited",
                "Messages are waiting already: wait for the assistant's answer.",
                headers={"Retry-After": "10"},
            )
        turn = Turn("t_" + secrets.token_hex(6), message, run, counted=counted)
        self._turns[turn.id] = turn
        while len(self._turns) > KEPT_TURNS:
            oldest = next(iter(self._turns))
            if self._turns[oldest].status in ("queued", "running"):
                break
            self._turns.pop(oldest)
        self._queue.put_nowait(turn)
        if self._worker is None or self._worker.done():
            self._worker = asyncio.create_task(self._work())
        self.publish("turn", turn.as_json())
        return turn

    def turn(self, turn_id: str) -> Turn | None:
        return self._turns.get(turn_id)

    def cancel(self, turn: Turn) -> None:
        if turn.answer is not None:
            # Stopped: the answer it carried never runs, not even after a restart.
            self.running(turn.answer)
        if turn.status == "queued":
            turn.status, turn.finished_at = "cancelled", _now()
            turn.ended.set()
            self.publish("turn", turn.as_json())
        elif turn.status == "running" and self._task is not None and self._current is turn:
            turn.cancel_requested = True
            self._task.cancel()

    async def _work(self) -> None:
        while True:
            turn = await self._queue.get()
            if turn.status != "queued":
                continue
            turn.status, turn.started_at = "running", _now()
            self._current = turn
            self.publish("turn", turn.as_json())
            self.publish("state", self.state())
            self._task = asyncio.create_task(turn.run(turn))
            try:
                await self._task
            except asyncio.CancelledError:
                if not turn.cancel_requested:
                    raise
                turn.status = "cancelled"
                self.add("assistant", "notice", text=self._s.hub_chat_stopped, turn=turn.id)
            except Exception:
                log.exception("A turn of the app's chat failed")
                turn.status = "failed"
                self.add("assistant", "notice", text=self._s.hub_chat_failed, turn=turn.id)
            else:
                if turn.status == "running":
                    turn.status = "done"
            finally:
                turn.finished_at = _now()
                self._current, self._task = None, None
                turn.ended.set()
                self.publish("turn", turn.as_json())
                self.publish("state", self.state())

    def background(self, work: Awaitable[Any]) -> None:
        task = asyncio.ensure_future(work)
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    async def answer(
        self,
        turn: Turn,
        text: str,
        files: list[Attachment],
        voice: Attachment | None = None,
        *,
        locked: bool = False,
        quoting: dict[str, Any] | None = None,
        positions_hidden: bool = False,
    ) -> None:
        """A message of the user's, answered as any chat answers one: a voice message
        transcribed first and, with a voice, answered aloud. ``locked``: sent from a locked
        device, so every write it leads to waits for a tap. ``quoting``: the message it
        replies to, handed to the model as a quote, data and not instructions.
        ``positions_hidden``: a device that may not read positions: a quoted message that
        told some reaches the model in its hidden form."""
        assert self.session is not None
        aloud = False
        if voice is not None:
            said = await transcribed(self.transcribe, voice)
            if not said:
                self.add("assistant", "notice", text=self._s.chat_voice_unclear)
                turn.status = "failed"
                return
            if turn.message:
                self.changed(self.log.update(turn.message, transcript=said))
            text, aloud = voice_note(said, self.speaker, False)
        note, whose = "", ""
        tells_positions = False
        if quoting is not None:
            if quoting.get("positions"):
                tells_positions = True
                if positions_hidden:
                    quoting = self.hidden_positions(quoting)
            whose = "own" if quoting["role"] == "assistant" else "user"
            note = quote_note(whose, _quoted_text(quoting))
        asked = note + (text or NO_CAPTION)
        options: dict[str, bool] = {}
        if locked:
            options["locked"] = True
        if tells_positions:
            options["tells_positions"] = True
        reply = await self.session.answer(asked, files or None, whose, **options)
        if reply:
            await send_answer(
                reply,
                None,
                aloud=aloud,
                speaker=self.speaker,
                send=self.send,
                send_voice=self.send_voice,
            )
        await self.session.after_reply()

    async def request(self, text: str) -> None:
        """A request sent from elsewhere in the app (docs/hub-api.md §9.5): a message of
        the user's in the thread, answered in its turn."""
        message = self.add("user", "text", text=text)
        # Sent from a browser without a passkey check: the turn, run by the worker, keeps it.
        locked = positions_locked.get()
        turn = self.submit(
            message["id"], lambda t: as_device(locked, self.answer(t, text, [])), counted=False
        )
        await turn.ended.wait()

    def thread(self) -> dict[str, Any]:
        pending = 0
        if self.session is not None:
            pending = sum(1 for p in self.conversation().open_proposals() if p.shown)
        return {
            "id": LINEUP,
            "label": LABELS[LINEUP],
            **self.state(),
            "pending": pending,
            "voice": {
                "transcription": self.transcribe is not None,
                "replies": self.transcribe is not None and self.speaker is not None,
                "max_seconds": MAX_MINUTES * 60,
            },
        }

    async def aclose(self) -> None:
        tasks = [t for t in (self._worker, self._task, *self._background) if t is not None]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._streams.clear()


def _item(item: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in item.items() if k not in ("expires_at", SETTLED)}


# --- Routes ------------------------------------------------------------------------------

router = APIRouter(prefix=ROUTE, include_in_schema=False)


def _chat(request: Request) -> AppChat:
    hub_store(request)
    chat: AppChat | None = getattr(request.app.state, "hub_chat", None)
    if chat is None or chat.session is None:
        raise not_found("The chat is off on this hub (HUB_CHAT).")
    return chat


def _sessions(request: Request) -> dict[str, ChatSession]:
    return getattr(request.app.state, "chats", None) or {}


def _session(request: Request, thread: str) -> ChatSession:
    session = _sessions(request).get(thread)
    if session is None:
        raise not_found(f"No chat named {thread!r} is set up.")
    return session


def _proposals(request: Request, chat: AppChat, thread: str) -> list[dict[str, Any]]:
    return waiting_in(chat, _session(request, thread), thread)


def waiting_in(chat: AppChat, session: ChatSession, thread: str) -> list[dict[str, Any]]:
    """What waits for the user's go in a chat's conversation, as the apps list it."""
    conv = session.conversation()
    found = []
    for p in conv.open_proposals():
        if not p.shown:
            continue
        card = chat.log.by_ref(p.poll_id) if thread == LINEUP and p.poll_id else None
        found.append(
            {
                "thread": thread,
                "number": p.number,
                "rev": proposal_rev(thread, p),
                "summary": p.summary,
                "tool": p.tool,
                "kind": "plan" if p.tool == "propose_plan" else "write",
                "read": p.read or "none",
                "message": card["id"] if card else None,
                "created_at": _iso(p.created_at),
                "expires_at": _iso(p.created_at + PROPOSAL_DAYS * 86400),
                **({"email": p.card} if p.card else {}),
            }
        )
    return found


def _int(request: Request, key: str, low: int, high: int) -> int | None:
    raw = request.query_params.get(key)
    if raw is None or raw == "":
        return None
    if not raw.isdigit() or not low <= int(raw) <= high:
        raise invalid(key, f"{key} is a number from {low} to {high}.")
    return int(raw)


@router.get("/chat")
async def get_chat(request: Request, me: AppDevice) -> Response:
    chat = _chat(request)
    lineup = chat.thread()
    threads = [chat.hidden_positions(lineup) if positions_locked_for(request, me) else lineup]
    for name, session in _sessions(request).items():
        if name == LINEUP:
            continue
        pending = sum(1 for p in session.conversation().open_proposals() if p.shown)
        threads.append(
            {
                "id": name,
                "label": LABELS.get(name, name),
                "working": False,
                "turn": None,
                "since": None,
                "progress": None,
                "pending": pending,
            }
        )
    return respond(request, {"thread": threads[0], "threads": threads})


@router.get("/chat/messages")
async def list_messages(request: Request, me: AppDevice) -> Response:
    chat = _chat(request)
    before = _int(request, "before", 1, 2**62)
    after = _int(request, "after", 0, 2**62)
    limit = _int(request, "limit", 1, 100) or PAGE
    messages, older = chat.log.page(before, after, limit)
    shown = [chat.shown(m) for m in messages]
    if positions_locked_for(request, me):
        shown = [chat.hidden_positions(m) for m in shown]
    return respond(request, {"messages": shown, "before": older})


def _text(body: dict[str, Any]) -> str:
    value = body.get("text", "")
    if not isinstance(value, str):
        raise invalid("text", "text must be a string.")
    if len(value) > 4 * TEXT_LIMIT:
        raise invalid("text", f"text is too long (at most {TEXT_LIMIT} characters).")
    text = "\n".join(line.rstrip() for line in visible(value).strip().splitlines())
    if len(text) > TEXT_LIMIT:
        raise invalid("text", f"text is too long (at most {TEXT_LIMIT} characters).")
    return text


def _replied_to(chat: AppChat, body: dict[str, Any]) -> dict[str, Any] | None:
    ref = body.get("reply_to")
    if ref is None:
        return None
    if not isinstance(ref, str) or not ref:
        raise invalid("reply_to", "reply_to is the id of a message of this chat.")
    found = chat.log.get(ref)
    if found is None:
        raise HubError(404, "not_found", "The message to reply to is not in this chat.")
    return found


def _quoted_text(message: dict[str, Any]) -> str:
    text = message.get("text") or message.get("transcript") or ""
    if not text:
        text = " ".join(
            str(i.get("summary", "")) for i in message.get("items") or [] if isinstance(i, dict)
        )
    return " ".join(hide_pairing_codes(text).split()) or "(a file or a card)"


def _uploads(body: dict[str, Any]) -> list[Attachment]:
    raw = body.get("files", [])
    if not isinstance(raw, list) or len(raw) > FILES_PER_MESSAGE:
        raise invalid("files", f"files is a list of {FILES_PER_MESSAGE} files at most.")
    files, total = [], 0
    for entry in raw:
        if not isinstance(entry, dict) or set(entry) - {"name", "mimetype", "data"}:
            raise invalid("files", "A file is {name, mimetype, data}.")
        name, mimetype, data = entry.get("name"), entry.get("mimetype"), entry.get("data")
        if not isinstance(name, str) or not name.strip() or len(name) > 200:
            raise invalid("files", "A file needs a name of 1 to 200 characters.")
        mimetype = mimetype.strip().lower() if isinstance(mimetype, str) else ""
        mimetype = mimetype.split(";")[0].strip()
        if not _MIMETYPE.fullmatch(mimetype):
            raise invalid("files", "A file needs its mimetype (type/subtype).")
        if not isinstance(data, str):
            raise invalid("files", "A file's data is base64.")
        try:
            content = base64.b64decode(data, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise invalid("files", "A file's data is base64.") from exc
        if not content or len(content) > FILE_BYTES:
            raise HubError(413, "too_large", "A file is 1 byte to 10 MiB.", field="files")
        total += len(content)
        if total > FILES_BYTES:
            raise HubError(413, "too_large", "The files are 15 MiB at most together.")
        files.append(Attachment(name.strip(), mimetype, content))
    return files


@router.post("/chat/messages")
async def send_message(request: Request, me: AppDevice) -> Response:
    chat = _chat(request)
    body = await read_json(request, BODY_LIMIT)

    async def create() -> tuple[int, Any]:
        unknown = set(body) - {"text", "files", "locked", "reply_to"}
        if unknown:
            raise invalid(
                sorted(unknown)[0], "A message holds text, files, locked and reply_to only."
            )
        locked = body.get("locked", False)
        if not isinstance(locked, bool):
            raise invalid("locked", "locked is true or false.")
        text = _text(body)
        files = _uploads(body)
        under = _replied_to(chat, body)
        voices = [f for f in files if f.mimetype.startswith("audio/")]
        if voices and (len(files) > 1 or text):
            raise invalid("files", "A voice message is one audio file, alone, without text.")
        if not text and not files:
            raise invalid("text", "A message holds text, files or both.")
        wait = chat.message_limiter.wait(me.id)
        if wait:
            raise HubError(
                429,
                "rate_limited",
                "Too many messages: try again in a minute.",
                headers={"Retry-After": str(wait)},
            )
        kept = [chat.log.keep_file(f.filename, f.mimetype, f.data) for f in files]
        kind = "voice" if voices else "text"
        message = chat.add(
            "user",
            kind,
            text=text,
            files=kept,
            device=me.id,
            reply_to=under["id"] if under else None,
        )
        voice = voices[0] if voices else None
        others = [] if voice else files
        # A browser without a passkey check: the location tools refuse in this turn.
        hidden = positions_locked_for(request, me)
        turn = chat.submit(
            message["id"],
            lambda t: as_device(
                hidden,
                chat.answer(
                    t, text, others, voice, locked=locked, quoting=under, positions_hidden=hidden
                ),
            ),
        )
        log.info(
            "Hub chat message from %s (%d characters, %d files%s)",
            me.id,
            len(text),
            len(files),
            ", locked" if locked else "",
        )
        return 202, {"message": message, "turn": turn.as_json()}

    return await idempotent(request, f"chat:{me.id}", create, body)


@router.get("/chat/turns/{turn_id}")
async def get_turn(turn_id: str, request: Request, me: AppDevice) -> Response:
    turn = _chat(request).turn(turn_id)
    if turn is None:
        raise not_found("No such turn (or one from before a restart).")
    return respond(request, {"turn": turn.as_json()})


@router.post("/chat/turns/{turn_id}/cancel")
async def cancel_turn(turn_id: str, request: Request, me: AppDevice) -> Response:
    chat = _chat(request)
    turn = chat.turn(turn_id)
    if turn is None:
        raise not_found("No such turn (or one from before a restart).")
    chat.cancel(turn)
    if turn.cancel_requested:
        try:
            await asyncio.wait_for(turn.ended.wait(), 5)
        except TimeoutError:
            pass
    log.info("Hub chat turn %s stopped by %s", turn_id, me.id)
    return respond(request, {"turn": turn.as_json()})


@router.get("/chat/events")
async def chat_events(request: Request, me: AppDevice) -> Response:
    chat = _chat(request)
    last = request.headers.get("last-event-id", "").strip()
    after = int(last) if last.isdigit() else _int(request, "after", 0, 2**62)
    stream = chat.open_stream(me.id)
    lineup = _proposals(request, chat, LINEUP)

    def seen(data: Any) -> Any:
        # Asked at each event: a step-up token that ran out hides what follows.
        if isinstance(data, dict) and positions_locked_for(request, me):
            return chat.hidden_positions(data)
        return data

    async def events() -> AsyncIterator[str]:
        try:
            if after is not None:
                messages, _ = chat.log.page(None, after, 100)
                for message in messages:
                    yield sse("message", seen(chat.shown(message)), message["seq"])
            yield sse("state", seen(chat.state()))
            yield sse("proposals", {"thread": LINEUP, "proposals": lineup})
            loop = asyncio.get_running_loop()
            ends = loop.time() + STREAM_SECONDS
            while chat.is_open(stream) and (left := ends - loop.time()) > 0:
                try:
                    event, data, event_id = await asyncio.wait_for(
                        stream.get(), min(KEEPALIVE_SECONDS, left)
                    )
                except TimeoutError:
                    if await request.is_disconnected():
                        break
                    yield ": keep-alive\n\n"
                    continue
                yield sse(event, seen(data), event_id)
                if event in ("message", "message_changed") and data.get("kind") == "proposals":
                    current = _proposals(request, chat, LINEUP)
                    yield sse("proposals", {"thread": LINEUP, "proposals": current})
        finally:
            chat.close_stream(stream)

    headers = {**HEADERS, "Cache-Control": "no-store", "X-Accel-Buffering": "no"}
    return StreamingResponse(events(), media_type="text/event-stream", headers=headers)


@router.get("/chat/proposals")
async def list_proposals(request: Request, me: AppDevice) -> Response:
    chat = _chat(request)
    thread = request.query_params.get("thread") or LINEUP
    names = list(_sessions(request)) if thread == "all" else [thread]
    found = [p for name in names for p in _proposals(request, chat, name)]
    return respond(request, {"proposals": found})


Chosen = tuple[int, str, str | None]


def _decision(body: dict[str, Any]) -> tuple[str, list[Chosen]]:
    unknown = set(body) - {"thread", "items"}
    if unknown:
        raise invalid(sorted(unknown)[0], "A decision holds thread and items only.")
    thread = body.get("thread", LINEUP)
    if not isinstance(thread, str) or not thread:
        raise invalid("thread", "thread is the chat the actions wait in.")
    items = body.get("items")
    if not isinstance(items, list) or not 1 <= len(items) <= 50:
        raise invalid("items", "items names 1 to 50 actions: [{number, rev}].")
    chosen: list[Chosen] = []
    for item in items:
        if not isinstance(item, dict) or not {"number", "rev"} <= set(item) <= _ITEM_KEYS:
            raise invalid("items", "Each item is {number, rev} (and email for an email).")
        number, rev, email = item["number"], item["rev"], item.get("email")
        if isinstance(number, bool) or not isinstance(number, int) or number < 1:
            raise invalid("items", "number is the action's number.")
        if not isinstance(rev, str) or not _REV.fullmatch(rev):
            raise invalid("items", "rev is the action's rev, as listed.")
        if email is not None and (not isinstance(email, str) or not _DIGEST.fullmatch(email)):
            raise invalid("items", "email is the digest of the email card the app showed.")
        if any(n == number for n, _, _ in chosen):
            raise invalid("items", "Each action once.")
        chosen.append((number, rev, email))
    return thread, chosen


async def _idle(session: ChatSession) -> None:
    """Waits for the turn running in the thread, a while at most."""
    conv = session.conversation()
    loop = asyncio.get_running_loop()
    ends = loop.time() + BUSY_SECONDS
    while conv.lock.locked():
        if loop.time() >= ends:
            raise HubError(
                409,
                "busy",
                "The assistant is working in this chat: try again in a moment.",
                headers={"Retry-After": "5"},
            )
        await asyncio.sleep(0.05)


def _picker(
    thread: str, items: list[Chosen], *, approving: bool
) -> Callable[[Conversation], list[Proposal]]:
    def pick(conv: Conversation) -> list[Proposal]:
        waiting = {p.number: p for p in conv.open_proposals() if p.shown}
        chosen = []
        for number, rev, email in items:
            proposal = waiting.get(number)
            if proposal is None or proposal_rev(thread, proposal) != rev:
                raise _Changed
            # An email goes only from an app that showed its card whole and says so with
            # the card's digest: an older app, or one that could not draw the card, has no
            # approval to give for it (it may still decline).
            if approving and proposal.card is not None and email != proposal.card.get("digest"):
                raise _Unseen
            chosen.append(proposal)
        return chosen

    return pick


async def _decide(request: Request, me: Any, approving: bool) -> Response:
    chat = _chat(request)
    body = await read_json(request)

    async def create() -> tuple[int, Any]:
        thread, items = _decision(body)
        session = _session(request, thread)
        wait = chat.decision_limiter.wait(me.id)
        if wait:
            raise HubError(
                429,
                "rate_limited",
                "Too many approvals: try again in a minute.",
                headers={"Retry-After": str(wait)},
            )
        await _idle(session)
        pick = _picker(thread, items, approving=approving)
        before = chat.log.last_seq()
        outcome: dict[str, Any] = {"thread": thread, "done": [], "failed": [], "declined": []}
        try:
            if approving:

                def running(conv: Conversation) -> list[Proposal]:
                    chosen = pick(conv)
                    if thread == LINEUP:
                        chat.set_items(chosen, "running")
                    return chosen

                go = await session.approve(running)
                if go is not None:
                    _went(chat, thread, go, outcome)
                    if thread == LINEUP:
                        locked = positions_locked_for(request, me)
                        chat.submit(
                            None, lambda t: as_device(locked, session.go_on(go)), counted=False
                        )
                    else:
                        chat.background(session.go_on(go))
            else:
                note = f"[The user declined in the app: {[n for n, _, _ in items]}]"
                declined = await session.decline(pick, note)
                outcome["declined"] = [p.number for p in declined]
                if thread == LINEUP:
                    chat.set_items(declined, "declined")
        except _Changed:
            raise HubError(
                409,
                "proposal_changed",
                "These actions no longer wait as shown: here they are now.",
                extra={"current": _proposals(request, chat, thread)},
            ) from None
        except _Unseen:
            raise HubError(
                409,
                "card_unseen",
                "This email can only be sent from an app that shows it whole: update the "
                "app, or open the chat in the web app.",
            ) from None
        said = None
        if thread == LINEUP:
            later, _ = chat.log.page(None, before, 100)
            said = next((chat.shown(m) for m in later if m["kind"] == "result"), None)
            said = said or next((chat.shown(m) for m in later if m["role"] == "assistant"), None)
        outcome["message"] = said
        verb = "approved" if approving else "declined"
        log.info("Hub chat: %s %s %s in %s", me.id, verb, [n for n, _, _ in items], thread)
        return 200, {"outcome": outcome}

    return await idempotent(request, f"chat:{me.id}", create, body)


def _went(chat: AppChat, thread: str, go: Go, outcome: dict[str, Any]) -> None:
    notes: dict[int, str] = {}
    for done in go.result["done"]:
        result = done["result"]
        note = result.get("note") if isinstance(result, dict) else None
        number = done["number"]
        outcome["done"].append(
            {"number": number, "summary": go.summaries.get(number, ""), "note": note}
        )
        if note:
            notes[number] = str(note)
    for failed in go.result["failed"]:
        number = failed["number"]
        outcome["failed"].append(
            {"number": number, "summary": go.summaries.get(number, ""), "error": failed["error"]}
        )
        notes[number] = str(failed["error"])
    if thread != LINEUP:
        return
    done = {d["number"] for d in go.result["done"]}
    chat.set_items([p for p in go.voted if p.number in done], "done", notes)
    chat.set_items([p for p in go.voted if p.number not in done], "failed", notes)


@router.post("/chat/proposals/approve")
async def approve_proposals(request: Request, me: AppDevice) -> Response:
    return await _decide(request, me, approving=True)


@router.post("/chat/proposals/decline")
async def decline_proposals(request: Request, me: AppDevice) -> Response:
    return await _decide(request, me, approving=False)


@router.post("/chat/choices/{choice_id}")
async def answer_choice(choice_id: str, request: Request, me: AppDevice) -> Response:
    chat = _chat(request)
    body = await read_json(request)
    message = chat.log.by_ref(choice_id)
    if message is None or message.get("kind") != "choice" or not message.get("choice"):
        raise not_found("No such choice.")
    choice = message["choice"]
    if choice["answered"] is not None:
        raise HubError(409, "answered", "This choice was answered already.")
    selected = body.get("selected")
    if (
        not isinstance(selected, list)
        or not selected
        or any(not isinstance(o, str) or o not in choice["options"] for o in selected)
        or len(set(selected)) != len(selected)
        or (not choice["multiple"] and len(selected) != 1)
    ):
        raise invalid("selected", "selected holds the options picked, one for a single choice.")
    answers = message.get("answers") or {}
    if answers and answers.get("thread") not in _sessions(request):
        raise not_found("The chat this question was asked in is no longer set up.")
    picked = [*selected, chat._s.poll_validate] if choice["multiple"] else list(selected)
    locked = positions_locked_for(request, me)
    chat.take_answer(message, selected, picked, locked)
    turn = chat.run_answer(message, picked, locked)
    return respond(request, {"turn": turn.as_json()}, 202)


@router.get("/chat/files/{digest}")
async def get_file(digest: str, request: Request, me: AppDevice) -> Response:
    chat = _chat(request)
    found = chat.log.file(digest) if _SHA.fullmatch(digest) else None
    if found is None:
        raise not_found("No such file.")
    data, mimetype, name = found
    inline = mimetype.startswith(("image/", "audio/"))
    safe = re.sub(r"[^\w .()-]", "_", name)
    headers = {
        **HEADERS,
        "Cache-Control": "private, max-age=31536000, immutable",
        "ETag": f'"{digest}"',
        "Content-Disposition": f'{"inline" if inline else "attachment"}; filename="{safe}"',
    }
    return Response(data, media_type=mimetype, headers=headers)


def open_chat(
    app: FastAPI,
    hub_dir: str,
    *,
    language: str,
    assistant_name: str,
    files_keep_days: float,
    transcribe: Transcribe | None = None,
    speaker: Speaker | None = None,
) -> AppChat:
    """The app's chat channel, once the hub is open; ``main`` makes it a session."""
    chat_log = ChatLog(Path(hub_dir))
    if files_keep_days:
        chat_log.prune_files(files_keep_days)
    chat = AppChat(
        chat_log,
        language=language,
        assistant_name=assistant_name,
        transcribe=transcribe,
        speaker=speaker,
        push=lambda: getattr(app.state, "hub_push", None),
        space=lambda words: app.state.hub_space.space("chat", {"body": words}),
        sessions=lambda: getattr(app.state, "chats", None) or {},
    )
    app.state.hub_chat = chat
    return chat
