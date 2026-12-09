"""Where the user is, from the Lineup app on their phone (docs/location.md, hub-api.md §15).

The app sends a position when the phone reports a significant location change or a visit (an
arrival, a departure), every 100 m or so with its regular tracking on, and an enter or exit
when it crosses one of the zones the hub names (home, the spots in season, the places of
``LOCATION_ZONES`` and the app's own). The hub keeps the last position (with the phone's
battery when sent), the latest zone transitions, and per phone whether its regular tracking
is on (hub_lost_phone.py): a new position replaces the previous one, and the transitions
list is cut to a few entries. That file is in the hub's folder.

Apart, every position is also kept as many days as the user chose (hub_location_history.py),
read as stays by Lineup (``GET /location/history``) and the assistant's
get_my_location_history, never by the memory, the notes or the journal.

The app turning the sharing off deletes both (``DELETE /location``). A zone transition
also wakes the scheduled tasks that wait for it (``on_zone:``, tasks.py).

The app also adds its own places (``POST /location/zones``), kept in ``places.json`` of the
hub's folder after the ones of the configuration, and changes or deletes them; the
configuration's stay as they are. The tasks that wait for a zone are listed, written,
changed and deleted from the app too (``/location/tasks``): files of the server's own tasks
folder in the notes repository (``TASKS_STORE=github``), as schedule_task writes them.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Request, Response

from lineup_agent.config import HomeNow, LocationZone, Settings, home_now, in_season
from lineup_agent.hub import (
    ROUTE,
    AppDevice,
    HubError,
    choice_field,
    idempotent,
    invalid,
    no_content,
    not_found,
    read_json,
    respond,
    visible,
)
from lineup_agent.hub_cache import CachedFile, HubCache, cache_of
from lineup_agent.hub_location_history import (
    HISTORY_DB,
    MAX_DAYS,
    MAX_LOST_PHONE_HOURS,
    SETTINGS_FILE,
    HistorySettings,
    LocationHistory,
    iso,
    parse_instant,
)
from lineup_agent.hub_location_history import (
    distance_m as distance_m,
)
from lineup_agent.hub_notes import (
    DETAILS_LIMIT,
    TITLE_LIMIT,
    _delete,
    _no_secret,
    _now,
    _written,
    editable,
    free_text,
    taken_in,
    upstream,
    write_note,
)
from lineup_agent.hub_passkeys import check_positions, positions_refusal
from lineup_agent.hub_store import Device
from lineup_agent.i18n import strings
from lineup_agent.tools.assistant_notes import (
    RepoFile,
    front_matter,
    with_body,
    with_field,
    without_field,
)
from lineup_agent.tools.assistant_reminders import zone_names, zone_paused, zone_trigger
from lineup_agent.tools.base import ToolError

if TYPE_CHECKING:
    from lineup_agent.tools.place_names import PlaceNamer

log = logging.getLogger(__name__)

# iOS monitors at most 20 regions per app.
MAX_ZONES = 20
KEPT_TRANSITIONS = 20
HOME_ZONE_ID = "home"
HOME_RADIUS_M = 120
SPOT_RADIUS_M = 500
MIN_RADIUS_M = 100
MAX_RADIUS_M = 5000
NAME_LIMIT = 60
# Positions this far from a zone's centre, beyond its radius, still read as "near" it.
NEAR_M = 2000
# How the phone got a position: a significant change, a zone's boundary, the app in front,
# regular tracking's updates, a visit (an arrival or a departure). GET /location/zones lists
# them, so an app maps the ones an older hub would refuse to "significant".
SOURCES = ("significant", "region", "manual", "continuous", "visit")
# Whether regular tracking is on on the phone that sent a position.
TRACKING = ("regular", "light")
# A transition the app could only send this late (offline, then retried) is kept, but the
# zone tasks no longer run for it: a departure told hours later is no departure.
LATE_TRANSITION = timedelta(minutes=30)
KINDS = ("enter", "exit")
# A period asked of the history: this many stays at most per page.
HISTORY_PAGE = 200
HISTORY_PAGE_MAX = 1000
# Without a period, the history answers these last days (fewer when fewer are kept).
HISTORY_DEFAULT_DAYS = 3
LOCATION_FILE = "location.json"
PLACES_FILE = "places.json"
# Zone tasks started by hand, kept so they run to the end.
_RUNS: set[asyncio.Task] = set()
_DAY = re.compile(r"\A[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")

router = APIRouter(prefix=ROUTE, include_in_schema=False)

Transition = dict[str, Any]
OnTransition = Callable[[Transition], Awaitable[None]]


def now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def zone_id(name: str) -> str:
    slug = "".join(c if c.isalnum() else "-" for c in name.strip().lower())
    return "-".join(part for part in slug.split("-") if part) or "zone"


def home_name(settings: Settings) -> str:
    """The home zone's name: LOCATION_HOME_NAME, else the word for home in LANGUAGE."""
    return settings.location_home_name.strip() or strings(settings.language).home_zone_name


def zones_of(
    settings: Settings, home: HomeNow | None = None, places: list[dict[str, Any]] | None = None
) -> list[dict[str, Any]]:
    """The zones the app watches: home first, then the wind and surf spots in season, the
    places of LOCATION_ZONES and the app's own ``places``, at most MAX_ZONES, with distinct
    ids. Only the app's own are ``editable``."""
    where = home_now(
        home
        if home is not None
        else (
            (settings.home_latitude, settings.home_longitude)
            if settings.home_latitude is not None and settings.home_longitude is not None
            else None
        )
    )()
    zones: list[dict[str, Any]] = []
    if where is not None:
        zones.append(
            {
                "id": HOME_ZONE_ID,
                "name": home_name(settings),
                "latitude": where[0],
                "longitude": where[1],
                "radius_m": HOME_RADIUS_M,
                "home": True,
                "source": "home",
                "editable": False,
            }
        )
    today = datetime.now(UTC).date()
    candidates: list[tuple[dict[str, Any], str]] = [
        (
            LocationZone(
                name=s.name, latitude=s.latitude, longitude=s.longitude, radius_m=SPOT_RADIUS_M
            ).model_dump(),
            "spot",
        )
        for s in [*settings.wind_spots, *settings.surf_spots]
        if in_season(s, today)
    ]
    candidates.extend((zone.model_dump(), "config") for zone in settings.location_zones)
    candidates.extend((place, "app") for place in places or [])
    seen = {z["id"] for z in zones}
    for zone, source in candidates:
        zid = zone.get("id") or zone_id(zone["name"])
        if zid in seen or len(zones) >= MAX_ZONES:
            continue
        seen.add(zid)
        zones.append(
            {
                "id": zid,
                "name": zone["name"],
                "latitude": zone["latitude"],
                "longitude": zone["longitude"],
                "radius_m": zone["radius_m"],
                "home": False,
                "source": source,
                "editable": source == "app",
            }
        )
    return zones


def _save(file: Path, data: Any) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    tmp = file.with_name(file.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(file)


@dataclass
class Location:
    """What the hub keeps: the last position, the latest zone transitions, and per phone
    whether its regular tracking is on and what the lost-phone watch already did
    (hub_lost_phone.py)."""

    last: dict[str, Any] | None = None
    transitions: list[Transition] | None = None
    phones: dict[str, dict[str, Any]] | None = None

    def as_json(self) -> dict[str, Any]:
        return {"last": self.last, "transitions": self.transitions or []}

    def kept(self) -> dict[str, Any]:
        return {**self.as_json(), "phones": self.phones or {}}


class LocationStore:
    def __init__(self, file: Path) -> None:
        self._file = file
        self._listeners: list[OnTransition] = []

    def observe(self, listener: OnTransition) -> None:
        self._listeners.append(listener)

    def read(self) -> Location:
        try:
            data = json.loads(self._file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return Location()
        if not isinstance(data, dict):
            return Location()
        last = data.get("last")
        transitions = data.get("transitions")
        phones = data.get("phones")
        return Location(
            last if isinstance(last, dict) else None,
            [t for t in transitions if isinstance(t, dict)]
            if isinstance(transitions, list)
            else [],
            {k: v for k, v in phones.items() if isinstance(v, dict)}
            if isinstance(phones, dict)
            else {},
        )

    def _write(self, location: Location) -> None:
        try:
            _save(self._file, location.kept())
        except OSError as exc:
            log.exception("Could not write %s", self._file)
            raise HubError(503, "storage", "The hub could not keep the position.") from exc

    def record(self, fix: dict[str, Any]) -> bool:
        """Keeps a position unless the one kept was recorded later (iOS hands a cached,
        older fix when the app starts watching, a visit comes late): back, whether it was
        kept. Its phone's tracking and battery are kept either way."""
        location = self.read()
        changed = _note_phone(location, fix)
        kept = _parse(location.last.get("recorded_at")) if location.last else None
        recorded = _parse(fix["recorded_at"])
        newer = kept is None or recorded is None or recorded >= kept
        if newer:
            location.last = fix
        elif (
            location.last is not None
            and "battery" in fix
            and fix["device"] == location.last.get("device")
        ):
            location.last["battery"] = fix["battery"]
        if newer or changed:
            self._write(location)
        return newer

    def phone(self, device: str) -> dict[str, Any]:
        return (self.read().phones or {}).get(device, {})

    def mark_phone(self, device: str, **values: Any) -> None:
        """What the lost-phone watch did for a phone (hub_lost_phone.py)."""
        location = self.read()
        phones = location.phones or {}
        phones[device] = {**phones.get(device, {}), **values}
        location.phones = phones
        self._write(location)

    def transition(self, transition: Transition) -> Transition | None:
        """Keeps a zone transition, unless it repeats the zone's latest one (iOS may report
        an enter twice); back: the transition kept, None when dropped."""
        location = self.read()
        kept = location.transitions or []
        latest = next((t for t in kept if t.get("zone") == transition["zone"]), None)
        if latest is not None and latest.get("kind") == transition["kind"]:
            return None
        location.transitions = [transition, *kept][:KEPT_TRANSITIONS]
        self._write(location)
        return transition

    def clear(self) -> None:
        self._file.unlink(missing_ok=True)

    async def notify(self, transition: Transition) -> None:
        for listener in self._listeners:
            try:
                await listener(transition)
            except Exception:
                log.exception("Zone transition listener failed")


class PlaceStore:
    """The places the app added, in the order it added them."""

    def __init__(self, file: Path) -> None:
        self._file = file

    def read(self) -> list[dict[str, Any]]:
        try:
            data = json.loads(self._file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        places = data.get("places") if isinstance(data, dict) else None
        return [p for p in places if isinstance(p, dict)] if isinstance(places, list) else []

    def write(self, places: list[dict[str, Any]]) -> None:
        _save(self._file, {"places": places})


class HubLocation:
    def __init__(
        self,
        store: LocationStore,
        zones: Callable[[], list[dict[str, Any]]],
        places: PlaceStore | None = None,
        history: LocationHistory | None = None,
        namer: PlaceNamer | None = None,
    ) -> None:
        self.store = store
        self.zones = zones
        self.places = places
        self.history = history
        self.namer = namer
        if history is not None and namer is not None:
            history.namer = namer

    def record(self, fix: dict[str, Any]) -> bool:
        """Keeps the position as the last one (when it is the latest) and in the history."""
        if self.history is not None:
            self.history.add(fix)
        return self.store.record(fix)

    def clear(self) -> None:
        self.store.clear()
        if self.history is not None:
            self.history.clear()


def _note_phone(location: Location, fix: dict[str, Any]) -> bool:
    """Whether the phone's regular tracking is on, as its newest position says; back,
    whether that changed."""
    if "tracking" not in fix:
        return False
    phones = location.phones or {}
    before = phones.get(fix["device"], {})
    if before.get("tracking") == fix["tracking"]:
        return False
    phones[fix["device"]] = {**before, "tracking": fix["tracking"], "since": fix["received_at"]}
    location.phones = phones
    return True


def _location(request: Request) -> HubLocation:
    location: HubLocation | None = getattr(request.app.state, "hub_location", None)
    if location is None:
        raise not_found("Location sharing is off on this server (LOCATION_ENABLED).")
    return location


def _parse(instant: Any) -> datetime | None:
    if not isinstance(instant, str):
        return None
    try:
        return datetime.fromisoformat(instant.replace("Z", "+00:00"))
    except ValueError:
        return None


def _number(
    body: dict[str, Any], key: str, low: float, high: float, *, required: bool
) -> float | None:
    value = body.get(key)
    if value is None:
        if required:
            raise invalid(key, f"{key} is required.")
        return None
    if isinstance(value, bool) or not isinstance(value, int | float) or not low <= value <= high:
        raise invalid(key, f"{key} must be a number between {low:g} and {high:g}.")
    return float(value)


def _instant(body: dict[str, Any], key: str) -> str:
    value = body.get(key)
    if value is None:
        return now_iso()
    if not isinstance(value, str):
        raise invalid(key, f"{key} must be an ISO 8601 instant.")
    try:
        when = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise invalid(key, f"{key} must be an ISO 8601 instant.") from exc
    if when.tzinfo is None:
        raise invalid(key, f"{key} must carry its time zone.")
    return when.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def fix_of(body: dict[str, Any], device: str) -> dict[str, Any]:
    """A position as kept. ``tracking``, ``battery`` and a visit's ``arrived_at`` and
    ``departed_at`` only when the app sent them (an older app sends none)."""
    source = choice_field(body, "source", SOURCES) if "source" in body else "significant"
    fix = {
        "latitude": _number(body, "latitude", -90, 90, required=True),
        "longitude": _number(body, "longitude", -180, 180, required=True),
        "accuracy_m": _number(body, "accuracy_m", 0, 100_000, required=False),
        "recorded_at": _instant(body, "recorded_at"),
        "received_at": now_iso(),
        "source": source,
        "device": device,
    }
    if "tracking" in body:
        fix["tracking"] = choice_field(body, "tracking", TRACKING)
    if body.get("battery") is not None:
        fix["battery"] = _number(body, "battery", 0, 1, required=False)
    if source == "visit":
        for key in ("arrived_at", "departed_at"):
            if body.get(key) is not None:
                fix[key] = _instant(body, key)
        if "recorded_at" not in body:
            fix["recorded_at"] = fix.get("departed_at") or fix.get("arrived_at") or now_iso()
    return fix


@router.get("/location/zones")
async def zones(request: Request, _me: AppDevice) -> Response:
    return respond(request, {"zones": _location(request).zones(), "sources": list(SOURCES)})


def _refused(route: str, error: HubError) -> HubError:
    log.warning("%s refused: %s %s", route, error.status, error)
    return error


@router.put("/location")
async def put_location(request: Request, me: AppDevice) -> Response:
    location = _location(request)
    try:
        body = await read_json(request)
        fix = fix_of(body, me.id)
    except HubError as error:
        raise _refused("PUT /location", error) from None
    if location.record(fix):
        log.info("Position from %s (%s, recorded %s)", me.id, fix["source"], fix["recorded_at"])
    else:
        log.info("Position from %s older than the kept one, ignored", me.id)
    # The answer to the hub's request for a fresh position (hub_locate.py), once it is kept.
    locator = getattr(request.app.state, "hub_locator", None)
    if locator is not None and "request" in body:
        locator.answer(body["request"], me.id, fix)
    return respond(request, {"location": _location_for(request, me, location, fix)})


def _location_for(
    request: Request,
    me: Device,
    location: HubLocation,
    fix: dict[str, Any] | None,
    transition: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """What the hub keeps, for a device that may read past positions; for any other (a
    browser without a passkey check, a device paired with an untrusted code), only what it
    sent: a report must not read the last position and the latest transitions back."""
    if positions_refusal(request, me) is None:
        return location.store.read().as_json()
    return {"last": fix, "transitions": [transition] if transition else []}


@router.post("/location/transitions")
async def post_transition(request: Request, me: AppDevice) -> Response:
    location = _location(request)
    try:
        return await _post_transition(request, location, me)
    except HubError as error:
        if error.status == 422:
            raise _refused("POST /location/transitions", error) from None
        raise


async def _post_transition(request: Request, location: HubLocation, me: Device) -> Response:
    device = me.id
    body = await read_json(request)
    kind = choice_field(body, "kind", KINDS)
    zid = body.get("zone")
    zone = next((z for z in location.zones() if z["id"] == zid), None)
    if zone is None:
        raise invalid("zone", "zone must be the id of one of GET /location/zones.")
    transition = {
        "zone": zone["id"],
        "name": zone["name"],
        "home": zone["home"],
        "kind": kind,
        "at": _instant(body, "at"),
        "device": device,
    }
    fix = None
    if isinstance(body.get("position"), dict):
        fix = fix_of({**body["position"], "source": "region"}, device)
        location.record(fix)
    kept = location.store.transition(transition)
    if kept is not None:
        late = datetime.now(UTC) - (_parse(kept["at"]) or datetime.now(UTC)) > LATE_TRANSITION
        log.info(
            "Zone %s: %s at %s%s", kept["zone"], kept["kind"], kept["at"], " (late)" if late else ""
        )
        if not late:
            await location.store.notify(kept)
    return respond(
        request,
        {"transition": kept, "location": _location_for(request, me, location, fix, kept)},
    )


@router.get("/location")
async def get_location(request: Request, me: AppDevice) -> Response:
    """The last known position (with the phone's battery when it sent it) and the latest
    crossings: « Dernière position connue » in Lineup's places. A browser reads it only after
    a passkey check, as the history (hub_passkeys.py)."""
    location = _location(request)
    check_positions(request, me)
    return respond(request, {"location": location.store.read().as_json()})


@router.delete("/location")
async def delete_location(request: Request, _me: AppDevice) -> Response:
    _location(request).clear()
    return no_content()


def _history(location: HubLocation) -> LocationHistory:
    if location.history is None:
        raise not_found("The hub keeps no history of positions.")
    return location.history


def _query_instant(request: Request, key: str) -> datetime | None:
    value = request.query_params.get(key)
    if value is None:
        return None
    when = parse_instant(value)
    if when is None:
        raise invalid(key, f"{key} must be an ISO 8601 instant with its time zone.")
    return when


def _query_limit(request: Request) -> int:
    value = request.query_params.get("limit")
    if value is None:
        return HISTORY_PAGE
    if not value.isdigit() or not 1 <= int(value) <= HISTORY_PAGE_MAX:
        raise invalid("limit", f"limit must be a number from 1 to {HISTORY_PAGE_MAX}.")
    return int(value)


@router.get("/location/history")
async def location_history(request: Request, me: AppDevice) -> Response:
    """The stays of a period (``from``, ``to``; by default the last three days), newest
    first, ``limit`` at a time: ``next_to`` is the ``to`` of the next, older page. Places
    not named yet are named in the background; ``pending`` says how many. A browser reads
    them only after a passkey check (hub_passkeys.py)."""
    location = _location(request)
    check_positions(request, me)
    history = _history(location)
    now = datetime.now(UTC)
    end = _query_instant(request, "to") or now
    start = _query_instant(request, "from") or end - timedelta(
        days=min(HISTORY_DEFAULT_DAYS, max(history.days, 1))
    )
    if start >= end:
        raise invalid("from", "from must come before to.")
    limit = _query_limit(request)
    stays, next_end = history.stays(start, end, location.zones(), limit)
    pending = history.name_in_background(stays)
    oldest = history.cutoff()
    return respond(
        request,
        {
            "stays": [stay.as_json() for stay in stays],
            "from": iso(max(start, oldest)),
            "to": iso(end),
            "next_to": iso(datetime.fromtimestamp(next_end, UTC)) if next_end else None,
            "retention_days": history.days,
            "pending": pending,
        },
    )


@router.get("/location/settings")
async def location_settings(request: Request, _me: AppDevice) -> Response:
    return respond(request, _history(_location(request)).settings.as_json())


@router.put("/location/settings")
async def set_location_settings(request: Request, me: AppDevice) -> Response:
    """How many days of positions the hub keeps (lowered, the older ones go at once), and
    after how many hours of silence a phone on regular tracking is said lost (0: never).
    Each is optional; an older app sends ``history_days`` alone."""
    history = _history(_location(request))
    body = await read_json(request)
    days = body.get("history_days")
    hours = body.get("lost_phone_hours")
    if days is None and hours is None:
        raise invalid("history_days", "history_days or lost_phone_hours is required.")
    if days is not None and not _whole_up_to(days, MAX_DAYS):
        raise invalid("history_days", f"history_days must be a whole number from 0 to {MAX_DAYS}.")
    if hours is not None and not _whole_up_to(hours, MAX_LOST_PHONE_HOURS):
        raise invalid(
            "lost_phone_hours",
            f"lost_phone_hours must be a whole number from 0 to {MAX_LOST_PHONE_HOURS}.",
        )
    if hours is not None:
        history.settings.set_lost_phone_hours(hours, me.id)
        log.info("Lost phone said after %d hour(s) of silence, by %s", hours, me.id)
    if days is not None:
        before = history.days
        dropped = history.set_days(days, me.id)
        log.info(
            "Location history kept %d day(s), was %d, by %s; %d position(s) deleted",
            days,
            before,
            me.id,
            dropped,
        )
    return respond(request, history.settings.as_json())


def _whole_up_to(value: Any, high: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= high


def open_location(
    app: Any, settings: Settings, home: HomeNow | None, namer: PlaceNamer | None = None
) -> HubLocation | None:
    """The hub's location store, when the hub and LOCATION_ENABLED are on."""
    if not (settings.hub_enabled and settings.location_enabled):
        app.state.hub_location = None
        return None
    folder = Path(settings.hub_path)
    places = PlaceStore(folder / PLACES_FILE)
    location = HubLocation(
        LocationStore(folder / LOCATION_FILE),
        lambda: zones_of(settings, home, places.read()),
        places,
        LocationHistory(
            folder / HISTORY_DB,
            HistorySettings(
                folder / SETTINGS_FILE,
                settings.location_history_days,
                settings.location_lost_phone_hours,
            ),
        ),
        namer,
    )
    app.state.hub_location = location
    return location


# --- The app's own places ----------------------------------------------------------------


def _places(location: HubLocation) -> PlaceStore:
    if location.places is None:
        raise not_found("The hub keeps no places of its own.")
    return location.places


def _name(body: dict[str, Any]) -> str:
    value = body.get("name")
    if not isinstance(value, str):
        raise invalid("name", "name is required.")
    name = " ".join(visible(value).split())
    if not name:
        raise invalid("name", "name is required.")
    if len(name) > NAME_LIMIT:
        raise invalid("name", f"name is too long (at most {NAME_LIMIT} characters).")
    return name


def place_form(body: dict[str, Any]) -> dict[str, Any]:
    radius = _number(body, "radius_m", MIN_RADIUS_M, MAX_RADIUS_M, required=False)
    return {
        "name": _name(body),
        "latitude": _number(body, "latitude", -90, 90, required=True),
        "longitude": _number(body, "longitude", -180, 180, required=True),
        "radius_m": round(radius if radius is not None else HOME_RADIUS_M),
    }


def _named_alike(zones: list[dict[str, Any]], name: str, but: str | None = None) -> bool:
    return any(
        z["id"] != but and (z["name"].casefold() == name.casefold() or z["id"] == zone_id(name))
        for z in zones
    )


def _free_id(name: str, taken: set[str]) -> str:
    base = zone_id(name)
    zid, n = base, 2
    while zid in taken:
        zid, n = f"{base}-{n}", n + 1
    return zid


def _zone(location: HubLocation, zid: str) -> dict[str, Any]:
    zone = next((z for z in location.zones() if z["id"] == zid), None)
    if zone is None:
        raise not_found("No such zone.")
    return zone


@router.post("/location/zones")
async def add_zone(request: Request, me: AppDevice) -> Response:
    location = _location(request)
    places = _places(location)
    body = await read_json(request)

    async def create() -> tuple[int, Any]:
        form = place_form(body)
        zones = location.zones()
        if len(zones) >= MAX_ZONES:
            raise HubError(409, "too_many", f"iOS watches {MAX_ZONES} places at most.")
        if _named_alike(zones, form["name"]):
            raise HubError(409, "name_taken", "A place already has this name.")
        kept = places.read()
        place = {"id": _free_id(form["name"], {p["id"] for p in kept}), **form}
        places.write([*kept, place])
        return 201, {"zone": _zone(location, place["id"])}

    return await idempotent(request, me.id, create, body)


@router.put("/location/zones/{zid}")
async def update_zone(zid: str, request: Request, me: AppDevice) -> Response:
    """An app place: its name, position and radius. The tasks waiting for it follow a new
    name."""
    location = _location(request)
    places = _places(location)
    form = place_form(await read_json(request))
    kept = places.read()
    place = next((p for p in kept if p.get("id") == zid), None)
    if place is None:
        _zone(location, zid)
        raise HubError(409, "read_only", "This place comes from the hub's configuration.")
    if _named_alike(location.zones(), form["name"], but=zid):
        raise HubError(409, "name_taken", "A place already has this name.")
    old = place["name"]
    places.write([{**p, **form} if p.get("id") == zid else p for p in kept])
    if old != form["name"]:
        await _follow_zone(request, old, form["name"])
    return respond(request, {"zone": _zone(location, zid)})


@router.delete("/location/zones/{zid}")
async def delete_zone(zid: str, request: Request, me: AppDevice) -> Response:
    """An app place, and the tasks waiting for it; one gone already answers 204 too."""
    location = _location(request)
    places = _places(location)
    kept = places.read()
    place = next((p for p in kept if p.get("id") == zid), None)
    if place is None:
        if any(z["id"] == zid for z in location.zones()):
            raise HubError(409, "read_only", "This place comes from the hub's configuration.")
        return no_content()
    places.write([p for p in kept if p.get("id") != zid])
    await _follow_zone(request, place["name"], None)
    return no_content()


async def _follow_zone(request: Request, old: str, new: str | None) -> None:
    """The waiting tasks of the place named ``old``: renamed ``new``, or without it, a task
    deleted with the last of its places."""
    cache: HubCache | None = getattr(request.app.state, "hub_cache", None)
    if cache is None or cache.own_tasks is None:
        return
    location: HubLocation | None = getattr(request.app.state, "hub_location", None)
    known = [z["name"] for z in location.zones()] if location is not None else []
    for cached in _task_files(cache):
        trigger = zone_trigger(cached.note[0])
        if trigger is None:
            continue
        names = zone_names(trigger[1], [*known, old])
        if not any(name.casefold() == old.casefold() for name in names):
            continue
        kept = [
            new if name.casefold() == old.casefold() else name
            for name in names
            if new is not None or name.casefold() != old.casefold()
        ]
        try:
            current = await cache.writer.get(cached.path)
            if current is None:
                continue
            if not kept:
                await cache.writer.remove(current, "delete with its place")
            else:
                note = with_field(current.text, "on_zone", f"{trigger[0]} {', '.join(kept)}")
                await cache.writer.replace(current, note, "follow the place of")
        except ToolError as exc:
            log.warning("The task %s did not follow its place: %s", cached.path, exc)


# --- The tasks waiting for a zone --------------------------------------------------------


def _task_files(cache: HubCache) -> list[CachedFile]:
    folder = cache.own_tasks
    if folder is None:
        return []
    return [f for f in cache.folder(folder) if f.path.endswith(".md")]


def zone_task_item(cached: CachedFile, zones: list[dict[str, Any]]) -> dict[str, Any]:
    """A task file as the app shows it. ``zone`` and ``zone_name`` are its first place, for
    the apps that know one place only; ``zones`` the ids of the places that still exist."""
    meta, body = cached.note
    kind, line = zone_trigger(meta) or ("enter", "")
    places = [
        (next((z for z in zones if z["name"].casefold() == name.casefold()), None), name)
        for name in zone_names(line, (z["name"] for z in zones)) or [""]
    ]
    first, first_name = places[0]
    return {
        "id": cached.id,
        "rev": cached.rev,
        "zone": first["id"] if first else None,
        "zone_name": first["name"] if first else first_name,
        "zones": [zone["id"] for zone, _ in places if zone],
        "zone_names": [zone["name"] if zone else name for zone, name in places if name],
        "kind": kind,
        "title": meta.get("title") or cached.id,
        "request": body,
        "until": meta.get("until") or None,
        "enabled": not zone_paused(meta),
        "builtin": False,
    }


DEPARTURE_TASK_ID = "departure"


def departure_item(
    zones: list[dict[str, Any]], enabled: bool, language: str = "en"
) -> dict[str, Any] | None:
    """The departure check (departure.py) as a task of home that cannot be changed, only
    turned off: it is code, not a file. None without a home zone."""
    home = next((z for z in zones if z["home"]), None)
    if home is None:
        return None
    s = strings(language)
    return {
        "id": DEPARTURE_TASK_ID,
        "rev": None,
        "zone": home["id"],
        "zone_name": home["name"],
        "zones": [home["id"]],
        "zone_names": [home["name"]],
        "kind": "exit",
        "title": s.departure_task_title,
        "request": s.departure_task_request,
        "until": None,
        "enabled": enabled,
        "builtin": True,
    }


def _departure(request: Request) -> Any:
    """The departure check when it learns of a departure by itself (Lineup's zone, the
    Wi-Fi), the only case where the app shows it; else None."""
    departure = getattr(request.app.state, "departure", None)
    return departure if departure is not None and departure.automatic else None


def _language(request: Request) -> str:
    settings = getattr(request.app.state, "settings", None)
    return getattr(settings, "language", "en")


def _own_folder(cache: HubCache) -> str:
    if cache.own_tasks is None:
        raise not_found("The hub has no tasks folder (TASKS_STORE=github).")
    return cache.own_tasks


def zone_task_form(body: dict[str, Any], zones: list[dict[str, Any]]) -> dict[str, Any]:
    kind = choice_field(body, "kind", KINDS)
    ids = body.get("zones")
    if ids is None:
        ids = [body.get("zone")]
    if not isinstance(ids, list) or not ids:
        raise invalid("zones", "zones must list ids of GET /location/zones.")
    chosen: list[dict[str, Any]] = []
    for zid in ids:
        zone = next((z for z in zones if z["id"] == zid), None)
        if zone is None:
            raise invalid("zones", "zones must list ids of GET /location/zones.")
        if zone not in chosen:
            chosen.append(zone)
    enabled = body.get("enabled", True)
    if not isinstance(enabled, bool):
        raise invalid("enabled", "enabled must be true or false.")
    title = " ".join(free_text(body, "title", TITLE_LIMIT, required=True).split())
    request = free_text(body, "request", DETAILS_LIMIT, required=True)
    _no_secret("title", title)
    _no_secret("request", request)
    until = body.get("until") or None
    if until is not None:
        try:
            if not isinstance(until, str) or not _DAY.fullmatch(until):
                raise ValueError(until)
            date.fromisoformat(until)
        except ValueError as exc:
            raise invalid("until", 'until must be "YYYY-MM-DD".') from exc
    return {
        "title": title,
        "on_zone": f"{kind} {', '.join(z['name'] for z in chosen)}",
        "request": request,
        "until": until,
        "enabled": enabled,
        "sent_enabled": "enabled" in body,
    }


def _zone_task_path(cache: HubCache, task_id: str) -> str:
    path = f"{_own_folder(cache)}/{task_id}.md"
    cached = cache.file(path)
    if cached is None or zone_trigger(cached.note[0]) is None:
        raise not_found("No such zone task.")
    return path


@router.get("/location/tasks")
async def list_zone_tasks(request: Request, _me: AppDevice) -> Response:
    """The waiting tasks of the server's own folder that run on a zone transition."""
    zones = _location(request).zones()
    cache = cache_of(request)
    tasks = [
        zone_task_item(f, zones)
        for f in _task_files(cache)
        if f.note[0].get("title") and zone_trigger(f.note[0]) is not None
    ]
    tasks.sort(key=lambda t: (t["zone_name"].casefold(), t["kind"], t["title"].casefold()))
    departure = _departure(request)
    language = _language(request)
    if departure is not None and (item := departure_item(zones, departure.enabled, language)):
        tasks.insert(0, item)
    return respond(request, {"tasks": tasks})


@router.post("/location/tasks")
async def add_zone_task(request: Request, me: AppDevice) -> Response:
    location = _location(request)
    cache = cache_of(request)
    body = await read_json(request)

    async def create() -> tuple[int, Any]:
        zones = location.zones()
        form = zone_task_form(body, zones)
        folder = _own_folder(cache)
        now = _now(request)
        head = front_matter(
            {
                "title": form["title"],
                "on_zone": form["on_zone"],
                "until": form["until"],
                "paused": None if form["enabled"] else "yes",
                "created": f"{now:%Y-%m-%d %H:%M}",
            }
        )
        note = f"{head}\n{form['request']}\n"
        try:
            path = await cache.writer.create(
                folder, form["title"], note, f"{now:%Y-%m-%d}", taken_in(cache, f"{folder}/past")
            )
        except ToolError as exc:
            raise upstream(exc) from exc
        return 201, {"task": zone_task_item(_written(cache, path, note), zones)}

    return await idempotent(request, me.id, create, body)


@router.put("/location/tasks/{task_id}")
async def update_zone_task(task_id: str, request: Request, me: AppDevice) -> Response:
    """Its places, enter or exit, title, request and last day; the rest of the file stays."""
    zones = _location(request).zones()
    cache = cache_of(request)
    path = _zone_task_path(cache, task_id)
    form = zone_task_form(await read_json(request), zones)

    async def change(current: RepoFile) -> tuple[str, str]:
        editable(current.text, "task")
        note = with_field(current.text, "title", form["title"])
        note = with_field(note, "on_zone", form["on_zone"])
        note = (
            with_field(note, "until", form["until"])
            if form["until"]
            else without_field(note, "until")
        )
        if form["sent_enabled"]:
            note = _with_enabled(note, form["enabled"])
        note = with_body(note, form["request"])
        await cache.writer.replace(current, note, "update")
        return path, note

    written = await write_note(
        request, path, "zone task", lambda cached: zone_task_item(cached, zones), change
    )
    return respond(request, {"task": written})


def _with_enabled(note: str, enabled: bool) -> str:
    return without_field(note, "paused") if enabled else with_field(note, "paused", "yes")


@router.put("/location/tasks/{task_id}/enabled")
async def set_zone_task_enabled(task_id: str, request: Request, me: AppDevice) -> Response:
    """The app's switch: the task stays as it is, it runs or not. The departure check too."""
    body = await read_json(request)
    enabled = body.get("enabled")
    if not isinstance(enabled, bool):
        raise invalid("enabled", "enabled must be true or false.")
    zones = _location(request).zones()
    if task_id == DEPARTURE_TASK_ID:
        departure = _departure(request)
        language = _language(request)
        if departure is None or (item := departure_item(zones, enabled, language)) is None:
            raise not_found("The departure check does not watch leaving home on this server.")
        departure.set_enabled(enabled)
        return respond(request, {"task": item})
    cache = cache_of(request)
    path = _zone_task_path(cache, task_id)

    async def change(current: RepoFile) -> tuple[str, str]:
        editable(current.text, "task")
        note = _with_enabled(current.text, enabled)
        await cache.writer.replace(current, note, "turn on" if enabled else "turn off")
        return path, note

    written = await write_note(
        request, path, "zone task", lambda cached: zone_task_item(cached, zones), change
    )
    return respond(request, {"task": written})


@router.delete("/location/tasks/{task_id}")
async def delete_zone_task(task_id: str, request: Request, me: AppDevice) -> Response:
    if task_id == DEPARTURE_TASK_ID:
        raise not_found("The departure check is turned off, never deleted.")
    zones = _location(request).zones()
    cache = cache_of(request)
    folder = _own_folder(cache)
    if cache.file(f"{folder}/{task_id}.md") is not None:
        _zone_task_path(cache, task_id)
    return await _delete(
        request, task_id, (folder,), "zone task", lambda cached: zone_task_item(cached, zones)
    )


@router.post("/location/tasks/{task_id}/run")
async def run_zone_task(task_id: str, request: Request, me: AppDevice) -> Response:
    """The task starts now, as its transition would start it, marked as started by hand: the
    user tries it. Its answer comes the way task reports do."""
    zones = _location(request).zones()
    cache = cache_of(request)
    cached = cache.file(_zone_task_path(cache, task_id))
    assert cached is not None
    runner = getattr(request.app.state, "task_runner", None)
    if runner is None:
        raise HubError(503, "disabled", "The server runs no tasks (no way to reach the user).")
    meta, body = cached.note
    item = zone_task_item(cached, zones)
    transition = {
        "zone": item["zone"],
        "name": item["zone_name"],
        "kind": item["kind"],
        "at": now_iso(),
        "manual": True,
    }
    run = asyncio.create_task(runner.run_zone_task(meta, body, transition))
    _RUNS.add(run)
    run.add_done_callback(_run_done)
    return respond(request, {"task": item, "started_at": transition["at"]}, 202)


def _run_done(run: asyncio.Task) -> None:
    _RUNS.discard(run)
    if not run.cancelled() and (exc := run.exception()) is not None:
        log.warning("A zone task started by hand failed: %s", exc)
