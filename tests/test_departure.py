import asyncio
import json
import logging
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from lineup_agent.conversations import Conversation
from lineup_agent.departure import (
    NOTE,
    OUTAGE_MINUTES,
    SAME_DEPARTURE,
    Departure,
    Whereabouts,
    record,
)
from lineup_agent.hub_location import HubLocation, LocationStore
from lineup_agent.i18n import strings
from lineup_agent.tools.base import Tool, ToolContext, ToolError, ToolRegistry
from lineup_agent.tools.find_my import device_from
from lineup_agent.tools.proposals import build_proposal_tools


class Home:
    def __init__(self):
        self.lock = {"name": "Front door", "device": "smart_lock", "state": "locked"}
        self.lights = {"Living room": False, "Kitchen": False}
        self.asked_on = set()
        self.playing = "paused"
        self.tv_on = False
        self.apple = []
        self.entities = {
            "lock": [{"entity_id": "lock.back", "name": "Back door", "state": "locked"}],
            "light": [{"entity_id": "light.hall", "name": "Hall", "state": "off"}],
            "media_player": [{"entity_id": "media_player.den", "name": "Den", "state": "idle"}],
        }
        self.calls = []
        self.fail = set()

    def tool(self, name, handler, **flags):
        async def run(args, ctx):
            self.calls.append((name, args))
            if name in self.fail:
                raise ToolError(f"{name} is down")
            return handler(args)

        return Tool(name, name, {"type": "object"}, run, **flags)

    def lock_door(self, args):
        self.lock["state"] = "locked"
        return {"sent": "lock", "confirmed": True}

    def set_lights(self, args):
        self.lights = dict.fromkeys(self.lights, False)
        return {"status": "done"}

    def direct(self):
        return [
            self.tool("get_lock_state", lambda a: {"locks": [dict(self.lock)]}),
            self.tool("lock_door", self.lock_door, needs_clean_turn=True),
            self.tool(
                "list_hue_lights",
                lambda a: {
                    "rooms": [
                        {
                            "room": n,
                            "lights": [
                                {
                                    "name": n,
                                    "on": on,
                                    "reachable": True,
                                    **({"user_asked_on": True} if n in self.asked_on else {}),
                                }
                            ],
                        }
                        for n, on in self.lights.items()
                    ]
                },
            ),
            self.tool("set_hue_lights", self.set_lights, needs_clean_turn=True),
            self.tool("get_speaker_state", lambda a: {"playing": self.playing}),
            self.tool("control_speaker", lambda a: {"status": "done"}, needs_clean_turn=True),
            self.tool("get_tv_state", lambda a: {"on": self.tv_on, "app": "netflix"}),
            self.tool("control_tv", lambda a: {"status": "done"}, needs_clean_turn=True),
            self.tool("get_apple_media_state", lambda a: {"devices": list(self.apple)}),
            self.tool("control_apple_media", lambda a: {"status": "done"}, needs_clean_turn=True),
        ]

    def home_assistant(self):
        return [
            self.tool(
                "list_entities",
                lambda a: {"entities": [dict(e) for e in self.entities[a["domain"]]]},
            ),
            self.tool("call_service", lambda a: {"status": "done"}, needs_clean_turn=True),
        ]

    def registry(self, *, direct=True, ha=False):
        tools = [*(self.direct() if direct else []), *(self.home_assistant() if ha else [])]
        registry = ToolRegistry(tools)
        registry.extend(build_proposal_tools(registry))
        return registry


def waiting(conv):
    return [(p.tool, p.args, p.summary) for p in conv.proposals]


async def test_all_shut_says_nothing():
    home, conv = Home(), Conversation(id="c")
    report = await Departure(home.registry()).check(conv)
    assert report.text == "" and report.actions == []
    assert conv.proposals == [] and conv.messages == []


async def test_what_is_left_is_said_and_each_fix_waits_for_a_go():
    home, conv = Home(), Conversation(id="c")
    home.lock["state"] = "unlocked"
    home.lights["Kitchen"] = True
    home.playing = "playing"
    home.tv_on = True
    report = await Departure(home.registry(), tv_name="projector").check(conv)

    assert report.text.split("\n") == [
        "🏠 You left, but:",
        '🔓 "Front door" is not locked.',
        "💡 1 light(s) on: Kitchen.",
        "🔊 The speaker is still playing.",
        "📽️ The projector is still on (netflix).",
    ]
    assert waiting(conv) == [
        ("lock_door", {"lock": "Front door"}, 'Lock "Front door"'),
        ("set_hue_lights", {"target": "all", "on": False}, "Turn off the lights"),
        ("control_speaker", {"standby": True}, "Put the speaker in standby"),
        ("control_tv", {"power": "off"}, "Turn off the projector"),
    ]
    assert [a["number"] for a in report.actions] == [1, 2, 3, 4]
    # Nothing ran: only reads so far.
    assert not {name for name, _ in home.calls} & {"lock_door", "set_hue_lights", "control_tv"}


async def test_the_words_follow_the_language():
    home, conv = Home(), Conversation(id="c")
    home.lock["state"] = "unlocked"
    report = await Departure(home.registry(), language="fr").check(conv)
    assert report.text == "🏠 Tu es parti, mais :\n🔓 « Front door » n'est pas fermée à clé."
    assert conv.proposals[0].summary == "Fermer « Front door » à clé"


async def test_a_yes_in_a_later_turn_runs_exactly_the_fixes_shown():
    home, conv = Home(), Conversation(id="c")
    home.lock["state"] = "unlocked"
    home.lights["Kitchen"] = True
    registry = home.registry()
    report = await Departure(registry).check(conv)
    ctx = ToolContext(conv)

    # Not shown yet (main.with_waiting marks them): nothing can run.
    conv.turn += 1
    with pytest.raises(ToolError, match="Nothing is waiting"):
        await registry.run("run_proposals", {}, ctx)
    conv.mark_shown([a["number"] for a in report.actions])
    done = await registry.run("run_proposals", {"numbers": [2]}, ctx)

    assert [d["number"] for d in done["done"]] == [2]
    assert ("set_hue_lights", {"target": "all", "on": False}) in home.calls
    assert "lock_door" not in {name for name, _ in home.calls}
    assert [p.tool for p in conv.proposals] == ["lock_door"]


async def test_leaving_twice_does_not_park_the_same_fix_twice():
    home, conv = Home(), Conversation(id="c")
    home.lights["Kitchen"] = True
    check = Departure(home.registry())
    first = await check.check(conv)
    conv.mark_shown([a["number"] for a in first.actions])
    second = await check.check(conv)
    assert len(conv.proposals) == 1 and second.actions == []
    assert second.text == first.text


async def test_many_lights_are_named_up_to_a_few():
    home, conv = Home(), Conversation(id="c")
    home.lights = dict.fromkeys(["A", "B", "C", "D", "E", "F", "G"], True)
    report = await Departure(home.registry()).check(conv)
    assert "💡 7 light(s) on: A, B, C, D, E and 2 more." in report.text


async def test_the_apple_tv_and_a_playing_homepod_are_offered():
    home, conv = Home(), Conversation(id="c")
    home.apple = [
        {"device": "Living room TV", "kind": "apple_tv", "on": True, "app": "TV"},
        {"device": "Office", "kind": "homepod", "on": True, "playing": True},
        {"device": "Kitchen", "kind": "homepod", "on": True, "playing": False},
        {"device": "Bedroom", "kind": "homepod", "on": False, "playing": True},
        {"device": "Attic", "reachable": False, "note": "asleep"},
    ]
    report = await Departure(home.registry()).check(conv)
    assert report.text.split("\n")[1:] == [
        '📺 The Apple TV "Living room TV" is on (TV).',
        '🔈 The HomePod "Office" is still playing.',
    ]
    assert [(p.tool, p.args) for p in conv.proposals] == [
        ("control_apple_media", {"device": "Living room TV", "action": "turn_off"}),
        ("control_apple_media", {"device": "Office", "action": "pause"}),
    ]


async def test_an_open_door_is_said_but_never_locked():
    home, conv = Home(), Conversation(id="c")
    home.lock.update(state="unlocked", door="open")
    report = await Departure(home.registry()).check(conv)
    assert report.text.split("\n") == [
        "🏠 You left, but:",
        '🚪 The door of "Front door" was left open.',
        "I can't do anything about it from here.",
    ]
    assert conv.proposals == [] and report.actions == []


async def test_an_unreadable_lock_is_said():
    home, conv = Home(), Conversation(id="c")
    home.fail.add("get_lock_state")
    report = await Departure(home.registry()).check(conv)
    assert "⚠️ I couldn't read the lock." in report.text


async def test_an_unreadable_light_alone_stays_silent():
    home, conv = Home(), Conversation(id="c")
    home.fail.add("list_hue_lights")
    assert (await Departure(home.registry()).check(conv)).text == ""


async def test_an_opener_is_not_a_door_to_lock():
    home, conv = Home(), Conversation(id="c")
    home.lock.update(device="opener", state="online")
    assert (await Departure(home.registry()).check(conv)).text == ""


async def test_only_the_devices_set_up_are_read():
    home, conv = Home(), Conversation(id="c")
    home.lights["Kitchen"] = True
    tools = [t for t in home.direct() if "hue" in t.name]
    check = Departure(ToolRegistry(tools))
    report = await check.check(conv)
    assert check.watches_something
    assert report.text.split("\n")[1:] == ["💡 1 light(s) on: Kitchen."]
    assert {name for name, _ in home.calls} == {"list_hue_lights"}
    assert not Departure(ToolRegistry([])).watches_something


async def test_home_assistant_covers_what_no_direct_tool_does():
    home, conv = Home(), Conversation(id="c")
    home.entities["lock"][0]["state"] = "unlocked"
    home.entities["light"][0]["state"] = "on"
    home.entities["media_player"][0]["state"] = "playing"
    report = await Departure(home.registry(direct=False, ha=True)).check(conv)

    assert report.text.split("\n")[1:] == [
        '🔓 "Back door" is not locked: ask me to lock it.',
        "💡 1 light(s) on: Hall.",
        '🔊 "Den" is still playing.',
    ]
    # A lock is a sensitive domain in Home Assistant: said, never offered.
    assert waiting(conv) == [
        (
            "call_service",
            {"domain": "light", "service": "turn_off", "entity_id": ["light.hall"]},
            "Turn off the lights",
        ),
        (
            "call_service",
            {"domain": "media_player", "service": "media_pause", "entity_id": ["media_player.den"]},
            'Pause "Den"',
        ),
    ]


async def test_direct_devices_come_before_home_assistant_entities():
    home, conv = Home(), Conversation(id="c")
    home.entities["lock"][0]["state"] = "unlocked"
    home.entities["light"][0]["state"] = "on"
    home.entities["media_player"][0]["state"] = "playing"
    report = await Departure(home.registry(ha=True)).check(conv)
    assert report.text == ""
    assert "list_entities" not in {name for name, _ in home.calls}


async def test_lights_the_user_had_turned_on_are_not_offered():
    home, conv = Home(), Conversation(id="c")
    home.lights["Living room"] = True
    home.asked_on = {"Living room"}
    report = await Departure(home.registry()).check(conv)
    assert report.text == "" and conv.proposals == []


async def test_the_other_lights_are_turned_off_alone():
    home, conv = Home(), Conversation(id="c")
    home.lights = {"Living room": True, "Kitchen": True, "Hall": True}
    home.asked_on = {"Living room"}
    report = await Departure(home.registry()).check(conv)
    assert report.text.split("\n")[1:] == ["💡 2 light(s) on: Kitchen, Hall."]
    assert waiting(conv) == [
        ("set_hue_lights", {"target": "Kitchen", "on": False}, 'Turn off "Kitchen"'),
        ("set_hue_lights", {"target": "Hall", "on": False}, 'Turn off "Hall"'),
    ]


def test_the_check_is_kept_in_the_history_for_the_yes():
    conv = Conversation(id="c")
    record(conv, "🏠 You left, but: ...")
    assert conv.messages == [
        {"role": "user", "content": NOTE},
        {"role": "assistant", "content": "🏠 You left, but: ..."},
    ]


# --- Noticing the departure: the home zone, the Wi-Fi ----------------------------------------

MIDDAY = datetime(2026, 11, 14, 12, 0, tzinfo=UTC)
LATE = datetime(2026, 11, 14, 23, 0, tzinfo=UTC)
LEFT_HOME = {"zone": "home", "name": "Home", "home": True, "kind": "exit", "at": "x"}
PHONE = "Sams-Phone"


class Watched(Home):
    def __init__(self):
        super().__init__()
        self.now = MIDDAY
        self.phone = {"device": PHONE, "connected": True, "since": "2026-11-14T08:00+00:00"}

    def registry(self, *, wifi=True, **kwargs):
        registry = super().registry(**kwargs)
        if wifi:
            registry.extend([self.tool("who_is_home", lambda a: {"devices": [dict(self.phone)]})])
        return registry

    def off_wifi(self, last_seen: str) -> None:
        self.phone = {"device": PHONE, "connected": False, "last_seen": last_seen}


def watching(home, tmp_path, *, wifi=True, zone=True, minutes=20):
    return Departure(
        home.registry(wifi=wifi),
        state_file=tmp_path / "departure.json",
        on_leaving_home=zone,
        wifi_device=PHONE,
        wifi_minutes=minutes,
        clock=lambda: home.now,
    )


def test_without_a_way_of_its_own_every_call_is_checked(tmp_path):
    home = Watched()
    departure = watching(home, tmp_path, wifi=False, zone=False)
    assert not departure.automatic
    assert departure.departed("client") and departure.departed("client")
    assert not departure.zone_crossed(LEFT_HOME)


def test_leaving_the_home_zone_is_a_departure_checked_once(tmp_path):
    home = Watched()
    departure = watching(home, tmp_path, wifi=False)
    assert departure.automatic and not departure.watches_wifi
    for other in (
        {**LEFT_HOME, "kind": "enter"},
        {**LEFT_HOME, "zone": "beach", "home": False},
        {**LEFT_HOME, "manual": True},
    ):
        assert not departure.zone_crossed(other)
    assert departure.zone_crossed(LEFT_HOME)
    # The phone's automation minutes later saw the same departure.
    home.now = MIDDAY + timedelta(minutes=4)
    assert not departure.departed("client")
    home.now = MIDDAY + SAME_DEPARTURE
    assert departure.departed("client")


def test_the_departure_and_the_switch_survive_a_restart(tmp_path):
    home = Watched()
    assert watching(home, tmp_path, wifi=False).zone_crossed(LEFT_HOME)
    again = watching(home, tmp_path, wifi=False)
    assert again.away and not again.zone_crossed(LEFT_HOME)
    again.set_enabled(False)
    assert (tmp_path / "departure.json").stat().st_mode & 0o777 == 0o600
    restarted = watching(home, tmp_path, wifi=False)
    assert restarted.enabled is False
    home.now = MIDDAY + timedelta(hours=2)
    assert not restarted.departed("client") and not restarted.zone_crossed(LEFT_HOME)
    restarted.set_enabled(True)
    assert restarted.departed("client")


def test_a_broken_state_file_starts_afresh(tmp_path):
    (tmp_path / "departure.json").write_text('{"away_since": 3, "paused": "yes"}')
    departure = watching(Watched(), tmp_path)
    assert not departure.away and departure.enabled


async def test_off_the_wifi_long_enough_is_a_departure(tmp_path):
    home = Watched()
    departure = watching(home, tmp_path, zone=False)
    assert departure.watches_wifi
    assert not await departure.look_at_wifi()  # seen home
    home.off_wifi("2026-11-14T11:50+00:00")
    assert not await departure.look_at_wifi()  # 10 minutes: not yet
    home.now = MIDDAY + timedelta(minutes=15)
    assert await departure.look_at_wifi()
    assert departure.away and not await departure.look_at_wifi()
    # Lineup leaving the zone later saw the same departure.
    assert not departure.departed("lineup")


async def test_the_wifi_is_not_watched_at_night(tmp_path):
    home = Watched()
    home.now = LATE - timedelta(hours=1)
    departure = watching(home, tmp_path, zone=False)
    await departure.look_at_wifi()
    home.now = LATE
    home.off_wifi("2026-11-14T21:00+00:00")
    assert not await departure.look_at_wifi()


async def test_the_phone_must_be_seen_home_first(tmp_path):
    home = Watched()
    home.off_wifi("2026-11-14T08:00+00:00")
    assert not await watching(home, tmp_path, zone=False).look_at_wifi()


async def test_a_phone_the_router_does_not_know_is_no_departure(tmp_path):
    home = Watched()
    departure = watching(home, tmp_path, zone=False)
    await departure.look_at_wifi()
    home.phone = {"device": PHONE, "known_to_the_router": False}
    home.now = MIDDAY + timedelta(hours=1)
    assert not await departure.look_at_wifi()


async def test_back_on_the_wifi_rearms_the_next_departure(tmp_path):
    home = Watched()
    departure = watching(home, tmp_path)
    assert departure.departed("client")
    # Caught again on the way out: still away.
    home.now = MIDDAY + timedelta(minutes=5)
    await departure.look_at_wifi()
    assert departure.away
    home.now = MIDDAY + timedelta(minutes=90)
    await departure.look_at_wifi()
    assert not departure.away
    assert departure.zone_crossed(LEFT_HOME)


async def test_no_wifi_watch_without_its_tool_minutes_or_phone(tmp_path):
    home = Watched()
    assert not watching(home, tmp_path, wifi=False, zone=False).watches_wifi
    assert not watching(home, tmp_path, zone=False, minutes=0).watches_wifi
    nameless = Departure(home.registry(), wifi_minutes=20, clock=lambda: home.now)
    assert not nameless.watches_wifi and not await nameless.look_at_wifi()


async def test_the_watch_tells_each_departure_once(tmp_path, monkeypatch):
    home = Watched()
    departure = watching(home, tmp_path, zone=False)
    told = []
    rounds = iter([MIDDAY, MIDDAY + timedelta(minutes=30), MIDDAY + timedelta(minutes=35)])

    async def step(_seconds):
        try:
            home.now = next(rounds)
        except StopIteration:
            raise asyncio.CancelledError from None
        home.off_wifi("2026-11-14T12:01+00:00")

    async def tell():
        told.append(home.now)

    monkeypatch.setattr("lineup_agent.departure.asyncio.sleep", step)
    with pytest.raises(asyncio.CancelledError):
        await departure.watch(tell, 120)
    assert told == [MIDDAY + timedelta(minutes=30)]


# --- Off the Wi-Fi, but where is the phone? -------------------------------------------------

FIXTURES = Path(__file__).parent / "fixtures" / "departure"
HOME_SPOT = (45.0, 5.0)
HOME_ZONE = {
    "id": "home",
    "name": "Home",
    "latitude": HOME_SPOT[0],
    "longitude": HOME_SPOT[1],
    "radius_m": 120,
    "home": True,
}
# The phone left the Wi-Fi at 11:50; 20 minutes later, at 12:15, the Wi-Fi alone says gone.
OFF_WIFI = "2026-11-14T11:50+00:00"
GONE = MIDDAY + timedelta(minutes=15)


class RecordedFindMy:
    """Find My answering with a recorded device list, or wanting its login (the 450)."""

    def __init__(self, fixture: str | None):
        self.fixture = fixture
        self.login_needed = fixture is None
        self.asked = 0

    async def devices(self):
        self.asked += 1
        if self.fixture is None:
            raise ToolError("Find My wants the login again")
        data = json.loads((FIXTURES / self.fixture).read_text())
        members = {"prs-jo": {"firstName": "Jo"}}
        return [device_from(d, True, members) for d in data["devices"]]


def lineup(tmp_path, fixture: str | None) -> HubLocation:
    file = tmp_path / "location.json"
    if fixture is not None:
        shutil.copy(FIXTURES / fixture, file)
    return HubLocation(LocationStore(file), zones=lambda: [dict(HOME_ZONE)])


def located(home, tmp_path, *, find_my=None, lineup_file=None, with_lineup=True):
    where = Whereabouts(
        home=lambda: HOME_SPOT,
        location=lineup(tmp_path, lineup_file) if with_lineup else None,
        find_my=find_my,
        clock=lambda: home.now,
    )
    return Departure(
        home.registry(),
        state_file=tmp_path / "departure.json",
        wifi_device=PHONE,
        wifi_minutes=20,
        whereabouts=where,
        clock=lambda: home.now,
    )


async def off_the_wifi(home, departure):
    """Seen home, then off the Wi-Fi since OFF_WIFI; the look at GONE: a departure or not."""
    assert not await departure.look_at_wifi()
    home.off_wifi(OFF_WIFI)
    home.now = GONE
    return await departure.look_at_wifi()


async def test_off_the_wifi_but_located_at_home_is_no_departure(tmp_path):
    home, find_my = Watched(), RecordedFindMy("find-my-at-home.json")
    departure = located(home, tmp_path, find_my=find_my, with_lineup=False)
    assert not await off_the_wifi(home, departure)
    assert not departure.away and find_my.asked == 1
    # Still off the Wi-Fi and still home an hour on: still nothing said.
    for minutes in range(10, 70, 10):
        home.now = GONE + timedelta(minutes=minutes)
        assert not await departure.look_at_wifi()
    assert not departure.away


async def test_off_the_wifi_and_located_away_is_a_departure(tmp_path):
    home, find_my = Watched(), RecordedFindMy("find-my-away.json")
    departure = located(home, tmp_path, find_my=find_my, with_lineup=False)
    assert await off_the_wifi(home, departure)
    assert departure.away


async def test_off_the_wifi_without_a_fix_is_no_departure_yet(tmp_path):
    home, find_my = Watched(), RecordedFindMy(None)
    departure = located(home, tmp_path, find_my=find_my, with_lineup=False)
    # Find My waits for its login: unknown is not away, and it is not even asked.
    assert not await off_the_wifi(home, departure)
    assert not departure.away and find_my.asked == 0
    # Logged in again but failing: still unknown.
    find_my.login_needed = False
    home.now = GONE + timedelta(minutes=10)
    assert not await departure.look_at_wifi()
    assert find_my.asked == 1 and not departure.away
    # A fix that places the phone away, at the next look allowed: the departure is told.
    find_my.fixture = "find-my-away.json"
    home.now = GONE + timedelta(minutes=15)
    assert not await departure.look_at_wifi()  # asked 5 minutes ago: not again yet
    home.now = GONE + timedelta(minutes=20)
    assert await departure.look_at_wifi()


async def test_lineup_at_home_after_the_wifi_dropped_is_no_departure(tmp_path):
    home = Watched()
    departure = located(home, tmp_path, lineup_file="lineup-at-home.json")
    assert not await off_the_wifi(home, departure)


async def test_lineup_leaving_the_home_zone_after_the_wifi_dropped_is_a_departure(tmp_path):
    home = Watched()
    departure = located(home, tmp_path, lineup_file="lineup-left-home.json")
    assert await off_the_wifi(home, departure)


async def test_a_lineup_position_from_before_the_wifi_dropped_says_nothing(tmp_path):
    home = Watched()
    departure = located(home, tmp_path, lineup_file="lineup-stale.json")
    assert not await off_the_wifi(home, departure)
    # Find My, fresh, says where the phone is.
    home, find_my = Watched(), RecordedFindMy("find-my-away.json")
    departure = located(home, tmp_path, find_my=find_my, lineup_file="lineup-stale.json")
    assert await off_the_wifi(home, departure)


async def test_the_freshest_word_wins(tmp_path):
    # Lineup placed the phone home at 12:08, Find My away at 12:14.
    home = Watched()
    find_my = RecordedFindMy("find-my-away.json")
    departure = located(home, tmp_path, find_my=find_my, lineup_file="lineup-at-home.json")
    assert await off_the_wifi(home, departure)


async def test_without_a_way_to_locate_the_wifi_decides_after_its_grace(tmp_path):
    # Lineup's sharing on but no position ever sent, and no Find My: the Wi-Fi alone, as
    # before, after its minutes.
    home = Watched()
    departure = located(home, tmp_path, lineup_file=None)
    assert not await departure.look_at_wifi()
    home.off_wifi(OFF_WIFI)
    home.now = MIDDAY + timedelta(minutes=5)
    assert not await departure.look_at_wifi()
    home.now = GONE
    assert await departure.look_at_wifi()


class Outage:
    """A watched home whose router can be out of reach, and what the user is told."""

    def __init__(self, tmp_path, now=MIDDAY):
        self.home = Watched()
        self.home.now = now
        self.departure = watching(self.home, tmp_path, zone=False)
        self.told = []

    async def tell(self, text):
        self.told.append(text)

    async def nothing(self):
        return None

    async def look(self, minutes=0):
        """One look a minute, for so many minutes from the current time."""
        start = self.home.now
        for minute in range(minutes + 1):
            self.home.now = start + timedelta(minutes=minute)
            await self.departure.look_once(self.nothing, self.tell)


LOST = strings("en").departure_wifi_lost.format(minutes=OUTAGE_MINUTES)
BACK = strings("en").departure_wifi_back


async def test_a_router_out_of_reach_logs_one_line_without_a_traceback(tmp_path, caplog):
    out = Outage(tmp_path)
    out.home.fail.add("who_is_home")
    with caplog.at_level(logging.WARNING, logger="lineup_agent.departure"):
        await out.look()

    (line,) = caplog.records
    assert line.levelno == logging.WARNING
    assert "who_is_home is down" in line.getMessage()
    assert line.exc_info is None
    assert out.told == []


async def test_an_unexpected_failure_keeps_its_traceback(tmp_path, caplog):
    out = Outage(tmp_path)

    async def broken():
        raise KeyError("devices")

    out.departure.look_at_wifi = broken
    with caplog.at_level(logging.WARNING, logger="lineup_agent.departure"):
        await out.look()

    (line,) = caplog.records
    assert line.exc_info is not None


async def test_the_router_out_of_reach_for_half_an_hour_is_said_once_then_its_return(
    tmp_path, caplog
):
    out = Outage(tmp_path)
    out.home.fail.add("who_is_home")
    with caplog.at_level(logging.WARNING, logger="lineup_agent.departure"):
        await out.look(OUTAGE_MINUTES - 1)
        assert out.told == []
        await out.look(60)
    assert out.told == [LOST]
    assert [r.levelno for r in caplog.records].count(logging.ERROR) == 1

    out.home.fail.clear()
    await out.look(5)
    assert out.told == [LOST, BACK]


async def test_a_look_that_works_starts_the_half_hour_again(tmp_path):
    out = Outage(tmp_path)
    out.home.fail.add("who_is_home")
    await out.look(OUTAGE_MINUTES - 5)
    out.home.fail.clear()
    await out.look()
    out.home.fail.add("who_is_home")
    await out.look(OUTAGE_MINUTES - 5)
    assert out.told == []


async def test_the_router_out_of_reach_at_night_is_said_only_in_the_wifi_hours(tmp_path):
    out = Outage(tmp_path, now=LATE)
    out.home.fail.add("who_is_home")
    await out.look(120)
    assert out.told == []
    out.home.now = MIDDAY + timedelta(days=1)
    await out.look()
    assert out.told == [LOST]


async def test_the_router_back_at_night_is_said_in_the_morning(tmp_path):
    out = Outage(tmp_path, now=LATE - timedelta(hours=2))  # 21:00
    out.home.fail.add("who_is_home")
    await out.look(OUTAGE_MINUTES)
    assert out.told == [LOST]
    out.home.fail.clear()
    out.home.now = LATE
    await out.look()
    assert out.told == [LOST]
    out.home.now = MIDDAY + timedelta(days=1)
    await out.look()
    assert out.told == [LOST, BACK]


# --- Leaving the car ------------------------------------------------------------------------

NOON = datetime(2026, 11, 14, 11, 0, tzinfo=UTC)


class Car(Home):
    def __init__(self):
        super().__init__()
        self.car = {
            "car": "the Audi",
            "locked": True,
            "captured_at": (NOON + timedelta(minutes=2)).isoformat(),
        }
        self.refreshed = None
        self.slept = []
        self.parked = True
        self.while_waiting = None
        self.now = NOON

    def car_state(self, args):
        if args.get("refresh") and self.refreshed is not None:
            self.car = self.refreshed
        return dict(self.car)

    def registry(self, *, lock=True):
        tools = [
            self.tool("get_car_state", self.car_state),
            self.tool("get_car_location", lambda a: {"car": "the Audi", "parked": self.parked}),
        ]
        if lock:
            tools.append(
                self.tool("lock_car", lambda a: {"result": "succeeded"}, needs_clean_turn=True)
            )
        registry = ToolRegistry(tools)
        registry.extend(build_proposal_tools(registry))
        return registry

    async def sleep(self, seconds):
        self.slept.append(seconds)
        if self.while_waiting:
            self.while_waiting()


def car_check(car, *, lock=True, language="en"):
    return Departure(
        car.registry(lock=lock),
        language=language,
        car_wait_seconds=180,
        clock=lambda: car.now,
        sleep=car.sleep,
    )


async def said(departure, car, link=""):
    """What leaving the car says, as main says it: (text, proposals parked) or None."""
    found = await departure.left_car(link)
    if found is None:
        return None
    findings, name = found
    conv = Conversation(id="c")
    report = departure.report(findings, f"🚗 You left {name}, but:", conv)
    return report.text, waiting(conv)


async def test_a_locked_and_shut_car_says_nothing_after_the_wait():
    car = Car()
    assert await said(car_check(car), car) == ("", [])
    assert car.slept == [180]
    assert ("get_car_state", {"refresh": True}) not in car.calls


async def test_an_unlocked_car_is_offered_a_lock_that_waits_for_a_go():
    car = Car()
    car.car["locked"] = False
    text, parked = await said(car_check(car), car)
    assert text == "🚗 You left the Audi, but:\n🔓 The Audi is not locked."
    assert parked == [("lock_car", {}, "Lock the Audi")]
    assert not any(name == "lock_car" for name, _ in car.calls)


async def test_the_car_words_follow_the_language():
    car = Car()
    car.car.update(car="l'Audi", locked=False, open_windows=["frontLeft"])
    departure = car_check(car, language="fr")
    findings, name = await departure.left_car()
    report = departure.report(findings, f"🚗 Tu as quitté {name}, mais :", Conversation(id="c"))
    assert report.text.split("\n")[1:] == [
        "🔓 L'Audi n'est pas verrouillée.",
        "🪟 Fenêtre(s) ouverte(s) : avant gauche.",
    ]


async def test_open_doors_and_windows_are_said_and_never_locked():
    car = Car()
    car.car.update(locked=False, open_doors=["trunk"], open_windows=["frontLeft", "rearRight"])
    text, parked = await said(car_check(car), car)
    assert parked == []
    assert text.split("\n")[1:] == [
        "🔓 The Audi is not locked.",
        "🚪 Open: trunk.",
        "🪟 Window(s) open: front left, rear right.",
        "I can't do anything about it from here.",
    ]


async def test_without_the_pin_an_unlocked_car_is_only_said():
    car = Car()
    car.car["locked"] = False
    text, parked = await said(car_check(car, lock=False), car)
    assert parked == [] and "is not locked" in text


async def test_an_old_report_wakes_the_car_once():
    car = Car()
    car.car["captured_at"] = (NOON - timedelta(hours=3)).isoformat()
    car.refreshed = {"car": "the Audi", "locked": True, "captured_at": NOON.isoformat()}
    assert await said(car_check(car), car) == ("", [])
    assert ("get_car_state", {"refresh": True}) in car.calls


async def test_a_car_that_sent_nothing_since_is_said():
    car = Car()
    car.car["captured_at"] = (NOON - timedelta(hours=3)).isoformat()
    text, _ = await said(car_check(car), car)
    assert text.split("\n")[1].startswith("📡 The Audi has sent nothing since you left it")


async def test_a_car_still_in_use_is_left_alone():
    car = Car()
    car.car.update(locked=False, in_use=True)
    assert await said(car_check(car), car) == ("", [])


async def test_an_unreadable_car_is_said():
    car = Car()
    car.fail.add("get_car_state")
    text, _ = await said(car_check(car), car)
    assert "⚠️ I couldn't read the car." in text


async def test_carplay_and_bluetooth_give_one_check():
    car = Car()
    car.car["locked"] = False
    departure = car_check(car)
    assert await said(departure, car, "carplay") is not None
    assert await said(departure, car, "bluetooth") is None
    car.now = NOON + timedelta(minutes=30)
    car.car["captured_at"] = car.now.isoformat()
    assert await said(departure, car) is not None


async def test_without_a_car_nothing_is_checked():
    home = Home()
    departure = Departure(home.registry())
    assert not departure.watches_car
    assert await departure.left_car() is None


def getting_in(car):
    """What a car may hold just before the drop: the door opened to get in."""
    car.car.update(
        locked=False,
        open_doors=["frontLeft"],
        open_windows=["frontLeft"],
        captured_at=(NOON - timedelta(seconds=30)).isoformat(),
    )


async def test_bluetooth_handing_over_to_carplay_is_not_leaving():
    car = Car()
    getting_in(car)
    departure = car_check(car)
    car.while_waiting = lambda: departure.car_connected("carplay")
    assert await said(departure, car, "bluetooth") is None
    assert not any(name == "get_car_state" for name, _ in car.calls)
    # The next drop is checked again.
    car.while_waiting = None
    car.now = NOON + timedelta(minutes=8)
    car.car["captured_at"] = car.now.isoformat()
    assert await said(departure, car, "carplay") is not None


async def test_carplay_up_before_bluetooth_drops_is_not_leaving():
    car = Car()
    car.car["locked"] = False
    departure = car_check(car)
    departure.car_connected("bluetooth")
    departure.car_connected("carplay")
    car.now = NOON + timedelta(seconds=5)
    assert await said(departure, car, "bluetooth") is None
    # Parked a few minutes later: CarPlay goes down, and that one is checked.
    car.now = NOON + timedelta(minutes=8)
    car.car["captured_at"] = car.now.isoformat()
    text, _ = await said(departure, car, "carplay")
    assert text.startswith("🚗 You left the Audi, but:")


async def test_a_reconnection_rearms_the_check_of_the_next_drop():
    car = Car()
    car.car["locked"] = False
    departure = car_check(car)
    car.while_waiting = lambda: departure.car_connected()
    assert await said(departure, car) is None
    car.while_waiting = None
    car.now = NOON + timedelta(minutes=4)
    car.car["captured_at"] = car.now.isoformat()
    assert await said(departure, car) is not None


async def test_a_link_never_said_down_does_not_hold_forever():
    car = Car()
    car.car["locked"] = False
    departure = car_check(car)
    departure.car_connected("bluetooth")
    car.now = NOON + timedelta(hours=13)
    car.car["captured_at"] = car.now.isoformat()
    assert await said(departure, car, "carplay") is not None


async def test_a_car_being_driven_is_left_alone():
    car = Car()
    car.car.update(locked=False, open_windows=["frontLeft"])
    car.parked = False
    assert await said(car_check(car), car) is None


async def test_a_report_from_before_the_drop_is_not_trusted():
    car = Car()
    getting_in(car)
    car.refreshed = {
        "car": "the Audi",
        "locked": True,
        "captured_at": (NOON + timedelta(minutes=1)).isoformat(),
    }
    assert await said(car_check(car), car) == ("", [])
    assert ("get_car_state", {"refresh": True}) in car.calls


async def test_a_report_from_before_the_drop_is_never_said_as_now():
    car = Car()
    getting_in(car)
    text, parked = await said(car_check(car), car)
    assert "has sent nothing" in text
    assert "Open" not in text and "Window" not in text and parked == []


async def test_a_yes_locks_the_car_through_the_usual_go():
    car = Car()
    car.car["locked"] = False
    departure = car_check(car)
    findings, name = await departure.left_car()
    conv = Conversation(id="c")
    report = departure.report(findings, "🚗", conv)
    conv.mark_shown([a["number"] for a in report.actions])
    conv.turn += 1
    await departure._tools.run("run_proposals", {}, ToolContext(conv))
    assert ("lock_car", {}) in car.calls
