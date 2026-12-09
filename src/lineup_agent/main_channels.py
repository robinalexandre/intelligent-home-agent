"""The main chats: where what the agent says by itself and the code's own questions go
(docs/hub-api.md §20.1, ``MAIN_CHANNELS``).

What the agent says by itself (a task's report, an alert, a coding job's news) and the
questions the code asks in a chat (a standing approval, a follow-up, the sentinel's new
device) went to the first chat set up. ``MainChats`` sends each of them to every main chat
instead: ``MAIN_CHANNELS`` in ``.env`` names them, and the user's choice in the app
(``GET``/``PUT /hub/v1/main-channels``, kept in ``HUB_DIR/main-channels.json``) wins over
it. Every send reads the current choice, so a change applies at once.

One state for a question asked in several chats: it keeps one id (the first chat's that
took it) and each chat's copy is noted in ``DATA_DIR/main-chat-questions.json``. The first
tap that picks something, in any chat, wins: the other copies are closed (marked done, an
app's choice answered) and a later tap in one of them does not run and is told so. A chat
that fails to take a message or a question never stops the others; the caller only sees a
failure when none took it.

What waits for the user's go stays in the conversation it was parked in, the first main
chat's for a task; the app lists every chat's (``GET /chat/proposals?thread=all``). The
user's own messages are answered in the chat they wrote in only.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, Request, Response

from lineup_agent.chat import DONE, same_message
from lineup_agent.chat_session import ChatReports, ChatSession
from lineup_agent.config import MAIN_CHANNELS, Settings, parse_main_channels
from lineup_agent.conversations import Attachment, Conversation
from lineup_agent.deliver import DeliveryError
from lineup_agent.hub import ROUTE, AppDevice, invalid, not_found, read_json, respond
from lineup_agent.hub_store import iso
from lineup_agent.i18n import LANGUAGES, strings

log = logging.getLogger(__name__)

CHOICE_FILE = "main-channels.json"
QUESTIONS_FILE = "main-chat-questions.json"
# The questions kept with their copies: far more than ever wait at once.
KEEP_QUESTIONS = 200
LABELS = {"lineup": "Lineup", "whatsapp": "WhatsApp", "telegram": "Telegram"}
APP = "lineup"
NEEDS = {
    "lineup": "HUB_ENABLED, HUB_CHAT",
    "whatsapp": "WAHA_URL, WAHA_API_KEY, WHATSAPP_CHAT_ID",
    "telegram": "TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_IDS",
}
_MISSING = {
    "en": "Needs {settings} on the server.",
    "fr": "Il faut {settings} sur le serveur.",
    "es": "Hace falta {settings} en el servidor.",
    "zh": "需要在服务器上设置 {settings}。",
}

# A code question's answer: (chat tapped in, the question's id, the copy's id there,
# the options picked) -> what to say under the copy, "" for nothing, None when the
# question is not this answer's.
Answer = Callable[[ChatSession, str, str, list[str]], Awaitable[str | None]]


def _write_json(path: Path, content: Any) -> None:
    """Written whole or not at all, mode 600."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.stem}-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            json.dump(content, file, ensure_ascii=False, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _read_json(path: Path | None) -> Any:
    if path is None:
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        log.warning("%s unreadable (%s): ignored", path, exc)
        return None


# --- The choice ---------------------------------------------------------------------------


class MainChoice:
    """Which chats are main: the app's choice (``main-channels.json``, without the hub
    none) over ``MAIN_CHANNELS``, among the chats set up (``configured``, in the order
    they were built: the first one is where a task runs)."""

    def __init__(
        self,
        path: Path | None,
        env: str,
        configured: Callable[[], list[str]],
        *,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self.path = path
        self.env = parse_main_channels(env)
        self.configured = configured
        self.now = now or (lambda: datetime.now(UTC))
        self._lock = threading.Lock()
        self._saved = self._read()

    def _read(self) -> dict[str, Any]:
        data = _read_json(self.path)
        if not isinstance(data, dict) or not isinstance(data.get("main"), list):
            if data is not None:
                log.warning("%s holds no main chats: MAIN_CHANNELS applies", self.path)
            return {}
        main = [c for c in data["main"] if isinstance(c, str) and c in MAIN_CHANNELS]
        return {**data, "main": list(dict.fromkeys(main))} if main else {}

    def _among(self, wanted: tuple[str, ...] | list[str]) -> list[str]:
        """``wanted`` among the chats set up, in their order; the first set up for ()."""
        configured = self.configured()
        if not wanted:
            return configured[:1]
        return [c for c in configured if c in wanted]

    def default(self) -> list[str]:
        """The main chats ``.env`` gives; the first set up when it names none of them."""
        return self._among(self.env) or self._among(())

    def chosen(self) -> list[str] | None:
        with self._lock:
            return list(self._saved["main"]) if self._saved else None

    def main(self) -> list[str]:
        """The main chats now, in the order of ``configured``: the app's choice among the
        chats set up, else ``.env``'s, else the first set up."""
        chosen = self.chosen()
        return (self._among(chosen) if chosen else []) or self.default()

    def set(self, main: list[str], by: str) -> None:
        if self.path is None:
            raise RuntimeError("No hub folder to keep the choice in.")
        content = {"main": list(main), "updated_at": iso(self.now()), "updated_by": by}
        with self._lock:
            _write_json(self.path, content)
            self._saved = content

    def as_json(self, language: str) -> dict[str, Any]:
        configured, main = self.configured(), self.main()
        saved = self._saved if self.chosen() else {}
        words = _MISSING.get(language, _MISSING["en"])
        return {
            "channels": [
                {
                    "id": channel,
                    "label": LABELS[channel],
                    "configured": channel in configured,
                    "main": channel in main,
                    "missing": None
                    if channel in configured
                    else words.format(settings=NEEDS[channel]),
                }
                for channel in MAIN_CHANNELS
            ],
            "main": [c for c in MAIN_CHANNELS if c in main],
            "default": [c for c in MAIN_CHANNELS if c in self.default()],
            "chosen_in_app": bool(saved),
            "updated_at": saved.get("updated_at"),
            "updated_by": saved.get("updated_by"),
        }


# --- One question, several chats -----------------------------------------------------------


class Questions:
    """The code's questions asked in several chats: each one's id and its copy in each
    chat, and the chat that answered it first (``DATA_DIR/main-chat-questions.json``)."""

    def __init__(self, path: Path | None, keep: int = KEEP_QUESTIONS) -> None:
        self.path = path
        self.keep = keep
        data = _read_json(path)
        self._entries: list[dict[str, Any]] = (
            [e for e in data if isinstance(e, dict) and isinstance(e.get("copies"), dict)]
            if isinstance(data, list)
            else []
        )

    def _save(self) -> None:
        if self.path is None:
            return
        try:
            _write_json(self.path, self._entries)
        except OSError as exc:
            log.warning("The main chats' questions not kept: %s", exc)

    def asked(self, copies: dict[str, str]) -> str:
        """A question sent: its id is the first chat's copy."""
        question_id = next(iter(copies.values()))
        self._entries = [*self._entries, {"id": question_id, "copies": copies, "by": None}][
            -self.keep :
        ]
        self._save()
        return question_id

    def find(self, chat: str, copy_id: str) -> dict[str, Any] | None:
        return next(
            (
                e
                for e in reversed(self._entries)
                if same_message(str(e["copies"].get(chat, "")), copy_id)
            ),
            None,
        )

    def answered(self, entry: dict[str, Any], chat: str) -> None:
        entry["by"] = chat
        self._save()


class MainChats:
    """Every main chat, for what the code sends by itself; the first is where a task runs
    and what it parks waits."""

    def __init__(
        self,
        chats: dict[str, ChatSession],
        choice: MainChoice,
        questions: Questions,
        language: str = "en",
    ) -> None:
        self.chats = chats
        self.choice = choice
        self.questions = questions
        self._s = strings(language)

    @classmethod
    def of(cls, chats: dict[str, ChatSession], language: str = "en") -> MainChats:
        """The first of ``chats`` alone, kept nowhere: code handed a bare dict of chats."""
        return cls(chats, MainChoice(None, "", lambda: list(chats)[:1]), Questions(None), language)

    def sessions(self) -> list[ChatSession]:
        return [self.chats[name] for name in self.choice.main() if name in self.chats]

    @property
    def first(self) -> ChatSession | None:
        found = self.sessions()
        return found[0] if found else None

    async def _each(
        self, what: str, call: Callable[[ChatSession], Awaitable[Any]]
    ) -> list[ChatSession]:
        """``call`` in every main chat, each whatever the others do: the ones that took
        it. None took it: the first one's error is raised."""
        took: list[ChatSession] = []
        error: Exception | None = None
        for session in self.sessions():
            try:
                await call(session)
            except Exception as exc:
                log.warning("Could not send %s in the chat (%s): %s", what, session.name, exc)
                error = error or exc
                continue
            took.append(session)
        if not took and error is not None:
            raise error
        return took

    async def send(self, text: str) -> bool:
        """A line in every main chat; False when none took it (or there is none)."""
        try:
            return bool(await self._each("a message", lambda s: s.channel.send(text)))
        except Exception:
            return False

    async def send_file(self, file: Attachment, caption: str) -> None:
        async def both(session: ChatSession) -> None:
            await session.channel.send(caption)
            await session.channel.send_file(file)

        await self._each("a picture", both)

    async def ask(self, question: str, options: list[str], multiple: bool = False) -> str | None:
        """The question in every main chat, one state for all: its id, the first chat's.
        None when no chat gave an id; the first chat's error when none took it."""
        copies: dict[str, str] = {}

        async def send(session: ChatSession) -> None:
            sent = await session.channel.send_choices(question, options, multiple)
            if sent:
                copies[session.name] = sent

        await self._each("a question", send)
        return self.questions.asked(copies) if copies else None

    def answers(self, answer: Answer) -> None:
        """``answer`` takes the taps on the code's questions, in every chat."""
        for session in self.chats.values():

            async def tapped(
                choice_id: str, selected: list[str], session: ChatSession = session
            ) -> str | None:
                return await self._tapped(session, answer, choice_id, selected)

            session.code_answers.append(tapped)

    async def _tapped(
        self, session: ChatSession, answer: Answer, choice_id: str, selected: list[str]
    ) -> str | None:
        entry = self.questions.find(session.name, choice_id)
        if entry is None:
            # Asked before the main chats, in this chat alone.
            return await answer(session, choice_id, choice_id, selected)
        by = entry.get("by")
        if by is not None and by != session.name:
            return self._s.answered_elsewhere.format(channel=LABELS.get(by, by))
        if by is None and selected:
            # The first tap that picks something, whatever it answers, closes the others.
            self.questions.answered(entry, session.name)
            await self._close_copies(entry, session.name, selected)
        return await answer(session, str(entry["id"]), choice_id, selected)

    # --- The app's chat beside a messaging app ---------------------------------------

    def _app(self) -> Any:
        """The app's chat channel while it is a main chat, else None."""
        session = self.chats.get(APP)
        return session.channel if session is not None and APP in self.choice.main() else None

    def join_app(self) -> None:
        """What the agent asks and leaves waiting in a messaging app shows in the app's chat
        too, while both are main chats: a question as a choice to tap there (its answer
        goes back to the messaging app's conversation, which replies there), and the writes
        that wait as that chat's count, with a push while no app is open."""
        for name, session in self.chats.items():
            if name == APP:
                continue

            async def copy(
                question: dict, sent: str, name: str = name, session: ChatSession = session
            ) -> None:
                app = self._app()
                if app is None or not hasattr(app, "copy_choice") or name not in self.choice.main():
                    return
                # Only a question the agent asked from the user's own words, in a chat where
                # nothing waits for a go: a tap in the app is never taken for one.
                waiting = any(p.shown for p in session.conversation().open_proposals())
                if question.get("clean") is not True or waiting:
                    return
                question["copies"] = {
                    APP: app.copy_choice(
                        question["question"],
                        question["options"],
                        bool(question.get("multiple")),
                        thread=name,
                        answers=sent,
                    )
                }

            async def waiting(count: int, name: str = name) -> None:
                app = self._app()
                if app is not None and hasattr(app, "announce_elsewhere"):
                    app.announce_elsewhere(name)

            session.question_sent.append(copy)
            session.question_answered.append(self._close_app_copy)
            session.writes_sent.append(waiting)

    def _close_app_copy(self, question: dict, selected: list[str]) -> None:
        """A question answered in its own chat: its copy in the app shows that answer."""
        session = self.chats.get(APP)
        close = getattr(session.channel, "close_choice", None) if session is not None else None
        for copy_id in (question.get("copies") or {}).values():
            if close is not None:
                close(copy_id, selected)

    async def _close_copies(self, entry: dict[str, Any], by: str, selected: list[str]) -> None:
        for name, copy_id in entry["copies"].items():
            other = self.chats.get(name)
            if name == by or other is None:
                continue
            close = getattr(other.channel, "close_choice", None)
            try:
                if close is not None:
                    close(copy_id, selected)
                else:
                    await other.channel.mark(copy_id, DONE)
            except Exception as exc:
                log.warning("Could not close a question's copy (%s): %s", name, exc)


class MainReports:
    """What the agent says by itself, in every main chat (a ``deliver.ReportChannel``):
    the task runs in the first one's conversation, which holds what it parks."""

    display = ChatReports.display
    reaches = ChatReports.reaches

    def __init__(self, chats: MainChats) -> None:
        self._chats = chats

    @property
    def name(self) -> str:
        return "+".join(s.name for s in self._chats.sessions()) or "chat"

    @property
    def conversation_id(self) -> str | None:
        first = self._chats.first
        return first.conversation().id if first is not None else None

    @property
    def option_chars(self) -> int | None:
        first = self._chats.first
        return first.channel.option_chars if first is not None else None

    async def send(self, title: str, text: str) -> None:
        try:
            took = await self._chats._each(
                "a report", lambda session: ChatReports(session).send(title, text)
            )
        except Exception as exc:
            raise DeliveryError(str(exc)) from exc
        if not took:
            raise DeliveryError("no main chat")

    async def share_files(self, conv: Conversation, actions: list[dict]) -> None:
        for session in self._chats.sessions():
            try:
                await session.share_files(conv, actions)
            except httpx.HTTPError as exc:
                log.warning("Could not share a file in the chat (%s): %s", session.name, exc)


def open_main_chats(settings: Settings, chats: dict[str, ChatSession], hub_on: bool) -> MainChats:
    """The main chats over the chats built; the app's choice is kept with the hub only."""
    choice = MainChoice(
        Path(settings.hub_path) / CHOICE_FILE if hub_on else None,
        settings.main_channels,
        lambda: [name for name in chats if name in MAIN_CHANNELS],
    )
    questions = Questions(Path(settings.data_dir) / QUESTIONS_FILE)
    main = MainChats(chats, choice, questions, settings.language)
    main.join_app()
    return main


# --- Routes --------------------------------------------------------------------------------

router = APIRouter(prefix=ROUTE, include_in_schema=False)


def _language(request: Request) -> str:
    asked = request.query_params.get("lang", "").strip().lower()
    if asked in LANGUAGES:
        return asked
    for part in request.headers.get("accept-language", "").split(","):
        tag = part.split(";")[0].strip().lower()[:2]
        if tag in LANGUAGES:
            return tag
    return request.app.state.settings.language


def _choice(request: Request) -> MainChoice:
    chats: MainChats | None = getattr(request.app.state, "main_chats", None)
    if getattr(request.app.state, "hub", None) is None or chats is None:
        raise not_found("The hub is off on this server (HUB_ENABLED).")
    if chats.choice.path is None:
        raise not_found("The hub is off on this server (HUB_ENABLED).")
    return chats.choice


@router.get("/main-channels")
async def get_main_channels(request: Request, me: AppDevice) -> Response:
    return respond(request, _choice(request).as_json(_language(request)))


@router.put("/main-channels")
async def set_main_channels(request: Request, me: AppDevice) -> Response:
    """The chats the agent writes to and asks its questions in, for every device. Only the
    app's own device token may change it: no tool of the model, no deep link."""
    choice = _choice(request)
    body = await read_json(request)
    main = body.get("main")
    if not isinstance(main, list) or any(not isinstance(c, str) for c in main):
        raise invalid("main", "main is a list of chat channel ids.")
    main = list(dict.fromkeys(main))
    if not main:
        raise invalid("main", "Keep at least one main channel.")
    if unknown := [c for c in main if c not in MAIN_CHANNELS]:
        raise invalid("main", f"No chat channel named {unknown[0]!r}.")
    configured = choice.configured()
    if missing := [c for c in main if c not in configured]:
        raise invalid("main", f"{LABELS[missing[0]]} is not set up on this server.")
    before = choice.main()
    choice.set([c for c in MAIN_CHANNELS if c in main], me.id)
    if choice.main() != before:
        log.info("Main chats: %s, chosen by %s", ", ".join(choice.main()), me.id)
        if (push := getattr(request.app.state, "hub_push", None)) is not None:
            push.refresh_devices({"main_channels"}, [])
    return respond(request, choice.as_json(_language(request)))
