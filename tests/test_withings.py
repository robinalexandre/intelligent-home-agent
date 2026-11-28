import asyncio
import json
from datetime import datetime, timedelta
from urllib.parse import parse_qs

import httpx
import pytest
import respx

from intelligent_home_agent.tools import ToolError, Withings, WithingsAuth, build_withings_tools
from intelligent_home_agent.tools.withings import MEASURE_URL, TOKEN_URL

TZ = "Europe/Paris"


def token_response(refresh="r2", status=0):
    body = {"access_token": "a1", "expires_in": 10800, "refresh_token": refresh}
    return httpx.Response(200, json={"status": status, "body": body if status == 0 else {}})


def group(days_ago, weight, fat=None, attrib=0, now=None):
    at = (now or datetime.now().astimezone()) - timedelta(days=days_ago)
    measures = [{"value": round(weight * 1000), "unit": -3, "type": 1}]
    if fat is not None:
        measures.append({"value": round(fat * 10), "unit": -1, "type": 6})
    return {"date": int(at.timestamp()), "attrib": attrib, "category": 1, "measures": measures}


def measures_response(groups, more=False, offset=0):
    body = {"measuregrps": groups, "more": int(more), "offset": offset}
    return httpx.Response(200, json={"status": 0, "body": body})


def form(request):
    return {k: v[0] for k, v in parse_qs(request.content.decode()).items()}


def tool(http, tmp_path, refresh="r1"):
    auth = WithingsAuth(http, "c1", "s1", refresh, tmp_path / "withings.json")
    return build_withings_tools(Withings(http, auth), TZ)[0]


@respx.mock
async def test_weigh_ins_come_with_the_latest_and_their_trends(tmp_path, ctx):
    respx.post(TOKEN_URL).mock(return_value=token_response())
    groups = [group(31, 71.0), group(20, 70.0, 25.0), group(6, 69.4, 24.5), group(0, 69.0, 24.1)]
    measures = respx.post(MEASURE_URL).mock(return_value=measures_response(groups))
    async with httpx.AsyncClient() as http:
        result = await tool(http, tmp_path).handler({"days": 7}, ctx)

    assert result["latest"]["weight_kg"] == 69.0
    assert result["latest"]["fat_percent"] == 24.1
    assert result["last_7_days"]["change"] == {"weight_kg": -0.4, "fat_percent": -0.4}
    assert result["last_7_days"]["weigh_ins"] == 2
    assert result["last_30_days"]["change"] == {"weight_kg": -1.0, "fat_percent": -0.9}
    assert [w["weight_kg"] for w in result["weigh_ins"]] == [69.4, 69.0]
    # The user's own data: no new site opens after it.
    assert ctx.account_read
    sent = form(measures.calls[0].request)
    assert sent["action"] == "getmeas"
    assert sent["category"] == "1"
    assert "1" in sent["meastypes"].split(",")
    assert measures.calls[0].request.headers["authorization"] == "Bearer a1"


@respx.mock
async def test_the_measures_of_one_weigh_in_are_merged_and_ambiguous_ones_left_out(tmp_path, ctx):
    respx.post(TOKEN_URL).mock(return_value=token_response())
    now = datetime.now().astimezone()
    weight = group(0, 69.0, now=now)
    pulse = {**weight, "measures": [{"value": 62, "unit": 0, "type": 11}]}
    someone_else = group(1, 55.0, attrib=1, now=now)
    respx.post(MEASURE_URL).mock(return_value=measures_response([someone_else, weight, pulse]))
    async with httpx.AsyncClient() as http:
        result = await tool(http, tmp_path).handler({}, ctx)

    assert len(result["weigh_ins"]) == 1
    assert result["latest"]["weight_kg"] == 69.0
    assert result["latest"]["heart_rate_bpm"] == 62
    assert result["last_7_days"] is None


@respx.mock
async def test_every_page_is_read(tmp_path, ctx):
    respx.post(TOKEN_URL).mock(return_value=token_response())
    route = respx.post(MEASURE_URL).mock(
        side_effect=[
            measures_response([group(3, 70.0)], more=True, offset=1),
            measures_response([group(1, 69.5)]),
        ]
    )
    async with httpx.AsyncClient() as http:
        result = await tool(http, tmp_path).handler({}, ctx)

    assert [w["weight_kg"] for w in result["weigh_ins"]] == [70.0, 69.5]
    assert "offset" not in form(route.calls[0].request)
    assert form(route.calls[1].request)["offset"] == "1"


@respx.mock
async def test_no_weigh_in_says_so(tmp_path, ctx):
    respx.post(TOKEN_URL).mock(return_value=token_response())
    respx.post(MEASURE_URL).mock(return_value=measures_response([]))
    async with httpx.AsyncClient() as http:
        result = await tool(http, tmp_path).handler({}, ctx)

    assert result["weigh_ins"] == 0


@respx.mock
async def test_rotated_refresh_token_is_saved_and_reused(tmp_path):
    store = tmp_path / "withings.json"
    route = respx.post(TOKEN_URL).mock(return_value=token_response("r2"))
    async with httpx.AsyncClient() as http:
        assert await WithingsAuth(http, "c1", "s1", "r1", store).access_token() == "a1"
        assert json.loads(store.read_text()) == {
            "client_id": "c1",
            "refresh_token": "r2",
            "from_settings": "r1",
        }
        await WithingsAuth(http, "c1", "s1", "r1", store).access_token()

    first = form(route.calls[0].request)
    assert first["action"] == "requesttoken"
    assert first["grant_type"] == "refresh_token"
    assert first["client_secret"] == "s1"
    assert first["refresh_token"] == "r1"
    assert form(route.calls[1].request)["refresh_token"] == "r2"
    assert oct(store.stat().st_mode)[-3:] == "600"


@respx.mock
async def test_a_new_login_in_the_settings_takes_over_the_saved_token(tmp_path):
    store = tmp_path / "withings.json"
    # Saved by the previous version, from the settings' r1: it stays the live one, and the
    # file now says where it comes from.
    store.write_text(json.dumps({"client_id": "c1", "refresh_token": "r2"}))
    route = respx.post(TOKEN_URL).mock(return_value=token_response("r3"))
    async with httpx.AsyncClient() as http:
        assert WithingsAuth(http, "c1", "s1", "r1", store).refresh_token == "r2"
        assert json.loads(store.read_text())["from_settings"] == "r1"
        # The login is redone (with the workouts access): the settings now hold n1.
        await WithingsAuth(http, "c1", "s1", "n1", store).access_token()
        assert json.loads(store.read_text()) == {
            "client_id": "c1",
            "refresh_token": "r3",
            "from_settings": "n1",
        }
        # Restarted with the same settings: the rotated token goes on.
        assert WithingsAuth(http, "c1", "s1", "n1", store).refresh_token == "r3"

    assert form(route.calls[0].request)["refresh_token"] == "n1"


@respx.mock
async def test_concurrent_calls_refresh_once(tmp_path):
    route = respx.post(TOKEN_URL).mock(return_value=token_response())
    async with httpx.AsyncClient() as http:
        auth = WithingsAuth(http, "c1", "s1", "r1", tmp_path / "w.json")
        await asyncio.gather(auth.access_token(), auth.access_token())

    assert route.call_count == 1


@respx.mock
async def test_an_expired_token_is_renewed_once(tmp_path, ctx):
    respx.post(TOKEN_URL).mock(side_effect=[token_response("r2"), token_response("r3")])
    respx.post(MEASURE_URL).mock(
        side_effect=[
            httpx.Response(200, json={"status": 401, "body": {}}),
            measures_response([group(0, 69.0)]),
        ]
    )
    async with httpx.AsyncClient() as http:
        result = await tool(http, tmp_path).handler({}, ctx)

    assert result["latest"]["weight_kg"] == 69.0


@respx.mock
async def test_a_refused_refresh_says_to_log_in_again(tmp_path, ctx):
    respx.post(TOKEN_URL).mock(return_value=token_response(status=503))
    async with httpx.AsyncClient() as http:
        with pytest.raises(ToolError, match="login must be redone.*withings_login"):
            await tool(http, tmp_path).handler({}, ctx)


@respx.mock
async def test_the_rate_limit_asks_to_wait(tmp_path, ctx):
    respx.post(TOKEN_URL).mock(return_value=token_response())
    respx.post(MEASURE_URL).mock(return_value=httpx.Response(200, json={"status": 601}))
    async with httpx.AsyncClient() as http:
        with pytest.raises(ToolError, match="try again later"):
            await tool(http, tmp_path).handler({}, ctx)


async def test_without_login_it_says_how_to_connect(tmp_path):
    async with httpx.AsyncClient() as http:
        with pytest.raises(ToolError, match="withings_login"):
            await WithingsAuth(http, "c1", "s1", None, tmp_path / "w.json").access_token()


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def login_for(http, tmp_path, clock=None):
    from intelligent_home_agent.tools import WithingsLogin

    auth = WithingsAuth(http, "c1", "s1", "r1", tmp_path / "withings.json")
    return auth, WithingsLogin(auth, "c1", "https://agent.example/", clock or Clock())


def query_of(link):
    from urllib.parse import urlsplit

    return {k: v[0] for k, v in parse_qs(urlsplit(link).query).items()}


@respx.mock
async def test_a_login_from_a_link_brings_the_user_back_to_the_agent_once(tmp_path, ctx):
    from intelligent_home_agent.tools.withings import AUTHORIZE_URL

    route = respx.post(TOKEN_URL).mock(return_value=token_response("n1"))
    async with httpx.AsyncClient() as http:
        auth, login = login_for(http, tmp_path)
        tools = build_withings_tools(Withings(http, auth), TZ, login)
        found = await next(t for t in tools if t.name == "withings_login").handler({}, ctx)
        link = found["link"]
        sent = query_of(link)
        assert link.startswith(AUTHORIZE_URL + "?")
        assert sent["scope"] == "user.metrics,user.activity"
        assert sent["redirect_uri"] == "https://agent.example/v1/withings/callback"
        assert sent["client_id"] == "c1"

        await login.finish(sent["state"], "the-code")
        with pytest.raises(ToolError, match="unknown or expired"):
            await login.finish(sent["state"], "the-code")

    exchanged = form(route.calls[0].request)
    assert exchanged["grant_type"] == "authorization_code"
    assert exchanged["code"] == "the-code"
    assert exchanged["redirect_uri"] == "https://agent.example/v1/withings/callback"
    assert auth.refresh_token == "n1"
    # Kept across restarts with the same settings.
    saved = json.loads((tmp_path / "withings.json").read_text())
    assert saved == {"client_id": "c1", "refresh_token": "n1", "from_settings": "r1"}
    async with httpx.AsyncClient() as http:
        assert WithingsAuth(http, "c1", "s1", "r1", tmp_path / "withings.json").refresh_token == (
            "n1"
        )


async def test_a_login_link_expires_and_never_runs_from_a_task(tmp_path):
    from intelligent_home_agent.conversations import Conversation
    from intelligent_home_agent.tools import ToolContext

    clock = Clock()
    async with httpx.AsyncClient() as http:
        auth, login = login_for(http, tmp_path, clock)
        state = query_of(login.link())["state"]
        clock.now += 601
        with pytest.raises(ToolError, match="unknown or expired"):
            await login.finish(state, "code")
        with pytest.raises(ToolError, match="unknown or expired"):
            await login.finish("guessed", "code")
        tool_ = build_withings_tools(Withings(http, auth), TZ, login)[-1]
        with pytest.raises(ToolError, match="not from a task"):
            await tool_.handler({}, ToolContext(Conversation("w"), scheduled=True))
    assert not (tmp_path / "withings.json").exists()


@respx.mock
async def test_a_refused_code_keeps_the_previous_login(tmp_path):
    respx.post(TOKEN_URL).mock(return_value=httpx.Response(200, json={"status": 503, "body": {}}))
    async with httpx.AsyncClient() as http:
        auth, login = login_for(http, tmp_path)
        state = query_of(login.link())["state"]
        with pytest.raises(ToolError, match="refused the login"):
            await login.finish(state, "bad")
    assert auth.refresh_token == "r1"
