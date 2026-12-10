"""The agent signs in on a site from the user's password vault (vaults.py), inside a plan
the user approved for that site, without ever seeing the login.

The tool takes no argument: the filler looks the login up by the address of the https page
open in the agent's tab (the vault item's exact host unless its own rule says otherwise),
and types it there (password_fill.py). The model only learns ``filled`` or
``no_login_for_this_site``. It runs only:

- in a plan the user approved (``ctx.approved_plan``) that names the exact host the page is
  on (``www.shop.example``, not only ``shop.example``);
- while the request read nothing but this site's pages (no mail, no file, no web search,
  no other site, nothing hostile): the same rule as clicking (RemoteBrowser.check_action).

Anywhere else the user fills the login from the Lineup app (docs/browser.md).
"""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urlsplit

from lineup_agent.password_fill import Filler, FillRefused, origin_of
from lineup_agent.tools.base import Tool, ToolContext, ToolError
from lineup_agent.tools.browser import LOGIN_ACTION

log = logging.getLogger(__name__)

FROM_APP = (
    "Tell the user to fill the login from the Lineup app (Remote browser > Fill from my "
    "passwords), then to tell you once it's done."
)


FROM_CHAT = (
    "A button under your reply lets the user fill this login from their own passwords "
    "without leaving the chat: tell them in one short sentence to tap it, then to tell you "
    "once it's done."
)


def _plan_names(plan: str, host: str) -> bool:
    """Whether the plan names exactly this host, as an address or a bare name."""
    from lineup_agent.tools.browser import _hosts_in

    named = set(_hosts_in(plan))
    named |= {word.strip(".,;:()«»\"'").lower().rstrip(".") for word in plan.split() if "." in word}
    return bool(host) and host in named


def build_vault_fill_tools(browser: Any, filler: Filler | None) -> list[Tool]:
    if browser is None or filler is None or not filler.vaults:
        return []

    def from_chat(page: Any, site: str, ctx: ToolContext) -> str:
        """In the app's chat, the fill link under the reply goes to this tab."""
        if not (filler.phone and ctx.conversation.taps_only):
            return FROM_APP
        filler.ask(page)
        if not any(a.get("type") == LOGIN_ACTION for a in ctx.actions):
            ctx.actions.append({"type": LOGIN_ACTION, "site": site})
        return FROM_CHAT

    async def sign_in(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        if ctx.abroad:
            raise ToolError(
                "Signing in works in the shared window only: open the page without a country."
            )
        page = await browser.page()
        url = str(getattr(page, "url", "") or "")
        site = (urlsplit(url).hostname or "").lower().rstrip(".")
        if not site or not url.startswith("http"):
            raise ToolError("Open the site's login page with browser_open first.")
        if not url.startswith("https://"):
            raise ToolError(f"{site} is not served over https: logins are never filled there.")
        if not ctx.approved_plan or not _plan_names(ctx.approved_plan, site):
            raise ToolError(
                f"Signing in from the vault runs only in a plan the user approved that names "
                f"{site} exactly. {FROM_APP}"
            )
        # Raises when the request read anything but this site's pages.
        browser.check_action(ctx, url)
        try:
            vault, filled = await filler.fill_from_vault(origin_of(url), page=page)
        except FillRefused as exc:
            if exc.code in ("no_login", "several_logins"):
                return {"status": "no_login_for_this_site", "next": from_chat(page, site, ctx)}
            raise ToolError(f"Nothing was filled ({exc.code}). {FROM_APP}") from None
        log.info("Signed in on %s from the %s vault (%s)", site, vault, ", ".join(filled))
        return {
            "status": "filled",
            "fields": filled,
            "next": "Submit the login form with browser_click, then check the page.",
        }

    return [
        Tool(
            name="browser_sign_in",
            description=(
                "Fill the login form open in the remote browser from the user's password vault, "
                "in a plan the user approved for this site. You never see the login: the answer "
                "is filled or no_login_for_this_site. Then submit the form with browser_click."
            ),
            input_schema={"type": "object", "properties": {}},
            handler=sign_in,
            keeps=True,
        )
    ]
