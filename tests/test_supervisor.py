"""Root's supervisor of the parts added from the app (deploy/supervisor.py, docs/install.md):
its closed lists, the signature every request carries, what it refuses, the work it does
through the stack's own command and how it puts everything back when the agent does not
answer after. The stack is a fake that answers as Compose would."""

from __future__ import annotations

import fcntl
import http.client
import importlib.util
import json
import os
import re
import socket
import sys
import tempfile
import threading
import tomllib
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


sup = _load("supervisor_root", ROOT / "deploy" / "supervisor.py")
KEY = b"0" * 64
ENV = (
    "LLM_PROVIDER=anthropic\n"
    "\n"
    "# The server's own (deploy/install.sh)\n"
    "AGENT_API_TOKEN=token-of-the-agent\n"
    "COMPOSE_PATH_SEPARATOR=:\n"
    "COMPOSE_FILE=docker-compose.yml:compose/prebuilt.yml:compose/deploy.yml\n"
    "EXTRAS=documents,subscription\n"
)


class Clock:
    def __init__(self) -> None:
        self.now = 1_800_000_000.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


class Stack:
    """deploy/lineup stack as Compose answers it. ``healthy(env)``: whether the agent answers
    with that .env; ``modules``: what the agent's image has."""

    def __init__(
        self,
        folder: Path,
        *,
        pull: bool = True,
        build: bool = True,
        up: bool = True,
        healthy=lambda env: True,
        modules: tuple[str, ...] = ("faster_whisper", "av", "pyicloud", "pytr"),
    ) -> None:
        self.folder = folder
        self.pull_ok, self.build_ok, self.up_ok = pull, build, up
        self.healthy = healthy
        self.modules = set(modules)
        self.commands: list[list[str]] = []

    def env(self) -> str:
        return (self.folder / ".env").read_text()

    def __call__(self, command: list[str]):
        import subprocess

        self.commands.append(command)
        assert command[:2] == ["deploy/lineup", "stack"], command
        args = command[2:]
        code, out = 0, ""
        if args[0] == "pull":
            code = 0 if self.pull_ok else 1
        elif args[0] == "build":
            code = 0 if self.build_ok else 1
        elif args[0] == "up":
            code = 0 if self.up_ok else 1
        elif args[0] == "exec":
            if args[-1] == sup.HEALTH:
                code = 0 if self.healthy(self.env()) else 1
            else:
                module = args[-1].removeprefix("import ")
                code = 0 if module in self.modules else 1
        elif args[0] == "ps":
            files = sup.env_values(self.env()).get("COMPOSE_FILE", "")
            out = "agent\ncaddy\n"
            out += "".join(
                f"{s}\n" for b in sup.BRICKS.values() if b.file in files for s in b.services
            )
        return subprocess.CompletedProcess(command, code, out, "")

    def calls(self) -> list[list[str]]:
        return [c[2:] for c in self.commands]


def make(tmp_path: Path, stack_kw=None, **kw):
    folder = tmp_path / "lineup"
    folder.mkdir(parents=True)
    (folder / ".env").write_text(kw.pop("env", ENV))
    state = tmp_path / "supervisor"
    state.mkdir()
    clock = Clock()
    stack = Stack(folder, **(stack_kw or {}))
    supervisor = sup.Supervisor(
        folder,
        state,
        run=stack,
        clock=clock,
        sleep=clock.sleep,
        minutes=1,
        lock=tmp_path / "stack.lock",
        background=False,
        **kw,
    )
    return supervisor, stack


def change(supervisor, kind: str, name: str, on: bool = True) -> dict:
    return supervisor.change({"kind": kind, "name": name, "on": on})


# --- The closed lists -----------------------------------------------------------------------


def test_the_lists_are_the_repositorys_own():
    setup = _load("setup_for_supervisor", ROOT / "scripts" / "setup.py")
    assert sup.COMPOSE_ORDER == setup.COMPOSE_ORDER
    assert sup.PUBLISHED_EXTRAS == setup.PUBLISHED_EXTRAS
    assert sup.FULL_EXTRAS == setup.FULL_EXTRAS
    extras = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"][
        "optional-dependencies"
    ]
    for name in sup.EXTRAS:
        assert name in extras and name in sup.FULL_EXTRAS, name
    for brick in sup.BRICKS.values():
        compose = (ROOT / brick.file).read_text()
        services = set(yaml.safe_load(compose)["services"])
        assert set(brick.services) <= services and "agent" in services
        # Every secret its file insists on is one the supervisor makes, and nothing more.
        required = set(re.findall(r"\$\{([A-Z_]+):\?", compose))
        assert required == set(brick.secrets), brick.file


def test_a_change_is_one_name_of_the_lists_and_nothing_else(tmp_path):
    supervisor, stack = make(tmp_path)
    bad = [
        None,
        [],
        "kb",
        {"kind": "brick", "name": "kb"},
        {"kind": "brick", "name": "kb", "on": True, "image": "evil/image"},
        {"kind": "brick", "name": "kb", "on": "yes"},
        {"kind": "compose", "name": "kb", "on": True},
        {"kind": "brick", "name": "coder", "on": True},
        {"kind": "brick", "name": "../kb", "on": True},
        {"kind": "brick", "name": "kb; reboot", "on": True},
        {"kind": "extra", "name": "voice,devices", "on": True},
        {"kind": "extra", "name": "kb", "on": True},
        {"kind": "brick", "name": ["kb"], "on": True},
    ]
    for body in bad:
        with pytest.raises(sup.Refused):
            supervisor.change(body)
    with pytest.raises(sup.Refused):
        supervisor.restart({"now": True})
    assert stack.commands == []
    assert (tmp_path / "lineup" / ".env").read_text() == ENV


# --- The signature --------------------------------------------------------------------------


def signed(method: str, path: str, body: bytes = b"", *, key=KEY, stamp=None, nonce=None):
    stamp = str(int(stamp if stamp is not None else Clock()()))
    nonce = nonce or os.urandom(16).hex()
    return {
        "X-Lineup-Time": stamp,
        "X-Lineup-Nonce": nonce,
        "X-Lineup-Signature": sup.sign(key, method, path, stamp, nonce, body),
    }


def test_only_a_request_signed_with_the_key_within_a_minute_and_once_is_taken():
    clock = Clock()
    signatures = sup.Signatures(KEY, clock)
    good = signed("GET", "/v1/status")
    signatures.check("GET", "/v1/status", good, b"")
    with pytest.raises(sup.Refused, match="seen already"):
        signatures.check("GET", "/v1/status", good, b"")
    cases = [
        ({}, b""),
        (signed("GET", "/v1/status", key=b"1" * 64), b""),
        (signed("GET", "/v1/status", stamp=clock.now - 120), b""),
        (signed("GET", "/v1/status", stamp=clock.now + 120), b""),
        (signed("POST", "/v1/change", b'{"a":1}'), b'{"a":2}'),
        (signed("POST", "/v1/restart"), b""),
        ({**signed("GET", "/v1/status"), "X-Lineup-Nonce": "short"}, b""),
    ]
    for headers, body in cases:
        with pytest.raises(sup.Refused):
            signatures.check(
                "GET" if "change" not in str(body) else "POST", "/v1/status", headers, body
            )
    with pytest.raises(ValueError):
        sup.Signatures(b"short")


def test_the_key_is_roots_alone(tmp_path):
    key = tmp_path / "supervisor.key"
    key.write_text("ab" * 32 + "\n")
    key.chmod(0o644)
    with pytest.raises(ValueError, match="mode 600"):
        sup.read_key(key)
    key.chmod(0o600)
    assert sup.read_key(key) == b"ab" * 32
    key.write_text("not hex\n")
    with pytest.raises(ValueError):
        sup.read_key(key)
    link = tmp_path / "link"
    link.symlink_to(key)
    with pytest.raises(OSError):
        sup.read_key(link)


# --- The work -------------------------------------------------------------------------------


def test_the_knowledge_base_is_added_with_the_stacks_own_command(tmp_path):
    supervisor, stack = make(tmp_path)
    job = change(supervisor, "brick", "kb")
    assert job["state"] == "done", job
    assert job["steps"] == ["preparing", "pulling", "starting", "checking", "done"]
    env = sup.env_values((tmp_path / "lineup" / ".env").read_text())
    assert env["COMPOSE_FILE"] == (
        "docker-compose.yml:compose/prebuilt.yml:compose/deploy.yml:compose/kb.yml"
    )
    assert env["AGENT_API_TOKEN"] == "token-of-the-agent" and env["LLM_PROVIDER"] == "anthropic"
    calls = stack.calls()
    assert calls[0] == ["pull", "--quiet", "kb"] and calls[1] == ["up", "-d"]
    assert ["ps", "--status", "running", "--services"] in calls
    status = supervisor.status()
    assert status["bricks"]["kb"]["on"] is True and status["job"]["state"] == "done"
    with pytest.raises(sup.Refused, match="that way already"):
        change(supervisor, "brick", "kb")


def test_whatsapps_secrets_are_made_here_once_and_kept_when_it_goes(tmp_path):
    supervisor, stack = make(tmp_path)
    change(supervisor, "brick", "whatsapp")
    text = (tmp_path / "lineup" / ".env").read_text()
    env = sup.env_values(text)
    assert re.fullmatch(r"[0-9a-f]{64}", env["WAHA_API_KEY"])
    assert re.fullmatch(r"[0-9a-f]{64}", env["WAHA_DASHBOARD_PASSWORD"])
    assert sup.MARK in text and env["COMPOSE_FILE"].endswith("compose/waha.yml")
    job = change(supervisor, "brick", "whatsapp", on=False)
    assert job["state"] == "done"
    after = sup.env_values((tmp_path / "lineup" / ".env").read_text())
    assert "compose/waha.yml" not in after["COMPOSE_FILE"]
    assert after["WAHA_API_KEY"] == env["WAHA_API_KEY"]
    # Its container goes while Compose still knows it, before .env changes.
    assert ["rm", "--stop", "--force", "waha"] in stack.calls()
    change(supervisor, "brick", "whatsapp")
    again = sup.env_values((tmp_path / "lineup" / ".env").read_text())
    assert again["WAHA_API_KEY"] == env["WAHA_API_KEY"]


def test_a_part_the_agent_does_not_answer_with_is_rolled_back(tmp_path):
    supervisor, stack = make(tmp_path, {"healthy": lambda env: "kb.yml" not in env})
    job = change(supervisor, "brick", "kb")
    assert job["state"] == "rolled_back" and job["reason"] == "unhealthy"
    assert (tmp_path / "lineup" / ".env").read_text() == ENV
    calls = stack.calls()
    assert ["rm", "--stop", "--force", "kb"] in calls
    assert calls[-1][0] in ("exec", "ps") and calls.count(["up", "-d"]) == 2


def test_a_failed_download_changes_nothing(tmp_path):
    supervisor, stack = make(tmp_path, {"pull": False})
    job = change(supervisor, "brick", "kb")
    assert job["state"] == "failed" and job["reason"] == "download"
    assert (tmp_path / "lineup" / ".env").read_text() == ENV


def test_a_stack_that_does_not_come_back_is_said_broken(tmp_path):
    supervisor, stack = make(tmp_path, {"healthy": lambda env: False})
    job = change(supervisor, "brick", "kb")
    assert job["state"] == "broken" and job["reason"] == "unhealthy"
    assert (tmp_path / "lineup" / ".env").read_text() == ENV


def test_a_part_of_the_image_takes_the_variant_that_has_it(tmp_path):
    supervisor, stack = make(tmp_path)
    status = supervisor.status()
    assert status["extras"]["voice"]["download_mb"] == sup.FULL_VARIANT_MB + 500
    assert status["extras"]["icloud"]["download_mb"] == sup.FULL_VARIANT_MB
    job = change(supervisor, "extra", "voice")
    assert job["state"] == "done"
    env = sup.env_values((tmp_path / "lineup" / ".env").read_text())
    assert env["EXTRAS"] == "documents,subscription,voice"
    calls = stack.calls()
    assert ["pull", "--quiet", "agent"] in calls
    assert ["exec", "-T", "agent", "python", "-c", "import faster_whisper"] in calls
    # Already the image with every part: only what the part fetches itself.
    assert supervisor.status()["extras"]["icloud"]["download_mb"] == 0


def test_an_image_without_the_part_is_rolled_back(tmp_path):
    supervisor, _ = make(tmp_path, {"modules": ()})
    job = change(supervisor, "extra", "video")
    assert job["state"] == "rolled_back" and job["reason"] == "unhealthy"
    assert (tmp_path / "lineup" / ".env").read_text() == ENV


def test_a_part_no_published_image_has_is_not_offered(tmp_path):
    env = ENV + "SYSTEM_PACKAGES=ffmpeg\n"
    supervisor, stack = make(tmp_path, env=env)
    assert supervisor.status()["extras"]["voice"]["addable"] is False
    with pytest.raises(sup.Refused, match="no published image"):
        change(supervisor, "extra", "voice")
    built, built_stack = make(tmp_path / "built", env=env, build=True)
    assert built.status()["extras"]["voice"]["addable"] is True
    assert change(built, "extra", "voice")["steps"][1] == "building"
    assert ["build", "agent"] in built_stack.calls()


def test_six_jobs_a_day_one_at_a_time_and_never_with_an_update(tmp_path):
    supervisor, _ = make(tmp_path)
    for _ in range(3):
        change(supervisor, "brick", "kb")
        change(supervisor, "brick", "kb", on=False)
    with pytest.raises(sup.Refused) as refused:
        change(supervisor, "brick", "kb")
    assert refused.value.status == 429
    fresh, _ = make(tmp_path / "busy")
    fresh._busy.acquire()
    with pytest.raises(sup.Refused, match="under way") as busy:
        change(fresh, "brick", "kb")
    assert busy.value.status == 409
    fresh._busy.release()
    # An update holds the stack's lock: the job says so and changes nothing.
    fd = os.open(tmp_path / "busy" / "stack.lock", os.O_RDWR | os.O_CREAT)
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        job = change(fresh, "brick", "kb")
    finally:
        os.close(fd)
    assert job["state"] == "failed" and job["reason"] == "busy"
    assert (tmp_path / "busy" / "lineup" / ".env").read_text() == ENV


def test_nothing_before_setup(tmp_path):
    supervisor, stack = make(tmp_path, env="")
    with pytest.raises(sup.Refused, match="not set up"):
        change(supervisor, "brick", "kb")


def test_the_restart_recreates_the_agent_and_checks_it(tmp_path):
    supervisor, stack = make(tmp_path)
    job = supervisor.restart({})
    assert job["state"] == "done"
    assert stack.calls()[0] == ["up", "-d", "--force-recreate", "agent"]


def test_env_values_are_replaced_in_place_and_added_under_the_mark():
    text = "A=1\nB=2\nA=3\n# note\n"
    out = sup.with_values(text, {"A": "x", "C": "y"})
    assert out == f"A=x\nB=2\n# note\n\n{sup.MARK}\nC=y\n"
    assert sup.with_values(out, {"D": "z"}).count(sup.MARK) == 1
    assert sup.ordered(["compose/kb.yml", "mine.yml", "compose/deploy.yml"]) == [
        "docker-compose.yml",
        "compose/deploy.yml",
        "compose/kb.yml",
        "mine.yml",
    ]


# --- WhatsApp's number ------------------------------------------------------------------------


class Answer:
    def __init__(self, data) -> None:
        self.data = json.dumps(data).encode()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, size=-1):
        return self.data


def test_the_linked_whatsapp_number_becomes_the_chat(tmp_path):
    asked = []

    def opener(request, timeout=None):
        asked.append((request.full_url, request.get_header("X-api-key")))
        return Answer({"id": "33612345678@c.us", "pushName": "Sam"})

    supervisor, stack = make(tmp_path, opener=opener)
    assert supervisor.learn_whatsapp_number() is False and asked == []
    change(supervisor, "brick", "whatsapp")
    key = sup.env_values((tmp_path / "lineup" / ".env").read_text())["WAHA_API_KEY"]
    assert supervisor.learn_whatsapp_number() is True
    assert asked == [("http://127.0.0.1:3000/api/sessions/default/me", key)]
    env = sup.env_values((tmp_path / "lineup" / ".env").read_text())
    assert env["WHATSAPP_CHAT_ID"] == "33612345678@c.us"
    assert stack.calls()[-1] == ["up", "-d", "agent"]
    assert supervisor.learn_whatsapp_number() is False


def test_only_a_number_is_taken_from_waha(tmp_path):
    for given in ({"id": "evil\nCOMPOSE_FILE=x"}, {"id": 12}, ["x"], {"id": "123@g.us"}):
        folder = tmp_path / str(abs(hash(str(given))))
        folder.mkdir()
        supervisor, _ = make(folder, opener=lambda request, timeout=None, g=given: Answer(g))
        change(supervisor, "brick", "whatsapp")
        assert supervisor.learn_whatsapp_number() is False
        assert "WHATSAPP_CHAT_ID" not in sup.env_values((folder / "lineup" / ".env").read_text())


# --- The socket -----------------------------------------------------------------------------


class UnixConnection(http.client.HTTPConnection):
    def __init__(self, path: str) -> None:
        super().__init__("localhost", timeout=10)
        self.path = path

    def connect(self) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(self.path)


@pytest.fixture
def served(tmp_path):
    supervisor, stack = make(tmp_path)
    # A short folder: a Unix socket's path has a hundred characters at most.
    folder = Path(tempfile.mkdtemp(prefix="sv-", dir="/tmp"))
    path = folder / sup.SOCKET_NAME
    server = sup.Server(path, supervisor, sup.Signatures(KEY, Clock()))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield str(path), supervisor, stack
    server.shutdown()
    server.server_close()
    path.unlink(missing_ok=True)
    folder.rmdir()


def request(path: str, method: str, target: str, body: bytes = b"", headers=None):
    connection = UnixConnection(path)
    try:
        connection.request(method, target, body=body or None, headers=headers or {})
        answer = connection.getresponse()
        data = answer.read()
        if answer.getheader("Content-Type") != "application/json":
            return answer.status, None
        return answer.status, json.loads(data)
    finally:
        connection.close()


def test_over_its_socket_it_answers_signed_requests_only(served):
    path, supervisor, stack = served
    assert request(path, "GET", "/v1/status") == (401, {"error": "unsigned"})
    status, content = request(path, "GET", "/v1/status", headers=signed("GET", "/v1/status"))
    assert status == 200 and content["bricks"]["kb"] == {"on": False, "download_mb": 900}
    body = json.dumps({"kind": "brick", "name": "kb", "on": True}).encode()
    status, content = request(
        path, "POST", "/v1/change", body, headers=signed("POST", "/v1/change", body)
    )
    assert status == 202 and content["job"]["state"] == "done"
    evil = json.dumps({"kind": "brick", "name": "kb", "on": True, "file": "/etc"}).encode()
    status, content = request(
        path, "POST", "/v1/change", evil, headers=signed("POST", "/v1/change", evil)
    )
    assert status == 400
    big = b"{" + b" " * 2000 + b"}"
    status, _ = request(path, "POST", "/v1/change", big, headers=signed("POST", "/v1/change", big))
    assert status == 413
    status, _ = request(path, "DELETE", "/v1/status", headers=signed("DELETE", "/v1/status"))
    assert status == 501
    status, _ = request(path, "GET", "/v1/other", headers=signed("GET", "/v1/other"))
    assert status == 404


def test_it_refuses_to_take_the_place_of_something_else(tmp_path):
    folder = Path(tempfile.mkdtemp(prefix="sv-", dir="/tmp"))
    try:
        (folder / sup.SOCKET_NAME).write_text("not a socket")
        supervisor, _ = make(tmp_path)
        with pytest.raises(ValueError, match="something else"):
            sup.Server(folder / sup.SOCKET_NAME, supervisor, sup.Signatures(KEY))
    finally:
        (folder / sup.SOCKET_NAME).unlink()
        folder.rmdir()


# --- How it is installed ------------------------------------------------------------------------


def test_root_runs_it_and_only_the_agent_reaches_it():
    unit = (ROOT / "deploy" / "lineup-supervisor.service").read_text()
    assert "ExecStart=/usr/local/bin/lineup supervisor" in unit
    script = (ROOT / "deploy" / "lineup").read_text()
    assert "exec python3 -I deploy/supervisor.py serve" in script
    assert 'install -d -m 750 -o root -g "$AGENT_UID" "$SUPERVISOR/agent"' in script
    assert 'install -m 600 -o "$AGENT_UID" -g "$AGENT_UID" "$SUPERVISOR_KEY"' in script
    assert "lineup-supervisor.service" in script
    install = (ROOT / "deploy" / "install.sh").read_text()
    assert "lineup-supervisor.service" in install and "/etc/lineup/supervisor.key" in install
    # The stack's lock is the one the updates take.
    assert '--lock "$STACK_LOCK"' in script and "STACK_LOCK=/var/lib/lineup/stack.lock" in script
    assert (Path("/var/lib/lineup/supervisor").parent / sup.LOCK_NAME) == Path(
        "/var/lib/lineup/stack.lock"
    )

    # Mounted into the agent alone, read-only; no container of compose/ gets a socket.
    class Loader(yaml.SafeLoader):
        pass

    # Compose's own tags (!reset, !override): their value is enough here.
    Loader.add_multi_constructor(
        "!",
        lambda loader, suffix, node: (
            loader.construct_sequence(node)
            if isinstance(node, yaml.SequenceNode)
            else loader.construct_scalar(node)
            if isinstance(node, yaml.ScalarNode)
            else loader.construct_mapping(node)
        ),
    )
    mounted = []
    for file in sorted((ROOT / "compose").glob("*.yml")):
        services = (yaml.load(file.read_text(), Loader=Loader) or {}).get("services") or {}  # noqa: S506
        for name, service in services.items():
            for volume in service.get("volumes") or []:
                text = volume if isinstance(volume, str) else str(volume)
                assert "docker.sock" not in text, (file.name, name)
                if "lineup/supervisor" in text:
                    mounted.append((file.name, name, text))
    assert mounted == [
        (
            "deploy.yml",
            "agent",
            "${LINEUP_SUPERVISOR_STATE:-/var/lib/lineup/supervisor}/agent:/app/supervisor:ro",
        )
    ]


def test_an_update_waits_for_the_stacks_lock(tmp_path):
    root = sys.modules.get("self_update_root") or _load(
        "self_update_root", ROOT / "deploy" / "self_update.py"
    )
    lock = tmp_path / "stack.lock"
    updater = root.Updater(tmp_path, tmp_path, lock=lock)
    order = []
    updater._install = lambda version, by_hand=False: order.append("update") or "done"
    fd = os.open(lock, os.O_RDWR | os.O_CREAT)
    fcntl.flock(fd, fcntl.LOCK_EX)
    thread = threading.Thread(target=updater.install, args=("1.4.0",))
    thread.start()
    thread.join(0.3)
    assert order == [] and thread.is_alive()
    order.append("part")
    os.close(fd)
    thread.join(5)
    assert order == ["part", "update"]
