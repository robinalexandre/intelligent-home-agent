"""Projects (docs/projects.md): the user's long tasks, measured or planned.

A measured project is a long-term goal (goals.py) seen as a project: it stays in the goals'
own file, so the older apps keep reading it as a goal. A plan is a project of kind ``plan``
(holidays, a route, a move): dated steps the assistant drafts, the user validates, and each
validated step becomes one reminder. The assistant never books or pays for anything: a step
is a thing for the user to do, and the plan only reminds them.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

from lineup_agent.goals import GoalError

log = logging.getLogger(__name__)

KINDS = ("measured", "plan")
STEP_STATES = ("draft", "validated", "done")
SPACES = ("perso", "pro")
MAX_PLANS = 20
MAX_STEPS = 40
TITLE_LIMIT = 80
STEP_TITLE_LIMIT = 120
NOTES_LIMIT = 2000
DETAILS_LIMIT = 1000
PLAN_ID = re.compile(r"^p[0-9a-f]{12}$")
STEP_ID = re.compile(r"^s[0-9a-f]{8}$")
_MULTILINE = frozenset({"notes", "details"})
MOMENT = re.compile(r"\d{4}-\d{2}-\d{2}( \d{2}:\d{2})?")

# title, when, details, group and space of one reminder; the id of the reminder written.
MakeReminder = Callable[[str, str, str, str, "str | None"], Awaitable[str]]


def _now() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")


def _text(value: Any, name: str, limit: int, *, required: bool = False) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise GoalError(name, f"{name} must be text.")
    text = value.strip() if name in _MULTILINE else " ".join(value.split())
    if required and not text:
        raise GoalError(name, f"{name} is required.")
    if len(text) > limit:
        raise GoalError(name, f"{name} is too long (at most {limit} characters).")
    return text


def _moment(value: Any) -> str:
    if not isinstance(value, str) or not MOMENT.fullmatch(value):
        raise GoalError("on", 'on must be "YYYY-MM-DD" or "YYYY-MM-DD HH:MM".')
    try:
        if len(value) > 10:
            datetime.strptime(value, "%Y-%m-%d %H:%M")
        else:
            date.fromisoformat(value)
    except ValueError as exc:
        raise GoalError("on", "on is not a real date.") from exc
    return value


def validate_step(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise GoalError("steps", "A step is an object.")
    return {
        "title": _text(raw.get("title"), "title", STEP_TITLE_LIMIT, required=True),
        "on": _moment(raw.get("on")),
        "details": _text(raw.get("details"), "details", DETAILS_LIMIT),
    }


def validate_plan(raw: Any, current: dict[str, Any] | None = None) -> dict[str, Any]:
    """A plan's own fields from a body. On an update what is not sent stays; ``steps`` (when
    sent) is the list of drafts wanted: steps already validated or done are kept as they are,
    whatever the body says of them, and a draft left out is dropped."""
    if not isinstance(raw, dict):
        raise GoalError("body", "A project is an object.")
    merged = {**(current or {}), **{k: v for k, v in raw.items() if k in _PLAN_FIELDS}}
    space = merged.get("space")
    if space is not None and space not in SPACES:
        raise GoalError("space", f"space must be one of: {', '.join(SPACES)}.")
    fields: dict[str, Any] = {
        "title": _text(merged.get("title"), "title", TITLE_LIMIT, required=True),
        "notes": _text(merged.get("notes"), "notes", NOTES_LIMIT),
        "space": space,
    }
    kept = [s for s in (current or {}).get("steps", []) if s["state"] != "draft"]
    drafts: list[dict[str, Any]] = []
    if "steps" in raw or current is None:
        sent = raw.get("steps") or []
        if not isinstance(sent, list):
            raise GoalError("steps", "steps must be a list.")
        known = {s["id"]: s for s in (current or {}).get("steps", [])}
        for item in sent:
            if (
                isinstance(item, dict)
                and item.get("id") in known
                and (known[item["id"]]["state"] != "draft")
            ):
                continue
            step = validate_step(item)
            step_id = item.get("id") if isinstance(item, dict) else None
            if step_id not in known:
                step_id = "s" + uuid.uuid4().hex[:8]
            drafts.append({"id": step_id, **step, "state": "draft", "reminder": None})
    else:
        drafts = [s for s in (current or {}).get("steps", []) if s["state"] == "draft"]
    steps = sorted([*kept, *drafts], key=lambda s: (s["on"], s["id"]))
    if len(steps) > MAX_STEPS:
        raise GoalError("steps", f"At most {MAX_STEPS} steps.")
    return {**fields, "steps": steps}


_PLAN_FIELDS = frozenset({"title", "notes", "space", "steps"})


class StepsChanged(GoalError):
    def __init__(self) -> None:
        super().__init__(
            "step_ids",
            "The steps changed since they were shown: nothing was made. Show them again and "
            "ask for a fresh confirmation.",
        )


def step_digest(step: dict[str, Any]) -> str:
    """What the user reads of a step: its title, its day and its details."""
    text = "\0".join((step["title"], step["on"], step["details"]))
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def plan_digest(plan: dict[str, Any]) -> str:
    """What flows from the plan into every reminder: its title, notes and space."""
    text = "\0".join((plan["title"], plan["notes"], plan.get("space") or ""))
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def batch_digest(plan: dict[str, Any], steps: list[dict[str, Any]]) -> str:
    """The exact set of steps shown, each with what was shown of it, and the plan's own
    fields that go into their reminders."""
    text = "\n".join([plan_digest(plan), *sorted(f"{s['id']}:{step_digest(s)}" for s in steps)])
    return hashlib.sha256(text.encode()).hexdigest()[:32]


def plan_view(plan: dict[str, Any]) -> dict[str, Any]:
    """A plan as the apps read it: the stored fields, each step's digest (what an app sends
    back with the go) and how far along it is."""
    steps = plan["steps"]
    return {
        **plan,
        "steps": [{**s, "digest": step_digest(s)} for s in steps],
        "kind": "plan",
        "digest": plan_digest(plan),
        "progress": {
            "steps": len(steps),
            "drafts": sum(s["state"] == "draft" for s in steps),
            "validated": sum(s["state"] == "validated" for s in steps),
            "done": sum(s["state"] == "done" for s in steps),
            "next": next((s["on"] for s in steps if s["state"] != "done"), None),
        },
    }


@dataclass
class PlanStore:
    """The plans, in ``projects.json``. A step turns into a reminder through ``reminders``,
    set once the notes repository the reminders live in is there."""

    directory: Path
    reminders: MakeReminder | None = None
    on_changed: list[Callable[[], None]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.directory = Path(self.directory)

    @property
    def _file(self) -> Path:
        return self.directory / "projects.json"

    def plans(self) -> list[dict[str, Any]]:
        try:
            data = json.loads(self._file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as exc:
            log.warning("Projects %s unreadable (%s): none shown", self._file, exc)
            return []
        return [p for p in data if isinstance(p, dict) and PLAN_ID.match(str(p.get("id")))]

    def get(self, plan_id: str) -> dict[str, Any] | None:
        return next((p for p in self.plans() if p["id"] == plan_id), None)

    def _save(self, plans: list[dict[str, Any]]) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        tmp = self._file.with_suffix(".tmp")
        tmp.write_text(json.dumps(plans, ensure_ascii=False, indent=1), encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(self._file)
        for callback in self.on_changed:
            try:
                callback()
            except Exception:
                log.exception("a projects listener failed")

    def add(self, fields: dict[str, Any]) -> dict[str, Any]:
        plans = self.plans()
        if len(plans) >= MAX_PLANS:
            raise GoalError("body", f"At most {MAX_PLANS} plans.")
        plan = {
            "id": "p" + uuid.uuid4().hex[:12],
            **fields,
            "created_at": _now(),
            "updated_at": _now(),
        }
        self._save([*plans, plan])
        return plan

    def update(self, plan_id: str, fields: dict[str, Any]) -> dict[str, Any] | None:
        plans = self.plans()
        for i, plan in enumerate(plans):
            if plan["id"] == plan_id:
                plans[i] = {**plan, **fields, "updated_at": _now()}
                self._save(plans)
                return plans[i]
        return None

    def delete(self, plan_id: str) -> bool:
        plans = self.plans()
        kept = [p for p in plans if p["id"] != plan_id]
        if len(kept) == len(plans):
            return False
        self._save(kept)
        return True

    def drafts_of(self, plan: dict[str, Any], step_ids: list[str] | None) -> list[dict[str, Any]]:
        """The draft steps named, or every draft when ``step_ids`` is None (resolved here, so
        a caller can show and pin the explicit list)."""
        wanted = set(step_ids) if step_ids is not None else None
        if wanted is not None and not wanted <= {s["id"] for s in plan["steps"]}:
            raise GoalError("step_ids", "One of the steps is not in this project.")
        return [
            s
            for s in plan["steps"]
            if s["state"] == "draft" and (wanted is None or s["id"] in wanted)
        ]

    async def validate(
        self,
        plan_id: str,
        step_ids: list[str] | None,
        *,
        digests: dict[str, str] | None = None,
        approved: str | None = None,
        plan_checked: str | None = None,
        implicit_all: bool = False,
    ) -> dict[str, Any] | None:
        """The drafts named become reminders, one each, and are marked validated. A step is
        marked as soon as its reminder is written, so a failure halfway leaves the rest as
        drafts to validate again, never a reminder twice.

        What the user saw binds the go: ``digests`` (step id to ``step_digest``, from the app)
        and ``approved`` (``batch_digest`` of the steps parked in the chat) are checked first,
        and any change since refuses it with ``StepsChanged``. Without ``implicit_all`` the ids
        must be sent: "all the drafts" is never taken on the server's own reading."""
        plan = self.get(plan_id)
        if plan is None:
            return None
        if self.reminders is None:
            raise GoalError("body", "No notes repository holds the reminders on this server.")
        if step_ids is None and not implicit_all:
            raise GoalError("step_ids", "step_ids is required: name the steps to validate.")
        todo = self.drafts_of(plan, step_ids)
        if not todo:
            raise GoalError("step_ids", "No draft step to validate.")
        if digests is not None and any(digests.get(s["id"]) != step_digest(s) for s in todo):
            raise StepsChanged()
        if approved is not None and batch_digest(plan, todo) != approved:
            raise StepsChanged()
        if plan_checked is not None and plan_checked != plan_digest(plan):
            raise StepsChanged()
        for step in todo:
            details = "\n\n".join(x for x in (step["details"], plan["notes"]) if x)
            made = await self.reminders(
                step["title"], step["on"], details or step["title"], plan["title"], plan["space"]
            )
            step.update(state="validated", reminder=made)
            self.update(plan_id, {"steps": plan["steps"]})
        return self.get(plan_id)

    def finish_step(self, plan_id: str, step_id: str, done: bool = True) -> dict[str, Any] | None:
        plan = self.get(plan_id)
        if plan is None:
            return None
        step = next((s for s in plan["steps"] if s["id"] == step_id), None)
        if step is None or step["state"] == "draft":
            raise GoalError("step", "Only a validated step can be marked done.")
        step["state"] = "done" if done else "validated"
        return self.update(plan_id, {"steps": plan["steps"]})
