import httpx
import pytest
import respx

from lineup_agent.tools import ToolError
from lineup_agent.tools.travel import NOMINATIM_URL, OSRM_URL, Router, build_travel_tools

# Public places: from the Louvre to the Eiffel Tower.
HOME = (48.8606, 2.3376)
ROUTE_URL = f"{OSRM_URL}/route/v1/driving/2.3376,48.8606;2.2945,48.8584"
ROUTE = {"code": "Ok", "routes": [{"duration": 1130.0, "distance": 15420.0}]}
FOUND = [{"lat": "48.8584", "lon": "2.2945", "display_name": "Eiffel Tower, Champ de Mars, X, Y"}]


@pytest.fixture
async def tool():
    async with httpx.AsyncClient() as http:
        (travel,) = build_travel_tools(
            Router(http, language="fr"), home=HOME, timezone="Europe/Paris", margin_minutes=10
        )
        yield travel


@respx.mock
async def test_leave_by_from_coordinates(tool, ctx):
    respx.get(ROUTE_URL).respond(json=ROUTE)

    result = await tool.handler(
        {"latitude": 48.8584, "longitude": 2.2945, "arrive_by": "2026-10-15T09:00"}, ctx
    )

    assert result["drive_minutes"] == 19
    assert result["distance_km"] == 15.4
    assert result["leave_by"] == "2026-10-15T08:31+02:00"
    assert result["live_traffic"] is False


@respx.mock
async def test_geocoder_retries_without_the_venue_name(tool, ctx):
    geocoder = respx.get(NOMINATIM_URL).mock(
        side_effect=[httpx.Response(200, json=[]), httpx.Response(200, json=FOUND)]
    )
    respx.get(ROUTE_URL).respond(json=ROUTE)

    result = await tool.handler({"destination": "Lena's place\n1 Example Street\nSpringfield"}, ctx)

    assert result["destination"] == "Eiffel Tower, Champ de Mars, X"
    queries = [call.request.url.params["q"] for call in geocoder.calls]
    assert queries == [
        "Lena's place, 1 Example Street, Springfield",
        "1 Example Street, Springfield",
    ]
    assert "lineup" in geocoder.calls[0].request.headers["user-agent"]


@respx.mock
async def test_unknown_address_is_reported_to_the_model(tool, ctx):
    respx.get(NOMINATIM_URL).respond(json=[])
    with pytest.raises(ToolError, match="not found"):
        await tool.handler({"destination": "nowhere"}, ctx)


@respx.mock
async def test_after_private_data_only_calendar_places_go_out(tool, ctx):
    respx.get(ROUTE_URL).respond(json=ROUTE)
    ctx.tainted = True
    ctx.calendar_places = {"48.8584,2.2945"}

    with pytest.raises(ToolError, match="calendar event") as missed:
        await tool.handler({"destination": "text copied from an email"}, ctx)
    assert "none read yet" in str(missed.value)
    with pytest.raises(ToolError, match="calendar event"):
        await tool.handler({"destination": "", "latitude": 12.34, "longitude": 5}, ctx)
    result = await tool.handler({"latitude": 48.8584, "longitude": 2.2945}, ctx)
    assert result["drive_minutes"] == 19


@respx.mock
async def test_a_calendar_place_matches_loosely_and_only_its_own_words_go_out(tool, ctx):
    geocoder = respx.get(NOMINATIM_URL).respond(json=FOUND)
    respx.get(ROUTE_URL).respond(json=ROUTE)
    ctx.tainted = True
    ctx.calendar_places = {"Lena's place\n1 Example Street\nSpringfield", "48.8584,2.2945"}

    # The address put on one line, other case and spacing: the calendar's words go out.
    await tool.handler({"destination": "lena's place, 1 example street,  Springfield"}, ctx)
    assert geocoder.calls[0].request.url.params["q"] == (
        "Lena's place, 1 Example Street, Springfield"
    )
    # Coordinates rounded by the model still name the calendar's point, sent as it wrote it;
    # a name that is not the calendar's is left out.
    route = await tool.handler(
        {"destination": "Copied text", "latitude": 48.85840001, "longitude": 2.29450004}, ctx
    )
    assert route["destination"] == "destination"
    # A miss lists the calendar's addresses for the model to pick one.
    with pytest.raises(ToolError, match="1 Example Street"):
        await tool.handler({"destination": "2 Other Road"}, ctx)


@respx.mock
async def test_home_is_asked_each_time_it_may_move(ctx):
    homes = [HOME, (0.0, 0.0)]
    route = respx.get(ROUTE_URL).respond(json=ROUTE)
    moved = respx.get(f"{OSRM_URL}/route/v1/driving/0.0,0.0;2.2945,48.8584").respond(json=ROUTE)
    async with httpx.AsyncClient() as http:
        (travel,) = build_travel_tools(
            Router(http, language="en"),
            home=lambda: homes[0],
            timezone="Europe/Paris",
            margin_minutes=10,
        )
        await travel.handler({"latitude": 48.8584, "longitude": 2.2945}, ctx)
        homes.pop(0)
        await travel.handler({"latitude": 48.8584, "longitude": 2.2945}, ctx)
    assert route.call_count == 1 and moved.call_count == 1


def test_no_home_means_no_tool():
    assert build_travel_tools(None, home=None, timezone="Europe/Paris", margin_minutes=10) == []
