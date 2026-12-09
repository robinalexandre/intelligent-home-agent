"""Waking the user's computers at home (device_wake.py, tools/wake.py,
scripts/wake_service.py). No real socket: the home network is a fake."""

import asyncio
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
from pydantic import ValidationError

from lineup_agent import feature_settings
from lineup_agent.config import Settings, WakeDevice
from lineup_agent.device_wake import (
    HANDOFF_MINUTES,
    DeviceWaker,
    HandoffWakes,
    WakeError,
    WakeRefused,
    Wakers,
    WakingClient,
    magic_packet,
    proxy_connector,
    waits_since,
    wake_proof,
)
from lineup_agent.hub_cache import CachedFile, Change
from lineup_agent.main import with_waiting
from lineup_agent.tools import ToolContext, ToolError, ToolRegistry, build_proposal_tools
from lineup_agent.tools.mcp_client import MCPClient, NoAuth, Unavailable, Unreachable
from lineup_agent.tools.wake import build_wake_tools

ROOT = Path(__file__).resolve().parents[1]
ZONE = ZoneInfo("Europe/Paris")
TOKEN = "s3cret-token"
MAC = "00:00:5e:00:53:01"
HOST = "192.168.1.50"


def device(**fields) -> WakeDevice:
    return WakeDevice(**{"name": "desktop", "method": "wol", "mac": MAC, **fields})


class Writer:
    """The wake service's side of one connection: it sent a nonce, checks the proof."""

    def __init__(self, home: "Home", nonce: str = "") -> None:
        self.home = home
        self.nonce = nonce

    def write(self, data: bytes) -> None:
        line = data.decode().strip()
        self.home.wire.append(line)
        proof, _, minutes = line.partition(" ")
        good = proof == wake_proof(self.home.token, self.nonce, int(minutes))
        if good:
            self.home.asked.append(minutes)
        self.home.answer.feed_data(f"awake {minutes}\n".encode() if good else b"denied\n")
        self.home.answer.feed_eof()

    async def drain(self) -> None:
        return None

    def close(self) -> None:
        return None


class Home:
    """The home network as the agent sees it: one computer on 192.168.1.50, its SSH port
    and its wake service, asleep until a packet or a knock wakes it."""

    def __init__(
        self, asleep: bool = False, wakes: bool = True, service: bool = True, token: str = TOKEN
    ) -> None:
        self.asleep = asleep
        self.wakes = wakes
        self.service = service
        self.token = token
        self.knocks = 0
        self.packets: list[tuple[str, int, bytes]] = []
        # The minutes of each wake the service accepted, and every line the agent sent.
        self.asked: list[str] = []
        self.wire: list[str] = []
        self.nonces: list[str] = []
        self.answer = asyncio.StreamReader()

    async def send(self, address: str, port: int, data: bytes) -> None:
        self.packets.append((address, port, data))
        if self.wakes:
            self.asleep = False

    async def connect(self, host: str, port: int):
        assert host == HOST
        if port == 22:
            self.knocks += 1
            if self.asleep and self.wakes and self.knocks > 1:
                self.asleep = False
            if self.asleep:
                raise TimeoutError
            return asyncio.StreamReader(), Writer(self)
        if self.asleep or not self.service:
            raise OSError("refused")
        nonce = secrets.token_hex(32)
        self.nonces.append(nonce)
        self.answer = asyncio.StreamReader()
        self.answer.feed_data(f"challenge {nonce}\n".encode())
        return self.answer, Writer(self, nonce)


def waker(home: Home, dev: WakeDevice | None = None, **kwargs) -> DeviceWaker:
    return DeviceWaker(
        dev or device(host=HOST),
        connect=home.connect,
        datagram=home.send,
        pause_seconds=0,
        **kwargs,
    )


# --- The settings ------------------------------------------------------------------------


def test_a_magic_packet_is_six_ff_then_the_address_sixteen_times():
    packet = magic_packet(MAC)
    assert packet[:6] == b"\xff" * 6 and packet[6:] == bytes.fromhex("00005e005301") * 16
    assert magic_packet("00-00-5E-00-53-01") == packet


@pytest.mark.parametrize(
    "fields",
    [
        {"mac": None},
        {"mac": "not a mac"},
        {"method": "sleep_proxy", "mac": None},
        {"host": "203.0.113.7"},
        {"host": "169.254.169.254"},
        {"host": "127.0.0.1"},
        {"host": "desktop.local"},
        {"broadcast": "203.0.113.255"},
        {"broadcast": "broadcast"},
        {"wake_port": 8932, "host": HOST},
        {"name": "Desktop PC"},
    ],
)
def test_a_device_that_could_reach_outside_the_home_is_refused(fields):
    with pytest.raises(ValidationError):
        device(**fields)


def test_two_devices_never_share_a_name_or_a_machine(monkeypatch):
    monkeypatch.setenv(
        "WAKE_DEVICES",
        '[{"name":"a","machine":"desk","mac":"00:00:5e:00:53:01"},'
        '{"name":"desk","mac":"00:00:5e:00:53:02"}]',
    )
    with pytest.raises(ValidationError, match="machine name"):
        Settings(_env_file=None)


async def test_the_apps_sheet_takes_a_computer_and_never_a_public_address(monkeypatch):
    monkeypatch.setenv("AGENT_API_TOKEN", "secret-token")
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    settings = Settings(_env_file=None)
    config = feature_settings.config_of("wake")
    entry = {"name": "desktop", "method": "wol", "mac": MAC, "host": HOST, "port": "22"}
    changes = await feature_settings.check(config, settings, {"WAKE_DEVICES": [entry]}, [])
    made, refused = feature_settings.validated(settings, changes)
    assert refused is None and made.wake_devices[0].host == HOST

    public = {**entry, "host": "203.0.113.7"}
    changes = await feature_settings.check(config, settings, {"WAKE_DEVICES": [public]}, [])
    assert feature_settings.validated(settings, changes)[1] == "WAKE_DEVICES"
    with pytest.raises(feature_settings.SettingError):
        metadata = {**entry, "host": "169.254.169.254"}
        await feature_settings.check(config, settings, {"WAKE_DEVICES": [metadata]}, [])


def test_a_device_reads_from_the_settings(monkeypatch):
    monkeypatch.setenv("AGENT_API_TOKEN", "secret-token")
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.setenv(
        "WAKE_DEVICES",
        '[{"name":"desktop","method":"sleep_proxy","host":"192.168.1.50",'
        '"wake_port":8932,"wake_token":"x","connector":"bridge"}]',
    )
    [found] = Settings(_env_file=None).wake_devices
    assert found.machine_name == "desktop" and found.port == 22 and found.connector == "bridge"


# --- Waking ------------------------------------------------------------------------------


async def test_an_awake_computer_with_the_service_is_asked_at_once():
    home = Home()
    dev = device(host=HOST, wake_port=8932, wake_token=TOKEN)
    assert await waker(home, dev).wake(20) == "awake"
    assert home.asked == ["20"] and home.packets == []
    # The token never travels: only a proof bound to that connection's nonce.
    assert TOKEN not in " ".join(home.wire)
    assert home.wire == [f"{wake_proof(TOKEN, home.nonces[0], 20)} 20"]


async def test_an_asleep_computer_gets_the_packet_then_is_asked():
    home = Home(asleep=True)
    dev = device(host=HOST, wake_port=8932, wake_token=TOKEN, broadcast="192.168.1.255")
    assert await waker(home, dev).wake() == "awake"
    assert home.packets == [("192.168.1.255", 9, magic_packet(MAC))]
    assert home.asked == ["15"]


async def test_a_recorded_answer_is_worth_nothing_on_the_next_connection():
    home = Home()
    dev = device(host=HOST, wake_port=8932, wake_token=TOKEN)
    await waker(home, dev).wake(20)
    recorded = home.wire[0]
    _, writer = await home.connect(HOST, 8932)
    writer.write(f"{recorded}\n".encode())
    assert await home.answer.readline() == b"challenge " + home.nonces[1].encode() + b"\n"
    assert await home.answer.readline() == b"denied\n"
    assert home.asked == ["20"]


async def test_a_wake_service_without_a_challenge_must_be_set_up_again():
    class OldHome(Home):
        async def connect(self, host, port):
            reader = asyncio.StreamReader()
            reader.feed_data(b"denied\n")
            return reader, Writer(self)

    dev = device(host=HOST, wake_port=8932, wake_token=TOKEN)
    home = OldHome()
    with pytest.raises(WakeRefused, match="wake_service_setup"):
        await waker(home, dev).wake()
    assert home.wire == []


async def test_without_the_service_the_port_answering_says_it_woke():
    home = Home(asleep=True, service=False)
    assert await waker(home).wake() == "awake"
    assert home.packets[0][0] == "255.255.255.255" and home.knocks == 2


async def test_without_an_address_the_packet_goes_once_and_nothing_tells():
    home = Home(asleep=True)
    assert await waker(home, device()).wake() == "sent"
    assert len(home.packets) == 1


async def test_a_mac_behind_a_sleep_proxy_is_knocked_awake():
    home = Home(asleep=True)
    dev = WakeDevice(name="mac", method="sleep_proxy", host=HOST, wake_port=8932, wake_token=TOKEN)
    assert await waker(home, dev).wake(30) == "awake"
    assert home.packets == [] and home.knocks == 2 and home.asked == ["30"]


async def test_minutes_are_kept_within_bounds():
    home = Home()
    dev = device(host=HOST, wake_port=8932, wake_token=TOKEN)
    await waker(home, dev).wake(10_000)
    await waker(home, dev).wake(0)
    assert home.asked == ["240", "1"]


async def test_a_wrong_token_is_an_error_not_a_sleeping_computer():
    home = Home()
    dev = device(host=HOST, wake_port=8932, wake_token="nope")
    with pytest.raises(WakeRefused, match="denied"):
        await waker(home, dev).wake()


async def test_a_computer_that_never_answers_gives_up_at_the_deadline():
    ticks = iter(range(0, 1000, 5))
    home = Home(asleep=True, wakes=False)
    found = await waker(home, wake_seconds=10, clock=lambda: next(ticks)).wake()
    assert found == "silent" and len(home.packets) == 1


async def test_home_assistant_sends_the_packet_for_a_server_elsewhere():
    class Ha:
        calls: list = []

        async def call_service(self, domain, service, data):
            self.calls.append((domain, service, data))

    ha = Ha()
    dev = device(method="home_assistant", broadcast="192.168.1.255")
    found = await DeviceWaker(dev, connect=Home().connect, ha=ha).wake()
    assert found == "sent"
    assert ha.calls == [
        (
            "wake_on_lan",
            "send_magic_packet",
            {"mac": MAC, "broadcast_port": 9, "broadcast_address": "192.168.1.255"},
        )
    ]
    with pytest.raises(WakeError, match="Home Assistant"):
        await DeviceWaker(dev, connect=Home().connect).wake()


async def test_a_packet_that_cannot_leave_is_an_error():
    async def unreachable(address, port, data):
        raise OSError("network is unreachable")

    with pytest.raises(WakeError, match="could not be sent"):
        await DeviceWaker(device(), connect=Home().connect, datagram=unreachable).wake()


async def test_the_proxy_connector_never_opens_an_address_off_the_home_network(monkeypatch):
    opened = []

    async def tunnel(loop, proxy, host, port):
        opened.append(host)
        raise OSError("stop here")

    monkeypatch.setattr("lineup_agent.device_wake.open_tunnel", tunnel)
    connect = proxy_connector("http://proxy.example:3128")
    for address in ("169.254.169.254", "203.0.113.7", "127.0.0.1"):
        with pytest.raises(OSError, match="home network"):
            await connect(address, 22)
    with pytest.raises(OSError, match="stop here"):
        await connect(HOST, 22)
    assert opened == [HOST]


# --- Run notes due on a computer ---------------------------------------------------------


NOW = datetime(2026, 12, 1, 9, 0, tzinfo=ZONE)


@pytest.mark.parametrize(
    ("fields", "since"),
    [
        ({"run": "now", "date": "2026-12-01 08:55"}, "2026-12-01 08:55"),
        ({"run": "now", "date": "2026-12-01 08:55", "status": "queued"}, "08:55"),
        ({"run": "2026-12-01 22:00", "date": "2026-11-30 10:00"}, "22:00"),
        ({"date": "2026-12-01 08:55"}, None),
        ({"run": "startup", "date": "2026-12-01 08:55"}, None),
        ({"run": "now", "date": "2026-12-01 08:55", "status": "running"}, None),
        ({"run": "now", "date": "2026-12-01 08:55", "status": "done"}, None),
    ],
)
def test_which_notes_wait_for_their_computer(fields, since):
    found = waits_since(fields, "## Goal\n\nDo it.\n", ZONE)
    if since is None:
        assert found is None
    else:
        assert found is not None and found.strftime("%Y-%m-%d %H:%M").endswith(since)


def test_a_reply_queues_the_note_again_from_its_own_time():
    meta = {"run": "now", "date": "2026-11-20 10:00", "status": "queued"}
    body = "## Goal\n\nx\n\n## Replies\n\n- 2026-12-01 08:58 · iphone: go on\n"
    assert waits_since(meta, body, ZONE) == datetime(2026, 12, 1, 8, 58, tzinfo=ZONE)


class FakeWaker:
    def __init__(self, name: str = "desktop", outcome: str = "awake", **fields) -> None:
        self.name = name
        self.device = device(name=name, **fields)
        self.outcome = outcome
        self.minutes: list[int] = []

    async def wake(self, minutes):
        self.minutes.append(minutes)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


class FakeCache:
    handoffs = "handoffs"

    def __init__(self) -> None:
        self.files: dict[str, str] = {}

    def folder(self, folder, recursive=False):
        assert folder == "handoffs"
        return [CachedFile(p, None, t) for p, t in sorted(self.files.items())]


def text(**fields: str) -> str:
    head = "\n".join(f"{k}: {v}" for k, v in fields.items())
    return f"---\n{head}\n---\n\n## Goal\n\nDo it.\n"


async def settle():
    for _ in range(3):
        await asyncio.sleep(0)


async def test_a_run_note_for_a_computer_wakes_it_once_per_version():
    cache, desk = FakeCache(), FakeWaker()
    wakes = HandoffWakes(Wakers([desk]), cache, "Europe/Paris", now=lambda: NOW)
    path = "handoffs/2026-12-01-review.md"
    cache.files[path] = text(
        title="Review", run="now", date="2026-12-01 08:59", **{"for": "desktop"}
    )

    await wakes.on_changes([Change(path, None, None)], "write")
    await settle()
    wakes.check()
    await settle()
    assert desk.minutes == [HANDOFF_MINUTES]

    cache.files[path] = text(
        title="Review", run="now", date="2026-12-01 08:59", status="queued", **{"for": "desktop"}
    )
    wakes.check()
    await settle()
    assert desk.minutes == [HANDOFF_MINUTES, HANDOFF_MINUTES]


async def test_each_note_wakes_only_its_own_computer():
    cache = FakeCache()
    desk, laptop = FakeWaker(), FakeWaker("laptop", machine="work-laptop")
    wakes = HandoffWakes(Wakers([desk, laptop]), cache, "Europe/Paris", now=lambda: NOW)
    cache.files = {
        "handoffs/a.md": text(run="now", date="2026-12-01 08:59", **{"for": "work-laptop"}),
        "handoffs/b.md": text(run="now", date="2026-12-01 08:58", **{"for": "work-laptop"}),
    }
    wakes.check()
    await settle()
    assert laptop.minutes == [HANDOFF_MINUTES] and desk.minutes == []


async def test_other_notes_never_wake_anything():
    cache, desk = FakeCache(), FakeWaker()
    wakes = HandoffWakes(Wakers([desk]), cache, "Europe/Paris", now=lambda: NOW)
    cache.files = {
        "handoffs/a.md": text(run="now", date="2026-12-01 08:59", **{"for": "another"}),
        "handoffs/b.md": text(run="now", date="2026-11-28 08:59", **{"for": "desktop"}),
        "handoffs/c.md": text(
            run="2026-12-01 22:00", date="2026-12-01 08:00", **{"for": "desktop"}
        ),
        "handoffs/d.md": text(date="2026-12-01 08:59", **{"for": "desktop"}),
    }
    await wakes.on_changes([Change("reminders/x.md", None, None)], "webhook")
    wakes.check()
    await settle()
    assert desk.minutes == []


async def test_a_run_set_for_later_wakes_it_when_its_time_comes():
    cache, desk = FakeCache(), FakeWaker()
    clock = {"now": NOW}
    wakes = HandoffWakes(Wakers([desk]), cache, "Europe/Paris", now=lambda: clock["now"])
    cache.files["handoffs/c.md"] = text(
        run="2026-12-01 22:00", date="2026-12-01 08:00", **{"for": "desktop"}
    )
    wakes.check()
    clock["now"] = datetime(2026, 12, 1, 22, 0, 30, tzinfo=ZONE)
    wakes.check()
    await settle()
    assert desk.minutes == [HANDOFF_MINUTES]


async def test_a_failed_wake_is_logged_and_never_stops_the_watch(caplog):
    cache, desk = FakeCache(), FakeWaker(outcome=WakeRefused("denied"))
    wakes = HandoffWakes(Wakers([desk]), cache, "Europe/Paris", now=lambda: NOW)
    cache.files["handoffs/a.md"] = text(run="now", date="2026-12-01 08:59", **{"for": "desktop"})
    wakes.check()
    await settle()
    assert "denied" in caplog.text


# --- A connector on a computer at home ---------------------------------------------------


class Bridge:
    label = "my computer's browser"

    def __init__(self, down: int, failure: type[Unavailable] = Unreachable) -> None:
        self.down = down
        self.failure = failure
        self.calls = 0

    async def call(self, name, arguments):
        self.calls += 1
        if self.calls <= self.down:
            raise self.failure("my computer's browser unavailable: ConnectError")
        return "page"

    async def list_tools(self):
        return await self.call("list", {})


async def test_an_unreachable_bridge_wakes_its_computer_and_tries_once_more():
    desk = FakeWaker(connector="bridge")
    client = WakingClient(Bridge(down=1), desk)
    assert await client.call("browser_navigate", {"url": "https://shop.example"}) == "page"
    assert desk.minutes == [15]


async def test_a_call_that_may_have_reached_the_server_is_never_sent_twice():
    """A read timeout or a 5xx: the write may have run there, so it is not repeated."""
    desk = FakeWaker(connector="bridge")
    bridge = Bridge(down=1, failure=Unavailable)
    client = WakingClient(bridge, desk)
    with pytest.raises(Unavailable):
        await client.call("browser_click", {"ref": "e1"})
    assert bridge.calls == 1 and desk.minutes == []

    # Listing the tools only reads: tried again after the wake.
    bridge = Bridge(down=1, failure=Unavailable)
    assert await WakingClient(bridge, desk).list_tools() == "page"
    assert bridge.calls == 2 and desk.minutes == [15]


@pytest.mark.parametrize(
    ("raised", "unreachable"),
    [
        (httpx.ConnectError("refused"), True),
        (httpx.ConnectTimeout("slow"), True),
        (httpx.ProxyError("proxy said no"), True),
        (httpx.ReadTimeout("no answer"), False),
        (httpx.RemoteProtocolError("cut"), False),
    ],
)
async def test_only_a_request_that_never_left_is_unreachable(raised, unreachable):
    def fail(request):
        raise raised

    async with httpx.AsyncClient(transport=httpx.MockTransport(fail)) as http:
        client = MCPClient(http, NoAuth(), "http://192.168.1.50:8931/mcp", "bridge")
        with pytest.raises(Unavailable) as error:
            await client.call("browser_click", {})
    assert isinstance(error.value, Unreachable) is unreachable


async def test_a_bridge_still_down_after_the_wake_says_so():
    desk = FakeWaker(connector="bridge", outcome="silent")
    client = WakingClient(Bridge(down=5), desk)
    with pytest.raises(Unavailable):
        await client.list_tools()
    assert desk.minutes == [15]


# --- The tool ----------------------------------------------------------------------------


def registry(*wakers) -> ToolRegistry:
    tools = ToolRegistry(build_wake_tools(Wakers(list(wakers)), "fr"))
    tools.extend(build_proposal_tools(tools))
    return tools


def test_no_computer_no_tool():
    assert build_wake_tools(Wakers([])) == []


async def test_the_tool_wakes_a_listed_computer_and_says_what_happened(ctx):
    desk = FakeWaker(host=HOST, wake_port=8932, wake_token=TOKEN)
    tools = registry(desk)
    said = await tools.run("wake_device", {"device": "desktop", "minutes": 30}, ctx)
    assert "awake for 30 minutes" in said and desk.minutes == [30]

    away = registry(FakeWaker(outcome="silent"))
    with pytest.raises(ToolError, match="away from home"):
        await away.get("wake_device").handler({"device": "desktop"}, ctx)


async def test_the_model_names_a_computer_never_an_address(ctx):
    tools = registry(FakeWaker())
    schema = tools.get("wake_device").input_schema
    assert schema["properties"]["device"]["enum"] == ["desktop"]
    assert set(schema["properties"]) == {"device", "minutes"}
    with pytest.raises(ToolError, match="No computer"):
        await tools.run("wake_device", {"device": "192.168.1.60"}, ctx)


async def test_after_a_read_waking_waits_for_the_users_go(ctx):
    desk = FakeWaker()
    tools = registry(desk)
    after_mail = ToolContext(conversation=ctx.conversation, tainted=True)
    parked = await tools.run("wake_device", {"device": "desktop", "minutes": 20}, after_mail)
    assert parked["status"] == "waiting_for_the_user" and desk.minutes == []
    assert after_mail.actions[0]["summary"] == ("Réveiller desktop et le garder éveillé 20 min")

    with_waiting("", after_mail.actions, ctx.conversation)
    ctx.conversation.turn += 1
    await tools.run("run_proposals", {}, ToolContext(conversation=ctx.conversation))
    assert desk.minutes == [20]


# --- The computer's side -----------------------------------------------------------------


def run_service(home: Path, answer) -> tuple[str, str]:
    """scripts/wake_service.py as the system runs it, the connection on stdin and stdout:
    its challenge, then ``answer(nonce)`` sent back; what it said first, then after."""
    bin_dir = home / "bin"
    bin_dir.mkdir(exist_ok=True)
    fake = bin_dir / "caffeinate"
    fake.write_text(f'#!/bin/sh\necho "$@" >> "{home}/caffeinated"\n')
    fake.chmod(0o755)
    env = {**os.environ, "HOME": str(home), "PATH": f"{bin_dir}:{os.environ['PATH']}"}
    env.pop("WAKE_LOG", None)
    service = subprocess.Popen(  # noqa: S603 - the repository's own script
        [sys.executable, str(ROOT / "scripts" / "wake_service.py")],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        env=env,
    )
    assert service.stdin is not None and service.stdout is not None
    challenge = service.stdout.readline()
    nonce = challenge.removeprefix("challenge ").strip()
    rest, _ = service.communicate(answer(nonce), timeout=10)
    return challenge, rest


@pytest.fixture
def computer(tmp_path):
    config = tmp_path / ".config" / "intelligent-home-agent"
    config.mkdir(parents=True)
    (config / "wake-token").write_text(TOKEN + "\n")
    (config / "wake-then").write_text(f'echo synced >> "{tmp_path}/synced"\n')
    return tmp_path


def wait_for(path: Path) -> str:
    for _ in range(100):
        if path.exists() and path.read_text():
            return path.read_text()
        time.sleep(0.05)
    raise AssertionError(f"{path} never came")


needs_posix = pytest.mark.skipif(
    shutil.which("bash") is None or os.name != "posix", reason="a POSIX shell for the fakes"
)


def answered(minutes: int, token: str = TOKEN, end: str = "\n"):
    return lambda nonce: f"{wake_proof(token, nonce, minutes)} {minutes}{end}"


@needs_posix
def test_the_service_keeps_the_computer_awake_and_runs_its_command(computer):
    challenge, rest = run_service(computer, answered(20, end="\r\n"))
    assert re.fullmatch(r"challenge [0-9a-f]{64}\n", challenge)
    assert rest == "awake 20\n"
    assert wait_for(computer / "caffeinated").split() == ["-ims", "-t", "1200"]
    assert wait_for(computer / "synced").split() == ["synced"]


@needs_posix
@pytest.mark.parametrize(
    "answer",
    [
        answered(20, token="nope"),
        lambda nonce: f"{TOKEN} 20\n",
        lambda nonce: f"{wake_proof(TOKEN, nonce, 20)} 30\n",
        lambda nonce: f"{wake_proof(TOKEN, '0' * 64, 20)} 20\n",
        lambda nonce: "\n",
        lambda nonce: "",
    ],
)
def test_the_service_refuses_anything_but_the_proof_of_its_own_nonce(computer, answer):
    _, rest = run_service(computer, answer)
    assert rest == "denied\n"
    assert not (computer / "caffeinated").exists()
    log = computer / ".config" / "intelligent-home-agent" / "wake.log"
    assert "wrong proof" in log.read_text()


@needs_posix
def test_the_service_keeps_minutes_within_bounds(computer):
    assert run_service(computer, answered(9999))[1] == "awake 240\n"
    assert run_service(computer, answered(0))[1] == "awake 1\n"


@needs_posix
def test_each_connection_gets_a_fresh_nonce(computer):
    first, _ = run_service(computer, answered(5))
    second, _ = run_service(computer, answered(5))
    assert first != second
