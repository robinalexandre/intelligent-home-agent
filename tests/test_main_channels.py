"""The main chats (MAIN_CHANNELS, main_channels.py, docs/hub-api.md §20.8): the setting and
its aliases, the app's choice and its route, and what it does to what the code sends by
itself: every main chat gets it, and a question asked in several is answered once."""

import asyncio
import json
import stat
import time

import httpx
import pytest
from conftest import text_response, tool_response
from fastapi.testclient import TestClient
from pydantic import ValidationError
from test_chat_session import Chat

from lineup_agent import main
from lineup_agent.autonomy import Autonomy
from lineup_agent.config import MAIN_CHANNELS, Settings, get_settings, parse_main_channels
from lineup_agent.deliver import Delivery, DeliveryError
from lineup_agent.i18n import strings
from lineup_agent.main_channels import (
    CHOICE_FILE,
    MainChats,
    MainChoice,
    MainReports,
    Questions,
)
from tests.test_hub_chat import Rig, make_session, script
from tests.test_hub_chat import rig as _rig
from tests.test_hub_guides import AGENT_TOKEN, BASE, _pair, assert_error

rig = _rig
S = strings("en")
YES, NO = S.autonomy_yes, S.autonomy_no
GROCERIES = {"list": "Groceries"}


# --- The setting ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "ids"),
    [
        ("", ()),
        ("both", ("whatsapp", "lineup")),
        ("all", MAIN_CHANNELS),
        ("Telegram, lineup ,telegram", ("telegram", "lineup")),
        ("whatsapp,both", ("whatsapp", "lineup")),
    ],
)
def test_the_setting_takes_ids_and_aliases(value, ids):
    assert parse_main_channels(value) == ids


def test_an_unknown_channel_is_refused_at_startup():
    with pytest.raises(ValueError, match="signal"):
        parse_main_channels("whatsapp,signal")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, main_channels="signal")


def choice(tmp_path, env: str, configured: list[str]) -> MainChoice:
    return MainChoice(tmp_path / CHOICE_FILE, env, lambda: configured)


@pytest.mark.parametrize(
    ("env", "main"),
    [
        ("", ["whatsapp"]),
        ("both", ["whatsapp", "lineup"]),
        ("all", ["whatsapp", "telegram", "lineup"]),
        ("lineup", ["lineup"]),
        # Not set up here: the first chat set up.
        ("both,telegram", ["whatsapp", "telegram", "lineup"]),
    ],
)
def test_env_gives_the_main_chats_among_those_set_up(tmp_path, env, main):
    assert choice(tmp_path, env, ["whatsapp", "telegram", "lineup"]).main() == main


def test_a_setting_naming_no_chat_set_up_falls_back_on_the_first(tmp_path):
    assert choice(tmp_path, "telegram", ["whatsapp", "lineup"]).main() == ["whatsapp"]


def test_the_apps_choice_wins_is_kept_mode_600_and_survives_a_restart(tmp_path):
    configured = ["whatsapp", "lineup"]
    held = choice(tmp_path, "whatsapp", configured)
    held.set(["lineup", "whatsapp"], "dev_1")
    assert held.main() == ["whatsapp", "lineup"]
    path = tmp_path / CHOICE_FILE
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert json.loads(path.read_text())["main"] == ["lineup", "whatsapp"]
    again = choice(tmp_path, "whatsapp", configured)
    assert again.main() == ["whatsapp", "lineup"]
    shown = again.as_json("en")
    assert shown["chosen_in_app"] and shown["updated_by"] == "dev_1"
    assert shown["main"] == ["lineup", "whatsapp"] and shown["default"] == ["whatsapp"]


def test_a_chosen_chat_no_longer_set_up_leaves_the_others_or_env(tmp_path):
    (tmp_path / CHOICE_FILE).write_text(json.dumps({"main": ["telegram", "lineup"]}))
    assert choice(tmp_path, "whatsapp", ["whatsapp", "lineup"]).main() == ["lineup"]
    (tmp_path / CHOICE_FILE).write_text(json.dumps({"main": ["telegram"]}))
    assert choice(tmp_path, "whatsapp", ["whatsapp", "lineup"]).main() == ["whatsapp"]
    (tmp_path / CHOICE_FILE).write_text("{not json")
    assert choice(tmp_path, "lineup", ["whatsapp", "lineup"]).main() == ["lineup"]


def test_the_list_says_what_each_chat_needs_in_the_callers_language(tmp_path):
    shown = choice(tmp_path, "", ["lineup"]).as_json("fr")
    by_id = {c["id"]: c for c in shown["channels"]}
    assert [c["id"] for c in shown["channels"]] == list(MAIN_CHANNELS)
    assert by_id["lineup"] == {
        "id": "lineup",
        "label": "Lineup",
        "configured": True,
        "main": True,
        "missing": None,
    }
    assert by_id["telegram"]["missing"].startswith("Il faut TELEGRAM_BOT_TOKEN")
    assert shown["chosen_in_app"] is False and shown["updated_at"] is None


# --- What the code sends by itself ----------------------------------------------------------


def named(name: str) -> Chat:
    chat = Chat()
    chat.channel.name = name
    chat.conv.id = f"chat-{name}"
    return chat


class Two:
    """WhatsApp and Telegram chats, both set up, as main chats."""

    def __init__(self, tmp_path, env: str = "all") -> None:
        self.whatsapp, self.telegram = named("whatsapp"), named("telegram")
        self.chats = {"whatsapp": self.whatsapp.session, "telegram": self.telegram.session}
        self.choice = MainChoice(
            tmp_path / CHOICE_FILE, env, lambda: [n for n in self.chats if n in MAIN_CHANNELS]
        )
        self.main = MainChats(self.chats, self.choice, Questions(tmp_path / "questions.json"), "en")


async def test_a_report_reaches_exactly_the_main_chats_and_a_change_applies_at_once(tmp_path):
    two = Two(tmp_path, "whatsapp")
    delivery = Delivery([MainReports(two.main)])
    assert await delivery.deliver("Morning", "Sunny") == "whatsapp"
    assert two.whatsapp.channel.sent == ["⏰ Morning\n\nSunny"] and two.telegram.channel.sent == []
    assert delivery.channel.conversation_id == "chat-whatsapp"

    # The app's choice, no restart: both, the task's conversation the first one's.
    two.choice.set(["telegram", "whatsapp"], "dev_1")
    assert await delivery.deliver("Evening", "Calm") == "whatsapp+telegram"
    assert two.whatsapp.channel.sent[-1] == two.telegram.channel.sent[-1] == "⏰ Evening\n\nCalm"
    two.choice.set(["telegram"], "dev_1")
    await delivery.deliver("Night", "Stars")
    assert two.whatsapp.channel.sent[-1] == "⏰ Evening\n\nCalm"
    assert two.telegram.channel.sent[-1] == "⏰ Night\n\nStars"
    assert delivery.channel.conversation_id == "chat-telegram"


async def broken(*_args, **_kwargs):
    raise httpx.ConnectError("down")


async def test_a_chat_down_never_stops_the_other(tmp_path, monkeypatch):
    two = Two(tmp_path)
    monkeypatch.setattr(two.whatsapp.channel, "send", broken)
    monkeypatch.setattr(two.whatsapp.channel, "send_choices", broken)
    delivery = Delivery([MainReports(two.main)])
    assert await delivery.deliver("Morning", "Sunny") == "whatsapp+telegram"
    assert two.telegram.channel.sent == ["⏰ Morning\n\nSunny"]
    question_id = await two.main.ask("Known device?", ["Yes", "No"])
    assert question_id == "P1"
    assert two.telegram.channel.choices == [("Known device?", ["Yes", "No"])]
    # None could take it: the caller hears of it.
    monkeypatch.setattr(two.telegram.channel, "send", broken)
    with pytest.raises(DeliveryError):
        await MainReports(two.main).send("Night", "Stars")
    assert await two.main.send("A line") is False


def standing_approval(tmp_path, two: Two) -> Autonomy:
    autonomy = Autonomy(tmp_path / "standing-approvals.json")
    main.ask_about_standing_approvals(two.main, autonomy)
    for _ in range(3):
        autonomy.approved("complete_reminder", GROCERIES)
    return autonomy


async def test_a_code_question_is_asked_in_every_main_chat_and_the_first_answer_wins(tmp_path):
    two = Two(tmp_path)
    autonomy = standing_approval(tmp_path, two)
    await two.telegram.session.send_choices()
    ((question, options),) = two.whatsapp.channel.choices
    assert two.telegram.channel.choices == [(question, options)] and options == [YES, NO]

    # Telegram answers first: granted, WhatsApp's copy closed.
    await two.telegram.session.chose("P1", [YES])
    assert len(autonomy.grants()) == 1
    assert two.telegram.channel.sent[-1] == S.autonomy_granted.format(
        rule=autonomy.rule("complete_reminder", GROCERIES)
    )
    assert two.whatsapp.channel.marks == [("P1", "done")]
    # A later No on WhatsApp changes nothing, and says so under its copy.
    await two.whatsapp.session.chose("P1", [NO])
    assert len(autonomy.grants()) == 1
    assert two.whatsapp.channel.sent[-1] == S.answered_elsewhere.format(channel="Telegram")
    assert two.whatsapp.channel.replied_to[-1] == "P1"
    # The chat that answered may still change its mind, as before.
    await two.telegram.session.chose("P1", [NO])
    assert autonomy.grants() == []


async def test_the_question_kept_with_its_copies_survives_a_restart(tmp_path):
    two = Two(tmp_path)
    autonomy = standing_approval(tmp_path, two)
    await two.whatsapp.session.send_choices()
    again = Two(tmp_path)
    main.ask_about_standing_approvals(again.main, autonomy)
    await again.telegram.session.chose("P1", [YES])
    assert len(autonomy.grants()) == 1
    await again.whatsapp.session.chose("P1", [NO])
    assert again.whatsapp.channel.sent[-1] == S.answered_elsewhere.format(channel="Telegram")
    assert len(autonomy.grants()) == 1


async def test_only_the_main_chats_are_asked(tmp_path):
    two = Two(tmp_path, "telegram")
    standing_approval(tmp_path, two)
    await two.whatsapp.session.send_choices()
    assert two.whatsapp.channel.choices == [] and len(two.telegram.channel.choices) == 1


async def test_a_bare_dict_of_chats_keeps_the_first_alone():
    first, second = named("whatsapp"), named("telegram")
    main_chats = MainChats.of({"whatsapp": first.session, "telegram": second.session})
    assert await main_chats.send("Hello")
    assert first.channel.sent == ["Hello"] and second.channel.sent == []


# --- The app's chat as a main chat ----------------------------------------------------------


class StubWhatsApp:
    name = "whatsapp"
    max_options = 12
    option_chars = 100

    def __init__(self) -> None:
        self.sent: list[tuple[str, str | None]] = []
        self.marks: list[tuple[str, str]] = []

    def bind(self, handler) -> None:
        pass

    async def send(self, text, reply_to=None):
        self.sent.append((text, reply_to))
        return f"W{len(self.sent)}"

    async def send_file(self, file):
        pass

    async def send_choices(self, question, options, multiple=True):
        return "true_33000000000@c.us_POLL1"

    async def mark(self, message_id, status):
        self.marks.append((message_id, status))


def with_whatsapp(rig: Rig, tmp_path) -> tuple[MainChats, StubWhatsApp, Autonomy]:
    whatsapp = StubWhatsApp()
    session = make_session(rig.app, whatsapp, rig.session.agent, rig.store, taps_only=False)
    rig.app.state.chats = {"whatsapp": session, "lineup": rig.session}
    held = MainChoice(tmp_path / CHOICE_FILE, "both", lambda: ["whatsapp", "lineup"])
    chats = MainChats(rig.app.state.chats, held, Questions(tmp_path / "q.json"), "en")
    rig.app.state.main_chats = chats
    autonomy = Autonomy(tmp_path / "standing-approvals.json")
    main.ask_about_standing_approvals(chats, autonomy)
    for _ in range(3):
        autonomy.approved("complete_reminder", GROCERIES)
    return chats, whatsapp, autonomy


async def choice_in_app(rig: Rig) -> dict:
    return next(m for m in await rig.messages() if m["kind"] == "choice")


async def test_a_whatsapp_answer_closes_the_apps_copy(rig, tmp_path):
    chats, whatsapp, autonomy = with_whatsapp(rig, tmp_path)
    await rig.session.send_choices()
    choice_message = await choice_in_app(rig)
    await chats.chats["whatsapp"].chose("POLL1", [NO])
    assert autonomy.state["asks"][0]["answer"] == "no"
    closed = (await choice_in_app(rig))["choice"]
    assert closed["answered"] == [NO]
    late = await rig.post(f"/chat/choices/{choice_message['choice']['id']}", {"selected": [YES]})
    assert late.status_code == 409
    assert autonomy.grants() == []


async def test_an_app_answer_closes_the_whatsapp_copy(rig, tmp_path):
    chats, whatsapp, autonomy = with_whatsapp(rig, tmp_path)
    await rig.session.send_choices()
    choice_message = await choice_in_app(rig)
    answer = await rig.post(f"/chat/choices/{choice_message['choice']['id']}", {"selected": [YES]})
    assert answer.status_code == 202
    await rig.finished(answer.json()["turn"]["id"])
    assert len(autonomy.grants()) == 1
    assert whatsapp.marks == [("true_33000000000@c.us_POLL1", "done")]
    await chats.chats["whatsapp"].chose("POLL1", [NO])
    assert len(autonomy.grants()) == 1
    assert whatsapp.sent[-1] == (S.answered_elsewhere.format(channel="Lineup"), "POLL1")


def beside_whatsapp(rig: Rig, tmp_path, env: str = "both"):
    """WhatsApp and the app's chat, the app's chat told of what happens in WhatsApp."""
    whatsapp = StubWhatsApp()
    session = make_session(rig.app, whatsapp, rig.session.agent, rig.store, taps_only=False)
    rig.app.state.chats = {"whatsapp": session, "lineup": rig.session}
    held = MainChoice(tmp_path / CHOICE_FILE, env, lambda: ["whatsapp", "lineup"])
    chats = MainChats(rig.app.state.chats, held, Questions(tmp_path / "q.json"), "en")
    chats.join_app()
    return whatsapp, session


def ask_in(session, question: str, options: list[str], clean: bool = True) -> None:
    session.conversation().questions.append(
        {"question": question, "options": options, "poll_id": "", "multiple": False, "clean": clean}
    )


POLL = "true_33000000000@c.us_POLL1"


async def test_a_question_asked_in_whatsapp_is_answered_by_a_tap_in_the_app(rig, tmp_path):
    whatsapp, session = beside_whatsapp(rig, tmp_path)
    script(rig.llm, text_response("Thursday it is."))
    ask_in(session, "Tuesday or Thursday?", ["Tuesday", "Thursday"])
    await session.send_choices()

    copy = await choice_in_app(rig)
    assert copy["choice"]["thread"] == "whatsapp" and copy["choice"]["multiple"] is False
    assert "answers" not in copy and "to_run" not in copy
    # WhatsApp told the user already: no push for the copy.
    assert rig.center.events == []

    answer = await rig.post(f"/chat/choices/{copy['choice']['id']}", {"selected": ["Thursday"]})
    assert answer.status_code == 202
    await rig.finished(answer.json()["turn"]["id"])
    for _ in range(500):
        if whatsapp.sent:
            break
        await asyncio.sleep(0.01)
    # WhatsApp's conversation takes the answer, as a tap in its own poll, and replies there.
    assert whatsapp.sent == [("Thursday it is.", POLL)] and (POLL, "done") in whatsapp.marks
    assert "Ticked: Thursday" in str(rig.llm.requests[-1]["messages"])
    assert (await choice_in_app(rig))["choice"]["answered"] == ["Thursday"]
    again = await rig.post(f"/chat/choices/{copy['choice']['id']}", {"selected": ["Tuesday"]})
    assert again.status_code == 409
    assert rig.chat.log.waiting_answers() == []


async def test_a_whatsapp_tap_closes_the_apps_copy_of_its_question(rig, tmp_path):
    whatsapp, session = beside_whatsapp(rig, tmp_path)
    script(rig.llm, text_response("Tuesday, noted."))
    ask_in(session, "Tuesday or Thursday?", ["Tuesday", "Thursday"])
    await session.send_choices()
    await session.chose("POLL1", ["Tuesday"])

    copy = await choice_in_app(rig)
    assert copy["choice"]["answered"] == ["Tuesday"]
    late = await rig.post(f"/chat/choices/{copy['choice']['id']}", {"selected": ["Thursday"]})
    assert late.status_code == 409


async def test_no_copy_while_the_app_is_not_a_main_chat(rig, tmp_path):
    _, session = beside_whatsapp(rig, tmp_path, env="whatsapp")
    ask_in(session, "Tuesday or Thursday?", ["Tuesday", "Thursday"])
    await session.send_choices()
    assert [m for m in await rig.messages() if m["kind"] == "choice"] == []


async def test_no_copy_while_whatsapp_is_not_a_main_chat(rig, tmp_path):
    _, session = beside_whatsapp(rig, tmp_path, env="lineup")
    ask_in(session, "Tuesday or Thursday?", ["Tuesday", "Thursday"])
    await session.send_choices()
    assert [m for m in await rig.messages() if m["kind"] == "choice"] == []


async def test_no_copy_of_a_question_asked_after_a_read_or_beside_writes_waiting(rig, tmp_path):
    _, session = beside_whatsapp(rig, tmp_path)
    ask_in(session, "Reply to Jo?", ["Yes", "No"], clean=False)
    await session.send_choices()
    conv = session.conversation()
    proposal, _ = conv.propose("note", {"text": "Bread"}, "Note: Bread")
    conv.mark_shown([proposal.number])
    ask_in(session, "Tuesday or Thursday?", ["Tuesday", "Thursday"])
    await session.send_choices()
    assert [m for m in await rig.messages() if m["kind"] == "choice"] == []


async def test_a_tap_on_the_apps_copy_never_approves_what_waits_in_whatsapp(rig, tmp_path):
    whatsapp, session = beside_whatsapp(rig, tmp_path)
    ask_in(session, "Shall I go on?", ["Go on", "Stop"])
    await session.send_choices()
    copy = await choice_in_app(rig)
    # Something is parked in WhatsApp after the question was copied; the model, answering the
    # tap, tries to run it.
    conv = session.conversation()
    proposal, _ = conv.propose("note", {"text": "Bread"}, "Note: Bread")
    conv.mark_shown([proposal.number])
    conv.turn += 2
    script(
        rig.llm,
        tool_response(("t1", "run_proposals", {"numbers": [proposal.number]})),
        text_response("It waits for your tap."),
    )
    answer = await rig.post(f"/chat/choices/{copy['choice']['id']}", {"selected": ["Go on"]})
    await rig.finished(answer.json()["turn"]["id"])
    for _ in range(500):
        if whatsapp.sent:
            break
        await asyncio.sleep(0.01)
    assert conv.proposals == [proposal]
    refused = rig.llm.requests[-1]["messages"][-1]["content"][0]
    assert refused["is_error"] and "buttons of the card" in refused["content"]


async def test_an_answer_keeps_its_lock_and_a_stopped_or_old_one_never_runs(rig, monkeypatch):
    ask_in(rig.session, "Tuesday or Thursday?", ["Tuesday", "Thursday"])
    await rig.session.send_choices()
    message = rig.chat.log.by_ref((await choice_in_app(rig))["choice"]["id"])
    ran: list[bool] = []
    monkeypatch.setattr(rig.chat, "run_answer", lambda message, picked, locked: ran.append(locked))
    rig.chat.take_answer(message, ["Thursday"], ["Thursday"], True)
    assert rig.chat.resume_answers() == 1 and ran == [True]
    # Kept by an older hub (a bare list): run as locked, the stricter case.
    rig.chat.log.update(message["id"], to_run={"picked": ["Thursday"], "at": time.time()})
    assert rig.chat.resume_answers() == 1 and ran == [True, True]
    # Too old: dropped.
    rig.chat.log.update(message["id"], to_run={"picked": ["Thursday"], "locked": False, "at": 1})
    assert rig.chat.resume_answers() == 0 and rig.chat.log.waiting_answers() == []


async def test_a_stopped_answer_is_not_run_after_a_restart(rig):
    ask_in(rig.session, "Tuesday or Thursday?", ["Tuesday", "Thursday"])
    await rig.session.send_choices()
    message = rig.chat.log.by_ref((await choice_in_app(rig))["choice"]["id"])
    rig.chat.take_answer(message, ["Thursday"], ["Thursday"], False)
    turn = rig.chat.submit(None, lambda _t: asyncio.sleep(1), counted=False)
    queued = rig.chat.run_answer(message, ["Thursday"], False)
    rig.chat.cancel(queued)
    rig.chat.cancel(turn)
    assert rig.chat.log.waiting_answers() == []


async def test_writes_waiting_in_whatsapp_are_told_in_the_app(rig, tmp_path):
    _, session = beside_whatsapp(rig, tmp_path)
    conv = session.conversation()
    proposal, _ = conv.propose("note", {"text": "Bread"}, "Note: Bread")
    conv.mark_shown([proposal.number])
    await session.send_choices()

    (event,) = rig.center.events
    assert event.kind == "chat.proposal" and event.url == "hub://chat"
    assert event.body == S.hub_chat_elsewhere_one.format(channel="WhatsApp")


async def test_an_answer_taken_in_the_app_runs_after_a_restart(rig):
    script(rig.llm, text_response("Thursday it is."))
    ask_in(rig.session, "Tuesday or Thursday?", ["Tuesday", "Thursday"])
    await rig.session.send_choices()
    message = rig.chat.log.by_ref((await choice_in_app(rig))["choice"]["id"])
    # Taken, then the server stopped before the answer started.
    rig.chat.take_answer(message, ["Thursday"], ["Thursday"], False)
    assert len(rig.chat.log.waiting_answers()) == 1

    assert rig.chat.resume_answers() == 1
    await rig.idle()
    assert rig.chat.log.waiting_answers() == []
    assert "Ticked: Thursday" in str(rig.llm.requests[-1]["messages"])
    assert rig.chat.resume_answers() == 0


# --- The route ------------------------------------------------------------------------------


@pytest.fixture
def env(monkeypatch, tmp_path):
    for name in ("GITHUB_TOKEN", "ANTHROPIC_API_KEY", "NTFY_URL", "HA_TOKEN", "NOTES_REPO"):
        monkeypatch.delenv(name, raising=False)
    for name in ("WAHA_URL", "WHATSAPP_CHAT_ID", "TELEGRAM_BOT_TOKEN", "MAIN_CHANNELS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AGENT_API_TOKEN", AGENT_TOKEN)
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("HUB_ENABLED", "true")
    monkeypatch.setenv("HUB_DIR", str(tmp_path / "hub"))
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


@pytest.fixture
def client(env):
    with TestClient(main.app) as test_client:
        test_client.headers["Authorization"] = f"Bearer {_pair(test_client)}"
        yield test_client


def a_telegram_chat(client: TestClient) -> Chat:
    """A second chat set up, without the network: added to the chats the server built."""
    telegram = named("telegram")
    client.app.state.chats["telegram"] = telegram.session
    return telegram


def test_the_list_and_about_with_the_app_alone(client):
    answer = client.get(f"{BASE}/main-channels")
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["main"] == ["lineup"] and body["default"] == ["lineup"]
    assert [(c["id"], c["configured"]) for c in body["channels"]] == [
        ("lineup", True),
        ("whatsapp", False),
        ("telegram", False),
    ]
    assert "main_channels" in client.get(f"{BASE}/about").json()["features"]
    french = client.get(f"{BASE}/main-channels?lang=fr").json()
    assert french["channels"][1]["missing"].startswith("Il faut WAHA_URL")


@pytest.mark.parametrize(
    ("body", "detail"),
    [
        ({"main": "lineup"}, "list"),
        ({"main": [1]}, "list"),
        ({}, "list"),
        ({"main": []}, "at least one"),
        ({"main": ["signal"]}, "signal"),
        ({"main": ["lineup", "whatsapp"]}, "not set up"),
    ],
)
def test_a_choice_the_server_cannot_take_is_refused(client, body, detail):
    answer = client.put(f"{BASE}/main-channels", json=body)
    error = assert_error(answer, 422, "invalid", "main")
    assert detail in error["detail"]
    assert client.get(f"{BASE}/main-channels").json()["chosen_in_app"] is False


def test_the_choice_is_saved_and_reaches_the_dispatch_at_once(client, env):
    telegram = a_telegram_chat(client)
    answer = client.put(f"{BASE}/main-channels", json={"main": ["telegram", "lineup", "telegram"]})
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["main"] == ["lineup", "telegram"] and body["chosen_in_app"]
    path = env / "hub" / CHOICE_FILE
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert json.loads(path.read_text())["main"] == ["lineup", "telegram"]
    # What the code says by itself now reaches Telegram too, no restart.
    client.portal.call(main.tell_user, client.app, "Alert", "The door is open")
    assert telegram.channel.sent == ["The door is open"]
    answer = client.put(f"{BASE}/main-channels", json={"main": ["telegram"]})
    assert answer.json()["main"] == ["telegram"]
    assert main.main_chats(client.app).first is telegram.session


def test_an_uploader_token_cannot_read_or_change_it(client):
    uploader = {"Authorization": f"Bearer {_pair(client, 'uploader')}"}
    assert client.get(f"{BASE}/main-channels", headers=uploader).status_code == 403
    put = client.put(f"{BASE}/main-channels", json={"main": ["lineup"]}, headers=uploader)
    assert put.status_code == 403
    assert client.get(f"{BASE}/main-channels", headers={"Authorization": ""}).status_code == 401


def test_the_route_is_absent_without_the_hub(env, monkeypatch):
    monkeypatch.setenv("HUB_ENABLED", "false")
    get_settings.cache_clear()
    with TestClient(main.app) as test_client:
        assert_error(test_client.get(f"{BASE}/main-channels"), 404, "not_found")


def test_the_choice_wins_over_env_at_startup(env, monkeypatch):
    monkeypatch.setenv("MAIN_CHANNELS", "whatsapp")
    hub = env / "hub"
    hub.mkdir(parents=True)
    (hub / CHOICE_FILE).write_text(json.dumps({"main": ["lineup"]}))
    get_settings.cache_clear()
    with TestClient(main.app) as test_client:
        chats: MainChats = test_client.app.state.main_chats
        assert chats.choice.main() == ["lineup"] and chats.choice.chosen() == ["lineup"]
