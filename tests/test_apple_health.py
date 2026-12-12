"""What the Lineup app sends from Apple Health (docs/apple-health.md): the store, the hub's
routes, the merge with Withings and the tools, goals and meal advice that read it."""

import asyncio
import logging
import stat
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from lineup_agent import apple_health, main
from lineup_agent.apple_health import (
    AppleHealthWorkouts,
    HealthError,
    HealthStore,
    merge_days,
    merge_nights,
    merge_weigh_ins,
    validate_batch,
)
from lineup_agent.config import get_settings
from lineup_agent.goals import GoalSources, progress
from lineup_agent.meals import advice_prompt
from lineup_agent.tools.withings import WeighIn, build_withings_tools
from lineup_agent.tools.withings_health import build_withings_health_tools
from lineup_agent.tools.workouts import Workout, build_workout_tools, merge
from tests.test_hub_guides import AGENT_TOKEN, BASE, _pair, assert_error

TZ = "Europe/Paris"
ZONE = ZoneInfo(TZ)


def z(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def local(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=ZONE)


def today() -> date:
    return datetime.now(ZONE).date()


def hourly(kind: str, day: date, hour: int, value: float) -> dict:
    start = local(day, hour)
    return {
        "id": f"hour:{kind}:{int(start.timestamp())}",
        "type": kind,
        "start": z(start),
        "end": z(start + timedelta(hours=1)),
        "value": value,
    }


def stage(sample_id: str, stage_name: str, start: datetime, end: datetime) -> dict:
    return {
        "id": sample_id,
        "type": "sleep",
        "stage": stage_name,
        "start": z(start),
        "end": z(end),
    }


def kept(store: HealthStore, samples: list[dict]) -> None:
    store.upsert(validate_batch({"samples": samples}))


@pytest.fixture
def store(tmp_path):
    held = HealthStore(tmp_path / "apple-health.sqlite")
    yield held
    held.close()


# --- Validation and the store -----------------------------------------------------------------


def test_a_sample_is_checked_with_the_field_it_names():
    good = hourly("steps", today(), 9, 800)
    assert validate_batch({"samples": [good]})[0]["value"] == 800
    for bad, field in (
        ({**good, "id": "has space"}, "samples[0].id"),
        ({**good, "type": "blood_type"}, "samples[0].type"),
        ({**good, "value": -1}, "samples[0].value"),
        ({**good, "value": True}, "samples[0].value"),
        ({**good, "value": None}, "samples[0].value"),
        ({**good, "start": "2026-12-12T08:00:00"}, "samples[0].start"),
        ({**good, "end": good["start"].replace("T", "T0")}, "samples[0].end"),
        ({**good, "end": z(datetime(2001, 1, 1, tzinfo=UTC))}, "samples[0].end"),
        ({**good, "start": z(datetime(1990, 1, 1, tzinfo=UTC))}, "samples[0].start"),
        (
            {"id": "s", "type": "sleep", "start": good["start"], "end": good["end"]},
            "samples[0].stage",
        ),
        ({**good, "type": "workout", "sport": "Run!"}, "samples[0].sport"),
        ({**good, "type": "weight", "value": 5}, "samples[0].value"),
    ):
        with pytest.raises(HealthError) as caught:
            validate_batch({"samples": [bad]})
        assert caught.value.field == field, bad
    for body in ({}, {"samples": []}, {"samples": "x"}, {"samples": [good] * 501}):
        with pytest.raises(HealthError) as caught:
            validate_batch(body)
        assert caught.value.field == "samples"


def test_sending_a_sample_again_overwrites_it_and_counts_once(store):
    sample = hourly("steps", today(), 9, 800)
    kept(store, [sample])
    kept(store, [sample, {**sample, "value": 900}])
    assert store.status()["steps"]["samples"] == 1
    assert store.days(today(), today(), ZONE)[today().isoformat()]["steps"] == 900


def test_deleted_samples_and_a_forgotten_type_are_gone(store):
    kept(store, [hourly("steps", today(), 9, 800), hourly("active_energy", today(), 9, 50)])
    assert store.delete(["hour:nothing", hourly("steps", today(), 9, 1)["id"]]) == 1
    assert "steps" not in store.status()
    kept(store, [hourly("steps", today(), 9, 800)])
    assert store.clear(["active_energy"]) == 1
    assert set(store.status()) == {"steps"}
    store.clear()
    assert store.status() == {}


def test_the_file_is_private(tmp_path):
    held = HealthStore(tmp_path / "h.sqlite")
    assert stat.S_IMODE((tmp_path / "h.sqlite").stat().st_mode) == 0o600
    held.close()


# --- Reading it the way Withings gives it -----------------------------------------------------


def test_days_add_the_hours_of_a_local_day(store):
    day = today()
    kept(
        store,
        [
            hourly("steps", day, 8, 1000),
            hourly("steps", day, 23, 500),
            hourly("steps", day - timedelta(days=1), 12, 4000),
            hourly("active_energy", day, 8, 120.4),
        ],
    )
    found = store.days(day - timedelta(days=1), day, ZONE)
    assert found[day.isoformat()] == {
        "date": day.isoformat(),
        "steps": 1500,
        "active_calories_kcal": 120,
    }
    assert found[(day - timedelta(days=1)).isoformat()]["steps"] == 4000


def test_a_night_is_built_from_the_stages_without_counting_two_devices_twice(store):
    wake = today()
    bed = local(wake - timedelta(days=1), 23, 30)
    kept(
        store,
        [
            stage("a", "in_bed", bed, bed + timedelta(hours=8)),
            stage("b", "core", bed + timedelta(minutes=20), bed + timedelta(hours=3)),
            # The same stretch from a second device.
            stage("c", "core", bed + timedelta(minutes=20), bed + timedelta(hours=3)),
            stage("d", "deep", bed + timedelta(hours=3), bed + timedelta(hours=4)),
            stage("e", "rem", bed + timedelta(hours=4), bed + timedelta(hours=5)),
            stage("f", "awake", bed + timedelta(hours=5), bed + timedelta(hours=5, minutes=10)),
            stage(
                "g",
                "core",
                bed + timedelta(hours=5, minutes=10),
                bed + timedelta(hours=7, minutes=40),
            ),
        ],
    )
    [night] = store.nights(wake, wake, ZONE)
    assert night["date"] == wake.isoformat()
    assert night["bedtime"] == "23:30" and night["wake_time"] == "07:30"
    assert night["asleep_minutes"] == 160 + 60 + 60 + 150
    assert night["deep_minutes"] == 60 and night["rem_minutes"] == 60
    assert night["light_minutes"] == 310 and night["awake_minutes"] == 10


def test_a_nap_does_not_replace_the_night_and_in_bed_alone_is_no_sleep(store):
    wake = today()
    bed = local(wake - timedelta(days=1), 23, 0)
    nap = local(wake, 14, 0)
    kept(
        store,
        [
            stage("n1", "asleep", bed, bed + timedelta(hours=8)),
            stage("n2", "asleep", nap, nap + timedelta(minutes=20)),
            stage(
                "only",
                "in_bed",
                local(wake - timedelta(days=3), 22),
                local(wake - timedelta(days=3), 23),
            ),
        ],
    )
    [night] = store.nights(wake - timedelta(days=3), wake, ZONE)
    assert night["asleep_minutes"] == 480


def test_vitals_weights_and_workouts(store):
    now = datetime.now(UTC)
    start = now - timedelta(hours=2)
    kept(
        store,
        [
            {
                "id": "w1",
                "type": "workout",
                "sport": "run",
                "start": z(start),
                "end": z(start + timedelta(minutes=40)),
                "calories_kcal": 410,
                "distance_km": 6.5,
                "heart_rate_avg_bpm": 151,
            },
            {
                "id": "r1",
                "type": "resting_heart_rate",
                "start": z(start),
                "end": z(start),
                "value": 52,
            },
            {"id": "v1", "type": "hrv", "start": z(start), "end": z(start), "value": 61.2},
            {"id": "m1", "type": "weight", "start": z(start), "end": z(start), "value": 71.234},
        ],
    )
    [run] = store.workouts(now - timedelta(days=1), now)
    assert (run.source, run.sport, run.duration_s, run.calories_kcal) == (
        "apple_health",
        "run",
        2400,
        410,
    )
    assert run.distance_km == 6.5 and run.heart_rate_avg_bpm == 151
    names = [next(iter(v.values)) for v in store.vitals(now - timedelta(days=1), now)]
    assert sorted(names) == ["hrv_ms", "resting_heart_rate_bpm"]
    [weight] = store.weigh_ins(now - timedelta(days=1), now)
    assert weight.values == {"weight_kg": 71.23}


# --- Merging with Withings --------------------------------------------------------------------


def test_the_same_walk_counted_by_both_is_not_added_up():
    withings = {"2026-12-10": {"date": "2026-12-10", "steps": 9000, "floors": 4}}
    apple = {
        "2026-12-10": {"date": "2026-12-10", "steps": 9400, "active_calories_kcal": 300},
        "2026-12-11": {"date": "2026-12-11", "steps": 100},
    }
    merged = merge_days(withings, apple)
    assert merged["2026-12-10"] == {
        "date": "2026-12-10",
        "steps": 9400,
        "floors": 4,
        "active_calories_kcal": 300,
    }
    assert merged["2026-12-11"]["steps"] == 100
    assert (
        merge_days({"2026-12-10": {"date": "x", "steps": 9000}}, {"2026-12-10": {"steps": 10}})[
            "2026-12-10"
        ]["steps"]
        == 9000
    )


def test_a_withings_night_wins_over_apples_for_the_same_day():
    withings = [{"date": "2026-12-10", "asleep_minutes": 400}]
    apple = [
        {"date": "2026-12-10", "asleep_minutes": 420},
        {"date": "2026-12-11", "asleep_minutes": 390},
    ]
    merged = merge_nights(withings, apple)
    assert [(n["date"], n["asleep_minutes"]) for n in merged] == [
        ("2026-12-10", 400),
        ("2026-12-11", 390),
    ]


def test_a_weight_health_mate_wrote_to_apple_health_is_the_same_weigh_in():
    at = datetime(2026, 12, 10, 7, 0, tzinfo=UTC)
    scale = [WeighIn(at, {"weight_kg": 70.0, "fat_percent": 18.0})]
    apple = [
        WeighIn(at + timedelta(minutes=2), {"weight_kg": 70.1}),
        WeighIn(at + timedelta(hours=5), {"weight_kg": 70.4}),
        WeighIn(at + timedelta(minutes=2), {"weight_kg": 75.0}),
    ]
    merged = merge_weigh_ins(scale, apple)
    assert [w.values["weight_kg"] for w in merged] == [70.0, 75.0, 70.4]
    assert merged[0].values["fat_percent"] == 18.0


def test_a_workout_both_hold_is_one_session():
    start = datetime(2026, 12, 10, 8, 0, tzinfo=UTC)
    withings = [Workout("withings", "run", start, 2400, calories_kcal=400)]
    apple = [
        Workout("apple_health", "walk", start + timedelta(minutes=1), 2300, heart_rate_avg_bpm=150),
        Workout("apple_health", "yoga", start + timedelta(hours=5), 1800),
    ]
    merged = merge(withings, apple)
    assert [(w.source, w.sport) for w in merged] == [
        ("withings+apple_health", "run"),
        ("apple_health", "yoga"),
    ]
    assert merged[0].heart_rate_avg_bpm == 150 and merged[0].calories_kcal == 400


# --- The tools --------------------------------------------------------------------------------


class FakeWithings:
    def __init__(self, days=(), weigh_ins=()):
        self._days = list(days)
        self._weigh_ins = list(weigh_ins)

    async def activity(self, first, last):
        return self._days

    async def intraday(self, since, until):
        return {}

    async def weigh_ins(self, since, until):
        return self._weigh_ins

    async def sleep(self, first, last):
        return []

    async def measures(self, names, since, until):
        return []

    async def ecgs(self, since, until):
        return []


async def test_activity_from_apple_health_alone_and_merged(store, ctx):
    day = today()
    kept(store, [hourly("steps", day - timedelta(days=1), 9, 7000), hourly("steps", day, 9, 1200)])
    alone = {t.name: t for t in build_withings_health_tools(None, TZ, store)}
    assert set(alone) == {"get_daily_activity", "get_sleep", "get_health_measures"}
    result = await alone["get_daily_activity"].handler({"days": 3}, ctx)
    assert ctx.account_read
    assert result["today"]["steps"] == 1200
    assert [row["steps"] for row in result["by_day"]] == [7000]
    assert "Apple Health" in result["description"] if "description" in result else True
    assert "Apple Health" in alone["get_daily_activity"].description

    both = {
        t.name: t
        for t in build_withings_health_tools(
            FakeWithings([{"date": (day - timedelta(days=1)).isoformat(), "steps": 8000}]),
            TZ,
            store,
        )
    }
    merged = await both["get_daily_activity"].handler({"days": 3}, ctx)
    assert [row["steps"] for row in merged["by_day"]] == [8000]
    assert "Withings and Apple Health" in both["get_daily_activity"].description


async def test_sleep_and_vitals_from_apple_health(store, ctx):
    wake = today()
    bed = local(wake - timedelta(days=1), 23)
    now = datetime.now(UTC)
    kept(
        store,
        [
            stage("s1", "core", bed, bed + timedelta(hours=7)),
            {"id": "r1", "type": "resting_heart_rate", "start": z(now), "end": z(now), "value": 54},
            {"id": "h1", "type": "heart_rate", "start": z(now), "end": z(now), "value": 71},
        ],
    )
    tools = {t.name: t for t in build_withings_health_tools(None, TZ, store)}
    sleep = await tools["get_sleep"].handler({}, ctx)
    assert sleep["last_night"]["asleep_minutes"] == 420
    measures = await tools["get_health_measures"].handler({}, ctx)
    assert measures["measures"]["resting_heart_rate_bpm"]["latest"] == 54
    assert measures["measures"]["heart_rate_avg_bpm"]["avg_7_days"] == 71
    empty = {
        t.name: t
        for t in build_withings_health_tools(None, TZ, HealthStore(store.path.parent / "x.db"))
    }
    assert (await empty["get_sleep"].handler({}, ctx))["nights"] == 0


async def test_no_source_no_tool(store):
    assert build_withings_health_tools(None, TZ, None) == []
    assert build_withings_tools(None, TZ, None, None) == []
    assert [t.name for t in build_withings_tools(None, TZ, None, store)] == [
        "get_body_measurements"
    ]


async def test_body_measurements_give_a_shared_weigh_in_once(store, ctx):
    at = datetime.now(UTC) - timedelta(hours=3)
    kept(
        store,
        [{"id": "m1", "type": "weight", "start": z(at), "end": z(at), "value": 70.1}],
    )
    scale = FakeWithings(weigh_ins=[WeighIn(at, {"weight_kg": 70.0})])
    tools = {t.name: t for t in build_withings_tools(scale, TZ, None, store)}
    result = await tools["get_body_measurements"].handler({"days": 7}, ctx)
    assert len(result["weigh_ins"]) == 1
    only = {t.name: t for t in build_withings_tools(None, TZ, None, store)}
    result = await only["get_body_measurements"].handler({"days": 7}, ctx)
    assert result["latest"]["weight_kg"] == 70.1


async def test_workouts_read_apple_health_as_a_source(store, ctx):
    start = datetime.now(UTC) - timedelta(hours=3)
    kept(
        store,
        [
            {
                "id": "w1",
                "type": "workout",
                "sport": "run",
                "start": z(start),
                "end": z(start + timedelta(minutes=30)),
            }
        ],
    )
    tools = build_workout_tools(TZ, [AppleHealthWorkouts(store)])
    result = await tools[0].handler({}, ctx)
    assert result["sessions_count"] == 1 and result["by_sport"]["run"]["minutes"] == 30
    assert "Apple Health" in tools[0].description


# --- Goals and the meals' advice --------------------------------------------------------------


def test_goals_measure_steps_and_weight_against_apple_health(store):
    day = today()
    first = day - timedelta(days=day.weekday())
    kept(store, [hourly("steps", first, 10, 9000)])
    now = datetime.now(UTC)
    kept(store, [{"id": "m", "type": "weight", "start": z(now), "end": z(now), "value": 72.5}])
    sources = GoalSources(TZ, [], None, lambda: None, store)
    assert sources.available()["steps"] and sources.available()["weight_kg"]
    steps = {"id": "g0123456789ab", "metric": "steps", "period": "week", "target": 10000}
    found = asyncio.run(progress(steps, sources))
    assert found["value"] == 9000
    weight = {
        "id": "g0123456789ac",
        "metric": "weight_kg",
        "period": None,
        "target": 70,
        "start": 75,
    }
    assert asyncio.run(progress(weight, sources))["value"] == 72.5


def test_the_days_advice_is_told_what_the_day_held(store):
    day = today()
    kept(
        store,
        [
            hourly("steps", day, 9, 8200),
            hourly("active_energy", day, 9, 410),
            {
                "id": "w",
                "type": "workout",
                "sport": "run",
                "start": z(local(day, 7)),
                "end": z(local(day, 7, 40)),
            },
        ],
    )
    line = store.day_line(day.isoformat(), ZONE)
    assert line == "8200 steps, 410 kcal of active energy, workouts: run 40 min"
    meals = {"meals": [], "totals": {"estimated": 0, "meals": 0}}
    prompt = advice_prompt(meals, {"kcal": (1, 2)}, None, [], activity=line)
    assert "8200 steps" in prompt
    assert "What they did that day" not in advice_prompt(meals, {"kcal": (1, 2)}, None, [])
    assert store.day_line("2020-01-01", ZONE) == ""


# --- The hub ----------------------------------------------------------------------------------


@pytest.fixture
def env(monkeypatch, tmp_path):
    for name in ("GITHUB_TOKEN", "ANTHROPIC_API_KEY", "NTFY_URL", "HA_TOKEN", "NOTES_REPO"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AGENT_API_TOKEN", AGENT_TOKEN)
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("HUB_ENABLED", "true")
    monkeypatch.setenv("HUB_DIR", str(tmp_path / "hub"))
    monkeypatch.setenv("APPLE_HEALTH_ENABLED", "true")
    monkeypatch.setenv("TIMEZONE", TZ)
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


@pytest.fixture
def app(env):
    with TestClient(main.app) as client:
        client.headers["Authorization"] = f"Bearer {_pair(client)}"
        yield client


def test_samples_go_through_the_hub_and_a_retry_changes_nothing(app, caplog):
    caplog.set_level(logging.DEBUG)
    sample = hourly("steps", today(), 9, 8123)
    body = {"samples": [sample, {**hourly("weight", today(), 7, 71.333), "type": "weight"}]}
    for _ in range(2):
        answer = app.post(f"{BASE}/health/samples", json=body)
        assert answer.status_code == 200, answer.text
        assert answer.json() == {"stored": 2}
    status = app.get(f"{BASE}/health").json()
    assert status["held"]["steps"]["samples"] == 1
    assert status["held"]["steps"]["latest_end"].endswith("Z")
    assert set(status["types"]) == set(apple_health.TYPES) and status["max_batch"] == 500
    assert "8123" not in caplog.text and "71.333" not in caplog.text
    assert app.post(f"{BASE}/health/deleted", json={"ids": [sample["id"], "unknown"]}).json() == {
        "deleted": 1
    }
    assert app.delete(f"{BASE}/health?types=weight").status_code == 204
    assert app.get(f"{BASE}/health").json()["held"] == {}


def test_a_wrong_sample_names_its_field(app):
    sample = hourly("steps", today(), 9, 800)
    assert_error(
        app.post(f"{BASE}/health/samples", json={"samples": [sample, {**sample, "value": -3}]}),
        422,
        "invalid",
        "samples[1].value",
    )
    assert_error(app.post(f"{BASE}/health/samples", json={}), 422, "invalid", "samples")
    assert_error(app.post(f"{BASE}/health/deleted", json={"ids": []}), 422, "invalid", "ids")
    assert_error(app.delete(f"{BASE}/health?types=blood"), 422, "invalid", "types")


def test_the_routes_need_a_paired_app(env):
    with TestClient(main.app) as client:
        for method, path in (
            ("get", "/health"),
            ("post", "/health/samples"),
            ("delete", "/health"),
        ):
            assert getattr(client, method)(f"{BASE}{path}").status_code == 401


def test_the_feature_is_listed_when_on_and_the_routes_answer_404_when_off(app, env, monkeypatch):
    assert "apple_health" in app.get(f"{BASE}/about").json()["features"]
    monkeypatch.setenv("APPLE_HEALTH_ENABLED", "false")
    get_settings.cache_clear()
    with TestClient(main.app) as client:
        client.headers["Authorization"] = f"Bearer {_pair(client)}"
        assert "apple_health" not in client.get(f"{BASE}/about").json()["features"]
        assert_error(client.get(f"{BASE}/health"), 404, "not_found")
        assert_error(client.post(f"{BASE}/health/samples", json={"samples": []}), 404, "not_found")
