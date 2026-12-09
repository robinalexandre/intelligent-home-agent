"""A phone gone quiet (docs/location.md, "A lost phone").

With Lineup's regular tracking on, the phone reports every 100 m or so, and its background
refresh and pushes reach the hub too. When the hub hears nothing at all from it (no
position, no request of any kind) for ``lost_phone_hours`` (LOCATION_LOST_PHONE_HOURS, or
the app's choice), the user is told once, in the main chats, with the last known position,
its time, the battery the phone last gave, a map link, and Apple's Find My to make it ring
or lock it. Half-way there, the hub sends one silent push first: a phone that is only
standing still wakes up, answers, and nothing is said.

During the quiet hours the message waits for their end. Heard again, the phone starts a new
count: the next silence may be told again. Regular tracking off (the phone's last position
says so), or the hours at 0, nothing is watched.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from lineup_agent.hub_location import HubLocation, distance_m, home_name
from lineup_agent.hub_location_history import iso, parse_instant
from lineup_agent.hub_store import HubStore
from lineup_agent.i18n import strings
from lineup_agent.tools.location import map_link
from lineup_agent.when import say_when

log = logging.getLogger(__name__)

CHECK_EVERY_S = 300

Clock = Callable[[], datetime]


class LostPhoneWatch:
    def __init__(
        self,
        location: HubLocation,
        hub: HubStore,
        settings: Any,
        # The message with the position for the main chats, and without it for a push.
        tell: Callable[[str, str], Awaitable[None]],
        ping: Callable[[], None] | None = None,
        clock: Clock = lambda: datetime.now(UTC),
    ) -> None:
        self.location = location
        self.hub = hub
        self.tell = tell
        self.ping = ping
        self._clock = clock
        self._tz = ZoneInfo(settings.timezone)
        self._language = settings.language
        self._home = home_name(settings)
        self._quiet = (settings.location_quiet_start, settings.location_quiet_end)
        self._default_hours = settings.location_lost_phone_hours

    @property
    def hours(self) -> int:
        history = self.location.history
        return history.settings.lost_phone_hours if history is not None else self._default_hours

    def quiet_now(self) -> bool:
        hour = self._clock().astimezone(self._tz).hour
        start, end = self._quiet
        if start == end:
            return False
        return hour >= start or hour < end if start > end else start <= hour < end

    def heard_at(self, device_id: str, phone: dict[str, Any]) -> datetime | None:
        """When the hub last heard from the phone: any request of its own, its last position."""
        device = self.hub.device(device_id)
        if device is None or device.revoked_at is not None:
            return None
        last = self.location.store.read().last
        heard = [device.last_seen_at, parse_instant(phone.get("since"))]
        if last is not None and last.get("device") == device_id:
            heard.append(parse_instant(last.get("received_at")))
        return max((h for h in heard if h is not None), default=None)

    async def check(self) -> list[str]:
        """One look at every phone on regular tracking; back, what was done (for the log)."""
        hours = self.hours
        if hours <= 0:
            return []
        done: list[str] = []
        now = self._clock()
        store = self.location.store
        for device_id, phone in (store.read().phones or {}).items():
            if phone.get("tracking") != "regular":
                continue
            heard = self.heard_at(device_id, phone)
            if heard is None:
                continue
            silent = now - heard
            key = iso(heard)
            if (
                self.ping is not None
                and silent >= timedelta(hours=hours) / 2
                and phone.get("pinged_for") != key
            ):
                self.ping()
                store.mark_phone(device_id, pinged_for=key)
                done.append(f"pinged {device_id}")
            if (
                silent >= timedelta(hours=hours)
                and phone.get("told_for") != key
                and not self.quiet_now()
            ):
                await self.tell(self.message(device_id, silent), self.short(device_id, silent))
                store.mark_phone(device_id, told_for=key)
                done.append(f"told {device_id}")
        return done

    def _name(self, device_id: str) -> str:
        device = self.hub.device(device_id)
        if device is not None and device.name:
            return device.name
        return strings(self._language).lost_phone_device

    def short(self, device_id: str, silent: timedelta) -> str:
        """Without the position, for a push service (ntfy) that is not the user's own."""
        hours = int(silent.total_seconds() // 3600)
        return strings(self._language).lost_phone_short.format(
            device=self._name(device_id), hours=hours
        )

    def message(self, device_id: str, silent: timedelta) -> str:
        s = strings(self._language)
        name = self._name(device_id)
        hours = int(silent.total_seconds() // 3600)
        last = self.location.store.read().last
        if last is None:
            return s.lost_phone_unknown.format(device=name, hours=hours)
        recorded = parse_instant(last.get("recorded_at"))
        when = say_when(recorded, self._tz, self._language, now=self._clock()) if recorded else ""
        battery = last.get("battery")
        return s.lost_phone_text.format(
            device=name,
            hours=hours,
            place=self._place(last),
            when=when,
            battery=s.lost_phone_battery.format(percent=round(battery * 100))
            if isinstance(battery, int | float)
            else "",
            link=map_link(last["latitude"], last["longitude"]),
        )

    def _place(self, last: dict[str, Any]) -> str:
        """The zone the position is in, else how far from home; the map link says the rest
        (no map server is asked from here: the message is the code's own)."""
        s = strings(self._language)
        here = (last["latitude"], last["longitude"])
        zones = self.location.zones()
        inside = [
            z for z in zones if distance_m(here, (z["latitude"], z["longitude"])) <= z["radius_m"]
        ]
        if inside:
            return inside[0]["name"]
        home = next((z for z in zones if z["home"]), None)
        if home is None:
            return s.lost_phone_somewhere
        km = f"{distance_m(here, (home['latitude'], home['longitude'])) / 1000:.1f}"
        if self._language in ("fr", "es"):
            km = km.replace(".", ",")
        return s.lost_phone_from_home.format(km=km, home=self._home)

    async def run(self) -> None:
        while True:
            try:
                if done := await self.check():
                    log.info("Lost-phone watch: %s", ", ".join(done))
            except Exception:
                log.exception("Lost-phone watch failed")
            await asyncio.sleep(CHECK_EVERY_S)
