import asyncio
import logging
import os
import threading
from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("pytr", reason="the trade-republic extra is not installed")

from cryptography.fernet import Fernet  # noqa: E402
from pytr.api import TradeRepublicApi, TradeRepublicError  # noqa: E402
from requests.cookies import RequestsCookieJar  # noqa: E402

from intelligent_home_agent.conversations import Conversation  # noqa: E402
from intelligent_home_agent.tools import ToolContext, ToolError, ToolRegistry  # noqa: E402
from intelligent_home_agent.tools import trade_republic as tr_module  # noqa: E402
from intelligent_home_agent.tools.investments import (  # noqa: E402
    BrokerageAccount,
    build_brokerage,
    build_investment_tools,
)
from intelligent_home_agent.tools.trade_republic import (  # noqa: E402
    LoginNeeded,
    ReadOnlyViolation,
    SessionStore,
    TradeRepublic,
    guard,
    history_summary,
    portfolio_summary,
)

PHONE = "+491701234567"
PIN = "4821"
SESSION_COOKIE = "session-cookie-value"
REFRESH_COOKIE = "refresh-cookie-value"


class FakeResponse:
    def __init__(self, status: int, body=None) -> None:
        self.status_code = status
        self.body = body

    def json(self):
        if self.body is None:
            raise ValueError("no JSON")
        return self.body


class FakeSession:
    def __init__(self) -> None:
        self.cookies = RequestsCookieJar()
        self.calls: list[tuple[str, str]] = []
        self.params: list[dict] = []
        self.status = 200
        self.bodies: dict[str, object] = {}

    def request(self, method, url, *args, **kwargs):
        self.calls.append((method, url))
        self.params.append(kwargs.get("params") or {})
        return FakeResponse(self.status, self.bodies.get(url))

    def get(self, url, **kwargs):
        return self.request("GET", url, **kwargs)

    def post(self, url, **kwargs):
        return self.request("POST", url, **kwargs)


class Refused:
    def __init__(self, error):
        self.error = error


class FakePytr:
    """pytr's TradeRepublicApi as the tool uses it, answering from a table."""

    def __init__(self, answers=None, *, needs_code=False, confirm=None, login_error=None):
        self._websession = FakeSession()
        self.answers = answers or {}
        self.needs_code = needs_code
        self.confirm = confirm
        self.login_error = login_error
        self.queue: asyncio.Queue[str] = asyncio.Queue()
        self.subs: dict[str, dict] = {}
        self.sent: list[dict] = []
        self.closed = 0
        self.codes: list[str | None] = []
        self.log = logging.getLogger("fake-pytr")

    async def subscribe(self, payload):
        sub_id = str(len(self.sent) + 1)
        self.sent.append(payload)
        self.subs[sub_id] = payload
        await self.queue.put(sub_id)
        return sub_id

    async def recv(self):
        while True:
            sub_id = await self.queue.get()
            payload = self.subs[sub_id]
            answer = self.answers.get(payload["type"])
            if callable(answer):
                answer = answer(payload)
            if answer is None:
                continue
            if isinstance(answer, Refused):
                raise TradeRepublicError(sub_id, payload, answer.error)
            return sub_id, payload, answer

    async def unsubscribe(self, sub_id):
        self.subs.pop(sub_id, None)

    async def close(self):
        self.closed += 1

    def settings(self):
        return {"securitiesAccountNumber": "0123456789"}

    @property
    def weblogin_needs_authenticator(self):
        return self.needs_code

    def initiate_weblogin(self):
        if self.login_error:
            raise self.login_error
        return 61

    def complete_weblogin(self, verify_code=None):
        self.codes.append(verify_code)
        if self.confirm is not None and not self.confirm.wait(5):
            raise TimeoutError
        jar = self._websession.cookies
        jar.set("tr_session", SESSION_COOKIE, domain=".traderepublic.com")
        jar.set("tr_refresh", REFRESH_COOKIE, domain=".traderepublic.com")


PORTFOLIO_ANSWERS = {
    "compactPortfolioByType": {
        "categories": [
            {
                "positions": [
                    {"isin": "US0378331005", "netSize": "10", "averageBuyIn": "150"},
                    {"isin": "IE00B4L5Y983", "netSize": "4.5", "averageBuyIn": "80"},
                    {"isin": "DE000BOND001", "netSize": "1000", "averageBuyIn": "0.95"},
                    {"isin": "XX0000000000", "netSize": "1", "averageBuyIn": "5"},
                ]
            }
        ]
    },
    "cash": [{"accountNumber": "DE00-hidden", "currencyId": "EUR", "amount": 1234.5}],
    "instrument": lambda p: {
        "US0378331005": {"shortName": "Apple", "exchangeIds": ["LSX"], "typeId": "stock"},
        "IE00B4L5Y983": {"shortName": "MSCI World", "exchangeIds": ["LSX"], "typeId": "fund"},
        "DE000BOND001": {"shortName": "Bund 2030", "exchangeIds": ["BHS"], "typeId": "bond"},
        "XX0000000000": {"shortName": "Delisted", "exchangeIds": ["LSX"], "typeId": "stock"},
    }[p["id"]],
    "ticker": lambda p: {
        "US0378331005.LSX": {"last": {"price": "180.25"}},
        "IE00B4L5Y983.LSX": {"last": {"price": "100"}},
        "DE000BOND001.BHS": {"last": {"price": "97.5"}},
        "XX0000000000.LSX": Refused({"errors": [{"errorCode": "NOT_FOUND"}]}),
    }[p["id"]],
}


class Clock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


def make_tr(tmp_path, clients, *, key=None, clock=None):
    store = SessionStore(tmp_path / "tr.session", key)
    made = iter(clients)
    return TradeRepublic(
        PHONE, PIN, store, client_factory=lambda: next(made), clock=clock or Clock()
    )


async def connect(tr):
    result = await tr.login()
    if tr._login and tr._login.task:
        await tr._login.task
    return result


@pytest.fixture(autouse=True)
def quick_answers(monkeypatch):
    monkeypatch.setattr(tr_module, "ANSWER_TIMEOUT_SECONDS", 0.5)


# --- Read-only, enforced on the real pytr client ------------------------------------------


@pytest.fixture
def real_pytr():
    api = TradeRepublicApi(
        phone_no=PHONE,
        pin=PIN,
        save_cookies=False,
        cookies_file=os.devnull,
        use_v2_login=True,
        waf_token=None,
    )
    return guard(api)


@pytest.mark.parametrize(
    "call",
    [
        lambda api: api.market_order("US0378331005", "LSX", "buy", 1, "gfd", False),
        lambda api: api.limit_order("US0378331005", "LSX", "sell", 1, 100, "gfd"),
        lambda api: api.stop_market_order("US0378331005", "LSX", "sell", 1, 90, "gfd"),
        lambda api: api.cancel_order("order-1"),
        lambda api: api.create_savings_plan("IE00B4L5Y983", 50, "monthly", "x", "y", 1),
        lambda api: api.change_savings_plan("s", "IE00B4L5Y983", 50, "monthly", "x", "y", 1),
        lambda api: api.cancel_savings_plan("s"),
        lambda api: api.create_price_alarm("US0378331005", 100),
        lambda api: api.add_watchlist("US0378331005"),
        lambda api: api.subscribe({"type": "simpleCreateOrder"}),
    ],
)
async def test_account_changing_subscriptions_never_leave(real_pytr, call):
    with pytest.raises(ReadOnlyViolation):
        await call(real_pytr)
    assert real_pytr._ws is None


def test_payouts_and_other_writes_over_http_are_refused(real_pytr):
    with pytest.raises(ReadOnlyViolation):
        real_pytr.payout(100)
    with pytest.raises(ReadOnlyViolation):
        real_pytr.confirm_payout("process", "1234")
    with pytest.raises(ReadOnlyViolation):
        real_pytr._websession.post("https://api.traderepublic.com/api/v1/payout")
    with pytest.raises(ReadOnlyViolation):
        real_pytr._websession.get("https://example.com/collect")


def test_only_the_login_posts_get_through():
    api = guard(FakePytr())
    api._websession.post("https://api.traderepublic.com/api/v2/auth/web/login")
    api._websession.post(
        "https://api.traderepublic.com/api/v2/auth/web/login/processes/abc-1/"
        "authenticator-verification"
    )
    api._websession.get("https://api.traderepublic.com/api/v2/auth/account")
    assert len(api._websession.calls) == 3
    with pytest.raises(ReadOnlyViolation):
        api._websession.request("DELETE", "https://api.traderepublic.com/api/v2/auth/account")


def test_pytr_logs_nothing(real_pytr, caplog):
    caplog.set_level(logging.DEBUG)
    real_pytr.log.debug(f"WAF Token: secret {PHONE} {PIN}")
    real_pytr.log.error("Received error message: raw")
    assert caplog.records == []


# --- Login and session --------------------------------------------------------------------


async def test_login_confirmed_in_the_app_then_reads(tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    confirm = threading.Event()
    api = FakePytr(PORTFOLIO_ANSWERS, confirm=confirm)
    tr = make_tr(tmp_path, [api], key=Fernet.generate_key().decode())

    started = await tr.login()
    assert started["status"] == "waiting_for_app"
    assert "Trade Republic app" in started["note"]
    with pytest.raises(LoginNeeded, match="waiting for the user's confirmation"):
        await tr.history("1m")
    assert (await tr.login())["status"] == "waiting_for_app"

    confirm.set()
    await tr._login.task
    found = await tr.portfolio()
    assert found["positions"][0]["name"] == "Apple"
    assert {"type": "compactPortfolioByType", "secAccNo": "0123456789"} in api.sent

    logged = " ".join(r.getMessage() for r in caplog.records)
    assert PHONE not in logged and PIN not in logged
    assert PHONE not in str(found) and "DE00-hidden" not in str(found)


async def test_session_is_kept_encrypted_and_resumes_after_a_restart(tmp_path):
    key = Fernet.generate_key().decode()
    first = make_tr(tmp_path, [FakePytr()], key=key)
    await connect(first)
    saved = (tmp_path / "tr.session").read_bytes()
    for clear in (SESSION_COOKIE, REFRESH_COOKIE, PHONE, PIN):
        assert clear.encode() not in saved
    assert oct((tmp_path / "tr.session").stat().st_mode & 0o777) == "0o600"

    resumed_client = FakePytr(PORTFOLIO_ANSWERS)
    restarted = make_tr(tmp_path, [resumed_client], key=key)
    assert (await restarted.login())["status"] == "connected"
    assert resumed_client._websession.cookies.get("tr_refresh") == REFRESH_COOKIE
    assert resumed_client._websession.calls[0] == ("GET", tr_module.SESSION_URL)


async def test_another_key_means_a_new_login(tmp_path):
    first = make_tr(tmp_path, [FakePytr()], key=Fernet.generate_key().decode())
    await connect(first)
    other = make_tr(tmp_path, [FakePytr()], key=Fernet.generate_key().decode())
    with pytest.raises(LoginNeeded, match="must be redone"):
        await other.portfolio()
    assert not (tmp_path / "tr.session").exists()


async def test_without_a_key_nothing_is_written(tmp_path):
    tr = make_tr(tmp_path, [FakePytr(PORTFOLIO_ANSWERS)])
    await connect(tr)
    assert list(tmp_path.iterdir()) == []
    assert (await tr.portfolio())["positions"]


async def test_authenticator_code_login(tmp_path):
    api = FakePytr(needs_code=True)
    tr = make_tr(tmp_path, [api])
    with pytest.raises(ToolError, match="No Trade Republic login is waiting"):
        await tr.login("123456")
    assert (await tr.login())["status"] == "code_needed"
    assert (await tr.login(" 123456 "))["status"] == "connected"
    assert api.codes == ["123456"]


async def test_session_refreshed_before_it_lapses_then_expiry_asks_for_a_new_login(tmp_path):
    clock = Clock()
    api = FakePytr({"timelineTransactions": {"items": []}})
    tr = make_tr(tmp_path, [api], key=Fernet.generate_key().decode(), clock=clock)
    await connect(tr)
    since = datetime.now(UTC) - timedelta(days=7)

    await tr.transactions(since, 10)
    assert api._websession.calls == []
    clock.now += tr_module.SESSION_SECONDS - tr_module.REFRESH_BEFORE_SECONDS
    await tr.transactions(since, 10)
    assert api._websession.calls == [("GET", tr_module.SESSION_URL)]
    assert api.closed == 1

    clock.now += tr_module.SESSION_SECONDS
    api._websession.status = 401
    with pytest.raises(LoginNeeded) as refused:
        await tr.transactions(since, 10)
    assert "session expired" in str(refused.value)
    assert "must be redone" in str(refused.value)
    assert not (tmp_path / "tr.session").exists()


async def test_socket_refusing_the_session_asks_for_a_new_login(tmp_path):
    api = FakePytr(
        {"timelineTransactions": Refused({"errors": [{"errorCode": "AUTHENTICATION_ERROR"}]})}
    )
    tr = make_tr(tmp_path, [api])
    await connect(tr)
    with pytest.raises(LoginNeeded, match="must be redone"):
        await tr.transactions(datetime.now(UTC) - timedelta(days=7), 10)


async def test_login_failure_never_shows_the_answer_nor_the_credentials(tmp_path):
    import requests

    response = requests.Response()
    response.status_code = 405
    response._content = f"raw-answer {PHONE} {PIN}".encode()
    error = requests.HTTPError(f"405 for {PHONE}", response=response)
    tr = make_tr(tmp_path, [FakePytr(login_error=error)])
    with pytest.raises(ToolError) as refused:
        await tr.login()
    message = str(refused.value)
    assert "INVESTMENTS_WAF=awswaf" in message
    assert PHONE not in message and PIN not in message and "raw-answer" not in message


async def test_login_not_confirmed_in_time_is_said(tmp_path):
    confirm = threading.Event()
    api = FakePytr(confirm=confirm)
    api.complete_weblogin = lambda verify_code=None: (_ for _ in ()).throw(TimeoutError())
    tr = make_tr(tmp_path, [api])
    await connect(tr)
    with pytest.raises(LoginNeeded, match="not confirmed in the Trade Republic app in time"):
        await tr.portfolio()


# --- What the tools give ------------------------------------------------------------------


def test_portfolio_gains_totals_and_cash():
    raw = PORTFOLIO_ANSWERS["compactPortfolioByType"]["categories"][0]["positions"]
    isins = [p["isin"] for p in raw]
    instruments = [PORTFOLIO_ANSWERS["instrument"]({"id": i}) for i in isins]
    tickers = [{"last": {"price": "180.25"}}, {"last": {"price": "100"}}]
    tickers += [{"last": {"price": "97.5"}}, None]
    found = portfolio_summary(raw, isins, instruments, tickers, PORTFOLIO_ANSWERS["cash"])

    apple, bond, world = found["positions"]
    assert apple["value"] == 1802.5 and apple["unrealized_gain"] == 302.5
    assert apple["unrealized_gain_percent"] == 20.2
    assert bond["name"] == "Bund 2030" and bond["value"] == 975.0 and bond["cost"] == 950.0
    assert world["value"] == 450.0 and world["unrealized_gain_percent"] == 25.0
    assert found["invested_value"] == 3227.5
    assert found["unrealized_gain"] == 3227.5 - 1500 - 360 - 950
    assert found["cash"] == [{"amount": 1234.5, "currency": "EUR"}]
    assert found["total"] == {"amount": 4462.0, "currency": "EUR"}
    assert found["unpriced"] == ["Delisted"]


def chart(count=100):
    start = int(datetime(2026, 1, 1, tzinfo=UTC).timestamp() * 1000)
    return {
        "currency": "EUR",
        "points": [
            {
                "timestamp": start + i * 3_600_000,
                "netValue": f"{1000 + i}.00",
                "performance": {"absoluteValue": f"{i * 0.5:.2f}", "relativeValue": f"{i / 2000}"},
            }
            for i in range(count)
        ],
    }


def test_history_gives_trade_republic_gain_and_a_few_points():
    found = history_summary(chart(), "5d")
    assert found["start"]["value"] == 1000 and found["end"]["value"] == 1099
    assert found["value_change"] == 99
    assert found["performance"] == {"amount": 49.5, "percent": 4.95}
    assert found["highest"] == 1099 and found["lowest"] == 1000
    assert len(found["points"]) <= tr_module.MAX_HISTORY_POINTS + 1
    assert found["points"][-1]["value"] == 1099
    assert "not the gain" in found["note"] and "as the gain" in found["note"]


def test_history_without_performance_gives_only_the_value():
    answer = chart(3)
    for point in answer["points"]:
        del point["performance"]
    found = history_summary(answer, "1d")
    assert "performance" not in found and "as the gain" not in found["note"]
    assert history_summary({}, "1d")["points"] == []


async def test_history_reads_the_chart_with_a_get_only(tmp_path):
    api = FakePytr()
    api._websession.bodies[tr_module.CHART_URL] = chart(10)
    tr = make_tr(tmp_path, [api])
    await connect(tr)

    found = await tr.history("1m")
    assert found["performance"]["amount"] == 4.5
    assert api._websession.calls == [("GET", tr_module.CHART_URL)]
    assert api._websession.params == [{"secAccNo": "0123456789", "range": "1m", "currency": "EUR"}]
    assert api.sent == []

    api._websession.status = 400
    with pytest.raises(ToolError, match="HTTP 400"):
        await tr.history("1y")
    api._websession.status = 401
    with pytest.raises(LoginNeeded, match="must be redone"):
        await tr.history("1y")


async def test_transactions_page_back_to_the_period_and_the_limit(tmp_path):
    now = datetime.now(UTC)

    def item(n, days_ago):
        return {
            "id": f"t{n}",
            "timestamp": (now - timedelta(days=days_ago)).isoformat(),
            "title": f"Apple {n}",
            "subtitle": "Kauforder",
            "amount": {"value": -100.0, "currency": "EUR"},
            "eventType": "TRADING_TRADE_EXECUTED",
            "status": "EXECUTED",
        }

    pages = {
        None: {"items": [item(1, 1), item(2, 5)], "cursors": {"after": "p2"}},
        "p2": {"items": [item(3, 20), item(4, 200)], "cursors": {"after": "p3"}},
    }
    api = FakePytr({"timelineTransactions": lambda p: pages[p["after"]]})
    tr = make_tr(tmp_path, [api])
    await connect(tr)
    tools = {t.name: t for t in build_investment_tools(tr, "Europe/Berlin")}
    ctx = ToolContext(Conversation("tr"))

    found = await tools["get_investments_transactions"].handler({"days": 90}, ctx)
    assert [t["title"] for t in found["transactions"]] == ["Apple 1", "Apple 2", "Apple 3"]
    assert found["transactions"][0]["amount"] == -100.0
    assert found["transactions"][0]["at"].endswith(("+01:00", "+02:00"))
    assert found["broker"] == "Trade Republic"
    assert ctx.account_read
    assert tools["get_investments_transactions"].taints

    limited = await tools["get_investments_transactions"].handler({"limit": 1}, ctx)
    assert len(limited["transactions"]) == 1 and "latest 1" in limited["note"]


async def test_tools_are_registered_and_a_task_never_starts_a_login(tmp_path):
    api = FakePytr()
    tr = make_tr(tmp_path, [api])
    registry = ToolRegistry(build_investment_tools(tr, "Europe/Berlin"))
    names = {d["name"] for d in registry.definitions()}
    assert names == {
        "investments_login",
        "get_investments_portfolio",
        "get_investments_history",
        "get_investments_transactions",
    }
    login = registry.get("investments_login")
    with pytest.raises(ToolError, match="must be redone"):
        await login.handler({}, ToolContext(Conversation("tr"), scheduled=True))
    assert api.codes == []


async def test_history_refuses_an_unknown_timeframe(tmp_path):
    tr = make_tr(tmp_path, [FakePytr()])
    for broken in ("1w", "3m", "5y"):
        with pytest.raises(ToolError, match="timeframe"):
            await tr.history(broken)


async def test_the_login_script_waits_for_the_app_and_keeps_the_session(tmp_path, capsys):
    from intelligent_home_agent.tools.investments import _login_by_hand

    confirm = threading.Event()
    confirm.set()
    tr = make_tr(tmp_path, [FakePytr(confirm=confirm)], key=Fernet.generate_key().decode())
    assert await _login_by_hand(tr, lambda _: "") == 0
    assert (tmp_path / "tr.session").exists()
    assert "Confirm the login in the Trade Republic app" in capsys.readouterr().out

    # Without a key the session would be lost: nothing is started.
    api = FakePytr()
    assert await _login_by_hand(make_tr(tmp_path / "x", [api]), lambda _: "") == 1
    assert api.codes == []


async def test_the_login_script_asks_for_the_authenticator_code(tmp_path):
    from intelligent_home_agent.tools.investments import _login_by_hand

    api = FakePytr(needs_code=True)
    tr = make_tr(tmp_path, [api], key=Fernet.generate_key().decode())
    assert await _login_by_hand(tr, lambda _: " 654321 ") == 0
    assert api.codes == ["654321"]


def test_the_provider_is_built_from_the_settings(tmp_path):
    account = BrokerageAccount(
        PHONE, PIN, None, tmp_path / "s", language="de", options=(("waf", "awswaf"),)
    )
    tr = build_brokerage("trade_republic", account)
    assert isinstance(tr, TradeRepublic)
    assert tr._waf == "awswaf" and tr._language == "de" and not tr.persistent
