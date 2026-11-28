import httpx
import pytest
import respx

from intelligent_home_agent.tools import ToolError
from intelligent_home_agent.tools.travel import NOMINATIM_URL, OSRM_URL, Router, build_travel_tools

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
    assert "intelligent-home-agent" in geocoder.calls[0].request.headers["user-agent"]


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

    with pytest.raises(ToolError, match="calendar event"):
        await tool.handler({"destination": "text copied from an email"}, ctx)
    with pytest.raises(ToolError, match="calendar event"):
        await tool.handler({"latitude": 12.34, "longitude": 5}, ctx)
    result = await tool.handler({"latitude": 48.8584, "longitude": 2.2945}, ctx)
    assert result["drive_minutes"] == 19


@respx.mock
async def test_after_private_data_a_calendar_address_on_one_line_still_goes_out(tool, ctx):
    geocoder = respx.get(NOMINATIM_URL).respond(json=FOUND)
    respx.get(ROUTE_URL).respond(json=ROUTE)
    ctx.tainted = True
    ctx.calendar_places = {"Jo's place\n1 Example Street\nSpringfield"}

    result = await tool.handler(
        {
            "destination": "jo's place, 1 Example  Street, Springfield",
            "arrive_by": "2026-10-15T09:00",
        },
        ctx,
    )

    assert result["leave_by"] == "2026-10-15T08:31+02:00"
    # The calendar's own words go out, not the model's.
    assert geocoder.calls[0].request.url.params["q"] == "Jo's place, 1 Example Street, Springfield"


@respx.mock
async def test_after_private_data_only_the_calendars_own_coordinates_go_out(tool, ctx):
    own = f"{OSRM_URL}/route/v1/driving/2.3376,48.8606;2.294512,48.858377"
    route = respx.get(own).respond(json=ROUTE)
    ctx.tainted = True
    ctx.calendar_places = {"48.858377,2.294512"}

    await tool.handler({"latitude": 48.8584, "longitude": 2.2945}, ctx)
    await tool.handler({"latitude": 48.85837699, "longitude": 2.29451299}, ctx)

    assert {str(call.request.url) for call in route.calls} == {f"{own}?overview=false"}


@respx.mock
async def test_after_private_data_wrong_coordinates_fall_back_to_the_calendar_address(tool, ctx):
    geocoder = respx.get(NOMINATIM_URL).respond(json=FOUND)
    respx.get(ROUTE_URL).respond(json=ROUTE)
    ctx.tainted = True
    ctx.calendar_places = {"1 Example Street, Springfield"}

    result = await tool.handler(
        {"destination": "1 Example Street, Springfield", "latitude": 12.34, "longitude": 5}, ctx
    )

    assert result["drive_minutes"] == 19
    assert geocoder.calls[0].request.url.params["q"] == "1 Example Street, Springfield"


async def test_a_refused_destination_names_the_calendar_places_that_work(tool, ctx):
    ctx.tainted = True
    ctx.calendar_places = {"Town hall, Springfield", "47.2,-1.6"}

    with pytest.raises(ToolError) as refused:
        await tool.handler({"destination": "Springfield town hall"}, ctx)

    message = str(refused.value)
    assert "Town hall, Springfield" in message
    assert "47.2" not in message
    assert "ask again" not in message


def test_no_home_means_no_tool():
    assert build_travel_tools(None, home=None, timezone="Europe/Paris", margin_minutes=10) == []
