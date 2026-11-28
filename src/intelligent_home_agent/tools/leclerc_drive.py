"""Leclerc Drive (France), the first provider of tools/groceries.py: search, cart and store
through the site's own API, from the user's computer.

Leclerc Drive's bot protection (DataDome) lets the user's own computer through and tends
to block a server's browser. So the site is reached through
[mcp-leclerc-drive](https://github.com/skunkobi/mcp-leclerc-drive) (MIT, pinned at 0.3.0),
which calls the site's API inside a Chrome of its own on the user's computer and speaks MCP
over stdio; scripts/mcp_bridge.py serves it over HTTP on the computer's tailnet address,
to a bearer token only (docs/groceries.md). The agent reaches it through the tailnet
proxy. It is unofficial: Leclerc publishes no API, and its terms may not allow it.

The site's requests keep one pace (tools/site_pace.py), shared with the remote browser
on leclercdrive.fr; mcp-leclerc-drive words a block "Bloqué par Leclerc Drive (HTTP 403)".
"""

from __future__ import annotations

from typing import Any

import httpx

from intelligent_home_agent.tools.groceries import GroceryAccount, GroceryDrive
from intelligent_home_agent.tools.mcp_client import MCPClient, StaticToken
from intelligent_home_agent.tools.site_pace import SitePace

SITE = "leclercdrive.fr"
HOME_URL = "https://www.leclercdrive.fr/"
LABEL = "Leclerc Drive"
# A first call opens Chrome on the computer.
TIMEOUT_SECONDS = 150
# How mcp-leclerc-drive and the site word a block: an HTTP 403, DataDome's challenge.
BLOCKED_BY = r"\b403\b|DataDome|Bloqué par Leclerc"


def leclerc_pace(**kwargs: Any) -> SitePace:
    return SitePace(
        SITE,
        LABEL,
        blocked_by=BLOCKED_BY,
        protection="bot protection (DataDome)",
        home_url=HOME_URL,
        **kwargs,
    )


class LeclercDrive(GroceryDrive):
    vendor = LABEL
    reached = "the user's computer"

    def __init__(self, client: MCPClient, pace: SitePace | None = None) -> None:
        self._client = client
        self.pace = pace or leclerc_pace()

    async def search(self, query: str) -> str:
        return await self._client.call("search_product", {"query": query})

    async def cart(self) -> str:
        return await self._client.call("get_cart", {})

    async def add(self, product_id: str, quantity: int | None) -> str:
        arguments: dict[str, Any] = {"product_id": product_id}
        if quantity:
            arguments["quantity"] = quantity
        return await self._client.call("add_to_cart", arguments)

    async def set_quantity(self, product_id: str, quantity: int) -> str:
        return await self._client.call(
            "update_quantity", {"product_id": product_id, "quantity": quantity}
        )

    async def store(self) -> str:
        return await self._client.call("get_store", {})

    async def find_stores(self, near: str) -> str:
        return await self._client.call("find_stores", {"query": near})

    async def choose_store(self, store_id: str) -> str:
        return await self._client.call("set_store", {"store_id": store_id})


def connect(http: httpx.AsyncClient, account: GroceryAccount) -> LeclercDrive:
    """The provider for GROCERY_PROVIDER=leclerc_drive: the computer's MCP server, through
    the tailnet proxy when the agent has one."""
    if account.proxy:
        http = httpx.AsyncClient(proxy=account.proxy, trust_env=False)
    client = MCPClient(
        http,
        StaticToken(account.token),
        account.url,
        f"{LABEL} (computer)",
        timeout=TIMEOUT_SECONDS,
    )
    return LeclercDrive(client)
