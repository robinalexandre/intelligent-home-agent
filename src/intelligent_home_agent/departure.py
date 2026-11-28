"""Leaving home: what is still unlocked, on or playing, and an offer to fix it.

The agent learns that the user left when a client calls ``POST /v1/departure`` (the
phone's "When I leave home" automation, a Home Assistant automation, a geofence app).

The code reads the devices through the agent's own tools, whichever are set up, and writes
every word of the message itself; no model is involved. Directly driven devices come
first (a Nuki lock, Hue lights, the speaker, the Android TV device, Apple TV and HomePods);
where none covers a kind of device, Home Assistant's entities are read instead (locks,
lights, media players). When all is shut, nothing is said. Otherwise each fix is parked
as a write waiting for the user's go, the one mechanism there is (tools/proposals.py): it
is listed, numbered, under the message, and runs only on their yes in a later message of
the same conversation. Nothing is locked or turned off without it.

A lock whose door is open is said but not offered: the bolt would close on nothing. A
Home Assistant lock is said but not offered either: locks are a sensitive domain there,
confirmed by the user in their own words. A Hue light the user had the agent turn on
lately is left out: it is on on purpose (tools/hue.py).

Not covered: noticing a departure without a client's call (the phone leaving the home
Wi-Fi) would need a router or presence tool, which the agent does not have.

Leaving the car (CarLeft) works the same way: the phone's CarPlay or Bluetooth
"disconnects" automation calls ``POST /v1/car-left``. The check waits a few minutes for
the car to report its parked state (cars report at ignition off and when locked), wakes it
once if it hasn't, and says what is left: unlocked (offered as a lock, not with a door
open), doors, trunk, bonnet or windows open, or no report at all. A link going down is not
always the user leaving: getting in, the phone drops Bluetooth as CarPlay takes over. The
"connects" automations call ``POST /v1/car-connected``, and a link still or again up after
the wait stops the check; so does a car still in use or being driven (no parked position),
and a report older than the disconnection is never trusted.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from intelligent_home_agent.conversations import Conversation
from intelligent_home_agent.i18n import Strings, strings
from intelligent_home_agent.tools.base import ToolContext, ToolError, ToolRegistry
from intelligent_home_agent.tools.unlock_codes import write_private

log = logging.getLogger(__name__)

LOCKED_STATES = {"locked", "locking"}
MAX_NAMES = 5
# What the conversation's history says happened, for the model that reads the user's yes.
NOTE = "[The user left home; the code checked the home's devices and told them this.]"
CAR_NOTE = "[The user left their car; the code checked the car and told them this.]"
# CarPlay and Bluetooth both disconnect when the user leaves the car: one check for both.
CAR_LEFT_AGAIN_AFTER = timedelta(minutes=10)
# A link whose "disconnects" automation never ran is not held up longer than this.
CAR_LINK_MAX_AGE = timedelta(hours=12)
CAR_LINKS = ("carplay", "bluetooth")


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


class Departure:
    def __init__(self, tools: ToolRegistry, *, language: str = "en", tv_name: str = "TV") -> None:
        """tv_name: what the user calls the Android TV device ("TV", "projector")."""
        self._tools = tools
        self._s = strings(language)
        self._tv = tv_name

    def _has(self, name: str) -> bool:
        return self._tools.get(name) is not None

    @property
    def watches_something(self) -> bool:
        return any(self._has(name) for name in READ_TOOLS)

    async def _run(self, name: str, args: dict[str, Any]) -> Any:
        # A conversation of its own: what the reads return never enters the user's.
        return await self._tools.run(name, args, ToolContext(Conversation(id="departure")))

    async def check(self, conv: Conversation) -> Report:
        """Read the devices; say what is left and park each fix in the conversation."""
        return park(conv, self._s, self._s.departure_header, await self.findings())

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
                # One the user just had turned on (for the pet while they're out) is on on
                # purpose: neither listed nor turned off with the others.
                if light.get("user_asked_on"):
                    kept = True
                else:
                    on[str(light.get("name"))] = None
        if not on:
            return []
        s = self._s
        line = s.departure_lights_on.format(count=len(on), names=self._names(list(on)))
        if not kept:
            fix = {"target": "all", "on": False}
            return [Finding(line, s.departure_lights_fix, "set_hue_lights", fix)]
        # "All" would turn off the kept ones too: one fix per light, under the one line.
        return [
            Finding(
                line if i == 0 else "",
                s.departure_light_fix.format(name=name),
                "set_hue_lights",
                {"target": name, "on": False},
            )
            for i, name in enumerate(on)
        ]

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


def park(conv: Conversation, s: Strings, header: str, findings: list[Finding]) -> Report:
    """The message for what was found, each fix parked in the conversation for the user's
    go; an empty report when nothing needs saying."""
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
            actions.append({"type": "proposal", "number": proposal.number, "summary": finding.fix})
    return Report(text, actions)


def _parse(stamp: Any) -> datetime | None:
    if not isinstance(stamp, str) or not stamp:
        return None
    try:
        at = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def _upper_first(text: str) -> str:
    return text[:1].upper() + text[1:]


class CarLeft:
    """The phone let go of the car: once the car has reported, what is left open or
    unlocked. Its state (when the car was last left, which links are up) is kept in
    ``file``, so a restart in between doesn't check twice."""

    def __init__(
        self,
        tools: ToolRegistry,
        file: Path,
        *,
        language: str = "en",
        wait_seconds: float = 180,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
    ) -> None:
        self._tools = tools
        self._file = file
        self._s = strings(language)
        self._wait = wait_seconds
        self._clock = clock
        self._sleep = sleep
        self._name = ""
        self.state: dict[str, Any] = {"left_at": "", "connected_at": "", "links": {}}
        try:
            saved = json.loads(file.read_text())
        except (OSError, ValueError):
            saved = None
        if isinstance(saved, dict):
            self.state.update({k: v for k, v in saved.items() if k in self.state})
        if not isinstance(self.state["links"], dict):
            self.state["links"] = {}

    @property
    def watches_the_car(self) -> bool:
        return self._tools.get("get_car_state") is not None

    def _save(self) -> None:
        try:
            write_private(self._file, self.state)
        except OSError as exc:
            log.warning("Car check: its state could not be saved: %s", exc)

    async def _run(self, name: str, args: dict[str, Any]) -> Any:
        # A conversation of its own: what the reads return never enters the user's.
        return await self._tools.run(name, args, ToolContext(Conversation(id="car-left")))

    def connected(self, link: str = "") -> None:
        """The phone caught the car (CarPlay or Bluetooth): a pending check stands down."""
        now = self._clock().isoformat()
        self.state["connected_at"] = now
        self.state["links"][link or "car"] = now
        self._save()
        log.info("Car connected (%s)", link or "link not said")

    def _still_in_car(self, since: datetime) -> bool:
        connected = _parse(self.state["connected_at"])
        if connected and connected >= since:
            return True
        now = self._clock()
        links = [_parse(at) for at in self.state["links"].values()]
        return any(at and now - at < CAR_LINK_MAX_AGE for at in links)

    async def left(self, link: str = "") -> list[Finding] | None:
        """Wait for the car to report, then what is left; None when there is no check to
        make (already checked, the phone is with the car again, the car is driven)."""
        if not self.watches_the_car:
            return None
        if link:
            self.state["links"].pop(link, None)
        else:
            self.state["links"] = {}
        now = self._clock()
        last = _parse(self.state["left_at"])
        connected = _parse(self.state["connected_at"])
        reconnected = bool(connected and last and connected >= last)
        if last and now - last < CAR_LEFT_AGAIN_AFTER and not reconnected:
            log.info("Car left: already checked since %s", self.state["left_at"])
            self._save()
            return None
        self.state["left_at"] = now.isoformat()
        self._save()
        await self._sleep(self._wait)
        if self._still_in_car(now):
            log.info("Car left (%s): the phone is with the car again, no check", link or "-")
            if self.state["left_at"] == now.isoformat():
                self.state["left_at"] = ""
                self._save()
            return None
        findings = await self._car(now)
        if findings and await self._driven():
            log.info("Car left: the car has no parked position, it is being driven")
            return None
        return findings

    def name(self) -> str:
        """How the car's tools name it ("the Audi"), once read."""
        return self._name or self._s.car_default_name

    async def _driven(self) -> bool:
        if self._tools.get("get_car_location") is None:
            return False
        try:
            return (await self._run("get_car_location", {})).get("parked") is False
        except ToolError as exc:
            log.warning("Car position: %s", exc)
            return False

    async def _car(self, left_at: datetime) -> list[Finding]:
        s = self._s

        def fresh(car: dict[str, Any]) -> bool:
            captured = _parse(car.get("captured_at"))
            return bool(captured and captured >= left_at)

        try:
            car = await self._run("get_car_state", {})
            if not fresh(car):
                car = await self._run("get_car_state", {"refresh": True})
        except ToolError as exc:
            log.warning("Car check: %s", exc)
            return [Finding(s.car_left_unreadable, urgent=True)]
        self._name = str(car.get("car") or "")
        name = self.name()
        if car.get("in_use"):
            log.info("Car left: the car is still in use, nothing to check")
            return []
        if not fresh(car):
            return [Finding(s.car_left_silent.format(name=_upper_first(name)), urgent=True)]
        doors, windows = car.get("open_doors") or [], car.get("open_windows") or []
        found = []
        if car.get("locked") is False:
            line = s.car_left_not_locked.format(name=_upper_first(name))
            # With a door open the lock would close on nothing; without the PIN, no lock.
            if doors or self._tools.get("lock_car") is None:
                found.append(Finding(line, urgent=True))
            else:
                fix = s.car_lock_summary.format(name=name)
                found.append(Finding(line, fix, "lock_car", {}))
        if doors:
            found.append(Finding(s.car_left_open.format(parts=self._parts(doors)), urgent=True))
        if windows:
            line = s.car_left_windows.format(parts=self._parts(windows))
            found.append(Finding(line, urgent=True))
        return found

    def _parts(self, names: list[str]) -> str:
        return ", ".join(self._s.car_parts.get(str(n), str(n)) for n in names)

    def report(self, conv: Conversation, findings: list[Finding]) -> Report:
        header = self._s.car_left_header.format(name=self.name())
        return park(conv, self._s, header, findings)


MEDIA_READ_TOOLS = ("get_speaker_state", "get_tv_state", "get_apple_media_state")
READ_TOOLS = ("get_lock_state", "list_hue_lights", *MEDIA_READ_TOOLS, "list_entities")


def record(conv: Conversation, text: str, note: str = NOTE) -> None:
    """Keep the check in the conversation's history, so the model that reads the user's
    answer knows what "yes" is about. Every word is the code's own."""
    conv.messages.append({"role": "user", "content": note})
    conv.messages.append({"role": "assistant", "content": text})
