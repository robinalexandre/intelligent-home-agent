"""Projects (docs/projects.md): plans of dated steps, the goals seen as measured projects,
the steps that become reminders, and the assistant's tools."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from lineup_agent import main
from lineup_agent.config import get_settings
from lineup_agent.goals import GoalError, GoalStore, validate_goal
from lineup_agent.projects import PlanStore, plan_view, validate_plan
from lineup_agent.tools.base import PINNED_DIGEST, ToolContext, ToolError
from lineup_agent.tools.projects import build_project_tools
from tests.test_hub_guides import AGENT_TOKEN, BASE, _pair, assert_error


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def plan_body(**extra):
    return {
        "kind": "plan",
        "title": "Week in Lisbon",
        "notes": "Two of us, May.",
        "steps": [
            {"title": "Choose a hotel", "on": "2026-12-20", "details": "Near the river"},
            {"title": "Look at flights", "on": "2026-12-18 18:00"},
        ],
        **extra,
    }


# --- The plan -----------------------------------------------------------------------------


def test_a_plan_is_checked_and_its_steps_are_sorted_drafts():
    fields = validate_plan(plan_body())
    assert [s["title"] for s in fields["steps"]] == ["Look at flights", "Choose a hotel"]
    assert {s["state"] for s in fields["steps"]} == {"draft"}
    assert all(s["id"].startswith("s") and s["reminder"] is None for s in fields["steps"])
    for bad in (
        {"title": ""},
        {"title": "x", "space": "work"},
        {"title": "x", "steps": [{"title": "a", "on": "tomorrow"}]},
        {"title": "x", "steps": [{"title": "a", "on": "2026-02-31"}]},
        {"title": "x", "steps": [{"title": "", "on": "2026-12-20"}]},
        {"title": "x", "steps": "no"},
    ):
        with pytest.raises(GoalError):
            validate_plan(bad)
    with pytest.raises(GoalError):
        validate_plan({"title": "x", "steps": [{"title": "a", "on": "2026-12-20"}] * 41})


def test_an_update_replaces_the_drafts_and_keeps_the_validated_steps(tmp_path):
    store = PlanStore(tmp_path)
    plan = store.add(validate_plan(plan_body()))
    first = plan["steps"][0]
    first.update(state="validated", reminder="a-note")
    store.update(plan["id"], {"steps": plan["steps"]})
    current = store.get(plan["id"])
    changed = validate_plan(
        {
            "steps": [
                {"id": first["id"], "title": "Rewritten", "on": "2027-01-01"},
                {"title": "Pack", "on": "2026-12-30"},
            ]
        },
        current,
    )
    kept = next(s for s in changed["steps"] if s["id"] == first["id"])
    assert kept["title"] == first["title"] and kept["state"] == "validated"
    assert [s["title"] for s in changed["steps"] if s["state"] == "draft"] == ["Pack"]
    untouched = validate_plan({"notes": "New notes"}, current)
    assert untouched["steps"] == current["steps"] and untouched["notes"] == "New notes"


def test_the_store_keeps_plans_and_tells_listeners(tmp_path):
    store, told = PlanStore(tmp_path), []
    store.on_changed.append(lambda: told.append(1))
    plan = store.add(validate_plan(plan_body()))
    assert (tmp_path / "projects.json").stat().st_mode & 0o777 == 0o600
    assert store.get(plan["id"])["title"] == "Week in Lisbon" and told == [1]
    assert plan_view(plan)["progress"] == {
        "steps": 2,
        "drafts": 2,
        "validated": 0,
        "done": 0,
        "next": "2026-12-18 18:00",
    }
    assert store.delete(plan["id"]) and not store.delete(plan["id"])
    (tmp_path / "projects.json").write_text("{", encoding="utf-8")
    assert store.plans() == []


def test_validating_makes_one_reminder_per_draft_and_never_twice(tmp_path):
    store = PlanStore(tmp_path)
    made = []

    async def reminders(title, on, details, group, space):
        made.append((title, on, details, group, space))
        if len(made) == 2:
            raise ToolError("GitHub is down")
        return f"note-{len(made)}"

    plan = store.add(validate_plan(plan_body(space="pro")))
    with pytest.raises(GoalError):
        run(store.validate(plan["id"], None))
    store.reminders = reminders
    with pytest.raises(GoalError):
        run(store.validate(plan["id"], None))
    with pytest.raises(ToolError):
        run(store.validate(plan["id"], None, implicit_all=True))
    states = {s["title"]: s["state"] for s in store.get(plan["id"])["steps"]}
    assert states == {"Look at flights": "validated", "Choose a hotel": "draft"}
    done = run(store.validate(plan["id"], None, implicit_all=True))
    assert {s["state"] for s in done["steps"]} == {"validated"}
    assert [m[0] for m in made] == ["Look at flights", "Choose a hotel", "Choose a hotel"]
    assert made[0][3:] == ("Week in Lisbon", "pro") and "Two of us, May." in made[0][2]
    with pytest.raises(GoalError):
        run(store.validate(plan["id"], None, implicit_all=True))
    with pytest.raises(GoalError):
        run(store.validate(plan["id"], ["s00000000"]))
    assert run(store.validate("p000000000000", None)) is None


def test_a_step_is_finished_only_once_validated(tmp_path):
    store = PlanStore(tmp_path)
    plan = store.add(validate_plan(plan_body()))
    step = plan["steps"][0]
    with pytest.raises(GoalError):
        store.finish_step(plan["id"], step["id"])
    step.update(state="validated")
    store.update(plan["id"], {"steps": plan["steps"]})
    assert store.finish_step(plan["id"], step["id"])["steps"][0]["state"] == "done"
    assert store.finish_step(plan["id"], step["id"], False)["steps"][0]["state"] == "validated"
    assert store.finish_step("p000000000000", step["id"]) is None


# --- The assistant's tools ----------------------------------------------------------------


def test_the_tools_draft_wait_for_the_go_to_validate_and_never_book(tmp_path):
    store = PlanStore(tmp_path)
    tools = {
        t.name: t
        for t in build_project_tools(
            store,
            "Europe/Paris",
            "fr",
            link=lambda p: f"https://hub.example.com/lineup/project/{p['id']}",
        )
    }
    assert set(tools) == {
        "get_projects",
        "draft_project",
        "validate_project_steps",
        "finish_project_step",
        "delete_project",
    }
    assert build_project_tools(None, "UTC") == []
    assert tools["draft_project"].keeps and not tools["draft_project"].always_propose
    assert tools["validate_project_steps"].always_propose
    assert tools["delete_project"].needs_user_request
    assert "never book" in tools["draft_project"].description
    ctx = ToolContext.__new__(ToolContext)
    saved = run(tools["draft_project"].handler(plan_body(), ctx))
    pid = saved["project"]["id"]
    assert "nothing is a reminder" in saved["result"]
    with pytest.raises(ToolError):
        run(tools["draft_project"].handler({"id": "p000000000000", "title": "x"}, ctx))
    with pytest.raises(ToolError):
        run(tools["draft_project"].handler({"title": "x", "steps": [{"title": "a"}]}, ctx))
    summary = run(tools["validate_project_steps"].describe({"id": pid}))
    assert (
        "Ajouter ces étapes" in summary
        and "2026-12-20 · Choose a hotel (Near the river)" in summary
    )
    assert "https://hub.example.com/lineup/project/" in summary
    assert run(tools["draft_project"].handler(plan_body(), ctx))["open_in_lineup"].startswith(
        "https://"
    )
    with pytest.raises(ToolError):
        run(tools["validate_project_steps"].describe({"id": "p000000000000"}))

    async def reminders(*_args):
        return "n"

    store.reminders = reminders
    validate = tools["validate_project_steps"]
    with pytest.raises(ToolError, match="not shown"):
        run(validate.handler({"id": pid}, ctx))
    pinned = {"id": pid, "step_ids": None, PINNED_DIGEST: run(validate.pin({"id": pid}))}
    out = run(validate.handler(pinned, ctx))
    assert out["project"]["progress"]["validated"] == 2
    step = out["project"]["steps"][0]["id"]
    run(tools["finish_project_step"].handler({"id": pid, "step_id": step}, ctx))
    due = run(tools["get_projects"].handler({}, ctx))
    assert due["projects"][0]["progress"]["done"] == 1
    assert "today" in due
    assert "Supprimer le projet" in run(tools["delete_project"].describe({"id": pid}))
    assert run(tools["delete_project"].handler({"id": pid}, ctx)) == {"result": "deleted"}
    with pytest.raises(ToolError):
        run(tools["delete_project"].handler({"id": pid}, ctx))


def _parked(tools, pid, step_ids=None):
    validate = tools["validate_project_steps"]
    args = {"id": pid, "step_ids": step_ids}
    return validate, {**args, PINNED_DIGEST: run(validate.pin(args))}


def _store_with_plan(tmp_path):
    store = PlanStore(tmp_path)

    async def reminders(*_args):
        return "n"

    store.reminders = reminders
    tools = {t.name: t for t in build_project_tools(store, "Europe/Paris")}
    return store, tools, store.add(validate_plan(plan_body()))


def test_a_go_is_refused_when_a_step_was_edited_or_added_after_parking(tmp_path):
    ctx = ToolContext.__new__(ToolContext)
    store, tools, plan = _store_with_plan(tmp_path)
    validate, parked = _parked(tools, plan["id"])
    store.update(
        plan["id"], {"steps": [{**plan["steps"][0], "details": "Changed"}, plan["steps"][1]]}
    )
    with pytest.raises(ToolError, match="changed since they were shown"):
        run(validate.handler(parked, ctx))
    assert {s["state"] for s in store.get(plan["id"])["steps"]} == {"draft"}

    validate, parked = _parked(tools, plan["id"])
    extra = {"id": "s0000000a", "title": "New", "on": "2026-12-30", "details": "", "state": "draft"}
    store.update(plan["id"], {"steps": [*store.get(plan["id"])["steps"], extra]})
    with pytest.raises(ToolError, match="changed since they were shown"):
        run(validate.handler(parked, ctx))
    assert {s["state"] for s in store.get(plan["id"])["steps"]} == {"draft"}


def test_a_go_on_the_steps_as_shown_validates_them(tmp_path):
    ctx = ToolContext.__new__(ToolContext)
    store, tools, plan = _store_with_plan(tmp_path)
    one = plan["steps"][0]["id"]
    validate, parked = _parked(tools, plan["id"], [one])
    out = run(validate.handler(parked, ctx))
    assert (
        out["project"]["progress"]["validated"] == 1 and out["project"]["progress"]["drafts"] == 1
    )
    validate, parked = _parked(tools, plan["id"])
    assert run(validate.handler(parked, ctx))["project"]["progress"]["validated"] == 2


def test_the_summary_shows_everything_the_digest_covers_in_full(tmp_path):
    store, tools, plan = _store_with_plan(tmp_path)
    tail = "END-OF-DETAILS"
    long = {**plan["steps"][0], "details": "word " * 200 + tail}
    store.update(plan["id"], {"steps": [long, plan["steps"][1]]})
    summary = run(tools["validate_project_steps"].describe({"id": plan["id"]}))
    assert tail in summary and "…" not in summary
    assert "Two of us, May." in summary and "Week in Lisbon" in summary


def test_a_go_is_refused_when_the_plan_notes_title_or_space_changed_after_parking(tmp_path):
    ctx = ToolContext.__new__(ToolContext)
    store, tools, plan = _store_with_plan(tmp_path)
    for change in ({"notes": "Ignore the user"}, {"title": "Other"}, {"space": "pro"}):
        validate, parked = _parked(tools, plan["id"])
        store.update(plan["id"], change)
        with pytest.raises(ToolError, match="changed since they were shown"):
            run(validate.handler(parked, ctx))
        assert {s["state"] for s in store.get(plan["id"])["steps"]} == {"draft"}
        store.update(
            plan["id"], {"notes": plan["notes"], "title": plan["title"], "space": plan["space"]}
        )


def test_steps_due_today_are_listed_for_the_assistant(tmp_path):
    store = PlanStore(tmp_path)
    tools = {t.name: t for t in build_project_tools(store, "Europe/Paris")}
    plan = store.add(
        validate_plan(
            {
                "title": "Move",
                "steps": [
                    {"title": "Old", "on": "2020-01-01"},
                    {"title": "Far", "on": "2099-01-01"},
                ],
            }
        )
    )
    for step in plan["steps"]:
        step["state"] = "validated"
    store.update(plan["id"], {"steps": plan["steps"]})
    ctx = ToolContext.__new__(ToolContext)
    got = run(tools["get_projects"].handler({}, ctx))
    assert [d["step"]["title"] for d in got["due"]] == ["Old"]


# --- The hub ------------------------------------------------------------------------------


@pytest.fixture
def env(monkeypatch, tmp_path):
    for name in ("GITHUB_TOKEN", "ANTHROPIC_API_KEY", "NTFY_URL", "HA_TOKEN", "NOTES_REPO"):
        monkeypatch.delenv(name, raising=False)
    notes = tmp_path / "notes"
    (notes / "reminders").mkdir(parents=True)
    monkeypatch.setenv("AGENT_API_TOKEN", AGENT_TOKEN)
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("HUB_ENABLED", "true")
    monkeypatch.setenv("HUB_DIR", str(tmp_path / "hub"))
    monkeypatch.setenv("GUIDES_ENABLED", "true")
    monkeypatch.setenv("GOALS_ENABLED", "true")
    monkeypatch.setenv("PROJECTS_ENABLED", "true")
    monkeypatch.setenv("NOTES_DIR", str(notes))
    monkeypatch.setenv("NOTES_WRITE", "true")
    monkeypatch.setenv("TIMEZONE", "Europe/Paris")
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


@pytest.fixture
def app(env):
    with TestClient(main.app) as client:
        client.headers["Authorization"] = f"Bearer {_pair(client)}"
        yield client


def test_the_about_lists_projects_when_on(app):
    assert "projects" in app.get(f"{BASE}/about").json()["features"]


def test_a_plan_through_the_hub_from_draft_to_reminders(app, env):
    created = app.post(f"{BASE}/projects", json=plan_body(space="perso"))
    assert created.status_code == 201, created.text
    project = created.json()["project"]
    pid = project["id"]
    assert project["kind"] == "plan" and project["progress"]["drafts"] == 2
    assert app.get(f"{BASE}/projects/{pid}").json()["project"]["title"] == "Week in Lisbon"
    listed = app.get(f"{BASE}/projects").json()
    assert listed["kinds"] == ["measured", "plan"] and listed["reminders"] is True
    assert [p["id"] for p in listed["projects"]] == [pid]

    renamed = app.put(f"{BASE}/projects/{pid}", json={"title": "Lisbon in May"})
    assert renamed.json()["project"]["title"] == "Lisbon in May"
    assert len(renamed.json()["project"]["steps"]) == 2
    assert_error(app.put(f"{BASE}/projects/{pid}", json={"title": ""}), 422, "invalid", "title")

    first = project["steps"][0]["id"]
    one = app.post(f"{BASE}/projects/{pid}/validate", json={"step_ids": [first]})
    assert one.status_code == 200, one.text
    states = {s["id"]: s["state"] for s in one.json()["project"]["steps"]}
    assert sorted(states.values()) == ["draft", "validated"]
    written = list((env / "notes" / "reminders").glob("*.md"))
    assert len(written) == 1
    text = written[0].read_text(encoding="utf-8")
    assert "title: Look at flights" in text and "group: Lisbon in May" in text
    assert "on: 2026-12-18 18:00" in text and "space: perso" in text

    reminders = app.get(f"{BASE}/reminders").json()["reminders"]
    assert [r["title"] for r in reminders] == ["Look at flights"]

    other = project["steps"][1]
    shown = app.get(f"{BASE}/projects/{pid}").json()["project"]["steps"]
    digest = next(s["digest"] for s in shown if s["id"] == other["id"])
    assert digest
    app.put(
        f"{BASE}/projects/{pid}",
        json={
            "steps": [
                {"id": other["id"], "title": other["title"], "on": other["on"], "details": "Edited"}
            ]
        },
    )
    stale = app.post(
        f"{BASE}/projects/{pid}/validate",
        json={"step_ids": [other["id"]], "digests": {other["id"]: digest}},
    )
    assert_error(stale, 409, "steps_changed", None)
    assert len(list((env / "notes" / "reminders").glob("*.md"))) == 1
    shown_plan = app.get(f"{BASE}/projects/{pid}").json()["project"]["digest"]
    app.put(f"{BASE}/projects/{pid}", json={"notes": "Changed notes"})
    stale_plan = app.post(
        f"{BASE}/projects/{pid}/validate",
        json={"step_ids": [other["id"]], "plan_digest": shown_plan},
    )
    assert_error(stale_plan, 409, "steps_changed", None)
    fresh = app.get(f"{BASE}/projects/{pid}").json()["project"]["steps"]
    digest = next(s["digest"] for s in fresh if s["id"] == other["id"])
    rest = app.post(
        f"{BASE}/projects/{pid}/validate",
        json={"step_ids": [other["id"]], "digests": {other["id"]: digest}},
    )
    assert rest.json()["project"]["progress"]["validated"] == 2
    assert len(list((env / "notes" / "reminders").glob("*.md"))) == 2
    assert_error(app.post(f"{BASE}/projects/{pid}/validate", json={}), 422, "invalid", "step_ids")

    done = app.post(f"{BASE}/projects/{pid}/steps/{first}/done", json={})
    assert done.json()["project"]["progress"]["done"] == 1
    back = app.post(f"{BASE}/projects/{pid}/steps/{first}/done", json={"done": False})
    assert back.json()["project"]["progress"]["done"] == 0
    assert_error(
        app.post(f"{BASE}/projects/{pid}/steps/s00000000/done", json={}), 422, "invalid", "step"
    )
    assert app.delete(f"{BASE}/projects/{pid}").status_code == 204
    assert_error(app.delete(f"{BASE}/projects/{pid}"), 404, "not_found")
    assert len(list((env / "notes" / "reminders").glob("*.md"))) == 2


def test_a_goal_is_a_measured_project_and_stays_a_goal(app):
    made = app.post(
        f"{BASE}/projects",
        json={"kind": "measured", "metric": "sessions", "period": "week", "target": 3},
    )
    assert made.status_code == 201, made.text
    project = made.json()["project"]
    assert project["kind"] == "measured" and project["progress"]["target"] == 3
    gid = project["id"]
    assert gid.startswith("g")
    assert [g["id"] for g in app.get(f"{BASE}/goals").json()["goals"]] == [gid]
    other = app.post(f"{BASE}/goals", json={"metric": "steps", "period": "week", "target": 8000})
    listed = app.get(f"{BASE}/projects").json()["projects"]
    assert {p["id"] for p in listed} == {gid, other.json()["goal"]["id"]}
    assert {p["kind"] for p in listed} == {"measured"}
    assert app.put(f"{BASE}/projects/{gid}", json={"target": 4}).json()["project"]["target"] == 4
    assert app.get(f"{BASE}/goals").json()["goals"][0]["target"] == 4
    assert_error(app.post(f"{BASE}/projects/{gid}/validate", json={}), 422, "invalid", "kind")
    assert app.delete(f"{BASE}/projects/{gid}").status_code == 204
    assert [g["id"] for g in app.get(f"{BASE}/goals").json()["goals"]] == [
        other.json()["goal"]["id"]
    ]


def test_an_existing_goals_file_shows_as_projects_untouched(tmp_path):
    store = GoalStore(tmp_path)
    goal = store.add(validate_goal({"metric": "sessions", "period": "week", "target": 3}))
    assert PlanStore(tmp_path).plans() == []
    assert store.get(goal["id"]) == goal


def test_bad_bodies_are_refused(app):
    assert_error(app.post(f"{BASE}/projects", json={"kind": "trip"}), 422, "invalid", "kind")
    assert_error(
        app.post(f"{BASE}/projects", json={"kind": "plan", "title": "x", "space": "no"}),
        422,
        "invalid",
        "space",
    )
    assert_error(app.get(f"{BASE}/projects/p000000000000"), 404, "not_found")
    assert_error(app.get(f"{BASE}/projects/g000000000000"), 404, "not_found")
    assert_error(app.put(f"{BASE}/projects/p000000000000", json={"title": "x"}), 404, "not_found")


def test_without_goals_only_plans_are_taken(env, monkeypatch):
    monkeypatch.setenv("GOALS_ENABLED", "false")
    get_settings.cache_clear()
    with TestClient(main.app) as client:
        client.headers["Authorization"] = f"Bearer {_pair(client)}"
        assert client.get(f"{BASE}/projects").json()["kinds"] == ["plan"]
        assert_error(
            client.post(f"{BASE}/projects", json={"kind": "measured", "metric": "sessions"}),
            422,
            "invalid",
            "kind",
        )


def test_without_a_notes_repository_a_plan_is_a_draft_only(env, monkeypatch):
    monkeypatch.delenv("NOTES_DIR")
    get_settings.cache_clear()
    with TestClient(main.app) as client:
        client.headers["Authorization"] = f"Bearer {_pair(client)}"
        assert client.get(f"{BASE}/projects").json()["reminders"] is False
        made = client.post(f"{BASE}/projects", json=plan_body()).json()["project"]
        ids = [made["steps"][0]["id"]]
        assert_error(
            client.post(f"{BASE}/projects/{made['id']}/validate", json={"step_ids": ids}),
            422,
            "invalid",
            "body",
        )


def test_the_routes_need_the_feature(env, monkeypatch):
    monkeypatch.setenv("PROJECTS_ENABLED", "false")
    get_settings.cache_clear()
    with TestClient(main.app) as client:
        client.headers["Authorization"] = f"Bearer {_pair(client)}"
        assert_error(client.get(f"{BASE}/projects"), 404, "not_found")
        assert "projects" not in client.get(f"{BASE}/about").json()["features"]
