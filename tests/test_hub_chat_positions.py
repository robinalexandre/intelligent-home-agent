"""The chat and the web's passkey lock on positions (hub_passkeys.py, docs/hub-api.md §2.7):
a browser without a passkey check gets no position from the assistant, and earlier replies
that told one are hidden from it; the Apple app and the other chats are unchanged."""

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from conftest import FakeLLM, text_response, tool_response
from fastapi import FastAPI

from lineup_agent import hub_chat
from lineup_agent.agent import Agent
from lineup_agent.conversations import Conversation, ConversationStore
from lineup_agent.hub import install
from lineup_agent.hub_assistant import AssistantRequests
from lineup_agent.hub_chat import AppChat, AppSession
from lineup_agent.hub_passkeys import STEP_UP_HEADER, Ceremonies, as_device
from lineup_agent.hub_space import SpaceSettings
from lineup_agent.hub_store import CODE_ALPHABET, CODE_LENGTH, HubStore
from lineup_agent.i18n import strings
from lineup_agent.prompts import PromptConfig
from lineup_agent.tools import ToolRegistry, build_proposal_tools
from lineup_agent.tools.base import POSITIONS_LOCKED, ToolContext, request_context
from lineup_agent.tools.location import build_location_tools
from tests.test_hub_chat import Center, make_session
from tests.test_hub_location import HOME, fix, located_with_history

BASE = "/hub/v1"
S = strings("en")


@dataclass
class Rig:
    client: httpx.AsyncClient
    app: FastAPI
    chat: AppChat
    llm: FakeLLM
    registry: ToolRegistry
    phone: str
    browser: str
    browser_id: str

    async def say(self, text: str, token: str, **headers: str) -> dict:
        answer = await self.client.post(
            f"{BASE}/chat/messages",
            json={"text": text},
            headers={"Authorization": f"Bearer {token}", **headers},
        )
        assert answer.status_code == 202, answer.text
        turn_id = answer.json()["turn"]["id"]
        for _ in range(500):
            turn = (
                await self.client.get(
                    f"{BASE}/chat/turns/{turn_id}", headers={"Authorization": f"Bearer {token}"}
                )
            ).json()["turn"]
            if turn["status"] in ("done", "failed", "cancelled"):
                return turn
            await asyncio.sleep(0.01)
        raise AssertionError("the turn never ended")

    async def messages(self, token: str, **headers: str) -> list[dict]:
        answer = await self.client.get(
            f"{BASE}/chat/messages?limit=100",
            headers={"Authorization": f"Bearer {token}", **headers},
        )
        return answer.json()["messages"]

    def step_up(self) -> str:
        return self.app.state.hub_passkeys.grant(self.browser_id)[0]

    def last_tool_result(self) -> dict:
        return self.llm.requests[-1]["messages"][-1]["content"][0]


@pytest.fixture
async def rig(tmp_path: Path):
    now = datetime.now(UTC)
    location = located_with_history(tmp_path, [now])
    location.record(fix(now - timedelta(hours=2), *HOME))
    llm = FakeLLM([])
    registry = ToolRegistry(build_location_tools(location, "Europe/Paris", "Home"))
    registry.extend(build_proposal_tools(registry, polls=True))
    prompt = PromptConfig(assistant_name="Nova", language="en", timezone="Europe/Paris")
    agent = Agent(
        llm,
        registry,
        prompt,
        model="test",
        max_tokens=256,
        max_tool_iterations=6,
        max_history_messages=40,
    )
    app = FastAPI()
    install(app)
    app.include_router(hub_chat.router)
    hub = HubStore(tmp_path / "hub" / "hub.sqlite")
    app.state.hub = hub
    app.state.hub_passkeys = Ceremonies()
    app.state.hub_space = SpaceSettings(tmp_path / "settings.json", "Europe/Paris")
    app.state.hub_push = Center()
    chat = hub_chat.open_chat(
        app, str(tmp_path / "hub"), language="en", assistant_name="Nova", files_keep_days=30
    )
    session = make_session(
        app, chat, agent, ConversationStore(3600), taps_only=True, session_class=AppSession
    )
    app.state.chats = {"lineup": session}
    phone = hub.pair(hub.mint_code("app", None, "agent").code, None, "ios", None, None, "x")
    browser = hub.pair(
        hub.mint_code("app", None, "agent").code, None, "macos", None, "web 1", "x", "web"
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="https://hub") as client:
        yield Rig(client, app, chat, llm, registry, phone[1], browser[1], browser[0].id)
    await chat.aclose()
    chat.log.close()


def asks_where(llm: FakeLLM, tool: str = "get_my_location_history") -> None:
    llm._responses.extend(
        [tool_response(("t1", tool, {})), text_response("Here is where you were.")]
    )


@pytest.mark.parametrize("tool", ["get_my_location_history", "get_my_location"])
async def test_a_browser_without_a_passkey_check_gets_no_position_from_the_chat(rig, tool):
    asks_where(rig.llm, tool)
    assert (await rig.say("Where was I yesterday?", rig.browser))["status"] == "done"
    result = rig.last_tool_result()
    assert result["is_error"] and POSITIONS_LOCKED in result["content"]


async def test_a_browser_with_a_live_step_up_is_answered(rig):
    asks_where(rig.llm)
    turn = await rig.say("Where was I yesterday?", rig.browser, **{STEP_UP_HEADER: rig.step_up()})
    assert turn["status"] == "done"
    result = rig.last_tool_result()
    assert not result.get("is_error") and "stays" in result["content"]


async def test_the_apple_app_is_answered_as_before(rig):
    asks_where(rig.llm)
    assert (await rig.say("Where was I yesterday?", rig.phone))["status"] == "done"
    result = rig.last_tool_result()
    assert not result.get("is_error") and "stays" in result["content"]


async def test_other_chats_never_lock_the_location_tools():
    """WhatsApp and Telegram answer outside any device's work: nothing locks there."""
    outside = ToolContext(Conversation(id="whatsapp"))
    assert outside.positions_locked is False

    async def inside() -> bool:
        return ToolContext(Conversation(id="lineup")).positions_locked

    assert await as_device(True, inside()) is True
    assert await as_device(False, inside()) is False
    assert ToolContext(Conversation(id="whatsapp")).positions_locked is False


async def test_a_request_from_a_locked_browser_keeps_its_lock_through_the_queue(rig):
    """POST /assistant/requests: the request runs later, in the chat's worker."""
    seen: list[bool] = []

    async def ask(text: str) -> None:
        seen.append(ToolContext(Conversation(id="x")).positions_locked)

    requests = AssistantRequests(ask)
    requests.submit("d_1", "Where was I?", True)
    requests.submit("d_2", "Where was I?")
    await asyncio.gather(*requests._tasks)
    assert seen == [True, False]

    asks_where(rig.llm)
    await as_device(True, rig.chat.request("Where was I yesterday?"))
    assert POSITIONS_LOCKED in rig.last_tool_result()["content"]
    asks_where(rig.llm)
    await rig.chat.request("Where was I yesterday?")
    assert "stays" in rig.last_tool_result()["content"]


async def test_a_reply_that_told_a_position_is_hidden_from_a_locked_browser(rig):
    asks_where(rig.llm)
    await rig.say("Where was I yesterday?", rig.phone)
    told = (await rig.messages(rig.phone))[-1]
    assert told["text"] == "Here is where you were." and told["positions"] is True

    hidden = (await rig.messages(rig.browser))[-1]
    assert hidden["id"] == told["id"] and hidden["text"] == S.chat_positions_hidden
    assert hidden["files"] == [] and hidden["transcript"] is None
    # The question itself stays: only what was said after a location tool is hidden.
    assert (await rig.messages(rig.browser))[-2]["text"] == "Where was I yesterday?"

    shown = (await rig.messages(rig.browser, **{STEP_UP_HEADER: rig.step_up()}))[-1]
    assert shown["text"] == "Here is where you were."


async def test_a_report_of_a_task_a_zone_started_is_hidden_from_a_locked_browser(rig):
    """A zone task's request carries the crossing, which its journal leaves out."""
    rig.llm._responses.append(text_response("Wind at the beach: 18 knots."))
    agent = rig.app.state.chats["lineup"].agent
    conv = Conversation(id="task")
    await agent.ask(
        conv,
        "[Task: Wind]\n\nGive me the wind.\n\n[The user just arrived at Beach.]",
        scheduled=True,
        journal_text="[Task: Wind]\n\nGive me the wind.",
    )
    assert request_context.get().tells_positions is True
    await rig.chat.send_report("Wind", "Wind at the beach: 18 knots.")
    assert (await rig.messages(rig.browser))[-1]["text"] == S.chat_positions_hidden
    assert "18 knots" in (await rig.messages(rig.phone))[-1]["text"]

    rig.llm._responses.append(text_response("18 knots."))
    await agent.ask(conv, "Give me the wind.", scheduled=True, journal_text="Give me the wind.")
    assert request_context.get().tells_positions is False


async def test_a_reply_without_a_position_is_never_hidden(rig):
    rig.llm._responses.append(text_response("Hello!"))
    await rig.say("Hi", rig.phone)
    assert (await rig.messages(rig.browser))[-1]["text"] == "Hello!"
    assert "positions" not in (await rig.messages(rig.browser))[-1]


async def reply(rig: Rig, text: str, to: str, token: str, **headers: str) -> str:
    sent = await rig.client.post(
        f"{BASE}/chat/messages",
        json={"text": text, "reply_to": to},
        headers={"Authorization": f"Bearer {token}", **headers},
    )
    assert sent.status_code == 202, sent.text
    for _ in range(500):
        turn = (
            await rig.client.get(
                f"{BASE}/chat/turns/{sent.json()['turn']['id']}",
                headers={"Authorization": f"Bearer {token}"},
            )
        ).json()["turn"]
        if turn["status"] in ("done", "failed", "cancelled"):
            break
        await asyncio.sleep(0.01)
    content = rig.llm.requests[-1]["messages"][-1]["content"]
    return content if isinstance(content, str) else content[0]["text"]


async def told_a_position(rig: Rig) -> dict:
    asks_where(rig.llm)
    await rig.say("Where was I yesterday?", rig.phone)
    return (await rig.messages(rig.phone))[-1]


async def test_a_locked_browser_quoting_a_position_reaches_the_model_hidden(rig):
    told = await told_a_position(rig)
    rig.llm._responses.append(text_response("Nothing to add."))
    asked = await reply(rig, "and before that?", told["id"], rig.browser)
    assert S.chat_positions_hidden in asked and "Here is where you were." not in asked


async def test_a_browser_with_a_live_step_up_quotes_a_position_as_it_is(rig):
    told = await told_a_position(rig)
    rig.llm._responses.append(text_response("Same place."))
    asked = await reply(
        rig, "and before that?", told["id"], rig.browser, **{STEP_UP_HEADER: rig.step_up()}
    )
    assert "Here is where you were." in asked


async def test_an_answer_to_a_quoted_position_is_hidden_from_a_locked_browser(rig):
    told = await told_a_position(rig)
    rig.llm._responses.append(text_response("The same beach, I think."))
    await reply(rig, "and before that?", told["id"], rig.phone)
    answer = (await rig.messages(rig.phone))[-1]
    assert answer["text"] == "The same beach, I think." and answer["positions"] is True
    assert (await rig.messages(rig.browser))[-1]["text"] == S.chat_positions_hidden


async def test_a_quote_of_a_message_without_a_position_tells_none(rig):
    rig.llm._responses.append(text_response("Hello!"))
    await rig.say("Hi", rig.phone)
    first = (await rig.messages(rig.phone))[-1]
    rig.llm._responses.append(text_response("Hi again."))
    await reply(rig, "and?", first["id"], rig.phone)
    assert "positions" not in (await rig.messages(rig.browser))[-1]


async def test_a_pairing_code_alone_on_its_line_is_masked_before_the_quote_is_flattened(rig):
    code = "".join(CODE_ALPHABET[:CODE_LENGTH])
    await rig.chat.send_report("Pairing", f"Your code:\n{code}\nEnter it in the app.")
    report = (await rig.messages(rig.phone))[-1]
    rig.llm._responses.append(text_response("Ok."))
    asked = await reply(rig, "what was it?", report["id"], rig.phone)
    assert code not in asked and "Enter it in the app." in asked
