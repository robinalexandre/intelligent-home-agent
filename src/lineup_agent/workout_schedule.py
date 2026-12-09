"""The days and times the user plans their workout sessions (docs/guides.md, docs/hub-api.md
§9.1): "every Tuesday at 14:00". The app offers the next session on Aujourd'hui only around
a planned one, from ``WINDOW_BEFORE`` before it until the end of that day, or until a
session is logged for it. Nothing planned: the session is started from Sport, never offered
on Aujourd'hui.

A session logged on a planned day counts for the planned time nearest to it that day, so a
morning session leaves the evening one still to do.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

MAX_SLOTS = 14
WINDOW_BEFORE = timedelta(hours=2)
# A window is looked for from yesterday (a slot just after midnight opens the day before)
# to a week ahead, so a weekly slot is always found.
LOOK_BACK_DAYS = 1
LOOK_AHEAD_DAYS = 7
_TIME = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")


class ScheduleError(ValueError):
    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field


@dataclass(frozen=True, order=True)
class Slot:
    """A planned session: ``weekday`` 1 (Monday) to 7 (Sunday), ``time`` "HH:MM" local."""

    weekday: int
    time: str

    def json(self) -> dict[str, Any]:
        return {"weekday": self.weekday, "time": self.time}

    @property
    def minutes(self) -> int:
        hours, minutes = self.time.split(":")
        return int(hours) * 60 + int(minutes)


def check_slots(value: Any) -> list[Slot]:
    """The slots the app sent, checked, without duplicates, in the week's order."""
    if not isinstance(value, list):
        raise ScheduleError("slots", "slots must be a list of {weekday, time}.")
    slots: set[Slot] = set()
    for i, raw in enumerate(value):
        at = f"slots[{i}]"
        if not isinstance(raw, dict):
            raise ScheduleError(at, f"{at} must be an object with weekday and time.")
        weekday = raw.get("weekday")
        if isinstance(weekday, bool) or not isinstance(weekday, int) or not 1 <= weekday <= 7:
            raise ScheduleError(f"{at}.weekday", f"{at}.weekday must be 1 (Monday) to 7 (Sunday).")
        moment = raw.get("time")
        if not isinstance(moment, str) or not _TIME.fullmatch(moment):
            raise ScheduleError(f"{at}.time", f"{at}.time must be HH:MM.")
        slots.add(Slot(weekday, moment))
    if len(slots) > MAX_SLOTS:
        raise ScheduleError("slots", f"At most {MAX_SLOTS} planned sessions.")
    return sorted(slots)


def stored_slots(schedule: dict[str, Any]) -> list[Slot]:
    """The slots as kept; one that can't be read is skipped."""
    slots: set[Slot] = set()
    for raw in schedule.get("slots") or []:
        try:
            slots.update(check_slots([raw]))
        except ScheduleError:
            continue
    return sorted(slots)


def zone_of(schedule: dict[str, Any], default: str) -> ZoneInfo:
    for name in (schedule.get("tz"), default, "UTC"):
        try:
            return ZoneInfo(str(name))
        except (ZoneInfoNotFoundError, ValueError):
            continue
    return ZoneInfo("UTC")


def _instant(moment: datetime) -> str:
    return moment.astimezone(UTC).replace(tzinfo=None, microsecond=0).isoformat() + "Z"


def _minutes(text: Any) -> int | None:
    if not isinstance(text, str) or not _TIME.fullmatch(text):
        return None
    return int(text[:2]) * 60 + int(text[3:])


def _done(slots: list[Slot], day: str, logs: list[dict[str, Any]]) -> set[Slot]:
    """The slots of a day a logged session counts for: each session, the nearest slot."""
    done: set[Slot] = set()
    for log in logs:
        if log.get("day") != day or not slots:
            continue
        at = _minutes(log.get("time"))
        nearest = slots[0] if at is None else min(slots, key=lambda s: abs(s.minutes - at))
        done.add(nearest)
    return done


def window(
    slots: list[Slot], zone: ZoneInfo, now: datetime, logs: list[dict[str, Any]]
) -> dict[str, Any] | None:
    """The window of the planned session that is open now, else of the next one: from
    ``WINDOW_BEFORE`` before it to the end of its day, a slot already done left out."""
    if not slots:
        return None
    today = now.astimezone(zone).date()
    found: tuple[datetime, dict[str, Any]] | None = None
    for offset in range(-LOOK_BACK_DAYS, LOOK_AHEAD_DAYS + 1):
        day = today + timedelta(days=offset)
        of_day = [slot for slot in slots if slot.weekday == day.isoweekday()]
        done = _done(of_day, day.isoformat(), logs)
        for slot in of_day:
            if slot in done:
                continue
            planned = datetime.combine(day, time.fromisoformat(slot.time), tzinfo=zone)
            opens = planned.astimezone(UTC) - WINDOW_BEFORE
            closes = datetime.combine(day + timedelta(days=1), time(), tzinfo=zone).astimezone(UTC)
            if closes <= now:
                continue
            if found is None or opens < found[0]:
                found = (
                    opens,
                    {
                        "day": day.isoformat(),
                        **slot.json(),
                        "from": _instant(opens),
                        "until": _instant(closes),
                    },
                )
    return found[1] if found else None


def first_day(now: datetime, zone: ZoneInfo) -> date:
    return now.astimezone(zone).date() - timedelta(days=LOOK_BACK_DAYS)


def last_day(now: datetime, zone: ZoneInfo) -> date:
    return now.astimezone(zone).date() + timedelta(days=LOOK_AHEAD_DAYS)


def schedule_out(store: Any, now: datetime) -> dict[str, Any]:
    """``WorkoutSchedule`` (docs/hub-api.md §9.1) of a ``GuideStore``: the slots, their zone
    and the window open now or next."""
    kept = store.schedule()
    slots = stored_slots(kept)
    zone = zone_of(kept, store.timezone)
    logs = (
        store.logs_between(first_day(now, zone).isoformat(), last_day(now, zone).isoformat())
        if slots
        else []
    )
    return {
        "slots": [slot.json() for slot in slots],
        "tz": zone.key,
        "window": window(slots, zone, now, logs),
    }
