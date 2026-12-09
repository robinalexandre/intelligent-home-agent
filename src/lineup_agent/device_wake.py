"""Waking a computer of the user's at home (docs/wake.md): a handoff due on it runs now,
not at its next login, and a connector that runs on it (the private bridge) answers.

One way per computer (``config.WakeDevice``):

- ``wol``: a Wake-on-LAN magic packet, sent by this server as a UDP broadcast. Only from a
  server on the home network: a broadcast never leaves the network it is sent on, so a
  server in the cloud wakes nothing this way.
- ``home_assistant``: the same packet, sent by Home Assistant's ``wake_on_lan``
  integration, which is at home: the way for a server elsewhere.
- ``sleep_proxy``: a Mac asleep on mains power hands its network presence to a Bonjour
  Sleep Proxy on the network (an Apple TV, a HomePod, an AirPort base station), which wakes
  it when a connection comes for one of its services. The agent connects to that port,
  through ``HOME_PROXY_URL`` from elsewhere.

The agent tells the computer woke when it answers on ``port``. With the wake service set up
there (scripts/wake_service.py), it also tells it how long to stay awake, and the service
runs what it was set up with (the notes' sync, which starts the runs due there). The token
never travels: the service sends a fresh nonce, the agent answers
HMAC-SHA256(token, nonce + minutes), so a recorded exchange can't be played again. Only
addresses of the home network are ever called, and only those the user set: the model
names a computer, never an address.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import re
import socket
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Literal
from zoneinfo import ZoneInfo

from lineup_agent.config import LIMITED_BROADCAST, WakeDevice, home_address_refused
from lineup_agent.tools.apple_media import open_tunnel
from lineup_agent.tools.mcp_client import Unavailable, Unreachable

if TYPE_CHECKING:
    from lineup_agent.hub_cache import Change, HubCache

log = logging.getLogger(__name__)

STEP_SECONDS = 4.0
PAUSE_SECONDS = 2.0
WAKE_SECONDS = 90.0
DEFAULT_MINUTES = 15
MAX_MINUTES = 240
# Long enough for the sync to start the run, which then keeps the computer awake by itself.
HANDOFF_MINUTES = 30
# What a connector's call asks for: the time a few calls in a row take.
CONNECTOR_MINUTES = 15
CHECK_SECONDS = 60.0
# A run note waiting longer than this is stale: it no longer wakes anything.
RECENT = timedelta(days=1)
WAITING = frozenset({"", "queued"})
WOL_PORT = 9
_STAMP = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d")
_REPLY = re.compile(r"^- (\d{4}-\d\d-\d\d \d\d:\d\d) · ", re.MULTILINE)
# The wake service's first line: a fresh nonce of 32 random bytes, in hex.
_CHALLENGE = re.compile(r"challenge ([0-9a-f]{64})")

Stream = tuple[asyncio.StreamReader, asyncio.StreamWriter]
Connector = Callable[[str, int], Awaitable[Stream]]
Datagram = Callable[[str, int, bytes], Awaitable[None]]
# awake: it answered. sent: the packet went, and nothing says whether it woke (no host
# set). silent: it never answered (away, off, or a Mac asleep on battery).
Outcome = Literal["awake", "sent", "silent"]


class WakeError(Exception):
    """Waking could not even be tried: the packet could not leave, Home Assistant refused."""


class WakeRefused(WakeError):
    """The computer's wake service answered, and not with a yes (a wrong token)."""


def wake_proof(token: str, nonce: str, minutes: int) -> str:
    """What answers the wake service's challenge: HMAC-SHA256 of the nonce then the minutes
    (in decimal), keyed by the token. scripts/wake_service.py checks the same."""
    message = f"{nonce}{minutes}".encode()
    return hmac.new(token.encode(), message, hashlib.sha256).hexdigest()


def magic_packet(mac: str) -> bytes:
    """Six 0xFF bytes, then the MAC address sixteen times."""
    raw = bytes.fromhex(re.sub(r"[^0-9A-Fa-f]", "", mac))
    if len(raw) != 6:
        raise ValueError("A MAC address has six bytes.")
    return b"\xff" * 6 + raw * 16


def _home(address: str) -> str:
    """The address, when it is one of the home network's; OSError otherwise, checked at
    each connection and not only when it was saved."""
    if home_address_refused(address) is not None:
        raise OSError("not an address of the home network")
    return address.strip("[]")


def direct_connector() -> Connector:
    """Connections from this server, on the home network."""

    async def connect(host: str, port: int) -> Stream:
        return await asyncio.open_connection(_home(host), port)

    return connect


def proxy_connector(proxy: str) -> Connector:
    """Connections to the home network through an HTTP proxy there (HOME_PROXY_URL)."""

    async def connect(host: str, port: int) -> Stream:
        sock = await open_tunnel(asyncio.get_running_loop(), proxy, _home(host), port)
        return await asyncio.open_connection(sock=sock)

    return connect


def udp_sender() -> Datagram:
    """A UDP broadcast from this server: only reaches the network the server is on."""

    async def send(address: str, port: int, data: bytes) -> None:
        if address != LIMITED_BROADCAST:
            _home(address)
        loop = asyncio.get_running_loop()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.setblocking(False)
            await loop.sock_sendto(sock, data, (address, port))
        finally:
            sock.close()

    return send


class DeviceWaker:
    """Wakes one computer and tells whether it answered. One wake at a time: each asks
    again, so a note pushed during the previous one is synced too."""

    def __init__(
        self,
        device: WakeDevice,
        *,
        connect: Connector,
        datagram: Datagram | None = None,
        ha: Any = None,
        wake_seconds: float = WAKE_SECONDS,
        pause_seconds: float = PAUSE_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.device = device
        self._connect = connect
        self._datagram = datagram or udp_sender()
        self._ha = ha
        self._wake_seconds = wake_seconds
        self._pause_seconds = pause_seconds
        self._clock = clock
        self._lock = asyncio.Lock()

    @property
    def name(self) -> str:
        return self.device.name

    async def wake(self, minutes: int = DEFAULT_MINUTES) -> Outcome:
        minutes = max(1, min(MAX_MINUTES, int(minutes)))
        device = self.device
        async with self._lock:
            if device.host is None:
                await self._send()
                return "sent"
            deadline = self._clock() + self._wake_seconds
            while True:
                if await self._awake(minutes):
                    return "awake"
                if self._clock() >= deadline:
                    return "silent"
                # Asleep, a Mac lets its sleep proxy answer for it: the connection just
                # tried is the knock that wakes it.
                if device.method != "sleep_proxy":
                    await self._send()
                await asyncio.sleep(self._pause_seconds)

    async def _open(self, port: int) -> Stream:
        assert self.device.host is not None
        return await asyncio.wait_for(self._connect(self.device.host, port), STEP_SECONDS)

    async def _answers(self, port: int) -> bool:
        try:
            _, writer = await self._open(port)
        except (OSError, TimeoutError):
            return False
        writer.close()
        return True

    async def _awake(self, minutes: int) -> bool:
        device = self.device
        if device.wake_port is None:
            return await self._answers(device.port)
        if device.method == "sleep_proxy":
            # The knock: the wake service's port is no service the proxy wakes it for.
            await self._answers(device.port)
        answer = await self._ask(minutes)
        if answer is None:
            return False
        if answer.startswith("awake"):
            return True
        raise WakeRefused(answer[:80])

    async def _ask(self, minutes: int) -> str | None:
        """The wake service's answer; None when it can't be reached (asleep)."""
        assert self.device.wake_port is not None and self.device.wake_token is not None
        try:
            reader, writer = await self._open(self.device.wake_port)
        except (OSError, TimeoutError):
            return None
        try:
            first = await asyncio.wait_for(reader.readline(), STEP_SECONDS)
            challenge = first.decode(errors="replace").strip()
            if not challenge:
                return None
            if (match := _CHALLENGE.fullmatch(challenge)) is None:
                # A wake service from before the challenge waits for the token in clear,
                # which is never sent: it must be set up again on the computer.
                raise WakeRefused(
                    "the wake service sends no challenge: run scripts/wake_service_setup.sh "
                    "again on the computer"
                )
            token = self.device.wake_token.get_secret_value()
            proof = wake_proof(token, match.group(1), minutes)
            writer.write(f"{proof} {minutes}\n".encode())
            await writer.drain()
            line = await asyncio.wait_for(reader.readline(), STEP_SECONDS)
        except (OSError, TimeoutError):
            return None
        finally:
            writer.close()
        return line.decode(errors="replace").strip() or None

    async def _send(self) -> None:
        device = self.device
        assert device.mac is not None
        broadcast = device.broadcast or LIMITED_BROADCAST
        try:
            if device.method == "home_assistant":
                if self._ha is None:
                    raise WakeError("Home Assistant is not set up (HA_URL, HA_TOKEN).")
                data = {"mac": device.mac, "broadcast_port": WOL_PORT}
                if device.broadcast:
                    data["broadcast_address"] = broadcast
                await self._ha.call_service("wake_on_lan", "send_magic_packet", data)
            else:
                await self._datagram(broadcast, WOL_PORT, magic_packet(device.mac))
        except WakeError:
            raise
        except Exception as exc:
            raise WakeError(f"The wake packet could not be sent: {type(exc).__name__}.") from exc


class Wakers:
    """The computers that may be woken, by name, by the handoff notes' machine name and by
    the connector that runs on them."""

    def __init__(self, wakers: list[DeviceWaker]) -> None:
        self.all = {w.name: w for w in wakers}
        self.machines = {w.device.machine_name: w for w in wakers}
        self.connectors = {w.device.connector: w for w in wakers if w.device.connector}

    def __bool__(self) -> bool:
        return bool(self.all)


def build_wakers(
    devices: list[WakeDevice],
    *,
    proxy: str | None = None,
    ha: Any = None,
    datagram: Datagram | None = None,
) -> Wakers:
    connect = proxy_connector(proxy) if proxy else direct_connector()
    return Wakers([DeviceWaker(d, connect=connect, datagram=datagram, ha=ha) for d in devices])


# --- Run notes due on a computer -------------------------------------------------------------


def _when(text: str, zone: ZoneInfo) -> datetime | None:
    try:
        return datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=zone)
    except ValueError:
        return None


def waits_since(meta: dict[str, Any], body: str, zone: ZoneInfo) -> datetime | None:
    """Since when a run note waits for its computer to run it; None when it doesn't: not a
    run note, already running or back. A reply queues it again, so the latest one counts."""
    if str(meta.get("status", "")).strip() not in WAITING:
        return None
    run = str(meta.get("run", "")).strip()
    if run == "now":
        start = str(meta.get("date", "")).strip()
    elif _STAMP.fullmatch(run):
        start = run
    else:
        return None
    stamps = [s for s in [start, *_REPLY.findall(body)] if _STAMP.fullmatch(s)]
    times = [t for t in (_when(s, zone) for s in stamps) if t is not None]
    return max(times) if times else None


class HandoffWakes:
    """Wakes a computer for each run note due on it, once per version of the note: as soon
    as the hub's copy of the notes shows it, and each minute for those set for later."""

    def __init__(
        self,
        wakers: Wakers,
        cache: HubCache,
        timezone: str,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self.wakers = wakers
        self.cache = cache
        self.zone = ZoneInfo(timezone)
        self._now = now or (lambda: datetime.now(self.zone))
        self._woken: set[str] = set()
        self._tasks: set[asyncio.Task[None]] = set()

    async def on_changes(self, changes: list[Change], why: str) -> None:
        if any(c.path.startswith(f"{self.cache.handoffs}/") for c in changes):
            self.check()

    def check(self) -> None:
        now = self._now()
        seen: set[str] = set()
        due: dict[str, list[str]] = {}
        for cached in self.cache.folder(self.cache.handoffs):
            key = f"{cached.path}:{hashlib.sha256(cached.text.encode()).hexdigest()}"
            seen.add(key)
            meta, body = cached.note
            waker = self.wakers.machines.get(str(meta.get("for", "")).strip())
            if waker is None or key in self._woken:
                continue
            since = waits_since(meta, body, self.zone)
            if since is None or since > now or now - since > RECENT:
                continue
            self._woken.add(key)
            due.setdefault(waker.name, []).append(cached.id)
        self._woken &= seen
        for name, notes in due.items():
            task = asyncio.create_task(self._wake(self.wakers.all[name], notes))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    async def _wake(self, waker: DeviceWaker, notes: list[str]) -> None:
        listed = ", ".join(notes)
        try:
            outcome = await waker.wake(HANDOFF_MINUTES)
        except WakeError as exc:
            log.warning("Waking %s for %s failed: %s", waker.name, listed, exc)
            return
        except Exception:
            log.exception("Waking %s for %s failed", waker.name, listed)
            return
        if outcome == "silent":
            log.info("%s didn't answer for %s: away, off or asleep on battery", waker.name, listed)
        else:
            log.info("Woke %s for %s (%s)", waker.name, listed, outcome)

    async def run(self, every: float = CHECK_SECONDS) -> None:
        while True:
            try:
                self.check()
            except Exception:
                log.exception("Checking the handoffs due on a computer failed")
            await asyncio.sleep(every)


# --- A connector that runs on a computer -----------------------------------------------------


class WakingClient:
    """An MCP client whose server runs on a computer at home (the private bridge): a call
    that finds it unreachable wakes that computer and is tried once more.

    A tool's call is tried again only when it provably never left (``Unreachable``: no
    connection was made), since a write that reached the server before it failed must not
    run twice; any other failure is said as it is. Listing the tools reads only, so it is
    tried again after any failure to reach the server."""

    def __init__(self, client: Any, waker: DeviceWaker) -> None:
        self._client = client
        self._waker = waker
        self.label = client.label

    async def _woken(self) -> bool:
        try:
            return await self._waker.wake(CONNECTOR_MINUTES) != "silent"
        except WakeError as exc:
            log.warning("Waking %s for %s failed: %s", self._waker.name, self.label, exc)
            return False

    async def _again(
        self, call: Callable[[], Awaitable[Any]], retried: type[Unavailable] = Unreachable
    ) -> Any:
        try:
            return await call()
        except retried:
            if not await self._woken():
                raise
            log.info("Woke %s for %s", self._waker.name, self.label)
            return await call()

    async def list_tools(self) -> list[dict[str, Any]]:
        return await self._again(self._client.list_tools, Unavailable)

    async def call(self, name: str, arguments: dict[str, Any]) -> str:
        return await self._again(lambda: self._client.call(name, arguments))

    async def call_json(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return await self._again(lambda: self._client.call_json(name, arguments))
