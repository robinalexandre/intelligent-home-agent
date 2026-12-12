"""The user's weigh-ins from their Withings scale (weight and body composition), read-only,
through Withings' public API (scripts/withings_login.py connects it once; withings_login
sends a link to connect it again from the phone).

What the scale measured is the user's own data, not public web: after it, the request
opens no new site of its own choosing, so no address can carry it out
(ToolContext.account_read).
"""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import httpx

from lineup_agent.tools.base import Tool, ToolContext, ToolError

if TYPE_CHECKING:
    from lineup_agent.apple_health import HealthStore

AUTHORIZE_URL = "https://account.withings.com/oauth2_user/authorize2"
TOKEN_URL = "https://wbsapi.withings.net/v2/oauth2"  # noqa: S105 - an endpoint, not a secret
MEASURE_URL = "https://wbsapi.withings.net/measure"
MEASURE_V2_URL = "https://wbsapi.withings.net/v2/measure"
SLEEP_URL = "https://wbsapi.withings.net/v2/sleep"
SLEEP_SPAN_DAYS = 7
HEART_URL = "https://wbsapi.withings.net/v2/heart"
# user.metrics: the measures (weigh-ins, vitals) and the ECGs; user.activity: the workouts
# (tools/workouts.py), the daily activity and the sleep (tools/withings_health.py).
SCOPES = "user.metrics,user.activity"
WORKOUT_FIELDS = "calories,distance,hr_average,pause_duration"
ACTIVITY_FIELDS = (
    "steps,distance,elevation,soft,moderate,intense,active,calories,totalcalories,"
    "hr_average,hr_min,hr_max"
)
INTRADAY_FIELDS = "steps,elevation,calories,distance"
SLEEP_FIELDS = (
    "total_sleep_time,total_timeinbed,sleep_efficiency,sleep_latency,durationtosleep,"
    "wakeupcount,wakeupduration,waso,lightsleepduration,deepsleepduration,remsleepduration,"
    "sleep_score,hr_average,hr_min,hr_max,rr_average,rr_min,rr_max,snoring,"
    "snoringepisodecount,apnea_hypopnea_index,breathing_disturbances_intensity"
)
RELOGIN = (
    "the login must be redone (withings_login gives the user a link when it is on; "
    "otherwise run scripts/withings_login.py again)."
)
# Withings' measure types, by the names the tool gives them.
MEASURES = {
    1: "weight_kg",
    5: "lean_mass_kg",
    6: "fat_percent",
    8: "fat_mass_kg",
    11: "heart_rate_bpm",
    76: "muscle_mass_kg",
    77: "water_kg",
    88: "bone_mass_kg",
    91: "pulse_wave_velocity_m_s",
    170: "visceral_fat_index",
    226: "basal_metabolic_rate",
}
# A weigh-in the scale could not tell apart from another user's.
_AMBIGUOUS = 1
_REAL_MEASURES = 1
_UNAUTHORIZED = 401
_RATE_LIMITED = (601, 602)
TREND_DAYS = (7, 30)
MAX_LISTED = 60


def _body(resp: httpx.Response) -> tuple[int, dict[str, Any]]:
    """Withings answers HTTP 200 with the outcome in the body: status 0 is success."""
    try:
        data = resp.json()
    except ValueError as exc:
        raise ToolError(f"Withings sent no answer (HTTP {resp.status_code}).") from exc
    status = data.get("status")
    return (status if isinstance(status, int) else -1), data.get("body") or {}


class WithingsAuth:
    """Access tokens from the refresh token; Withings rotates it on each use, so the new one
    is saved each time and only one refresh runs at a time."""

    def __init__(
        self,
        http: httpx.AsyncClient,
        client_id: str,
        client_secret: str,
        refresh_token: str | None,
        store: Path,
        clock: Any = time.monotonic,
    ) -> None:
        self._http = http
        self._client_id = client_id
        self._client_secret = client_secret
        self._refresh_token = refresh_token
        self._store = store
        self._clock = clock
        self._access_token: str | None = None
        self._expires_at = 0.0
        self._lock = asyncio.Lock()
        # The settings' token the saved one descends from: a new login in the settings
        # (another token there) takes over the saved one.
        self._from_settings = refresh_token
        if store.exists():
            saved = json.loads(store.read_text())
            if saved.get("client_id") != client_id:
                return
            if "from_settings" not in saved:
                # Saved before the file said where it came from: the settings' token then.
                self._refresh_token = saved.get("refresh_token") or refresh_token
                if self._refresh_token:
                    self._save()
            elif not refresh_token or saved["from_settings"] == refresh_token:
                self._refresh_token = saved.get("refresh_token") or refresh_token

    @property
    def refresh_token(self) -> str | None:
        return self._refresh_token

    async def access_token(self, *, force: bool = False) -> str:
        async with self._lock:
            if not force and self._access_token and self._clock() < self._expires_at - 60:
                return self._access_token
            if not self._refresh_token:
                raise ToolError("Withings is not connected: " + RELOGIN)
            try:
                resp = await self._http.post(
                    TOKEN_URL,
                    data={
                        "action": "requesttoken",
                        "grant_type": "refresh_token",
                        "client_id": self._client_id,
                        "client_secret": self._client_secret,
                        "refresh_token": self._refresh_token,
                    },
                )
            except httpx.HTTPError as exc:
                raise ToolError(f"Withings unavailable: {exc}") from exc
            status, body = _body(resp)
            if status != 0 or "access_token" not in body:
                raise ToolError(f"Withings refused the login (status {status}): " + RELOGIN)
            self._access_token = body["access_token"]
            self._expires_at = self._clock() + float(body.get("expires_in", 10800))
            if body.get("refresh_token") and body["refresh_token"] != self._refresh_token:
                self._refresh_token = body["refresh_token"]
                self._save()
            return self._access_token

    async def authorize(self, code: str, redirect_uri: str) -> None:
        """Takes the token of a login the user just accepted; it becomes the live one, kept
        across restarts as long as the settings keep their token."""
        try:
            resp = await self._http.post(
                TOKEN_URL,
                data={
                    "action": "requesttoken",
                    "grant_type": "authorization_code",
                    "client_id": self._client_id,
                    "client_secret": self._client_secret,
                    "code": code,
                    "redirect_uri": redirect_uri,
                },
            )
        except httpx.HTTPError as exc:
            raise ToolError(f"Withings unavailable: {type(exc).__name__}") from exc
        status, body = _body(resp)
        if status != 0 or not body.get("refresh_token") or not body.get("access_token"):
            raise ToolError(f"Withings refused the login (status {status}).")
        async with self._lock:
            self._refresh_token = body["refresh_token"]
            self._access_token = body["access_token"]
            self._expires_at = self._clock() + float(body.get("expires_in", 10800))
            self._save()

    def _save(self) -> None:
        self._store.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._store.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(
                {
                    "client_id": self._client_id,
                    "refresh_token": self._refresh_token,
                    "from_settings": self._from_settings,
                }
            )
        )
        os.chmod(tmp, 0o600)
        tmp.replace(self._store)


@dataclass(frozen=True)
class WeighIn:
    at: datetime
    values: dict[str, float]


def weigh_ins_from(groups: list[dict[str, Any]], names: dict[int, str] = MEASURES) -> list[WeighIn]:
    """One weigh-in (or reading) per moment, oldest first: a device may send its measures
    in several groups for the same moment."""
    merged: dict[int, dict[str, float]] = {}
    for group in groups:
        real = group.get("category", _REAL_MEASURES) == _REAL_MEASURES
        if not real or group.get("attrib") == _AMBIGUOUS:
            continue
        values = merged.setdefault(int(group.get("date", 0)), {})
        for measure in group.get("measures", []):
            name = names.get(measure.get("type"))
            if name is not None:
                values[name] = round(measure["value"] * 10 ** measure["unit"], 2)
    return [
        WeighIn(datetime.fromtimestamp(stamp, tz=UTC), values)
        for stamp, values in sorted(merged.items())
        if values
    ]


class Withings:
    def __init__(self, http: httpx.AsyncClient, auth: WithingsAuth) -> None:
        self._http = http
        self._auth = auth

    async def weigh_ins(self, since: datetime, until: datetime) -> list[WeighIn]:
        return await self.measures(MEASURES, since, until)

    async def measures(
        self, names: dict[int, str], since: datetime, until: datetime
    ) -> list[WeighIn]:
        """The measures of those types taken in that time, by moment; a type the user's
        devices never measured is simply absent."""
        groups: list[dict[str, Any]] = []
        offset = 0
        while True:
            params = {
                "action": "getmeas",
                "meastypes": ",".join(str(t) for t in names),
                "category": _REAL_MEASURES,
                "startdate": int(since.timestamp()),
                "enddate": int(until.timestamp()),
            }
            if offset:
                params["offset"] = offset
            body = await self._post(MEASURE_URL, params)
            groups.extend(body.get("measuregrps") or [])
            if not body.get("more"):
                return weigh_ins_from(groups, names)
            offset = int(body.get("offset") or 0)

    async def activity(self, first_day: date, last_day: date) -> list[dict[str, Any]]:
        """The daily activity summaries of those days (steps, distance, calories, active
        time, heart rate), as Withings sends them."""
        params = {
            "action": "getactivity",
            "startdateymd": first_day.isoformat(),
            "enddateymd": last_day.isoformat(),
            "data_fields": ACTIVITY_FIELDS,
        }
        return await self._pages(MEASURE_V2_URL, params, "activities", "the daily activity")

    async def workouts(self, first_day: date, last_day: date) -> list[dict[str, Any]]:
        """The workouts started on those days (Health Mate's own and those it imports from
        another app, such as Apple Health), as Withings sends them."""
        params = {
            "action": "getworkouts",
            "startdateymd": first_day.isoformat(),
            "enddateymd": last_day.isoformat(),
            "data_fields": WORKOUT_FIELDS,
        }
        return await self._pages(MEASURE_V2_URL, params, "series", "the workouts")

    async def intraday(self, since: datetime, until: datetime) -> dict[int, dict[str, Any]]:
        """The activity in short slices since then, by the slice's start (Unix time): what
        the watch synced so far today."""
        params = {
            "action": "getintradayactivity",
            "startdate": int(since.timestamp()),
            "enddate": int(until.timestamp()),
            "data_fields": INTRADAY_FIELDS,
        }
        body = await self._scoped(MEASURE_V2_URL, params, "the daily activity")
        series = body.get("series") or {}
        if not isinstance(series, dict):
            return {}
        return {
            int(stamp): data
            for stamp, data in series.items()
            if str(stamp).isdigit() and isinstance(data, dict)
        }

    async def sleep(self, first_day: date, last_day: date) -> list[dict[str, Any]]:
        """The nights (and naps) ending on those days, as Withings sums them up. Only a
        Withings sleep tracker (watch or sleep mat) makes them: Withings' API does not share
        the nights Health Mate imports from Apple Health."""
        found: list[dict[str, Any]] = []
        start = first_day
        while start <= last_day:
            # Withings documents a sleep call as spanning 7 days at most.
            end = min(start + timedelta(days=SLEEP_SPAN_DAYS - 1), last_day)
            params = {
                "action": "getsummary",
                "startdateymd": start.isoformat(),
                "enddateymd": end.isoformat(),
                "data_fields": SLEEP_FIELDS,
            }
            found.extend(await self._pages(SLEEP_URL, params, "series", "the sleep"))
            start = end + timedelta(days=1)
        return found

    async def ecgs(self, since: datetime, until: datetime) -> list[dict[str, Any]]:
        """The ECG recordings of that time (their atrial fibrillation result, heart rate and
        blood pressure when measured with them)."""
        params = {
            "action": "list",
            "startdate": int(since.timestamp()),
            "enddate": int(until.timestamp()),
        }
        return await self._pages(HEART_URL, params, "series", "the ECGs", scope="user.metrics")

    async def _pages(
        self,
        url: str,
        params: dict[str, Any],
        key: str,
        what: str,
        scope: str = "user.activity",
    ) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        params = dict(params)
        while True:
            body = await self._scoped(url, params, what, scope)
            found.extend(item for item in body.get(key) or [] if isinstance(item, dict))
            if not body.get("more"):
                return found
            params["offset"] = int(body.get("offset") or 0)

    async def _scoped(
        self, url: str, params: dict[str, Any], what: str, scope: str = "user.activity"
    ) -> dict[str, Any]:
        try:
            return await self._post(url, params)
        except ToolError as exc:
            if "try again later" in str(exc):
                raise
            raise ToolError(
                f"{exc} Reading {what} needs the {scope} access: if Withings was connected "
                "without it, " + RELOGIN
            ) from exc

    async def _post(self, url: str, params: dict[str, Any]) -> dict[str, Any]:
        status, body = await self._send(url, params, await self._auth.access_token())
        if status == _UNAUTHORIZED:
            status, body = await self._send(url, params, await self._auth.access_token(force=True))
        if status == 0:
            return body
        if status == _UNAUTHORIZED:
            raise ToolError("Withings refused the login: " + RELOGIN)
        if status in _RATE_LIMITED:
            raise ToolError("Withings asks to wait: too many requests, try again later.")
        raise ToolError(f"Withings error (status {status}).")

    async def _send(
        self, url: str, params: dict[str, Any], token: str
    ) -> tuple[int, dict[str, Any]]:
        try:
            resp = await self._http.post(
                url, data=params, headers={"Authorization": f"Bearer {token}"}
            )
        except httpx.HTTPError as exc:
            raise ToolError(f"Withings unavailable: {exc}") from exc
        return _body(resp)


def changes(weigh_ins: list[WeighIn], days: int) -> dict[str, Any] | None:
    """How the latest weigh-in differs from the first one of the days before it."""
    latest = weigh_ins[-1]
    start = latest.at - timedelta(days=days)
    first = next(w for w in weigh_ins if w.at >= start)
    if first is latest:
        return None
    return {
        "since": first.at.date().isoformat(),
        "weigh_ins": sum(1 for w in weigh_ins if w.at >= start),
        "change": {
            name: round(value - first.values[name], 2)
            for name, value in latest.values.items()
            if name in first.values
        },
    }


class WithingsLogin:
    """A Withings login the user accepts from a link, with no computer: Withings sends them
    back to the agent's own address (CALLBACK_PATH), which takes the token. Each link works
    once, for a few minutes."""

    CALLBACK_PATH = "/v1/withings/callback"
    VALID_SECONDS = 600

    def __init__(
        self, auth: WithingsAuth, client_id: str, public_url: str, clock: Any = time.monotonic
    ) -> None:
        self._auth = auth
        self._client_id = client_id
        self.redirect_uri = public_url.rstrip("/") + self.CALLBACK_PATH
        self._clock = clock
        self._pending: dict[str, float] = {}

    def link(self) -> str:
        now = self._clock()
        self._pending = {s: t for s, t in self._pending.items() if t > now}
        state = secrets.token_urlsafe(24)
        self._pending[state] = now + self.VALID_SECONDS
        query = {
            "response_type": "code",
            "client_id": self._client_id,
            "scope": SCOPES,
            "redirect_uri": self.redirect_uri,
            "state": state,
        }
        return f"{AUTHORIZE_URL}?{urlencode(query)}"

    async def finish(self, state: str, code: str) -> None:
        expires = self._pending.pop(state, None)
        if expires is None or expires <= self._clock():
            raise ToolError("This Withings link is unknown or expired: ask for a new one.")
        await self._auth.authorize(code, self.redirect_uri)


def build_withings_tools(
    withings: Withings | None,
    timezone: str,
    login: WithingsLogin | None = None,
    health: HealthStore | None = None,
) -> list[Tool]:
    """Without a Withings account, the weigh-ins are those the Lineup app sent from Apple
    Health (``health``); with both, an Apple Health weight that is a scale's weigh-in is given
    once."""
    if withings is None and health is None:
        return []
    tz = ZoneInfo(timezone)
    where = (
        "Withings scale and Apple Health"
        if withings and health
        else "Withings scale"
        if withings
        else "Apple Health (weight only)"
    )

    def shown(w: WeighIn) -> dict[str, Any]:
        return {"at": w.at.astimezone(tz).isoformat(timespec="minutes"), **w.values}

    async def get_body_measurements(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        days = min(max(int(args.get("days", 30)), 1), 365)
        now = datetime.now(tz)
        since = now - timedelta(days=max(days, *TREND_DAYS))
        found = await withings.weigh_ins(since, now) if withings else []
        if health is not None:
            from lineup_agent.apple_health import merge_weigh_ins

            found = merge_weigh_ins(found, await asyncio.to_thread(health.weigh_ins, since, now))
        ctx.account_read = True
        if not found:
            return {"weigh_ins": 0, "note": "No weigh-in in that period."}
        listed = [w for w in found if w.at >= now - timedelta(days=days)][-MAX_LISTED:]
        return {
            "latest": shown(found[-1]),
            **{f"last_{n}_days": changes(found, n) for n in TREND_DAYS},
            "weigh_ins": [shown(w) for w in listed],
        }

    tools = [
        Tool(
            name="get_body_measurements",
            description=(
                f"The user's weigh-ins from their {where}: the latest one (weight, fat "
                "percent and mass, lean and muscle mass, water, bone mass, visceral fat "
                "index, heart rate, as the scale measured them), how each changed over the "
                "last 7 and 30 days, and every weigh-in of the period (days, 30 by default). "
                "After it, no new site opens in this request."
            ),
            input_schema={
                "type": "object",
                "properties": {"days": {"type": "integer", "minimum": 1, "maximum": 365}},
            },
            handler=get_body_measurements,
        )
    ]
    if login is None or withings is None:
        return tools

    async def withings_login(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        if ctx.scheduled and not ctx.approved_plan:
            raise ToolError("A Withings login needs the user at their phone: not from a task.")
        # The link carries a login to the user's account: no free navigation after it.
        ctx.account_read = True
        return {
            "link": login.link(),
            "note": "Valid 10 minutes, once. The user opens it, signs in to Withings and "
            "accepts; Withings brings them back to the agent, which says when it is done.",
        }

    return [
        *tools,
        Tool(
            name="withings_login",
            description=(
                "A link for the user to connect their Withings account again, on their phone, "
                "when a Withings tool says the login must be redone or lacks an access "
                "(workouts, activity, sleep, ECG). Give the link as is, in writing."
            ),
            input_schema={"type": "object", "properties": {}},
            handler=withings_login,
            # Once others' words were read, a link to log in waits for the user's go.
            needs_clean_turn=True,
        ),
    ]
