"""The guides app (docs/guides.md): workout programmes, recipes and other step-by-step
guides the agent writes for the user, followed on their phone (a web app added to the
home screen) with timers, and the sessions they log there, read back by the agent to
adjust the next ones.

Everything lives in one directory of the data volume (DATA_DIR/guides). The app is served
by the agent itself, under an unguessable token in its path (``/guides/<token>/``): the
token is made once and kept there, or set with ``GUIDES_TOKEN``. Guides only show images
kept on the server, so the app loads nothing from outside and its address never leaves
in a referrer; the access log shows the path without the token.

The page holds no words: it asks for them (``app.json``, guides_words.py) in the user's
language.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
import secrets
import threading
import unicodedata
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query, Request, Response, status

from intelligent_home_agent.guides_words import app_words
from intelligent_home_agent.i18n import strings

logger = logging.getLogger(__name__)

KINDS = ("workout", "recipe", "guide")
LOG_SOURCES = ("timer", "later", "chat")
ROUTE = "/guides"
STATIC_DIR = Path(__file__).parent / "guides_static"
MAX_GUIDES = 200
MAX_LOGS = 2000
MAX_LOG_BYTES = 32 * 1024
MAX_IMAGE_BYTES = 5 * 1024 * 1024
IMAGE_EXTENSIONS = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/gif": "gif",
    "image/webp": "webp",
}
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
_IMAGE_NAME = re.compile(r"^[0-9a-f]{64}\.(png|jpg|gif|webp)$")
_TOKEN = re.compile(r"^[A-Za-z0-9_-]{24,128}$")
_LOG_ID = re.compile(r"^[0-9a-f]{12}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def check_date(value: Any, where: str = "date") -> str:
    text = str(value or "")
    try:
        if _DATE.match(text):
            date.fromisoformat(text)
            return text
    except ValueError:
        pass
    raise GuideError(f"{where} must be a date as YYYY-MM-DD.")


def week_start(day: str) -> str:
    """The Monday of a day's week."""
    d = date.fromisoformat(day)
    return (d - timedelta(days=d.weekday())).isoformat()


class GuideError(ValueError):
    """What is wrong with a guide or a log, in words the agent can fix it from."""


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
    s_ = strings(language)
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
                    or s_.guide_circuit_name.format(n=c + 1),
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
                or s_.guide_session_name.format(n=s + 1),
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
    """The guide as the app shows it, every field checked and defaulted (a session or a
    circuit without a name is numbered, in the user's language)."""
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
            e = _object(e, f"{at}.exercises[{i}]")
            exercises.append(
                {
                    "name": _text(e.get("name"), "name", limit=120),
                    "reps": _text(e.get("reps"), "reps", limit=40),
                    "load": _text(e.get("load"), "load", limit=60),
                    "done": bool(e.get("done", True)),
                    "efforts": _efforts(e.get("efforts"), f"{at}.exercises[{i}].efforts"),
                }
            )
        log["circuits"].append(
            {
                "name": _text(circuit.get("name"), "name", limit=120),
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
    token_override: str | None = None
    # The user's own: a session's day is the one where they did it.
    timezone: str = "UTC"

    def __post_init__(self) -> None:
        self._lock = threading.Lock()
        if self.token_override and not _TOKEN.match(self.token_override):
            logger.warning("GUIDES_TOKEN is too short or holds other characters: not used")
            self.token_override = None

    @property
    def _guides_file(self) -> Path:
        return self.directory / "guides.json"

    @property
    def _logs_file(self) -> Path:
        return self.directory / "logs.json"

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

    def token(self) -> str:
        """The secret in the app's address: set in the settings, else made once and kept."""
        if self.token_override:
            return self.token_override
        path = self.directory / "token"
        with self._lock:
            try:
                kept = path.read_text().strip()
                if _TOKEN.match(kept):
                    return kept
            except OSError:
                pass
            token = secrets.token_urlsafe(24)
            self.directory.mkdir(parents=True, exist_ok=True)
            path.write_text(token + "\n")
            os.chmod(path, 0o600)
            return token

    def guides(self) -> dict[str, dict[str, Any]]:
        return self._read(self._guides_file, {})

    def get(self, guide_id: str) -> dict[str, Any] | None:
        return self.guides().get(guide_id)

    def save(self, guide: dict[str, Any]) -> bool:
        """Saves a checked guide; True when it replaced one of the same id."""
        with self._lock:
            guides = self.guides()
            old = guides.get(guide["id"])
            if old is None and len(guides) >= MAX_GUIDES:
                raise GuideError(f"The app holds {MAX_GUIDES} guides at most.")
            now = datetime.now(UTC).isoformat(timespec="seconds")
            guide = {**guide, "created_at": (old or {}).get("created_at", now), "updated_at": now}
            guides[guide["id"]] = guide
            self._write(self._guides_file, guides)
        return old is not None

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
        return f"images/{name}"

    def image(self, name: str) -> Path | None:
        if not _IMAGE_NAME.match(name):
            return None
        path = self.images_dir / name
        return path if path.is_file() else None

    def _stored_logs(self) -> list[dict[str, Any]]:
        """The logs as kept, each with its id; those kept before ids existed get one."""
        logs = self._read(self._logs_file, [])
        if any("id" not in entry for entry in logs):
            for entry in logs:
                entry.setdefault("id", secrets.token_hex(6))
            self._write(self._logs_file, logs)
        return logs

    def started(self, log: dict[str, Any]) -> datetime:
        """When a session started, in the user's time zone; when it was logged if unknown."""
        zone = ZoneInfo(self.timezone)
        for value in (log.get("started_at"), log.get("logged_at")):
            try:
                moment = datetime.fromisoformat(str(value or ""))
            except ValueError:
                continue
            return (moment if moment.tzinfo else moment.replace(tzinfo=zone)).astimezone(zone)
        return datetime(1970, 1, 1, tzinfo=zone)

    def _shown(self, log: dict[str, Any]) -> dict[str, Any]:
        moment = self.started(log)
        return {**log, "day": moment.date().isoformat(), "time": moment.strftime("%H:%M")}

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
        guide, how it was logged and when stay."""
        with self._lock:
            logs = self._stored_logs()
            for i, old in enumerate(logs):
                if old.get("id") == log_id:
                    kept = {k: old[k] for k in ("guide_id", "guide_title", "source") if k in old}
                    logs[i] = {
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


# --- The app's routes ------------------------------------------------------------------

# The app loads only its own files, can't be framed, and its address (with the token)
# never leaves in a referrer.
HEADERS = {
    "Referrer-Policy": "no-referrer",
    "X-Robots-Tag": "noindex, nofollow, noarchive",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
        "connect-src 'self'; manifest-src 'self'; worker-src 'self'; frame-ancestors 'none'; "
        "base-uri 'none'; form-action 'none'"
    ),
}
STATIC_FILES = {
    "": ("index.html", "text/html; charset=utf-8"),
    "app.js": ("app.js", "text/javascript; charset=utf-8"),
    "plan.js": ("plan.js", "text/javascript; charset=utf-8"),
    "app.css": ("app.css", "text/css; charset=utf-8"),
    "sw.js": ("sw.js", "text/javascript; charset=utf-8"),
}
MANIFEST = {
    "start_url": "./",
    "scope": "./",
    "display": "standalone",
    "orientation": "portrait",
    "background_color": "#0b0c10",
    "theme_color": "#0b0c10",
    "icons": [
        {"src": "icon-192.png", "sizes": "192x192", "type": "image/png"},
        {"src": "icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
        {"src": "icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
    ],
}
ICON_SIZES = {"apple-touch-icon.png": 180, "icon-192.png": 192, "icon-512.png": 512}
# The iPhones' screens in pixels, portrait, for their launch screens (index.html links each).
SPLASH_SIZES = {
    (750, 1334), (828, 1792), (1125, 2436), (1170, 2532), (1179, 2556), (1206, 2622),
    (1242, 2688), (1284, 2778), (1290, 2796), (1320, 2868),
}  # fmt: skip
_SPLASH = re.compile(r"^splash-(\d+)x(\d+)\.png$")

router = APIRouter(prefix=ROUTE + "/{token}", include_in_schema=False)


def registry_of(request: Request) -> Any:
    """The tool registry the stores hang on (main.build_registry); None before it is built."""
    return getattr(getattr(request.app.state, "agent", None), "tools", None)


def _store_of(request: Request, token: str) -> GuideStore:
    """The one check every page and API call of the app goes through: the token of the
    address, compared in constant time. Off (GUIDES_ENABLED=false), every address is 404."""
    store: GuideStore | None = getattr(registry_of(request), "guides", None)
    if store is None or not secrets.compare_digest(token.encode(), store.token().encode()):
        # The same answer for a wrong token as for an unknown address.
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return store


def _answer(content: Any, media_type: str, *, cache: str = "no-store") -> Response:
    if not isinstance(content, bytes | str):
        content = json.dumps(content, ensure_ascii=False)
    return Response(content, media_type=media_type, headers={**HEADERS, "Cache-Control": cache})


def _mark(picture: Any, cx: float, cy: float, r: float) -> None:
    """The app's mark: a progress ring three quarters full, from orange to pink, around a
    play sign."""
    from PIL import ImageDraw

    draw = ImageDraw.Draw(picture)
    width = r * 0.24
    box = (cx - r, cy - r, cx + r, cy + r)
    draw.ellipse(box, outline=(44, 48, 58), width=round(width))
    start, sweep, parts = -90.0, 270.0, 120
    a, b = (255, 149, 0), (255, 55, 95)
    for n in range(parts):
        t = n / parts
        color = tuple(round(a[k] + (b[k] - a[k]) * t) for k in range(3))
        begin = start + sweep * t
        draw.arc(box, begin, begin + sweep / parts + 0.6, fill=color, width=round(width))
    for angle, color in ((start, a), (start + sweep, b)):
        rad = math.radians(angle)
        x, y = cx + (r - width / 2) * math.cos(rad), cy + (r - width / 2) * math.sin(rad)
        draw.ellipse((x - width / 2, y - width / 2, x + width / 2, y + width / 2), fill=color)
    t = r * 0.42
    triangle = [(cx - t * 0.55, cy - t * 0.8), (cx - t * 0.55, cy + t * 0.8), (cx + t * 0.85, cy)]
    draw.polygon(triangle, fill="white")


def _png(width: int, height: int, mark: float) -> bytes:
    """Drawn four times larger, then reduced, for smooth edges."""
    from PIL import Image, ImageDraw

    big = Image.new("RGB", (width * 4, height * 4))
    draw = ImageDraw.Draw(big)
    top, bottom = (26, 29, 38), (9, 10, 14)
    for y in range(0, height * 4, 4):
        t = y / (height * 4)
        draw.rectangle(
            (0, y, width * 4, y + 4),
            fill=tuple(round(top[k] + (bottom[k] - top[k]) * t) for k in range(3)),
        )
    _mark(big, width * 2, height * 2, mark * 4)
    out = BytesIO()
    big.resize((width, height), Image.Resampling.LANCZOS).save(out, "PNG", optimize=True)
    return out.getvalue()


@lru_cache(maxsize=4)
def icon(size: int) -> bytes:
    """The home screen icon; iOS rounds its corners itself."""
    return _png(size, size, size * 0.3)


@lru_cache(maxsize=12)
def splash(width: int, height: int) -> bytes:
    """The launch screen iOS shows while the app opens, one per screen size."""
    return _png(width, height, min(width, height) * 0.13)


@router.get("/")
async def app_page(token: str, request: Request) -> Response:
    _store_of(request, token)
    return _static("")


def _language(request: Request) -> tuple[str, str]:
    settings = getattr(request.app.state, "settings", None)
    return getattr(settings, "language", "en"), getattr(settings, "assistant_name", "Assistant")


@router.get("/manifest.webmanifest")
async def manifest(token: str, request: Request) -> Response:
    _store_of(request, token)
    language, assistant = _language(request)
    words = app_words(language, assistant)
    shown = {
        "name": words["manifest_name"],
        "short_name": words["app_name"],
        "description": words["manifest_description"],
        "lang": language,
        **MANIFEST,
    }
    return _answer(shown, "application/manifest+json", cache="no-cache")


@router.get("/app.json")
async def app_settings(token: str, request: Request) -> Response:
    """What the page needs before it shows anything: its words in the user's language,
    and which of its parts are on."""
    _store_of(request, token)
    language, assistant = _language(request)
    registry = registry_of(request)
    features = {
        "meals": getattr(registry, "meals", None) is not None,
        "notes": getattr(registry, "notes_app", None) is not None,
    }
    words = app_words(language, assistant)
    return _answer(
        {"language": language, "words": words, "features": features},
        "application/json",
        cache="no-cache",
    )


@router.get("/api/guides")
async def list_guides(token: str, request: Request) -> Response:
    store = _store_of(request, token)
    guides = sorted(store.guides().values(), key=lambda g: g.get("updated_at", ""), reverse=True)
    return _answer({"guides": [summary(g) for g in guides]}, "application/json")


@router.get("/api/guides/{guide_id}")
async def get_guide(token: str, guide_id: str, request: Request) -> Response:
    store = _store_of(request, token)
    guide = store.get(guide_id)
    if guide is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return _answer({"guide": guide, "logs": store.logs(guide_id, 10)}, "application/json")


@router.post("/api/guides/{guide_id}/logs", status_code=201)
async def add_log(token: str, guide_id: str, request: Request) -> Response:
    store = _store_of(request, token)
    guide = store.get(guide_id)
    if guide is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    body = await request.body()
    if len(body) > MAX_LOG_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE)
    try:
        log = validate_log(json.loads(body or b"null"), guide)
    except (ValueError, GuideError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return Response(
        json.dumps({"log": store.add_log(log)}, ensure_ascii=False),
        status_code=201,
        media_type="application/json",
        headers={**HEADERS, "Cache-Control": "no-store"},
    )


def _json(content: Any, code: int = 200) -> Response:
    return Response(
        json.dumps(content, ensure_ascii=False),
        status_code=code,
        media_type="application/json",
        headers={**HEADERS, "Cache-Control": "no-store"},
    )


@router.get("/api/logs")
async def logs_of_period(
    token: str,
    request: Request,
    start: str = Query("", alias="from"),
    end: str = Query("", alias="to"),
) -> Response:
    """The history page: the sessions done in a period, and the weeks before with some."""
    store = _store_of(request, token)
    try:
        end = check_date(end, "to")
        start = check_date(start or end, "from")
    except GuideError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    if start > end or date.fromisoformat(end) - date.fromisoformat(start) > timedelta(days=62):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "62 days at most.")
    latest = store.logs(limit=1)
    return _json(
        {
            "from": start,
            "to": end,
            "logs": store.logs_between(start, end),
            "weeks": store.recent_weeks(end),
            "latest": latest[0] if latest else None,
        }
    )


@router.get("/api/logs/{log_id}")
async def get_log(token: str, log_id: str, request: Request) -> Response:
    store = _store_of(request, token)
    log = store.get_log(log_id)
    if log is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return _json({"log": log, "guide": store.get(log["guide_id"])})


@router.put("/api/logs/{log_id}")
async def update_log(token: str, log_id: str, request: Request) -> Response:
    store = _store_of(request, token)
    old = store.get_log(log_id)
    if old is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    body = await request.body()
    if len(body) > MAX_LOG_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE)
    # The guide may have been deleted since: the session keeps the title it had.
    guide = {"id": old["guide_id"], "title": old.get("guide_title", "")}
    try:
        log = validate_log(json.loads(body or b"null"), guide)
    except (ValueError, GuideError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return _json({"log": store.update_log(log_id, log)})


@router.delete("/api/logs/{log_id}")
async def delete_log(token: str, log_id: str, request: Request) -> Response:
    if not _store_of(request, token).delete_log(log_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return Response(status_code=204, headers={**HEADERS, "Cache-Control": "no-store"})


@router.get("/images/{name}")
async def guide_image(token: str, name: str, request: Request) -> Response:
    path = _store_of(request, token).image(name)
    if path is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    mimetype = next(m for m, e in IMAGE_EXTENSIONS.items() if name.endswith("." + e))
    return _answer(path.read_bytes(), mimetype, cache="private, max-age=31536000, immutable")


@router.get("/{name}")
async def app_file(token: str, name: str, request: Request) -> Response:
    _store_of(request, token)
    if name in ICON_SIZES:
        return _answer(icon(ICON_SIZES[name]), "image/png", cache="private, max-age=86400")
    if (size := _SPLASH.match(name)) and (pair := (int(size[1]), int(size[2]))) in SPLASH_SIZES:
        return _answer(splash(*pair), "image/png", cache="private, max-age=86400")
    if name not in STATIC_FILES:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return _static(name)


def _static(name: str) -> Response:
    file, media_type = STATIC_FILES[name]
    # The service worker keeps its own copy for offline use; the network one is checked first.
    return _answer((STATIC_DIR / file).read_bytes(), media_type, cache="no-cache")


def app_url(public_url: str | None, token: str, guide_id: str | None = None) -> str:
    """The app's address (the guide's, with an id) at the agent's address the phone opens
    (GUIDES_URL, else PUBLIC_URL); without either, only the path."""
    base = f"{(public_url or '').rstrip('/')}{ROUTE}/{token}/"
    return f"{base}#/g/{guide_id}" if guide_id else base


# --- The token never shows in the log --------------------------------------------------

_IN_PATH = re.compile(rf"{ROUTE}/[^/?#\s]+")


class HideToken(logging.Filter):
    """uvicorn's access log writes each request's path: the app's token is in it, so the
    line keeps ``/guides/***`` instead."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(
                _IN_PATH.sub(f"{ROUTE}/***", arg) if isinstance(arg, str) else arg
                for arg in record.args
            )
        elif isinstance(record.msg, str):
            record.msg = _IN_PATH.sub(f"{ROUTE}/***", record.msg)
        return True


def hide_token_in_access_log() -> None:
    access = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, HideToken) for f in access.filters):
        access.addFilter(HideToken())
