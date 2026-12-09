"""The Hub's guides and workout logs (docs/hub-api.md §9.1, §9.4): the guides' store
(``GuideStore``) under device auth, with ``space``, every instant in the contract's Z
form, the phone's own day, time and zone on a log, idempotent creation, an exercise's
history over every log, and the guide images behind the bearer token.

The store's own checks are lenient (the chat's tools write through it too); the Hub checks
types and ranges first, so a wrong value from the app answers ``422`` with its ``field``
instead of being dropped silently.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import UTC, date, datetime, timedelta, tzinfo
from functools import cache
from pathlib import Path
from typing import Any
from zoneinfo import available_timezones

from fastapi import APIRouter, Query, Request, Response

from lineup_agent.guides import (
    IMAGE_EXTENSIONS,
    LOG_SOURCES,
    MAX_LOGS,
    GuideChanged,
    GuideError,
    GuideStore,
    check_date,
    guide_rev,
    images_of,
    summary,
    validate_guide,
    validate_log,
)
from lineup_agent.hub import (
    HEADERS,
    ROUTE,
    AppDevice,
    HubError,
    _matches,
    changed_elsewhere,
    folded,
    idempotent,
    if_match,
    invalid,
    no_content,
    not_found,
    read_json,
    respond,
    visible,
)
from lineup_agent.workout_schedule import ScheduleError, check_slots, schedule_out

# Guides, logs and meals are always personal (API §3).
SPACE = "perso"
LOGS_SPAN = timedelta(days=62)
GUIDE_LOGS_SHOWN = 10
IMMUTABLE = "private, max-age=31536000, immutable"
# A session or meal is recent: out of these years an instant is a client bug, and one
# near datetime's own limits can't even be moved to another zone.
INSTANT_YEARS = (2000, 2100)
# The instants of the stores' shapes, shown as the contract's instants (API §1) whatever
# the chat or an older version kept.
INSTANT_FIELDS = ("started_at", "finished_at", "logged_at", "updated_at", "created_at")
LOCAL_TIME = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")
# The stores' messages start with the field they are about ("time must be HH:MM.",
# "circuits[0].name is too long..."); a few are sentences, named here.
_FIELD_PATH = re.compile(r"[a-z_]+(\[[0-9]+\])?(\.[a-z_]+(\[[0-9]+\])?)*")
_SENTENCE_FIELDS = {
    "A meal needs a photo or a few words.": "text",
    "The photo could not be read.": "photo",
}
NOTES_LIMIT = 2000
# The guides' own limits on an exercise's name and a guide's id.
EXERCISE_NAME_LIMIT = 120
GUIDE_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
HISTORY_DEFAULT = 20
HISTORY_MAX = 200
# A recipe of 100 steps of 2000 characters each, its ingredients too, as JSON.
GUIDE_BODY_LIMIT = 512 * 1024
# The kinds the app edits: a recipe, or a guide of the same shape.
EDITABLE_KINDS = ("recipe", "guide")
_KEPT_IMAGE = re.compile(r"images/([0-9a-f]{64}\.(png|jpg|gif|webp))")

router = APIRouter(prefix=ROUTE, include_in_schema=False)


# --- Store and shapes --------------------------------------------------------------------


def _guides(request: Request) -> GuideStore:
    store: GuideStore | None = getattr(request.app.state, "guides", None)
    if store is None:
        raise not_found("Guides are off on this server (GUIDES_ENABLED).")
    return store


def _language(request: Request) -> str:
    settings = getattr(request.app.state, "settings", None)
    return getattr(settings, "language", "en")


def z_form(moment: datetime) -> str:
    """An instant as the contract writes it: UTC, to the second, with a Z."""
    return moment.astimezone(UTC).replace(tzinfo=None, microsecond=0).isoformat() + "Z"


def instant_out(value: Any, zone: tzinfo = UTC) -> str | None:
    """A stored instant in the Z form; one without an offset is in ``zone``. Empty or
    unreadable is null."""
    if not isinstance(value, str) or not value:
        return None
    try:
        moment = datetime.fromisoformat(value)
        return z_form(moment if moment.tzinfo else moment.replace(tzinfo=zone))
    except (ValueError, OverflowError):
        return None


def personal(item: dict[str, Any], zone: tzinfo = UTC) -> dict[str, Any]:
    """A store's item as the Hub shows it: its instants in the Z form, and ``space``."""
    shown = {**item, "space": SPACE}
    for key in INSTANT_FIELDS:
        if key in item:
            shown[key] = instant_out(item[key], zone)
    if isinstance(item.get("estimate"), dict) and "at" in item["estimate"]:
        shown["estimate"] = {**item["estimate"], "at": instant_out(item["estimate"]["at"])}
    return shown


def _log_out(store: GuideStore, log: dict[str, Any]) -> dict[str, Any]:
    return personal({"started_at": None, "finished_at": None, **log}, store.zone_of(log))


def invalid_from(exc: GuideError) -> HubError:
    """A store's validation error as ``422 invalid``, with the field it names."""
    message = str(exc)
    first = message.split(" ", 1)[0]
    field = _SENTENCE_FIELDS.get(message) or (first if _FIELD_PATH.fullmatch(first) else None)
    return HubError(422, "invalid", message, field=field)


# Text loses its invisible characters (API §1): names and short lines are folded to single
# spaces, free text keeps its line breaks. Only the fields the stores read are cleaned, at
# their own depth, so a deeply nested body costs nothing.


def one_line(value: Any) -> Any:
    return " ".join(visible(value).split()) if isinstance(value, str) else value


def multi_line(value: Any, field: str, limit: int) -> Any:
    if not isinstance(value, str):
        return value
    # Far over its limit, a text is refused before it is cleaned character by character.
    if len(value) > 4 * limit:
        raise invalid(field, f"{field} is too long (at most {limit} characters).")
    return visible(value).strip()


def _lines_of(item: Any, *keys: str) -> Any:
    if not isinstance(item, dict):
        return item
    return {**item, **{key: one_line(item[key]) for key in keys if key in item}}


def _cleaned_exercise(exercise: Any) -> Any:
    exercise = _lines_of(exercise, "name", "reps", "load")
    if isinstance(exercise, dict) and isinstance(exercise.get("efforts"), list):
        exercise["efforts"] = [_lines_of(effort, "note") for effort in exercise["efforts"]]
    return exercise


def _cleaned_log(body: dict[str, Any]) -> dict[str, Any]:
    log = _lines_of(body, "session")
    if "notes" in log:
        log["notes"] = multi_line(log["notes"], "notes", NOTES_LIMIT)
    if isinstance(log.get("circuits"), list):
        circuits = [_lines_of(circuit, "name") for circuit in log["circuits"]]
        for circuit in circuits:
            if isinstance(circuit, dict) and isinstance(circuit.get("exercises"), list):
                circuit["exercises"] = [_cleaned_exercise(e) for e in circuit["exercises"]]
        log["circuits"] = circuits
    return log


# --- Checks the store leaves lenient -----------------------------------------------------


def number(value: Any, field: str, low: float, high: float, *, whole: bool = True) -> None:
    if value is None:
        return
    if (
        isinstance(value, bool)
        or not isinstance(value, int | float)
        or not low <= value <= high
        or (whole and value != int(value))
    ):
        kind = "a whole number" if whole else "a number"
        raise invalid(field, f"{field} must be {kind} from {low} to {high}, or null.")


def _flag(value: Any, field: str) -> None:
    if value is not None and not isinstance(value, bool):
        raise invalid(field, f"{field} must be true or false.")


def _instant(value: Any, field: str, *, required: bool) -> str | None:
    """An instant with its offset, as the Z form to keep; null or empty is none."""
    if value is None or value == "":
        if required:
            raise invalid(field, f"{field} is required.")
        return None
    try:
        moment = datetime.fromisoformat(value) if isinstance(value, str) else None
        in_utc = moment.astimezone(UTC) if moment and moment.tzinfo else None
    except (ValueError, OverflowError):
        in_utc = None
    if in_utc is None:
        raise invalid(field, f"{field} must be an ISO 8601 instant, such as 2026-11-26T14:32:05Z.")
    low, high = INSTANT_YEARS
    if not low <= in_utc.year <= high:
        raise invalid(field, f"{field} must fall between the years {low} and {high}.")
    return z_form(in_utc)


def string(value: Any, field: str) -> None:
    if value is not None and not isinstance(value, str):
        raise invalid(field, f"{field} must be a string.")


# tzdata files that are no place's zone; Linux lists "localtime", the machine's own zone.
_NOT_ZONES = frozenset({"Factory", "localtime", "posixrules"})


@cache
def _zones() -> frozenset[str]:
    return frozenset(available_timezones() - _NOT_ZONES)


def zone_name(value: Any, field: str = "tz") -> str:
    """An IANA time zone name, such as Europe/Paris."""
    if isinstance(value, str) and value in _zones():
        return value
    raise invalid(field, f"{field} must be an IANA time zone, such as Europe/Paris.")


def _local_fields(body: dict[str, Any]) -> dict[str, str]:
    """``tz``, ``local_day`` and ``local_time`` as the phone sent them; null is absent."""
    local: dict[str, str] = {}
    if body.get("tz") is not None:
        local["tz"] = zone_name(body["tz"])
    if body.get("local_day") is not None:
        try:
            local["local_day"] = check_date(body["local_day"], "local_day")
        except GuideError as exc:
            raise invalid("local_day", str(exc)) from exc
    if body.get("local_time") is not None:
        value = body["local_time"]
        if not isinstance(value, str) or not LOCAL_TIME.fullmatch(value):
            raise invalid("local_time", "local_time must be HH:MM.")
        local["local_time"] = value
    return local


def _check_log(body: dict[str, Any]) -> dict[str, str | None]:
    """Checks a ``LogIn`` and gives its instants in the Z form."""
    if body.get("source") is not None and body["source"] not in LOG_SOURCES:
        raise invalid("source", f"source must be one of: {', '.join(LOG_SOURCES)}.")
    for key in ("session", "notes"):
        string(body.get(key), key)
    instants = {
        "started_at": _instant(body.get("started_at"), "started_at", required=True),
        "finished_at": _instant(body.get("finished_at"), "finished_at", required=False),
    }
    number(body.get("duration_seconds"), "duration_seconds", 0, 24 * 3600, whole=False)
    _flag(body.get("completed"), "completed")
    number(body.get("feeling"), "feeling", 0, 5)
    circuits = body.get("circuits")
    for c, circuit in enumerate(circuits if isinstance(circuits, list) else []):
        if not isinstance(circuit, dict):
            continue
        at = f"circuits[{c}]"
        number(circuit.get("rounds_done"), f"{at}.rounds_done", 0, 50)
        number(circuit.get("rounds_planned"), f"{at}.rounds_planned", 0, 50)
        exercises = circuit.get("exercises")
        for i, exercise in enumerate(exercises if isinstance(exercises, list) else []):
            if not isinstance(exercise, dict):
                continue
            where = f"{at}.exercises[{i}]"
            _flag(exercise.get("done"), f"{where}.done")
            efforts = exercise.get("efforts")
            for e, effort in enumerate(efforts if isinstance(efforts, list) else []):
                if isinstance(effort, dict):
                    number(effort.get("round"), f"{where}.efforts[{e}].round", 0, 50)
                    number(effort.get("rpe"), f"{where}.efforts[{e}].rpe", 1, 10)
    return instants


def log_in(body: dict[str, Any], guide: dict[str, Any]) -> dict[str, Any]:
    """A ``LogIn`` body as the log to keep: checked, cleaned, then the store's shape plus
    the phone's local fields. A ``PUT`` sends the whole log, as a ``POST`` does: a body
    without its start, or with neither a session nor circuits, is a broken one, refused
    before it can wipe a stored session."""
    instants = _check_log(body)
    try:
        log = validate_log({**_cleaned_log(body), **instants}, guide)
    except GuideError as exc:
        raise invalid_from(exc) from exc
    if not log["session"] and not log["circuits"]:
        raise invalid("session", "A log needs its session's name or its circuits.")
    return {**log, **_local_fields(body)}


def _period(start: str, end: str) -> tuple[str, str]:
    try:
        end = check_date(end, "to")
        start = check_date(start or end, "from")
    except GuideError as exc:
        raise invalid_from(exc) from exc
    if start > end:
        raise invalid("from", "from must not be after to.")
    if date.fromisoformat(end) - date.fromisoformat(start) > LOGS_SPAN:
        raise invalid("from", f"from and to are at most {LOGS_SPAN.days} days apart.")
    return start, end


# --- Guides and logs (API §9.1) ----------------------------------------------------------


@router.get("/guides")
async def list_guides(request: Request, me: AppDevice) -> Response:
    guides = sorted(
        _guides(request).guides().values(), key=lambda g: g.get("updated_at", ""), reverse=True
    )
    return respond(request, {"guides": [personal(summary(g)) for g in guides]})


@router.get("/guides/{guide_id}")
async def get_guide(guide_id: str, request: Request, me: AppDevice) -> Response:
    store = _guides(request)
    guide = store.get(guide_id)
    if guide is None:
        raise not_found("No such guide.")
    logs = [_log_out(store, log) for log in store.logs(guide_id, GUIDE_LOGS_SHOWN)]
    return respond(request, {"guide": _guide_out(guide), "logs": logs})


def _guide_out(guide: dict[str, Any]) -> dict[str, Any]:
    """A stored guide as the Hub shows it, with its ``rev`` for ``If-Match``."""
    return {**personal(guide), "rev": guide_rev(guide)}


def _cleaned_guide(body: dict[str, Any]) -> dict[str, Any]:
    """A recipe's text as the app sent it, cleaned (API §1): names and short lines on one
    line, the description and each step's text with their line breaks."""
    guide = _lines_of(body, "title", "servings")
    if "description" in guide:
        guide["description"] = multi_line(guide["description"], "description", 2000)
    if isinstance(guide.get("ingredients"), list):
        guide["ingredients"] = [
            _lines_of(item, "name", "quantity", "group") for item in guide["ingredients"]
        ]
    if isinstance(guide.get("steps"), list):
        steps = []
        for i, step in enumerate(guide["steps"]):
            step = _lines_of(step, "title", "timer_label")
            if isinstance(step, dict) and "text" in step:
                step["text"] = multi_line(step["text"], f"steps[{i}].text", 2000)
            steps.append(step)
        guide["steps"] = steps
    return guide


def guide_in(
    body: dict[str, Any], old: dict[str, Any], store: GuideStore, language: str = "en"
) -> dict[str, Any]:
    """A ``PUT`` body as the guide to keep, checked as ``save_guide`` checks the
    assistant's: the whole guide, its id the stored one's, its kind unchanged, its images
    among those kept."""
    if old["kind"] not in EDITABLE_KINDS:
        raise invalid("kind", "Only recipes and step-by-step guides are edited here.")
    if body.get("kind", old["kind"]) != old["kind"]:
        raise invalid("kind", f"kind stays {old['kind']}.")
    if body.get("id", old["id"]) != old["id"]:
        raise invalid("id", "id stays the guide's own: the path names it.")
    for key in ("title", "description", "servings"):
        string(body.get(key), key)
    number(body.get("duration_minutes"), "duration_minutes", 0, 24 * 60)
    for key in ("ingredients", "steps"):
        if body.get(key) is not None and not isinstance(body[key], list):
            raise invalid(key, f"{key} must be a list.")
    try:
        guide = validate_guide(
            {**_cleaned_guide(body), "id": old["id"], "kind": old["kind"]}, language
        )
    except GuideError as exc:
        raise invalid_from(exc) from exc
    for i, part in enumerate(images_of(guide)):
        image = part.get("image") or ""
        kept = _KEPT_IMAGE.fullmatch(image)
        if image and (kept is None or store.image(kept.group(1)) is None):
            field = f"steps[{i}].image"
            raise invalid(field, f"{field} must be one of the guide's images.")
    return guide


@router.put("/guides/{guide_id}")
async def update_guide(guide_id: str, request: Request, me: AppDevice) -> Response:
    """Replaces a recipe whole. ``If-Match`` names the ``rev`` the editor started from:
    another one answers ``412`` with the recipe as it is now."""
    store = _guides(request)
    body = await read_json(request, GUIDE_BODY_LIMIT)
    rev = if_match(request)
    old = store.get(guide_id)
    if old is None:
        raise not_found("No such guide.")
    guide = guide_in(body, old, store, _language(request))
    try:
        kept = store.replace(guide, rev)
    except GuideChanged as exc:
        raise changed_elsewhere(_guide_out(exc.current)) from exc
    if kept is None:
        raise not_found("No such guide.")
    return respond(request, {"guide": _guide_out(kept)})


@router.delete("/guides/{guide_id}")
async def delete_guide(guide_id: str, request: Request, me: AppDevice) -> Response:
    """Moves a guide to the trash for 30 days (``POST /guides/{id}/restore`` takes it
    back); its logs stay, with its title."""
    store = _guides(request)
    try:
        deleted = store.delete(guide_id, if_match(request))
    except GuideChanged as exc:
        raise changed_elsewhere(_guide_out(exc.current)) from exc
    if not deleted:
        raise not_found("No such guide.")
    return no_content()


@router.post("/guides/{guide_id}/restore")
async def restore_guide(guide_id: str, request: Request, me: AppDevice) -> Response:
    store = _guides(request)
    try:
        guide = store.restore(guide_id)
    except GuideError as exc:
        raise HubError(409, "exists", str(exc)) from exc
    if guide is None:
        raise not_found("No such guide in the trash.")
    return respond(request, {"guide": _guide_out(guide)})


@router.post("/guides/{guide_id}/logs")
async def add_log(guide_id: str, request: Request, me: AppDevice) -> Response:
    store = _guides(request)
    body = await read_json(request)

    async def create() -> tuple[int, Any]:
        # Inside the replayed part: a retry after the guide went still gets its log back.
        guide = store.get(guide_id)
        if guide is None:
            raise not_found("No such guide.")
        return 201, {"log": _log_out(store, store.add_log(log_in(body, guide)))}

    return await idempotent(request, me.id, create, body)


@router.get("/logs")
async def logs_of_period(
    request: Request,
    me: AppDevice,
    start: str = Query("", alias="from"),
    end: str = Query("", alias="to"),
) -> Response:
    store = _guides(request)
    start, end = _period(start, end)
    latest = store.logs(limit=1)
    content = {
        "from": start,
        "to": end,
        "logs": [_log_out(store, log) for log in store.logs_between(start, end)],
        "weeks": store.recent_weeks(end),
        "latest": _log_out(store, latest[0]) if latest else None,
    }
    return respond(request, content)


@router.get("/logs/{log_id}")
async def get_log(log_id: str, request: Request, me: AppDevice) -> Response:
    store = _guides(request)
    log = store.get_log(log_id)
    if log is None:
        raise not_found("No such log.")
    guide = store.get(log["guide_id"])
    shown = {"log": _log_out(store, log), "guide": personal(guide) if guide else None}
    return respond(request, shown)


@router.put("/logs/{log_id}")
async def update_log(log_id: str, request: Request, me: AppDevice) -> Response:
    store = _guides(request)
    body = await read_json(request)
    old = store.get_log(log_id)
    if old is None:
        raise not_found("No such log.")
    # The guide may have been deleted since: the session keeps the title it had.
    guide = {"id": old["guide_id"], "title": old.get("guide_title", "")}
    updated = store.update_log(log_id, log_in(body, guide))
    if updated is None:
        raise not_found("No such log.")
    return respond(request, {"log": _log_out(store, updated)})


@router.delete("/logs/{log_id}")
async def delete_log(log_id: str, request: Request, me: AppDevice) -> Response:
    if not _guides(request).delete_log(log_id):
        raise not_found("No such log.")
    return no_content()


def exercise_key(name: str) -> str:
    """What two spellings of one exercise share: "Goblet  squat" is "goblet squat"."""
    return unicodedata.normalize("NFC", folded(name)).casefold()


# Logs stored by older versions, or edited by hand, may hold any shape: the history reads
# them as the contract's types, and skips what it can't.


def _items(value: Any) -> list[dict[str, Any]]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _text(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, str | int | float):
        return ""
    return str(value)


def _figure(value: Any) -> int | float | None:
    return None if isinstance(value, bool) or not isinstance(value, int | float) else value


def exercise_history(logs: list[dict[str, Any]], name: str, limit: int) -> list[dict[str, Any]]:
    """Each time the exercise was logged, as the logs come (latest first), in the order of
    its circuits within a log: one exercise done in two circuits is two entries."""
    key = exercise_key(name)
    entries: list[dict[str, Any]] = []
    for log in logs:
        for circuit in _items(log.get("circuits")):
            for exercise in _items(circuit.get("exercises")):
                if not isinstance(exercise.get("name"), str):
                    continue
                if exercise_key(exercise["name"]) != key:
                    continue
                entries.append(
                    {
                        "log_id": log.get("id"),
                        "day": log.get("day"),
                        "session": _text(log.get("session")),
                        "reps": _text(exercise.get("reps")),
                        "load": _text(exercise.get("load")),
                        "done": exercise.get("done", True) is not False,
                        "efforts": [
                            {
                                "round": _figure(effort.get("round")),
                                "rpe": _figure(effort.get("rpe")),
                                "note": _text(effort.get("note")),
                            }
                            for effort in _items(exercise.get("efforts"))
                        ],
                    }
                )
                if len(entries) == limit:
                    return entries
    return entries


@router.get("/exercises/history")
async def history_of_exercise(
    request: Request,
    me: AppDevice,
    name: str = "",
    guide_id: str = "",
    limit: str = "",
) -> Response:
    store = _guides(request)
    asked = folded(name)
    if not asked:
        raise invalid("name", "name is required: the exercise's name, as in its guide.")
    if len(asked) > EXERCISE_NAME_LIMIT:
        raise invalid("name", f"name is too long (at most {EXERCISE_NAME_LIMIT} characters).")
    if guide_id and not GUIDE_ID.fullmatch(guide_id):
        raise invalid("guide_id", "guide_id must be a guide's id, such as upper-body.")
    if not limit:
        count = HISTORY_DEFAULT
    elif re.fullmatch(r"[1-9][0-9]{0,2}", limit) and int(limit) <= HISTORY_MAX:
        count = int(limit)
    else:
        raise invalid("limit", f"limit must be a whole number from 1 to {HISTORY_MAX}.")
    logs = store.logs(guide_id or None, limit=MAX_LOGS)
    return respond(request, {"name": asked, "entries": exercise_history(logs, asked, count)})


# --- Planned sessions (API §9.1) ---------------------------------------------------------


@router.get("/workouts/schedule")
async def get_workout_schedule(request: Request, me: AppDevice) -> Response:
    return respond(request, schedule_out(_guides(request), datetime.now(UTC)))


@router.put("/workouts/schedule")
async def put_workout_schedule(request: Request, me: AppDevice) -> Response:
    """Replaces the planned sessions whole; ``tz`` (the phone's zone) is kept when left out."""
    store = _guides(request)
    body = await read_json(request)
    try:
        slots = check_slots(body.get("slots"))
    except ScheduleError as exc:
        raise invalid(exc.field, str(exc)) from exc
    tz = body.get("tz")
    kept = store.schedule().get("tz") if tz is None else zone_name(tz)
    store.save_schedule({"slots": [slot.json() for slot in slots], "tz": kept or store.timezone})
    return respond(request, schedule_out(store, datetime.now(UTC)))


# --- Images (API §9.4) -------------------------------------------------------------------


def image_response(request: Request, path: Path | None, media_type: str) -> Response:
    """A stored picture: its name is its content's hash, so it never changes and its
    ETag is that hash."""
    if path is None:
        raise not_found("No such image.")
    etag = f'"{path.stem}"'
    headers = {**HEADERS, "Cache-Control": IMMUTABLE, "ETag": etag}
    if _matches(request.headers.get("if-none-match", ""), etag):
        return Response(status_code=304, headers=headers)
    return Response(path.read_bytes(), media_type=media_type, headers=headers)


@router.get("/images/{name}")
async def guide_image(name: str, request: Request, me: AppDevice) -> Response:
    path = _guides(request).image(name)
    extension = name.rsplit(".", 1)[-1]
    media_type = next((m for m, e in IMAGE_EXTENSIONS.items() if e == extension), "")
    return image_response(request, path, media_type)
