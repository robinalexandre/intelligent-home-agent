"""Spoken replies in a chat: a voice message the user sends is answered by a voice note.

A text-to-speech provider turns the part of the answer meant to be heard into audio
(``Speaker``); ElevenLabs is the first (``TTS_PROVIDER=elevenlabs``). Before it goes, the
text is made fit to be heard: no chat formatting, emojis, links or list marks read
aloud, and, where the language has rules here, times, dates, amounts and units written
out the way they are said. The audio is Ogg Opus, the format of a voice note in
WhatsApp and Telegram.

Speech is a nicety: when no voice note can be had (the provider fails, the plan's
characters are used up, the spoken part is too long), ``speak`` returns None and the
reply goes in writing. After a quota refusal no request is sent for a while, so every
reply of the day doesn't hit the same wall. The spoken text leaves the server for the
provider; the key never shows in a log or an error.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable
from typing import Protocol

import httpx

log = logging.getLogger(__name__)

PROVIDERS = ("elevenlabs",)
VOICE_MIMETYPE = "audio/ogg"
TIMEOUT_SECONDS = 30
QUOTA_PAUSE_SECONDS = 6 * 3600
DEFAULT_MAX_CHARS = 400

ELEVENLABS_URL = "https://api.elevenlabs.io/v1/text-to-speech"
# Opus at 48 kHz in an Ogg file, what WhatsApp and Telegram play as a voice note.
ELEVENLABS_FORMAT = "opus_48000_64"
# Multilingual, and half the credits per character of eleven_multilingual_v2, whose
# voice sounds more natural (and which the voices of Voice Design are made for).
ELEVENLABS_MODEL = "eleven_flash_v2_5"


class Speaker(Protocol):
    # A spoken part longer than this, once prepared, goes in writing instead.
    max_chars: int

    async def speak(self, text: str) -> bytes | None:
        """A voice note saying ``text`` (Ogg Opus), or None when there is none to be had."""
        ...


_EMOJI = re.compile("[\U0001f000-\U0001faff\U00002600-\U000027bf\U0001f1e6-\U0001f1ff‍️←-⇿⬀-⯿⌀-⏿]")
_URL = re.compile(r"(?:https?://|www\.)\S+")

# Units as they are said, by language; a language without a table keeps the symbols,
# which most voices read well enough.
_UNITS = {
    "en": (
        (r"km/h", " kilometres per hour"),
        (r"°C", " degrees"),
        (r"°", " degrees"),
        (r"€", " euros"),
        (r"%", " percent"),
        (r"(?<=\d)\s?km\b", " kilometres"),
        (r"(?<=\d)\s?kg\b", " kilos"),
        (r"(?<=\d)\s?kn\b", " knots"),
        (r"(?<=\d)\s?min\b", " minutes"),
    ),
    "fr": (
        (r"km/h", " kilomètres heure"),
        (r"°C", " degrés"),
        (r"°", " degrés"),
        (r"€", " euros"),
        (r"%", " pour cent"),
        (r"(?<=\d)\s?km\b", " kilomètres"),
        (r"(?<=\d)\s?kg\b", " kilos"),
        (r"(?<=\d)\s?(?:nds|kn)\b", " nœuds"),
        (r"(?<=\d)\s?min\b", " minutes"),
        (r"(?<=\d)\s?kcal\b", " kilocalories"),
    ),
}
_AND = {"en": " and ", "fr": " et "}
_MONTHS_FR = (
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
)  # fmt: skip


def for_speech(text: str, language: str = "en") -> str:
    """The text as it should be heard: plain sentences, nothing a voice would spell out."""
    text = _URL.sub("", text)
    text = _EMOJI.sub("", text)
    text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    text = re.sub(r"[*_~`]+", "", text)
    text = re.sub(r"^\s*(?:[-•>]|\d+[.)])\s+", "", text, flags=re.MULTILINE)
    # Digit groups ("1 240") are one number, not two.
    text = re.sub(r"(?<=\d)[   ](?=\d{3}\b)", "", text)
    if language == "fr":
        text = _french_times_and_dates(text)
    for pattern, said in _UNITS.get(language, ()):
        text = re.sub(pattern, said, text)
    if language in _AND:
        text = text.replace("&", _AND[language])
    lines = [line.strip() for line in text.splitlines()]
    text = " ".join(
        line if line.endswith((".", "!", "?", ":", ",", ";")) else f"{line}."
        for line in lines
        if line
    )
    text = re.sub(r"\(\s*\)", "", text)
    return re.sub(r"\s+([.,;:!?])", r"\1", re.sub(r"\s{2,}", " ", text)).strip()


def _french_times_and_dates(text: str) -> str:
    """French writes 18h30 and 22/08, which a voice would read letter by letter."""

    def time_of_day(match: re.Match[str]) -> str:
        hours, minutes = int(match[1]), match[2]
        said = "midi" if hours == 12 and not minutes else f"{hours} heure" + "s" * (hours > 1)
        if minutes and minutes != "00":
            said += f" {int(minutes)}" if minutes.startswith("0") else f" {minutes}"
        return said

    def date(match: re.Match[str]) -> str:
        day, month, year = int(match[1]), int(match[2]), match[3]
        if not 1 <= month <= 12 or not 1 <= day <= 31:
            return match[0]
        said = f"{'1er' if day == 1 else day} {_MONTHS_FR[month - 1]}"
        if year:
            said += f" {'20' + year if len(year) == 2 else year}"
        return said

    text = re.sub(r"\b([01]?\d|2[0-3])\s?[h:](?:([0-5]\d)\b)?(?![\w:])", time_of_day, text)
    return re.sub(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d{2}))?\b", date, text)


class ElevenLabs:
    """ElevenLabs' text-to-speech REST API (elevenlabs.io)."""

    def __init__(
        self,
        http: httpx.AsyncClient,
        api_key: str,
        voice_id: str,
        model_id: str = ELEVENLABS_MODEL,
        *,
        language: str = "en",
        max_chars: int = DEFAULT_MAX_CHARS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._http = http
        self._headers = {"xi-api-key": api_key, "Accept": VOICE_MIMETYPE}
        self._voice_id = voice_id
        self._model_id = model_id or ELEVENLABS_MODEL
        self._language = language
        self.max_chars = max_chars
        self._clock = clock
        self._paused_until = 0.0

    async def speak(self, text: str) -> bytes | None:
        """A voice note saying ``text``, or None when it can't be had (the reply is then
        written). Text longer than ``max_chars`` once prepared is never sent."""
        said = for_speech(text, self._language)
        if not said or len(said) > self.max_chars or self._clock() < self._paused_until:
            return None
        try:
            resp = await self._http.post(
                f"{ELEVENLABS_URL}/{self._voice_id}",
                params={"output_format": ELEVENLABS_FORMAT},
                json={"text": said, "model_id": self._model_id},
                headers=self._headers,
                timeout=TIMEOUT_SECONDS,
            )
        except httpx.HTTPError as exc:
            log.warning("ElevenLabs unavailable: %s", type(exc).__name__)
            return None
        if resp.status_code != 200:
            status = _error_status(resp)
            if status in {"quota_exceeded", "payment_required"} or resp.status_code == 402:
                self._paused_until = self._clock() + QUOTA_PAUSE_SECONDS
            log.warning("ElevenLabs refused a spoken reply: %s %s", resp.status_code, status)
            return None
        log.info("Spoken reply: %s characters", resp.headers.get("character-cost", len(said)))
        return resp.content or None


def _error_status(resp: httpx.Response) -> str:
    """ElevenLabs' reason for a refusal (``detail.status``), never the request's text."""
    try:
        detail = resp.json().get("detail")
    except (ValueError, AttributeError):
        return ""
    return str(detail.get("status") or "") if isinstance(detail, dict) else ""


def build_speaker(
    provider: str,
    http: httpx.AsyncClient,
    *,
    api_key: str,
    voice: str,
    model: str = "",
    language: str = "en",
    max_chars: int = DEFAULT_MAX_CHARS,
) -> Speaker:
    """The provider named by TTS_PROVIDER; a new one is a class with ``speak`` and
    ``max_chars``, and its name in PROVIDERS."""
    if provider == "elevenlabs":
        return ElevenLabs(http, api_key, voice, model, language=language, max_chars=max_chars)
    raise ValueError(f"Unknown TTS_PROVIDER {provider}: one of {', '.join(PROVIDERS)}")
