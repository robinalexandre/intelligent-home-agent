"""Long-term goals and the week's activity (docs/goals.md): the few goals the user sets
(sessions, steps, active minutes, a weight or body fat, days with meals noted), each over a
week, a month or a year, kept in ``goals.json`` and measured against data the server already
reads: the sport sessions of every source (tools/workouts.py), Withings' daily activity and
measures, and the food journal.

Progress is computed when asked, never stored. A figure a source cannot give is ``None``,
and a goal with no figure is ``unknown``: the assistant never says it is behind on nothing.
"""

from __future__ import annotations

import asyncio
import calendar
import json
import logging
import os
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from lineup_agent.tools.base import ToolError
from lineup_agent.tools.workouts import Workout, WorkoutSource, merge

if TYPE_CHECKING:
    from lineup_agent.apple_health import HealthStore
    from lineup_agent.meals import MealStore
    from lineup_agent.tools.withings import Withings

log = logging.getLogger(__name__)

PERIODS = ("week", "month", "year")
# metric -> (unit, low, high, body): a body metric has no period, a target to reach.
METRICS: dict[str, tuple[str, float, float, bool]] = {
    "sessions": ("sessions", 1, 1000, False),
    "steps": ("steps a day", 500, 100_000, False),
    "active_minutes": ("minutes", 5, 100_000, False),
    "meal_days": ("days", 1, 366, False),
    "weight_kg": ("kg", 20, 400, True),
    "fat_percent": ("%", 3, 70, True),
}
# A goal that is an average over the period, not a count to reach.
AVERAGED = frozenset({"steps"})
MAX_GOALS = 20
LABEL_LIMIT = 80
# Behind means this far under the pace of the period, once enough of it has gone.
BEHIND_PACE = 0.6
BEHIND_AFTER = 0.4
BEHIND_AVERAGE = 0.7
BODY_LOOKBACK_DAYS = 90
ID = re.compile(r"^g[0-9a-f]{12}$")


class GoalError(ValueError):
    def __init__(self, field_name: str, detail: str) -> None:
        super().__init__(detail)
        self.field = field_name


def _number(value: Any, name: str, low: float, high: float) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise GoalError(name, f"{name} must be a number.")
    if not low <= value <= high:
        raise GoalError(name, f"{name} must be between {low:g} and {high:g}.")
    return round(float(value), 1)


def validate_goal(raw: Any, current: dict[str, Any] | None = None) -> dict[str, Any]:
    """The goal's own fields from a body: on an update, what is not sent stays."""
    if not isinstance(raw, dict):
        raise GoalError("body", "A goal is an object.")
    merged = {**(current or {}), **{k: v for k, v in raw.items() if k in _FIELDS}}
    metric = merged.get("metric")
    if metric not in METRICS:
        raise GoalError("metric", f"metric must be one of {', '.join(METRICS)}.")
    if current is not None and metric != current["metric"]:
        raise GoalError("metric", "A goal's metric cannot change: make another goal.")
    _, low, high, body = METRICS[metric]
    period = merged.get("period")
    if body:
        if period is not None:
            raise GoalError("period", f"{metric} is a target to reach: it has no period.")
    elif period not in PERIODS:
        raise GoalError("period", f"period must be one of {', '.join(PERIODS)}.")
    label = merged.get("label")
    if label is not None:
        if not isinstance(label, str):
            raise GoalError("label", "label must be text.")
        label = " ".join(label.split())[:LABEL_LIMIT] or None
    target = _number(merged.get("target"), "target", low, high)
    if metric in ("sessions", "active_minutes", "meal_days", "steps"):
        target = float(round(target))
    return {"metric": metric, "period": period, "target": target, "label": label}


_FIELDS = frozenset({"metric", "period", "target", "label"})


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class GoalStore:
    directory: Path
    on_changed: list[Callable[[], None]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.directory = Path(self.directory)

    @property
    def _file(self) -> Path:
        return self.directory / "goals.json"

    def goals(self) -> list[dict[str, Any]]:
        try:
            data = json.loads(self._file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as exc:
            log.warning("Goals %s unreadable (%s): none shown", self._file, exc)
            return []
        return [g for g in data if isinstance(g, dict) and ID.match(str(g.get("id")))]

    def get(self, goal_id: str) -> dict[str, Any] | None:
        return next((g for g in self.goals() if g["id"] == goal_id), None)

    def _save(self, goals: list[dict[str, Any]]) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        tmp = self._file.with_suffix(".tmp")
        tmp.write_text(json.dumps(goals, ensure_ascii=False, indent=1), encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(self._file)
        for callback in self.on_changed:
            try:
                callback()
            except Exception:
                log.exception("a goals listener failed")

    def add(self, fields: dict[str, Any], start: float | None = None) -> dict[str, Any]:
        goals = self.goals()
        if len(goals) >= MAX_GOALS:
            raise GoalError("body", f"At most {MAX_GOALS} goals.")
        goal = {
            "id": "g" + uuid.uuid4().hex[:12],
            **fields,
            "start": start,
            "created_at": _now(),
            "updated_at": _now(),
        }
        self._save([*goals, goal])
        return goal

    def update(self, goal_id: str, fields: dict[str, Any]) -> dict[str, Any] | None:
        goals = self.goals()
        for i, goal in enumerate(goals):
            if goal["id"] == goal_id:
                goals[i] = {**goal, **fields, "updated_at": _now()}
                self._save(goals)
                return goals[i]
        return None

    def delete(self, goal_id: str) -> bool:
        goals = self.goals()
        kept = [g for g in goals if g["id"] != goal_id]
        if len(kept) == len(goals):
            return False
        self._save(kept)
        return True


# --- The period -----------------------------------------------------------------------------


def period_bounds(period: str, today: date) -> tuple[date, date]:
    """The first and last day of the week (Monday on), month or year ``today`` is in."""
    if period == "week":
        first = today - timedelta(days=today.weekday())
        return first, first + timedelta(days=6)
    if period == "month":
        last = calendar.monthrange(today.year, today.month)[1]
        return today.replace(day=1), today.replace(day=last)
    return date(today.year, 1, 1), date(today.year, 12, 31)


def elapsed_share(first: date, last: date, today: date) -> float:
    days = (last - first).days + 1
    return min(max(((today - first).days + 1) / days, 0.0), 1.0)


# --- Where the figures come from --------------------------------------------------------------


@dataclass
class GoalSources:
    """What goals are measured against. Each part may be missing: a goal over it is
    ``unknown``. ``meals`` is read at the moment, the food journal can be switched."""

    timezone: str
    workouts: list[WorkoutSource] = field(default_factory=list)
    withings: Withings | None = None
    meals: Callable[[], MealStore | None] = lambda: None
    health: HealthStore | None = None

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    def today(self) -> date:
        return datetime.now(self.tz).date()

    def available(self) -> dict[str, bool]:
        """What can be measured now, for the app to say what a goal could use."""
        can_sessions = bool(self.workouts)
        return {
            "sessions": can_sessions,
            "steps": self.withings is not None or self.health is not None,
            "active_minutes": self.withings is not None or can_sessions,
            "meal_days": self.meals() is not None,
            "weight_kg": self.withings is not None or self.health is not None,
            "fat_percent": self.withings is not None,
        }

    async def sessions(self, first: date, last: date) -> list[Workout] | None:
        if not self.workouts:
            return None
        since = datetime.combine(first, datetime.min.time(), self.tz)
        until = min(datetime.combine(last, datetime.max.time(), self.tz), datetime.now(self.tz))

        async def read(source: WorkoutSource) -> list[Workout] | None:
            try:
                return await source.sessions(since, until)
            except ToolError as exc:
                log.warning("Goals: %s unavailable: %s", source.name, exc)
                return None

        found = [
            r for r in await asyncio.gather(*(read(s) for s in self.workouts)) if r is not None
        ]
        return merge(*found) if found else None

    async def days(self, first: date, last: date) -> dict[str, dict[str, Any]] | None:
        """The daily summaries by day, from Withings and Apple Health merged (a walk both
        count is not added up), or None when neither is connected or reachable."""
        from lineup_agent.apple_health import merge_days

        if self.withings is None and self.health is None:
            return None
        from lineup_agent.tools.withings_health import activity_days

        found: dict[str, dict[str, Any]] | None = None
        if self.withings is not None:
            try:
                found = activity_days(await self.withings.activity(first, last))
            except ToolError as exc:
                log.warning("Goals: the daily activity is unavailable: %s", exc)
        if self.health is not None:
            apple = await asyncio.to_thread(self.health.days, first, last, self.tz)
            found = merge_days(found or {}, apple)
        return found

    async def latest(self, name: str) -> float | None:
        """The user's latest reading of a body measure in the last months."""
        from lineup_agent.apple_health import merge_weigh_ins
        from lineup_agent.tools.withings import MEASURES

        until = datetime.now(UTC)
        since = until - timedelta(days=BODY_LOOKBACK_DAYS)
        readings = []
        if self.withings is not None:
            names = {k: v for k, v in MEASURES.items() if v == name}
            try:
                readings = await self.withings.measures(names, since, until)
            except ToolError as exc:
                log.warning("Goals: the measures are unavailable: %s", exc)
        if self.health is not None and name == "weight_kg":
            readings = merge_weigh_ins(
                readings, await asyncio.to_thread(self.health.weigh_ins, since, until)
            )
        values = [r.values[name] for r in readings if name in r.values]
        return values[-1] if values else None

    def meal_days(self, first: date, last: date) -> int | None:
        store = self.meals()
        if store is None:
            return None
        return len({m["date"] for m in store.between(first.isoformat(), last.isoformat())})


# --- Progress ---------------------------------------------------------------------------------


def _day(workout: Workout, tz: ZoneInfo) -> str:
    return workout.start.astimezone(tz).date().isoformat()


def _status(goal: dict[str, Any], value: float | None, fraction: float, elapsed: float) -> str:
    if value is None:
        return "unknown"
    metric = goal["metric"]
    if metric in AVERAGED:
        return "on_track" if fraction >= BEHIND_AVERAGE else "behind"
    if fraction >= 1:
        return "done"
    if goal["period"] and elapsed >= BEHIND_AFTER and fraction < elapsed * BEHIND_PACE:
        return "behind"
    return "on_track"


def _body(goal: dict[str, Any], value: float | None) -> dict[str, Any]:
    start, target = goal.get("start"), goal["target"]
    if value is None or start is None or start == target:
        done = value is not None and start == target
        return {
            "value": value,
            "fraction": 1.0 if done else None,
            "status": "done" if done else "unknown",
        }
    fraction = (start - value) / (start - target)
    status = "done" if fraction >= 1 else "behind" if fraction < 0 else "on_track"
    return {"value": value, "fraction": round(max(min(fraction, 1.5), -1.0), 3), "status": status}


async def progress(goal: dict[str, Any], sources: GoalSources) -> dict[str, Any]:
    """Where a goal stands: ``value``, ``fraction`` of the target (None when unknown),
    ``status`` (done, on_track, behind, unknown) and, for a period, its bounds and how much
    of it has gone (``elapsed``). ``mention`` is whether the assistant should say it unasked."""
    metric, today = goal["metric"], sources.today()
    if METRICS[metric][3]:
        result = _body(goal, await sources.latest(metric))
        result.update(period=None, mention=result["status"] == "done")
        return {"target": goal["target"], "unit": METRICS[metric][0], **result}
    first, last = period_bounds(goal["period"], today)
    elapsed = elapsed_share(first, last, today)
    value: float | None = None
    if metric == "sessions":
        found = await sources.sessions(first, last)
        value = None if found is None else float(len(found))
    elif metric == "steps":
        days = await sources.days(first, last)
        steps = [d["steps"] for d in (days or {}).values() if d.get("steps")]
        value = round(sum(steps) / len(steps)) if steps else None
    elif metric == "active_minutes":
        value = await _active_minutes(sources, first, last)
    else:
        value = sources.meal_days(first, last)
        value = None if value is None else float(value)
    fraction = None if value is None else round(value / goal["target"], 3)
    status = _status(goal, value, fraction or 0.0, elapsed)
    return {
        "value": value,
        "target": goal["target"],
        "unit": METRICS[metric][0],
        "fraction": fraction,
        "status": status,
        "period": {"first": first.isoformat(), "last": last.isoformat()},
        "elapsed": round(elapsed, 3),
        "mention": status == "behind" or (status == "done" and elapsed < 1),
    }


async def _active_minutes(sources: GoalSources, first: date, last: date) -> float | None:
    days, found = await asyncio.gather(sources.days(first, last), sources.sessions(first, last))
    if days is None and found is None:
        return None
    by_day: dict[str, float] = {}
    for workout in found or []:
        key = _day(workout, sources.tz)
        by_day[key] = by_day.get(key, 0.0) + workout.duration_s / 60
    for key, row in (days or {}).items():
        if row.get("active_minutes") is not None:
            by_day[key] = max(by_day.get(key, 0.0), float(row["active_minutes"]))
    return float(round(sum(by_day.values())))


async def with_progress(goals: list[dict[str, Any]], sources: GoalSources) -> list[dict[str, Any]]:
    results = await asyncio.gather(*(progress(g, sources) for g in goals))
    return [{**goal, "progress": result} for goal, result in zip(goals, results, strict=True)]


async def week_activity(sources: GoalSources) -> dict[str, Any]:
    """This week at a glance, Monday to Sunday: each day's sessions and minutes, steps and
    active minutes. A figure no source gives is ``None``."""
    today = sources.today()
    first, last = period_bounds("week", today)
    found, days = await asyncio.gather(sources.sessions(first, last), sources.days(first, last))
    rows = []
    for offset in range(7):
        day = first + timedelta(days=offset)
        key = day.isoformat()
        mine = [w for w in found or [] if _day(w, sources.tz) == key]
        row = (days or {}).get(key, {})
        rows.append(
            {
                "date": key,
                "future": day > today,
                "sessions": None if found is None else len(mine),
                "minutes": None if found is None else round(sum(w.duration_s for w in mine) / 60),
                "steps": row.get("steps"),
                "active_minutes": row.get("active_minutes"),
            }
        )
    return {
        "first": first.isoformat(),
        "last": last.isoformat(),
        "today": today.isoformat(),
        "sessions": None if found is None else len(found),
        "days": rows,
    }
