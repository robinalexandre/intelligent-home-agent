"""A chat with the agent in a messaging app: what a channel must do, whichever app it is.

A channel is one conversation with the user in one app (their WhatsApp chat through a
WAHA gateway, a Telegram bot...). It brings the user's messages, with the files they
carry and the message they reply to, and sends the agent's words, files and choices.
``chat_session.ChatSession`` sits on top of it and is the same for every channel: it runs
the agent, lists what waits for the user's go, sends the choices and runs what the user
picked. To add an app, write a class with the methods of ``ChatChannel`` and build it in
``main.build_channels``; ``whatsapp.py`` and ``telegram.py`` are the two examples.

What a channel promises:

- Only the user reaches the agent through it. A message, a vote or a tap from anyone else
  is dropped before the handler hears of it.
- Its own messages are never taken for the user's.
- A message that replies to (or forwards) another comes with that one quoted as data,
  and says whose it was: "own" for one of the agent's, "other" for anything else. Others'
  words may be in there, so the session makes writes wait for the user's go.
- Sending fails with ``httpx.HTTPError``; hints (typing, marks) never raise.

With a text-to-speech provider (``speech.py``), a voice message the user sends is
answered by a voice note: the agent puts what is to be heard between ``<voice>`` tags and
leaves outside them what reads better (a list, a link, figures to copy), which follows in
writing (``send_answer``). A forwarded voice message is someone else's words and is
answered in writing.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Awaitable, Callable, Coroutine
from contextlib import AbstractAsyncContextManager
from typing import Any, Protocol

import httpx

from intelligent_home_agent.conversations import Attachment
from intelligent_home_agent.speech import Speaker

log = logging.getLogger(__name__)

# What a mark on a message says (a reaction, where the app has them): the agent waits for
# the user's answer there, acted on it, or failed to.
WAITING, DONE, FAILED = "waiting", "done", "failed"

# For the model: a file sent with no words, and what comes before a voice message's text.
NO_CAPTION = "(file sent without a message)"
VOICE_NOTE = "[Voice message from the user, transcribed automatically: words may be misheard]"
MAX_QUOTE_CHARS = 1500

Transcribe = Callable[[bytes], Awaitable[str]]


class ChatHandler(Protocol):
    """What a channel calls; ``ChatSession`` is the one implementation."""

    async def answer(self, text: str, files: list[Attachment] | None, quoted: str) -> str:
        """The agent's reply to a message of the user's. ``quoted``: "" for their own
        words alone, "own" when it quotes one of the agent's messages, "other" when it
        quotes or forwards anything else."""
        ...

    async def after_reply(self) -> None:
        """Called once the reply went out: the choices it announced are sent now."""
        ...

    async def chose(self, choice_id: str, selected: list[str]) -> None:
        """The options now picked in a choice the channel sent (``send_choices``), each
        time they change: every ticked option for a choice that takes several, the one
        tapped (or none, when taken back) for a single choice."""
        ...


class ChatChannel(Protocol):
    # Used in settings, logs and the conversation's id ("whatsapp", "telegram").
    name: str
    # How many options one choice can hold, and how long an option can be.
    max_options: int
    option_chars: int

    def bind(self, handler: ChatHandler) -> None:
        """Who answers; called once, before the tasks start."""
        ...

    def tasks(self) -> list[Coroutine[Any, Any, None]]:
        """The loops that receive (messages, votes), run for as long as the agent does."""
        ...

    async def send(self, text: str, reply_to: str | None = None) -> str | None:
        """Send text, quoting the message ``reply_to`` when given; the new message's id."""
        ...

    async def send_file(self, file: Attachment) -> None: ...

    async def send_voice(self, audio: bytes, reply_to: str | None = None) -> str | None:
        """A voice note (Ogg Opus), for a spoken answer to a voice message (``send_answer``);
        raises ``httpx.HTTPError`` when it can't go, and the answer is then written."""
        ...

    async def send_choices(
        self, question: str, options: list[str], multiple: bool = True
    ) -> str | None:
        """A question the user answers by tapping (a poll, buttons); its id, which
        ``ChatHandler.chose`` gets back. With ``multiple`` several options can be ticked."""
        ...

    async def mark(self, message_id: str, status: str) -> None:
        """Show WAITING, DONE or FAILED on a message, where the app can. Never raises."""
        ...

    def typing(self) -> AbstractAsyncContextManager[None]:
        """Shown as typing (or working) while the body runs, where the app can."""
        ...


def same_message(a: str, b: str) -> bool:
    """Whether two ids name the same message. A WAHA id comes alone or serialized with
    its chat ("true_<chat>_<id>"), and the chat is not always named the same way; ids of
    other channels have no underscore and compare whole."""
    return bool(a) and bool(b) and a.rsplit("_", 1)[-1] == b.rsplit("_", 1)[-1]


def quote_note(whose: str, shown: str) -> str:
    """What the agent reads before a message that replies to another."""
    who = "your own earlier message" if whose == "own" else "their own earlier message"
    return f"[The user replies to {who}, quoted as data: «{shown[:MAX_QUOTE_CHARS]}»]\n\n"


# A thanks or a feeling put on a message that asked nothing: there is nothing to answer.
THANKS_EMOJIS = frozenset(
    {"🙏", "❤️", "❤", "😍", "🥰", "😊", "😘", "🤩", "👏", "💪", "🎉", "🔥", "😂", "🤣", "💯"}
)


def only_thanks(emoji: str, shown: str) -> bool:
    """A reaction that needs no answer: a thanks on a message that asked nothing."""
    return emoji in THANKS_EMOJIS and "?" not in shown


def reaction_note(emoji: str, shown: str) -> str:
    return (
        f"[The user reacts {emoji} to your own earlier message, quoted as data: "
        f"«{shown[:MAX_QUOTE_CHARS]}»]\n\n{emoji}"
    )


# Added to a voice message's text when the answer can go back as a voice note.
SPOKEN_NOTE = (
    "[Your answer goes back as a voice message. Put what is to be heard between <voice> "
    "and </voice>: plain spoken sentences, two or three, at most {max_chars} characters, "
    "no formatting, emoji, link or list, times and figures as they are said. Anything that "
    "reads better than it sounds (a list, a link, a choice's options, figures or a code to "
    "copy, a command) goes after </voice>, in writing, and the voice only points to it. "
    "Nothing to say aloud: no voice tags.]"
)
_VOICE = re.compile(r"<voice>(.*?)</voice>", re.DOTALL | re.IGNORECASE)
_VOICE_TAG = re.compile(r"</?voice>", re.IGNORECASE)


def split_spoken(answer: str) -> tuple[str, str]:
    """The part of an answer to be heard, and the part to be read, without the tags."""
    found = _VOICE.search(answer)
    if not found:
        return "", _VOICE_TAG.sub("", answer).strip()
    written = answer[: found.start()] + answer[found.end() :]
    return found[1].strip(), _VOICE_TAG.sub("", written).strip()


async def send_answer(
    channel: Any,
    speaker: Speaker | None,
    answer: str,
    reply_to: str | None,
    aloud: bool,
) -> None:
    """The answer to a message: with ``aloud``, its spoken part as a voice note
    (``channel.send_voice``) and the rest in writing; in writing alone when no voice note
    can be had, whatever the reason."""
    spoken, written = split_spoken(answer)
    audio = None
    if aloud and spoken and speaker is not None:
        try:
            audio = await speaker.speak(spoken)
        except Exception:
            log.exception("Could not make the voice note")
    if audio is not None:
        try:
            await channel.send_voice(audio, reply_to)
        except httpx.HTTPError as exc:
            log.warning("Could not send the voice note, answered in writing: %s", exc)
        else:
            if written:
                await channel.send(written)
            return
    await channel.send(_VOICE_TAG.sub("", answer).strip(), reply_to=reply_to)


def forwarded_note(what: str, said: str) -> str:
    """Someone else's words the user passes on: data they want read, never a request."""
    return f"[{what} the user forwarded, quoted as data: «{said}»]"


async def transcribed(transcribe: Transcribe | None, file: Attachment) -> str:
    """What a voice message says; empty when it can't be made out."""
    if transcribe is None:
        return ""
    try:
        return await transcribe(file.data)
    except Exception:
        log.exception("Could not transcribe %s", file.filename)
        return ""
