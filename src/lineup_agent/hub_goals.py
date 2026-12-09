"""The Hub's long-term goals and the week's activity (docs/hub-api.md §29): the goals the
user sets (``GoalStore``) with where each stands, and one compact read of this week.

Progress is measured against the data the server already holds (goals.py); a figure no
source gives is null, and a goal over it is ``unknown``.
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Request, Response

from lineup_agent.goals import (
    METRICS,
    PERIODS,
    GoalError,
    GoalSources,
    GoalStore,
    progress,
    validate_goal,
    week_activity,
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

router = APIRouter(prefix=ROUTE, include_in_schema=False)


def _store(request: Request) -> GoalStore:
    store: GoalStore | None = getattr(request.app.state, "goals", None)
    if store is None:
        raise not_found("Goals are off on this server (GOALS_ENABLED).")
    return store


def _sources(request: Request) -> GoalSources:
    sources: GoalSources | None = getattr(request.app.state, "goal_sources", None)
    if sources is None:
        raise not_found("Goals are off on this server (GOALS_ENABLED).")
    return sources


def _invalid(exc: GoalError) -> HubError:
    return invalid(exc.field, str(exc))


def _meta(sources: GoalSources) -> dict[str, Any]:
    return {
        "metrics": {
            name: {"unit": unit, "body": body, "available": sources.available()[name]}
            for name, (unit, _low, _high, body) in METRICS.items()
        },
        "periods": list(PERIODS),
    }


@router.get("/goals")
async def list_goals(request: Request, me: AppDevice) -> Response:
    store, sources = _store(request), _sources(request)
    return respond(
        request,
        {"goals": await with_progress(store.goals(), sources), **_meta(sources)},
    )


@router.post("/goals")
async def add_goal(request: Request, me: AppDevice) -> Response:
    store, sources = _store(request), _sources(request)
    body = await read_json(request)

    async def create() -> tuple[int, Any]:
        try:
            fields = validate_goal(body)
            start = await sources.latest(fields["metric"]) if METRICS[fields["metric"]][3] else None
            goal = store.add(fields, start)
        except GoalError as exc:
            raise _invalid(exc) from exc
        return 201, {"goal": {**goal, "progress": await progress(goal, sources)}}

    return await idempotent(request, me.id, create, body)


@router.put("/goals/{goal_id}")
async def update_goal(goal_id: str, request: Request, me: AppDevice) -> Response:
    store, sources = _store(request), _sources(request)
    body = await read_json(request)
    current = store.get(goal_id)
    if current is None:
        raise not_found("No such goal.")
    try:
        goal = store.update(goal_id, validate_goal(body, current))
    except GoalError as exc:
        raise _invalid(exc) from exc
    if goal is None:
        raise not_found("No such goal.")
    return respond(request, {"goal": {**goal, "progress": await progress(goal, sources)}})


@router.delete("/goals/{goal_id}")
async def delete_goal(goal_id: str, request: Request, me: AppDevice) -> Response:
    if not _store(request).delete(goal_id):
        raise not_found("No such goal.")
    return no_content()


@router.get("/activity")
async def activity(request: Request, me: AppDevice) -> Response:
    """This week at a glance and every goal's progress, in one answer."""
    store, sources = _store(request), _sources(request)
    week, goals = await asyncio.gather(
        week_activity(sources), with_progress(store.goals(), sources)
    )
    return respond(request, {"week": week, "goals": goals, **_meta(sources)})
