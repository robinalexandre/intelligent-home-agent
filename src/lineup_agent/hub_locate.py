"""Asking Lineup on the phone where it is now (docs/hub-api.md §15, "Asking for a position").

A departure the Wi-Fi suggests (departure.py) is held back when a fresh Lineup position
places the phone at home. When the last position is too old to say, the hub asks the phone
for a new one: a silent push (``content-available``, ``apns-push-type: background``,
priority 5, no text) to each device of the owner that shares its location and takes pushes,
carrying a request id that is short-lived and good for one answer. Lineup takes one fix and
sends it with ``PUT /location``, the id in ``request``. The hub waits for that answer a
minute at most (``DEPARTURE_LOCATE_SECONDS``), on the event loop, never holding it.

An older app never answers: the wait ends and the departure is decided as before. Over the
relay the push carries the id as its ``ref``, the only field the relay lets through besides
``aps``; sent straight to Apple it is ``hub.locate``, beside ``hub.changed: ["location"]``,
which an older app already answers with a fresh position (the lost-phone ping).

Requests are few: one per departure episode (departure.py keeps that), and the hub sends
none sooner than ``MIN_GAP`` after the last, nor more than ``MAX_PER_DAY`` a day.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from lineup_agent.hub_location import HubLocation
    from lineup_agent.hub_push import PushCenter

log = logging.getLogger(__name__)

REQUEST_PREFIX = "loc_"
REQUEST_LIMIT = 64
DEFAULT_TIMEOUT_SECONDS = 60
# iOS may hand a fix it took a little before the push: still an answer.
ANSWER_SKEW = timedelta(minutes=2)
MIN_GAP = timedelta(minutes=10)
MAX_PER_DAY = 12


def _parse(instant: Any) -> datetime | None:
    if not isinstance(instant, str):
        return None
    try:
        at = datetime.fromisoformat(instant.replace("Z", "+00:00"))
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=UTC)


@dataclass
class Pending:
    id: str
    devices: frozenset[str]
    asked_at: datetime
    expires_at: datetime
    answered: asyncio.Event = field(default_factory=asyncio.Event)
    fix: dict[str, Any] | None = None


class PhoneLocator:
    """Asks the phones for a fresh position and ties their answer to the request."""

    def __init__(
        self,
        location: HubLocation,
        push: PushCenter,
        *,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._location = location
        self._push = push
        self.timeout = timeout
        self._clock = clock
        self._pending: dict[str, Pending] = {}
        self._asked: list[datetime] = []

    @property
    def enabled(self) -> bool:
        return self.timeout > 0 and self._push.enabled

    def sharing(self) -> set[str]:
        """The devices that share their location: those that sent a position since the
        sharing was last turned off (``DELETE /location`` forgets them all)."""
        kept = self._location.store.read()
        devices = set((kept.phones or {}).keys())
        last = kept.last or {}
        if isinstance(last.get("device"), str):
            devices.add(last["device"])
        return devices

    def _forget_expired(self, now: datetime) -> None:
        for request_id in [k for k, p in self._pending.items() if p.expires_at < now]:
            del self._pending[request_id]

    def _allowed(self, now: datetime) -> bool:
        self._asked = [at for at in self._asked if now - at < timedelta(days=1)]
        if self._asked and now - self._asked[-1] < MIN_GAP:
            log.info("Locate: not asked, the last request was %s", self._asked[-1].isoformat())
            return False
        if len(self._asked) >= MAX_PER_DAY:
            log.warning("Locate: not asked, %d requests in a day already", MAX_PER_DAY)
            return False
        return True

    async def ask(self) -> bool:
        """Asks the phones and waits for one of them to answer; back, whether a fresh
        position came (it is then kept as the last one, as any position is)."""
        return await self.locate() is not None

    async def locate(self) -> dict[str, Any] | None:
        """The fix that answered, or None: nothing asked (off, the rate limit, no phone that
        shares its location and takes pushes) or no answer in time."""
        if not self.enabled:
            return None
        now = self._clock()
        self._forget_expired(now)
        devices = self.sharing()
        if not devices or not self._allowed(now):
            return None
        request_id = REQUEST_PREFIX + secrets.token_hex(12)
        pending = Pending(
            request_id,
            frozenset(devices),
            now,
            now + timedelta(seconds=self.timeout),
        )
        self._pending[request_id] = pending
        self._asked.append(now)
        try:
            sent = await self._push.locate(devices, request_id, self.timeout)
            if not sent:
                log.info("Locate: no phone took the request")
                return None
            log.info("Locate: asked %d phone(s), waiting %ss", sent, int(self.timeout))
            try:
                await asyncio.wait_for(pending.answered.wait(), self.timeout)
            except TimeoutError:
                log.info("Locate: no answer in %ss", int(self.timeout))
                return None
            return pending.fix
        finally:
            self._pending.pop(request_id, None)

    def answer(self, request_id: Any, device: str, fix: dict[str, Any]) -> bool:
        """A position sent with ``request``: the answer when the request is still waiting,
        was sent to that device, and the fix is from after it (give or take ANSWER_SKEW).
        Anything else is an ordinary position: kept, but no answer."""
        if not isinstance(request_id, str) or len(request_id) > REQUEST_LIMIT:
            return False
        now = self._clock()
        self._forget_expired(now)
        pending = self._pending.get(request_id)
        if pending is None or pending.answered.is_set():
            log.info("Locate: an answer to an unknown or expired request, ignored")
            return False
        recorded = _parse(fix.get("recorded_at"))
        if device not in pending.devices or recorded is None:
            log.info("Locate: an answer from a device that was not asked, ignored")
            return False
        if recorded < pending.asked_at - ANSWER_SKEW:
            log.info("Locate: an answer with a fix older than the request, ignored")
            return False
        pending.fix = fix
        pending.answered.set()
        log.info("Locate: %s answered", device)
        return True
