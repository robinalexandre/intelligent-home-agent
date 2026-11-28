from datetime import UTC, datetime, timedelta

import pytest

from intelligent_home_agent.conversations import Conversation
from intelligent_home_agent.departure import NOTE, CarLeft, Departure, record
from intelligent_home_agent.tools.base import Tool, ToolContext, ToolError, ToolRegistry
from intelligent_home_agent.tools.proposals import build_proposal_tools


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


async def test_lights_the_user_had_turned_on_are_not_offered():
    home, conv = Home(), Conversation(id="c")
    home.lights["Living room"] = True
    home.asked_on = {"Living room"}
    report = await Departure(home.registry()).check(conv)
    assert report.text == "" and conv.proposals == []


async def test_the_other_lights_are_turned_off_one_by_one():
    home, conv = Home(), Conversation(id="c")
    home.lights = {"Living room": True, "Kitchen": True, "Hall": True}
    home.asked_on = {"Living room"}
    report = await Departure(home.registry()).check(conv)
    assert report.text.split("\n") == ["🏠 You left, but:", "💡 2 light(s) on: Kitchen, Hall."]
    assert waiting(conv) == [
        ("set_hue_lights", {"target": "Kitchen", "on": False}, 'Turn off "Kitchen"'),
        ("set_hue_lights", {"target": "Hall", "on": False}, 'Turn off "Hall"'),
    ]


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


# --- Leaving the car -----------------------------------------------------------------------

NOON = datetime(2026, 11, 16, 12, 0, tzinfo=UTC)


class Car(Home):
    def __init__(self):
        super().__init__()
        self.now = NOON
        self.car = {
            "car": "the Audi",
            "locked": True,
            "open_doors": [],
            "open_windows": [],
            "captured_at": (NOON + timedelta(minutes=1)).isoformat(),
        }
        self.refreshed = None
        self.parked = True
        self.slept = []

    def car_state(self, args):
        if args.get("refresh") and self.refreshed:
            self.car = self.refreshed
        return dict(self.car)

    def car_tools(self, pin=True):
        tools = [
            self.tool("get_car_state", self.car_state),
            self.tool("get_car_location", lambda a: {"car": "the Audi", "parked": self.parked}),
        ]
        if pin:
            tools.append(
                self.tool(
                    "lock_car",
                    lambda a: {"car": "the Audi", "result": "succeeded"},
                    needs_clean_turn=True,
                )
            )
        registry = ToolRegistry(tools)
        registry.extend(build_proposal_tools(registry))
        return registry

    async def sleep(self, seconds):
        self.slept.append(seconds)


def car_check(car, tmp_path, *, pin=True, language="en"):
    return CarLeft(
        car.car_tools(pin),
        tmp_path / "car-left.json",
        language=language,
        wait_seconds=180,
        clock=lambda: car.now,
        sleep=car.sleep,
    )


async def said(check, conv, link=""):
    findings = await check.left(link)
    return None if findings is None else check.report(conv, findings)


async def test_a_locked_and_shut_car_says_nothing_after_the_wait(tmp_path):
    car, conv = Car(), Conversation(id="c")
    report = await said(car_check(car, tmp_path), conv)
    assert report.text == "" and car.slept == [180]
    assert ("get_car_state", {"refresh": True}) not in car.calls


async def test_an_unlocked_car_is_offered_a_lock_that_waits_for_a_go(tmp_path):
    car, conv = Car(), Conversation(id="c")
    car.car["locked"] = False
    report = await said(car_check(car, tmp_path), conv)
    assert report.text == "🚗 You left the Audi, but:\n🔓 The Audi is not locked."
    assert waiting(conv) == [("lock_car", {}, "Lock the Audi")]
    assert not any(name == "lock_car" for name, _ in car.calls)
    conv.turn += 1
    conv.mark_shown([a["number"] for a in report.actions])
    await car.car_tools().run("run_proposals", {"numbers": [1]}, ToolContext(conv))
    assert ("lock_car", {}) in car.calls


async def test_open_doors_and_windows_are_said_and_no_lock_offered(tmp_path):
    car, conv = Car(), Conversation(id="c")
    car.car.update(locked=False, open_doors=["trunk"], open_windows=["frontLeft", "rearRight"])
    report = await said(car_check(car, tmp_path, language="fr"), conv)
    assert report.text.split("\n") == [
        "🚗 Tu as quitté the Audi, mais :",
        "🔓 The Audi n'est pas verrouillée.",
        "🚪 Ouvert : coffre.",
        "🪟 Fenêtre(s) ouverte(s) : avant gauche, arrière droite.",
        "Je ne peux rien y faire d'ici.",
    ]
    assert conv.proposals == []


async def test_without_the_pin_an_unlocked_car_is_only_said(tmp_path):
    car, conv = Car(), Conversation(id="c")
    car.car["locked"] = False
    report = await said(car_check(car, tmp_path, pin=False), conv)
    assert "is not locked" in report.text and conv.proposals == []


async def test_an_old_report_wakes_the_car_once(tmp_path):
    car, conv = Car(), Conversation(id="c")
    car.car["captured_at"] = (NOON - timedelta(hours=3)).isoformat()
    car.refreshed = {"car": "the Audi", "locked": True, "captured_at": NOON.isoformat()}
    report = await said(car_check(car, tmp_path), conv)
    assert ("get_car_state", {"refresh": True}) in car.calls
    assert report.text == ""


async def test_a_report_from_before_the_drop_is_never_said_as_now(tmp_path):
    car, conv = Car(), Conversation(id="c")
    car.car.update(
        locked=False, open_doors=["trunk"], captured_at=(NOON - timedelta(minutes=2)).isoformat()
    )
    report = await said(car_check(car, tmp_path), conv)
    assert report.text.split("\n")[1].startswith("📡 The Audi has sent nothing since you left it")
    assert "Open" not in report.text and conv.proposals == []


async def test_a_car_still_in_use_or_driven_is_left_alone(tmp_path):
    car = Car()
    car.car.update(locked=False, in_use=True)
    assert await car_check(car, tmp_path).left() == []
    car, other = Car(), tmp_path / "other"
    car.car["locked"] = False
    car.parked = False
    assert await car_check(car, other).left() is None


async def test_an_unreadable_car_is_said(tmp_path):
    car, conv = Car(), Conversation(id="c")
    car.fail.add("get_car_state")
    report = await said(car_check(car, tmp_path), conv)
    assert "⚠️ I couldn't read the car." in report.text


async def test_carplay_and_bluetooth_give_one_check(tmp_path):
    car = Car()
    car.car["locked"] = False
    check = car_check(car, tmp_path)
    assert await check.left("carplay")
    assert await check.left("bluetooth") is None
    car.now = NOON + timedelta(minutes=30)
    car.car["captured_at"] = car.now.isoformat()
    # Another stop, later: checked again, and the state survives a restart.
    assert await car_check(car, tmp_path).left("carplay")


async def test_switching_to_carplay_while_getting_in_stops_the_check(tmp_path):
    car = Car()
    car.car["locked"] = False
    check = car_check(car, tmp_path)
    check.connected("carplay")
    # Bluetooth drops as CarPlay takes over: the phone is still with the car.
    assert await check.left("bluetooth") is None
    assert car.calls == []


async def test_connecting_during_the_wait_stops_the_check(tmp_path):
    car = Car()
    car.car["locked"] = False
    check = car_check(car, tmp_path)

    async def back_in(seconds):
        car.slept.append(seconds)
        check.connected("bluetooth")

    check._sleep = back_in
    assert await check.left("carplay") is None
    # Leaving for good a minute later is checked: the reconnection reset the stop.
    check._sleep = car.sleep
    car.now = NOON + timedelta(minutes=1)
    check.state["links"] = {}
    assert await check.left("bluetooth")


async def test_without_the_car_nothing_is_checked(tmp_path):
    home = Home()
    check = CarLeft(home.registry(), tmp_path / "car-left.json")
    assert not check.watches_the_car
    assert await check.left() is None


def test_the_check_is_kept_in_the_history_for_the_yes():
    conv = Conversation(id="c")
    record(conv, "🏠 You left, but: ...")
    assert conv.messages == [
        {"role": "user", "content": NOTE},
        {"role": "assistant", "content": "🏠 You left, but: ..."},
    ]
