"""The user's home connection, for the sites that refuse even the VPN's address.

A Tailscale node of the stack (the browser-home service, compose/browser-home.yml) joins
the user's own tailnet and sends its traffic out through an exit node there, a Linux
machine on the home connection (a Raspberry Pi, a NAS, a mini PC). Its proxy
(browser-home-proxy) is where the filtering proxy hands those sites (BROWSER_HOME_SITES,
compose/browser/squid-home.conf). Nothing here starts or stops: the exit node is on as
long as that machine is. Before the remote browser opens such a site, the agent asks a
page through that proxy, so it can say plainly when the exit node doesn't answer instead
of a page that never loads.
"""

from __future__ import annotations

import logging
import time

import httpx

from intelligent_home_agent.tools.base import ToolError

log = logging.getLogger(__name__)

# Where the home connection comes out, as the internet sees it (city and country code).
PROBE_URL = "https://ipinfo.io/json"
PROBE_TIMEOUT_SECONDS = 15
# A check that passed holds that long: the browser asks it before each action on the site.
FRESH_SECONDS = 60

NOT_RUNNING = (
    "The home connection (the browser-home service, Tailscale) is not running: "
    "BROWSER_HOME_EXIT_NODE or BROWSER_HOME_TS_AUTHKEY is missing in the settings, or it "
    "failed to start (docs/browser.md). {host} only goes out through it, never directly "
    "nor through the VPN: tell the user it is not set up."
)
NO_ANSWER = (
    "The exit node on the user's home connection doesn't answer ({reason}): it is off, "
    "offline, or Tailscale stopped on it. {host} only goes out through that connection, "
    "never directly nor through the VPN: tell the user, so they check that the exit node "
    "at home is on and online, then try again."
)


class HomeExit:
    def __init__(self, proxy: str, *, probe_url: str = PROBE_URL) -> None:
        self.proxy = proxy
        self._probe_url = probe_url
        self._seen = ""
        self._until = 0.0

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(proxy=self.proxy, trust_env=False, timeout=PROBE_TIMEOUT_SECONDS)

    async def check(self, host: str) -> str:
        """Where the home connection comes out, once a page goes through it; a clear error
        when the service or the exit node doesn't answer."""
        if self._seen and time.monotonic() < self._until:
            return self._seen
        try:
            async with self._client() as client:
                response = await client.get(self._probe_url)
        except httpx.ConnectError as exc:
            # Refused by the proxy itself: the service is idle or not started.
            raise ToolError(NOT_RUNNING.format(host=host)) from exc
        except httpx.HTTPError as exc:
            # The proxy answers but nothing comes back through the exit node.
            raise ToolError(NO_ANSWER.format(host=host, reason=type(exc).__name__)) from exc
        if not response.is_success:
            reason = f"HTTP {response.status_code}"
            raise ToolError(NO_ANSWER.format(host=host, reason=reason))
        try:
            seen = response.json()
        except ValueError:
            seen = {}
        if not isinstance(seen, dict):
            seen = {}
        place = ", ".join(str(seen[k]) for k in ("city", "country") if seen.get(k))
        self._seen = f"the user's home connection ({place})" if place else "the user's home"
        self._until = time.monotonic() + FRESH_SECONDS
        log.info("Home connection up, seen from %s", place or "an unknown place")
        return self._seen
