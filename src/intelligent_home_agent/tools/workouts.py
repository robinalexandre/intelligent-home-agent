"""The user's sport sessions, read-only, from every source set up, merged into one list.

A source is anything with the attributes of `WorkoutSource`: a `name`, a few words for the
tool's description (`covers`) and `async sessions(since, until)`. Two are shipped:

- `WithingsWorkouts`: the workouts in Withings Health Mate, those it imports from the
  phone's health app included (an Apple Watch's, through Apple Health), through the
  Withings connection the scale already uses (`user.activity`).
- `Waterspeed`, optional: the user's sessions in the Waterspeed app (water sports: speed,
  jumps, spot), read through its web app's own `getActivities` function, signed in as the
  user with their Firebase refresh token, so it only ever answers with their own sessions.
  No other function is ever called. It is not a documented public API.

A session found in several sources (a wing session the watch recorded too) is given once:
the first source's sport and figures stay, the others fill what it lacks (calories, heart
rate). Other code reads the sessions through `Workouts.sessions`; `workout_dict` gives one
as the tool shows it.

What the user did is their own data, not public web: after it, the request opens no new
site of its own choosing (ToolContext.account_read).
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, Protocol
from zoneinfo import ZoneInfo

import httpx

from intelligent_home_agent.tools.base import Tool, ToolContext, ToolError

if TYPE_CHECKING:
    from intelligent_home_agent.tools.withings import Withings

KMH_PER_KNOT = 1.852
# Two records are one session when they overlap over this share of the shorter one.
SAME_SESSION_OVERLAP = 0.5
MAX_DAYS = 90
MAX_LISTED = 60


@dataclass(frozen=True)
class Workout:
    source: str
    sport: str
    start: datetime
    duration_s: float
    distance_km: float | None = None
    speed_max_kmh: float | None = None
    jumps: int | None = None
    jump_height_max_m: float | None = None
    spot: str | None = None
    name: str | None = None
    calories_kcal: float | None = None
    heart_rate_avg_bpm: float | None = None
    id: str = ""

    @property
    def end(self) -> datetime:
        return self.start + timedelta(seconds=self.duration_s)


class WorkoutSource(Protocol):
    """Where sport sessions come from. `sessions` raises ToolError when the source can't
    answer; the others still do."""

    name: str
    # What it brings, for the tool's description: "Withings Health Mate (...)".
    covers: str

    async def sessions(self, since: datetime, until: datetime) -> list[Workout]: ...


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _when(value: Any) -> datetime | None:
    """An ISO date, as Waterspeed gives its sessions' starts."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        found = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return found if found.tzinfo else found.replace(tzinfo=UTC)


# --- Withings (Health Mate, the phone's workouts included) --------------------------------

# Withings' workout categories (Measure v2 - Getworkouts) worth a name; others are "other".
WITHINGS_SPORTS = {
    1: "walk",
    2: "run",
    3: "hiking",
    4: "skating",
    5: "bmx",
    6: "bicycling",
    7: "swimming",
    # Withings has no wing foil category: such a session may land here.
    8: "surf",
    9: "kitesurfing",
    10: "windsurfing",
    11: "bodyboard",
    12: "tennis",
    13: "table tennis",
    14: "squash",
    15: "badminton",
    16: "lift weights",
    17: "fitness",
    18: "elliptical",
    19: "pilates",
    20: "basketball",
    21: "soccer",
    22: "football",
    23: "rugby",
    24: "volleyball",
    25: "water polo",
    26: "horse riding",
    27: "golf",
    28: "yoga",
    29: "dancing",
    30: "boxing",
    31: "fencing",
    32: "wrestling",
    33: "martial arts",
    34: "skiing",
    35: "snowboarding",
    36: "other",
    187: "rowing",
    188: "zumba",
    195: "climbing",
    196: "ice skating",
    272: "multi-sport",
    306: "indoor walk",
    307: "indoor running",
    308: "indoor cycling",
    455: "stand up paddle",
    456: "padel",
    490: "beach volleyball",
    491: "stair stepper",
    492: "skateboarding",
    494: "kayaking",
    495: "canoeing",
    496: "sailing",
    498: "trail running",
    502: "scuba diving",
    507: "paragliding",
    521: "triathlon",
    523: "mountain biking",
    524: "gravel biking",
    525: "e-biking",
    529: "backcountry skiing",
    530: "nordic skiing",
    546: "crossfit",
    550: "hiit",
    552: "stretching",
    566: "nordic walking",
    570: "jump rope",
    571: "calisthenics",
}


def withings_workout(serie: dict[str, Any]) -> Workout | None:
    """A Getworkouts serie; Withings sends 0 for what the device did not measure."""
    start, end = _number(serie.get("startdate")), _number(serie.get("enddate"))
    if start is None or end is None:
        return None
    data = serie.get("data") if isinstance(serie.get("data"), dict) else {}

    def measured(key: str) -> float | None:
        value = _number(data.get(key))
        return value if value else None

    duration = end - start - (measured("pause_duration") or 0)
    if duration <= 0:
        return None
    distance = measured("distance")
    category = serie.get("category")
    return Workout(
        source="withings",
        sport=WITHINGS_SPORTS.get(category, "other") if isinstance(category, int) else "other",
        start=datetime.fromtimestamp(start, tz=UTC),
        duration_s=duration,
        distance_km=round(distance / 1000, 3) if distance else None,
        calories_kcal=measured("calories"),
        heart_rate_avg_bpm=measured("hr_average"),
        id=str(serie.get("id") or ""),
    )


class WithingsWorkouts:
    name = "withings"
    covers = "Withings Health Mate (the watch's and the phone's workouts: calories, heart rate)"

    def __init__(self, withings: Withings) -> None:
        self._withings = withings

    async def sessions(self, since: datetime, until: datetime) -> list[Workout]:
        series = await self._withings.workouts(since.date(), until.date())
        found = (withings_workout(serie) for serie in series)
        return [w for w in found if w is not None and since <= w.start <= until]


# --- Waterspeed ---------------------------------------------------------------------------

WATERSPEED_TOKEN_URL = "https://securetoken.googleapis.com/v1/token"  # noqa: S105 - an endpoint
WATERSPEED_FUNCTIONS_URL = "https://us-central1-waterspeedapp.cloudfunctions.net"
# The web app's public Firebase config (served to every visitor): its web API key, when
# the settings give none.
WATERSPEED_CONFIG_URL = "https://waterspeedapp.web.app/__/firebase/init.json"
# The only function this module calls: it reads the signed-in user's own sessions.
WATERSPEED_LIST_FUNCTION = "getActivities"
WATERSPEED_PAGE_SIZE = 500
WATERSPEED_MAX_PAGES = 4
WATERSPEED_RELOGIN = (
    "a new WATERSPEED_REFRESH_TOKEN must be set (docs/health.md, Waterspeed; or "
    "scripts/waterspeed_login.py)."
)
# Waterspeed's numeric sport types, when a row only gives that.
WATERSPEED_SPORTS = (
    "other sailing windsurf sup kite kayak powerboat moto surf outrigging windfoil "
    "waterskiing wakeboard rowing kitefoil hydrofoil foil dragonboat wing pedal canoe "
    "jetsurfing surfski tiki strapless snowkite icesailing wakesurf efoil prone pump "
    "downwind parawing surfoil"
).split()
# Waterspeed's names people say differently.
WATERSPEED_NAMES = {"wing": "wingfoil"}


class WaterspeedAuth:
    """Firebase ID tokens for the user's Waterspeed account, from its refresh token (which
    Firebase does not rotate); one refresh at a time."""

    def __init__(
        self,
        http: httpx.AsyncClient,
        api_key: str | None,
        refresh_token: str,
        clock: Any = time.monotonic,
    ) -> None:
        self._http = http
        self._api_key = api_key
        self._refresh_token = refresh_token
        self._clock = clock
        self._id_token: str | None = None
        self._expires_at = 0.0
        self._lock = asyncio.Lock()

    async def id_token(self, *, force: bool = False) -> str:
        async with self._lock:
            if not force and self._id_token and self._clock() < self._expires_at - 60:
                return self._id_token
            if not self._api_key:
                self._api_key = await self._public_api_key()
            try:
                resp = await self._http.post(
                    WATERSPEED_TOKEN_URL,
                    params={"key": self._api_key},
                    data={"grant_type": "refresh_token", "refresh_token": self._refresh_token},
                )
            except httpx.HTTPError as exc:
                raise ToolError(f"Waterspeed login unavailable: {type(exc).__name__}") from exc
            try:
                body = resp.json()
            except ValueError:
                body = {}
            if resp.status_code != 200 or not body.get("id_token"):
                raise ToolError(
                    f"Waterspeed refused the login (HTTP {resp.status_code}): " + WATERSPEED_RELOGIN
                )
            self._id_token = body["id_token"]
            self._expires_at = self._clock() + float(body.get("expires_in") or 3600)
            return self._id_token

    async def _public_api_key(self) -> str:
        try:
            resp = await self._http.get(WATERSPEED_CONFIG_URL)
            key = resp.json().get("apiKey") if resp.status_code == 200 else None
        except (httpx.HTTPError, ValueError, AttributeError) as exc:
            raise ToolError(f"Waterspeed unavailable: {type(exc).__name__}") from exc
        if not isinstance(key, str) or not key:
            raise ToolError(f"Waterspeed's web app gave no API key (HTTP {resp.status_code}).")
        return key


def waterspeed_workout(row: dict[str, Any]) -> Workout | None:
    start = _when(row.get("created_at"))
    duration = _number(row.get("duration"))
    if start is None or not duration or row.get("is_deleted"):
        return None
    sport = row.get("sport_type")
    if not isinstance(sport, str) or not sport:
        raw = row.get("raw_sport_type")
        known = isinstance(raw, int) and 0 <= raw < len(WATERSPEED_SPORTS)
        sport = WATERSPEED_SPORTS[raw] if known else "other"
    sport = WATERSPEED_NAMES.get(sport, sport)
    jumps = _number(row.get("jump_count"))
    return Workout(
        source="waterspeed",
        sport=sport,
        start=start,
        duration_s=duration,
        distance_km=_number(row.get("distance")),
        speed_max_kmh=_number(row.get("speed_max")),
        jumps=int(jumps) if jumps is not None else None,
        jump_height_max_m=_number(row.get("jump_height_max")),
        spot=row.get("city") or None,
        name=row.get("name") or None,
        id=str(row.get("id") or ""),
    )


class Waterspeed:
    name = "waterspeed"
    covers = "Waterspeed (water sports: speed, jumps, spot)"

    def __init__(
        self,
        http: httpx.AsyncClient,
        auth: WaterspeedAuth,
        functions_url: str = WATERSPEED_FUNCTIONS_URL,
    ) -> None:
        self._http = http
        self._auth = auth
        self._url = f"{functions_url.rstrip('/')}/{WATERSPEED_LIST_FUNCTION}"

    async def sessions(self, since: datetime, until: datetime) -> list[Workout]:
        found: list[Workout] = []
        cursor: str | None = None
        for _ in range(WATERSPEED_MAX_PAGES):
            data: dict[str, Any] = {
                "sort": "newest",
                "limit": WATERSPEED_PAGE_SIZE,
                "filters": {"from": since.isoformat(), "to": until.isoformat()},
            }
            if cursor:
                data["cursor"] = cursor
            result = await self._call(data)
            for row in result.get("activities") or []:
                if isinstance(row, dict) and (workout := waterspeed_workout(row)):
                    found.append(workout)
            cursor = result.get("nextCursor")
            if not cursor:
                break
        return found

    async def _call(self, data: dict[str, Any]) -> dict[str, Any]:
        resp = await self._send(data, await self._auth.id_token())
        if resp.status_code == 401:
            resp = await self._send(data, await self._auth.id_token(force=True))
        try:
            body = resp.json()
        except ValueError:
            body = {}
        if not isinstance(body, dict):
            body = {}
        if resp.status_code == 200 and isinstance(body.get("result"), dict):
            return body["result"]
        error = body.get("error") if isinstance(body.get("error"), dict) else {}
        if resp.status_code == 401:
            raise ToolError("Waterspeed refused the login: " + WATERSPEED_RELOGIN)
        raise ToolError(
            f"Waterspeed error (HTTP {resp.status_code}"
            + (f", {error['message']}" if isinstance(error.get("message"), str) else "")
            + ")."
        )

    async def _send(self, data: dict[str, Any], token: str) -> httpx.Response:
        try:
            return await self._http.post(
                self._url, json={"data": data}, headers={"Authorization": f"Bearer {token}"}
            )
        except httpx.HTTPError as exc:
            raise ToolError(f"Waterspeed unavailable: {type(exc).__name__}") from exc


# --- Every source, merged -----------------------------------------------------------------


def _overlap(a: Workout, b: Workout) -> float:
    shared = (min(a.end, b.end) - max(a.start, b.start)).total_seconds()
    shorter = min(a.duration_s, b.duration_s)
    return shared / shorter if shorter > 0 else 0.0


def merge(per_source: list[list[Workout]]) -> list[Workout]:
    """One entry per session, oldest first, the sources in order of trust. A workout
    overlapping a session already listed is that same session (a wing session the GPS app
    has and the watch calls surf, or a workout Health Mate holds twice): the first one's
    sport and figures stay, the other fills what it lacks (calories and heart rate, the
    distance when there is none)."""
    merged: list[Workout] = []
    for found in per_source:
        for workout in sorted(found, key=lambda w: w.start):
            match = max(
                range(len(merged)), key=lambda i: _overlap(merged[i], workout), default=None
            )
            if match is None or _overlap(merged[match], workout) < SAME_SESSION_OVERLAP:
                merged.append(workout)
                continue
            session = merged[match]
            merged[match] = replace(
                session,
                source=session.source
                if workout.source in session.source.split("+")
                else f"{session.source}+{workout.source}",
                distance_km=session.distance_km or workout.distance_km,
                calories_kcal=session.calories_kcal or workout.calories_kcal,
                heart_rate_avg_bpm=session.heart_rate_avg_bpm or workout.heart_rate_avg_bpm,
            )
    return sorted(merged, key=lambda w: w.start)


@dataclass
class WorkoutsFound:
    sessions: list[Workout]
    # The sources that could not answer, with why.
    unavailable: dict[str, str] = field(default_factory=dict)


class Workouts:
    """The user's sport sessions from every source set up, in order of trust."""

    def __init__(self, sources: list[WorkoutSource]) -> None:
        self.sources = list(sources)

    async def sessions(self, since: datetime, until: datetime) -> WorkoutsFound:
        """The sessions started in that time, each once; raises ToolError when no source
        could answer."""
        unavailable: dict[str, str] = {}

        async def read(source: WorkoutSource) -> list[Workout]:
            try:
                return await source.sessions(since, until)
            except ToolError as exc:
                unavailable[source.name] = str(exc)
                return []

        found = await asyncio.gather(*(read(source) for source in self.sources))
        if self.sources and len(unavailable) == len(self.sources):
            raise ToolError(" ".join(unavailable.values()))
        return WorkoutsFound(merge(list(found)), unavailable)


def _minutes(seconds: float) -> int:
    return round(seconds / 60)


def summarize(sessions: list[Workout], tz: ZoneInfo) -> dict[str, Any]:
    by_day: dict[str, dict[str, Any]] = {}
    by_sport: dict[str, dict[str, Any]] = {}
    for s in sessions:
        day = by_day.setdefault(
            s.start.astimezone(tz).date().isoformat(), {"sessions": 0, "minutes": 0, "sports": []}
        )
        day["sessions"] += 1
        day["minutes"] += _minutes(s.duration_s)
        if s.sport not in day["sports"]:
            day["sports"].append(s.sport)
        sport = by_sport.setdefault(s.sport, {"sessions": 0, "minutes": 0})
        sport["sessions"] += 1
        sport["minutes"] += _minutes(s.duration_s)
        for key, value in (
            ("distance_km", s.distance_km),
            ("calories_kcal", s.calories_kcal),
            ("jumps", s.jumps),
        ):
            if value is not None:
                sport[key] = round(sport.get(key, 0) + value, 1)
        if s.speed_max_kmh is not None:
            best = max(sport.get("speed_max_kmh", 0), s.speed_max_kmh)
            sport["speed_max_kmh"] = round(best, 1)
            sport["speed_max_knots"] = round(best / KMH_PER_KNOT, 1)
    return {"by_day": by_day, "by_sport": by_sport}


def workout_dict(s: Workout, tz: ZoneInfo) -> dict[str, Any]:
    """A session as the tool gives it: its day and start in the user's time zone, then
    what is known of it."""
    start = s.start.astimezone(tz)
    out: dict[str, Any] = {
        "day": start.date().isoformat(),
        "start": start.strftime("%H:%M"),
        "sport": s.sport,
        "minutes": _minutes(s.duration_s),
        "source": s.source,
    }
    for key, value in (
        ("distance_km", s.distance_km),
        ("speed_max_kmh", s.speed_max_kmh),
        ("jumps", s.jumps),
        ("jump_height_max_m", s.jump_height_max_m),
        ("spot", s.spot),
        ("name", s.name),
        ("calories_kcal", s.calories_kcal),
        ("heart_rate_avg_bpm", s.heart_rate_avg_bpm),
    ):
        if value is not None:
            out[key] = round(value, 1) if isinstance(value, float) else value
    if s.speed_max_kmh is not None:
        out["speed_max_knots"] = round(s.speed_max_kmh / KMH_PER_KNOT, 1)
    return out


def build_workout_tools(workouts: Workouts | None, timezone: str) -> list[Tool]:
    if workouts is None or not workouts.sources:
        return []
    tz = ZoneInfo(timezone)

    async def get_workouts(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        days = min(max(int(args.get("days", 7)), 1), MAX_DAYS)
        now = datetime.now(tz)
        since = (now - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
        found = await workouts.sessions(since, now)
        ctx.account_read = True
        sessions = found.sessions
        result: dict[str, Any] = {
            "period": {"from": since.date().isoformat(), "to": now.date().isoformat()},
            "sessions_count": len(sessions),
            "total_minutes": sum(_minutes(s.duration_s) for s in sessions),
            **summarize(sessions, tz),
            "sessions": [workout_dict(s, tz) for s in sessions[-MAX_LISTED:]],
        }
        if found.unavailable:
            result["unavailable"] = found.unavailable
        return result

    sources = " and ".join(source.covers for source in workouts.sources)
    return [
        Tool(
            name="get_workouts",
            description=(
                f"The user's sport sessions from {sources}, read-only, a session found in "
                "several sources given once: totals by day and by sport, then each session "
                "(day, start, sport, minutes, distance, top speed in km/h and knots, jumps, "
                "spot, calories, average heart rate, when known). days: the period ending "
                "today, 7 by default. After it, no new site opens in this request."
            ),
            input_schema={
                "type": "object",
                "properties": {"days": {"type": "integer", "minimum": 1, "maximum": MAX_DAYS}},
            },
            handler=get_workouts,
        )
    ]
