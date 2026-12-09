"""Long-term goals and the week's activity: the store, the progress, the hub's routes, the
assistant's tools and the opt-in (docs/goals.md)."""

import asyncio
import json
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from lineup_agent import goals, main
from lineup_agent.config import Settings, get_settings
from lineup_agent.goals import GoalError, GoalSources, GoalStore, validate_goal
from lineup_agent.hub_features import opt_in_goals
from lineup_agent.tools.base import ToolContext, ToolError
from lineup_agent.tools.goals import build_goal_tools
from lineup_agent.tools.workouts import Workout
from tests.test_hub_guides import AGENT_TOKEN, BASE, _pair, assert_error

PARIS = ZoneInfo("Europe/Paris")


class FakeWorkouts:
    name = "fake"
    description = "a fake source"

    def __init__(self, starts):
        self.starts = starts

    async def sessions(self, since, until):
        return [
            Workout("fake", "run", start, 1800.0, id=str(i))
            for i, start in enumerate(self.starts)
            if since <= start <= until
        ]


class FakeWithings:
    def __init__(self, days=(), weight=None):
        self._days = days
        self._weight = weight

    async def activity(self, first, last):
        return [
            {"date": d, "steps": s, "active": m * 60}
            for d, s, m in self._days
            if first.isoformat() <= d <= last.isoformat()
        ]

    async def measures(self, names, since, until):
        from lineup_agent.tools.withings import WeighIn

        name = next(iter(names.values()))
        if self._weight is None:
            return []
        return [WeighIn(until, {name: self._weight})]


def at(day: date, hour=9) -> datetime:
    return datetime(day.year, day.month, day.day, hour, tzinfo=PARIS)


def run(coro):
    return asyncio.run(coro)


def today() -> date:
    return datetime.now(PARIS).date()


def sources(starts=(), withings=None, meals=None) -> GoalSources:
    return GoalSources("Europe/Paris", [FakeWorkouts(list(starts))], withings, lambda: meals)


def goal(metric="sessions", period="week", target=3, **extra):
    return {"id": "g0123456789ab", "metric": metric, "period": period, "target": target, **extra}


# --- Validation and the store -----------------------------------------------------------------


def test_a_goal_is_checked():
    assert validate_goal({"metric": "sessions", "period": "week", "target": 3.4}) == {
        "metric": "sessions",
        "period": "week",
        "target": 3.0,
        "label": None,
    }
    for bad, field in (
        ({"metric": "luck", "period": "week", "target": 3}, "metric"),
        ({"metric": "sessions", "period": "decade", "target": 3}, "period"),
        ({"metric": "sessions", "period": "week", "target": 0}, "target"),
        ({"metric": "sessions", "period": "week", "target": True}, "target"),
        ({"metric": "weight_kg", "period": "year", "target": 70}, "period"),
        ({"metric": "weight_kg", "target": 5}, "target"),
    ):
        with pytest.raises(GoalError) as caught:
            validate_goal(bad)
        assert caught.value.field == field


def test_an_update_keeps_the_metric(tmp_path):
    current = {"metric": "steps", "period": "week", "target": 8000, "label": None}
    assert validate_goal({"target": 10000}, current)["target"] == 10000
    with pytest.raises(GoalError):
        validate_goal({"metric": "sessions"}, current)


def test_the_store_keeps_goals_and_tells_listeners(tmp_path):
    store = GoalStore(tmp_path)
    told = []
    store.on_changed.append(lambda: told.append(1))
    first = store.add(validate_goal({"metric": "sessions", "period": "week", "target": 3}))
    assert [g["id"] for g in GoalStore(tmp_path).goals()] == [first["id"]]
    assert store.update(first["id"], {"target": 4})["target"] == 4
    assert store.update("g000000000000", {"target": 4}) is None
    assert store.delete(first["id"]) and not store.delete(first["id"])
    assert len(told) == 3 and store.goals() == []


def test_an_unreadable_file_shows_no_goal(tmp_path):
    (tmp_path / "goals.json").write_text("{", encoding="utf-8")
    assert GoalStore(tmp_path).goals() == []


# --- The period and the progress --------------------------------------------------------------


def test_the_periods():
    wednesday = date(2026, 12, 9)
    assert goals.period_bounds("week", wednesday) == (date(2026, 12, 7), date(2026, 12, 13))
    assert goals.period_bounds("month", wednesday) == (date(2026, 12, 1), date(2026, 12, 31))
    assert goals.period_bounds("year", wednesday) == (date(2026, 1, 1), date(2026, 12, 31))
    assert goals.elapsed_share(date(2026, 12, 7), date(2026, 12, 13), wednesday) == 3 / 7


def test_sessions_this_week_count_and_the_status_follows_the_pace():
    monday = goals.period_bounds("week", today())[0]
    found = run(goals.progress(goal(target=2), sources([at(monday)])))
    assert found["value"] == 1 and found["fraction"] == 0.5
    assert found["status"] in ("on_track", "behind")
    done = run(goals.progress(goal(target=1), sources([at(monday)])))
    assert done["status"] == "done"


def test_behind_needs_enough_of_the_period_gone():
    status = goals._status
    week = goal(target=5)
    assert status(week, 0.0, 0.0, 0.2) == "on_track"
    assert status(week, 0.0, 0.0, 0.6) == "behind"
    assert status(week, 3.0, 0.6, 0.6) == "on_track"
    assert status(week, None, 0.0, 0.9) == "unknown"
    assert status(goal("steps", target=10000), 5000.0, 0.5, 0.5) == "behind"
    assert status(goal("steps", target=10000), 9500.0, 0.95, 0.5) == "on_track"


def test_steps_are_a_daily_average_of_the_days_with_data():
    first = goals.period_bounds("week", today())[0]
    days = [(first.isoformat(), 12000, 40), ((first + timedelta(days=1)).isoformat(), 8000, 30)]
    found = run(goals.progress(goal("steps", target=10000), sources(withings=FakeWithings(days))))
    assert found["value"] == 10000 and found["fraction"] == 1.0


def test_a_goal_over_a_missing_source_is_unknown():
    bare = GoalSources("Europe/Paris")
    for metric in ("sessions", "steps", "active_minutes", "meal_days", "weight_kg"):
        extra = {} if metric == "weight_kg" else {"period": "week"}
        found = run(goals.progress(goal(metric, target=5, **extra), bare))
        assert found["status"] == "unknown" and found["value"] is None
        assert not found["mention"]


def test_active_minutes_take_the_larger_of_the_watch_and_the_sessions():
    first = goals.period_bounds("week", today())[0]
    days = [(first.isoformat(), 5000, 20)]
    found = run(
        goals.progress(
            goal("active_minutes", target=100),
            sources([at(first)], FakeWithings(days)),
        )
    )
    assert found["value"] == 30


def test_a_body_goal_is_measured_from_where_it_started():
    assert (
        run(
            goals.progress(
                goal("weight_kg", None, 70, start=80.0), sources(withings=FakeWithings(weight=75.0))
            )
        )["fraction"]
        == 0.5
    )
    reached = run(
        goals.progress(
            goal("weight_kg", None, 70, start=80.0), sources(withings=FakeWithings(weight=69.5))
        )
    )
    assert reached["status"] == "done" and reached["mention"]
    worse = run(
        goals.progress(
            goal("weight_kg", None, 70, start=80.0), sources(withings=FakeWithings(weight=82.0))
        )
    )
    assert worse["status"] == "behind" and not worse["mention"]
    no_start = run(
        goals.progress(goal("weight_kg", None, 70), sources(withings=FakeWithings(weight=75.0)))
    )
    assert no_start["status"] == "unknown"


def test_the_week_has_seven_days_and_no_invented_figures():
    first = goals.period_bounds("week", today())[0]
    week = run(
        goals.week_activity(sources([at(first)], FakeWithings([(first.isoformat(), 9000, 35)])))
    )
    assert [d["date"] for d in week["days"]][0] == first.isoformat() and len(week["days"]) == 7
    assert week["days"][0]["sessions"] == 1 and week["days"][0]["steps"] == 9000
    assert week["days"][1]["steps"] is None
    empty = run(goals.week_activity(GoalSources("Europe/Paris")))
    assert empty["sessions"] is None and empty["days"][0]["sessions"] is None


# --- The assistant's tools ---------------------------------------------------------------------


def test_the_approval_text_shows_the_real_goal_and_the_change(tmp_path):
    store = GoalStore(tmp_path)
    tools = {t.name: t for t in build_goal_tools(store, sources(), "en")}
    fields = validate_goal({"metric": "sessions", "period": "week", "target": 3, "label": "Chill"})
    gid = store.add(fields)["id"]
    new = run(tools["set_goal"].describe({"metric": "sessions", "period": "week", "target": 2}))
    assert "2 sport sessions a week" in new and "Chill" not in new
    update = run(tools["set_goal"].describe({"id": gid, "target": 5}))
    assert '3 sport sessions a week ("Chill") → 5 sport sessions a week ("Chill")' in update
    assert '3 sport sessions a week ("Chill")' in run(tools["delete_goal"].describe({"id": gid}))
    for name, args in (
        ("set_goal", {"id": "g000000000000", "target": 5}),
        ("delete_goal", {"id": "g000000000000"}),
    ):
        with pytest.raises(ToolError):
            run(tools[name].describe(args))


def test_the_tools(tmp_path):
    store, src = GoalStore(tmp_path), sources(withings=FakeWithings(weight=78.0))
    tools = {t.name: t for t in build_goal_tools(store, src, "fr")}
    assert set(tools) == {"get_goals", "set_goal", "delete_goal"}
    assert build_goal_tools(None, src) == []
    ctx = ToolContext.__new__(ToolContext)
    saved = run(
        tools["set_goal"].handler({"metric": "sessions", "period": "week", "target": 3}, ctx)
    )
    gid = saved["goal"]["id"]
    assert "3 séances de sport par semaine" in run(
        tools["set_goal"].describe({"metric": "sessions", "period": "week", "target": 3})
    )
    body = run(tools["set_goal"].handler({"metric": "weight_kg", "target": 70}, ctx))
    assert body["goal"]["start"] == 78.0
    with pytest.raises(ToolError):
        run(tools["set_goal"].handler({"metric": "steps", "target": 10}, ctx))
    with pytest.raises(ToolError):
        run(tools["set_goal"].handler({"id": "g000000000000", "target": 4}, ctx))
    listed = run(tools["get_goals"].handler({"week": True}, ctx))
    assert len(listed["goals"]) == 2 and len(listed["week"]["days"]) == 7
    assert tools["delete_goal"].needs_user_request and tools["set_goal"].needs_clean_turn
    assert "Supprimer" in run(tools["delete_goal"].describe({"id": gid}))
    assert run(tools["delete_goal"].handler({"id": gid}, ctx)) == {"result": "deleted"}


# --- The hub -----------------------------------------------------------------------------------


@pytest.fixture
def env(monkeypatch, tmp_path):
    for name in ("GITHUB_TOKEN", "ANTHROPIC_API_KEY", "NTFY_URL", "HA_TOKEN", "NOTES_REPO"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AGENT_API_TOKEN", AGENT_TOKEN)
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("HUB_ENABLED", "true")
    monkeypatch.setenv("HUB_DIR", str(tmp_path / "hub"))
    monkeypatch.setenv("GUIDES_ENABLED", "true")
    monkeypatch.setenv("GOALS_ENABLED", "true")
    monkeypatch.setenv("TIMEZONE", "Europe/Paris")
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


@pytest.fixture
def app(env):
    with TestClient(main.app) as client:
        client.headers["Authorization"] = f"Bearer {_pair(client)}"
        yield client


def test_goals_through_the_hub(app):
    created = app.post(
        f"{BASE}/goals",
        json={"metric": "sessions", "period": "week", "target": 3, "label": " Sport "},
    )
    assert created.status_code == 201, created.text
    goal_out = created.json()["goal"]
    assert goal_out["label"] == "Sport" and goal_out["progress"]["target"] == 3
    listed = app.get(f"{BASE}/goals").json()
    assert [g["id"] for g in listed["goals"]] == [goal_out["id"]]
    assert listed["periods"] == ["week", "month", "year"]
    assert listed["metrics"]["sessions"]["available"] is True
    assert listed["metrics"]["steps"]["available"] is False
    updated = app.put(f"{BASE}/goals/{goal_out['id']}", json={"target": 4})
    assert updated.json()["goal"]["target"] == 4
    assert_error(
        app.put(f"{BASE}/goals/{goal_out['id']}", json={"metric": "steps"}),
        422,
        "invalid",
        "metric",
    )
    assert_error(
        app.post(f"{BASE}/goals", json={"metric": "sessions", "target": 3}),
        422,
        "invalid",
        "period",
    )
    assert_error(app.put(f"{BASE}/goals/g000000000000", json={"target": 4}), 404, "not_found")
    assert app.delete(f"{BASE}/goals/{goal_out['id']}").status_code == 204
    assert_error(app.delete(f"{BASE}/goals/{goal_out['id']}"), 404, "not_found")


def test_the_activity_reads_the_week_and_the_goals(app):
    app.post(f"{BASE}/goals", json={"metric": "sessions", "period": "week", "target": 3})
    body = app.get(f"{BASE}/activity").json()
    assert len(body["week"]["days"]) == 7
    assert body["goals"][0]["progress"]["status"] in ("on_track", "behind", "done")


def test_the_routes_need_the_feature_and_a_device(env, monkeypatch):
    monkeypatch.setenv("GOALS_ENABLED", "false")
    get_settings.cache_clear()
    with TestClient(main.app) as client:
        token = _pair(client)
        client.headers["Authorization"] = f"Bearer {token}"
        assert_error(client.get(f"{BASE}/goals"), 404, "not_found")
        assert_error(client.get(f"{BASE}/activity"), 404, "not_found")
        assert "goals" not in client.get(f"{BASE}/about").json()["features"]


def test_the_about_lists_goals_when_on(app):
    assert "goals" in app.get(f"{BASE}/about").json()["features"]


# --- The opt-in --------------------------------------------------------------------------------


def settings_for(tmp_path, **extra) -> Settings:
    return Settings(
        _env_file=None,
        agent_api_token=AGENT_TOKEN,
        llm_api_key="sk-test",
        hub_enabled=True,
        hub_dir=str(tmp_path / "hub"),
        data_dir=str(tmp_path / "data"),
        guides_enabled=True,
        **extra,
    )


def test_goals_are_on_when_withings_is_connected(tmp_path):
    settings = settings_for(tmp_path, withings_client_id="id")
    assert opt_in_goals(settings) is True
    written = json.loads((tmp_path / "hub" / "features.json").read_text(encoding="utf-8"))
    assert written["goals"] is True
    assert opt_in_goals(settings) is None


def test_goals_are_off_without_sport_data(tmp_path):
    assert opt_in_goals(settings_for(tmp_path)) is False
    written = json.loads((tmp_path / "hub" / "features.json").read_text(encoding="utf-8"))
    assert written["goals"] is False


def test_the_opt_in_never_overrides_env_or_the_app(tmp_path):
    assert opt_in_goals(settings_for(tmp_path, goals_enabled=True)) is None
    other = tmp_path / "other"
    hub = other / "hub"
    hub.mkdir(parents=True)
    (hub / "features.json").write_text('{"goals": false}', encoding="utf-8")
    assert opt_in_goals(settings_for(other, withings_client_id="id")) is None
    assert json.loads((hub / "features.json").read_text(encoding="utf-8"))["goals"] is False
