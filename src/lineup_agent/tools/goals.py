"""The assistant's side of the long-term goals (lineup_agent.goals): it reads them with
where each stands, and sets, changes or deletes one on the user's go (docs/goals.md)."""

from __future__ import annotations

from typing import Any

from lineup_agent.goals import (
    METRICS,
    PERIODS,
    GoalError,
    GoalSources,
    GoalStore,
    validate_goal,
    week_activity,
    with_progress,
)
from lineup_agent.i18n import strings
from lineup_agent.tools.base import Tool, ToolContext, ToolError


def build_goal_tools(
    store: GoalStore | None, sources: GoalSources | None, language: str = "en"
) -> list[Tool]:
    if store is None or sources is None:
        return []
    words = strings(language)

    def text(goal: dict[str, Any]) -> str:
        target = f"{goal['target']:g}"
        period = words.goal_periods.get(goal.get("period") or "", "")
        built = words.goal_metrics[goal["metric"]].format(target=target, period=period).strip()
        return f'{built} ("{goal["label"]}")' if goal.get("label") else built

    async def get_goals(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        ctx.account_read = True
        goals = await with_progress(store.goals(), sources)
        result: dict[str, Any] = {
            "goals": goals,
            "available": sources.available(),
            "to_mention": [g["id"] for g in goals if g["progress"].get("mention")],
        }
        if args.get("week"):
            result["week"] = await week_activity(sources)
        if not goals:
            result["note"] = "No goal set."
        return result

    async def set_goal(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
        goal_id = str(args.get("id") or "")
        try:
            if goal_id:
                current = store.get(goal_id)
                if current is None:
                    raise ToolError(f"No goal {goal_id}: get_goals gives the ids.")
                goal = store.update(goal_id, validate_goal(args, current))
            else:
                fields = validate_goal(args)
                start = (
                    await sources.latest(fields["metric"]) if METRICS[fields["metric"]][3] else None
                )
                goal = store.add(fields, start)
        except GoalError as exc:
            raise ToolError(str(exc)) from exc
        return {"result": "saved", "goal": goal}

    async def delete_goal(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
        if not store.delete(str(args.get("id") or "")):
            raise ToolError("No such goal: get_goals gives the ids.")
        return {"result": "deleted"}

    async def describe_set(args: dict[str, Any]) -> str:
        goal_id = str(args.get("id") or "")
        current = store.get(goal_id) if goal_id else None
        if goal_id and current is None:
            raise ToolError(f"No goal {goal_id}: get_goals gives the ids.")
        try:
            new = {**(current or {}), **validate_goal(args, current)}
        except GoalError as exc:
            raise ToolError(str(exc)) from exc
        shown = text(new)
        if current is not None:
            shown = f"{text(current)} → {shown}"
        return words.goal_set_summary.format(goal=shown)

    async def describe_delete(args: dict[str, Any]) -> str:
        goal = store.get(str(args.get("id") or ""))
        if goal is None:
            raise ToolError("No such goal: get_goals gives the ids.")
        return words.goal_delete_summary.format(goal=text(goal))

    return [
        Tool(
            name="get_goals",
            description=(
                "The user's long-term goals (sessions, steps a day, active minutes, days with "
                "meals noted, a weight or body fat to reach), each over a week, a month or a "
                "year, with where it stands: value, target, fraction, status (done, on_track, "
                "behind, unknown) and how much of the period has gone. to_mention lists the "
                "ids worth saying unasked. week: true adds this week's days (sessions, "
                "minutes, steps, active minutes)."
            ),
            input_schema={
                "type": "object",
                "properties": {"week": {"type": "boolean"}},
            },
            handler=get_goals,
        ),
        Tool(
            name="set_goal",
            description=(
                "Set a goal the user asked for, or change one (id from get_goals; the metric "
                "stays). metric: "
                + ", ".join(f"{name} ({unit})" for name, (unit, *_rest) in METRICS.items())
                + ". period (week, month, year) for all but weight_kg and fat_percent, which "
                "are a target to reach and take none. Never invent a goal the user did not "
                "ask for, nor a weight or body-fat target they did not name."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "metric": {"type": "string", "enum": list(METRICS)},
                    "period": {"type": "string", "enum": list(PERIODS)},
                    "target": {"type": "number"},
                    "label": {"type": "string", "description": "Their own words, optional."},
                },
            },
            handler=set_goal,
            needs_clean_turn=True,
            proposable=True,
            describe=describe_set,
        ),
        Tool(
            name="delete_goal",
            description="Delete one of the user's goals (id from get_goals).",
            input_schema={
                "type": "object",
                "properties": {"id": {"type": "string"}},
                "required": ["id"],
            },
            handler=delete_goal,
            needs_clean_turn=True,
            needs_user_request=True,
            proposable=True,
            describe=describe_delete,
        ),
    ]
