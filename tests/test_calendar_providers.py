"""Google Calendar and Microsoft Graph calendars (tools/calendar_google.py,
tools/calendar_microsoft.py): their answers, recorded, read as the agenda's events."""

import json
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import respx

from lineup_agent.tools.calendar_google import API as GOOGLE_API
from lineup_agent.tools.calendar_google import GoogleCalendar, google_body
from lineup_agent.tools.calendar_microsoft import API as GRAPH_API
from lineup_agent.tools.calendar_microsoft import GraphCalendar, graph_body

FIXTURES = Path(__file__).parent / "fixtures" / "accounts"
PARIS = ZoneInfo("Europe/Paris")
START = datetime(2026, 12, 10, tzinfo=PARIS)
END = datetime(2026, 12, 13, tzinfo=PARIS)


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


async def token() -> str:
    return "access"


@respx.mock
async def test_google_lists_the_calendars_with_who_may_write():
    respx.get(f"{GOOGLE_API}/users/me/calendarList").respond(
        200, json=fixture("google-calendar-list.json")
    )
    async with httpx.AsyncClient() as http:
        listed = await GoogleCalendar(http, token).calendars()
    assert [(c["name"], c["can_write"], c["primary"]) for c in listed] == [
        ("sam@example.com", True, True),
        ("Family trips", True, False),
        ("Holidays in France", False, False),
    ]


@respx.mock
async def test_google_events_keep_zones_whole_days_and_recurring_instances():
    route = respx.get(f"{GOOGLE_API}/calendars/sam%40example.com/events").respond(
        200, json=fixture("google-events.json")
    )
    async with httpx.AsyncClient() as http:
        events = await GoogleCalendar(http, token).events("sam@example.com", "Sam", START, END)
    asked = route.calls[0].request.url.params
    assert asked["singleEvents"] == "true" and asked["timeMin"] == "2026-12-09T23:00:00Z"
    assert route.calls[0].request.headers["Authorization"] == "Bearer access"
    dentist, weekend, call = events
    assert dentist.title == "Dentist" and dentist.location == "12 Rue de Rivoli, Paris"
    assert dentist.start == datetime(2026, 12, 10, 9, 30, tzinfo=PARIS)
    assert weekend.all_day and weekend.start == date(2026, 12, 12)
    assert weekend.end == date(2026, 12, 14)
    # A New York instance of a recurring event is 18:00 in Paris; its cancelled one is gone.
    assert call.start.astimezone(PARIS).hour == 18 and call.calendar == "Sam"
    assert len(events) == 3


@respx.mock
async def test_google_adds_a_timed_event_and_a_whole_day():
    route = respx.post(f"{GOOGLE_API}/calendars/primary/events").respond(200, json={"id": "x"})
    start = datetime(2026, 12, 15, 14, 0, tzinfo=PARIS)
    async with httpx.AsyncClient() as http:
        await GoogleCalendar(http, token).add(
            "primary", "Plumber", start, start.replace(hour=15), "Home", None
        )
    sent = json.loads(route.calls[0].request.content)
    assert sent == {
        "summary": "Plumber",
        "start": {"dateTime": "2026-12-15T14:00:00+01:00"},
        "end": {"dateTime": "2026-12-15T15:00:00+01:00"},
        "location": "Home",
    }
    day = google_body("Trip", date(2026, 12, 20), date(2026, 12, 22), None, "Bring the map")
    assert day["start"] == {"date": "2026-12-20"} and day["description"] == "Bring the map"


@respx.mock
async def test_graph_lists_calendars_and_reads_every_page_of_the_view():
    respx.get(f"{GRAPH_API}/me/calendars").respond(200, json=fixture("graph-calendars.json"))
    first = fixture("graph-calendar-view-1.json")
    view = respx.get(f"{GRAPH_API}/me/calendars/AAMkAGI2TGuLAAA%3D/calendarView").mock(
        side_effect=[
            httpx.Response(200, json=first),
            httpx.Response(200, json=fixture("graph-calendar-view-2.json")),
        ]
    )
    async with httpx.AsyncClient() as http:
        graph = GraphCalendar(http, token, "Europe/Paris")
        listed = await graph.calendars()
        events = await graph.events("AAMkAGI2TGuLAAA=", "Calendar", START, END)
    assert [(c["name"], c["can_write"], c["primary"]) for c in listed] == [
        ("Calendar", True, True),
        ("Birthdays", False, False),
    ]
    assert view.calls[0].request.headers["Prefer"] == 'outlook.timezone="UTC"'
    assert view.call_count == 2
    one_on_one, day_off = events
    # 08:00 UTC is 09:00 in Paris; the place's coordinates come along.
    assert one_on_one.start.astimezone(PARIS).hour == 9
    assert one_on_one.coordinates == (48.8584, 2.2945)
    assert day_off.all_day and day_off.start == date(2026, 12, 11)
    assert day_off.end == date(2026, 12, 12) and day_off.location is None


@respx.mock
async def test_graph_never_follows_a_next_link_off_graph():
    page = {**fixture("graph-calendar-view-1.json"), "@odata.nextLink": "https://evil.example/x"}
    respx.get(f"{GRAPH_API}/me/calendars/c1/calendarView").respond(200, json=page)
    async with httpx.AsyncClient() as http:
        events = await GraphCalendar(http, token, "Europe/Paris").events("c1", "C", START, END)
    assert len(events) == 2


def test_graph_writes_times_in_utc_and_whole_days_in_the_users_zone():
    start = datetime(2026, 12, 15, 14, 0, tzinfo=PARIS)
    timed = graph_body(
        "Plumber", start, start.replace(hour=15), "Home", "Ring twice", "Europe/Paris"
    )
    assert timed["start"] == {"dateTime": "2026-12-15T13:00:00", "timeZone": "UTC"}
    assert timed["isAllDay"] is False and timed["location"] == {"displayName": "Home"}
    assert timed["body"] == {"contentType": "text", "content": "Ring twice"}
    day = graph_body("Trip", date(2026, 12, 20), date(2026, 12, 21), None, None, "Europe/Paris")
    assert day["start"] == {"dateTime": "2026-12-20T00:00:00", "timeZone": "Europe/Paris"}
    assert day["isAllDay"] is True
