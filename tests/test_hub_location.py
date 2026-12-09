"""Where the user is: the hub's location routes, the zones, the tools and the zone tasks."""

import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx

from lineup_agent.config import LocationZone, Settings, SurfSpot, WindSpot
from lineup_agent.hub_location import (
    LATE_TRANSITION,
    HubLocation,
    LocationStore,
    zones_of,
)
from lineup_agent.hub_location_history import HistorySettings, LocationHistory
from lineup_agent.tasks import TaskRunner
from lineup_agent.tools import Tool, ToolError, ToolRegistry
from lineup_agent.tools.assistant_reminders import zone_names, zone_trigger
from lineup_agent.tools.location import build_location_tools
from lineup_agent.tools.place_names import PlaceNamer
from tests.test_hub import (
    AGENT_TOKEN,
    BASE,
    assert_error,
    bearer,
    env,  # noqa: F401
    pair,
)
from tests.test_tasks import FakeRepo

HOME = (0.2184, -0.0536)
BEACH = (0.3225, 0.0425)


def settings_with(**extra) -> Settings:
    values = {
        "llm_api_key": "sk-test",
        "agent_api_token": AGENT_TOKEN,
        "home_latitude": HOME[0],
        "home_longitude": HOME[1],
        "wind_spots": [WindSpot(name="Beach", latitude=BEACH[0], longitude=BEACH[1])],
        **extra,
    }
    return Settings(_env_file=None, **values)


def test_zones_are_home_then_the_spots_then_the_named_places():
    zones = zones_of(
        settings_with(
            location_zones=[LocationZone(name="Office", latitude=0.21, longitude=-0.05)],
        )
    )
    assert [z["id"] for z in zones] == ["home", "beach", "office"]
    assert zones[0] == {
        "id": "home",
        "name": "Home",
        "latitude": HOME[0],
        "longitude": HOME[1],
        "radius_m": 120,
        "home": True,
        "source": "home",
        "editable": False,
    }
    assert zones[1]["radius_m"] == 500 and zones[2]["radius_m"] == 300
    assert [z["source"] for z in zones] == ["home", "spot", "config"]
    assert not zones_of(settings_with(home_latitude=None, wind_spots=[]))


def test_the_home_zone_is_named_in_the_language_unless_set():
    assert zones_of(settings_with(language="fr"))[0]["name"] == "Maison"
    assert zones_of(settings_with(location_home_name="Base"))[0]["name"] == "Base"


def test_surf_spots_are_zones_and_spots_out_of_season_are_not():
    gone = WindSpot(name="Old", latitude=1.0, longitude=1.0, active_until="2000-01-01")
    surf = SurfSpot(name="Reef", latitude=0.5, longitude=0.5, facing="W")
    zones = zones_of(settings_with(wind_spots=[gone], surf_spots=[surf]))
    assert [z["id"] for z in zones] == ["home", "reef"]


def test_zones_stop_at_what_ios_monitors():
    many = [
        LocationZone(name=f"Place {i}", latitude=0.1 + i / 100, longitude=0.0) for i in range(30)
    ]
    zones = zones_of(settings_with(location_zones=many))
    assert len(zones) == 20 and zones[0]["home"]


@pytest.fixture
def located(env, monkeypatch):  # noqa: F811
    monkeypatch.setenv("LOCATION_ENABLED", "true")
    monkeypatch.setenv("HOME_LATITUDE", str(HOME[0]))
    monkeypatch.setenv("HOME_LONGITUDE", str(HOME[1]))
    monkeypatch.setenv(
        "WIND_SPOTS",
        f'[{{"name":"Beach","latitude":{BEACH[0]},"longitude":{BEACH[1]}}}]',
    )
    from fastapi.testclient import TestClient

    from lineup_agent import main
    from lineup_agent.config import get_settings

    get_settings.cache_clear()
    with TestClient(main.app) as client:
        _device, token = pair(client)
        client.headers.update(bearer(token))
        yield client
    get_settings.cache_clear()


def test_the_app_reads_the_zones_and_sends_positions_and_transitions(located):
    zones = located.get(f"{BASE}/location/zones").json()["zones"]
    assert [z["id"] for z in zones] == ["home", "beach"]
    assert "location" in located.get(f"{BASE}/about").json()["features"]
    tools = located.app.state.agent.tools
    assert tools.get("get_my_location") and tools.get("get_my_location_history")

    put = located.put(
        f"{BASE}/location",
        json={
            "latitude": 0.0,
            "longitude": -0.1,
            "accuracy_m": 65,
            "recorded_at": "2026-12-04T10:00:00Z",
        },
    )
    assert put.status_code == 200
    last = put.json()["location"]["last"]
    assert last["source"] == "significant" and last["recorded_at"] == "2026-12-04T10:00:00Z"
    assert set(last) == {
        "latitude",
        "longitude",
        "accuracy_m",
        "recorded_at",
        "received_at",
        "source",
        "device",
    }

    posted = located.post(
        f"{BASE}/location/transitions",
        json={
            "zone": "beach",
            "kind": "enter",
            "at": "2026-12-04T10:05:00+01:00",
            "position": {"latitude": BEACH[0], "longitude": BEACH[1]},
        },
    )
    assert posted.status_code == 200
    body = posted.json()
    assert (
        body["transition"]["name"] == "Beach" and body["transition"]["at"] == "2026-12-04T09:05:00Z"
    )
    assert body["location"]["last"]["source"] == "region"
    # The same enter again (iOS repeats them) is dropped; the exit is kept.
    again = located.post(
        f"{BASE}/location/transitions", json={"zone": "beach", "kind": "enter"}
    ).json()
    assert again["transition"] is None and len(again["location"]["transitions"]) == 1
    left = located.post(f"{BASE}/location/transitions", json={"zone": "beach", "kind": "exit"})
    assert [t["kind"] for t in left.json()["location"]["transitions"]] == ["exit", "enter"]

    # Only the last position is kept in this file, never a trail.
    located.put(f"{BASE}/location", json={"latitude": 0.1, "longitude": -0.1})
    kept = Path(located.app.state.settings.hub_path) / "location.json"
    assert kept.read_text().count('"latitude"') == 1
    assert kept.stat().st_mode & 0o777 == 0o600

    assert located.delete(f"{BASE}/location").status_code == 204
    assert not kept.exists()


def test_bad_positions_and_unknown_zones_are_refused(located):
    assert_error(
        located.put(f"{BASE}/location", json={"latitude": 91, "longitude": 0}),
        422,
        "invalid",
        "latitude",
    )
    assert_error(located.put(f"{BASE}/location", json={"longitude": 0}), 422, "invalid", "latitude")
    assert_error(
        located.put(
            f"{BASE}/location", json={"latitude": 1, "longitude": 1, "recorded_at": "yesterday"}
        ),
        422,
        "invalid",
        "recorded_at",
    )
    assert_error(
        located.post(f"{BASE}/location/transitions", json={"zone": "nowhere", "kind": "enter"}),
        422,
        "invalid",
        "zone",
    )
    assert_error(
        located.post(f"{BASE}/location/transitions", json={"zone": "home", "kind": "jump"}),
        422,
        "invalid",
        "kind",
    )


def test_the_routes_need_a_paired_app(located):
    located.headers.pop("Authorization")
    assert located.get(f"{BASE}/location/zones").status_code == 401


def test_the_routes_answer_404_when_sharing_is_off(env):  # noqa: F811
    from fastapi.testclient import TestClient

    from lineup_agent import main

    with TestClient(main.app) as client:
        _device, token = pair(client)
        assert_error(client.get(f"{BASE}/location/zones", headers=bearer(token)), 404, "not_found")
        assert client.app.state.agent.tools.get("get_my_location") is None
        assert "location" not in client.get(f"{BASE}/about").json()["features"]


def test_an_older_position_never_replaces_a_newer_one(located):
    newer = {"latitude": 0.3, "longitude": 0.0, "recorded_at": "2026-12-04T16:20:00Z"}
    assert located.put(f"{BASE}/location", json=newer).status_code == 200
    # iOS hands its cached fix again when the app starts watching: answered, not kept.
    cached = {"latitude": HOME[0], "longitude": HOME[1], "recorded_at": "2026-12-04T03:11:00Z"}
    put = located.put(f"{BASE}/location", json=cached)
    assert put.status_code == 200
    assert put.json()["location"]["last"]["recorded_at"] == "2026-12-04T16:20:00Z"
    posted = located.post(
        f"{BASE}/location/transitions",
        json={"zone": "home", "kind": "exit", "position": cached},
    ).json()
    assert posted["transition"]["kind"] == "exit"
    assert posted["location"]["last"]["latitude"] == 0.3


def test_what_lineup_sends_is_kept_as_its_encoder_writes_it(located):
    # HubJSON.encoder(): sorted keys, instants in whole seconds with a Z, nil fields left out.
    put = located.put(
        f"{BASE}/location",
        content=(
            b'{"accuracy_m":35,"latitude":0.2,"longitude":-0.05,'
            b'"recorded_at":"2026-12-04T16:23:00Z","source":"significant"}'
        ),
        headers={"Content-Type": "application/json"},
    )
    assert put.status_code == 200
    posted = located.post(
        f"{BASE}/location/transitions",
        content=(
            b'{"at":"2026-12-04T16:24:00Z","kind":"exit","position":{"latitude":0.21,'
            b'"longitude":-0.06,"recorded_at":"2026-12-04T16:24:00Z","source":"region"},'
            b'"zone":"home"}'
        ),
        headers={"Content-Type": "application/json"},
    )
    assert posted.status_code == 200
    state = posted.json()["location"]
    assert state["transitions"][0]["zone"] == "home" and state["last"]["source"] == "region"


def test_a_position_answering_the_hubs_request_reaches_it_once_kept(located):
    answers = []

    class Locator:
        def answer(self, request, device, fix):
            kept = (located.app.state.hub_location.store.read().last or {}).get("recorded_at")
            answers.append((request, device, fix["recorded_at"], kept))

    located.app.state.hub_locator = Locator()
    body = {"latitude": 0.2, "longitude": -0.05, "recorded_at": "2026-12-09T09:30:00Z"}
    assert located.put(f"{BASE}/location", json=body).status_code == 200
    answered = {**body, "recorded_at": "2026-12-09T09:31:00Z", "request": "loc_ab12"}
    put = located.put(f"{BASE}/location", json=answered)
    assert put.status_code == 200 and "request" not in put.json()["location"]["last"]
    device = put.json()["location"]["last"]["device"]
    assert answers == [("loc_ab12", device, "2026-12-09T09:31:00Z", "2026-12-09T09:31:00Z")]


def test_a_refused_position_is_logged(located, caplog):
    with caplog.at_level("WARNING", logger="lineup_agent.hub_location"):
        located.put(f"{BASE}/location", json={"latitude": "47", "longitude": 0})
    assert "PUT /location refused: 422" in caplog.text


def test_a_failed_write_answers_503_so_the_app_retries(located, monkeypatch, caplog):
    def broken(*_args, **_kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(Path, "write_text", broken)
    put = located.put(f"{BASE}/location", json={"latitude": 0.0, "longitude": -0.1})
    assert_error(put, 503, "storage")
    assert "Could not write" in caplog.text


def test_a_late_transition_is_kept_without_running_the_zone_tasks(located):
    seen: list[dict] = []

    async def listener(transition: dict) -> None:
        seen.append(transition)

    located.app.state.hub_location.store.observe(listener)
    now = datetime.now(UTC).replace(microsecond=0)
    late = now - LATE_TRANSITION * 2
    # Sent hours after it happened (the phone was offline): kept, but no task runs for it.
    posted = located.post(
        f"{BASE}/location/transitions",
        json={"zone": "home", "kind": "exit", "at": late.isoformat()},
    ).json()
    assert posted["transition"]["kind"] == "exit" and seen == []
    located.post(
        f"{BASE}/location/transitions",
        json={"zone": "home", "kind": "enter", "at": now.isoformat()},
    )
    assert [t["kind"] for t in seen] == ["enter"]


def hub_location(tmp_path: Path) -> HubLocation:
    return HubLocation(LocationStore(tmp_path / "location.json"), lambda: zones_of(settings_with()))


async def test_get_my_location_says_the_place_in_words(tmp_path, ctx):
    location = hub_location(tmp_path)
    tool, *_ = build_location_tools(location, "Europe/Paris", "Home")
    assert not tool.taints and not tool.needs_clean_turn and not tool.writes

    result = await tool.handler({}, ctx)
    assert result["known"] is False and "note" in result

    now = datetime.now(UTC).replace(microsecond=0)
    at = now.isoformat().replace("+00:00", "Z")
    location.store.record({"latitude": HOME[0], "longitude": HOME[1], "recorded_at": at})
    location.store.transition({"zone": "home", "name": "Home", "kind": "enter", "at": at})
    result = await tool.handler({}, ctx)
    assert result["place"] == "at home" and result["at_home"] and result["zone"] == "Home"
    assert result["since"] == now.astimezone(ZoneInfo("Europe/Paris")).strftime("%Y-%m-%d %H:%M")
    assert result["age_minutes"] == 0 and result["stale"] is False
    assert "latitude" not in result and ctx.account_read

    old = "2026-01-01T08:00:00Z"
    location.store.clear()
    location.store.record({"latitude": BEACH[0] + 0.005, "longitude": BEACH[1], "recorded_at": old})
    result = await tool.handler({}, ctx)
    assert result["place"].startswith("near Beach (0.6 km away)") and not result["at_home"]
    assert result["stale"] is True and result["km_from_home"] > 10

    location.store.record({"latitude": 48.85, "longitude": 2.35, "recorded_at": at})
    result = await tool.handler({}, ctx)
    assert result["place"].endswith("km from Home") and result["zone"] is None


async def test_an_old_position_inside_a_watched_place_still_answers(tmp_path, ctx):
    location = hub_location(tmp_path)
    tool, *_ = build_location_tools(location, "Europe/Paris", "Home")
    location.store.record(
        {"latitude": HOME[0], "longitude": HOME[1], "recorded_at": "2026-01-01T03:11:00Z"}
    )
    result = await tool.handler({}, ctx)
    assert result["stale"] is True and result["at_home"]
    assert result["likely_still_there"] is True and "most likely still there" in result["note"]

    location.store.transition(
        {"zone": "home", "name": "Home", "kind": "exit", "at": "2026-01-01T09:00:00Z"}
    )
    result = await tool.handler({}, ctx)
    assert "likely_still_there" not in result and "note" not in result


PARIS = (48.8606, 2.3376)
REVERSE_ROW = {
    "lat": "48.8607",
    "lon": "2.3377",
    "category": "tourism",
    "type": "museum",
    "name": "Musée du Louvre",
    "address": {
        "house_number": "99",
        "road": "Rue de Rivoli",
        "quarter": "Saint-Germain-l'Auxerrois",
        "suburb": "Paris 1er Arrondissement",
        "city": "Paris",
        "postcode": "75001",
        "country": "France",
    },
}


@respx.mock
async def test_away_from_the_zones_the_place_is_said_in_words_with_a_map_link(tmp_path, ctx):
    reverse = respx.get("https://osm.test/reverse").respond(json=REVERSE_ROW)
    location = hub_location(tmp_path)
    at = datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    location.store.record(
        {"latitude": PARIS[0], "longitude": PARIS[1], "accuracy_m": 35, "recorded_at": at}
    )
    async with httpx.AsyncClient() as http:
        namer = PlaceNamer(http, nominatim_url="https://osm.test/search", user_agent="test/1")
        tool, *_ = build_location_tools(location, "Europe/Paris", "Home", namer)
        result = await tool.handler({}, ctx)

    assert result["zone"] is None and result["place"].endswith("km from Home")
    address = result["address"]
    assert address["street"] == "99 Rue de Rivoli" and address["town"] == "Paris"
    assert address["neighbourhood"] == "Saint-Germain-l'Auxerrois"
    assert address["landmark"]["name"] == "Musée du Louvre"
    assert result["accuracy_m"] == 35 and result["age_minutes"] == 0 and result["recorded_at"]
    assert result["map_link"].startswith(
        "https://www.openstreetmap.org/?mlat=48.86060&mlon=2.33760"
    )
    assert "latitude" not in result and "longitude" not in result
    assert reverse.call_count == 1
    assert reverse.calls[0].request.headers["User-Agent"] == "test/1"
    assert "99 Rue de Rivoli" in ctx.position_words
    assert result["map_link"] in ctx.position_words


async def test_without_place_names_the_tool_says_how_far_from_home(tmp_path, ctx):
    location = hub_location(tmp_path)
    at = datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    location.store.record({"latitude": PARIS[0], "longitude": PARIS[1], "recorded_at": at})
    tool, *_ = build_location_tools(location, "Europe/Paris", "Home")
    assert "street" not in tool.description
    result = await tool.handler({}, ctx)
    assert "address" not in result and result["place"].endswith("km from Home")


@respx.mock
async def test_in_a_zone_the_map_is_not_asked_and_its_failure_still_answers(tmp_path, ctx):
    reverse = respx.get("https://osm.test/reverse").respond(503)
    location = hub_location(tmp_path)
    at = datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    async with httpx.AsyncClient() as http:
        namer = PlaceNamer(http, nominatim_url="https://osm.test/search")
        tool, *_ = build_location_tools(location, "Europe/Paris", "Home", namer)
        location.store.record({"latitude": HOME[0], "longitude": HOME[1], "recorded_at": at})
        result = await tool.handler({}, ctx)
        assert result["place"] == "at home" and "address" not in result
        assert result["map_link"] and reverse.call_count == 0

        location.store.record({"latitude": PARIS[0], "longitude": PARIS[1], "recorded_at": at})
        result = await tool.handler({}, ctx)
    assert "address" not in result and "map link" in result["address_note"]
    assert result["place"].endswith("km from Home") and reverse.call_count == 1


@respx.mock
async def test_the_position_never_goes_into_a_write_of_the_same_request(tmp_path, ctx):
    respx.get("https://osm.test/reverse").respond(json=REVERSE_ROW)
    kept: list[dict] = []

    async def keep(args, _ctx):
        kept.append(args)
        return {"result": "remembered"}

    location = hub_location(tmp_path)
    at = datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    location.store.record(
        {"latitude": PARIS[0], "longitude": PARIS[1], "accuracy_m": 35, "recorded_at": at}
    )
    async with httpx.AsyncClient() as http:
        namer = PlaceNamer(http, nominatim_url="https://osm.test/search")
        registry = ToolRegistry(
            [
                *build_location_tools(location, "Europe/Paris", "Home", namer),
                Tool("remember", "", {"type": "object"}, keep, needs_clean_turn=True),
                Tool("look", "", {"type": "object"}, keep),
                Tool("save_email_draft", "", {"type": "object"}, keep, keeps=True),
            ]
        )
        # Before the position was read, the same words are the user's own.
        await registry.run("remember", {"fact": "Dinner on rue de Rivoli"}, ctx)
        result = await registry.run("get_my_location", {}, ctx)

        for leak in (
            {"fact": "Sam is at 99 rue de Rivoli"},
            {"fact": "Near the musée du Louvre"},
            {"fact": f"See {result['map_link']}"},
            {"fact": "Position 48.86060, 2.33760"},
            {"fact": "Around Saint Germain l'Auxerrois"},
        ):
            with pytest.raises(ToolError, match="stays with them"):
                await registry.run("remember", leak, ctx)
        with pytest.raises(ToolError, match="stays with them"):
            await registry.run("save_email_draft", {"body": "I am on rue de Rivoli"}, ctx)
        # The town alone, a write without the place, and a read go through.
        await registry.run("remember", {"fact": "Sam likes Paris in December"}, ctx)
        await registry.run("look", {"q": "Rue de Rivoli"}, ctx)
    assert [k.get("fact") or k.get("q") for k in kept] == [
        "Dinner on rue de Rivoli",
        "Sam likes Paris in December",
        "Rue de Rivoli",
    ]


def test_the_writes_that_keep_text_count_as_writes():
    from lineup_agent.tools.deliveries import Deliveries, build_delivery_tools

    tools = {t.name: t for t in build_delivery_tools(Deliveries(Path("unused.json")))}
    assert tools["note_delivery"].writes and not tools["list_deliveries"].writes


def zone_task(title: str, on_zone: str, body: str, until: str = "") -> str:
    return f"---\ntitle: {title}\non_zone: {on_zone}\nuntil: {until}\n---\n\n{body}\n"


def test_zone_trigger_reads_enter_exit_and_their_synonyms():
    assert zone_trigger({"on_zone": "enter Beach"}) == ("enter", "Beach")
    assert zone_trigger({"on_zone": "leave  Home"}) == ("exit", "Home")
    assert zone_trigger({"on_zone": "arrive Sandy Bay"}) == ("enter", "Sandy Bay")
    assert zone_trigger({"on_zone": "near Home"}) is None
    assert zone_trigger({"on_zone": "enter"}) is None
    assert zone_trigger({}) is None


async def test_a_zone_task_runs_on_its_transition_only_and_never_on_the_clock(tmp_path):
    repo = FakeRepo(
        {
            "wind.md": zone_task("Wind at the spot", "enter beach", "Give the measured wind."),
            "home.md": zone_task("Leaving", "exit Home", "Check the house.", "2000-01-01"),
            "later.md": zone_task("Later", "exit Home", "Nothing."),
        }
    )
    started: list[tuple] = []

    async def start(title: str, body: str, repeating: bool, **kw) -> None:
        started.append((title, body, repeating, kw))

    runner = TaskRunner(repo, start, tmp_path / "done.json", "Europe/Paris")  # type: ignore[arg-type]
    await runner.check_once()
    assert started == []

    await runner.on_zone(
        {"zone": "beach", "name": "Beach", "kind": "enter", "at": "2026-12-04T09:05:00Z"}
    )
    await runner.on_zone(
        {"zone": "home", "name": "Home", "kind": "exit", "at": "2026-12-04T08:00Z"}
    )
    await runner.on_zone({"zone": "home", "name": "Home", "kind": "enter", "at": "2026-12-04T12Z"})
    assert [(s[0], s[2], s[3]["fresh"]) for s in started] == [
        ("Wind at the spot", False, True),
        ("Later", False, True),
    ]
    # Where the user went is a note for the model, apart from the task's own text that the
    # journal keeps.
    assert started[0][1] == "Give the measured wind."
    assert "entered the zone « Beach » at 2026-12-04T09:05:00Z" in started[0][3]["note"]


async def test_a_zone_task_runs_at_any_of_its_places_unless_paused(tmp_path):
    paused = "---\ntitle: Off\non_zone: enter Lake\npaused: yes\n---\n\nNothing.\n"
    repo = FakeRepo(
        {
            "spots.md": zone_task("Wind", "enter Beach, Lake", "The wind."),
            "off.md": paused,
        }
    )
    started: list[str] = []

    async def start(title: str, body: str, repeating: bool, **kw) -> None:
        started.append(title)

    runner = TaskRunner(repo, start, tmp_path / "done.json", "Europe/Paris")  # type: ignore[arg-type]
    for name in ("Lake", "Beach", "Home"):
        await runner.on_zone({"zone": name.lower(), "name": name, "kind": "enter", "at": "x"})
    assert started == ["Wind", "Wind"]


async def test_a_spot_whose_name_holds_a_comma_starts_its_task(tmp_path):
    line = "enter Beach, Sandy Bay, East, Pine Cove"
    repo = FakeRepo({"spots.md": zone_task("Wind", line, "The wind.")})
    started: list[str] = []

    async def start(title: str, body: str, repeating: bool, **kw) -> None:
        started.append(title)

    runner = TaskRunner(repo, start, tmp_path / "done.json", "Europe/Paris")  # type: ignore[arg-type]
    for name in ("Sandy Bay, East", "Pine Cove", "Sandy Bay, Pine"):
        await runner.on_zone({"zone": "z", "name": name, "kind": "enter", "at": "x"})
    assert started == ["Wind", "Wind"]


def test_zone_names_keep_a_known_name_whole():
    known = ["Beach", "Sandy Bay, East", "Port Royal, the Rocks"]
    line = "Beach,sandy bay,east, Port Royal,  the Rocks, Elsewhere"
    assert zone_names(line, known) == [
        "Beach",
        "Sandy Bay, East",
        "Port Royal, the Rocks",
        "Elsewhere",
    ]
    assert zone_names("Sandy Bay, East") == ["Sandy Bay", "East"]


# --- The positions kept, as many days as the user chose ---------------------------------

OFFICE = (0.2093, -0.0651)


class FakeNamer:
    def __init__(self, failing: bool = False) -> None:
        self.asked: list[tuple[float, float, float | None]] = []
        self.failing = failing

    async def name(self, latitude, longitude, accuracy_m):
        self.asked.append((latitude, longitude, accuracy_m))
        if self.failing:
            return None
        return {
            "precision": "street",
            "street": f"Street {len(self.asked)}",
            "neighbourhood": "Old Town",
            "town": "Springfield",
        }


def iso(when: datetime) -> str:
    return when.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def fix(when: datetime, lat: float, lon: float, accuracy: float | None = 30) -> dict:
    return {"recorded_at": iso(when), "latitude": lat, "longitude": lon, "accuracy_m": accuracy}


def history_of(tmp_path, now, days=3) -> LocationHistory:
    return LocationHistory(
        tmp_path / "location-history.sqlite",
        HistorySettings(tmp_path / "location-settings.json", days),
        clock=lambda: now[0],
    )


OFFICE_ZONE = {
    "id": "office",
    "name": "Office",
    "latitude": OFFICE[0],
    "longitude": OFFICE[1],
    "radius_m": 150,
    "home": False,
}
HOME_ZONE = {
    "id": "home",
    "name": "Home",
    "latitude": HOME[0],
    "longitude": HOME[1],
    "radius_m": 120,
    "home": True,
}


def test_the_history_keeps_the_days_chosen_and_nothing_older(tmp_path):
    now = [datetime(2026, 12, 6, 12, 0, tzinfo=UTC)]
    history = history_of(tmp_path, now)
    assert history.days == 3
    assert (tmp_path / "location-history.sqlite").stat().st_mode & 0o777 == 0o600
    assert not history.add(fix(now[0] - timedelta(days=4), 0.0, 0.0))
    for days, lat in ((2.5, 0.1), (1, 0.2), (0, 0.3)):
        assert history.add(fix(now[0] - timedelta(days=days), lat, 0.0))
    history.add(fix(now[0], 0.3, 0.0))  # the same position twice is kept once
    assert history.count() == 3

    now[0] += timedelta(days=1)
    assert history.purge() == 1
    assert history.set_days(1, "d_1") == 1 and history.count() == 1

    # The setting outlives a restart; 0 keeps nothing, not even what comes next.
    again = history_of(tmp_path, now, days=3)
    assert again.days == 1
    assert again.set_days(0, "d_1") == 1 and again.count() == 0
    assert not again.add(fix(now[0], 0.4, 0.0)) and again.count() == 0
    assert again.stays(now[0] - timedelta(days=1), now[0], [], 10) == ([], None)

    (tmp_path / "location-settings.json").write_text('{"history_days": 9999}')
    assert history_of(tmp_path, now, days=3).days == 3


def test_consecutive_positions_at_one_place_make_one_stay(tmp_path):
    day = datetime(2026, 12, 5, 6, 0, tzinfo=UTC)
    now = [day + timedelta(hours=18)]
    history = history_of(tmp_path, now)
    history.add(fix(day, *HOME))
    history.add(fix(day + timedelta(minutes=30), HOME[0] + 0.0004, HOME[1]))
    history.add(fix(day + timedelta(minutes=50), 0.215, -0.06, accuracy=400))  # on the way
    # 500 positions at the office from 9:00 to 18:00, as iOS reports while standing there:
    # the phone stood still, so the first and the last are kept.
    for i in range(500):
        history.add(fix(day + timedelta(hours=1, seconds=i * 64), OFFICE[0], OFFICE[1] + i * 1e-6))
    assert history.count() == 5
    # Outside the zones, two fixes 100 m apart are one place; one 2 km away is another.
    history.add(fix(day + timedelta(hours=11), 0.2300, 0.0200))
    history.add(fix(day + timedelta(hours=11, minutes=20), 0.2309, 0.0200))
    history.add(fix(day + timedelta(hours=12), 0.2500, 0.0200))

    stays, more = history.stays(day, now[0], [HOME_ZONE, OFFICE_ZONE], 50)
    assert more is None
    summary = [(s.zone["name"] if s.zone else None, s.count) for s in reversed(stays)]
    assert summary == [("Home", 2), (None, 1), ("Office", 2), (None, 2), (None, 1)]
    office = stays[2].as_json()
    assert office["start"] == "2026-12-05T07:00:00Z" and office["end"] == "2026-12-05T15:52:16Z"
    assert office["zone"] == {"id": "office", "name": "Office"} and office["address"] is None

    # A page of two stays, then the rest from where it ended, nothing twice.
    first, next_end = history.stays(day, now[0], [HOME_ZONE, OFFICE_ZONE], 2)
    assert [s.count for s in first] == [1, 2] and next_end == first[-1].start
    rest, end = history.stays(
        day, datetime.fromtimestamp(next_end, UTC), [HOME_ZONE, OFFICE_ZONE], 50
    )
    assert [s.count for s in rest] == [2, 1, 2] and end is None


def test_a_year_of_positions_reads_one_page_fast(tmp_path):
    now = [datetime(2026, 12, 6, 12, 0, tzinfo=UTC)]
    history = history_of(tmp_path, now, days=366)
    start = int((now[0] - timedelta(days=365)).timestamp())
    rows = [
        (start + i * 300, 0.0 + (i // 200) * 0.01, 0.0, 50.0, "significant") for i in range(105_000)
    ]
    with history._lock, history._db:
        history._db.execute("BEGIN")
        history._db.executemany(
            "INSERT INTO positions (at, latitude, longitude, accuracy_m, source) "
            "VALUES (?, ?, ?, ?, ?)",
            rows,
        )
    begun = time.perf_counter()
    stays, more = history.stays(now[0] - timedelta(days=30), now[0], [], 5)
    assert time.perf_counter() - begun < 0.5
    assert len(stays) == 5 and more is not None and all(s.count == 200 for s in stays[1:])
    begun = time.perf_counter()
    week = history.stays(now[0] - timedelta(days=200), now[0] - timedelta(days=199), [], 200)
    assert time.perf_counter() - begun < 0.5 and week[0]


async def test_stays_are_named_newest_first_and_a_dead_geocoder_stops_the_pass(tmp_path):
    now = [datetime.now(UTC)]
    history = history_of(tmp_path, now)
    history.namer = FakeNamer()  # type: ignore[assignment]
    history.add(fix(now[0] - timedelta(minutes=40), 0.10, 0.0))
    history.add(fix(now[0] - timedelta(minutes=20), 0.20, 0.0))
    history.add(fix(now[0] - timedelta(minutes=10), *OFFICE))
    stays, _ = history.stays(now[0] - timedelta(hours=1), now[0], [OFFICE_ZONE], 10)
    assert history.name_in_background(stays) == 2
    await history._naming
    assert [a[0] for a in history.namer.asked] == [0.20, 0.10]
    stays, _ = history.stays(now[0] - timedelta(hours=1), now[0], [OFFICE_ZONE], 10)
    assert [s.as_json()["address"] and s.as_json()["address"]["street"] for s in stays] == [
        None,
        "Street 1",
        "Street 2",
    ]
    assert history.name_in_background(stays) == 0

    dead = FakeNamer(failing=True)
    history.namer = dead  # type: ignore[assignment]
    earlier = now[0] - timedelta(hours=2)
    for i in range(5):
        history.add(fix(earlier - timedelta(minutes=10 * i), 1.0 + i, 2.0))
    stays, _ = history.stays(earlier - timedelta(hours=1), earlier + timedelta(seconds=1), [], 10)
    assert history.name_in_background(stays) == 5
    await history._naming
    assert len(dead.asked) == 3


def test_the_app_reads_its_stays_by_period_and_page(located):
    namer = FakeNamer()
    located.app.state.hub_location.history.namer = namer
    now = datetime.now(UTC)
    for minutes, lat in ((300, 0.10), (200, 0.20), (100, 0.30), (30, HOME[0])):
        lon = HOME[1] if lat == HOME[0] else 0.0
        located.put(f"{BASE}/location", json=fix(now - timedelta(minutes=minutes), lat, lon))
    # An older fix iOS hands late is not the last position, but it is in the history.
    located.put(f"{BASE}/location", json=fix(now - timedelta(minutes=400), 0.0, 0.0))
    located.put(f"{BASE}/location", json=fix(now - timedelta(days=4), -1.0, 0.0))

    first = located.get(f"{BASE}/location/history", params={"limit": "2"})
    assert first.status_code == 200 and first.headers["Cache-Control"] == "no-store"
    body = first.json()
    assert body["retention_days"] == 3 and body["pending"] == 1
    assert [s["zone"] and s["zone"]["name"] for s in body["stays"]] == ["Home", None]
    assert body["stays"][0]["count"] == 1 and body["next_to"]
    older = located.get(
        f"{BASE}/location/history", params={"to": body["next_to"], "limit": "10"}
    ).json()
    assert [s["latitude"] for s in older["stays"]] == [0.2, 0.1, 0.0]
    assert older["next_to"] is None

    for _ in range(50):
        body = located.get(f"{BASE}/location/history").json()
        if body["pending"] == 0:
            break
        time.sleep(0.02)
    assert body["pending"] == 0
    assert all(s["address"]["town"] == "Springfield" for s in body["stays"] if not s["zone"])

    window = located.get(
        f"{BASE}/location/history",
        params={"from": iso(now - timedelta(minutes=250)), "to": iso(now - timedelta(minutes=50))},
    ).json()
    assert [s["latitude"] for s in window["stays"]] == [0.3, 0.2]

    for params, field in (
        ({"from": "yesterday"}, "from"),
        ({"from": iso(now), "to": iso(now - timedelta(hours=1))}, "from"),
        ({"limit": "0"}, "limit"),
        ({"limit": "5000"}, "limit"),
    ):
        assert_error(located.get(f"{BASE}/location/history", params=params), 422, "invalid", field)

    assert located.delete(f"{BASE}/location").status_code == 204
    assert located.get(f"{BASE}/location/history").json()["stays"] == []


def test_the_app_sets_the_days_kept(located):
    now = datetime.now(UTC)
    for hours in (60, 30, 1):
        located.put(
            f"{BASE}/location", json=fix(now - timedelta(hours=hours), 0.0 + hours / 100, 0.0)
        )
    settings = located.get(f"{BASE}/location/settings").json()
    assert settings == {
        "history_days": 3,
        "default_days": 3,
        "max_days": 366,
        "lost_phone_hours": 6,
        "default_lost_phone_hours": 6,
        "max_lost_phone_hours": 72,
    }

    lowered = located.put(f"{BASE}/location/settings", json={"history_days": 1})
    assert lowered.json()["history_days"] == 1
    week = located.get(
        f"{BASE}/location/history", params={"from": iso(now - timedelta(days=7))}
    ).json()
    assert week["retention_days"] == 1 and len(week["stays"]) == 1

    assert located.put(f"{BASE}/location/settings", json={"history_days": 0}).status_code == 200
    located.put(f"{BASE}/location", json=fix(now, 0.5, 0.0))
    assert located.get(f"{BASE}/location/history").json()["stays"] == []
    assert located.app.state.hub_location.store.read().last["latitude"] == 0.5
    for bad in (-1, 367, "7", True):
        assert_error(
            located.put(f"{BASE}/location/settings", json={"history_days": bad}),
            422,
            "invalid",
            "history_days",
        )


def test_the_history_and_its_setting_are_for_a_paired_app_only(located):
    token = located.headers.pop("Authorization")
    for method, path in (
        ("GET", "/location/history"),
        ("GET", "/location/settings"),
        ("PUT", "/location/settings"),
    ):
        url = f"{BASE}{path}"
        body = {"history_days": 30} if method == "PUT" else None
        assert_error(located.request(method, url, json=body), 401, "unauthorized")
        assert_error(
            located.request(method, url, json=body, headers=bearer(AGENT_TOKEN)),
            401,
            "unauthorized",
        )
    _device, uploader = pair(located, kind="uploader", name="Mac", platform="macos")
    assert_error(
        located.get(f"{BASE}/location/history", headers=bearer(uploader)), 403, "forbidden"
    )
    assert_error(
        located.put(
            f"{BASE}/location/settings", json={"history_days": 30}, headers=bearer(uploader)
        ),
        403,
        "forbidden",
    )
    located.headers["Authorization"] = token
    assert located.get(f"{BASE}/location/settings").json()["history_days"] == 3


def located_with_history(tmp_path, now) -> HubLocation:
    history = history_of(tmp_path, now, days=30)
    history.namer = FakeNamer()  # type: ignore[assignment]
    location = HubLocation(
        LocationStore(tmp_path / "location.json"),
        lambda: [HOME_ZONE, OFFICE_ZONE],
        history=history,
    )
    return location


async def test_the_assistant_reads_where_the_user_was_in_words(tmp_path, ctx):
    tz = ZoneInfo("Europe/Paris")
    yesterday = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(
        days=1
    )
    now = [datetime.now(UTC)]
    location = located_with_history(tmp_path, now)
    location.record(fix(yesterday + timedelta(hours=8), *HOME))
    for i in range(40):
        location.record(fix(yesterday + timedelta(hours=9, minutes=i * 12), *OFFICE))
    location.record(fix(yesterday + timedelta(hours=18, minutes=30), 0.2300, 0.0200))
    (_, tool) = build_location_tools(location, "Europe/Paris", "Home")
    assert tool.name == "get_my_location_history" and not tool.writes

    at = (yesterday + timedelta(hours=15)).strftime("%Y-%m-%d %H:%M")
    result = await tool.handler({"at": at}, ctx)
    assert result["at_that_time"]["place"] == "Office"
    # Forty positions at one spot: the phone stood still, the first and the last are kept.
    assert result["at_that_time"]["positions"] == 2
    assert result["at_that_time"]["from"].endswith("09:00")
    assert result["at_that_time"]["to"].endswith("16:48")
    # Six hours around the moment: home at 8:00 is out of it.
    assert [s["place"] for s in result["stays"]] == ["Office", "Street 1, Old Town, Springfield"]
    without_links = str({**result, "stays": [{**s, "map_link": ""} for s in result["stays"]]})
    without_links = without_links.replace(str(result["at_that_time"]["map_link"]), "")
    assert "0.2093" not in without_links and "0.23" not in without_links
    assert "Street 1" in ctx.position_words
    assert any(w.startswith("https://www.openstreetmap.org/") for w in ctx.position_words)

    evening = (yesterday + timedelta(hours=17, minutes=30)).strftime("%Y-%m-%d %H:%M")
    between = await tool.handler({"at": evening}, ctx)
    assert between["at_that_time"] is None
    assert between["last_before"]["place"] == "Office"
    assert between["first_after"]["place"].startswith("Street")

    day = await tool.handler({"from": yesterday.strftime("%Y-%m-%d")}, ctx)
    assert [s["place"] for s in day["stays"]][:2] == ["Home", "Office"]
    assert len(day["stays"]) == 3 and "truncated" not in day
    with pytest.raises(ToolError, match="local time"):
        await tool.handler({"at": "yesterday around 3"}, ctx)

    location.history.set_days(0, "d_1")
    off = await tool.handler({}, ctx)
    assert "no history" in off["note"]


async def test_get_my_location_says_since_when_the_user_is_there(tmp_path, ctx):
    now = [datetime.now(UTC)]
    location = located_with_history(tmp_path, now)
    location.record(fix(now[0] - timedelta(hours=9), 0.25, -0.03))
    for minutes in (420, 300, 120, 5):
        location.record(fix(now[0] - timedelta(minutes=minutes), *OFFICE))
    (tool, _) = build_location_tools(location, "Europe/Paris", "Home")
    result = await tool.handler({}, ctx)
    tz = ZoneInfo("Europe/Paris")
    assert result["place"] == "at Office" and result["positions_here"] == 2
    assert result["here_since"] == (now[0] - timedelta(minutes=420)).astimezone(tz).strftime(
        "%Y-%m-%d %H:%M"
    )
    assert result["left_previous_place_after"]


async def test_the_old_positions_never_go_into_a_write_either(tmp_path, ctx):
    kept: list[dict] = []

    async def keep(args, _ctx):
        kept.append(args)
        return {"result": "remembered"}

    now = [datetime.now(UTC)]
    location = located_with_history(tmp_path, now)
    location.record(fix(now[0] - timedelta(hours=3), 0.2300, 0.0200))
    location.record(fix(now[0] - timedelta(hours=1), *OFFICE))
    registry = ToolRegistry(
        [
            *build_location_tools(location, "Europe/Paris", "Home"),
            Tool("remember", "", {"type": "object"}, keep, needs_clean_turn=True),
        ]
    )
    result = await registry.run("get_my_location_history", {}, ctx)
    street = result["stays"][0]["address"]["street"]
    for leak in ({"fact": f"Sam was on {street}"}, {"fact": result["stays"][0]["map_link"]}):
        with pytest.raises(ToolError, match="stays with them"):
            await registry.run("remember", leak, ctx)
    await registry.run("remember", {"fact": "Sam likes Springfield"}, ctx)
    assert kept == [{"fact": "Sam likes Springfield"}]
