import json
from datetime import datetime, timedelta
from urllib.parse import parse_qs
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx

from intelligent_home_agent.prompts import PromptConfig, build_system_prompt
from intelligent_home_agent.tools import (
    ToolError,
    Waterspeed,
    WaterspeedAuth,
    Withings,
    WithingsAuth,
    WithingsWorkouts,
    Workout,
    Workouts,
    build_workout_tools,
)
from intelligent_home_agent.tools.withings import MEASURE_V2_URL
from intelligent_home_agent.tools.withings import TOKEN_URL as WITHINGS_TOKEN_URL
from intelligent_home_agent.tools.workouts import (
    WATERSPEED_FUNCTIONS_URL,
    WATERSPEED_TOKEN_URL,
    withings_workout,
    workout_dict,
)

TZ = "Europe/Paris"
LIST_URL = f"{WATERSPEED_FUNCTIONS_URL}/getActivities"
TOKEN_URL = WATERSPEED_TOKEN_URL


def at(days_ago: int, hour: int) -> datetime:
    now = datetime.now(ZoneInfo(TZ))
    return (now - timedelta(days=days_ago)).replace(hour=hour, minute=0, second=0, microsecond=0)


def session(days_ago, hour, sport="wing", minutes=90, **extra):
    return {
        "id": f"ws-{days_ago}-{hour}",
        "created_at": at(days_ago, hour).isoformat(),
        "sport_type": sport,
        "raw_sport_type": 18,
        "duration": minutes * 60,
        "distance": 21.4,
        "speed_max": 42.6,
        "city": "North Beach",
        **extra,
    }


def watch(days_ago, hour, category=36, minutes=95, **data):
    """A Withings Getworkouts serie, as Health Mate holds an Apple Watch workout."""
    start = at(days_ago, hour)
    return {
        "id": int(start.timestamp()) + category,
        "category": category,
        "timezone": TZ,
        "model": 1055,
        "attrib": 7,
        "startdate": int(start.timestamp()),
        "enddate": int((start + timedelta(minutes=minutes)).timestamp()),
        "date": start.date().isoformat(),
        "deviceid": None,
        "data": {"calories": 812, "hr_average": 128, "distance": 0, "pause_duration": 0, **data},
        "modified": int(start.timestamp()),
    }


def withings_token():
    body = {"access_token": "a1", "expires_in": 10800, "refresh_token": "wr1"}
    return httpx.Response(200, json={"status": 0, "body": body})


def series(*found, more=False, offset=0):
    body = {"series": list(found), "more": more, "offset": offset}
    return httpx.Response(200, json={"status": 0, "body": body})


def withings(http, tmp_path):
    auth = WithingsAuth(http, "c1", "s1", "wr1", tmp_path / "withings.json")
    return WithingsWorkouts(Withings(http, auth))


def form(request):
    return {k: v[0] for k, v in parse_qs(request.content.decode()).items()}


def token_response(id_token="id1"):  # noqa: S107 - a fake
    return httpx.Response(
        200, json={"id_token": id_token, "refresh_token": "r1", "expires_in": "3600"}
    )


def page(*activities, cursor=None):
    return httpx.Response(
        200,
        json={"result": {"success": True, "activities": list(activities), "nextCursor": cursor}},
    )


def waterspeed(http):
    return Waterspeed(http, WaterspeedAuth(http, "web-key", "r1"))


def tool(waterspeed=None, withings=None):
    sources = [source for source in (waterspeed, withings) if source is not None]
    return build_workout_tools(Workouts(sources), TZ)[0]


@respx.mock
async def test_the_week_merges_waterspeed_and_the_watch_without_duplicates(tmp_path, ctx):
    token = respx.post(TOKEN_URL).mock(return_value=token_response())
    listed = respx.post(LIST_URL).mock(
        return_value=page(session(1, 14, jump_count=12, jump_height_max=2.3), session(3, 10))
    )
    respx.post(WITHINGS_TOKEN_URL).mock(return_value=withings_token())
    # The same wing session from Apple Health, which Health Mate calls surf, a run on its
    # own, one too old for the week.
    workouts = respx.post(MEASURE_V2_URL).mock(
        return_value=series(watch(1, 14, 8), watch(2, 7, 2, 40, distance=7800), watch(20, 7, 2))
    )
    async with httpx.AsyncClient() as http:
        result = await tool(waterspeed=waterspeed(http), withings=withings(http, tmp_path)).handler(
            {}, ctx
        )

    assert result["sessions_count"] == 3
    wing = [s for s in result["sessions"] if s["sport"] == "wingfoil"]
    assert len(wing) == 2
    merged = next(s for s in wing if s["source"] == "waterspeed+withings")
    assert merged["jumps"] == 12
    assert merged["jump_height_max_m"] == 2.3
    assert merged["speed_max_knots"] == 23.0
    assert merged["spot"] == "North Beach"
    assert merged["calories_kcal"] == 812
    assert merged["heart_rate_avg_bpm"] == 128
    assert merged["minutes"] == 90
    assert "surf" not in result["by_sport"]
    assert result["by_sport"]["wingfoil"] == {
        "sessions": 2,
        "minutes": 180,
        "distance_km": 42.8,
        "calories_kcal": 812,
        "jumps": 12,
        "speed_max_kmh": 42.6,
        "speed_max_knots": 23.0,
    }
    assert result["by_sport"]["run"]["distance_km"] == 7.8
    assert result["by_day"][at(1, 14).date().isoformat()]["sports"] == ["wingfoil"]
    assert result["total_minutes"] == 220
    assert ctx.account_read

    assert token.calls[0].request.url.params["key"] == "web-key"
    sent = listed.calls[0].request
    assert sent.headers["authorization"] == "Bearer id1"
    body = json.loads(sent.content)["data"]
    assert body["filters"]["from"].startswith(at(6, 0).date().isoformat())
    assert "userId" not in body and "api_key" not in body
    asked = form(workouts.calls[0].request)
    assert asked["action"] == "getworkouts"
    assert asked["startdateymd"] == at(6, 0).date().isoformat()
    assert asked["enddateymd"] == at(0, 0).date().isoformat()
    assert workouts.calls[0].request.headers["authorization"] == "Bearer a1"


@respx.mock
async def test_pages_are_followed_and_deleted_sessions_left_out(ctx):
    respx.post(TOKEN_URL).mock(return_value=token_response())
    listed = respx.post(LIST_URL).mock(
        side_effect=[
            page(session(0, 9), cursor="next"),
            page(session(2, 9, is_deleted=True), session(4, 9, sport=None, raw_sport_type=8)),
        ]
    )
    async with httpx.AsyncClient() as http:
        result = await tool(waterspeed=waterspeed(http)).handler({"days": 30}, ctx)

    assert json.loads(listed.calls[1].request.content)["data"]["cursor"] == "next"
    assert [s["sport"] for s in result["sessions"]] == ["surf", "wingfoil"]


@respx.mock
async def test_an_expired_login_is_renewed_once_then_reported(ctx):
    respx.post(TOKEN_URL).mock(side_effect=[token_response("old"), token_response("new")])
    respx.post(LIST_URL).mock(
        side_effect=[
            httpx.Response(401, json={"error": {"status": "UNAUTHENTICATED"}}),
            page(session(0, 9)),
        ]
    )
    async with httpx.AsyncClient() as http:
        result = await tool(waterspeed=waterspeed(http)).handler({}, ctx)
    assert result["sessions_count"] == 1

    respx.post(TOKEN_URL).mock(return_value=httpx.Response(400, json={"error": {}}))
    async with httpx.AsyncClient() as http:
        with pytest.raises(ToolError, match="waterspeed_login"):
            await tool(waterspeed=waterspeed(http)).handler({}, ctx)


@respx.mock
async def test_the_watch_still_answers_when_waterspeed_is_down(tmp_path, ctx):
    respx.post(TOKEN_URL).mock(return_value=token_response())
    respx.post(LIST_URL).mock(
        return_value=httpx.Response(
            500, json={"error": {"message": "INTERNAL", "status": "INTERNAL"}}
        )
    )
    respx.post(WITHINGS_TOKEN_URL).mock(return_value=withings_token())
    respx.post(MEASURE_V2_URL).mock(return_value=series(watch(1, 7, 16, 45)))
    async with httpx.AsyncClient() as http:
        result = await tool(waterspeed=waterspeed(http), withings=withings(http, tmp_path)).handler(
            {}, ctx
        )
    assert [s["sport"] for s in result["sessions"]] == ["lift weights"]
    assert "HTTP 500" in result["unavailable"]["waterspeed"]


@respx.mock
async def test_a_withings_login_without_the_activity_access_says_to_redo_it(tmp_path, ctx):
    respx.post(WITHINGS_TOKEN_URL).mock(return_value=withings_token())
    respx.post(MEASURE_V2_URL).mock(
        return_value=httpx.Response(200, json={"status": 401, "body": {}})
    )
    async with httpx.AsyncClient() as http:
        with pytest.raises(ToolError, match="user.activity.*withings_login"):
            await tool(withings=withings(http, tmp_path)).handler({}, ctx)


@respx.mock
async def test_withings_pages_are_followed_and_a_workout_held_twice_counts_once(tmp_path, ctx):
    respx.post(WITHINGS_TOKEN_URL).mock(return_value=withings_token())
    # Health Mate's own record of a run and the one it imported from Apple Health.
    pages = respx.post(MEASURE_V2_URL).mock(
        side_effect=[
            series(watch(1, 8, 2, 30, hr_average=0), more=True, offset=1),
            series(watch(1, 8, 2, 31, distance=5200), watch(3, 18, 28, 60)),
        ]
    )
    async with httpx.AsyncClient() as http:
        result = await tool(withings=withings(http, tmp_path)).handler({}, ctx)

    assert form(pages.calls[1].request)["offset"] == "1"
    assert [(s["sport"], s["source"]) for s in result["sessions"]] == [
        ("yoga", "withings"),
        ("run", "withings"),
    ]
    run = result["sessions"][1]
    assert run["distance_km"] == 5.2
    assert run["heart_rate_avg_bpm"] == 128


@respx.mock
async def test_a_watch_surf_is_the_wingfoil_session_of_the_same_time_or_a_surf(tmp_path, ctx):
    respx.post(TOKEN_URL).mock(return_value=token_response())
    respx.post(LIST_URL).mock(
        return_value=page(session(2, 14), session(4, 10, sport="surf", minutes=60))
    )
    respx.post(WITHINGS_TOKEN_URL).mock(return_value=withings_token())
    started_early = watch(2, 14, 8, 110)
    started_early["startdate"] -= 20 * 60
    respx.post(MEASURE_V2_URL).mock(
        return_value=series(
            # The wing session, the watch started 20 minutes before Waterspeed, and the
            # same workout imported a second time.
            started_early,
            watch(2, 14, 8, 90),
            # A real surf session, in Waterspeed too.
            watch(4, 10, 8, 60),
            # A surf with no Waterspeed session at that time.
            watch(5, 9, 8, 50, calories=300),
        )
    )
    async with httpx.AsyncClient() as http:
        result = await tool(waterspeed=waterspeed(http), withings=withings(http, tmp_path)).handler(
            {}, ctx
        )

    assert [(s["sport"], s["source"]) for s in result["sessions"]] == [
        ("surf", "withings"),
        ("surf", "waterspeed+withings"),
        ("wingfoil", "waterspeed+withings"),
    ]
    assert result["sessions_count"] == 3
    assert result["by_sport"]["wingfoil"]["sessions"] == 1
    assert result["by_sport"]["wingfoil"]["minutes"] == 90
    surf = result["by_sport"]["surf"]
    assert (surf["sessions"], surf["minutes"], surf["calories_kcal"]) == (2, 110, 1112)
    assert result["total_minutes"] == 50 + 60 + 90


def test_a_withings_workout_leaves_out_what_was_not_measured_and_the_pauses():
    workout = withings_workout(watch(0, 7, 999, 60, calories=0, pause_duration=600))
    assert workout.sport == "other"
    assert workout.duration_s == 3000
    assert workout.calories_kcal is None
    assert workout.distance_km is None
    assert withings_workout({"category": 2, "data": {}}) is None


def test_the_prompt_keeps_workouts_out_of_the_briefing():
    cfg = PromptConfig(assistant_name="Nova", language="en", timezone=TZ, tools={"get_workouts"})
    prompt = " ".join(build_system_prompt(cfg, display="chat").split())
    rule = prompt[prompt.index("get_workouts") :][:900]
    assert "Never bring them up unasked, nor in the briefing or the recap" in rule


@respx.mock
async def test_the_waterspeed_api_key_comes_from_the_web_apps_public_config(ctx):
    from intelligent_home_agent.tools.workouts import WATERSPEED_CONFIG_URL

    config = respx.get(WATERSPEED_CONFIG_URL).mock(
        return_value=httpx.Response(200, json={"apiKey": "public-key", "projectId": "p"})
    )
    token = respx.post(TOKEN_URL).mock(return_value=token_response())
    respx.post(LIST_URL).mock(return_value=page(session(0, 9)))
    async with httpx.AsyncClient() as http:
        auth = WaterspeedAuth(http, None, "r1")
        result = await tool(waterspeed=Waterspeed(http, auth)).handler({}, ctx)
        await auth.id_token(force=True)
    assert result["sessions_count"] == 1
    assert config.call_count == 1
    assert token.calls[0].request.url.params["key"] == "public-key"


def test_no_source_no_tool():
    assert build_workout_tools(None, TZ) == []
    assert build_workout_tools(Workouts([]), TZ) == []


class Diary:
    """Any other source: a name, what it covers and its sessions."""

    name = "diary"
    covers = "a training diary"

    def __init__(self, *found, error=None):
        self.found = list(found)
        self.error = error

    async def sessions(self, since, until):
        if self.error:
            raise ToolError(self.error)
        return [w for w in self.found if since <= w.start <= until]


async def test_any_source_plugs_in_and_others_read_the_sessions_too():
    # A run in the diary, and the same run from a second diary that knows the heart rate.
    run = Workout("diary", "run", at(1, 7), 1800, distance_km=6.0)
    same = Workout("watch", "other", at(1, 7) + timedelta(minutes=2), 1700, heart_rate_avg_bpm=150)
    watch_diary = Diary(same)
    watch_diary.name = "watch"
    workouts = Workouts([Diary(run), watch_diary])

    found = await workouts.sessions(at(6, 0), at(0, 23))
    assert len(found.sessions) == 1
    session = found.sessions[0]
    assert (session.sport, session.source, session.heart_rate_avg_bpm) == (
        "run",
        "diary+watch",
        150,
    )
    shown = workout_dict(session, ZoneInfo(TZ))
    assert shown["minutes"] == 30 and shown["distance_km"] == 6.0
    assert "a training diary" in build_workout_tools(workouts, TZ)[0].description

    with pytest.raises(ToolError, match="down"):
        await Workouts([Diary(error="down")]).sessions(at(6, 0), at(0, 23))
