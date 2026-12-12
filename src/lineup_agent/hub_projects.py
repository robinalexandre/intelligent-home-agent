"""The Hub's projects (docs/hub-api.md §33): the user's long tasks, as the goals measured
against their data and the plans of dated steps (projects.py). A goal is a project of kind
``measured``, served here and still under ``/goals`` for the older apps; a plan's validated
steps are reminders in the notes repository.
"""

from __future__ import annotations

from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request, Response

from lineup_agent.goals import (
    METRICS,
    PERIODS,
    GoalError,
    GoalSources,
    GoalStore,
    progress,
    validate_goal,
    with_progress,
)
from lineup_agent.hub import (
    ROUTE,
    AppDevice,
    HubError,
    idempotent,
    invalid,
    no_content,
    not_found,
    read_json,
    respond,
)
from lineup_agent.hub_cache import HubCache
from lineup_agent.hub_notes import PAST, current_time, reminder_note, taken_in, upstream
from lineup_agent.projects import (
    KINDS,
    MakeReminder,
    PlanStore,
    StepsChanged,
    plan_view,
    validate_plan,
)
from lineup_agent.tools.assistant_notes import with_field
from lineup_agent.tools.base import ToolError

router = APIRouter(prefix=ROUTE, include_in_schema=False)

MEASURED_PREFIX = "g"


def step_reminders(cache: HubCache, timezone: str) -> MakeReminder:
    """What turns a validated step into a reminder of the notes repository, the same note
    the Reminders screen writes."""

    async def make(title: str, on: str, details: str, group: str, space: str | None) -> str:
        now = current_time(ZoneInfo(timezone))
        note = reminder_note(title, on, details, now, group=group)
        if space:
            note = with_field(note, "space", space)
        path = await cache.writer.create(
            cache.reminders,
            title,
            note,
            f"{now:%Y-%m-%d}",
            taken_in(cache, f"{cache.reminders}/{PAST}"),
        )
        return path.rsplit("/", 1)[-1].removesuffix(".md")

    return make


def _plans(request: Request) -> PlanStore:
    store: PlanStore | None = getattr(request.app.state, "projects", None)
    if store is None:
        raise not_found("Projects are off on this server (PROJECTS_ENABLED).")
    return store


def _goals(request: Request) -> tuple[GoalStore | None, GoalSources | None]:
    return (
        getattr(request.app.state, "goals", None),
        getattr(request.app.state, "goal_sources", None),
    )


def _invalid(exc: GoalError) -> HubError:
    return invalid(exc.field, str(exc))


def _measured(goal: dict[str, Any]) -> dict[str, Any]:
    return {**goal, "kind": "measured", "title": goal.get("label") or goal["metric"]}


def _meta(request: Request, plans: PlanStore) -> dict[str, Any]:
    goals, sources = _goals(request)
    meta: dict[str, Any] = {
        "kinds": [k for k in KINDS if k == "plan" or goals is not None],
        "reminders": plans.reminders is not None,
    }
    if sources is not None and goals is not None:
        meta["metrics"] = {
            name: {"unit": unit, "body": body, "available": sources.available()[name]}
            for name, (unit, _low, _high, body) in METRICS.items()
        }
        meta["periods"] = list(PERIODS)
    return meta


async def _everything(request: Request, plans: PlanStore) -> list[dict[str, Any]]:
    goals, sources = _goals(request)
    shown: list[dict[str, Any]] = []
    if goals is not None and sources is not None:
        shown += [_measured(g) for g in await with_progress(goals.goals(), sources)]
    return [*shown, *(plan_view(p) for p in plans.plans())]


@router.get("/projects")
async def list_projects(request: Request, me: AppDevice) -> Response:
    plans = _plans(request)
    return respond(
        request, {"projects": await _everything(request, plans), **_meta(request, plans)}
    )


@router.post("/projects")
async def add_project(request: Request, me: AppDevice) -> Response:
    plans = _plans(request)
    goals, sources = _goals(request)
    body = await read_json(request)

    async def create() -> tuple[int, Any]:
        kind = body.get("kind", "plan") if isinstance(body, dict) else None
        if kind not in KINDS:
            raise invalid("kind", f"kind must be one of: {', '.join(KINDS)}.")
        try:
            if kind == "measured":
                if goals is None or sources is None:
                    raise invalid("kind", "Goals are off on this server (GOALS_ENABLED).")
                fields = validate_goal(body)
                start = (
                    await sources.latest(fields["metric"]) if METRICS[fields["metric"]][3] else None
                )
                goal = goals.add(fields, start)
                return 201, {
                    "project": _measured({**goal, "progress": await progress(goal, sources)})
                }
            return 201, {"project": plan_view(plans.add(validate_plan(body)))}
        except GoalError as exc:
            raise _invalid(exc) from exc

    return await idempotent(request, me.id, create, body)


def _find(request: Request, project_id: str, plans: PlanStore) -> tuple[str, dict[str, Any]]:
    """The kind of project and its stored record."""
    goals, _ = _goals(request)
    if project_id.startswith(MEASURED_PREFIX):
        goal = goals.get(project_id) if goals is not None else None
        if goal is not None:
            return "measured", goal
    else:
        plan = plans.get(project_id)
        if plan is not None:
            return "plan", plan
    raise not_found("No such project.")


@router.get("/projects/{project_id}")
async def get_project(project_id: str, request: Request, me: AppDevice) -> Response:
    plans = _plans(request)
    kind, record = _find(request, project_id, plans)
    if kind == "plan":
        return respond(request, {"project": plan_view(record)})
    _, sources = _goals(request)
    assert sources is not None
    return respond(
        request, {"project": _measured({**record, "progress": await progress(record, sources)})}
    )


@router.put("/projects/{project_id}")
async def update_project(project_id: str, request: Request, me: AppDevice) -> Response:
    plans = _plans(request)
    kind, record = _find(request, project_id, plans)
    body = await read_json(request)
    try:
        if kind == "plan":
            updated = plans.update(project_id, validate_plan(body, record))
            if updated is None:
                raise not_found("No such project.")
            return respond(request, {"project": plan_view(updated)})
        goals, sources = _goals(request)
        assert goals is not None and sources is not None
        goal = goals.update(project_id, validate_goal(body, record))
        if goal is None:
            raise not_found("No such project.")
        shown = {**goal, "progress": await progress(goal, sources)}
        return respond(request, {"project": _measured(shown)})
    except GoalError as exc:
        raise _invalid(exc) from exc


@router.delete("/projects/{project_id}")
async def delete_project(project_id: str, request: Request, me: AppDevice) -> Response:
    plans = _plans(request)
    kind, _record = _find(request, project_id, plans)
    goals, _ = _goals(request)
    removed = (
        plans.delete(project_id) if kind == "plan" else bool(goals and goals.delete(project_id))
    )
    if not removed:
        raise not_found("No such project.")
    return no_content()


@router.post("/projects/{project_id}/validate")
async def validate_steps(project_id: str, request: Request, me: AppDevice) -> Response:
    """The draft steps named become reminders. ``digests`` (step id to the digest the app
    showed) binds the go to what the user read: a step changed since answers ``409``."""
    plans = _plans(request)
    kind, _record = _find(request, project_id, plans)
    if kind != "plan":
        raise invalid("kind", "A measured project has no steps.")
    body = await read_json(request)
    ids = body.get("step_ids") if isinstance(body, dict) else None
    if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
        raise invalid("step_ids", "step_ids is a list of the step ids to validate.")
    digests = body.get("digests")
    if digests is not None and (
        not isinstance(digests, dict)
        or not all(isinstance(k, str) and isinstance(v, str) for k, v in digests.items())
    ):
        raise invalid("digests", "digests maps a step id to its digest.")

    checked = body.get("plan_digest")
    if checked is not None and not isinstance(checked, str):
        raise invalid("plan_digest", "plan_digest is the plan's digest as shown.")

    async def run() -> tuple[int, Any]:
        try:
            plan = await plans.validate(project_id, ids, digests=digests, plan_checked=checked)
        except StepsChanged as exc:
            raise HubError(409, "steps_changed", str(exc)) from exc
        except GoalError as exc:
            raise _invalid(exc) from exc
        except ToolError as exc:
            raise upstream(exc) from exc
        if plan is None:
            raise not_found("No such project.")
        return 200, {"project": plan_view(plan)}

    return await idempotent(request, me.id, run, body)


@router.post("/projects/{project_id}/steps/{step_id}/done")
async def finish_step(project_id: str, step_id: str, request: Request, me: AppDevice) -> Response:
    """A validated step done (``done: false`` takes it back); its reminder is the user's to
    close in Reminders."""
    plans = _plans(request)
    _find(request, project_id, plans)
    body = await read_json(request)
    done = body.get("done", True) if isinstance(body, dict) else True
    if not isinstance(done, bool):
        raise invalid("done", "done is true or false.")
    try:
        plan = plans.finish_step(project_id, step_id, done)
    except GoalError as exc:
        raise _invalid(exc) from exc
    if plan is None:
        raise not_found("No such project.")
    return respond(request, {"project": plan_view(plan)})
