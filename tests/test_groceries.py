"""A grocery drive (tools/groceries.py), Leclerc Drive through the user's computer
(tools/leclerc_drive.py), the pace of a protected site (tools/site_pace.py) and the bridge
that serves a stdio MCP server on that computer (scripts/mcp_bridge.py)."""

import asyncio
import json
import sys
import threading
from http.client import HTTPConnection
from pathlib import Path

import httpx
import pytest
import respx

from intelligent_home_agent.config import Settings
from intelligent_home_agent.main import with_waiting
from intelligent_home_agent.tools import (
    ToolContext,
    ToolError,
    ToolRegistry,
    build_grocery_tools,
    build_proposal_tools,
)
from intelligent_home_agent.tools import site_pace as site_pace_module
from intelligent_home_agent.tools.groceries import GroceryAccount, grocery_account
from intelligent_home_agent.tools.leclerc_drive import LeclercDrive, connect, leclerc_pace
from intelligent_home_agent.tools.mcp_client import Unavailable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import mcp_bridge  # noqa: E402


class FakeComputer:
    """The MCP server on the user's computer, as MCPClient.call sees it."""

    def __init__(self, asleep: bool = False) -> None:
        self.asleep = asleep
        self.blocked = False
        self.calls: list[tuple[str, dict]] = []

    async def call(self, name, arguments):
        if self.asleep:
            raise Unavailable("Leclerc Drive (computer) unavailable: ConnectTimeout")
        self.calls.append((name, arguments))
        if self.blocked:
            # mcp-leclerc-drive's own words, relayed by MCPClient.
            raise ToolError(
                "Leclerc Drive (computer): Erreur : Bloqué par Leclerc Drive (HTTP 403) après "
                "1 tentatives."
            )
        return json.dumps({"tool": name, **arguments})


class Clock:
    """Time that only moves when the pace sleeps or the test says so."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def pace(clock):
    return leclerc_pace(clock=clock, sleep=clock.sleep)


def drive(computer, pace=None):
    return LeclercDrive(computer, pace or leclerc_pace(gap=(0.0, 0.0)))


def registry(computer, pace=None, *, browser=False, language="en"):
    tools = ToolRegistry(
        build_grocery_tools(drive(computer, pace), browser=browser, language=language)
    )
    tools.extend(build_proposal_tools(tools))
    return tools


def handlers(computer, pace=None):
    return {name: registry(computer, pace).get(name).handler for name in TOOLS}


TOOLS = (
    "grocery_search",
    "grocery_cart",
    "grocery_add_to_cart",
    "grocery_set_quantity",
    "grocery_store",
    "grocery_choose_store",
)


def test_no_drive_no_tools():
    assert build_grocery_tools(None) == []


async def test_reads_are_the_sites_pages_and_every_cart_change_waits_for_the_go(ctx):
    computer = FakeComputer()
    tools = registry(computer)
    found = await tools.run("grocery_search", {"query": "milk"}, ctx)
    assert json.loads(found) == {"tool": "search_product", "query": "milk"}
    assert ctx.page_hosts == {"leclercdrive.fr"}  # read as the site's own content

    for name, args in [
        ("grocery_add_to_cart", {"product_id": "123", "name": "Milk 1 L", "quantity": 2}),
        ("grocery_set_quantity", {"product_id": "77", "name": "Eggs ×6", "quantity": 0}),
        ("grocery_choose_store", {"store_id": "2244", "name": "Springfield"}),
    ]:
        parked = await tools.run(name, args, ctx)
        assert parked["status"] == "waiting_for_the_user"
    assert computer.calls == [("search_product", {"query": "milk"})]
    assert [a["summary"] for a in ctx.actions] == [
        "Leclerc Drive: add 2 × “Milk 1 L” (123) to the cart",
        "Leclerc Drive: remove “Eggs ×6” (77) from the cart",
        "Leclerc Drive: switch to the store Springfield (2244)",
    ]

    # The user's go, in a later request: each runs as shown.
    with_waiting("", ctx.actions, ctx.conversation)
    ctx.conversation.turn += 1
    await tools.run("run_proposals", {}, ToolContext(conversation=ctx.conversation))
    assert computer.calls[1:] == [
        ("add_to_cart", {"product_id": "123", "quantity": 2}),
        ("update_quantity", {"product_id": "77", "quantity": 0}),
        ("set_store", {"store_id": "2244"}),
    ]


async def test_even_a_clean_request_never_changes_the_cart_without_the_go(ctx):
    computer = FakeComputer()
    parked = await registry(computer).run(
        "grocery_add_to_cart", {"product_id": "9", "name": "Rice"}, ctx
    )
    assert parked["status"] == "waiting_for_the_user" and computer.calls == []


async def test_the_go_is_asked_in_the_users_language(ctx):
    await registry(FakeComputer(), language="fr").run(
        "grocery_add_to_cart", {"product_id": "9", "name": "Riz", "quantity": 3}, ctx
    )
    assert ctx.actions[0]["summary"] == "Leclerc Drive : ajouter 3 × « Riz » (9) au panier"


async def test_after_a_hostile_page_or_with_a_bad_argument_nothing_is_proposed(ctx):
    tools = registry(FakeComputer())
    with pytest.raises(ToolError, match="product_id"):
        await tools.run("grocery_add_to_cart", {"product_id": "", "name": "x"}, ctx)
    with pytest.raises(ToolError, match="quantity"):
        await tools.run("grocery_set_quantity", {"product_id": "1", "name": "x"}, ctx)
    with pytest.raises(ToolError, match="store_id"):
        await tools.run("grocery_choose_store", {}, ctx)
    ctx.hostile_read = True
    with pytest.raises(ToolError, match="looked hostile"):
        await tools.run("grocery_add_to_cart", {"product_id": "1", "name": "x"}, ctx)
    assert ctx.actions == []


async def test_a_search_never_repeats_what_the_request_holds(ctx):
    computer = FakeComputer()
    ctx.leaks.add("The gate code is 482913.")
    with pytest.raises(ToolError, match="can't go out"):
        await registry(computer).run("grocery_search", {"query": "482913"}, ctx)
    assert computer.calls == []


@pytest.mark.parametrize("browser", [True, False])
async def test_a_computer_asleep_sends_the_agent_to_the_remote_browser_when_there_is_one(
    ctx, browser
):
    tools = registry(FakeComputer(asleep=True), browser=browser)
    with pytest.raises(ToolError, match="doesn't answer") as error:
        await tools.run("grocery_search", {"query": "pasta"}, ctx)
    said = str(error.value)
    assert ("browser_open https://www.leclercdrive.fr/" in said) is browser
    assert ("request_login" in said) is browser


async def test_the_store_is_read_or_listed(ctx):
    computer = FakeComputer()
    store = handlers(computer)["grocery_store"]
    await store({}, ctx)
    await store({"near": "75001"}, ctx)
    assert computer.calls == [("get_store", {}), ("find_stores", {"query": "75001"})]


# --- The pace of the requests --------------------------------------------------------


async def test_requests_wait_a_few_seconds_after_the_previous_one(ctx, pace, clock):
    run = handlers(FakeComputer(), pace)

    await run["grocery_search"]({"query": "milk"}, ctx)
    await run["grocery_cart"]({}, ctx)
    clock.now += 1
    await run["grocery_add_to_cart"]({"product_id": "1"}, ctx)
    clock.now += 10
    await run["grocery_store"]({}, ctx)

    # The first goes at once, the next two wait (less the second already gone), the last
    # came late enough.
    assert len(clock.slept) == 2
    assert 3.0 <= clock.slept[0] <= 6.0 and 2.0 <= clock.slept[1] <= 5.0


async def test_searches_are_capped_per_minute(ctx, pace, clock):
    computer = FakeComputer()
    search = handlers(computer, pace)["grocery_search"]
    for i in range(site_pace_module.SEARCHES_PER_MINUTE):
        await search({"query": f"product {i}"}, ctx)

    with pytest.raises(ToolError, match="in the last minute") as error:
        await search({"query": "more"}, ctx)
    assert "wait" in str(error.value)
    assert len(computer.calls) == site_pace_module.SEARCHES_PER_MINUTE
    # The cart is not a search: it still goes.
    await handlers(computer, pace)["grocery_cart"]({}, ctx)

    clock.now += 60
    await search({"query": "more"}, ctx)
    assert computer.calls[-1] == ("search_product", {"query": "more"})


async def test_a_search_asked_again_is_answered_from_memory(ctx, pace, clock):
    computer = FakeComputer()
    search = handlers(computer, pace)["grocery_search"]

    first = await search({"query": "Semi-skimmed milk"}, ctx)
    again = await search(
        {"query": "  semi-skimmed   MILK "}, ToolContext(conversation=ctx.conversation)
    )
    assert again == first and len(computer.calls) == 1

    clock.now += site_pace_module.CACHE_SECONDS + 1
    await search({"query": "semi-skimmed milk"}, ctx)
    assert len(computer.calls) == 2


async def test_the_first_403_stops_every_request_with_a_clear_message(ctx, pace, clock):
    computer = FakeComputer()
    computer.blocked = True
    run = handlers(computer, pace)

    with pytest.raises(ToolError, match="DataDome") as error:
        await run["grocery_search"]({"query": "pasta"}, ctx)
    assert "tell the user" in str(error.value) and "15 more minute" in str(error.value)

    computer.blocked = False
    for name, args in [
        ("grocery_search", {"query": "rice"}),
        ("grocery_cart", {}),
        ("grocery_add_to_cart", {"product_id": "1"}),
        ("grocery_set_quantity", {"product_id": "1", "quantity": 0}),
        ("grocery_store", {}),
        ("grocery_choose_store", {"store_id": "1"}),
    ]:
        with pytest.raises(ToolError, match="blocked the last request"):
            await run[name](args, ctx)
    assert len(computer.calls) == 1  # never asked again

    clock.now += site_pace_module.BLOCK_SECONDS
    await run["grocery_cart"]({}, ctx)
    assert computer.calls[-1] == ("get_cart", {})


async def test_another_error_of_the_site_does_not_stop_the_requests(ctx, pace):
    class Expired(FakeComputer):
        async def call(self, name, arguments):
            self.calls.append((name, arguments))
            raise ToolError("Leclerc Drive (computer): Erreur : Session Leclerc Drive expirée.")

    computer = Expired()
    for _ in range(2):
        with pytest.raises(ToolError, match="expirée"):
            await handlers(computer, pace)["grocery_cart"]({}, ctx)
    assert len(computer.calls) == 2


async def test_requests_run_one_at_a_time(ctx, pace):
    running, most = 0, 0

    class Slow(FakeComputer):
        async def call(self, name, arguments):
            nonlocal running, most
            running += 1
            most = max(most, running)
            await asyncio.sleep(0.01)
            running -= 1
            return "{}"

    run = handlers(Slow(), pace)
    await asyncio.gather(
        run["grocery_search"]({"query": "a"}, ctx),
        run["grocery_search"]({"query": "b"}, ctx),
        run["grocery_cart"]({}, ctx),
    )
    assert most == 1


def test_the_pace_covers_the_site_and_its_subdomains_and_a_login_lifts_a_block(pace):
    assert pace.covers("fd8-courses.leclercdrive.fr") and pace.covers("www.leclercdrive.fr.")
    assert not pace.covers("leclercdrive.fr.example.com") and not pace.covers("")
    pace.block()
    with pytest.raises(ToolError):
        pace.check()
    pace.lift()
    pace.check()


# --- The settings and the way to the computer -------------------------------------------


@respx.mock
async def test_the_provider_talks_mcp_to_the_computer_with_its_token():
    seen = []

    def server(request):
        body = json.loads(request.content)
        seen.append((body.get("method"), request.headers.get("authorization")))
        if "id" not in body:
            return httpx.Response(202)
        result = (
            {"protocolVersion": "2025-06-18"}
            if body["method"] == "initialize"
            else {"content": [{"type": "text", "text": "Cart: 0 items"}]}
        )
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": result})

    respx.post("http://192.0.2.10:8931/mcp").mock(side_effect=server)
    async with httpx.AsyncClient() as http:
        leclerc = connect(http, GroceryAccount("http://192.0.2.10:8931/mcp", "t" * 32))
        assert await leclerc.cart() == "Cart: 0 items"
    assert {auth for _, auth in seen} == {"Bearer " + "t" * 32}
    assert [m for m, _ in seen][-1] == "tools/call"


def test_settings(monkeypatch):
    for name in ("GROCERY_PROVIDER", "GROCERY_MCP_URL", "GROCERY_MCP_TOKEN", "HOME_PROXY_URL"):
        monkeypatch.delenv(name, raising=False)
    base = {"_env_file": None, "agent_api_token": "t", "llm_api_key": "k"}
    assert grocery_account(Settings(**base)) is None
    with pytest.raises(ValueError, match="needs GROCERY_MCP_URL"):
        Settings(**base, grocery_provider="leclerc_drive")
    account = grocery_account(
        Settings(
            **base,
            grocery_provider="leclerc_drive",
            grocery_mcp_url="http://192.0.2.10:8931/mcp",
            grocery_mcp_token="t" * 32,
            ha_proxy_url="http://tailscale:1055",
        )
    )
    assert account == GroceryAccount(
        "http://192.0.2.10:8931/mcp", "t" * 32, "http://tailscale:1055"
    )


# --- The bridge on the computer -------------------------------------------------------

STUB_SERVER = """
import json, sys
for line in sys.stdin:
    m = json.loads(line)
    if "id" not in m:
        print(json.dumps({"jsonrpc": "2.0", "method": "notifications/message", "params": {}}),
              flush=True)
        continue
    result = {"protocolVersion": "2025-06-18"} if m["method"] == "initialize" else {"echo": m}
    print(json.dumps({"jsonrpc": "2.0", "method": "notifications/progress"}), flush=True)
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": result}), flush=True)
"""

TOKEN = "t" * 32


@pytest.fixture
def bridge(tmp_path):
    stub = tmp_path / "server.py"
    stub.write_text(STUB_SERVER)
    server = mcp_bridge.Server([sys.executable, str(stub)])
    httpd = mcp_bridge.ThreadingHTTPServer(("127.0.0.1", 0), mcp_bridge.make_handler(server, TOKEN))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield httpd
    httpd.shutdown()
    if server.process:
        server.process.kill()


def post(httpd, message, token=TOKEN):
    conn = HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=10)
    conn.request(
        "POST",
        "/mcp",
        body=json.dumps(message),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    resp = conn.getresponse()
    body = resp.read()
    return resp.status, json.loads(body) if body else None


def test_the_bridge_answers_each_request_with_its_own_reply(bridge):
    status, init = post(bridge, {"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert status == 200 and init["result"] == {"protocolVersion": "2025-06-18"}
    assert post(bridge, {"jsonrpc": "2.0", "method": "notifications/initialized"})[0] == 202

    status, answer = post(bridge, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert status == 200 and answer["id"] == 2 and answer["result"]["echo"]["id"] == 2
    # A new session later gets the running server's answer, the server isn't asked again.
    status, again = post(bridge, {"jsonrpc": "2.0", "id": 7, "method": "initialize"})
    assert again == {"jsonrpc": "2.0", "id": 7, "result": {"protocolVersion": "2025-06-18"}}


def test_the_bridge_refuses_any_other_token(bridge):
    status, _ = post(bridge, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, token="x" * 32)
    assert status == 401


def test_the_bridge_needs_a_long_token_and_one_address(tmp_path, monkeypatch):
    monkeypatch.setattr(mcp_bridge, "CONFIG_DIR", tmp_path)
    monkeypatch.delenv("MCP_BRIDGE_TOKEN", raising=False)
    with pytest.raises(SystemExit, match="No token"):
        mcp_bridge.read_token("grocery")
    (tmp_path / "grocery-token").write_text("s" * 40 + "\n")
    assert mcp_bridge.read_token("grocery") == "s" * 40
    with pytest.raises(SystemExit, match="not every interface"):
        mcp_bridge.main(["--host", "0.0.0.0", "--name", "grocery", "--", "true"])  # noqa: S104
