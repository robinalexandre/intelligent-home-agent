"""The user's home connection (tools/home_exit.py): whether the exit node at home answers,
asked through the browser-home service's proxy, and the plain error when it doesn't."""

import httpx
import pytest

from intelligent_home_agent.tools import home_exit as module
from intelligent_home_agent.tools.base import ToolError
from intelligent_home_agent.tools.home_exit import HomeExit

SITE = "www.grocer.example"


def through(handler):
    home = HomeExit("http://10.89.44.40:1055")
    calls = []

    def answer(request):
        calls.append(request)
        return handler(request)

    home._client = lambda: httpx.AsyncClient(transport=httpx.MockTransport(answer))
    home.calls = calls
    return home


async def test_the_home_connection_says_where_it_comes_out_and_holds_a_minute(monkeypatch):
    home = through(lambda r: httpx.Response(200, json={"city": "Springfield", "country": "US"}))

    assert await home.check(SITE) == "the user's home connection (Springfield, US)"
    assert await home.check(SITE) == "the user's home connection (Springfield, US)"
    assert len(home.calls) == 1 and str(home.calls[0].url) == module.PROBE_URL

    now = module.time.monotonic()
    monkeypatch.setattr(module.time, "monotonic", lambda: now + module.FRESH_SECONDS + 1)
    await home.check(SITE)
    assert len(home.calls) == 2


async def test_a_service_that_is_not_running_says_what_is_missing():
    def refused(request):
        raise httpx.ConnectError("Connection refused")

    with pytest.raises(ToolError, match="not running") as error:
        await through(refused).check(SITE)
    assert "BROWSER_HOME_EXIT_NODE" in str(error.value) and "never directly" in str(error.value)


@pytest.mark.parametrize(
    "failure",
    [
        httpx.ProxyError("502 Bad Gateway"),
        httpx.ConnectTimeout("timed out"),
        httpx.ReadTimeout("timed out"),
    ],
)
async def test_an_exit_node_off_or_asleep_is_said_plainly(failure):
    def fails(request):
        raise failure

    home = through(fails)
    with pytest.raises(ToolError, match="exit node on the user's home connection") as error:
        await home.check(SITE)
    assert "offline" in str(error.value) and SITE in str(error.value)
    # A failure is not kept: the next check asks again.
    with pytest.raises(ToolError):
        await home.check(SITE)
    assert len(home.calls) == 2


async def test_a_bad_gateway_from_the_proxy_is_the_exit_node_too():
    with pytest.raises(ToolError, match=r"doesn't answer \(HTTP 502\)"):
        await through(lambda r: httpx.Response(502)).check(SITE)


async def test_an_answer_without_a_place_is_still_the_home():
    home = through(lambda r: httpx.Response(200, text="not json"))
    assert await home.check(SITE) == "the user's home"
