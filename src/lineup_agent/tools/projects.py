"""The assistant's side of the projects (lineup_agent.projects): it drafts the dated steps of
a long task, the user validates them (each becomes a reminder), and it helps on each step
when it comes up. It never books or pays: a step is the user's to do (docs/projects.md)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from lineup_agent.goals import GoalError
from lineup_agent.i18n import strings
from lineup_agent.projects import PlanStore, StepsChanged, batch_digest, plan_view, validate_plan
from lineup_agent.tools.base import PINNED_DIGEST, Tool, ToolContext, ToolError

STEP_SCHEMA = {
    "type": "object",
    "properties": {
        "id": {"type": "string", "description": "Of a draft step already there, to change it."},
        "title": {"type": "string"},
        "on": {"type": "string", "description": '"YYYY-MM-DD" or "YYYY-MM-DD HH:MM".'},
        "details": {"type": "string", "description": "What to do, links to look at, options."},
    },
    "required": ["title", "on"],
}


def build_project_tools(
    store: PlanStore | None,
    timezone: str,
    language: str = "en",
    link: Callable[[dict[str, Any]], str] | None = None,
) -> list[Tool]:
    """``link`` gives the link that opens a plan in Lineup."""
    if store is None:
        return []
    words = strings(language)

    def today() -> str:
        return datetime.now(ZoneInfo(timezone)).date().isoformat()

    async def get_projects(_args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        ctx.account_read = True
        plans = [plan_view(p) for p in store.plans()]
        now = today()
        result: dict[str, Any] = {
            "projects": plans,
            "today": now,
            "due": [
                {"project": p["id"], "title": p["title"], "step": s}
                for p in plans
                for s in p["steps"]
                if s["state"] == "validated" and s["on"][:10] <= now
            ],
        }
        if not plans:
            result["note"] = "No project. Long-term measured goals are in get_goals."
        return result

    async def draft_project(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
        plan_id = str(args.get("id") or "")
        try:
            if plan_id:
                current = store.get(plan_id)
                if current is None:
                    raise ToolError(f"No project {plan_id}: get_projects gives the ids.")
                plan = store.update(plan_id, validate_plan(args, current))
            else:
                plan = store.add(validate_plan(args))
        except GoalError as exc:
            raise ToolError(str(exc)) from exc
        result: dict[str, Any] = {
            "result": "draft saved: nothing is a reminder until the user validates the steps",
            "project": plan_view(plan or {}),
        }
        if link is not None and plan:
            result["open_in_lineup"] = link(plan)
            result["note"] = "Give the user this link: they can review and validate the plan there."
        return result

    def resolved(args: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """The plan and the explicit list of drafts a call names (every draft when it names
        none), as they are now."""
        plan = store.get(str(args.get("id") or ""))
        if plan is None:
            raise ToolError("No such project: get_projects gives the ids.")
        try:
            steps = store.drafts_of(plan, args.get("step_ids"))
        except GoalError as exc:
            raise ToolError(str(exc)) from exc
        if not steps:
            raise ToolError("No draft step to validate.")
        return plan, steps

    async def pin_validate(args: dict[str, Any]) -> str:
        plan, steps = resolved(args)
        return batch_digest(plan, steps)

    async def validate_steps(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
        approved = args.get(PINNED_DIGEST)
        if not approved:
            raise ToolError("The steps were not shown to the user: ask for their go first.")
        try:
            plan = await store.validate(
                str(args.get("id") or ""),
                args.get("step_ids"),
                approved=str(approved),
                implicit_all=True,
            )
        except StepsChanged as exc:
            raise ToolError(f"{exc} Nothing was changed.") from exc
        except GoalError as exc:
            raise ToolError(str(exc)) from exc
        if plan is None:
            raise ToolError("No such project: get_projects gives the ids.")
        return {"result": "reminders made", "project": plan_view(plan)}

    async def finish_step(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
        try:
            plan = store.finish_step(
                str(args.get("id") or ""),
                str(args.get("step_id") or ""),
                args.get("done") is not False,
            )
        except GoalError as exc:
            raise ToolError(str(exc)) from exc
        if plan is None:
            raise ToolError("No such project: get_projects gives the ids.")
        return {"result": "saved", "project": plan_view(plan)}

    async def delete_project(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
        if not store.delete(str(args.get("id") or "")):
            raise ToolError("No such project: get_projects gives the ids.")
        return {"result": "deleted"}

    async def describe_validate(args: dict[str, Any]) -> str:
        plan, drafts = resolved(args)
        # Everything the digest covers is shown whole: nothing the user approves stays hidden.
        steps = [
            f"{s['on']} · {s['title']}" + (f" ({s['details']})" if s["details"] else "")
            for s in drafts
        ]
        text = words.project_validate_summary.format(steps="; ".join(steps))
        shown_plan = f"{plan['title']}" + (f" ({plan['notes']})" if plan["notes"] else "")
        label = words.project_plan_label.format(plan=shown_plan, space=plan.get("space") or "-")
        text = f"{label} {text}"
        if link is not None:
            text += " " + words.project_open_link.format(link=link(plan))
        return text

    async def describe_delete(args: dict[str, Any]) -> str:
        plan = store.get(str(args.get("id") or ""))
        if plan is None:
            raise ToolError("No such project: get_projects gives the ids.")
        return words.project_delete_summary.format(project=plan["title"])

    return [
        Tool(
            name="get_projects",
            description=(
                "The user's projects that are plans of dated steps (holidays, a route, a "
                "move...), each step a draft, validated (a reminder exists) or done. due "
                "lists the validated steps whose day has come: say so and help with that "
                "step (options, comparisons, drafts, checklists). The measured long-term "
                "goals are in get_goals."
            ),
            input_schema={"type": "object", "properties": {}},
            handler=get_projects,
        ),
        Tool(
            name="draft_project",
            description=(
                "Draft, or change, a plan for a long task the user asked to plan: a title, "
                "short notes and dated steps (each a thing for the user to do: look at "
                "options, decide, book, pack). id from get_projects changes a plan: the "
                "drafts sent replace its drafts, validated steps stay. This only drafts: "
                "tell the user the steps, and when they agree call validate_project_steps. "
                "You never book, buy or pay for anything; a booking or a payment is a step "
                "the user does themselves. Never invent dates the user must not have chosen: "
                "ask when the trip or the deadline is not known."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "title": {"type": "string"},
                    "notes": {"type": "string", "description": "What the user wants, briefly."},
                    "space": {"type": "string", "enum": ["perso", "pro"]},
                    "steps": {"type": "array", "items": STEP_SCHEMA},
                },
                "required": ["title"],
            },
            handler=draft_project,
            keeps=True,
        ),
        Tool(
            name="validate_project_steps",
            description=(
                "Once the user agrees to the drafted steps, make each one a reminder (all the "
                "drafts, or step_ids). It waits for their go, shown the date, title and "
                "details of each step; if a step changes after that, the go is refused and "
                "you ask again. The user can also review and validate the plan in Lineup "
                "(link in the confirmation)."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "step_ids": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["id"],
            },
            handler=validate_steps,
            pin=pin_validate,
            needs_clean_turn=True,
            always_propose=True,
            describe=describe_validate,
        ),
        Tool(
            name="finish_project_step",
            description=(
                "Mark a validated step done once the user says it is (done: false takes it "
                "back). The reminder is theirs to close."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "step_id": {"type": "string"},
                    "done": {"type": "boolean"},
                },
                "required": ["id", "step_id"],
            },
            handler=finish_step,
            keeps=True,
        ),
        Tool(
            name="delete_project",
            description="Delete one of the user's plans (id from get_projects), on their ask.",
            input_schema={
                "type": "object",
                "properties": {"id": {"type": "string"}},
                "required": ["id"],
            },
            handler=delete_project,
            needs_clean_turn=True,
            needs_user_request=True,
            proposable=True,
            describe=describe_delete,
        ),
    ]
