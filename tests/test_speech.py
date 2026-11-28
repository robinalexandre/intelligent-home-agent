import json

import httpx
import pytest
import respx

from intelligent_home_agent import main
from intelligent_home_agent.chat import send_answer, split_spoken
from intelligent_home_agent.config import Settings
from intelligent_home_agent.speech import (
    ELEVENLABS_FORMAT,
    ELEVENLABS_URL,
    QUOTA_PAUSE_SECONDS,
    ElevenLabs,
    for_speech,
)

VOICE = "voice123"
URL = f"{ELEVENLABS_URL}/{VOICE}"


# --- The text as it is heard --------------------------------------------------------


def test_formatting_emojis_and_links_are_not_read_aloud():
    said = for_speech("*Tomorrow* it is _sunny_ ☀️ 🌊\nhttps://example.com/x\n- `light` wind")
    assert said == "Tomorrow it is sunny. light wind."


def test_units_and_amounts_are_said_in_english():
    said = for_speech("It costs 1 240 € & 30 %, 15°C, 12 km/h.")
    assert said == "It costs 1240 euros and 30 percent, 15 degrees, 12 kilometres per hour."


def test_french_times_dates_and_amounts_are_said_as_spoken():
    said = for_speech(
        "Le 22/08/26 à 18h30, puis 9h05 et 12h : 1 240 € et 30 %, 15°C, 12 km/h.", "fr"
    )
    assert said == (
        "Le 22 août 2026 à 18 heures 30, puis 9 heures 5 et midi: 1240 euros et 30 pour cent,"
        " 15 degrés, 12 kilomètres heure."
    )
    assert for_speech("RDV 1/12 à 14:00", "fr") == "RDV 1er décembre à 14 heures."


def test_a_language_without_rules_only_loses_what_no_voice_should_read():
    assert for_speech("**Hoy** 18:30, 15 °C 🌊", "es") == "Hoy 18:30, 15 °C."


# --- ElevenLabs -------------------------------------------------------------------------


def speaker(http, **options):
    return ElevenLabs(http, "test-key", VOICE, "eleven_multilingual_v2", **options)


@respx.mock
async def test_the_prepared_text_is_spoken_in_ogg_opus_with_the_chosen_voice_and_model():
    route = respx.post(URL).mock(return_value=httpx.Response(200, content=b"OggS-audio"))
    async with httpx.AsyncClient() as http:
        audio = await speaker(http, language="fr").speak("**Oui**, à 18h 👍")

    assert audio == b"OggS-audio"
    request = route.calls[0].request
    assert request.url.params["output_format"] == ELEVENLABS_FORMAT
    assert request.headers["xi-api-key"] == "test-key"
    assert json.loads(request.content) == {
        "text": "Oui, à 18 heures.",
        "model_id": "eleven_multilingual_v2",
    }


@respx.mock
async def test_a_text_too_long_to_hear_is_never_sent():
    route = respx.post(URL).mock(return_value=httpx.Response(200, content=b"OggS"))
    async with httpx.AsyncClient() as http:
        assert await speaker(http, max_chars=20).speak("A sentence far too long here.") is None
    assert route.calls == []


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(500, json={"detail": "oops"}),
        httpx.Response(401, json={"detail": {"status": "invalid_api_key"}}),
        httpx.ConnectError("down"),
    ],
)
@respx.mock
async def test_a_failure_gives_no_voice_note_and_no_error(response):
    route = respx.post(URL)
    if isinstance(response, Exception):
        route.mock(side_effect=response)
    else:
        route.mock(return_value=response)
    async with httpx.AsyncClient() as http:
        assert await speaker(http).speak("Yes.") is None


@respx.mock
async def test_a_used_up_quota_pauses_speech_for_a_while(caplog):
    now = [1000.0]
    route = respx.post(URL).mock(
        return_value=httpx.Response(
            401, json={"detail": {"status": "quota_exceeded", "message": "Yes."}}
        )
    )
    async with httpx.AsyncClient() as http:
        voice = speaker(http, clock=lambda: now[0])
        assert await voice.speak("Yes.") is None
        assert await voice.speak("No.") is None
        assert len(route.calls) == 1
        now[0] += QUOTA_PAUSE_SECONDS + 1
        route.mock(return_value=httpx.Response(200, content=b"OggS"))
        assert await voice.speak("No.") == b"OggS"

    assert "quota_exceeded" in caplog.text
    assert "test-key" not in caplog.text


async def test_nothing_left_to_say_sends_nothing():
    async with httpx.AsyncClient() as http:
        assert await speaker(http).speak("🌊 https://example.com") is None


# --- Settings ---------------------------------------------------------------------------


def settings_with(monkeypatch, **env):
    monkeypatch.setenv("AGENT_API_TOKEN", "t")
    monkeypatch.setenv("LLM_API_KEY", "k")
    for name in ("TTS_PROVIDER", "TTS_API_KEY", "TTS_VOICE", "TTS_MODEL", "TTS_MAX_CHARS"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return Settings(_env_file=None)


ON = {"TTS_PROVIDER": "elevenlabs", "TTS_API_KEY": "from-the-environment", "TTS_VOICE": VOICE}


@respx.mock
async def test_the_provider_voice_and_model_come_from_the_settings(monkeypatch):
    settings = settings_with(monkeypatch, **ON, TTS_MODEL="eleven_multilingual_v2")
    route = respx.post(URL).mock(return_value=httpx.Response(200, content=b"OggS"))
    async with httpx.AsyncClient() as http:
        voice = main.build_speaker(settings, http)
        assert isinstance(voice, ElevenLabs)
        assert await voice.speak("Hello.") == b"OggS"

    assert json.loads(route.calls[0].request.content)["model_id"] == "eleven_multilingual_v2"
    assert "from-the-environment" not in repr(settings)


@respx.mock
async def test_flash_is_the_default_model(monkeypatch):
    route = respx.post(URL).mock(return_value=httpx.Response(200, content=b"OggS"))
    async with httpx.AsyncClient() as http:
        await main.build_speaker(settings_with(monkeypatch, **ON), http).speak("Hello.")
    assert json.loads(route.calls[0].request.content)["model_id"] == "eleven_flash_v2_5"


@pytest.mark.parametrize("missing", ["TTS_PROVIDER", "TTS_API_KEY", "TTS_VOICE"])
def test_without_a_provider_a_key_or_a_voice_there_is_no_speech(monkeypatch, missing):
    settings = settings_with(monkeypatch, **{k: v for k, v in ON.items() if k != missing})
    assert not settings.tts_enabled and main.build_speaker(settings, None) is None


def test_an_unknown_provider_is_refused(monkeypatch):
    with pytest.raises(ValueError):
        settings_with(monkeypatch, **{**ON, "TTS_PROVIDER": "parrot"})


# --- The answer, spoken and written -----------------------------------------------------


def test_the_spoken_part_and_the_written_part():
    assert split_spoken("<voice>It is 18 degrees.</voice>\n- link: example.com") == (
        "It is 18 degrees.",
        "- link: example.com",
    )
    assert split_spoken("No tags here.") == ("", "No tags here.")
    assert split_spoken("A stray </voice> tag") == ("", "A stray  tag")


class Channel:
    def __init__(self, voice_fails=False) -> None:
        self.sent: list[tuple[str, object]] = []
        self._fails = voice_fails

    async def send(self, text, reply_to=None):
        self.sent.append(("text", text, reply_to))

    async def send_voice(self, audio, reply_to=None):
        if self._fails:
            raise httpx.ConnectError("down")
        self.sent.append(("voice", audio, reply_to))


class Voice:
    max_chars = 400

    def __init__(self, audio=b"OggS") -> None:
        self.said: list[str] = []
        self._audio = audio

    async def speak(self, text):
        self.said.append(text)
        if isinstance(self._audio, Exception):
            raise self._audio
        return self._audio


ANSWER = "<voice>It will be sunny.</voice>\nhttps://example.com/forecast"


async def test_a_voice_note_then_what_reads_better_in_writing():
    channel, voice = Channel(), Voice()
    await send_answer(channel, voice, ANSWER, "m1", True)
    assert voice.said == ["It will be sunny."]
    assert channel.sent == [
        ("voice", b"OggS", "m1"),
        ("text", "https://example.com/forecast", None),
    ]


@pytest.mark.parametrize(
    ("channel", "voice", "aloud"),
    [
        (Channel(), Voice(), False),  # a typed message
        (Channel(), None, True),  # no provider
        (Channel(), Voice(audio=None), True),  # the provider had none
        (Channel(), Voice(audio=RuntimeError("bug")), True),
        (Channel(voice_fails=True), Voice(), True),  # the chat refused the voice note
    ],
)
async def test_when_no_voice_note_can_be_had_the_whole_answer_is_written(channel, voice, aloud):
    await send_answer(channel, voice, ANSWER, "m1", aloud)
    assert channel.sent == [("text", "It will be sunny.\nhttps://example.com/forecast", "m1")]


def test_the_chats_speak_only_when_they_can_hear(monkeypatch):
    chat = {"TELEGRAM_BOT_TOKEN": "123:t", "TELEGRAM_CHAT_IDS": "4242"}
    monkeypatch.delenv("WHISPER_MODEL", raising=False)
    deaf = main.build_channels(settings_with(monkeypatch, **ON, **chat), None)
    for loop in deaf.loops:
        loop.close()
    assert deaf.channels[0]._speaker is None

    monkeypatch.setattr(main, "build_transcriber", lambda _s: type("T", (), {
        "transcribe": staticmethod(lambda audio: audio), "warm_up": staticmethod(lambda: None),
    })())  # fmt: skip
    hearing = main.build_channels(settings_with(monkeypatch, **ON, **chat), None)
    for loop in hearing.loops:
        if hasattr(loop, "close"):
            loop.close()
    assert isinstance(hearing.channels[0]._speaker, ElevenLabs)
