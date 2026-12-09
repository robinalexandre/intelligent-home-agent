from __future__ import annotations

import copy
from datetime import UTC, datetime
from types import ModuleType
from typing import Any
from zoneinfo import ZoneInfo

import pytest
import respx

from lineup_agent.conversations import Conversation
from lineup_agent.ha_client import HomeAssistantClient
from lineup_agent.llm import LLMResponse
from lineup_agent.tools import EntityPolicy, ToolContext

HA_URL = "http://ha.test"


@pytest.fixture(autouse=True)
def _no_registered_bank_writes():
    from lineup_agent import autonomy

    autonomy._REGISTERED.clear()
    autonomy._ORGANISATIONS.clear()


STATES = [
    {
        "entity_id": "light.living_room",
        "state": "off",
        "attributes": {"friendly_name": "Living room lamp"},
    },
    {
        "entity_id": "light.veranda",
        "state": "on",
        "attributes": {"friendly_name": "Véranda light", "brightness": 200},
    },
    {
        "entity_id": "lock.front_door",
        "state": "unlocked",
        "attributes": {"friendly_name": "Front door"},
    },
    {
        "entity_id": "switch.secret",
        "state": "off",
        "attributes": {"friendly_name": "Secret switch"},
    },
    {
        "entity_id": "camera.garden",
        "state": "idle",
        "attributes": {"friendly_name": "Garden camera"},
    },
    {"entity_id": "weather.home", "state": "sunny", "attributes": {"friendly_name": "Weather"}},
]


# One instant for the whole run: a day written down when a test module is imported is the
# day the code dates things with, even when the run crosses midnight.
NOW = datetime.now(UTC)


def pin_clock(monkeypatch, *modules: ModuleType, at: datetime = NOW) -> None:
    """``datetime.now`` inside these modules answers ``at``, in the zone asked for."""

    class Pinned(datetime):
        @classmethod
        def now(cls, tz=None):  # type: ignore[override]
            return at.astimezone(tz) if tz else at.astimezone().replace(tzinfo=None)

    for module in modules:
        monkeypatch.setattr(module, "datetime", Pinned)


@pytest.fixture(autouse=True)
def data_dir(monkeypatch, tmp_path):
    """What the agent keeps on disk (memory, conversations, files) never leaves the test."""
    path = tmp_path / "agent-data"
    monkeypatch.setenv("DATA_DIR", str(path))
    # Pushes would go through the published relay by default: no test reaches it.
    monkeypatch.setenv("HUB_PUSH", "off")
    return path


@pytest.fixture
def today(monkeypatch) -> datetime:
    """Dates said to the user (when.py) as on Friday 27 Nov 2026 at 18:00, Paris time:
    "tomorrow" and the year shown or not stay the same whatever day the tests run."""
    now = datetime(2026, 11, 27, 18, 0, tzinfo=ZoneInfo("Europe/Paris"))
    monkeypatch.setattr("lineup_agent.when._now", lambda tz: now.astimezone(tz))
    return now


@pytest.fixture
def ha_mock():
    with respx.mock(base_url=HA_URL, assert_all_called=False) as mock:
        mock.get("/api/states").respond(json=STATES)
        for state in STATES:
            mock.get(f"/api/states/{state['entity_id']}").respond(json=state)
        mock.get("/api/").respond(json={"message": "API running."})
        yield mock


@pytest.fixture
async def ha(ha_mock):
    client = HomeAssistantClient(HA_URL, "test-token")
    yield client
    await client.aclose()


@pytest.fixture
def policy() -> EntityPolicy:
    return EntityPolicy.from_lists(
        exposed=["light", "switch", "lock", "weather"],
        sensitive=["lock"],
        denylist=["switch.secret"],
    )


@pytest.fixture
def ctx() -> ToolContext:
    return ToolContext(conversation=Conversation(id="test", turn=1))


def text_response(text: str) -> LLMResponse:
    return LLMResponse("end_turn", [{"type": "text", "text": text}])


def tool_response(*calls: tuple[str, str, dict[str, Any]]) -> LLMResponse:
    return LLMResponse(
        "tool_use",
        [{"type": "tool_use", "id": cid, "name": name, "input": args} for cid, name, args in calls],
    )


class FakeLLM:
    """Returns scripted responses and records every request."""

    def __init__(self, responses: list[LLMResponse]) -> None:
        self._responses = list(responses)
        self.requests: list[dict[str, Any]] = []

    async def create(self, **kwargs: Any) -> LLMResponse:
        # Snapshot messages: the agent mutates them afterwards.
        self.requests.append({**kwargs, "messages": copy.deepcopy(kwargs["messages"])})
        return self._responses.pop(0)
