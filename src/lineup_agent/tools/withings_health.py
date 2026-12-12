"""The user's daily activity, sleep and other health measures from their Withings account
(watch, scale, sleep mat, blood pressure monitor, thermometer), read-only, through the
connection the scale already uses (tools/withings.py).

Like the weigh-ins, it is the user's own data: after it, the request opens no new site of
its own choosing (ToolContext.account_read). Only what the user's devices measure comes
back: a type no device measured is left out, never an error.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, time, timedelta
from statistics import mean
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from lineup_agent.tools.base import Tool, ToolContext, ToolError
from lineup_agent.tools.withings import TREND_DAYS, WeighIn, Withings

if TYPE_CHECKING:
    from lineup_agent.apple_health import HealthStore

MAX_DAYS = 365
MAX_LISTED = 31
# getmeas types beyond the scale's body composition, by the names the tool gives them.
VITALS = {
    9: "diastolic_mmhg",
    10: "systolic_mmhg",
    11: "heart_rate_bpm",
    12: "temperature_c",
    54: "spo2_percent",
    71: "body_temperature_c",
    73: "skin_temperature_c",
    123: "vo2max_ml_min_kg",
    130: "afib_ecg",
    135: "qrs_ms",
    136: "pr_ms",
    137: "qt_ms",
    138: "qtc_ms",
    139: "afib_ppg",
    155: "vascular_age",
}
# What only the Lineup app's Apple Health upload holds (apple_health.py): the heart rate as
# hourly averages, the resting heart rate and the heart rate variability.
APPLE_VITALS = ("heart_rate_avg_bpm", "resting_heart_rate_bpm", "hrv_ms")
AFIB_MEASURES = ("afib_ecg", "afib_ppg")
AFIB_RESULTS = {0: "no atrial fibrillation", 1: "atrial fibrillation", 2: "inconclusive"}
SYNC_NOTE = (
    "Withings only has what the watch or Health Mate synced: an activity still going on "
    "(a walk not finished) shows up once they sync."
)


def sync_note(withings: Withings | None, apple_note: str) -> str:
    return (SYNC_NOTE if withings else "") + apple_note


NO_SLEEP_NOTE = (
    "No night from a Withings sleep tracker in that period. Withings' API only shares the "
    "nights a Withings watch (ScanWatch, Move, Steel HR...) or the Sleep Analyzer mat "
    "recorded, worn or set up and then synced: the nights Health Mate shows from Apple "
    "Health (an Apple Watch, the iPhone) never come through it, unlike the steps and the "
    "workouts. Say so plainly: those nights are in the Health app on the iPhone."
)


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _minutes(seconds: float | None) -> int | None:
    return None if seconds is None else round(seconds / 60)


def _rounded(value: float | None, digits: int = 0) -> float | int | None:
    if value is None:
        return None
    return round(value) if digits == 0 else round(value, digits)


def _kept(values: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in values.items() if v is not None}


def _averages(rows: list[dict[str, Any]], fields: tuple[str, ...]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for field in fields:
        values = [row[field] for row in rows if row.get(field) is not None]
        if values:
            out[f"{field}_avg"] = _rounded(mean(values), 1 if isinstance(values[0], float) else 0)
    return out


def _trend(recent: float | None, before: float | None) -> int | None:
    """The change from before to recent, in percent."""
    if recent is None or not before:
        return None
    return round((recent - before) / before * 100)


# --- Daily activity -----------------------------------------------------------------------


def activity_day(raw: dict[str, Any]) -> dict[str, Any] | None:
    try:
        day = date.fromisoformat(str(raw.get("date")))
    except ValueError:
        return None
    distance = _number(raw.get("distance"))
    return _kept(
        {
            "date": day.isoformat(),
            "steps": _rounded(_number(raw.get("steps"))),
            "distance_km": None if distance is None else round(distance / 1000, 1),
            # Withings' "elevation": the floors climbed.
            "floors": _rounded(_number(raw.get("elevation"))),
            "active_calories_kcal": _rounded(_number(raw.get("calories"))),
            "total_calories_kcal": _rounded(_number(raw.get("totalcalories"))),
            "light_minutes": _minutes(_number(raw.get("soft"))),
            "moderate_minutes": _minutes(_number(raw.get("moderate"))),
            "intense_minutes": _minutes(_number(raw.get("intense"))),
            "active_minutes": _minutes(_number(raw.get("active"))),
            "heart_rate_avg_bpm": _rounded(_number(raw.get("hr_average"))),
            "heart_rate_min_bpm": _rounded(_number(raw.get("hr_min"))),
            "heart_rate_max_bpm": _rounded(_number(raw.get("hr_max"))),
        }
    )


def activity_days(activities: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """One summary per day: when several devices sent one, the one that counted the most
    steps (they count the same walk, never to be added up)."""
    days: dict[str, dict[str, Any]] = {}
    for raw in activities:
        day = activity_day(raw)
        if day is None or len(day) == 1:
            continue
        kept = days.get(day["date"])
        if kept is None or day.get("steps", 0) > kept.get("steps", 0):
            days[day["date"]] = day
    return dict(sorted(days.items()))


def so_far(slices: dict[int, dict[str, Any]], tz: ZoneInfo) -> dict[str, Any] | None:
    """Today's activity from its slices, and until when the watch synced it."""
    if not slices:
        return None
    totals = {"steps": 0.0, "distance": 0.0, "elevation": 0.0, "calories": 0.0}
    for data in slices.values():
        for key in totals:
            totals[key] += _number(data.get(key)) or 0.0
    last = datetime.fromtimestamp(max(slices), tz=tz)
    return {
        "steps": round(totals["steps"]),
        "distance_km": round(totals["distance"] / 1000, 1),
        "floors": round(totals["elevation"]),
        "active_calories_kcal": round(totals["calories"]),
        "synced_until": last.strftime("%H:%M"),
    }


ACTIVITY_AVERAGED = (
    "steps",
    "distance_km",
    "floors",
    "active_calories_kcal",
    "total_calories_kcal",
    "active_minutes",
    "intense_minutes",
    "heart_rate_avg_bpm",
)
ACTIVITY_SUMMED = ("steps", "distance_km", "floors", "active_calories_kcal", "active_minutes")


def _activity_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    totals: dict[str, Any] = {"days_with_data": len(rows)}
    for field in ACTIVITY_SUMMED:
        values = [row[field] for row in rows if row.get(field) is not None]
        if values:
            total = sum(values)
            totals[f"{field}_total"] = round(total, 1) if isinstance(total, float) else total
    return totals


# --- Sleep --------------------------------------------------------------------------------


def night(raw: dict[str, Any], tz: ZoneInfo) -> dict[str, Any] | None:
    data = raw.get("data") if isinstance(raw.get("data"), dict) else {}
    start, end = _number(raw.get("startdate")), _number(raw.get("enddate"))
    if start is None or end is None or end <= start:
        return None
    bed, up = datetime.fromtimestamp(start, tz=tz), datetime.fromtimestamp(end, tz=tz)
    phases = [_number(data.get(k)) for k in ("lightsleepduration", "deepsleepduration")]
    phases.append(_number(data.get("remsleepduration")))
    asleep = _number(data.get("total_sleep_time"))
    if asleep is None and any(p is not None for p in phases):
        asleep = sum(p or 0 for p in phases)
    latency = _number(data.get("sleep_latency"))
    if latency is None:
        latency = _number(data.get("durationtosleep"))
    awake = _number(data.get("waso"))
    if awake is None:
        awake = _number(data.get("wakeupduration"))
    efficiency = _number(data.get("sleep_efficiency"))
    snoring = _number(data.get("snoring"))
    return _kept(
        {
            "date": str(raw.get("date") or up.date().isoformat()),
            "bedtime": bed.strftime("%H:%M"),
            "wake_time": up.strftime("%H:%M"),
            "in_bed_minutes": _minutes(_number(data.get("total_timeinbed")) or end - start),
            "asleep_minutes": _minutes(asleep),
            "minutes_to_fall_asleep": _minutes(latency),
            "wakeups": _rounded(_number(data.get("wakeupcount"))),
            "awake_minutes": _minutes(awake),
            "light_minutes": _minutes(phases[0]),
            "deep_minutes": _minutes(phases[1]),
            "rem_minutes": _minutes(phases[2]),
            "sleep_score": _rounded(_number(data.get("sleep_score"))),
            "efficiency_percent": None if efficiency is None else round(efficiency * 100),
            "heart_rate_avg_bpm": _rounded(_number(data.get("hr_average"))),
            "heart_rate_min_bpm": _rounded(_number(data.get("hr_min"))),
            "heart_rate_max_bpm": _rounded(_number(data.get("hr_max"))),
            "breathing_rate_avg": _rounded(_number(data.get("rr_average"))),
            "breathing_rate_min": _rounded(_number(data.get("rr_min"))),
            "breathing_rate_max": _rounded(_number(data.get("rr_max"))),
            "snoring_minutes": _minutes(snoring) if snoring else None,
            "snoring_episodes": _rounded(_number(data.get("snoringepisodecount"))) or None,
            "apnea_hypopnea_index": _rounded(_number(data.get("apnea_hypopnea_index")), 1),
            "breathing_disturbances": _rounded(
                _number(data.get("breathing_disturbances_intensity"))
            ),
            # For the averages: the bedtime as minutes from noon, so midnight sits in between.
            "_bed": (bed.hour * 60 + bed.minute - 720) % 1440,
            "_up": up.hour * 60 + up.minute,
        }
    )


def nights(series: list[dict[str, Any]], tz: ZoneInfo) -> list[dict[str, Any]]:
    """One night per day, oldest first: the longest sleep ending that day (a nap, or the
    same night from a second device, is left out)."""
    kept: dict[str, dict[str, Any]] = {}
    for raw in series:
        found = night(raw, tz)
        if found is None:
            continue
        other = kept.get(found["date"])
        if other is None or found["in_bed_minutes"] > other["in_bed_minutes"]:
            kept[found["date"]] = found
    return [kept[day] for day in sorted(kept)]


SLEEP_AVERAGED = (
    "asleep_minutes",
    "minutes_to_fall_asleep",
    "wakeups",
    "deep_minutes",
    "rem_minutes",
    "sleep_score",
    "heart_rate_avg_bpm",
    "breathing_rate_avg",
)


def _clock(minutes: float) -> str:
    minutes = round(minutes) % 1440
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _sleep_summary(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not rows:
        return None
    out: dict[str, Any] = {"nights": len(rows), **_averages(rows, SLEEP_AVERAGED)}
    out["bedtime_avg"] = _clock(mean(r["_bed"] for r in rows) + 720)
    out["wake_time_avg"] = _clock(mean(r["_up"] for r in rows))
    return out


def _shown_night(row: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in row.items() if not k.startswith("_")}


# --- Other measures -----------------------------------------------------------------------


def _afib(value: float) -> str:
    return AFIB_RESULTS.get(int(value), f"code {int(value)}")


def vitals_summary(readings: list[WeighIn], now: datetime, tz: ZoneInfo) -> dict[str, Any]:
    """For each type measured: the latest reading, its averages over 7 and 30 days, and its
    range over the period."""
    out: dict[str, Any] = {}
    for name in (*VITALS.values(), *APPLE_VITALS):
        found = [(r.at, r.values[name]) for r in readings if name in r.values]
        if not found:
            continue
        at, value = found[-1]
        entry: dict[str, Any] = {
            "latest": _afib(value) if name in AFIB_MEASURES else value,
            "at": at.astimezone(tz).isoformat(timespec="minutes"),
            "readings": len(found),
        }
        if name in AFIB_MEASURES:
            results: dict[str, int] = {}
            for _, v in found:
                results[_afib(v)] = results.get(_afib(v), 0) + 1
            entry["results"] = results
        else:
            for days in TREND_DAYS:
                recent = [v for t, v in found if t >= now - timedelta(days=days)]
                if recent:
                    entry[f"avg_{days}_days"] = round(mean(recent), 1)
            values = [v for _, v in found]
            entry["min"], entry["max"] = min(values), max(values)
        out[name] = entry
    return out


def ecg_summary(series: list[dict[str, Any]], tz: ZoneInfo) -> dict[str, Any] | None:
    recordings = []
    for raw in series:
        stamp = _number(raw.get("timestamp"))
        ecg = raw.get("ecg") if isinstance(raw.get("ecg"), dict) else {}
        afib = _number(ecg.get("afib"))
        if stamp is None or afib is None:
            continue
        recordings.append(
            _kept(
                {
                    "at": datetime.fromtimestamp(stamp, tz=tz).isoformat(timespec="minutes"),
                    "result": _afib(afib),
                    "heart_rate_bpm": _rounded(_number(raw.get("heart_rate"))),
                }
            )
        )
    if not recordings:
        return None
    recordings.sort(key=lambda r: r["at"])
    results: dict[str, int] = {}
    for r in recordings:
        results[r["result"]] = results.get(r["result"], 0) + 1
    return {"recordings": len(recordings), "results": results, "latest": recordings[-1]}


# --- Tools --------------------------------------------------------------------------------


def _days(args: dict[str, Any], default: int) -> int:
    return min(max(int(args.get("days", default)), 1), MAX_DAYS)


def build_withings_health_tools(
    withings: Withings | None, timezone: str, health: HealthStore | None = None
) -> list[Tool]:
    """The activity, sleep and other measures from Withings and, when the Lineup app sends
    them, from Apple Health (``health``): each tool merges what both hold without counting
    the same walk, night or weigh-in twice (apple_health.py)."""
    from lineup_agent.apple_health import merge_days, merge_nights

    if withings is None and health is None:
        return []
    tz = ZoneInfo(timezone)
    where = (
        "Withings and Apple Health"
        if withings and health
        else "Withings"
        if withings
        else "Apple Health"
    )
    apple_note = (
        " Apple Health's figures are those the Lineup app sent from the phone: only up to its "
        "last sync."
        if health
        else ""
    )
    days_schema = {
        "type": "object",
        "properties": {"days": {"type": "integer", "minimum": 1, "maximum": MAX_DAYS}},
    }

    async def get_daily_activity(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        days = _days(args, 7)
        now = datetime.now(tz)
        today = now.date()
        first = today - timedelta(days=max(days, 2 * TREND_DAYS[0], TREND_DAYS[1]))
        midnight = datetime.combine(today, time(), tz)

        async def intraday() -> dict[int, dict[str, Any]]:
            if withings is None:
                return {}
            try:
                return await withings.intraday(midnight, now)
            except ToolError:
                return {}

        async def daily() -> list[dict[str, Any]]:
            return await withings.activity(first, today) if withings else []

        raw, slices = await asyncio.gather(daily(), intraday())
        ctx.account_read = True
        by_day = activity_days(raw)
        if health is not None:
            by_day = merge_days(by_day, await asyncio.to_thread(health.days, first, today, tz))
        today_row = dict(by_day.get(today.isoformat(), {}))
        live = so_far(slices, tz)
        if live:
            for key in ("steps", "distance_km", "floors", "active_calories_kcal"):
                if live[key] > today_row.get(key, 0):
                    today_row[key] = live[key]
            today_row["synced_until"] = live["synced_until"]
        past = [row for day, row in by_day.items() if day < today.isoformat()]

        def complete_days(n: int, skip: int = 0) -> list[dict[str, Any]]:
            start = (today - timedelta(days=n + skip)).isoformat()
            end = (today - timedelta(days=skip)).isoformat()
            return [row for row in past if start <= row["date"] < end]

        averages = {
            f"last_{n}_days": _averages(complete_days(n), ACTIVITY_AVERAGED) for n in TREND_DAYS
        }
        week = averages["last_7_days"].get("steps_avg")
        result: dict[str, Any] = {
            "today": {"date": today.isoformat(), **today_row} if today_row else None,
            "period": {
                "from": (today - timedelta(days=days - 1)).isoformat(),
                "to": today.isoformat(),
                **_activity_summary(
                    [
                        *[
                            r
                            for r in past
                            if r["date"] > (today - timedelta(days=days)).isoformat()
                        ],
                        *([today_row] if today_row else []),
                    ]
                ),
            },
            "daily_averages": averages,
            "steps_trend_percent": {
                "last_7_vs_previous_7_days": _trend(
                    week, _averages(complete_days(7, 7), ("steps",)).get("steps_avg")
                ),
                "last_7_vs_last_30_days": _trend(week, averages["last_30_days"].get("steps_avg")),
            },
            "by_day": [
                row for row in past if row["date"] > (today - timedelta(days=days)).isoformat()
            ][-MAX_LISTED:],
            "note": "Averages count complete days only (today is still going on). "
            + sync_note(withings, apple_note),
        }
        if not by_day and not live:
            result["note"] = "No activity in that period. " + sync_note(withings, apple_note)
        return result

    async def get_sleep(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        days = _days(args, 7)
        today = datetime.now(tz).date()
        first = today - timedelta(days=max(days, TREND_DAYS[1]) - 1)
        found = nights(await withings.sleep(first, today), tz) if withings else []
        if health is not None:
            found = merge_nights(found, await asyncio.to_thread(health.nights, first, today, tz))
        ctx.account_read = True
        if not found:
            return {
                "nights": 0,
                "note": (
                    "No night in that period: the Lineup app sends none from Apple Health yet "
                    "(sleep is off in its Health settings, or nothing was synced)."
                    if withings is None
                    else NO_SLEEP_NOTE
                ),
            }

        def since(n: int) -> list[dict[str, Any]]:
            start = (today - timedelta(days=n - 1)).isoformat()
            return [row for row in found if row["date"] >= start]

        averages = {f"last_{n}_days": _sleep_summary(since(n)) for n in TREND_DAYS}
        return {
            "last_night": _shown_night(found[-1]),
            "period": {
                "from": (today - timedelta(days=days - 1)).isoformat(),
                "to": today.isoformat(),
                **(_sleep_summary(since(days)) or {"nights": 0}),
            },
            "averages": averages,
            "nights": [_shown_night(row) for row in since(days)][-MAX_LISTED:],
        }

    async def get_health_measures(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        days = _days(args, 30)
        now = datetime.now(tz)
        since = now - timedelta(days=max(days, TREND_DAYS[1]))
        unavailable: dict[str, str] = {}

        async def ecgs() -> list[dict[str, Any]]:
            if withings is None:
                return []
            try:
                return await withings.ecgs(now - timedelta(days=days), now)
            except ToolError as exc:
                unavailable["ecg"] = str(exc)
                return []

        async def measures() -> list[WeighIn]:
            return await withings.measures(VITALS, since, now) if withings else []

        readings, recordings = await asyncio.gather(measures(), ecgs())
        if health is not None:
            readings = sorted(
                [*readings, *await asyncio.to_thread(health.vitals, since, now)],
                key=lambda r: r.at,
            )
        ctx.account_read = True
        shown = [r for r in readings if r.at >= now - timedelta(days=days)]
        result: dict[str, Any] = {"measures": vitals_summary(shown, now, tz)}
        ecg = ecg_summary(recordings, tz)
        if ecg:
            result["ecg"] = ecg
        if unavailable:
            result["unavailable"] = unavailable
        if not result["measures"] and not ecg:
            result["note"] = "No such measure in that period: the user's devices may not take any."
        return result

    return [
        Tool(
            name="get_daily_activity",
            description=(
                f"The user's daily activity from {where} (their watch and phone; a walk both "
                "count is given once): today so far (steps, distance, floors, active "
                "calories, and until when it was synced), the period's totals (days, 7 by "
                "default, ending today), the daily averages over the last 7 and 30 complete "
                "days (steps, distance, floors, active and total calories, active and "
                "intense minutes, heart rate), the steps' trend, and each past day of the "
                "period. After it, no new site opens in this request."
            ),
            input_schema=days_schema,
            handler=get_daily_activity,
        ),
        Tool(
            name="get_sleep",
            description=(
                f"The user's sleep from {where} (a Withings watch or sleep mat's night wins "
                "over Apple Health's for the same day; Withings never shares the nights "
                "Health Mate imports from Apple Health): last night (bedtime, "
                "wake time, time asleep, time to fall asleep, wakeups, light, deep and REM "
                "sleep, sleep score, heart and breathing rate, snoring and apnea when "
                "measured), the period's averages (days, 7 by default, ending today), the "
                "averages over 7 and 30 days, and each night of the period. After it, no new "
                "site opens in this request."
            ),
            input_schema=days_schema,
            handler=get_sleep,
        ),
        Tool(
            name="get_health_measures",
            description=(
                f"The user's other health measures from {where}, only those their devices "
                "take: heart rate, blood pressure, SpO2, temperature, VO2max, ECG intervals, "
                "atrial fibrillation results, vascular age, and from Apple Health the "
                "heart rate (hourly averages), resting heart rate and heart rate variability "
                "(HRV); for each, the latest reading, "
                "the averages over 7 and 30 days and the range; plus the ECG recordings. "
                "days: the period ending now, 30 by default. After it, no new site opens in "
                "this request."
            ),
            input_schema=days_schema,
            handler=get_health_measures,
        ),
    ]
