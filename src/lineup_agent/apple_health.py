"""What the Lineup app reads from Apple Health on the user's phone and sends to their own
server (docs/apple-health.md): steps, workouts, sleep, heart rate, resting heart rate, heart
rate variability, weight and active energy, each type only once the user ticked it in the app.

A sample is kept once under the id the app gives it (the HealthKit sample's UUID; an hourly
total of steps or active energy, which HealthKit counts across the iPhone and the watch
without counting a walk twice, has an id made of its type and its hour), so sending it again
only overwrites it. The values are never logged. Every reader below gives the same shapes the
Withings tools give, so the assistant's tools merge the two without counting a walk twice.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
import sqlite3
import threading
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from lineup_agent.tools.withings import WeighIn
from lineup_agent.tools.workouts import Workout

DB_FILE = "apple-health.sqlite"
MAX_BATCH = 500
ID = re.compile(r"^[A-Za-z0-9:_.-]{1,100}$")
SPORT = re.compile(r"^[a-z][a-z0-9 ]{0,39}$")
# type -> (unit, lowest, highest) of one sample's value.
QUANTITIES: dict[str, tuple[str, float, float]] = {
    # An hourly total, as HealthKit counts it across the user's devices.
    "steps": ("count", 0, 100_000),
    "active_energy": ("kcal", 0, 20_000),
    # An hourly average.
    "heart_rate": ("bpm", 20, 260),
    "resting_heart_rate": ("bpm", 20, 200),
    "hrv": ("ms", 1, 1000),
    "weight": ("kg", 20, 500),
}
TYPES = (*QUANTITIES, "sleep", "workout")
STAGES = ("in_bed", "awake", "asleep", "core", "deep", "rem")
ASLEEP = frozenset({"asleep", "core", "deep", "rem"})
MAX_SPAN = timedelta(hours=48)
OLDEST = datetime(2000, 1, 1, tzinfo=UTC)
# Two sleeps this close are one night.
SAME_NIGHT_GAP = timedelta(minutes=90)
# An Apple Health weight is the weigh-in a Withings scale already gave when it is this close
# to it in time and in kilos (Health Mate writes its weigh-ins to Apple Health).
SAME_WEIGH_IN = (timedelta(minutes=30), 0.3)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS samples (
    id TEXT PRIMARY KEY,
    type TEXT NOT NULL,
    start INTEGER NOT NULL,
    end INTEGER NOT NULL,
    value REAL,
    stage TEXT,
    sport TEXT,
    calories_kcal REAL,
    distance_km REAL,
    heart_rate_avg_bpm REAL,
    received INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS samples_by_type ON samples (type, start);
"""


class HealthError(ValueError):
    def __init__(self, field: str, detail: str) -> None:
        super().__init__(detail)
        self.field = field


def _instant(value: Any, field: str) -> datetime:
    if not isinstance(value, str):
        raise HealthError(field, f"{field} must be an ISO 8601 instant with its offset.")
    try:
        moment = datetime.fromisoformat(value)
    except ValueError as exc:
        raise HealthError(field, f"{field} must be an ISO 8601 instant with its offset.") from exc
    if moment.tzinfo is None:
        raise HealthError(field, f"{field} must carry its offset (Z or +hh:mm).")
    return moment.astimezone(UTC)


def _figure(raw: dict[str, Any], key: str, field: str, low: float, high: float) -> float | None:
    value = raw.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float) or not low <= value <= high:
        raise HealthError(field, f"{field} must be a number from {low:g} to {high:g}, or null.")
    return float(value)


def validate_sample(raw: Any, at: str, now: datetime | None = None) -> dict[str, Any]:
    """One sample of an upload, as the store keeps it; ``at`` names it in an error."""
    if not isinstance(raw, dict):
        raise HealthError(at, f"{at} must be an object.")
    sample_id = raw.get("id")
    if not isinstance(sample_id, str) or not ID.fullmatch(sample_id):
        raise HealthError(f"{at}.id", f"{at}.id must be 1 to 100 letters, digits, : _ . or -.")
    kind = raw.get("type")
    if kind not in TYPES:
        raise HealthError(f"{at}.type", f"{at}.type must be one of {', '.join(TYPES)}.")
    start, end = _instant(raw.get("start"), f"{at}.start"), _instant(raw.get("end"), f"{at}.end")
    now = now or datetime.now(UTC)
    if start < OLDEST or end > now + timedelta(days=1):
        raise HealthError(f"{at}.start", f"{at}.start and {at}.end must be real moments.")
    if end < start or end - start > MAX_SPAN:
        raise HealthError(f"{at}.end", f"{at}.end must be after {at}.start, within 48 hours.")
    sample: dict[str, Any] = {
        "id": sample_id,
        "type": kind,
        "start": int(start.timestamp()),
        "end": int(end.timestamp()),
        "value": None,
        "stage": None,
        "sport": None,
        "calories_kcal": None,
        "distance_km": None,
        "heart_rate_avg_bpm": None,
    }
    if kind in QUANTITIES:
        _, low, high = QUANTITIES[kind]
        value = _figure(raw, "value", f"{at}.value", low, high)
        if value is None:
            raise HealthError(f"{at}.value", f"{at}.value is needed for {kind}.")
        sample["value"] = value
    elif kind == "sleep":
        if raw.get("stage") not in STAGES:
            raise HealthError(f"{at}.stage", f"{at}.stage must be one of {', '.join(STAGES)}.")
        sample["stage"] = raw["stage"]
    else:
        sport = raw.get("sport", "other")
        if not isinstance(sport, str) or not SPORT.fullmatch(sport):
            raise HealthError(f"{at}.sport", f"{at}.sport must be a short lowercase name.")
        sample["sport"] = sport
        sample["calories_kcal"] = _figure(raw, "calories_kcal", f"{at}.calories_kcal", 0, 50_000)
        sample["distance_km"] = _figure(raw, "distance_km", f"{at}.distance_km", 0, 5000)
        sample["heart_rate_avg_bpm"] = _figure(
            raw, "heart_rate_avg_bpm", f"{at}.heart_rate_avg_bpm", 20, 260
        )
    return sample


def validate_batch(body: dict[str, Any], now: datetime | None = None) -> list[dict[str, Any]]:
    samples = body.get("samples")
    if not isinstance(samples, list) or not samples:
        raise HealthError("samples", "samples must be a list of one to 500 samples.")
    if len(samples) > MAX_BATCH:
        raise HealthError("samples", f"samples holds at most {MAX_BATCH} samples.")
    return [validate_sample(raw, f"samples[{i}]", now) for i, raw in enumerate(samples)]


def validate_ids(body: dict[str, Any]) -> list[str]:
    ids = body.get("ids")
    if not isinstance(ids, list) or not ids or len(ids) > MAX_BATCH:
        raise HealthError("ids", f"ids must be a list of one to {MAX_BATCH} ids.")
    for i, sample_id in enumerate(ids):
        if not isinstance(sample_id, str) or not ID.fullmatch(sample_id):
            raise HealthError(f"ids[{i}]", f"ids[{i}] must be a sample id.")
    return ids


def _local(stamp: int, tz: ZoneInfo) -> datetime:
    return datetime.fromtimestamp(stamp, tz=tz)


@dataclass
class HealthStore:
    """The samples on this server, in the hub's folder. Only the figures are kept: no device
    name, no source app, no location."""

    path: Path

    def __post_init__(self) -> None:
        self.path = Path(self.path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        with contextlib.suppress(OSError):
            os.chmod(self.path, 0o600)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(_SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def upsert(self, samples: list[dict[str, Any]]) -> int:
        """Keeps the samples under their ids, replacing a sample sent before."""
        received = int(datetime.now(UTC).timestamp())
        with self._lock:
            self._db.execute("BEGIN")
            try:
                self._db.executemany(
                    "INSERT OR REPLACE INTO samples (id, type, start, end, value, stage, sport, "
                    "calories_kcal, distance_km, heart_rate_avg_bpm, received) VALUES "
                    "(:id, :type, :start, :end, :value, :stage, :sport, :calories_kcal, "
                    ":distance_km, :heart_rate_avg_bpm, :received)",
                    [{**s, "received": received} for s in samples],
                )
                self._db.execute("COMMIT")
            except Exception:
                self._db.execute("ROLLBACK")
                raise
        return len(samples)

    def delete(self, ids: list[str]) -> int:
        """Drops samples the user deleted in Apple Health; ids never sent are ignored."""
        with self._lock:
            cursor = self._db.executemany("DELETE FROM samples WHERE id = ?", [(i,) for i in ids])
            return cursor.rowcount

    def clear(self, kinds: list[str] | None = None) -> int:
        """Forgets everything, or the given types (the user turned them off in the app)."""
        with self._lock:
            if kinds is None:
                return self._db.execute("DELETE FROM samples").rowcount
            return self._db.executemany(
                "DELETE FROM samples WHERE type = ?", [(kind,) for kind in kinds]
            ).rowcount

    def status(self) -> dict[str, Any]:
        """For each type held: how many samples and the newest one's end (epoch seconds)."""
        with self._lock:
            rows = self._db.execute(
                "SELECT type, COUNT(*), MAX(end), MAX(received) FROM samples GROUP BY type"
            ).fetchall()
        return {
            kind: {"samples": count, "latest_end": latest, "received_at": received}
            for kind, count, latest, received in rows
        }

    def _rows(self, kind: str, since: datetime, until: datetime) -> list[sqlite3.Row]:
        with self._lock:
            self._db.row_factory = sqlite3.Row
            try:
                return self._db.execute(
                    "SELECT * FROM samples WHERE type = ? AND start >= ? AND start <= ? "
                    "ORDER BY start",
                    (kind, int(since.timestamp()), int(until.timestamp())),
                ).fetchall()
            finally:
                self._db.row_factory = None

    # --- What the tools read, in the shapes Withings gives -------------------------------

    def days(self, first: date, last: date, tz: ZoneInfo) -> dict[str, dict[str, Any]]:
        """Each day's steps and active energy, as the activity summaries of Withings."""
        since = datetime.combine(first, datetime.min.time(), tz)
        until = datetime.combine(last, datetime.max.time(), tz)
        totals: dict[str, dict[str, float]] = defaultdict(dict)
        for kind, key in (("steps", "steps"), ("active_energy", "active_calories_kcal")):
            for row in self._rows(kind, since, until):
                day = _local(row["start"], tz).date().isoformat()
                totals[day][key] = totals[day].get(key, 0.0) + row["value"]
        return {
            day: {"date": day, **{k: round(v) for k, v in values.items()}}
            for day, values in sorted(totals.items())
        }

    def weigh_ins(self, since: datetime, until: datetime) -> list[WeighIn]:
        return [
            WeighIn(datetime.fromtimestamp(r["start"], tz=UTC), {"weight_kg": round(r["value"], 2)})
            for r in self._rows("weight", since, until)
        ]

    def vitals(self, since: datetime, until: datetime) -> list[WeighIn]:
        """Heart rate (hourly averages), resting heart rate and HRV, under names of their own:
        a Withings reading of the heart rate is a spot check, not these."""
        names = {
            "heart_rate": "heart_rate_avg_bpm",
            "resting_heart_rate": "resting_heart_rate_bpm",
            "hrv": "hrv_ms",
        }
        found = [
            WeighIn(datetime.fromtimestamp(r["start"], tz=UTC), {name: round(r["value"], 1)})
            for kind, name in names.items()
            for r in self._rows(kind, since, until)
        ]
        return sorted(found, key=lambda w: w.at)

    def nights(self, first: date, last: date, tz: ZoneInfo) -> list[dict[str, Any]]:
        """The nights ending on those days, built from the sleep samples: overlapping stages
        from two devices count once. Shaped as ``withings_health.night`` gives them."""
        since = datetime.combine(first - timedelta(days=1), datetime.min.time(), tz)
        until = datetime.combine(last, datetime.max.time(), tz)
        rows = self._rows("sleep", since, until)
        sessions: list[list[sqlite3.Row]] = []
        end = 0
        for row in rows:
            if sessions and row["start"] - end <= SAME_NIGHT_GAP.total_seconds():
                sessions[-1].append(row)
            else:
                sessions.append([row])
            end = max(end, row["end"])
        kept: dict[str, dict[str, Any]] = {}
        for session in sessions:
            built = _night(session, tz)
            if built is None or not first.isoformat() <= built["date"] <= last.isoformat():
                continue
            other = kept.get(built["date"])
            if other is None or built["in_bed_minutes"] > other["in_bed_minutes"]:
                kept[built["date"]] = built
        return [kept[day] for day in sorted(kept)]

    def day_line(self, day: str, tz: ZoneInfo) -> str:
        """What the user did on a day, in one line for the meals' advice; empty when Apple
        Health holds nothing of it."""
        first = date.fromisoformat(day)
        figures = self.days(first, first, tz).get(day, {})
        parts = []
        if "steps" in figures:
            parts.append(f"{figures['steps']} steps")
        if "active_calories_kcal" in figures:
            parts.append(f"{figures['active_calories_kcal']} kcal of active energy")
        since = datetime.combine(first, datetime.min.time(), tz)
        sessions = self.workouts(since, since + timedelta(days=1))
        if sessions:
            parts.append(
                "workouts: "
                + ", ".join(f"{s.sport} {round(s.duration_s / 60)} min" for s in sessions)
            )
        return ", ".join(parts)

    def workouts(self, since: datetime, until: datetime) -> list[Workout]:
        return [
            Workout(
                source="apple_health",
                sport=r["sport"] or "other",
                start=datetime.fromtimestamp(r["start"], tz=UTC),
                duration_s=float(r["end"] - r["start"]),
                distance_km=r["distance_km"] or None,
                calories_kcal=r["calories_kcal"] or None,
                heart_rate_avg_bpm=r["heart_rate_avg_bpm"] or None,
                id=r["id"],
            )
            for r in self._rows("workout", since, until)
            if r["end"] > r["start"]
        ]


def _union(spans: list[tuple[int, int]]) -> int:
    """Seconds covered by spans that may overlap."""
    total, reach = 0, 0
    for start, end in sorted(spans):
        start = max(start, reach)
        if end > start:
            total += end - start
            reach = end
    return total


def _night(session: list[sqlite3.Row], tz: ZoneInfo) -> dict[str, Any] | None:
    spans: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for row in session:
        spans[row["stage"]].append((row["start"], row["end"]))
    asleep = _union([s for stage in ASLEEP for s in spans[stage]])
    if not asleep:
        return None
    start = min(row["start"] for row in session)
    end = max(row["end"] for row in session)
    bed, up = _local(start, tz), _local(end, tz)
    minutes = {
        key: round(_union(spans[stage]) / 60) or None
        for key, stage in (("light", "core"), ("deep", "deep"), ("rem", "rem"), ("awake", "awake"))
    }
    return {
        "date": up.date().isoformat(),
        "bedtime": bed.strftime("%H:%M"),
        "wake_time": up.strftime("%H:%M"),
        "in_bed_minutes": round((end - start) / 60),
        "asleep_minutes": round(asleep / 60),
        **{f"{key}_minutes": value for key, value in minutes.items() if value is not None},
        "_bed": (bed.hour * 60 + bed.minute - 720) % 1440,
        "_up": up.hour * 60 + up.minute,
    }


# --- Merging with Withings -----------------------------------------------------------------


def merge_days(
    withings: dict[str, dict[str, Any]], apple: dict[str, dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    """One summary per day. Both count the same walk (Health Mate imports Apple Health's
    steps), so a figure is never added up: the larger count stays, and the other source only
    fills what the first lacks."""
    merged: dict[str, dict[str, Any]] = {}
    for day in sorted({*withings, *apple}):
        row = {"date": day, **withings.get(day, {})}
        for key, value in apple.get(day, {}).items():
            if key == "date" or value is None:
                continue
            if key not in row or value > row[key]:
                row[key] = value
        merged[day] = row
    return merged


def merge_nights(
    withings: list[dict[str, Any]], apple: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """One night per day: a Withings tracker's night (it measures more) over the iPhone's or
    the watch's, which only fills a day Withings has none for."""
    by_day = {night["date"]: night for night in apple}
    by_day.update({night["date"]: night for night in withings})
    return [by_day[day] for day in sorted(by_day)]


def merge_weigh_ins(withings: list[WeighIn], apple: list[WeighIn]) -> list[WeighIn]:
    """Withings' weigh-ins, plus Apple Health's that are not the same one: Health Mate writes
    each weigh-in to Apple Health, so a weight close to one of a scale in time and in kilos
    is that weigh-in, not another."""
    gap, kilos = SAME_WEIGH_IN
    extra = [
        a
        for a in apple
        if not any(
            abs(a.at - w.at) <= gap
            and abs(a.values["weight_kg"] - w.values.get("weight_kg", -1e9)) <= kilos
            for w in withings
        )
    ]
    return sorted([*withings, *extra], key=lambda w: w.at)


class AppleHealthWorkouts:
    """The workouts of Apple Health, as a source of ``get_workouts``."""

    name = "apple_health"
    description = "Apple Health on the user's phone (workouts with calories, heart rate, distance)"

    def __init__(self, store: HealthStore) -> None:
        self._store = store

    async def sessions(self, since: datetime, until: datetime) -> list[Workout]:
        return await asyncio.to_thread(self._store.workouts, since, until)
