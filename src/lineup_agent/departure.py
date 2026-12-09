"""Leaving home: what is still unlocked, on or playing, and an offer to fix it.

The agent learns that the user left when a client calls ``POST /v1/departure`` (the
phone's "When I leave home" automation, a Home Assistant automation, a geofence app). Two
more ways are off by default: Lineup telling the hub that the phone left the home zone
(``zone_crossed``, hub_location.py, with ``DEPARTURE_ON_LEAVING_HOME``), and, as a fallback,
the user's phone off the home Wi-Fi for ``DEPARTURE_WIFI_MINUTES``, read on the router
(``look_at_wifi``, tools/router.py's ``who_is_home``), in the daytime only: a sleeping phone
drops the Wi-Fi too. So does a phone whose Wi-Fi was turned off at home: a fresh Lineup
position or crossing that places it at home holds the departure back (``Whereabouts``); one
away, and the Wi-Fi decides. One too old or none: the phone is asked for a fresh position
first (a silent push, hub_locate.py), once per time off the Wi-Fi, and its answer counts the
same way; no answer in time, and the Wi-Fi decides. With either on, one
departure gives one check, however many of them see it: the next one waits until the phone
is back on the home Wi-Fi or, without a phone to watch, until ``SAME_DEPARTURE`` has passed.
Lineup's places show the check as a task of home that can only be turned off
(``set_enabled``, kept across restarts with the departure).

The code reads the devices through the agent's own tools, whichever are set up, and writes
every word of the message itself; no model is involved. Directly driven devices come
first (a Nuki lock, Hue lights, the speaker, the Android TV device, Apple TV and HomePods);
where none covers a kind of device, Home Assistant's entities are read instead (locks,
lights, media players). A Hue light the user had the agent turn on in the last hours is
left out: it is on on purpose, for a pet or to look lived in (tools/hue.py). When all is
shut, nothing is said. Otherwise each fix is parked
as a write waiting for the user's go, the one mechanism there is (tools/proposals.py): it
is listed, numbered, under the message, and runs only on their yes in a later message of
the same conversation. Nothing is locked or turned off without it.

A lock whose door is open is said but not offered: the bolt would close on nothing. A
Home Assistant lock is said but not offered either: locks are a sensitive domain there,
confirmed by the user in their own words.

Leaving the car works the same way, with a connected car (tools/car.py): the phone's
CarPlay and Bluetooth "disconnects" automations call ``POST /v1/car-left``. The code waits
a few minutes for the car to report its parked state (cars do when switched off and when
locked), wakes it once if it hasn't, and says what is left: unlocked (offered as a lock,
not with a door open), doors or windows open, or no report at all. A link going down is not
always the user leaving: getting in, the phone may drop Bluetooth as CarPlay takes over.
The "connects" automations call ``POST /v1/car-connected``, and a link still or again up
after the wait stops the check; so does a car in use or being driven (no parked position).
A report from before the phone let go is never trusted.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from lineup_agent.conversations import Conversation
from lineup_agent.i18n import strings
from lineup_agent.tools.base import ToolContext, ToolError, ToolRegistry
from lineup_agent.tools.car import captured
from lineup_agent.tools.find_my import distance_m

if TYPE_CHECKING:
    from lineup_agent.hub_location import HubLocation

log = logging.getLogger(__name__)

LOCKED_STATES = {"locked", "locking"}
MAX_NAMES = 5
# What the conversation's history says happened, for the model that reads the user's yes.
NOTE = "[The user left home; the code checked the home's devices and told them this.]"
CAR_NOTE = "[The user left their car; the code checked the car and told them this.]"
# CarPlay and Bluetooth both let go when the user leaves the car: one check for both.
CAR_LEFT_AGAIN_AFTER = timedelta(minutes=10)
# A link whose "disconnects" call never came is not held up longer than this.
CAR_LINK_MAX_AGE = timedelta(hours=12)
# On the Wi-Fi this long after leaving: home again (or never left). Sooner is the phone
# still holding the Wi-Fi, or catching it once more, on the way out.
BACK_HOME_AFTER = timedelta(minutes=10)
# Without a phone to watch on the Wi-Fi, two ways seeing the user leave this close together
# saw the same departure.
SAME_DEPARTURE = timedelta(minutes=30)
# The router unreadable this long in the Wi-Fi hours: departures off the Wi-Fi go unseen.
OUTAGE_MINUTES = 30
# A position or zone crossing this old says nothing of now, unless it came after the phone
# left the Wi-Fi.
FRESH_FIX = timedelta(minutes=15)
# A position vaguer than this says neither home nor away.
VAGUE_FIX_M = 1000
HOME, AWAY, UNKNOWN = "home", "away", "unknown"
KINDS = ("enter", "exit")


@dataclass
class Finding:
    line: str
    # The fix as the user reads it, and the tool call it runs; empty: nothing to offer.
    fix: str = ""
    tool: str = ""
    args: dict[str, Any] = field(default_factory=dict)
    # Said even when nothing can be fixed: an open door, a lock that could not be read.
    urgent: bool = False


@dataclass
class Report:
    # The message for the user, without the list of what waits; "" when all is shut.
    text: str = ""
    # {"type": "proposal", ...} for each fix parked, for main.with_waiting.
    actions: list[dict[str, Any]] = field(default_factory=list)


class Whereabouts:
    """Where the phone is, from Lineup alone (its last position and its home zone
    crossings), to second-guess a departure the Wi-Fi suggests: a phone with its Wi-Fi turned
    off at home drops off the router too. Find My is not asked: it needs its login again too
    often to be counted on. The freshest word wins; one too old or too vague says nothing."""

    def __init__(
        self,
        location: HubLocation | None,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._location = location
        self._clock = clock

    def _zone(self) -> tuple[float, float, float] | None:
        """The home zone's centre and radius, as Lineup watches it."""
        if self._location is None:
            return None
        zone = next((z for z in self._location.zones() if z.get("home")), None)
        if zone is None:
            return None
        return float(zone["latitude"]), float(zone["longitude"]), float(zone["radius_m"])

    def _place(self, zone: tuple[float, float, float], fix: tuple[Any, Any, Any]) -> str:
        try:
            here = (float(fix[0]), float(fix[1]))
            accuracy = float(fix[2] or 0)
        except (TypeError, ValueError):
            return UNKNOWN
        if accuracy > VAGUE_FIX_M:
            return UNKNOWN
        latitude, longitude, radius = zone
        return AWAY if distance_m(here, (latitude, longitude)) > radius + accuracy else HOME

    def where(self, since: datetime) -> str:
        """HOME, AWAY or UNKNOWN, from what Lineup said since ``since`` (the phone leaving
        the Wi-Fi) or in the last FRESH_FIX."""
        zone = self._zone()
        if zone is None:
            return UNKNOWN
        words = self._lineup(zone)
        now = self._clock()
        fresh = [(at, said) for at, said in words if at >= since or now - at <= FRESH_FIX]
        if not fresh:
            return UNKNOWN
        # The latest word; at the same instant, home before away.
        return max(fresh, key=_latest)[1]

    def latest(self) -> tuple[datetime, str] | None:
        """Lineup's latest word, however old: when, and HOME or AWAY."""
        zone = self._zone()
        words = self._lineup(zone) if zone is not None else []
        return max(words, key=_latest) if words else None

    def away_since(self) -> datetime | None:
        """Since when Lineup has had the phone away: its first word away after the last one
        at home. None while its latest word is home, or it says nothing."""
        zone = self._zone()
        since: datetime | None = None
        for at, said in sorted(self._lineup(zone) if zone is not None else [], key=_latest):
            if said == HOME:
                since = None
            elif since is None:
                since = at
        return since

    def _lineup(self, zone: tuple[float, float, float]) -> list[tuple[datetime, str]]:
        if self._location is None:
            return []
        kept = self._location.store.read()
        words: list[tuple[datetime, str]] = []
        last = kept.last or {}
        at = _parse(last.get("recorded_at"))
        place = self._place(
            zone, (last.get("latitude"), last.get("longitude"), last.get("accuracy_m"))
        )
        if at is not None and place != UNKNOWN:
            words.append((at, place))
        for move in kept.transitions or []:
            at = _parse(move.get("at"))
            if move.get("home") is True and at is not None and move.get("kind") in KINDS:
                words.append((at, AWAY if move["kind"] == "exit" else HOME))
        return words


def _latest(word: tuple[datetime, str]) -> tuple[datetime, bool]:
    """Orders Lineup's words in time; at the same instant, home after away."""
    return word[0], word[1] == HOME


class Departure:
    def __init__(
        self,
        tools: ToolRegistry,
        *,
        language: str = "en",
        tv_name: str = "TV",
        car_wait_seconds: float = 180,
        state_file: Path | None = None,
        timezone: str = "UTC",
        on_leaving_home: bool = False,
        wifi_device: str = "",
        wifi_minutes: int = 0,
        wifi_hours: tuple[int, int] = (8, 22),
        whereabouts: Whereabouts | None = None,
        locate: Callable[[], Awaitable[bool]] | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
    ) -> None:
        """tv_name: what the user calls the Android TV device ("TV", "projector");
        car_wait_seconds: how long the car is given to report it is parked, once the phone
        let go of it. state_file: where the departure under way and Lineup's switch are
        kept; on_leaving_home: Lineup leaving the home zone is a departure; wifi_device,
        wifi_minutes, wifi_hours: the phone off the home Wi-Fi that long, between those
        hours, is one too (0 minutes: off), unless ``whereabouts`` freshly places the phone
        at home. ``locate`` asks the phone for a fresh position and waits for it (whether
        one came), when ``whereabouts`` has nothing fresh to say."""
        self._tools = tools
        self._s = strings(language)
        self._tv = tv_name
        self._car_wait = car_wait_seconds
        self._file = state_file
        self._tz = ZoneInfo(timezone)
        self._on_leaving_home = on_leaving_home
        self._device = wifi_device.strip()
        self._wifi_seconds = wifi_minutes * 60
        self._wifi_hours = wifi_hours
        self._where = whereabouts
        self._locate = locate
        # The time off the Wi-Fi the phone was last asked about: once per departure episode.
        self._asked_for: datetime | None = None
        self._clock = clock
        self._sleep = sleep
        # Leaving the car, in memory: a restart during the wait loses that one check.
        self._car_left_at: datetime | None = None
        self._car_connected_at: datetime | None = None
        self._car_links: dict[str, datetime] = {}
        # Seen on the home Wi-Fi since the agent started: a Wi-Fi departure needs it.
        self._seen_home = False
        # Since when every Wi-Fi look failed, and whether the user was told.
        self._failing_since: datetime | None = None
        self._outage_said = False
        self.state: dict[str, Any] = {"away_since": "", "paused": False}
        if state_file is not None:
            try:
                saved = json.loads(state_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                saved = None
            if isinstance(saved, dict):
                if isinstance(saved.get("away_since"), str):
                    self.state["away_since"] = saved["away_since"]
                self.state["paused"] = saved.get("paused") is True

    def _has(self, name: str) -> bool:
        return self._tools.get(name) is not None

    def _save(self) -> None:
        if self._file is None:
            return
        self._file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._file.with_name(self._file.name + ".tmp")
        tmp.write_text(json.dumps(self.state), encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(self._file)

    # --- When the user left --------------------------------------------------------------

    @property
    def watches_wifi(self) -> bool:
        return bool(self._device) and self._wifi_seconds > 0 and self._has("who_is_home")

    @property
    def watches_leaving_home(self) -> bool:
        return self._on_leaving_home

    @property
    def automatic(self) -> bool:
        """The agent learns of a departure by itself (Lineup's zone, the Wi-Fi): then one
        departure gives one check, and Lineup shows the check with its switch."""
        return self._on_leaving_home or self.watches_wifi

    @property
    def away(self) -> bool:
        return bool(self.state["away_since"])

    @property
    def enabled(self) -> bool:
        """Lineup's switch (its places): off, leaving home checks nothing."""
        return not self.state["paused"]

    def set_enabled(self, on: bool) -> None:
        self.state["paused"] = not on
        self._save()

    def departed(self, source: str) -> bool:
        """The user left (``source``: "client", "lineup", "wifi"): whether to check the home
        now. Switched off in Lineup, never; with a way of its own to learn of a departure,
        once per departure."""
        if not self.enabled:
            log.info("Departure (%s): the check is turned off in Lineup", source)
            return False
        if not self.automatic:
            return True
        now = self._clock()
        if self.watches_wifi:
            checked = self.away
        else:
            last = _parse(self.state["away_since"])
            checked = last is not None and timedelta(0) <= now - last < SAME_DEPARTURE
        if checked:
            log.info("Departure (%s) already checked since %s", source, self.state["away_since"])
            return False
        self.state["away_since"] = now.isoformat()
        self._save()
        log.info("Departure (%s): checking the home", source)
        return True

    def zone_crossed(self, transition: dict[str, Any]) -> bool:
        """Lineup's zone transition: leaving the home zone is a departure, as a client's call
        is. Whether to check the home now."""
        if not self._on_leaving_home:
            return False
        if transition.get("home") is not True or transition.get("kind") != "exit":
            return False
        if transition.get("manual"):
            return False
        return self.departed("lineup")

    def in_wifi_hours(self) -> bool:
        start, end = self._wifi_hours
        return start <= self._clock().astimezone(self._tz).hour < end

    async def look_at_wifi(self) -> bool:
        """The fallback: the phone off the home Wi-Fi for long enough is a departure; back on
        it after one, the user is home again. Whether to check the home now."""
        if not self.watches_wifi:
            return False
        rows = (await self._run("who_is_home", {"devices": [self._device]})).get("devices", [])
        row = rows[0] if rows and isinstance(rows[0], dict) else {}
        if row.get("known_to_the_router") is False:
            return False
        now = self._clock()
        if row.get("connected"):
            self._seen_home = True
            away_since = _parse(self.state["away_since"])
            # On the Wi-Fi well after the departure: came back, or never really left.
            if away_since and now >= away_since + BACK_HOME_AFTER:
                log.info("Back home: the next departure gets checked")
                self.state["away_since"] = ""
                self._save()
            return False
        last_seen = _parse(row.get("last_seen"))
        if (
            self.away
            or not self._seen_home
            or last_seen is None
            or (now - last_seen).total_seconds() < self._wifi_seconds
            or not self.in_wifi_hours()
        ):
            return False
        if await self._located_home(last_seen):
            return False
        return self.departed("wifi")

    def _where_now(self, off_wifi_since: datetime) -> str:
        return UNKNOWN if self._where is None else self._where.where(off_wifi_since)

    async def _located_home(self, off_wifi_since: datetime) -> bool:
        """Lineup, freshly, places the phone at home: off the Wi-Fi is no departure then (its
        Wi-Fi turned off). Away: the Wi-Fi decides. Too old or nothing said: the phone is
        asked once per time off the Wi-Fi (``locate``), and what Lineup says after that
        counts the same way; no answer, the Wi-Fi decides."""
        place = self._where_now(off_wifi_since)
        if place == UNKNOWN and self._locate is not None and self._asked_for != off_wifi_since:
            self._asked_for = off_wifi_since
            try:
                answered = await self._locate()
            except Exception:
                log.warning("Departure (wifi): asking the phone where it is failed", exc_info=True)
                answered = False
            # Read again either way: an older app answers without the request's id.
            place = self._where_now(off_wifi_since)
            log.info(
                "Departure (wifi): the phone was asked where it is: %s, Lineup says %s",
                "answered" if answered else "no answer",
                place,
            )
        if place != HOME:
            return False
        log.info(
            "Departure (wifi): off the Wi-Fi since %s, but Lineup places the phone at home",
            off_wifi_since.isoformat(timespec="minutes"),
        )
        return True

    async def watch(
        self,
        on_departure: Callable[[], Awaitable[Any]],
        every_seconds: float,
        tell: Callable[[str], Awaitable[Any]] | None = None,
    ) -> None:
        """Looks at the Wi-Fi every ``every_seconds``; ``on_departure`` checks and tells;
        ``tell`` says when the router has been out of reach for a while, and its return."""
        while True:
            await self.look_once(on_departure, tell)
            await asyncio.sleep(every_seconds)

    async def look_once(
        self,
        on_departure: Callable[[], Awaitable[Any]],
        tell: Callable[[str], Awaitable[Any]] | None = None,
    ) -> None:
        """One look at the Wi-Fi. The router out of reach is expected now and then: one line,
        and the user told once if it lasts in the Wi-Fi hours, then once when it is back."""
        try:
            due = await self.look_at_wifi()
        except ToolError as exc:
            log.warning("Departure: the Wi-Fi look failed: %s", exc)
            await self._router_failed(tell)
            return
        except Exception:
            log.warning("Departure: the Wi-Fi look failed", exc_info=True)
            return
        await self._router_answered(tell)
        if due:
            try:
                await on_departure()
            except Exception:
                log.warning("Departure: the check after leaving the Wi-Fi failed", exc_info=True)

    async def _router_failed(self, tell: Callable[[str], Awaitable[Any]] | None) -> None:
        now = self._clock()
        if self._failing_since is None:
            self._failing_since = now
        if (
            self._outage_said
            or now - self._failing_since < timedelta(minutes=OUTAGE_MINUTES)
            or not self.in_wifi_hours()
        ):
            return
        log.error(
            "The router has not answered since %s: the Wi-Fi departure check is paused",
            self._failing_since.isoformat(timespec="minutes"),
        )
        self._outage_said = True
        await _tell(tell, self._s.departure_wifi_lost.format(minutes=OUTAGE_MINUTES))

    async def _router_answered(self, tell: Callable[[str], Awaitable[Any]] | None) -> None:
        self._failing_since = None
        # Back at night: said in the morning, at the first look that works.
        if not self._outage_said or not self.in_wifi_hours():
            return
        log.info("The router answers again: the Wi-Fi departure check is back")
        self._outage_said = False
        await _tell(tell, self._s.departure_wifi_back)

    @property
    def watches_something(self) -> bool:
        return any(self._has(name) for name in READ_TOOLS) or self.watches_car

    @property
    def watches_car(self) -> bool:
        return self._has("get_car_state")

    async def _run(self, name: str, args: dict[str, Any]) -> Any:
        # A conversation of its own: what the reads return never enters the user's.
        return await self._tools.run(name, args, ToolContext(Conversation(id="departure")))

    async def check(self, conv: Conversation) -> Report:
        """Read the devices; say what is left and park each fix in the conversation."""
        return self.report(await self.findings(), self._s.departure_header, conv)

    def report(self, findings: list[Finding], header: str, conv: Conversation) -> Report:
        """What was found, under its header, each fix parked in the conversation; an empty
        Report when nothing is worth saying."""
        s = self._s
        if not any(f.fix or f.urgent for f in findings):
            return Report()
        text = "\n".join([header, *(f.line for f in findings if f.line)])
        fixes = [f for f in findings if f.fix]
        if not fixes:
            text += "\n" + s.departure_no_fix
        conv.turn += 1
        actions = []
        for finding in fixes:
            proposal, new = conv.propose(finding.tool, finding.args, finding.fix)
            if new or not proposal.shown:
                actions.append(
                    {"type": "proposal", "number": proposal.number, "summary": finding.fix}
                )
        return Report(text, actions)

    def car_connected(self, link: str = "") -> None:
        """The phone caught the car (CarPlay or Bluetooth): a pending car check stands down."""
        now = self._clock()
        self._car_connected_at = now
        self._car_links[link or "car"] = now

    def _still_in_car(self, since: datetime) -> bool:
        if self._car_connected_at and self._car_connected_at >= since:
            return True
        now = self._clock()
        return any(now - at < CAR_LINK_MAX_AGE for at in self._car_links.values())

    async def left_car(self, link: str = "") -> tuple[list[Finding], str] | None:
        """The phone let go of the car: after the wait, what is left on it and the car's
        name; None when there is nothing to check (no car, the same stop seen already, the
        phone with the car again, the car being driven)."""
        if not self.watches_car:
            return None
        if link:
            self._car_links.pop(link, None)
        else:
            self._car_links.clear()
        now = self._clock()
        last, connected = self._car_left_at, self._car_connected_at
        reconnected = connected and last and connected >= last
        if last and now - last < CAR_LEFT_AGAIN_AFTER and not reconnected:
            log.info("Car left: already checked since %s", last.isoformat())
            return None
        self._car_left_at = now
        await self._sleep(self._car_wait)
        if self._still_in_car(now):
            log.info("Car left (%s): the phone is with the car again, no check", link or "-")
            if self._car_left_at == now:
                self._car_left_at = None
            return None
        findings, name = await self._car(now)
        if findings and await self._driven():
            log.info("Car left: the car has no parked position, it is being driven")
            return None
        return findings, name

    async def _driven(self) -> bool:
        if not self._has("get_car_location"):
            return False
        try:
            return (await self._run("get_car_location", {})).get("parked") is False
        except ToolError as exc:
            log.warning("Car position: %s", exc)
            return False

    async def _car(self, left_at: datetime) -> tuple[list[Finding], str]:
        s = self._s

        def fresh(car: dict[str, Any]) -> bool:
            # A report from before the phone let go may show the door opened to get in.
            at = captured(car)
            return bool(at and at >= left_at)

        try:
            car = await self._run("get_car_state", {})
            if not fresh(car):
                car = await self._run("get_car_state", {"refresh": True})
        except ToolError as exc:
            log.warning("Car check: %s", exc)
            return [Finding(s.car_left_unreadable, urgent=True)], s.car_default_name
        name = str(car.get("car") or s.car_default_name)
        named = name[:1].upper() + name[1:]
        if car.get("in_use"):
            log.info("Car left: the car is still in use, nothing to check")
            return [], name
        if not fresh(car):
            return [Finding(s.car_left_silent.format(name=named), urgent=True)], name
        doors, windows = car.get("open_doors") or [], car.get("open_windows") or []
        found = []
        if car.get("locked") is False:
            line = s.car_left_not_locked.format(name=named)
            # With a door open the lock would close on nothing; without the PIN, no lock.
            if doors or not self._has("lock_car"):
                found.append(Finding(line, urgent=True))
            else:
                fix = s.car_lock_summary.format(name=name)
                found.append(Finding(line, fix, "lock_car", {}))
        if doors:
            found.append(Finding(s.car_left_open.format(parts=self._parts(doors)), urgent=True))
        if windows:
            line = s.car_left_windows.format(parts=self._parts(windows))
            found.append(Finding(line, urgent=True))
        return found, name

    def _parts(self, names: list[str]) -> str:
        return ", ".join(self._s.car_parts.get(n, n) for n in names)

    async def findings(self) -> list[Finding]:
        s = self._s
        readers: list[tuple[Callable[[], Awaitable[list[Finding]]], str, bool]] = [
            (self._lock, s.departure_lock, True),
            (self._lights, s.departure_lights, False),
            (self._speaker, s.departure_speaker, False),
            (self._tv_device, s.departure_tv, False),
            (self._apple, s.departure_apple, False),
            (self._home_assistant, s.departure_ha, False),
        ]
        found: list[Finding] = []
        for read, what, urgent in readers:
            try:
                found += await read()
            except ToolError as exc:
                log.warning("Departure check: %s", exc)
                found.append(Finding(s.departure_unreadable.format(what=what), urgent=urgent))
        return found

    def _names(self, names: list[str]) -> str:
        shown = ", ".join(names[:MAX_NAMES])
        if len(names) > MAX_NAMES:
            shown += self._s.departure_and_more.format(count=len(names) - MAX_NAMES)
        return shown

    async def _lock(self) -> list[Finding]:
        if not self._has("get_lock_state"):
            return []
        s = self._s
        locks = (await self._run("get_lock_state", {})).get("locks", [])
        found = []
        for lock in locks:
            if lock.get("device") not in {"smart_lock", "smartdoor"}:
                continue
            name = str(lock.get("name") or s.departure_lock)
            if lock.get("state") in LOCKED_STATES:
                continue
            if lock.get("door") == "open":
                found.append(Finding(s.departure_door_open.format(name=name), urgent=True))
                continue
            found.append(
                Finding(
                    s.departure_not_locked.format(name=name),
                    s.departure_lock_fix.format(name=name),
                    "lock_door",
                    {"lock": name},
                )
            )
        return found

    async def _lights(self) -> list[Finding]:
        if not self._has("list_hue_lights"):
            return []
        on: dict[str, None] = {}
        kept = False
        for room in (await self._run("list_hue_lights", {})).get("rooms", []):
            for light in room.get("lights", []):
                if not (light.get("on") and light.get("reachable", True)):
                    continue
                # One the user just had turned on (for a pet while they're out) is on on
                # purpose: neither listed nor turned off with the others.
                if light.get("user_asked_on"):
                    kept = True
                else:
                    on[str(light.get("name"))] = None
        if not on:
            return []
        s = self._s
        line = s.departure_lights_on.format(count=len(on), names=self._names(list(on)))
        if kept:
            # One line, and a fix per light: "all" would turn the kept one off too.
            return [
                Finding(
                    line if index == 0 else "",
                    s.departure_light_fix.format(name=name),
                    "set_hue_lights",
                    {"target": name, "on": False},
                )
                for index, name in enumerate(on)
            ]
        fix = {"target": "all", "on": False}
        return [Finding(line, s.departure_lights_fix, "set_hue_lights", fix)]

    async def _speaker(self) -> list[Finding]:
        if not self._has("get_speaker_state"):
            return []
        state = await self._run("get_speaker_state", {})
        if state.get("playing") != "playing" or state.get("muted"):
            return []
        s = self._s
        return [
            Finding(
                s.departure_speaker_playing,
                s.departure_speaker_fix,
                "control_speaker",
                {"standby": True},
            )
        ]

    async def _tv_device(self) -> list[Finding]:
        if not self._has("get_tv_state"):
            return []
        state = await self._run("get_tv_state", {})
        if not state.get("on"):
            return []
        s = self._s
        app = f" ({state['app']})" if state.get("app") else ""
        return [
            Finding(
                s.departure_tv_on.format(name=self._tv, app=app),
                s.departure_tv_fix.format(name=self._tv),
                "control_tv",
                {"power": "off"},
            )
        ]

    async def _apple(self) -> list[Finding]:
        if not self._has("get_apple_media_state"):
            return []
        s = self._s
        found = []
        for row in (await self._run("get_apple_media_state", {})).get("devices", []):
            name = str(row.get("device"))
            # Asleep off the network is off; a HomePod that speaks for the Apple TV shows
            # the TV's state with its own power off, and the TV is said already.
            if row.get("reachable") is False or not row.get("on"):
                continue
            if row.get("kind") == "apple_tv":
                app = f" ({row['app']})" if row.get("app") else ""
                found.append(
                    Finding(
                        s.departure_apple_tv_on.format(name=name, app=app),
                        s.departure_apple_tv_fix.format(name=name),
                        "control_apple_media",
                        {"device": name, "action": "turn_off"},
                    )
                )
            elif row.get("playing"):
                found.append(
                    Finding(
                        s.departure_homepod_playing.format(name=name),
                        s.departure_homepod_fix.format(name=name),
                        "control_apple_media",
                        {"device": name, "action": "pause"},
                    )
                )
        return found

    async def _home_assistant(self) -> list[Finding]:
        """Home Assistant's entities, for each kind of device no direct tool covers."""
        if not (self._has("list_entities") and self._has("call_service")):
            return []
        s = self._s
        found: list[Finding] = []
        if not self._has("get_lock_state"):
            for lock in await self._entities("lock"):
                if lock.get("state") == "unlocked":
                    line = s.departure_not_locked_ask.format(name=lock["name"])
                    found.append(Finding(line, urgent=True))
        if not self._has("list_hue_lights"):
            on = [e for e in await self._entities("light") if e.get("state") == "on"]
            if on:
                names = self._names([str(e["name"]) for e in on])
                found.append(
                    Finding(
                        s.departure_lights_on.format(count=len(on), names=names),
                        s.departure_lights_fix,
                        "call_service",
                        {
                            "domain": "light",
                            "service": "turn_off",
                            "entity_id": [e["entity_id"] for e in on],
                        },
                    )
                )
        if not any(self._has(name) for name in MEDIA_READ_TOOLS):
            for player in await self._entities("media_player"):
                if player.get("state") != "playing":
                    continue
                found.append(
                    Finding(
                        s.departure_player_playing.format(name=player["name"]),
                        s.departure_player_fix.format(name=player["name"]),
                        "call_service",
                        {
                            "domain": "media_player",
                            "service": "media_pause",
                            "entity_id": [player["entity_id"]],
                        },
                    )
                )
        return found

    async def _entities(self, domain: str) -> list[dict[str, Any]]:
        return (await self._run("list_entities", {"domain": domain})).get("entities", [])


MEDIA_READ_TOOLS = ("get_speaker_state", "get_tv_state", "get_apple_media_state")
READ_TOOLS = ("get_lock_state", "list_hue_lights", *MEDIA_READ_TOOLS, "list_entities")


async def _tell(tell: Callable[[str], Awaitable[Any]] | None, text: str) -> None:
    if tell is None:
        return
    try:
        await tell(text)
    except Exception:
        log.warning("Departure: could not tell the user", exc_info=True)


def _parse(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        at = datetime.fromisoformat(value)
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def record(conv: Conversation, text: str, note: str = NOTE) -> None:
    """Keep the check in the conversation's history, so the model that reads the user's
    answer knows what "yes" is about. Every word is the code's own."""
    conv.messages.append({"role": "user", "content": note})
    conv.messages.append({"role": "assistant", "content": text})
