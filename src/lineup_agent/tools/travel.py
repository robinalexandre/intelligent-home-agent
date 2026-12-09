"""Driving time from home, to tell the user when to leave for an appointment."""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from lineup_agent.tools.base import Tool, ToolContext, ToolError

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
OSRM_URL = "https://router.project-osrm.org"
# Nominatim's usage policy requires an identifying User-Agent.
USER_AGENT = "lineup/0.1 (self-hosted voice assistant)"
MAX_DESTINATION_LENGTH = 200


class Router:
    """Geocoding with Nominatim and driving routes with OSRM (OpenStreetMap, no key)."""

    def __init__(
        self,
        http: httpx.AsyncClient,
        *,
        language: str,
        geocoding_url: str = NOMINATIM_URL,
        routing_url: str = OSRM_URL,
    ) -> None:
        self._http = http
        self._language = language
        self._geocoding_url = geocoding_url
        self._routing_url = routing_url.rstrip("/")

    async def _get(self, url: str, params: dict[str, Any]) -> Any:
        try:
            resp = await self._http.get(url, params=params, headers={"User-Agent": USER_AGENT})
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise ToolError(f"Routing service unavailable: {exc}") from exc
        return resp.json()

    async def geocode(self, place: str, near: tuple[float, float]) -> dict[str, Any]:
        parts = [p.strip() for p in re.split(r"[\n,;]+", place) if p.strip()]
        candidates = [", ".join(parts)]
        # Calendar locations often start with a venue name the geocoder doesn't know.
        if len(parts) >= 3:
            candidates.append(", ".join(parts[1:]))
        lat, lon = near
        for query in candidates:
            results = await self._get(
                self._geocoding_url,
                {
                    "q": query,
                    "format": "jsonv2",
                    "limit": 1,
                    "accept-language": self._language,
                    "viewbox": f"{lon - 1},{lat + 1},{lon + 1},{lat - 1}",
                },
            )
            if results:
                found = results[0]
                name = ", ".join(found.get("display_name", query).split(", ")[:3])
                return {
                    "name": name,
                    "latitude": float(found["lat"]),
                    "longitude": float(found["lon"]),
                }
        raise ToolError(f"Address not found: {place}")

    async def drive(
        self, origin: tuple[float, float], destination: tuple[float, float]
    ) -> tuple[float, float]:
        """Driving duration in seconds and distance in meters."""
        coords = f"{origin[1]},{origin[0]};{destination[1]},{destination[0]}"
        data = await self._get(
            f"{self._routing_url}/route/v1/driving/{coords}", {"overview": "false"}
        )
        routes = data.get("routes") or []
        if data.get("code") != "Ok" or not routes:
            raise ToolError("No driving route found.")
        return routes[0]["duration"], routes[0]["distance"]


Point = tuple[float, float]


def _same_text(text: str) -> str:
    parts = (" ".join(p.split()) for p in re.split(r"[\n,;]+", text))
    return ", ".join(p for p in parts if p).casefold()


def _coordinates(key: str) -> Point | None:
    try:
        latitude, longitude = (float(n) for n in key.split(","))
    except ValueError:
        return None
    return latitude, longitude


def _named(destination: str, places: set[str]) -> str:
    wanted = _same_text(destination)
    if not wanted:
        return ""
    return next((p for p in sorted(places) if _same_text(p) == wanted), "")


def calendar_place(
    destination: str, coordinates: tuple[Any, Any] | None, places: set[str]
) -> tuple[str, Point | None]:
    """The calendar's own place the model meant, matched loosely (an address put on one
    line, other spacing or case, coordinates rounded), so that only the calendar's words and
    numbers go out. A miss lists the calendar's addresses, for the model to pick one."""
    if coordinates is not None:
        try:
            wanted = (round(float(coordinates[0]), 4), round(float(coordinates[1]), 4))
        except (TypeError, ValueError) as exc:
            raise ToolError("latitude and longitude must be numbers.") from exc
        for key in places:
            point = _coordinates(key)
            if point and (round(point[0], 4), round(point[1], 4)) == wanted:
                return _named(destination, places), point
    if named := _named(destination, places):
        return named, None
    addresses = sorted(p for p in places if _coordinates(p) is None)
    raise ToolError(
        "In this request, travel time only works for the place of a calendar event, "
        "as get_calendar_events gave it"
        + (f": {' | '.join(addresses)}." if addresses else " (none read yet).")
        + " Use one of them, or leave the travel time out."
    )


def build_travel_tools(
    router: Router,
    *,
    home: Point | Callable[[], Point | None] | None,
    timezone: str,
    margin_minutes: int,
) -> list[Tool]:
    """``home``: where home is, or a function saying where it is today (it may move)."""
    if home is None:
        return []
    home_now: Callable[[], Point | None] = home if callable(home) else lambda: home
    tz = ZoneInfo(timezone)

    async def get_travel_time(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        destination = str(args.get("destination") or "").strip()
        has_coordinates = args.get("latitude") is not None and args.get("longitude") is not None
        if ctx.tainted:
            # The destination leaves the server: after reading third-party content, only
            # places that came from the user's own calendar may go out, as it wrote them.
            destination, coordinates = calendar_place(
                destination,
                (args["latitude"], args["longitude"]) if has_coordinates else None,
                ctx.calendar_places,
            )
            has_coordinates = coordinates is not None
            if coordinates is not None:
                args = {**args, "latitude": coordinates[0], "longitude": coordinates[1]}
        here = home_now()
        if here is None:
            raise ToolError("The home location is not configured.")
        destination = destination[:MAX_DESTINATION_LENGTH]
        if has_coordinates:
            place = {
                "name": destination or "destination",
                "latitude": float(args["latitude"]),
                "longitude": float(args["longitude"]),
            }
        elif destination:
            place = await router.geocode(destination, near=here)
        else:
            raise ToolError("Give a destination address or coordinates.")

        seconds, meters = await router.drive(here, (place["latitude"], place["longitude"]))
        minutes = math.ceil(seconds / 60)
        result: dict[str, Any] = {
            "destination": place["name"],
            "distance_km": round(meters / 1000, 1),
            "drive_minutes": minutes,
            "live_traffic": False,
        }
        if arrive_by := args.get("arrive_by"):
            try:
                arrival = datetime.fromisoformat(arrive_by)
            except ValueError as exc:
                raise ToolError("arrive_by must be an ISO date-time") from exc
            if arrival.tzinfo is None:
                arrival = arrival.replace(tzinfo=tz)
            leave = arrival - timedelta(minutes=minutes + margin_minutes)
            result["leave_by"] = leave.astimezone(tz).isoformat(timespec="minutes")
            result["margin_minutes"] = margin_minutes
        return result

    return [
        Tool(
            name="get_travel_time",
            description=(
                "Driving time from home to a place (no live traffic) and, given the "
                "appointment time, when to leave including a safety margin. Pass the "
                "coordinates of a calendar event when it has them, otherwise its address."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "destination": {"type": "string", "description": "Address or place."},
                    "latitude": {"type": "number"},
                    "longitude": {"type": "number"},
                    "arrive_by": {
                        "type": "string",
                        "description": "Appointment start, local ISO date-time.",
                    },
                },
            },
            handler=get_travel_time,
        )
    ]
