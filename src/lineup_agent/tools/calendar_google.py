"""Google Calendar over its REST API (v3), for an account signed in from the Lineup app
(accounts.py): the calendars of the account, their events (recurring ones as their
instances), and new events.

Events are read and written with ``calendar.events`` and the calendar list is read with
``calendar.calendarlist.readonly``; read-only is Lineup's own choice (it never writes).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx

from lineup_agent.tools.base import ToolError
from lineup_agent.tools.calendar import CalendarEvent

API = "https://www.googleapis.com/calendar/v3"
MAX_PAGES = 5

Token = Callable[[], Awaitable[str]]


def _rfc3339(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _when(part: dict[str, Any] | None) -> datetime | date | None:
    """A Google start or end: ``{"date"}`` for a whole day, else ``{"dateTime"}`` with its
    offset (and the zone it was made in, which the offset already says)."""
    if not part:
        return None
    if part.get("date"):
        return date.fromisoformat(part["date"])
    if part.get("dateTime"):
        moment = datetime.fromisoformat(part["dateTime"].replace("Z", "+00:00"))
        if moment.tzinfo is None and part.get("timeZone"):
            moment = moment.replace(tzinfo=ZoneInfo(part["timeZone"]))
        return moment
    return None


def event_from_google(item: dict[str, Any], calendar: str) -> CalendarEvent | None:
    if item.get("status") == "cancelled":
        return None
    start = _when(item.get("start"))
    if start is None:
        return None
    location = str(item.get("location") or "").strip()
    return CalendarEvent(
        title=str(item.get("summary") or "").strip() or "(untitled)",
        start=start,
        end=_when(item.get("end")),
        calendar=calendar,
        location=location or None,
    )


def google_body(
    title: str,
    start: datetime | date,
    end: datetime | date,
    location: str | None,
    notes: str | None,
) -> dict[str, Any]:
    def part(value: datetime | date) -> dict[str, str]:
        if isinstance(value, datetime):
            return {"dateTime": value.isoformat()}
        return {"date": value.isoformat()}

    body: dict[str, Any] = {"summary": title, "start": part(start), "end": part(end)}
    if location:
        body["location"] = location
    if notes:
        body["description"] = notes
    return body


class GoogleCalendar:
    """One Google account's calendars. ``token`` gives a fresh access token."""

    def __init__(self, http: httpx.AsyncClient, token: Token) -> None:
        self._http = http
        self._token = token

    async def _get(self, url: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {await self._token()}"}
        try:
            response = await self._http.get(url, params=params, headers=headers, timeout=20)
        except httpx.HTTPError as exc:
            raise ToolError(f"Google Calendar unavailable: {type(exc).__name__}") from exc
        if response.status_code != 200:
            raise ToolError(f"Google Calendar unavailable: HTTP {response.status_code}")
        return response.json()

    async def calendars(self) -> list[dict[str, Any]]:
        """``{"id", "name", "color", "can_write", "primary"}`` of each calendar listed."""
        found: list[dict[str, Any]] = []
        params: dict[str, Any] = {"maxResults": 250}
        for _ in range(MAX_PAGES):
            data = await self._get(f"{API}/users/me/calendarList", params)
            for item in data.get("items", []):
                found.append(
                    {
                        "id": str(item["id"]),
                        "name": str(item.get("summaryOverride") or item.get("summary") or ""),
                        "color": item.get("backgroundColor"),
                        "can_write": item.get("accessRole") in {"owner", "writer"},
                        "primary": bool(item.get("primary")),
                    }
                )
            if not (page := data.get("nextPageToken")):
                break
            params["pageToken"] = page
        return found

    async def events(
        self, calendar_id: str, name: str, start: datetime, end: datetime
    ) -> list[CalendarEvent]:
        """The events of one calendar, a recurring event as each of its instances."""
        params: dict[str, Any] = {
            "timeMin": _rfc3339(start),
            "timeMax": _rfc3339(end),
            "singleEvents": "true",
            "orderBy": "startTime",
            "maxResults": 250,
        }
        events: list[CalendarEvent] = []
        url = f"{API}/calendars/{quote(calendar_id, safe='')}/events"
        for _ in range(MAX_PAGES):
            data = await self._get(url, params)
            for item in data.get("items", []):
                if (event := event_from_google(item, name)) is not None:
                    events.append(event)
            if not (page := data.get("nextPageToken")):
                break
            params["pageToken"] = page
        return events

    async def add(
        self,
        calendar_id: str,
        title: str,
        start: datetime | date,
        end: datetime | date,
        location: str | None,
        notes: str | None,
    ) -> None:
        url = f"{API}/calendars/{quote(calendar_id, safe='')}/events"
        headers = {"Authorization": f"Bearer {await self._token()}"}
        body = google_body(title, start, end, location, notes)
        try:
            response = await self._http.post(url, json=body, headers=headers, timeout=20)
        except httpx.HTTPError as exc:
            raise ToolError(f"Google Calendar unavailable: {type(exc).__name__}") from exc
        if response.status_code not in (200, 201):
            raise ToolError(f"Google Calendar refused the event: HTTP {response.status_code}")
