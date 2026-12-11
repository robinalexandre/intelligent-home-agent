"""Push notifications (hub_push.py, docs/hub-api.md §11): the events read from the copy of
the notes repository, the payloads with and without their text, the minute check of the
reminders, and the push routes."""

import asyncio
import json
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from lineup_agent.hub import install
from lineup_agent.hub_apns import ApnsResult, Push
from lineup_agent.hub_cache import CachedFile, Change
from lineup_agent.hub_push import (
    CATEGORIES,
    HIDDEN_THREAD,
    Event,
    Prefs,
    PushCenter,
    alert_payload,
    attention_count,
    changed_resources,
    collapse_id,
    events_between,
    handled_between,
    read_world,
    reminder_events,
    reminder_moments,
    router,
    silent_payload,
)
from lineup_agent.hub_space import SpaceSettings, space_of
from lineup_agent.hub_store import HubStore
from lineup_agent.i18n import strings
from lineup_agent.meals import MealStore, validate_estimate, validate_meal

BASE = "/hub/v1"
ZONE = ZoneInfo("Europe/Paris")
NOW = datetime(2026, 11, 26, 13, 0, tzinfo=UTC)  # 14:00 in Paris
EN = strings("en")
TOKEN_A = "aa" * 32
TOKEN_B = "bb" * 32


def note(**meta: str) -> str:
    lines = [f"{key}: {value}" for key, value in meta.items()]
    return "---\n" + "\n".join(lines) + "\n---\n\nFirst line of the details.\n"


def files(**paths: str) -> dict[str, CachedFile]:
    return {path: CachedFile(path, "sha", text) for path, text in paths.items()}


def perso(kind, item):
    return "perso"


def world(found: dict[str, CachedFile], at: datetime = NOW, space=perso):
    return read_world(found, at.astimezone(ZONE), space)


# --- Reading the copy ---------------------------------------------------------------------


def test_the_world_holds_open_and_closed_handoffs_and_the_due_reminders():
    seen = world(
        {
            **files(
                **{
                    "handoffs/a.md": note(title="Release notes", **{"from": "mac"}),
                    "handoffs/done/b.md": note(title="Old"),
                    "handoffs/watch/x.json": "{}",
                    "reminders/due.md": note(title="Call", on="2026-11-26 10:00"),
                    "reminders/later.md": note(title="Later", on="2026-11-30"),
                    "reminders/past/old.md": note(title="Old", on="2026-01-01"),
                }
            )
        }
    )
    assert seen.handoffs["a"].open and seen.handoffs["a"].author == "mac"
    assert not seen.handoffs["b"].open
    assert set(seen.reminders) == {"due", "later"}
    assert seen.reminders["due"].due and not seen.reminders["later"].due


def test_a_new_handoff_pushes_except_to_the_machine_that_wrote_it():
    before = world({})
    after = world(files(**{"handoffs/a.md": note(title="Release notes", **{"from": "mac"})}))
    [event] = events_between(before, after, EN)
    assert event.kind == "handoff.new" and event.title == "Handoff from mac"
    assert event.body == "Release notes" and event.skip_machine == "mac"
    assert event.url == "hub://handoff/a"
    phone = world(files(**{"handoffs/a.md": note(title="X", **{"from": "iphone"})}))
    assert events_between(before, phone, EN)[0].title == "Handoff from the iPhone"


@pytest.mark.parametrize(
    ("status", "kind", "title"),
    [
        ("needs-you", "handoff.needs_you", "work-laptop is waiting for your answer"),
        ("failed", "handoff.needs_you", "Failed on work-laptop"),
        ("done", "handoff.done", "Done on work-laptop"),
    ],
)
def test_a_run_note_that_changes_state_pushes(status, kind, title):
    running = note(title="Run it", run="now", status="running", run_by="work-laptop")
    before = world(files(**{"handoffs/a.md": running}))
    after = world(files(**{"handoffs/a.md": running.replace("running", status)}))
    [event] = events_between(before, after, EN)
    assert (event.kind, event.title) == (kind, title)


def pr_record(unread: list[str] = (), status: str = "open", **fields) -> str:
    seen = {"title": "feat: dials", "status": status, "votes": {}, "comments": {}, "checks": {}}
    url = "https://github.com/acme/widgets/pull/412"
    return json.dumps({"url": url, "seen": seen, "unread": list(unread), **fields})


PR = "pr-watch/widgets-412-ab12cd34.json"
REPLY = "new comment by jo on src/a.py: Fixed in 1a2b3c4."


@pytest.mark.parametrize(
    "theirs", [{"auto": "involved"}, {"auto": "approved"}, {"note": "review requested"}]
)
def test_a_comment_on_someone_elses_pr_is_pushed_as_news_not_as_a_task(theirs):
    before = world(files(**{PR: pr_record(**theirs)}))
    after = world(files(**{PR: pr_record([REPLY], **theirs)}))
    assert not after.prs["widgets-412-ab12cd34"].attention
    assert [e.kind for e in events_between(before, after, EN)] == ["pr.comment"]
    own = world(files(**{PR: pr_record([REPLY], auto="opened")}))
    assert own.prs["widgets-412-ab12cd34"].attention


def test_a_pr_the_user_ended_themselves_pushes_nothing():
    before = world(files(**{PR: pr_record()}))
    done = "pr-watch/done/widgets-412-ab12cd34.json"
    theirs = world(files(**{done: pr_record(status="merged")}))
    assert [e.kind for e in events_between(before, theirs, EN)] == ["pr.final"]
    own = world(files(**{done: pr_record(status="merged", endedByUser=True)}))
    assert events_between(before, own, EN) == []


def test_what_was_handled_is_cleared():
    waiting = note(title="Run", run="now", status="needs-you")
    before = world(
        files(**{"handoffs/a.md": waiting, "reminders/r.md": note(title="R", on="2026-11-26")})
    )
    after = world(files(**{"handoffs/done/a.md": waiting}))
    assert handled_between(before, after) == {("handoff", "a"), ("reminder", "r")}


def test_the_news_of_a_review_stays_when_the_hub_closes_it():
    before = world(files(**{"handoffs/a.md": note(title="Review", run="now", status="done")}))
    closed = {"title": "Review", "run": "now", "status": "done", "closed": "2026-11-26 14:00"}
    by_hub = world(files(**{"handoffs/done/a.md": note(**closed, auto_closed="yes")}))
    assert handled_between(before, by_hub) == set()
    by_user = world(files(**{"handoffs/done/a.md": note(**closed)}))
    assert handled_between(before, by_user) == {("handoff", "a")}


def test_the_badge_counts_what_waits_for_this_device_in_its_scope(tmp_path):
    found = files(
        **{
            "reminders/r.md": note(title="R", on="2026-11-26", group="work"),
            "handoffs/mine.md": note(title="Mine", **{"from": "mac"}),
            "handoffs/other.md": note(title="Other", **{"from": "work-laptop"}),
            "handoffs/run.md": note(title="Run", run="now", status="failed"),
        }
    )
    rules = SpaceSettings(tmp_path / "settings.json", "UTC", pro_groups=["work"])
    seen = world(found, space=rules.space)
    assert attention_count(seen, "all", "mac") == 3
    assert attention_count(seen, "all", None) == 4
    assert attention_count(seen, "pro", "mac") == 1


def test_the_silent_push_names_what_changed():
    paths = ["reminders/a.md", "handoffs/b.md", "nova/tasks/c.md", "handoffs/agents.json", "x"]
    assert changed_resources(paths, ["nova/tasks"], "reminders", "handoffs") == {
        "reminders",
        "handoffs",
        "tasks",
    }
    assert silent_payload({"tasks"}, ["n_1", "n_1"]) == {
        "aps": {"content-available": 1},
        "hub": {"changed": ["tasks"], "cleared": ["n_1"]},
    }


# --- Reminders falling due ----------------------------------------------------------------


def test_a_reminder_falls_due_at_its_times_or_at_nine():
    day = date(2026, 11, 26)
    assert reminder_moments({"on": "2026-11-26 15:30"}, day) == [("15:30", True)]
    assert reminder_moments({"on": "2026-11-26"}, day) == [("09:00", False)]
    assert reminder_moments({"on": "2026-11-25"}, day) == []
    every = {"on": "2026-11-01", "every": "day", "times": "08:00, 18:00"}
    assert reminder_moments(every, day) == [("08:00", True), ("18:00", True)]
    assert reminder_moments({**every, "done": "2026-11-26"}, day) == []
    assert reminder_moments({**every, "until": "2026-11-20"}, day) == []


def test_the_minute_check_finds_the_reminders_of_that_minute():
    cached = [CachedFile("reminders/call.md", "s", note(title="Call Jo", on="2026-11-26 15:30"))]
    start = datetime(2026, 11, 26, 14, 29, tzinfo=UTC)
    [event] = reminder_events(cached, start, start + timedelta(minutes=1), ZONE, perso)
    assert event.kind == "reminder.due" and event.title == "Call Jo"
    assert event.body == "First line of the details."
    assert event.level == "time-sensitive" and event.occurrence.startswith("2026-11-26T15:30")
    assert (
        reminder_events(
            cached, start + timedelta(minutes=1), start + timedelta(minutes=2), ZONE, perso
        )
        == []
    )


def test_a_reminder_linking_a_confidential_host_is_pro_and_its_text_stays_home():
    text = note(title="Review the release", on="2026-11-26 15:30").replace(
        "First line of the details.", "https://git.example.com/team/app/-/merge_requests/7"
    )
    cached = [CachedFile("reminders/release.md", "s", text)]

    def rule(kind, item):
        return space_of(kind, item, pro_hosts=["git.example.com"])

    start = datetime(2026, 11, 26, 14, 29, tzinfo=UTC)
    [event] = reminder_events(cached, start, start + timedelta(minutes=1), ZONE, rule)
    assert event.space == "pro"
    payload = alert_payload(event, "n_1", Prefs.of({}), None, EN)
    assert "Review the release" not in json.dumps(payload)
    assert payload["aps"]["alert"]["title"] == EN.hub_push_hidden_title


def test_an_event_whose_own_words_name_confidential_work_is_pro():
    def rule(kind, item):
        return space_of(kind, item, pro_hosts=["git.example.com"], pro_repos=["corp/billing"])

    center = SimpleNamespace(space=rule)
    run = Event("run.failed", "r1", "perso", "A run failed", "app · ci.git.example.com · main")
    assert PushCenter.checked(center, run).space == "pro"
    comment = Event("pr.comment", "p1", "perso", "app #4", "See corp/billing#12")
    assert PushCenter.checked(center, comment).space == "pro"
    plain = Event("run.failed", "r2", "perso", "A run failed", "app · deploy · main")
    assert PushCenter.checked(center, plain).space == "perso"


def test_an_event_the_rule_cannot_judge_is_sent_as_pro():
    def broken(kind, item):
        raise ValueError("unreadable")

    event = Event("chat.reply", "m1", "perso", "Nova", "Something")
    assert PushCenter.checked(SimpleNamespace(space=broken), event).space == "pro"


# --- Payloads -----------------------------------------------------------------------------

EVENT = Event(
    kind="handoff.new",
    item_id="a",
    space="perso",
    title="Handoff from mac",
    body="Release notes",
    thread="handoffs",
    url="hub://handoff/a",
)


def test_a_direct_push_carries_its_text_and_its_item():
    payload = alert_payload(EVENT, "n_1", Prefs.of({}), 2, EN)
    assert payload["aps"]["alert"] == {"title": "Handoff from mac", "body": "Release notes"}
    assert payload["aps"]["badge"] == 2 and payload["aps"]["sound"] == "default"
    assert payload["hub"] == {
        "n": "n_1",
        "kind": "handoff.new",
        "space": "perso",
        "id": "a",
        "url": "hub://handoff/a",
    }


def test_a_relayed_push_carries_a_generic_text_and_the_reference_only():
    payload = alert_payload(EVENT, "n_1", Prefs.of({}), None, EN, relayed=True)
    assert payload == {
        "aps": {
            "alert": {"title": "Lineup", "body": "Something new for you"},
            "mutable-content": 1,
            "category": "handoff.new",
            "sound": "default",
        },
        "ref": "n_1",
    }
    hidden = alert_payload(EVENT, "n_1", Prefs.of({"hide_titles": True}), None, EN)
    assert hidden["aps"]["thread-id"] == HIDDEN_THREAD and "category" not in hidden["aps"]


def test_a_pro_item_never_carries_its_text_and_is_fetched_only_when_allowed():
    work = Event(**{**EVENT.__dict__, "space": "pro"})
    hidden = alert_payload(work, "n_1", Prefs.of({}), None, EN)
    assert hidden["hub"] == {"n": "n_1"} and "mutable-content" not in hidden["aps"]
    shown = alert_payload(work, "n_1", Prefs.of({"hide_work_titles": False}), None, EN)
    assert shown["aps"]["mutable-content"] == 1 and shown["hub"] == {"n": "n_1"}
    quiet = alert_payload(EVENT, "n_1", Prefs.of({"hide_titles": True}), None, EN, relayed=True)
    assert "mutable-content" not in quiet["aps"]


def test_a_long_item_id_is_hashed_in_its_collapse_id():
    assert collapse_id("handoff", "a") == "handoff:a"
    assert len(collapse_id("handoff", "x" * 100).encode()) <= 64


def test_the_preferences_take_their_defaults():
    prefs = Prefs.of({"categories": {"reminder_due": False, "unknown": True}, "badge": "x"})
    assert prefs.categories == {**CATEGORIES, "reminder_due": False}
    assert prefs.badge == "all" and prefs.hide_titles is False and prefs.hide_work_titles is True


# --- The push center ----------------------------------------------------------------------


class FakeTransport:
    def __init__(self, topic: str | None = "com.example.lineup") -> None:
        self.topic = topic
        self.sent: list[Push] = []
        self.answer = ApnsResult(200)
        self.closed = False

    async def send(self, push: Push) -> ApnsResult:
        self.sent.append(push)
        return self.answer

    async def aclose(self) -> None:
        self.closed = True


class FakeCache:
    reminders, handoffs, ready = "reminders", "handoffs", True

    def __init__(self, found: dict[str, CachedFile]) -> None:
        self.files = found
        self.listeners = []

    def subscribe(self, listener):
        self.listeners.append(listener)

    def folder(self, folder: str, recursive: bool = False):
        prefix = f"{folder}/" if folder else ""
        return [
            c
            for p, c in sorted(self.files.items())
            if p.startswith(prefix) and (recursive or "/" not in p[len(prefix) :])
        ]

    def task_folders(self):
        return {}


@pytest.fixture
def store(tmp_path):
    hub = HubStore(tmp_path / "hub.sqlite", now=lambda: NOW)
    yield hub
    hub.close()


def register(store: HubStore, token: str, machine: str | None = None, **prefs) -> str:
    code = store.mint_code("app", None, "agent").code
    device, _ = store.pair(code, None, "ios", machine, None, "iPhone")
    store.set_push(device.id, token, "production", prefs)
    return device.id


def test_a_new_handoff_is_sent_to_the_devices_that_want_it(store):
    async def run():
        cache = FakeCache({})
        transport = FakeTransport()
        center = PushCenter(store, transport, "Europe/Paris", cache=cache, clock=lambda: NOW)
        register(store, TOKEN_A)
        register(store, TOKEN_B, machine="mac")
        new = CachedFile("handoffs/a.md", "s", note(title="Release notes", **{"from": "mac"}))
        cache.files[new.path] = new
        await center.on_changes([Change(new.path, None, new)], "poll")
        await center.flush()
        return transport

    transport = asyncio.run(run())
    alerts = [p for p in transport.sent if p.push_type == "alert" and "alert" in p.payload["aps"]]
    assert [p.token for p in alerts] == [TOKEN_A]
    assert alerts[0].payload["aps"]["alert"]["title"] == "Handoff from mac"
    silent = [p for p in transport.sent if p.push_type == "background"]
    assert {p.token for p in silent} == {TOKEN_A, TOKEN_B}
    assert silent[0].payload["hub"]["changed"] == ["handoffs"]


def test_the_first_read_is_a_baseline_not_news(store):
    async def run():
        cache = FakeCache({})
        cache.ready = False
        transport = FakeTransport()
        center = PushCenter(store, transport, "UTC", cache=cache, clock=lambda: NOW)
        register(store, TOKEN_A)
        new = CachedFile("handoffs/a.md", "s", note(title="Old news"))
        cache.files[new.path] = new
        await center.on_changes([Change(new.path, None, new)], "startup")
        await center.flush()
        return transport

    assert asyncio.run(run()).sent == []


def test_a_reminder_is_sent_once_at_its_minute_and_a_dead_token_is_forgotten(store):
    async def run():
        cache = FakeCache(
            {
                "reminders/call.md": CachedFile(
                    "reminders/call.md", "s", note(title="Call", on="2026-11-26 15:30")
                )
            }
        )
        transport = FakeTransport()
        clock = {"now": datetime(2026, 11, 26, 14, 29, 30, tzinfo=UTC)}
        center = PushCenter(
            store, transport, "Europe/Paris", cache=cache, clock=lambda: clock["now"]
        )
        register(store, TOKEN_A)
        center._reminders_checked = clock["now"]
        clock["now"] += timedelta(minutes=1)
        center.check_minute()
        center.check_minute()
        transport.answer = ApnsResult(410, "Unregistered")
        await center.flush()
        return transport

    transport = asyncio.run(run())
    assert [p.payload["aps"]["alert"]["title"] for p in transport.sent] == ["Call"]
    assert store.push_targets() == []
    assert store.state("push.reminders_checked") is not None


def test_without_a_transport_nothing_is_computed_or_sent(store):
    center = PushCenter(store, None, "UTC", cache=FakeCache({}))
    assert not center.enabled
    assert center.notify(EVENT) is None


# --- The meals ----------------------------------------------------------------------------

DAY = "2026-11-26"


def meal_store(tmp_path, figures: dict[str, float], release: asyncio.Event) -> MealStore:
    async def estimator(meal, photo):
        await release.wait()
        return validate_estimate(figures)

    return MealStore(tmp_path / "meals", estimator=estimator)


def a_meal(store: MealStore, time: str) -> dict:
    return store.add(validate_meal({"date": DAY, "time": time, "moment": "lunch", "text": "rice"}))


async def until_settled(meals: MealStore) -> None:
    while meals._tasks:
        await asyncio.gather(*meals._tasks, return_exceptions=True)
    # The store's news reaches the push center through call_soon_threadsafe.
    for _ in range(3):
        await asyncio.sleep(0)


def alerts(transport: FakeTransport) -> list[Push]:
    return [p for p in transport.sent if p.push_type == "alert" and "alert" in p.payload["aps"]]


async def test_a_days_meals_are_announced_once_its_last_estimate_lands(store, tmp_path):
    register(store, TOKEN_A, categories={"meal_estimated": True})
    transport = FakeTransport()
    center = PushCenter(store, transport, "UTC", clock=lambda: NOW)
    release = asyncio.Event()
    meals = meal_store(tmp_path, {"protein_g": 40.4, "kcal": 600}, release)
    center.watch_meals(meals)
    lunch, dinner = a_meal(meals, "12:30"), a_meal(meals, "19:30")
    meals.estimate_soon(lunch["id"])
    meals.estimate_soon(dinner["id"])
    release.set()
    await until_settled(meals)
    await center.flush()

    (alert,) = alerts(transport)
    assert alert.payload["aps"]["alert"] == {
        "title": "Meals estimated",
        "body": "2 estimated · 81 g protein",
    }
    assert alert.payload["aps"]["interruption-level"] == "passive"
    assert "sound" not in alert.payload["aps"]
    assert alert.payload["hub"]["url"] == f"hub://meals/{DAY}"
    assert alert.payload["hub"]["kind"] == "meal.estimated"
    silent = [p for p in transport.sent if p.push_type == "background"]
    assert silent and silent[0].payload["hub"]["changed"] == ["meals"]


async def test_with_an_adviser_the_announce_waits_for_the_days_verdict(store, tmp_path):
    register(store, TOKEN_A, categories={"meal_estimated": True})
    transport = FakeTransport()
    center = PushCenter(store, transport, "UTC", clock=lambda: NOW)
    release = asyncio.Event()
    meals = meal_store(tmp_path, {"protein_g": 40, "kcal": 600}, release)
    center.watch_meals(meals)
    lunch = a_meal(meals, "12:30")
    meals.estimate(lunch["id"], validate_estimate({"protein_g": 40, "kcal": 600}))
    meals.adviser = object()  # The store would ask it; the test tells the advice itself.

    center.on_meal_estimated(meals.get(lunch["id"]))
    await center.flush()
    assert alerts(transport) == []
    transport.sent.clear()

    center.on_meal_advised(DAY, {"headline": "Short on greens"}, True)
    await center.flush()
    assert alerts(transport)[0].payload["aps"]["alert"]["body"] == (
        "1 estimated · 40 g protein · Short on greens"
    )
    transport.sent.clear()
    center.on_meal_advised(DAY, None, True)
    await center.flush()
    assert alerts(transport)[0].payload["aps"]["alert"]["body"] == "1 estimated · 40 g protein"
    transport.sent.clear()
    # Advice made after a change of the day only refreshes the apps.
    center.on_meal_advised(DAY, {"headline": "Balanced"}, False)
    await center.flush()
    assert [p.push_type for p in transport.sent] == ["background"]


async def test_meal_pushes_are_off_unless_the_device_asks(store, tmp_path):
    assert CATEGORIES["meal_estimated"] is False
    register(store, TOKEN_A)
    transport = FakeTransport()
    center = PushCenter(store, transport, "UTC", clock=lambda: NOW)
    meals = MealStore(tmp_path / "meals")
    center.watch_meals(meals)
    lunch = a_meal(meals, "12:30")
    meals.estimate(lunch["id"], validate_estimate({"protein_g": 40, "kcal": 600}))
    center.on_meal_estimated(meals.get(lunch["id"]))
    center.on_meal_estimated({"id": "x"})
    await center.flush()
    assert alerts(transport) == []
    assert [p.payload["hub"]["changed"] for p in transport.sent if p.push_type == "background"] == [
        ["meals"]
    ]


async def test_a_meal_push_follows_the_rules_of_every_push(store, tmp_path):
    """Relayed: the generic text; meals made Pro: the text withheld."""
    register(store, TOKEN_A, categories={"meal_estimated": True})
    meals = MealStore(tmp_path / "meals")
    lunch = a_meal(meals, "12:30")
    meals.estimate(lunch["id"], validate_estimate({"protein_g": 40, "kcal": 600}))

    relay = FakeTransport()
    relayed = PushCenter(store, relay, "UTC", relayed=True, clock=lambda: NOW)
    relayed.meals = meals
    relayed.on_meal_estimated(meals.get(lunch["id"]))
    await relayed.flush()
    (alert,) = alerts(relay)
    assert alert.payload["aps"]["alert"] == {"title": "Lineup", "body": "Something new for you"}
    assert "hub" not in alert.payload and "protein" not in str(alert.payload)

    direct = FakeTransport()
    work = PushCenter(store, direct, "UTC", space=lambda kind, item: "pro", clock=lambda: NOW)
    work.meals = meals
    work.on_meal_estimated(meals.get(lunch["id"]))
    await work.flush()
    (alert,) = alerts(direct)
    assert alert.payload["hub"] == {"n": alert.payload["hub"]["n"]}
    assert "protein" not in str(alert.payload)


async def test_without_a_transport_the_meals_push_nothing(store, tmp_path):
    center = PushCenter(store, None, "UTC")
    meals = MealStore(tmp_path / "meals")
    center.watch_meals(meals)
    lunch = a_meal(meals, "12:30")
    meals.estimate(lunch["id"], validate_estimate({"protein_g": 40, "kcal": 600}))
    center.on_meal_estimated(meals.get(lunch["id"]))
    assert center._queue.empty() and not center._changed


# --- Routes -------------------------------------------------------------------------------


@pytest.fixture
def app(store):
    app = FastAPI()
    install(app)
    app.include_router(router)
    app.state.hub = store
    app.state.hub_push = PushCenter(store, FakeTransport(), "UTC")
    return app


def device_token(store: HubStore, kind: str = "app") -> dict[str, str]:
    code = store.mint_code(kind, None, "agent").code
    _, token = store.pair(code, None, "ios", None, None, "iPhone")
    return {"Authorization": f"Bearer {token}"}


def test_a_device_registers_and_unregisters_for_pushes(app, store):
    client, auth = TestClient(app), device_token(store)
    body = {"apns_token": TOKEN_A.upper(), "environment": "sandbox", "hide_work_titles": False}
    answer = client.put(f"{BASE}/devices/me/push", json=body, headers=auth)
    assert answer.status_code == 200
    assert answer.json()["device"]["push"] == {"registered": True, "environment": "sandbox"}
    [target] = store.push_targets()
    assert target.token == TOKEN_A and target.prefs["hide_work_titles"] is False
    assert target.prefs["badge"] == "all" and target.prefs["bundle_id"] == "com.example.lineup"
    assert client.delete(f"{BASE}/devices/me/push", headers=auth).status_code == 204
    assert store.push_targets() == []


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"apns_token": "nothex", "environment": "sandbox"}, "apns_token"),
        ({"apns_token": TOKEN_A, "environment": "staging"}, "environment"),
        ({"apns_token": TOKEN_A, "environment": "sandbox", "bundle_id": "com.other"}, "bundle_id"),
        (
            {"apns_token": TOKEN_A, "environment": "sandbox", "hide_work_titles": "yes"},
            "hide_work_titles",
        ),
        ({"apns_token": TOKEN_A, "environment": "sandbox", "badge": "some"}, "badge"),
        (
            {"apns_token": TOKEN_A, "environment": "sandbox", "categories": {"reminder_due": 1}},
            "categories",
        ),
    ],
)
def test_a_registration_the_server_cannot_use_is_refused(app, store, body, field):
    answer = TestClient(app).put(f"{BASE}/devices/me/push", json=body, headers=device_token(store))
    assert answer.status_code == 422 and answer.json()["field"] == field


def test_the_app_fetches_a_notifications_text_for_a_week(app, store):
    client, auth = TestClient(app), device_token(store)
    kept = store.add_notification("handoff.new", "a", "pro", "Handoff from mac", "", "Release")
    answer = client.get(f"{BASE}/notifications/{kept.id}", headers=auth)
    assert answer.json() == {
        "title": "Handoff from mac",
        "subtitle": "",
        "body": "Release",
        "kind": "handoff.new",
        "id": "a",
        "space": "pro",
    }
    assert client.get(f"{BASE}/notifications/n_{'0' * 24}", headers=auth).status_code == 404
    assert client.get(f"{BASE}/notifications/../x", headers=auth).status_code == 404


def test_the_push_routes_answer_503_when_pushes_are_off(app, store):
    app.state.hub_push = PushCenter(store, None, "UTC")
    client, auth = TestClient(app), device_token(store)
    answer = client.put(f"{BASE}/devices/me/push", json={}, headers=auth)
    assert answer.status_code == 503 and answer.json()["code"] == "disabled"
