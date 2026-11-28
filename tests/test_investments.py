from pathlib import Path

import pytest

from intelligent_home_agent.config import Settings
from intelligent_home_agent.conversations import Conversation
from intelligent_home_agent.tools import (
    Brokerage,
    ToolContext,
    ToolError,
    ToolRegistry,
    build_investment_tools,
)
from intelligent_home_agent.tools.investments import account_of


class FakeBroker(Brokerage):
    vendor = "Example Broker"
    timeframes = ("1m", "1y")

    def __init__(self) -> None:
        self.logins: list[str | None] = []

    async def login(self, code=None):
        self.logins.append(code)
        return {"status": "connected"}

    async def portfolio(self):
        return {"positions": [{"name": "World fund", "value": 100.0}], "total": {"amount": 100}}

    async def history(self, timeframe):
        return {"timeframe": timeframe, "points": []}

    async def transactions(self, since, limit):
        return [{"at": "2026-01-01T09:00:00+00:00", "title": "Corner shop", "amount": -4.2}]


def tools(broker=None):
    return ToolRegistry(build_investment_tools(broker or FakeBroker(), "Asia/Tokyo"))


def test_no_broker_no_tools():
    assert build_investment_tools(None, "UTC") == []


async def test_reads_mark_the_account_read_and_only_transactions_taint():
    registry = tools()
    ctx = ToolContext(Conversation("c"))
    found = await registry.run("get_investments_portfolio", {}, ctx)
    assert found["broker"] == "Example Broker" and found["positions"][0]["value"] == 100.0
    assert ctx.account_read and not ctx.tainted

    ctx = ToolContext(Conversation("c"))
    found = await registry.run("get_investments_transactions", {}, ctx)
    # Shown in the user's time zone.
    assert found["transactions"][0]["at"] == "2026-01-01T18:00+09:00"
    assert registry.taints("get_investments_transactions")
    assert not registry.taints("get_investments_portfolio")


async def test_history_takes_only_the_brokers_periods():
    registry = tools()
    ctx = ToolContext(Conversation("c"))
    assert (await registry.run("get_investments_history", {"timeframe": "1y"}, ctx))["timeframe"]
    with pytest.raises(ToolError, match="1m, 1y"):
        await registry.run("get_investments_history", {"timeframe": "3y"}, ctx)
    schema = registry.get("get_investments_history").input_schema
    assert schema["properties"]["timeframe"]["enum"] == ["1m", "1y"]


async def test_nothing_here_writes_and_a_task_never_starts_a_login():
    broker = FakeBroker()
    registry = tools(broker)
    for name in registry.names():
        tool = registry.get(name)
        assert not (tool.needs_clean_turn or tool.needs_user_request or tool.always_propose)
    with pytest.raises(ToolError, match="not from a task"):
        await registry.run("investments_login", {}, ToolContext(Conversation("c"), scheduled=True))
    assert broker.logins == []
    await registry.run("investments_login", {"code": " 123 "}, ToolContext(Conversation("c")))
    assert broker.logins == ["123"]


def test_settings(monkeypatch, tmp_path):
    for name in ("INVESTMENTS_PROVIDER", "INVESTMENTS_LOGIN", "INVESTMENTS_PIN"):
        monkeypatch.delenv(name, raising=False)
    base = {"_env_file": None, "agent_api_token": "t", "llm_api_key": "k"}
    off = Settings(**base)
    assert not off.investments_enabled and account_of(off) is None
    with pytest.raises(ValueError, match="needs INVESTMENTS_LOGIN"):
        Settings(**base, investments_provider="trade_republic")
    on = Settings(
        **base,
        investments_provider="trade_republic",
        investments_login="+491701234567",
        investments_pin="0000",
        data_dir=str(tmp_path),
    )
    account = account_of(on)
    assert on.investments_enabled
    assert account.store == Path(tmp_path) / "investments.session"
    assert account.session_key is None and account.option("waf") == "off"
