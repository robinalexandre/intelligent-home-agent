"""deploy/hostinger.yml, the Compose file Hostinger's "Deploy on Hostinger" link runs with
no install script and no root helper: its containers keep the rules of the server path
(docs/design/one-click-deploy.md, "A Compose-only deploy"), and the warden that stands in
for root (deploy/setup_drop.py, Warden) takes the answers once, keeps the token and
closes setup."""

from __future__ import annotations

import importlib.util
import io
import ipaddress
import json
import os
import re
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
COMPOSE = yaml.safe_load((ROOT / "deploy" / "hostinger.yml").read_text())
SERVICES = COMPOSE["services"]
IMAGE = "ghcr.io/robinalexandre/lineup:1"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


drop = _load("setup_drop_hostinger", ROOT / "deploy" / "setup_drop.py")
web = _load("setup_web_hostinger", ROOT / "scripts" / "setup_web.py")

ADDRESS = "203.0.113.5"
UID = os.getuid()
GID = os.getgid()
GOOD = (
    "LLM_PROVIDER=anthropic\n"
    "LLM_API_KEY=sk-ant-api03-FAKE\n"
    "LLM_MODEL=claude-sonnet-5-5\n"
    f"AGENT_DOMAIN={ADDRESS}\n"
    f"PUBLIC_URL=https://{ADDRESS}\n"
    "HUB_ENABLED=true\n"
)


# --- the Compose file ------------------------------------------------------------------


def test_it_runs_the_published_image_pinned_to_its_major_version():
    images = {name: s.get("image") for name, s in SERVICES.items()}
    assert images["agent"] == images["setup"] == images["warden"] == IMAGE
    assert not any("build" in s for s in SERVICES.values())  # nothing is built there
    # A version tag v1.2.3 publishes :1 too, so the file's tag exists from the first release.
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "images.yml").read_text())
    meta = next(s for s in workflow["jobs"]["image"]["steps"] if s.get("id") == "meta")
    assert "type=semver,pattern={{major}}" in meta["with"]["tags"]


def test_no_container_gets_the_host_but_the_updater_its_socket():
    for name, service in SERVICES.items():
        for volume in service.get("volumes", []):
            if name == "updater" and volume == "/var/run/docker.sock:/var/run/docker.sock":
                continue
            source = volume.split(":")[0]
            assert not source.startswith(("/", ".", "~")), f"{name}: {volume}"  # named only
            assert "docker.sock" not in volume
        assert not service.get("privileged")
        assert service.get("pid") != "host"
    # Only the address finder sees the host's network, to read its own address.
    assert [n for n, s in SERVICES.items() if s.get("network_mode") == "host"] == ["address"]


def test_the_updater_holds_the_socket_with_no_network_and_one_input():
    """The one container that is root on the server (deploy/updater.py): nothing reaches it
    but a file of the warden's; it reaches nothing but the socket."""
    updater = SERVICES["updater"]
    assert updater["network_mode"] == "none" and "ports" not in updater
    assert sorted(updater["volumes"]) == [
        "/var/run/docker.sock:/var/run/docker.sock",
        "update_queue:/updates",
    ]
    assert updater["read_only"] is True and updater["cap_drop"] == ["ALL"]
    assert "cap_add" not in updater and "no-new-privileges:true" in updater["security_opt"]
    assert updater["command"] == ["python", "-I", "/app/deploy/updater.py", "--queue", "/updates"]
    # The queue is the warden's and the updater's only: never the agent's, never the page's.
    sharing = [
        name
        for name, service in SERVICES.items()
        if any("update_queue" in volume for volume in service.get("volumes", []))
    ]
    assert sorted(sharing) == ["updater", "warden"]
    warden = SERVICES["warden"]["command"]
    assert warden[warden.index("--updates") + 1] == "/updates"
    agent = SERVICES["agent"]["environment"]
    assert agent["SELF_UPDATE_REQUESTS"] == agent["SERVICE_SWITCHES_DIR"]
    assert agent["SELF_UPDATE_STATUS"] == "/app/config/update.json"


def test_each_part_runs_as_its_own_user_with_what_it_needs_only():
    assert SERVICES["setup"]["user"] == f"{drop.HOSTINGER_PAGE_UID}:{drop.HOSTINGER_PAGE_UID}"
    assert SERVICES["agent"]["user"] == f"{drop.PAGE_UID}:{drop.PAGE_UID}"
    assert SERVICES["warden"]["user"] == "0:0"
    for name in ("setup", "warden"):
        service = SERVICES[name]
        assert service["read_only"] is True and service["cap_drop"] == ["ALL"]
        assert "no-new-privileges:true" in service["security_opt"]
    assert sorted(SERVICES["warden"]["cap_add"]) == ["CHOWN", "DAC_OVERRIDE", "FOWNER"]
    assert "cap_add" not in SERVICES["setup"]


def test_the_page_never_sees_the_agents_settings_and_reads_roots_folder_only():
    setup = SERVICES["setup"]["volumes"]
    assert "setup_drop:/state" in setup and "setup_status:/status:ro" in setup
    assert not any(v.startswith(("agent_config", "agent_data")) for v in setup)
    assert "agent_config:/app/config:ro" in SERVICES["agent"]["volumes"]
    assert "agent_config:/config" in SERVICES["warden"]["volumes"]
    assert "--compose-only" in SERVICES["setup"]["command"]


def test_the_callers_address_comes_from_caddy_alone():
    caddy_ip = SERVICES["caddy"]["networks"]["default"]["ipv4_address"]
    pool = COMPOSE["networks"]["default"]["ipam"]["config"][0]
    assert ipaddress.ip_address(caddy_ip) in ipaddress.ip_network(pool["subnet"])
    # Outside the range Docker hands out, so no other container can be given it.
    assert ipaddress.ip_address(caddy_ip) not in ipaddress.ip_network(pool["ip_range"])
    command = SERVICES["setup"]["command"]
    assert command[command.index("--trust-proxy") + 1] == caddy_ip
    assert f"--forwarded-allow-ips {caddy_ip}" in " ".join(SERVICES["agent"]["entrypoint"])
    # Only Caddy publishes a port: nothing of the optional services is reached otherwise.
    assert [n for n, s in SERVICES.items() if "ports" in s] == ["caddy"]
    inline = SERVICES["caddy"]["environment"]["CADDYFILE"]
    # The setup page, the agent, and the browser's door.
    assert inline.count("header_up X-Forwarded-For {remote_host}") == 3


def test_setup_stops_for_good_and_the_rest_comes_back():
    assert SERVICES["setup"]["restart"] == "on-failure"
    # The warden stays for the optional services' switches.
    for name in ("agent", "caddy", "warden", "waha", "browser", "browser-gate"):
        assert SERVICES[name]["restart"] == "unless-stopped", name
    assert SERVICES["agent"]["working_dir"] == "/app/config"
    assert SERVICES["agent"]["environment"]["DATA_DIR"] == "/app/data"


def _caddy_rules(text: str) -> list[str]:
    lines = [ln.strip() for ln in text.split("\n") if ln.strip() and not ln.strip().startswith("#")]
    return [re.sub(r"\{\$ACME_CA[^}]*\}", "{$ACME_CA}", ln) for ln in lines]


def test_caddy_has_the_server_paths_rules():
    inline = SERVICES["caddy"]["environment"]["CADDYFILE"].replace("$$", "$")
    server = _caddy_rules((ROOT / "deploy" / "Caddyfile").read_text())
    assert _caddy_rules(inline)[: len(server)] == server
    assert "443:443" in SERVICES["caddy"]["ports"]


def test_the_browsers_page_is_behind_the_agents_door():
    inline = SERVICES["caddy"]["environment"]["CADDYFILE"].replace("$$", "$")
    server = _caddy_rules((ROOT / "deploy" / "Caddyfile").read_text())
    door = _caddy_rules(inline)[len(server) :]
    assert door[0] == "{$AGENT_DOMAIN}:8443 {" and "8443:8443" in SERVICES["caddy"]["ports"]
    # Only the door's own paths reach the agent; everything else goes to the gate, which
    # asks the agent about each request before Chrome's page.
    assert "@door path /browser-door /browser-door/*" in door
    assert "reverse_proxy browser-gate:8080" in door
    gate = (ROOT / "compose" / "browser" / "gate-door.Caddyfile").read_text()
    assert "forward_auth agent:8000" in gate and "uri /browser-door/check" in gate
    assert "reverse_proxy browser:3000" in gate
    assert "/opt/lineup/browser/gate-door.Caddyfile" in SERVICES["browser-gate"]["command"]
    browser = next(s for s in drop.OPTIONAL if s.name == "browser")
    assert browser.agent["BROWSER_PUBLIC_URL"] == "https://{address}:8443"
    assert browser.agent["BROWSER_DOOR"] == "true"


# --- the optional services, at their gates ----------------------------------------------

GATED = {
    "waha": "whatsapp",
    "browser": "browser",
    "browser-proxy": "browser",
    "browser-cdp": "browser",
    "browser-gate": "browser",
}
GATE = COMPOSE["x-gate"]


def test_each_optional_service_waits_at_its_own_gate():
    assert {s.name for s in drop.OPTIONAL} == set(GATED.values())
    gated = {n for n, s in SERVICES.items() if s.get("entrypoint") == GATE}
    assert gated == set(GATED)
    for name, switch in GATED.items():
        volumes = SERVICES[name]["volumes"]
        # Its own gate only, read-only: it can neither turn itself on nor read another's.
        gates = [v for v in volumes if v.split(":")[1] == "/gate"]
        assert gates == [f"gate_{switch}:/gate:ro"], name
        assert SERVICES[name]["restart"] == "unless-stopped", name
        assert "user" not in SERVICES[name] or SERVICES[name]["user"] != "0:0"
    # The warden alone writes the gates.
    for name, service in SERVICES.items():
        for volume in service.get("volumes", []):
            if volume.startswith("gate_") and name != "warden":
                assert volume.endswith(":ro"), f"{name}: {volume}"
    warden = SERVICES["warden"]["volumes"]
    for switch in set(GATED.values()):
        assert f"gate_{switch}:/gates/{switch}" in warden
    assert "agent_switches:/switches" in warden and "lineup_files:/files:ro" in warden


def test_the_gate_runs_the_images_own_command_whole():
    # Each image's own entrypoint and command (docker image inspect), as the gate execs them.
    assert SERVICES["waha"]["command"] == ["/usr/bin/tini", "--", "/entrypoint.sh"]
    assert SERVICES["browser"]["command"][-1].endswith("exec /init")
    assert "exec entrypoint.sh -f /opt/lineup/browser/squid.conf -NYC" in " ".join(
        SERVICES["browser-proxy"]["command"]
    )
    assert SERVICES["browser-cdp"]["command"] == ["/bin/sh", "/opt/lineup/browser/browser-cdp.sh"]
    # Images whose program would be PID 1 without a signal handler get an init.
    for name in ("browser-proxy", "browser-gate"):
        assert SERVICES[name].get("init") is True


def test_the_agent_is_on_the_browsers_network_at_the_one_address_allowed():
    agent = SERVICES["agent"]
    assert agent["networks"]["browser"]["ipv4_address"] == "10.89.42.20"
    squid = (ROOT / "compose" / "browser" / "squid.conf").read_text()
    assert 'acl agent src "/etc/squid/sites/agent-src.txt"' in squid
    sites = (ROOT / "compose" / "browser" / "browser-proxy-sites.sh").read_text()
    assert "PROXY_AGENT_SRC:-10.89.42.20/32" in sites
    assert (
        'ALLOW="${CDP_ALLOW:-10.89.42.20/32}"'
        in (ROOT / "compose" / "browser" / "browser-cdp.sh").read_text()
    )
    assert COMPOSE["networks"]["browser"]["internal"] is True
    assert "agent_switches:/app/switches" in agent["volumes"]
    assert agent["environment"]["SERVICE_SWITCHES_DIR"] == "/app/switches"


def test_the_image_carries_what_the_browser_runs_with():
    dockerfile = (ROOT / "Dockerfile").read_text()
    assert "COPY compose/browser ./compose/browser" in dockerfile
    files = " ".join(SERVICES["files"]["command"])
    assert "cp -R /app/compose/browser /files/browser" in files
    assert SERVICES["files"]["network_mode"] == "none"
    assert SERVICES["warden"]["depends_on"]["files"]["condition"] == (
        "service_completed_successfully"
    )


def _gate_script(gate: Path) -> str:
    return GATE[2].replace("$$", "$").replace("/gate/", f"{gate}/")


def _wait(check, seconds: float = 10) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.2)
    return False


def test_the_gate_idles_runs_with_its_env_and_stops_when_turned_off(tmp_path):
    gate = tmp_path / "gate"
    gate.mkdir()
    (gate / "env").write_text("WAHA_API_KEY=k3y\nCHROME_CLI=--a --b=<-loopback>\nnot a line\n")
    out = tmp_path / "out"
    script = _gate_script(gate)
    process = subprocess.Popen(  # noqa: S603
        [
            "/bin/sh",
            "-c",
            script,
            "gate",
            "/bin/sh",
            "-c",
            f'echo "$WAHA_API_KEY $CHROME_CLI" >{out}; exec sleep 600',
        ]
    )
    try:
        time.sleep(1)
        assert not out.exists() and process.poll() is None  # idles: the command never ran
        (gate / "on").write_text("on\n")
        assert _wait(out.exists)
        assert out.read_text() == "k3y --a --b=<-loopback>\n"
        (gate / "on").unlink()
        # Turned off: the command is stopped, so Docker starts the idle gate again.
        assert _wait(lambda: process.poll() is not None)
    finally:
        process.kill()


def test_an_idle_gate_stops_at_once_when_docker_stops_it(tmp_path):
    gate = tmp_path / "gate"
    gate.mkdir()
    process = subprocess.Popen(["/bin/sh", "-c", _gate_script(gate), "gate", "true"])  # noqa: S603
    try:
        time.sleep(0.5)
        process.send_signal(signal.SIGTERM)
        assert process.wait(timeout=3) == 0
    finally:
        process.kill()


def test_the_image_carries_the_setup_page_and_roots_side():
    dockerfile = (ROOT / "Dockerfile").read_text()
    for path in ("scripts/setup_web.py", "scripts/setup_qr.py", "scripts/setup.py"):
        assert path in dockerfile
    assert "COPY scripts/setup_web ./scripts/setup_web" in dockerfile
    assert "COPY deploy/setup_drop.py ./deploy/" in dockerfile
    commands = {n: s.get("command") for n, s in SERVICES.items()}
    assert "/app/deploy/setup_drop.py" in commands["warden"]
    assert "/app/scripts/setup_web.py" in commands["setup"]


def test_the_site_links_to_this_file():
    build = (ROOT / "site" / "build.py").read_text()
    assert "deploy/hostinger.yml" in build


# --- the warden ------------------------------------------------------------------------


class Agent:
    def __init__(self, up=True):
        self.up = up
        self.minted = 0

    def __call__(self, request, timeout=None):
        url = request if isinstance(request, str) else request.full_url
        if url.endswith("/health"):
            if not self.up:
                raise OSError("down")
            return _Response(b"{}")
        self.minted += 1
        link = f"hub://pair?host={ADDRESS}&code=QDR2SZQ73{self.minted % 10}"
        return _Response(json.dumps({"pair_url": link, "expires_at": "x"}).encode())


class _Response(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class Clock:
    def __init__(self):
        # Real time: root's marker takes the file system's clock.
        self.now = time.time()

    def __call__(self):
        return self.now


@pytest.fixture
def warden(tmp_path, monkeypatch):
    # Only root may give a folder away: the test keeps them its own.
    monkeypatch.setattr(drop.os, "chown", lambda *a, **k: None)
    clock = Clock()
    agent = Agent()
    w = drop.Warden(
        tmp_path / "drop",
        tmp_path / "status",
        tmp_path / "config",
        ADDRESS,
        page_uid=UID,
        page_gid=GID,
        agent_gid=GID,
        opener=agent,
        clock=clock,
        sleep=lambda s: None,
        log=lambda text: None,
    )
    w.prepare()
    w.agent_stub, w.clock_stub = agent, clock
    os.utime(w.drop, None)
    return w


def _mark_now(w):
    os.utime(w.marker, (w.clock_stub.now, w.clock_stub.now))


def test_the_folders_are_each_for_whom_they_are(warden):
    assert stat.S_IMODE(warden.drop.stat().st_mode) == 0o700
    assert stat.S_IMODE(warden.status.stat().st_mode) == 0o750
    assert stat.S_IMODE(warden.config.stat().st_mode) == 0o750


def test_answers_are_taken_once_with_roots_own_token(warden):
    (warden.drop / "apply.env").write_text(GOOD)
    assert warden.tick()
    _mark_now(warden)
    env = (warden.config / ".env").read_text()
    token = drop.read_env_token(warden.config / ".env")
    assert len(token) >= 43 and "sk-ant-api03-FAKE" in env
    info = (warden.config / ".env").stat()
    assert stat.S_IMODE(info.st_mode) == 0o640 and info.st_gid == GID
    assert (warden.status / "apply-status").read_text() == "ready\n"
    assert json.loads((warden.status / "pair.json").read_text())["link"].startswith("hub://pair?")
    assert token not in (warden.status / "pair.json").read_text()
    # A second drop, whoever wrote it, is refused and removed; .env stays as it was.
    (warden.drop / "apply.env").write_text(GOOD.replace("FAKE", "SWAPPED"))
    assert warden.tick()
    assert not (warden.drop / "apply.env").exists()
    assert (warden.config / ".env").read_text() == env


def test_the_page_cannot_hand_root_a_token_or_a_model_this_image_cannot_run(warden):
    for bad in (
        GOOD + "AGENT_API_TOKEN=" + "a" * 43 + "\n",
        GOOD.replace("anthropic", "ollama"),
        GOOD + "COMPOSE_FILE=evil.yml\n",
        GOOD + "ENGINE=subscription\nCLAUDE_CODE_OAUTH_TOKEN=tok$(id)\n",
        GOOD + "ENGINE=api\nCLAUDE_CODE_OAUTH_TOKEN=sk-ant-oat01-x\n",
    ):
        (warden.drop / "apply.env").write_text(bad)
        assert warden.tick()
        assert not (warden.config / ".env").exists()
        assert (warden.status / "apply-status").read_text() == "failed\n"
        assert not warden.marker.exists()


def test_a_link_left_by_the_page_is_never_followed(warden, tmp_path):
    target = tmp_path / "root-file"
    target.write_text("keep")
    (warden.drop / "apply.env").symlink_to(target)
    assert warden.tick()
    assert target.read_text() == "keep" and not (warden.config / ".env").exists()


def test_codes_within_the_window_then_setup_closes_by_itself(warden):
    (warden.drop / "apply.env").write_text(GOOD)
    warden.tick()
    _mark_now(warden)
    (warden.drop / "pair-seen").write_text("")
    warden.tick()
    assert not (warden.status / "pair.json").exists()  # shown: root's copy goes
    (warden.drop / "pair-request").write_text("")
    warden.tick()
    assert (warden.status / "pair.json").exists()
    (warden.drop / "state.json").write_text("{}")
    warden.clock_stub.now += drop.PAIRING_WINDOW + 1
    assert warden.tick() is False
    assert list(warden.drop.iterdir()) == []
    assert not (warden.status / "pair.json").exists()
    assert (warden.status / "closed").exists()
    # Started again (a reboot): nothing to do, ever.
    assert warden.run() == 0


def test_done_closes_setup_and_a_failed_start_is_said(warden):
    warden.agent_stub.up = False
    (warden.drop / "apply.env").write_text(GOOD)
    warden.healthy = lambda tries=1, pause=0: False
    warden.tick()
    assert (warden.status / "apply-status").read_text() == "failed\n"
    (warden.drop / "done").write_text("")
    assert warden.tick() is False
    assert (warden.status / "closed").exists()


def test_the_address_file_is_an_address_and_nothing_else(tmp_path):
    path = tmp_path / "address"
    for good in ("203.0.113.5", "lineup.example.com"):
        path.write_text(good + "\n")
        assert drop.read_address(path) == good
    for bad in ("", "203.0.113", "a b", "$(id)", "evil.com/x"):
        path.write_text(bad)
        with pytest.raises(drop.Refused):
            drop.read_address(path)


# --- the warden's switches of the optional services -------------------------------------


class Waha:
    """WAHA's answer to who the linked account is."""

    def __init__(self, me):
        self.me = me
        self.asked: list[str] = []

    def __call__(self, request, timeout=None):
        self.asked.append(request.full_url)
        assert request.headers["X-api-key"]
        if self.me is None:
            raise OSError("not up")
        return _Response(json.dumps(self.me).encode())


@pytest.fixture
def gates(tmp_path, warden):
    (tmp_path / "files" / "browser").mkdir(parents=True)
    g = drop.Gates(
        tmp_path / "gates",
        tmp_path / "switches",
        warden.config,
        tmp_path / "files",
        ADDRESS,
        agent_uid=UID,
        agent_gid=GID,
        opener=Waha(None),
        clock=warden.clock_stub,
        log=lambda text: None,
    )
    g.prepare()
    warden.gates = g
    return g


def _env(warden) -> dict[str, str]:
    return drop._parse_env((warden.config / ".env").read_text())


def _setup(warden, extra: str = "") -> None:
    (warden.drop / "apply.env").write_text(GOOD + extra)
    assert warden.tick()
    _mark_now(warden)


def test_services_chosen_on_the_page_are_on_when_the_agent_starts(warden, gates):
    _setup(warden, "WANTED_FEATURES=whatsapp,browser,kb\n")
    assert gates.on() == {"whatsapp": True, "browser": True}
    env = _env(warden)
    assert env["WAHA_URL"] == "http://waha:3000" and len(env["WAHA_API_KEY"]) == 64
    assert env["BROWSER_CDP_HOST"] == "browser" and env["BROWSER_DOOR"] == "true"
    assert env["BROWSER_PUBLIC_URL"] == f"https://{ADDRESS}:8443"
    assert env["LLM_API_KEY"] == "sk-ant-api03-FAKE"  # the page's answers stay as they were
    # The service gets the same key, from its own gate, root's alone.
    own = drop._parse_env((gates.gates / "whatsapp" / "env").read_text())
    assert own["WAHA_API_KEY"] == env["WAHA_API_KEY"]
    assert own["WHATSAPP_SWAGGER_PASSWORD"] == own["WAHA_DASHBOARD_PASSWORD"]
    assert stat.S_IMODE((gates.gates / "whatsapp" / "env").stat().st_mode) == 0o600
    assert stat.S_IMODE((gates.gates / "whatsapp").stat().st_mode) == 0o700
    browser = drop._parse_env((gates.gates / "browser" / "env").read_text())
    assert "--proxy-server=http://10.89.42.30:3128" in browser["CHROME_CLI"]
    assert browser["TZ"] == "Etc/UTC" and "--lang=en " in browser["CHROME_CLI"]
    status = json.loads((warden.config / "services.json").read_text())
    assert status == {"on": ["browser", "whatsapp"], "available": ["whatsapp", "browser"]}
    info = (warden.config / "services.json").stat()
    assert stat.S_IMODE(info.st_mode) == 0o640 and info.st_gid == GID


def test_nothing_chosen_nothing_runs(warden, gates):
    _setup(warden)
    assert gates.on() == {"whatsapp": False, "browser": False}
    assert drop.SERVICES_MARK not in (warden.config / ".env").read_text()
    assert json.loads((warden.config / "services.json").read_text())["on"] == []


def test_the_agent_switches_a_service_by_name_and_on_or_off_only(warden, gates):
    _setup(warden, "WANTED_FEATURES=whatsapp\n")
    key = _env(warden)["WAHA_API_KEY"]
    (gates.switches / "whatsapp").write_text("off\n")
    gates.tick()
    assert not gates.on()["whatsapp"] and "WAHA_URL" not in _env(warden)
    assert not (gates.switches / "whatsapp").exists()  # taken once
    (gates.switches / "browser").write_text("on")
    (gates.switches / "whatsapp").write_text("on")
    gates.tick()
    assert gates.on() == {"whatsapp": True, "browser": True}
    assert _env(warden)["WAHA_API_KEY"] == key  # the same key: WAHA's sessions stay linked


def test_the_agent_cannot_ask_for_anything_else(warden, gates, tmp_path):
    _setup(warden)
    before = (warden.config / ".env").read_text()
    target = tmp_path / "elsewhere"
    target.write_text("on")
    for name, write in (
        ("docker", lambda p: p.write_text("on")),
        ("caddy", lambda p: p.write_text("on")),
        ("whatsapp", lambda p: p.write_text("on; rm -rf /")),
        ("whatsapp", lambda p: p.symlink_to(target)),
        ("browser", lambda p: p.mkdir()),
        ("..", None),
        ("WHATSAPP", lambda p: p.write_text("on")),
    ):
        if write is None:
            continue
        write(gates.switches / name)
        gates.tick()
        assert not list(gates.switches.iterdir()), name  # removed, unread or refused
        assert gates.on() == {"whatsapp": False, "browser": False}, name
    assert (warden.config / ".env").read_text() == before
    assert target.read_text() == "on"
    # A file another user left there is refused too.
    stranger = drop.Gates(
        gates.gates,
        gates.switches,
        warden.config,
        gates.files,
        ADDRESS,
        agent_uid=UID + 1,
        log=lambda text: None,
    )
    (gates.switches / "whatsapp").write_text("on")
    stranger.tick()
    assert not gates.on()["whatsapp"]


def test_a_file_being_written_is_left_until_it_is_whole(warden, gates):
    _setup(warden)
    (gates.switches / ".whatsapp.new").write_text("o")
    gates.tick()
    assert (gates.switches / ".whatsapp.new").exists() and not gates.on()["whatsapp"]
    warden.clock_stub.now += 61
    gates.tick()
    assert not (gates.switches / ".whatsapp.new").exists() and not gates.on()["whatsapp"]


def test_the_settings_are_written_only_when_they_change(warden, gates):
    _setup(warden, "WANTED_FEATURES=browser\n")
    written = (warden.config / ".env").stat().st_mtime_ns
    text = (warden.config / ".env").read_text()
    gates.write_settings()
    gates.set({"browser": True}, "again")
    assert (warden.config / ".env").stat().st_mtime_ns == written  # the agent does not restart
    assert (warden.config / ".env").read_text() == text


def test_nothing_is_written_before_setup(warden, gates):
    (gates.switches / "whatsapp").write_text("on")
    gates.tick()
    assert not (warden.config / ".env").exists()


def test_an_image_without_the_browsers_files_does_not_turn_it_on(warden, gates):
    (gates.files / "browser").rmdir()
    _setup(warden, "WANTED_FEATURES=browser\n")
    assert not gates.on()["browser"] and "BROWSER_CDP_HOST" not in _env(warden)
    assert json.loads((warden.config / "services.json").read_text())["available"] == ["whatsapp"]


def test_the_linked_whatsapp_number_becomes_the_chat(warden, gates):
    _setup(warden, "WANTED_FEATURES=whatsapp\nTIMEZONE=Europe/Paris\n")
    gates.opener = Waha({"id": "15550100@c.us", "pushName": "Sam"})
    gates.tick()
    assert _env(warden)["WHATSAPP_CHAT_ID"] == "15550100@c.us"
    assert gates.opener.asked == ["http://waha:3000/api/sessions/default/me"]
    gates.tick()
    assert len(gates.opener.asked) == 1  # known: not asked again


def test_only_a_number_is_taken_from_waha(warden, gates):
    _setup(warden, "WANTED_FEATURES=whatsapp\n")
    for me in ({"id": "123@g.us"}, {"id": "1555\nAGENT_API_TOKEN=x@c.us"}, ["x"], {}):
        gates.opener = Waha(me)
        warden.clock_stub.now += 31
        gates.tick()
        assert "WHATSAPP_CHAT_ID" not in _env(warden), me


def test_a_number_typed_on_the_page_wins(warden, gates):
    _setup(warden, "WANTED_FEATURES=whatsapp\nWHATSAPP_CHAT_ID=15550199@c.us\n")
    gates.opener = Waha({"id": "15550100@c.us"})
    gates.tick()
    assert _env(warden)["WHATSAPP_CHAT_ID"] == "15550199@c.us"
    assert gates.opener.asked == []


def test_the_page_names_services_only_through_its_choices(warden, gates):
    for bad in ("WANTED_FEATURES=Whatsapp\n", "WANTED_FEATURES=whatsapp;id\n", "WAHA_URL=x\n"):
        (warden.drop / "apply.env").write_text(GOOD + bad)
        warden.tick()
        assert not (warden.config / ".env").exists(), bad
        assert gates.on() == {"whatsapp": False, "browser": False}


# --- the page in this deploy -----------------------------------------------------------


def test_the_page_offers_only_what_the_published_image_runs():
    assert web.COMPOSE_ONLY_PROVIDERS == [p for p in web.PROVIDERS if p != "ollama"]
    assert web.wizard.SUBSCRIPTION in web.COMPOSE_ONLY_PROVIDERS
    answers = {"model": {"provider": "ollama", "model": "m"}}
    with pytest.raises(web.BadAnswer):
        web.build_env(answers, address=ADDRESS, providers=web.COMPOSE_ONLY_PROVIDERS)


def test_the_published_image_has_claude_code_in_it():
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "images.yml").read_text())
    agent = next(e for e in workflow["jobs"]["image"]["strategy"]["matrix"]["include"])
    assert (agent["name"], agent["image"], agent["suffix"]) == ("agent", "lineup", "")
    args = dict(line.split("=", 1) for line in agent["build-args"].split())
    assert set(args["EXTRAS"].split(",")) == web.wizard.PUBLISHED_EXTRAS
    assert "subscription" in web.wizard.PUBLISHED_EXTRAS
    pyproject = (ROOT / "pyproject.toml").read_text()
    assert re.search(r'^subscription = \["claude-agent-sdk', pyproject, flags=re.M)


TOKEN = "sk-ant-oat01-" + "Q" * 80
SUBSCRIPTION_ANSWERS = {
    "assistant_name": "Ada",
    "language": "fr",
    "timezone": "Europe/Paris",
    "model": {"provider": "claude-subscription", "subscription_token": TOKEN, "model": ""},
    "home": {"city": ""},
    "app": {},
    "telegram": {},
}


def test_the_subscription_needs_its_token_on_this_path_too():
    for model in (
        {"provider": "claude-subscription", "model": ""},
        {"provider": "claude-subscription", "subscription_token": "tok\nENGINE=api"},
        {"provider": "claude-subscription", "subscription_token": "tok$(id)"},
    ):
        with pytest.raises(web.BadAnswer) as error:
            web.build_env(
                {**SUBSCRIPTION_ANSWERS, "model": model},
                address=ADDRESS,
                providers=web.COMPOSE_ONLY_PROVIDERS,
            )
        assert error.value.field == "subscription_token"


def test_the_subscription_goes_from_the_page_to_the_agent_through_the_warden(warden, capsys):
    logged: list[str] = []
    warden.log = logged.append
    page = web.Setup(
        warden.drop,
        address=ADDRESS,
        status=warden.status,
        providers=web.COMPOSE_ONLY_PROVIDERS,
        clock=warden.clock_stub,
    )
    page.open()
    assert page.defaults()["providers"] == web.COMPOSE_ONLY_PROVIDERS
    status, _ = page.apply(SUBSCRIPTION_ANSWERS)
    assert status == 200
    dropped = warden.drop / "apply.env"
    assert stat.S_IMODE(dropped.stat().st_mode) == 0o600
    assert "AGENT_API_TOKEN" not in dropped.read_text()  # root makes it

    assert warden.tick()
    _mark_now(warden)
    assert not dropped.exists()
    env = dict(
        line.split("=", 1)
        for line in (warden.config / ".env").read_text().splitlines()
        if "=" in line and not line.startswith("#")
    )
    assert env["ENGINE"] == "subscription" and env["CLAUDE_CODE_OAUTH_TOKEN"] == TOKEN
    assert env["LLM_PROVIDER"] == "anthropic" and "LLM_API_KEY" not in env
    # No other container but the knowledge base, which this file runs anyway.
    assert env["COMPOSE_FILE"] == (
        "docker-compose.yml:compose/prebuilt.yml:compose/deploy.yml:compose/kb.yml"
    )
    info = (warden.config / ".env").stat()
    assert stat.S_IMODE(info.st_mode) == 0o640 and info.st_gid == GID  # root's, the agent reads
    assert (warden.status / "apply-status").read_text() == "ready\n"

    # Never written anywhere else, never logged, never shown to the page.
    for path in [*warden.status.iterdir(), *warden.drop.iterdir()]:
        assert TOKEN not in path.read_text(errors="replace"), path.name
    assert not any(TOKEN in line for line in logged)
    assert TOKEN not in capsys.readouterr().out


def test_the_chatgpt_plan_goes_through_the_warden_without_a_model_or_a_secret(warden):
    page = web.Setup(
        warden.drop,
        address=ADDRESS,
        status=warden.status,
        providers=web.COMPOSE_ONLY_PROVIDERS,
        clock=warden.clock_stub,
    )
    page.open()
    answers = {**SUBSCRIPTION_ANSWERS, "model": {"provider": "chatgpt-subscription"}}
    assert page.apply(answers)[0] == 200
    assert warden.tick()
    env = dict(
        line.split("=", 1)
        for line in (warden.config / ".env").read_text().splitlines()
        if "=" in line and not line.startswith("#")
    )
    assert (env["ENGINE"], env["LLM_PROVIDER"]) == ("chatgpt-subscription", "openai")
    assert "LLM_MODEL" not in env and "EXTRAS" not in env


def test_a_restart_after_an_unused_hour_gives_a_new_code_never_after_answers(tmp_path):
    clock = Clock()
    setup = web.Setup(tmp_path / "state", address=ADDRESS, clock=clock)
    first = setup.open()
    clock.now += web.WINDOW + 1
    assert setup.closed() == "expired"
    again = web.Setup(tmp_path / "state", address=ADDRESS, clock=clock)
    assert again.reopen_if_unused()
    second = again.open()
    assert second and second != first and again.closed() is None
    # Once answers were taken, a restart opens nothing.
    again.state["applied_at"] = clock.now
    again._save()
    clock.now += web.WINDOW + 1
    third = web.Setup(tmp_path / "state", address=ADDRESS, clock=clock)
    assert not third.reopen_if_unused()
    assert third.open() is None


def test_the_code_goes_to_the_containers_log_only(tmp_path, capsys):
    address = tmp_path / "address"
    address.write_text(ADDRESS + "\n")
    status = tmp_path / "status"
    status.mkdir()
    (status / "closed").write_text("setup is done\n")
    args = ["--state", str(tmp_path / "state"), "--address-file", str(address)]
    assert web.main([*args, "--status", str(status), "--compose-only"]) == 0
    assert "setup is done" in capsys.readouterr().out  # closed by the warden: nothing served
