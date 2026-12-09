"""The guides: workout programmes, recipes and other step-by-step guides the assistant
writes for the user, followed in the Lineup app (docs/hub-api.md §9) with timers, and the
sessions they log there, read back by the assistant to adjust the next ones.

Everything lives in one directory of the data volume (GUIDES_DIR). Guides only show images
kept on the server.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import secrets
import threading
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from lineup_agent.i18n import strings

logger = logging.getLogger(__name__)

KINDS = ("workout", "recipe", "guide")
LOG_SOURCES = ("timer", "later", "chat")
# Where and when the phone says a session was done (docs/hub-api.md §9.1).
LOCAL_FIELDS = ("tz", "local_day", "local_time")
MAX_GUIDES = 200
MAX_LOGS = 2000
MAX_IMAGE_BYTES = 5 * 1024 * 1024
# A deleted guide waits this long in the trash, where it can be restored.
TRASH_DAYS = 30
IMAGE_EXTENSIONS = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/gif": "gif",
    "image/webp": "webp",
}
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
_IMAGE_NAME = re.compile(r"^[0-9a-f]{64}\.(png|jpg|gif|webp)$")
_LOG_ID = re.compile(r"^[0-9a-f]{12}$")
_DATE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


def check_date(value: Any, where: str = "date") -> str:
    text = str(value or "")
    try:
        if _DATE.match(text):
            date.fromisoformat(text)
            return text
    except ValueError:
        pass
    raise GuideError(f"{where} must be a date as YYYY-MM-DD.")


def _to_the_minute(moment: datetime) -> datetime:
    return moment.astimezone(UTC).replace(second=0, microsecond=0)


def week_start(day: str) -> str:
    """The Monday of a day's week."""
    d = date.fromisoformat(day)
    return (d - timedelta(days=d.weekday())).isoformat()


class GuideError(ValueError):
    """What is wrong with a guide or a log, in words the assistant can fix it from."""


class GuideChanged(GuideError):
    """The guide is no longer the version a change was made on."""

    def __init__(self, current: dict[str, Any]) -> None:
        super().__init__("This guide changed since it was read.")
        self.current = current


def guide_rev(guide: dict[str, Any]) -> str:
    """The version of a stored guide: a hash of all it holds."""
    canonical = json.dumps(guide, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode(errors="replace")).hexdigest()[:16]


def slug(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:64].strip("-") or "guide"


def _text(value: Any, where: str, *, limit: int, required: bool = False) -> str:
    if value is None or value == "":
        if required:
            raise GuideError(f"{where} is required.")
        return ""
    if not isinstance(value, str | int | float) or isinstance(value, bool):
        raise GuideError(f"{where} must be text.")
    text = str(value).strip()
    if required and not text:
        raise GuideError(f"{where} is required.")
    if len(text) > limit:
        raise GuideError(f"{where} is too long (at most {limit} characters).")
    return text


def _seconds(value: Any, where: str, *, limit: int) -> int:
    if value is None or value == "":
        return 0
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise GuideError(f"{where} must be a number of seconds.")
    if not 0 <= value <= limit:
        raise GuideError(f"{where} must be between 0 and {limit} seconds.")
    return int(value)


def _count(value: Any, where: str, *, default: int, limit: int) -> int:
    if value is None or value == "":
        return default
    if isinstance(value, bool) or not isinstance(value, int | float) or value != int(value):
        raise GuideError(f"{where} must be a whole number.")
    if not 1 <= value <= limit:
        raise GuideError(f"{where} must be between 1 and {limit}.")
    return int(value)


def _items(value: Any, where: str, *, limit: int, required: bool = True) -> list[Any]:
    if value is None and not required:
        return []
    if not isinstance(value, list) or (required and not value):
        raise GuideError(f"{where} must be a non-empty list.")
    if len(value) > limit:
        raise GuideError(f"{where} has too many entries (at most {limit}).")
    return value


def _object(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise GuideError(f"{where} must be an object.")
    return value


def _exercise(raw: Any, where: str) -> dict[str, Any]:
    raw = _object(raw, where)
    exercise = {
        "name": _text(raw.get("name"), f"{where}.name", limit=120, required=True),
        "reps": _text(raw.get("reps"), f"{where}.reps", limit=40),
        "duration": _seconds(raw.get("duration"), f"{where}.duration", limit=3600),
        "load": _text(raw.get("load"), f"{where}.load", limit=60),
        "instructions": _text(raw.get("instructions"), f"{where}.instructions", limit=1000),
        "image": _text(raw.get("image"), f"{where}.image", limit=300),
    }
    if not exercise["reps"] and not exercise["duration"]:
        raise GuideError(f"{where} needs reps or a duration in seconds.")
    if raw.get("rest") not in (None, ""):
        exercise["rest"] = _seconds(raw.get("rest"), f"{where}.rest", limit=900)
    return exercise


def _workout(raw: dict[str, Any], language: str) -> dict[str, Any]:
    words = strings(language)
    sessions = []
    for s, session in enumerate(_items(raw.get("sessions"), "sessions", limit=20)):
        where = f"sessions[{s}]"
        session = _object(session, where)
        circuits = []
        for c, circuit in enumerate(_items(session.get("circuits"), f"{where}.circuits", limit=20)):
            at = f"{where}.circuits[{c}]"
            circuit = _object(circuit, at)
            circuits.append(
                {
                    "name": _text(circuit.get("name"), f"{at}.name", limit=120)
                    or words.guide_circuit_name.format(n=c + 1),
                    "rounds": _count(circuit.get("rounds"), f"{at}.rounds", default=1, limit=50),
                    "rest_between_exercises": _seconds(
                        circuit.get("rest_between_exercises"),
                        f"{at}.rest_between_exercises",
                        limit=900,
                    ),
                    "rest_between_rounds": _seconds(
                        circuit.get("rest_between_rounds"), f"{at}.rest_between_rounds", limit=1800
                    ),
                    "rest_after": _seconds(
                        circuit.get("rest_after"), f"{at}.rest_after", limit=1800
                    ),
                    "notes": _text(circuit.get("notes"), f"{at}.notes", limit=1000),
                    "exercises": [
                        _exercise(e, f"{at}.exercises[{i}]")
                        for i, e in enumerate(
                            _items(circuit.get("exercises"), f"{at}.exercises", limit=40)
                        )
                    ],
                }
            )
        sessions.append(
            {
                "name": _text(session.get("name"), f"{where}.name", limit=120)
                or words.guide_session_name.format(n=s + 1),
                "notes": _text(session.get("notes"), f"{where}.notes", limit=2000),
                "circuits": circuits,
            }
        )
    return {
        "equipment": _text(raw.get("equipment"), "equipment", limit=300),
        "sessions": sessions,
    }


def _steps_guide(raw: dict[str, Any]) -> dict[str, Any]:
    ingredients = []
    for i, item in enumerate(
        _items(raw.get("ingredients"), "ingredients", limit=100, required=False)
    ):
        where = f"ingredients[{i}]"
        if isinstance(item, str):
            item = {"name": item}
        item = _object(item, where)
        ingredients.append(
            {
                "name": _text(item.get("name"), f"{where}.name", limit=200, required=True),
                "quantity": _text(item.get("quantity"), f"{where}.quantity", limit=60),
                "group": _text(item.get("group"), f"{where}.group", limit=80),
            }
        )
    steps = []
    for i, step in enumerate(_items(raw.get("steps"), "steps", limit=100)):
        where = f"steps[{i}]"
        if isinstance(step, str):
            step = {"text": step}
        step = _object(step, where)
        steps.append(
            {
                "title": _text(step.get("title"), f"{where}.title", limit=120),
                "text": _text(step.get("text"), f"{where}.text", limit=2000, required=True),
                "timer": _seconds(step.get("timer"), f"{where}.timer", limit=24 * 3600),
                "timer_label": _text(step.get("timer_label"), f"{where}.timer_label", limit=60),
                "image": _text(step.get("image"), f"{where}.image", limit=300),
            }
        )
    return {
        "servings": _text(raw.get("servings"), "servings", limit=60),
        "duration_minutes": _seconds(
            raw.get("duration_minutes"), "duration_minutes", limit=24 * 60
        ),
        "ingredients": ingredients,
        "steps": steps,
    }


def validate_guide(raw: Any, language: str = "en") -> dict[str, Any]:
    """The guide as the app shows it, every field checked and defaulted; a session or a
    circuit left unnamed is named in ``language``."""
    raw = _object(raw, "guide")
    kind = raw.get("kind")
    if kind not in KINDS:
        raise GuideError(f"kind must be one of {', '.join(KINDS)}.")
    title = _text(raw.get("title"), "title", limit=120, required=True)
    guide_id = _text(raw.get("id"), "id", limit=64) or slug(title)
    if not _ID.match(guide_id):
        raise GuideError("id may only hold lowercase letters, digits and dashes.")
    guide = {
        "id": guide_id,
        "kind": kind,
        "title": title,
        "description": _text(raw.get("description"), "description", limit=2000),
    }
    guide.update(_workout(raw, language) if kind == "workout" else _steps_guide(raw))
    return guide


def images_of(guide: dict[str, Any]) -> list[dict[str, Any]]:
    """The parts of a guide that may show an image (exercises, steps), to resolve them."""
    if guide["kind"] == "workout":
        return [e for s in guide["sessions"] for c in s["circuits"] for e in c["exercises"]]
    return list(guide["steps"])


def _int_or_none(value: Any, limit: int) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return int(value) if 0 <= value <= limit else None


def _efforts(raw: Any, where: str) -> list[dict[str, Any]]:
    """The effort felt after each round of an exercise (RPE 1 to 10) and its short note;
    an entry with neither is dropped, as skipping the question means no rating."""
    efforts = []
    for i, entry in enumerate(_items(raw, where, limit=50, required=False)):
        entry = _object(entry, f"{where}[{i}]")
        rpe = _int_or_none(entry.get("rpe"), 10)
        note = _text(entry.get("note"), f"{where}[{i}].note", limit=200)
        if not rpe and not note:
            continue
        efforts.append(
            {"round": _int_or_none(entry.get("round"), 50), "rpe": rpe or None, "note": note}
        )
    return efforts


def validate_log(raw: Any, guide: dict[str, Any]) -> dict[str, Any]:
    """A session the user logged in the app, kept as plain checked fields."""
    raw = _object(raw, "log")
    source = raw.get("source")
    log: dict[str, Any] = {
        "guide_id": guide["id"],
        "guide_title": guide["title"],
        # timer: followed in the app's player; later: added in the app afterwards;
        # chat: told to the assistant.
        "source": source if source in LOG_SOURCES else "timer",
        "session": _text(raw.get("session"), "session", limit=120),
        "started_at": _text(raw.get("started_at"), "started_at", limit=40),
        "finished_at": _text(raw.get("finished_at"), "finished_at", limit=40),
        "duration_seconds": _int_or_none(raw.get("duration_seconds"), 24 * 3600),
        "completed": bool(raw.get("completed")),
        "feeling": _int_or_none(raw.get("feeling"), 5),
        "notes": _text(raw.get("notes"), "notes", limit=2000),
        "circuits": [],
    }
    for c, circuit in enumerate(_items(raw.get("circuits"), "circuits", limit=20, required=False)):
        at = f"circuits[{c}]"
        circuit = _object(circuit, at)
        exercises = []
        for i, e in enumerate(
            _items(circuit.get("exercises"), f"{at}.exercises", limit=40, required=False)
        ):
            where = f"{at}.exercises[{i}]"
            e = _object(e, where)
            exercises.append(
                {
                    "name": _text(e.get("name"), f"{where}.name", limit=120),
                    "reps": _text(e.get("reps"), f"{where}.reps", limit=40),
                    "load": _text(e.get("load"), f"{where}.load", limit=60),
                    "done": bool(e.get("done", True)),
                    "efforts": _efforts(e.get("efforts"), f"{where}.efforts"),
                }
            )
        log["circuits"].append(
            {
                "name": _text(circuit.get("name"), f"{at}.name", limit=120),
                "rounds_done": _int_or_none(circuit.get("rounds_done"), 50),
                "rounds_planned": _int_or_none(circuit.get("rounds_planned"), 50),
                "exercises": exercises,
            }
        )
    return log


@dataclass
class GuideStore:
    """Guides and logs in a directory of the data volume, each file replaced whole."""

    directory: Path
    # The user's own: a session's day is the one where they did it.
    timezone: str = "UTC"
    # Told after each change of the guides (a save, a deletion, a restore), from whichever
    # thread made it.
    on_changed: list[Callable[[], None]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._lock = threading.Lock()

    @property
    def _guides_file(self) -> Path:
        return self.directory / "guides.json"

    @property
    def _logs_file(self) -> Path:
        return self.directory / "logs.json"

    @property
    def _trash_file(self) -> Path:
        return self.directory / "trash.json"

    @property
    def images_dir(self) -> Path:
        return self.directory / "images"

    def _read(self, path: Path, empty: Any) -> Any:
        try:
            return json.loads(path.read_text())
        except (OSError, ValueError):
            return empty

    def _write(self, path: Path, data: Any) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1))
        os.chmod(tmp, 0o600)
        tmp.replace(path)

    def guides(self) -> dict[str, dict[str, Any]]:
        return self._read(self._guides_file, {})

    def get(self, guide_id: str) -> dict[str, Any] | None:
        return self.guides().get(guide_id)

    def _changed(self) -> None:
        for listener in self.on_changed:
            try:
                listener()
            except Exception:
                logger.exception("A listener of the guides failed")

    def _put(
        self, guides: dict[str, dict[str, Any]], guide: dict[str, Any], created: str = ""
    ) -> dict[str, Any]:
        old = guides.get(guide["id"])
        if old is None and len(guides) >= MAX_GUIDES:
            raise GuideError(f"The app holds {MAX_GUIDES} guides at most.")
        now = datetime.now(UTC).isoformat(timespec="seconds")
        created = (old or {}).get("created_at") or created or now
        guide = {**guide, "created_at": created, "updated_at": now}
        guides[guide["id"]] = guide
        self._write(self._guides_file, guides)
        return guide

    def save(self, guide: dict[str, Any]) -> bool:
        """Saves a checked guide; True when it replaced one of the same id."""
        with self._lock:
            guides = self.guides()
            old = guides.get(guide["id"])
            self._put(guides, guide)
        self._changed()
        return old is not None

    def replace(self, guide: dict[str, Any], rev: str | None = None) -> dict[str, Any] | None:
        """Replaces a stored guide with a checked one of the same id, as kept; None when
        there is none. rev: the version the change was made on (GuideChanged when the
        guide is another one now)."""
        with self._lock:
            guides = self.guides()
            old = guides.get(guide["id"])
            if old is None:
                return None
            if rev is not None and guide_rev(old) != rev:
                raise GuideChanged(old)
            kept = self._put(guides, guide)
        self._changed()
        return kept

    def _kept_trash(self) -> dict[str, dict[str, Any]]:
        """The trash without what was deleted over TRASH_DAYS ago."""
        trash = self._read(self._trash_file, {})
        since = (datetime.now(UTC) - timedelta(days=TRASH_DAYS)).isoformat(timespec="seconds")
        return {
            guide_id: entry
            for guide_id, entry in (trash.items() if isinstance(trash, dict) else [])
            if isinstance(entry, dict) and str(entry.get("deleted_at", "")) >= since
        }

    def delete(self, guide_id: str, rev: str | None = None) -> bool:
        """Moves a guide to the trash, where it stays TRASH_DAYS days; its logs stay in
        the history with its title. rev as for ``replace``."""
        with self._lock:
            guides = self.guides()
            old = guides.get(guide_id)
            if old is None:
                return False
            if rev is not None and guide_rev(old) != rev:
                raise GuideChanged(old)
            trash = self._kept_trash()
            trash[guide_id] = {
                "guide": old,
                "deleted_at": datetime.now(UTC).isoformat(timespec="seconds"),
            }
            self._write(self._trash_file, trash)
            del guides[guide_id]
            self._write(self._guides_file, guides)
        self._changed()
        return True

    def trash(self) -> list[dict[str, Any]]:
        """The guides deleted in the last TRASH_DAYS days, latest first."""
        with self._lock:
            entries = self._kept_trash()
        shown = [
            {**summary(entry["guide"]), "deleted_at": entry["deleted_at"]}
            for entry in entries.values()
            if isinstance(entry.get("guide"), dict)
        ]
        return sorted(shown, key=lambda g: g["deleted_at"], reverse=True)

    def restore(self, guide_id: str) -> dict[str, Any] | None:
        """Takes a guide out of the trash; None when it holds none of that id. A guide
        saved since with the same id stays: GuideError."""
        with self._lock:
            trash = self._kept_trash()
            entry = trash.get(guide_id)
            if entry is None or not isinstance(entry.get("guide"), dict):
                return None
            guides = self.guides()
            if guide_id in guides:
                raise GuideError(f"A guide {guide_id!r} exists again: it was not restored.")
            kept = self._put(guides, entry["guide"], str(entry["guide"].get("created_at") or ""))
            del trash[guide_id]
            self._write(self._trash_file, trash)
        self._changed()
        return kept

    def keep_image(self, data: bytes, mimetype: str) -> str:
        """Keeps an image for the guides; its name is the content's hash."""
        extension = IMAGE_EXTENSIONS.get(mimetype)
        if extension is None:
            raise GuideError(f"Images must be PNG, JPEG, GIF or WebP, not {mimetype}.")
        if len(data) > MAX_IMAGE_BYTES:
            raise GuideError("An image of a guide must stay under 5 MB.")
        name = f"{hashlib.sha256(data).hexdigest()}.{extension}"
        self.images_dir.mkdir(parents=True, exist_ok=True)
        path = self.images_dir / name
        if not path.exists():
            path.write_bytes(data)
            os.chmod(path, 0o600)
        return f"images/{name}"

    def image(self, name: str) -> Path | None:
        if not _IMAGE_NAME.match(name):
            return None
        path = self.images_dir / name
        return path if path.is_file() else None

    def _stored_logs(self) -> list[dict[str, Any]]:
        """The logs as kept, each with its id; those kept without one get one."""
        logs = self._read(self._logs_file, [])
        if any("id" not in entry for entry in logs):
            for entry in logs:
                entry.setdefault("id", secrets.token_hex(6))
            self._write(self._logs_file, logs)
        return logs

    def zone_of(self, log: dict[str, Any]) -> ZoneInfo:
        """The log's own time zone (sent by the app), else the user's."""
        try:
            return ZoneInfo(str(log.get("tz") or self.timezone))
        except (ZoneInfoNotFoundError, ValueError):
            return ZoneInfo(self.timezone)

    def _moment(self, value: Any, log: dict[str, Any]) -> datetime | None:
        """An instant of a log in its time zone (one without an offset is in it), or None."""
        zone = self.zone_of(log)
        try:
            moment = datetime.fromisoformat(str(value or ""))
            return (moment if moment.tzinfo else moment.replace(tzinfo=zone)).astimezone(zone)
        except (ValueError, OverflowError):
            return None

    def started(self, log: dict[str, Any]) -> datetime:
        """When a session started, in its time zone; when it was logged if unknown."""
        for value in (log.get("started_at"), log.get("logged_at")):
            moment = self._moment(value, log)
            if moment is not None:
                return moment
        return datetime(1970, 1, 1, tzinfo=self.zone_of(log))

    def _same_start(self, log: dict[str, Any], old: dict[str, Any]) -> bool:
        """Whether a change leaves when the session started. A form may send the start
        again, rebuilt to the minute from the day and time it shows (the phone's own when
        it sent them) in the browser's zone: when the browser is in the user's zone or the
        log's, the start it rebuilds shows that same day and time there. A browser in a
        third zone moves the session."""
        if log.get("started_at") == old.get("started_at"):
            return True
        new = self._moment(log.get("started_at"), {"tz": old.get("tz"), **log})
        kept = self._moment(old.get("started_at"), old)
        if new is None or kept is None:
            return False
        try:
            if _to_the_minute(new) == _to_the_minute(kept):
                return True
            shown = (old.get("local_day"), old.get("local_time"))
            # A change with its own zone, day or time comes from the phone, not a form.
            if None in shown or any(log.get(k) is not None for k in LOCAL_FIELDS):
                return False
            for zone in (self.zone_of(old), ZoneInfo(self.timezone)):
                there = new.astimezone(zone)
                if (there.date().isoformat(), there.strftime("%H:%M")) == shown:
                    return True
        except (ValueError, OverflowError):
            pass
        return False

    def _at_kept_start(self, log: dict[str, Any], old: dict[str, Any]) -> dict[str, Any]:
        """A change that leaves the start (``_same_start``) with the stored start back, and
        its end moved by as much as the rebuilt start was."""
        new = self._moment(log.get("started_at"), {"tz": old.get("tz"), **log})
        kept = self._moment(old.get("started_at"), old)
        if new is None or kept is None or new == kept:
            return log
        log = {**log, "started_at": old["started_at"]}
        end = self._moment(log.get("finished_at"), {"tz": old.get("tz"), **log})
        if end is not None:
            try:
                moved = (end - (new - kept)).astimezone(UTC)
                log["finished_at"] = moved.replace(tzinfo=None, microsecond=0).isoformat() + "Z"
            except (ValueError, OverflowError):
                pass
        return log

    def _shown(self, log: dict[str, Any]) -> dict[str, Any]:
        """The log with its ``day`` and ``time``: the phone's own when it sent them."""
        moment = self.started(log)
        return {
            **log,
            "day": log.get("local_day") or moment.date().isoformat(),
            "time": log.get("local_time") or moment.strftime("%H:%M"),
        }

    def _latest_first(self, logs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            self._shown(entry)
            for entry in sorted(logs, key=lambda e: (self.started(e), e.get("logged_at", "")))[::-1]
        ]

    def logs(self, guide_id: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
        """The latest sessions first (by when they were done), of one guide or of all."""
        with self._lock:
            logs = self._stored_logs()
        if guide_id:
            logs = [entry for entry in logs if entry.get("guide_id") == guide_id]
        return self._latest_first(logs)[:limit]

    def logs_between(self, start: str, end: str) -> list[dict[str, Any]]:
        """The sessions done from start to end (dates, both included), latest first."""
        return [log for log in self.logs(limit=MAX_LOGS) if start <= log["day"] <= end]

    def recent_weeks(self, before: str, count: int = 12) -> list[dict[str, Any]]:
        """The last weeks with sessions up to a date, newest first, with their count."""
        weeks: dict[str, int] = {}
        for log in self.logs(limit=MAX_LOGS):
            if log["day"] <= before:
                start = week_start(log["day"])
                weeks[start] = weeks.get(start, 0) + 1
        return [{"start": w, "sessions": weeks[w]} for w in sorted(weeks, reverse=True)[:count]]

    def get_log(self, log_id: str) -> dict[str, Any] | None:
        if not _LOG_ID.match(log_id or ""):
            return None
        with self._lock:
            found = next((e for e in self._stored_logs() if e.get("id") == log_id), None)
        return self._shown(found) if found else None

    def add_log(self, log: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            logs = self._stored_logs()
            log = {
                "id": secrets.token_hex(6),
                **log,
                "logged_at": datetime.now(UTC).isoformat(timespec="seconds"),
            }
            logs.append(log)
            self._write(self._logs_file, logs[-MAX_LOGS:])
        return self._shown(log)

    def update_log(self, log_id: str, log: dict[str, Any]) -> dict[str, Any] | None:
        """Replaces what a logged session says (efforts, feeling, notes, rounds...); its
        guide, how it was logged and when stay. Its zone stays unless the new log has its
        own; so do its start, local day and time while the change still starts when it
        did: a session moved to another moment without them takes its day from the new
        start."""
        with self._lock:
            logs = self._stored_logs()
            for i, old in enumerate(logs):
                if old.get("id") == log_id:
                    kept = {k: old[k] for k in ("guide_id", "guide_title", "source") if k in old}
                    same = self._same_start(log, old)
                    if same:
                        log = self._at_kept_start(log, old)
                    stays = LOCAL_FIELDS if same else ("tz",)
                    local = {k: old[k] for k in stays if k in old and k not in log}
                    logs[i] = {
                        **local,
                        **log,
                        **kept,
                        "id": log_id,
                        "logged_at": old.get("logged_at", ""),
                        "updated_at": datetime.now(UTC).isoformat(timespec="seconds"),
                    }
                    self._write(self._logs_file, logs)
                    return self._shown(logs[i])
        return None

    def delete_log(self, log_id: str) -> bool:
        with self._lock:
            logs = self._stored_logs()
            left = [entry for entry in logs if entry.get("id") != log_id]
            if len(left) == len(logs):
                return False
            self._write(self._logs_file, left)
        return True

    @property
    def _schedule_file(self) -> Path:
        return self.directory / "schedule.json"

    def schedule(self) -> dict[str, Any]:
        """The days and times the user plans their sessions (workout_schedule.py), as kept:
        ``{"slots": [{"weekday", "time"}], "tz"}``; none planned is no slot."""
        kept = self._read(self._schedule_file, {})
        return kept if isinstance(kept, dict) else {}

    def save_schedule(self, schedule: dict[str, Any]) -> None:
        with self._lock:
            self._write(self._schedule_file, schedule)
        self._changed()


def summary(guide: dict[str, Any]) -> dict[str, Any]:
    """What a list shows of a guide."""
    out = {
        "id": guide["id"],
        "kind": guide["kind"],
        "title": guide["title"],
        "description": guide.get("description", ""),
        "updated_at": guide.get("updated_at", ""),
    }
    if guide["kind"] == "workout":
        out["sessions"] = [s["name"] for s in guide["sessions"]]
    else:
        out["steps"] = len(guide["steps"])
        if guide.get("duration_minutes"):
            out["duration_minutes"] = guide["duration_minutes"]
    return out
