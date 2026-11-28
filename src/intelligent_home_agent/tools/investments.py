"""The user's investments account at a broker, read-only (docs/investments.md).

One set of tools whatever the broker (``investments_login``, ``get_investments_portfolio``,
``get_investments_history``, ``get_investments_transactions``): a provider is a class with
one method per read (``Brokerage`` below). Trade Republic through pytr is the first
(tools/trade_republic.py); ``providers()`` names them, ``INVESTMENTS_PROVIDER`` picks one.

Guardrails, whatever the provider:
- read-only: no tool here can buy, sell, move money or change anything, and a provider
  refuses such a call in its own code before anything leaves (Trade Republic: an
  allow-list of reads);
- the login's secrets come from the settings and only go to the broker's login: never
  logged, never written; a session kept across restarts is encrypted on the data volume;
- the positions and the value are the user's own data: after reading them, the request
  opens no new site of its own choosing (ToolContext.account_read). The transactions
  carry names and labels others wrote (a card payment's shop, a transfer's sender): they
  taint the request;
- a login asks the user to confirm on their phone: never started from a scheduled task.

The login is started from the chat ("connect Trade Republic") or, on the server, with

    docker compose exec agent python -m intelligent_home_agent.tools.investments

which keeps the session for the agent when INVESTMENTS_SESSION_KEY is set.
"""

from __future__ import annotations

import asyncio
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from intelligent_home_agent.tools.base import Tool, ToolContext, ToolError

MAX_TRANSACTIONS = 200


@dataclass(frozen=True)
class BrokerageAccount:
    """What the settings hold of the user's account at the broker (INVESTMENTS_*)."""

    # The login's identifier (Trade Republic: the phone number, +49...) and its PIN.
    login: str
    pin: str
    # A Fernet key that encrypts the session kept in ``store``; None: memory only.
    session_key: str | None = None
    store: Path = Path("investments.session")
    language: str = "en"
    # Provider-specific options (Trade Republic: "waf").
    options: tuple[tuple[str, str], ...] = ()

    def option(self, name: str, default: str = "") -> str:
        return dict(self.options).get(name, default)


class Brokerage:
    """An investments account at a broker. A provider subclasses it and sets ``vendor``
    (as the user knows it) and ``timeframes`` (the periods ``history`` serves, shortest
    first).

    ``login(code)`` starts the login, or finishes it with a code the broker asked for; it
    returns ``{"status": "connected" | "waiting_for_app" | "code_needed", "note": ...}``.
    ``portfolio()`` returns ``positions`` (each with ``name``, ``quantity``, ``value``,
    ``cost``, ``unrealized_gain`` and ``unrealized_gain_percent`` where known), the totals
    (``invested_value``, ``invested_cost``, ``unrealized_gain``), ``cash`` and ``total``
    with its ``currency``. ``history(timeframe)`` returns the value's ``start``, ``end``,
    ``highest``, ``lowest``, a few ``points`` and, where the broker gives it, its own
    ``performance`` over the period. ``transactions(since, limit)`` returns the newest
    first, each with ``at`` (an ISO timestamp), ``title``, ``amount``, ``currency``,
    ``type`` and ``status`` where known. A session the broker no longer takes raises a
    ``ToolError`` saying the login must be redone. Nothing here ever writes.
    """

    vendor = ""
    timeframes: tuple[str, ...] = ()

    @property
    def persistent(self) -> bool:
        """Whether a session survives a restart (it is kept, encrypted)."""
        return False

    async def login(self, code: str | None = None) -> dict[str, Any]:
        raise NotImplementedError

    async def finish_login(self) -> dict[str, Any]:
        """Wait for a login confirmed in the broker's app, for the login script."""
        return {"status": "connected"}

    async def portfolio(self) -> dict[str, Any]:
        raise NotImplementedError

    async def history(self, timeframe: str) -> dict[str, Any]:
        raise NotImplementedError

    async def transactions(self, since: datetime, limit: int) -> list[dict[str, Any]]:
        raise NotImplementedError


def providers() -> dict[str, Callable[[BrokerageAccount], Brokerage]]:
    """The brokers spoken to, by their INVESTMENTS_PROVIDER name (config.py lists the same
    names). A new one is a module beside tools/trade_republic.py and a line here."""
    from intelligent_home_agent.tools.trade_republic import connect as trade_republic

    return {"trade_republic": trade_republic}


def build_brokerage(name: str | None, account: BrokerageAccount | None) -> Brokerage | None:
    if not name or account is None:
        return None
    return providers()[name](account)


def relogin(vendor: str) -> str:
    """What the model is told when the login must be redone."""
    return (
        f"The {vendor} connection must be redone: tell the user so in one sentence, and that "
        f"asking you to connect {vendor} starts it (they then confirm the login in the "
        f"{vendor} app)."
    )


def _local(stamp: Any, tz: ZoneInfo) -> Any:
    if not isinstance(stamp, str):
        return stamp
    try:
        at = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return stamp
    return at.astimezone(tz).isoformat(timespec="minutes") if at.tzinfo else stamp


def build_investment_tools(broker: Brokerage | None, timezone: str) -> list[Tool]:
    if broker is None:
        return []
    tz = ZoneInfo(timezone)
    vendor = broker.vendor
    periods = ", ".join(broker.timeframes)

    async def investments_login(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        if ctx.scheduled and not ctx.approved_plan:
            raise ToolError(
                f"A {vendor} login needs the user at their phone: not from a task. "
                + relogin(vendor)
            )
        return await broker.login(str(args.get("code") or "").strip() or None)

    async def get_portfolio(_: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        found = await broker.portfolio()
        ctx.account_read = True
        return {"broker": vendor, **found}

    async def get_history(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        timeframe = str(args.get("timeframe") or "")
        if timeframe not in broker.timeframes:
            raise ToolError(f"timeframe is one of {periods}.")
        found = await broker.history(timeframe)
        ctx.account_read = True
        return {"broker": vendor, **found}

    async def get_transactions(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        try:
            days = min(max(int(args.get("days", 90)), 1), 3650)
            limit = min(max(int(args.get("limit", 50)), 1), MAX_TRANSACTIONS)
        except (TypeError, ValueError):
            raise ToolError("days and limit are numbers.") from None
        since = datetime.now(UTC) - timedelta(days=days)
        items = await broker.transactions(since, limit)
        ctx.account_read = True
        shown = [{**item, "at": _local(item.get("at"), tz)} for item in items]
        found: dict[str, Any] = {"broker": vendor, "transactions": shown}
        if len(items) >= limit:
            found["note"] = f"Only the latest {limit}: ask with a higher limit for more."
        return found

    expiry = (
        " When the connection must be redone, the error says so: tell the user instead of "
        "giving up."
    )
    return [
        Tool(
            name="investments_login",
            description=(
                f"Connect to the user's {vendor} account, when an investments tool says the "
                f"connection must be redone and the user asks for it. {vendor} then asks the "
                "user to confirm on their phone, in its app; if it asks for a code instead, "
                "call again with code. Answers at once when already connected."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "code": {
                        "type": "string",
                        "description": "The code the user was asked for, only when asked.",
                    }
                },
            },
            handler=investments_login,
        ),
        Tool(
            name="get_investments_portfolio",
            description=(
                f"The user's investments at {vendor} now, read-only: each position (name, "
                "quantity, average buy price, current price, value, unrealized gain in money "
                "and percent), the totals, the cash, and the total. After it, no new site "
                "opens in this request." + expiry
            ),
            input_schema={"type": "object", "properties": {}},
            handler=get_portfolio,
        ),
        Tool(
            name="get_investments_history",
            description=(
                f"How the user's investments at {vendor} did over a period ({periods}): the "
                "broker's own gain over it when it gives one (performance, as in its app), "
                "and the value's start, end, highest, lowest and a few points. Pick the "
                "closest period and say so when it is not the one asked." + expiry
            ),
            input_schema={
                "type": "object",
                "properties": {"timeframe": {"type": "string", "enum": list(broker.timeframes)}},
                "required": ["timeframe"],
            },
            handler=get_history,
        ),
        Tool(
            name="get_investments_transactions",
            description=(
                f"The user's {vendor} transactions, newest first, read-only: buys, sells, "
                "savings plans, dividends, interest, deposits, withdrawals and card payments, "
                "each with its date, title, amount and status, over the last days (90 by "
                f"default), up to limit (50 by default, {MAX_TRANSACTIONS} at most)." + expiry
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "days": {"type": "integer", "minimum": 1, "maximum": 3650},
                    "limit": {"type": "integer", "minimum": 1, "maximum": MAX_TRANSACTIONS},
                },
            },
            handler=get_transactions,
            # Card payments and transfers carry names and labels others wrote.
            taints=True,
        ),
    ]


def account_of(settings: Any) -> BrokerageAccount | None:
    """The account INVESTMENTS_* describe, or None when the feature is off."""
    if not settings.investments_enabled:
        return None
    key = settings.investments_session_key
    return BrokerageAccount(
        login=settings.investments_login.get_secret_value(),
        pin=settings.investments_pin.get_secret_value(),
        session_key=key.get_secret_value() if key else None,
        store=Path(settings.data_dir) / "investments.session",
        language=settings.language,
        options=(("waf", settings.investments_waf),),
    )


async def _login_by_hand(broker: Brokerage, ask: Callable[[str], str]) -> int:
    if not broker.persistent:
        print(
            "INVESTMENTS_SESSION_KEY is empty: a session made here would be lost. Set it "
            "(docs/investments.md) or connect from the chat instead."
        )
        return 1
    try:
        found = await broker.login()
        while found.get("status") == "code_needed":
            found = await broker.login(ask("The code your authenticator app shows: "))
        if found.get("status") == "waiting_for_app":
            print(f"Confirm the login in the {broker.vendor} app on your phone now...")
            found = await broker.finish_login()
    except ToolError as exc:
        print(f"Not connected: {exc}")
        return 1
    print(f"Connected to {broker.vendor}: the agent uses this session from its next read.")
    return 0


def main() -> None:
    """Log in to the broker by hand on the server, keeping the session for the agent."""
    from intelligent_home_agent.config import Settings

    settings = Settings()
    broker = build_brokerage(settings.investments_provider, account_of(settings))
    if broker is None:
        sys.exit("INVESTMENTS_PROVIDER, INVESTMENTS_LOGIN and INVESTMENTS_PIN are not all set.")
    sys.exit(asyncio.run(_login_by_hand(broker, input)))


if __name__ == "__main__":
    main()
