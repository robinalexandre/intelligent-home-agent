"""Spoken replies in a chat, through ElevenLabs' text-to-speech REST API (docs/chat.md).

The text is made fit to be heard first: no chat formatting, emojis, links or list marks
read aloud, and, in French, times, dates, amounts and units written out the way they are
said (in English, Spanish and Chinese the voice already reads them well; units are spelled
out). The audio
comes back as Ogg Opus, the format of a voice note in WhatsApp and Telegram, or as MP3 for
the Lineup app.

Speech is a nicety: without a key, when ElevenLabs fails or the plan's monthly characters
are used up, ``speak`` returns None and the reply goes in writing. After a quota refusal
no request is sent for a while, so every reply of the day doesn't hit the same wall.

Another provider is a class with ``max_chars`` and ``async speak(text) -> bytes | None``
(``chat.Speaker``), built in ``main.build_voice``.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable

import httpx

log = logging.getLogger(__name__)

API_URL = "https://api.elevenlabs.io/v1/text-to-speech"
# Opus at 48 kHz, what WhatsApp and Telegram play as a voice note.
OUTPUT_FORMAT = "opus_48000_64"
# What the Lineup app plays: Apple's AVAudioPlayer plays Ogg Opus in whole blocks of
# 10.24 s and drops the rest, so a reply stopped before its end.
APP_OUTPUT_FORMAT = "mp3_44100_64"
# A premade voice ("Sarah"), which the free plan may use through the API (library voices
# it may not). Premade voices are English and keep their accent in other languages: a
# voice of the user's own, made with Voice Design, sounds native (ELEVENLABS_VOICE_ID).
DEFAULT_VOICE_ID = "EXAVITQu4vr4xnSDxMaL"
# Multilingual and half the credits per character of eleven_multilingual_v2, whose voice
# sounds more natural.
DEFAULT_MODEL = "eleven_flash_v2_5"
TIMEOUT_SECONDS = 30
QUOTA_PAUSE_SECONDS = 6 * 3600

_MONTHS_FR = (
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
)  # fmt: skip
_UNITS = {
    "fr": (
        (r"km/h", "kilomètres heure"),
        (r"°C", " degrés"),
        (r"°", " degrés"),
        (r"€", " euros"),
        (r"%", " pour cent"),
        (r"(?<=\d)\s?km\b", " kilomètres"),
        (r"(?<=\d)\s?kg\b", " kilos"),
        (r"(?<=\d)\s?nds\b", " nœuds"),
        (r"(?<=\d)\s?kts?\b", " nœuds"),
        (r"(?<=\d)\s?min\b", " minutes"),
        (r"(?<=\d)\s?kcal\b", " kilocalories"),
    ),
    "en": (
        (r"km/h", " kilometers per hour"),
        (r"mph\b", " miles per hour"),
        (r"°C", " degrees Celsius"),
        (r"°F", " degrees Fahrenheit"),
        (r"°", " degrees"),
        (r"%", " percent"),
        (r"(?<=\d)\s?km\b", " kilometers"),
        (r"(?<=\d)\s?kg\b", " kilograms"),
        (r"(?<=\d)\s?kts?\b", " knots"),
        (r"(?<=\d)\s?min\b", " minutes"),
        (r"(?<=\d)\s?kcal\b", " kilocalories"),
    ),
    "es": (
        (r"km/h", " kilómetros por hora"),
        (r"°C", " grados"),
        (r"°", " grados"),
        (r"€", " euros"),
        (r"%", " por ciento"),
        (r"(?<=\d)\s?km\b", " kilómetros"),
        (r"(?<=\d)\s?kg\b", " kilos"),
        (r"(?<=\d)\s?(?:kts?|nudos)\b", " nudos"),
        (r"(?<=\d)\s?min\b", " minutos"),
        (r"(?<=\d)\s?kcal\b", " kilocalorías"),
    ),
    # A percentage is said before its number in Chinese ("百分之三十"): the voice reads
    # "30%" right as it is.
    "zh": (
        (r"\s?km/h", "公里每小时"),
        (r"\s?°C", "摄氏度"),
        (r"\s?°", "度"),
        (r"\s?€", "欧元"),
        (r"(?<=\d)\s?km\b", "公里"),
        (r"(?<=\d)\s?kg\b", "公斤"),
        (r"(?<=\d)\s?kts?\b", "节"),
        (r"(?<=\d)\s?min\b", "分钟"),
        (r"(?<=\d)\s?kcal\b", "千卡"),
    ),
}
_EMOJI = re.compile("[\U0001f000-\U0001faff\U00002600-\U000027bf\U0001f1e6-\U0001f1ff‍️←-⇿⬀-⯿⌀-⏿]")
_URL = re.compile(r"(?:https?://|www\.)\S+")
_PUNCTUATION = (".", "!", "?", ":", ",", ";", "。", "！", "？", "：", "，", "；")


def for_speech(text: str, language: str = "en") -> str:
    """The text as it should be heard: plain sentences, nothing a voice would spell out."""
    text = _URL.sub("", text)
    text = _EMOJI.sub("", text)
    text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    text = re.sub(r"[*_~`]+", "", text)
    text = re.sub(r"^\s*(?:[-•>]|\d+[.)])\s+", "", text, flags=re.MULTILINE)
    # Digit groups ("1 240") are one number, not two.
    text = re.sub(r"(?<=\d)[   ](?=\d{3}\b)", "", text)
    if language == "fr":
        text = _french(text)
    for pattern, said in _UNITS.get(language, ()):
        text = re.sub(pattern, said, text)
    lines = [line.strip() for line in text.splitlines()]
    text = " ".join(
        line if line.endswith(_PUNCTUATION) else f"{line}{'。' if language == 'zh' else '.'}"
        for line in lines
        if line
    )
    text = re.sub(r"\(\s*\)", "", text)
    return re.sub(r"\s+([.,;:!?])", r"\1", re.sub(r"\s{2,}", " ", text)).strip()


def _french(text: str) -> str:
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
    text = re.sub(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d{2}))?\b", date, text)
    return text.replace("&", " et ")


class ElevenLabs:
    def __init__(
        self,
        http: httpx.AsyncClient,
        api_key: str,
        voice_id: str = DEFAULT_VOICE_ID,
        model_id: str = DEFAULT_MODEL,
        *,
        language: str = "en",
        max_chars: int = 400,
        output_format: str = OUTPUT_FORMAT,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._http = http
        self._headers = {"xi-api-key": api_key, "Accept": "audio/*"}
        self._voice_id = voice_id
        self._model_id = model_id
        self._language = language
        self.max_chars = max_chars
        self._output_format = output_format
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
                f"{API_URL}/{self._voice_id}",
                params={"output_format": self._output_format},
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
    except ValueError:
        return ""
    return str(detail.get("status") or "") if isinstance(detail, dict) else ""
