"""Outlook.com and Microsoft 365 calendars over Microsoft Graph (v1.0), for an account
signed in from the Lineup app (accounts.py): the calendars, their events (recurring ones as
their instances, through ``calendarView``), and new events.

Read with ``Calendars.Read``; written with ``Calendars.ReadWrite``.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, time
from typing import Any
from urllib.parse import quote

import httpx

from lineup_agent.tools.base import ToolError
from lineup_agent.tools.calendar import CalendarEvent

API = "https://graph.microsoft.com/v1.0"
MAX_PAGES = 5
# Graph writes seven digits of fractions of a second; Python reads six.
_FRACTION = re.compile(r"(\.\d{6})\d+")

Token = Callable[[], Awaitable[str]]


def _moment(part: dict[str, Any] | None) -> datetime | None:
    if not part or not part.get("dateTime"):
        return None
    text = _FRACTION.sub(r"\1", str(part["dateTime"])).replace("Z", "")
    moment = datetime.fromisoformat(text)
    # Asked in UTC (the Prefer header): a time without an offset is UTC.
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def event_from_graph(item: dict[str, Any], calendar: str) -> CalendarEvent | None:
    if item.get("isCancelled"):
        return None
    start = _moment(item.get("start"))
    if start is None:
        return None
    end = _moment(item.get("end"))
    # A whole day is midnight to midnight as written, whatever the zone it says.
    first: datetime | date = start.date() if item.get("isAllDay") else start
    last: datetime | date | None = end.date() if item.get("isAllDay") and end else end
    where = item.get("location") or {}
    name = str(where.get("displayName") or "").strip()
    point = where.get("coordinates") or {}
    latitude, longitude = point.get("latitude"), point.get("longitude")
    return CalendarEvent(
        title=str(item.get("subject") or "").strip() or "(untitled)",
        start=first,
        end=last,
        calendar=calendar,
        location=name or None,
        coordinates=(float(latitude), float(longitude))
        if isinstance(latitude, int | float) and isinstance(longitude, int | float)
        else None,
    )


def graph_body(
    title: str,
    start: datetime | date,
    end: datetime | date,
    location: str | None,
    notes: str | None,
    timezone: str,
) -> dict[str, Any]:
    def part(value: datetime | date) -> dict[str, str]:
        if isinstance(value, datetime):
            utc = value.astimezone(UTC).replace(tzinfo=None)
            return {"dateTime": utc.isoformat(timespec="seconds"), "timeZone": "UTC"}
        midnight = datetime.combine(value, time.min)
        return {"dateTime": midnight.isoformat(timespec="seconds"), "timeZone": timezone}

    body: dict[str, Any] = {
        "subject": title,
        "start": part(start),
        "end": part(end),
        "isAllDay": not isinstance(start, datetime),
    }
    if location:
        body["location"] = {"displayName": location}
    if notes:
        body["body"] = {"contentType": "text", "content": notes}
    return body


class GraphCalendar:
    """One Microsoft account's calendars. ``token`` gives a fresh Graph access token."""

    def __init__(self, http: httpx.AsyncClient, token: Token, timezone: str) -> None:
        self._http = http
        self._token = token
        self._timezone = timezone

    async def _get(self, url: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {await self._token()}",
            "Prefer": 'outlook.timezone="UTC"',
        }
        try:
            response = await self._http.get(url, params=params, headers=headers, timeout=20)
        except httpx.HTTPError as exc:
            raise ToolError(f"Outlook calendar unavailable: {type(exc).__name__}") from exc
        if response.status_code != 200:
            raise ToolError(f"Outlook calendar unavailable: HTTP {response.status_code}")
        return response.json()

    async def _pages(self, url: str, params: dict[str, Any] | None) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        next_url: str | None = url
        for _ in range(MAX_PAGES):
            if next_url is None:
                break
            data = await self._get(next_url, params)
            items += data.get("value", [])
            link = data.get("@odata.nextLink")
            # The next page's link holds the query already, and must stay on Graph.
            next_url = link if isinstance(link, str) and link.startswith(API + "/") else None
            params = None
        return items

    async def calendars(self) -> list[dict[str, Any]]:
        found = []
        for item in await self._pages(f"{API}/me/calendars", {"$top": 100}):
            color = item.get("hexColor") or None
            found.append(
                {
                    "id": str(item["id"]),
                    "name": str(item.get("name") or ""),
                    "color": color,
                    "can_write": bool(item.get("canEdit")),
                    "primary": bool(item.get("isDefaultCalendar")),
                }
            )
        return found

    async def events(
        self, calendar_id: str, name: str, start: datetime, end: datetime
    ) -> list[CalendarEvent]:
        params = {
            "startDateTime": start.astimezone(UTC).isoformat(),
            "endDateTime": end.astimezone(UTC).isoformat(),
            "$top": 200,
            "$select": "subject,start,end,isAllDay,location,isCancelled",
        }
        url = f"{API}/me/calendars/{quote(calendar_id, safe='')}/calendarView"
        found = []
        for item in await self._pages(url, params):
            if (event := event_from_graph(item, name)) is not None:
                found.append(event)
        return found

    async def add(
        self,
        calendar_id: str,
        title: str,
        start: datetime | date,
        end: datetime | date,
        location: str | None,
        notes: str | None,
    ) -> None:
        url = f"{API}/me/calendars/{quote(calendar_id, safe='')}/events"
        headers = {"Authorization": f"Bearer {await self._token()}"}
        body = graph_body(title, start, end, location, notes, self._timezone)
        try:
            response = await self._http.post(url, json=body, headers=headers, timeout=20)
        except httpx.HTTPError as exc:
            raise ToolError(f"Outlook calendar unavailable: {type(exc).__name__}") from exc
        if response.status_code not in (200, 201):
            raise ToolError(f"Outlook refused the event: HTTP {response.status_code}")
