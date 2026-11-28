"""The pace of the agent's requests to a site whose bot protection blocks bursts, shared by
every way the agent reaches it (a provider's tools, the remote browser).

Some shops (Leclerc Drive behind DataDome) answer a burst of requests with a 403 and then
let nothing through for a while. So every request to such a site waits a few seconds
(with some randomness) after the previous one, one at a time; searches are capped per
minute; a search asked again shortly is answered from memory; and the first block stops
every request to the site until it has had time to lift, with a message the agent
relays instead of trying again. The user passing the site's check themselves in the
remote browser (request_login) lifts it.
"""

from __future__ import annotations

import asyncio
import re
import secrets
import time
from collections import OrderedDict, deque
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from intelligent_home_agent.tools.base import ToolError
from intelligent_home_agent.tools.web_pages import is_trusted

# The pause between two requests to the site, drawn anew each time.
GAP_SECONDS = (3.0, 6.0)
SEARCHES_PER_MINUTE = 6
# How long the agent leaves the site alone after a block.
BLOCK_SECONDS = 15 * 60
CACHE_SECONDS = 10 * 60
CACHE_SIZE = 50
_RANDOM = secrets.SystemRandom()


def _key(query: str) -> str:
    return " ".join(query.lower().split())


class SitePace:
    def __init__(
        self,
        site: str,
        label: str,
        *,
        blocked_by: str = r"\b403\b",
        protection: str = "bot protection",
        home_url: str = "",
        gap: tuple[float, float] | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        """``site``: the domain, subdomains included; ``label``: its name for the user;
        ``blocked_by``: how the site and its tools word a block (a regular expression);
        ``protection``: what blocks ("DataDome")."""
        self.site = site
        self.label = label
        self._blocked_by = re.compile(blocked_by, re.IGNORECASE)
        self._protection = protection
        self.home_url = home_url or f"https://{site}/"
        self._gap = gap
        self._clock = clock
        self._sleep = sleep
        self._lock = asyncio.Lock()
        self._last = -float("inf")
        self._searches: deque[float] = deque()
        self._blocked_until = -float("inf")
        self._cache: OrderedDict[str, tuple[float, str]] = OrderedDict()

    def covers(self, host: str) -> bool:
        return bool(host) and is_trusted(host.lower().rstrip("."), [self.site])

    def blocked_error(self) -> ToolError:
        minutes = max(1, round((self._blocked_until - self._clock()) / 60))
        return ToolError(
            f"{self.label}'s {self._protection} blocked the last request (HTTP 403): no "
            f"request goes to the site for about {minutes} more minute(s), by any way, as "
            "trying again keeps the block. Stop here and tell the user what was done and "
            "what is left; they can ask again later, or pass the site's check themselves in "
            f"the remote browser first (request_login on {self.home_url})."
        )

    def check(self) -> None:
        """Refuses while the site's block lasts."""
        if self._blocked_until > self._clock():
            raise self.blocked_error()

    def block(self) -> None:
        self._blocked_until = self._clock() + BLOCK_SECONDS
        self._cache.clear()

    def lift(self) -> None:
        """The user passes the site's check themselves (request_login)."""
        self._blocked_until = -float("inf")

    def blocks(self, text: str) -> bool:
        """Whether an answer says the site blocked the request; the block is then kept."""
        if self._blocked_by.search(text):
            self.block()
            return True
        return False

    def _count_search(self) -> None:
        now = self._clock()
        while self._searches and now - self._searches[0] >= 60:
            self._searches.popleft()
        if len(self._searches) >= SEARCHES_PER_MINUTE:
            wait = int(60 - (now - self._searches[0])) + 1
            raise ToolError(
                f"{SEARCHES_PER_MINUTE} {self.label} searches in the last minute already: "
                "searching faster gets the site to block the user. Use the results you have, "
                f"search fewer and broader terms, and wait {wait} seconds before the next one."
            )
        self._searches.append(now)

    @asynccontextmanager
    async def request(self, *, search: bool = False) -> AsyncIterator[None]:
        """One request to the site, after the pause since the previous one ended; one at
        a time."""
        async with self._lock:
            self.check()
            if search:
                self._count_search()
            wait = self._last + _RANDOM.uniform(*(self._gap or GAP_SECONDS)) - self._clock()
            if wait > 0:
                await self._sleep(wait)
            try:
                yield
            finally:
                self._last = self._clock()

    def cached(self, query: str) -> str | None:
        found = self._cache.get(_key(query))
        if found is None or self._clock() - found[0] > CACHE_SECONDS:
            return None
        return found[1]

    def remember(self, query: str, text: str) -> None:
        key = _key(query)
        self._cache[key] = (self._clock(), text)
        self._cache.move_to_end(key)
        while len(self._cache) > CACHE_SIZE:
            self._cache.popitem(last=False)
