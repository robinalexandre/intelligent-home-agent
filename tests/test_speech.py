import json

import httpx
import pytest
import respx

from lineup_agent.speech import (
    API_URL,
    APP_OUTPUT_FORMAT,
    OUTPUT_FORMAT,
    QUOTA_PAUSE_SECONDS,
    ElevenLabs,
    for_speech,
)

VOICE = "voice123"
URL = f"{API_URL}/{VOICE}"


def test_formatting_emojis_and_links_are_not_read_aloud():
    said = for_speech("*Tomorrow* it will be _sunny_ ☀️ 🌊\nhttps://example.com/x\n- `light` wind")
    assert said == "Tomorrow it will be sunny. light wind."


def test_units_are_said_in_english():
    said = for_speech("15°C, 12 km/h, 30 %, 1 240 kg and 20 min.")
    assert said == (
        "15 degrees Celsius, 12 kilometers per hour, 30 percent, 1240 kilograms and 20 minutes."
    )


def test_times_dates_and_amounts_are_said_as_spoken_in_french():
    said = for_speech(
        "Le 22/08/26 à 18h30, puis 9h05 et 12h : 1 240 € et 30 %, 15°C, 12 km/h.", "fr"
    )
    assert said == (
        "Le 22 août 2026 à 18 heures 30, puis 9 heures 5 et midi: 1240 euros et 30 pour cent,"
        " 15 degrés, 12 kilomètres heure."
    )


def test_a_clock_time_with_a_colon_and_the_first_of_the_month_in_french():
    assert for_speech("RDV 1/12 à 14:00", "fr") == "RDV 1er décembre à 14 heures."


def test_units_are_said_in_spanish():
    said = for_speech("15°C, 12 km/h, 30 %, 1 240 kg, 18 nudos y 20 min.", "es")
    assert said == (
        "15 grados, 12 kilómetros por hora, 30 por ciento, 1240 kilos, 18 nudos y 20 minutos."
    )


def test_units_are_said_in_chinese_and_its_full_stop_ends_a_line():
    said = for_speech("15°C，风速 12 km/h，30 分钟。\n湿度 80%", "zh")
    assert said == "15摄氏度，风速 12公里每小时，30 分钟。 湿度 80%。"


def test_another_language_only_loses_what_is_not_said():
    assert for_speech("**Ja**, um 18:30 👍", "de") == "Ja, um 18:30."


def speaker(http, **options):
    return ElevenLabs(http, "test-key", VOICE, "eleven_multilingual_v2", **options)


@respx.mock
async def test_the_prepared_text_is_spoken_in_ogg_opus_with_the_chosen_voice_and_model():
    route = respx.post(URL).mock(return_value=httpx.Response(200, content=b"OggS-audio"))
    async with httpx.AsyncClient() as http:
        audio = await speaker(http, language="fr").speak("**Oui**, à 18h 👍")

    assert audio == b"OggS-audio"
    request = route.calls[0].request
    assert request.url.params["output_format"] == OUTPUT_FORMAT
    assert request.headers["xi-api-key"] == "test-key"
    assert json.loads(request.content) == {
        "text": "Oui, à 18 heures.",
        "model_id": "eleven_multilingual_v2",
    }


@respx.mock
async def test_a_text_too_long_to_hear_is_never_sent():
    route = respx.post(URL).mock(return_value=httpx.Response(200, content=b"OggS"))
    async with httpx.AsyncClient() as http:
        assert await speaker(http, max_chars=20).speak("A sentence much too long here.") is None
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


def settings_with(monkeypatch, **env):
    from lineup_agent import main

    monkeypatch.setenv("AGENT_API_TOKEN", "t")
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "from-the-environment")
    for name in ("ELEVENLABS_MODEL", "ELEVENLABS_VOICE_ID", "ELEVENLABS_MAX_CHARS"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return main.Settings(_env_file=None)


def test_the_key_comes_from_the_environment_and_stays_hidden(monkeypatch):
    from lineup_agent import main

    settings = settings_with(monkeypatch)

    assert settings.elevenlabs_api_key.get_secret_value() == "from-the-environment"
    assert "from-the-environment" not in repr(settings)
    assert isinstance(main.build_voice(settings, None), ElevenLabs)
    assert settings.elevenlabs_model == "eleven_flash_v2_5"


@respx.mock
async def test_the_voice_and_the_model_are_set_by_the_environment(monkeypatch):
    from lineup_agent import main

    settings = settings_with(
        monkeypatch, ELEVENLABS_VOICE_ID="myOwnVoice", ELEVENLABS_MODEL="eleven_multilingual_v2"
    )
    route = respx.post(f"{API_URL}/myOwnVoice").mock(
        return_value=httpx.Response(200, content=b"OggS")
    )
    async with httpx.AsyncClient() as http:
        assert await main.build_voice(settings, http).speak("Hello.") == b"OggS"

    assert json.loads(route.calls[0].request.content)["model_id"] == "eleven_multilingual_v2"


def test_without_the_key_there_is_no_voice(monkeypatch):
    from lineup_agent import main

    monkeypatch.setenv("AGENT_API_TOKEN", "t")
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)

    assert main.build_voice(main.Settings(_env_file=None), None) is None


def test_the_chat_channels_get_the_voice_only_with_transcription(monkeypatch, tmp_path):
    from lineup_agent import main

    monkeypatch.setattr(main, "voice_available", lambda: True)
    settings_with(
        monkeypatch, TELEGRAM_BOT_TOKEN="1:abc", TELEGRAM_CHAT_IDS="4242", DATA_DIR=str(tmp_path)
    )
    for whisper, voiced in (("tiny", True), ("", False)):
        monkeypatch.setenv("WHISPER_MODEL", whisper)
        built = main.build_channels(main.Settings(_env_file=None), None)
        for loop in built.loops:
            loop.close()  # never started here
        (channel,) = built.channels
        assert isinstance(channel._speaker, ElevenLabs) is voiced


@pytest.mark.parametrize("key", ["k", ""])
async def test_the_app_s_chat_is_spoken_to_in_mp3(monkeypatch, tmp_path, key):
    """Apple's player cuts Ogg Opus short: the Lineup app never gets it."""
    from types import SimpleNamespace

    from lineup_agent import main

    opened: dict = {}
    monkeypatch.setattr(main, "voice_available", lambda: True)
    monkeypatch.setattr(main, "open_chat", lambda app, hub_dir, **kw: opened.update(kw))
    settings = settings_with(
        monkeypatch,
        WHISPER_MODEL="tiny",
        ELEVENLABS_API_KEY=key,
        ELEVENLABS_VOICE_ID=VOICE,
        HUB_ENABLED="true",
        DATA_DIR=str(tmp_path),
    )
    app = SimpleNamespace(state=SimpleNamespace(hub=object(), hub_features=set()))
    with respx.mock:
        route = respx.post(URL).mock(return_value=httpx.Response(200, content=b"ID3"))
        async with httpx.AsyncClient() as http:
            main.start_app_chat(app, settings, http)
            if not key:
                assert opened["speaker"] is None
                return
            assert await opened["speaker"].speak("Hello.") == b"ID3"
            await main.build_voice(settings, http).speak("Hello.")
    formats = [call.request.url.params["output_format"] for call in route.calls]
    assert formats == [APP_OUTPUT_FORMAT, OUTPUT_FORMAT]
    assert APP_OUTPUT_FORMAT.startswith("mp3_")
