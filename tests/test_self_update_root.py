"""The server's updates, root side (docs/updates.md), end to end with fakes:

- deploy/self_update.py, on a server of deploy/install.sh: the agent's request read as
  hostile, the version checked against the project's releases, the tag checked out and
  started, rolled back when the agent does not answer as that release;
- the warden's relay on the Hostinger path (deploy/setup_drop.py, UpdateRelay);
- deploy/updater.py, the one container with the Docker socket, against a fake Docker API:
  what it recreates, what it rolls back, and every call it refuses to make.
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


root = _load("self_update_root", ROOT / "deploy" / "self_update.py")
drop = sys.modules["setup_drop"]
updater = _load("updater_hostinger", ROOT / "deploy" / "updater.py")


def answer(data) -> object:
    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    return Response(json.dumps(data).encode())


def opener_of(*tags: str, prerelease: str = ""):
    listed = [{"tag_name": t, "draft": False, "prerelease": False} for t in tags]
    if prerelease:
        listed.append({"tag_name": prerelease, "draft": False, "prerelease": True})
    seen = []

    def opener(request, timeout=None):
        seen.append(request.full_url)
        return answer(listed)

    opener.seen = seen
    return opener


def write_version(folder: Path, version: str) -> None:
    (folder / "src" / "lineup_agent").mkdir(parents=True, exist_ok=True)
    (folder / "src" / "lineup_agent" / "__init__.py").write_text(f'__version__ = "{version}"\n')


class Server:
    """git and scripts/dc as the clone and the stack would answer them."""

    def __init__(self, folder: Path, *, fetch: bool = True, healthy: tuple[str, ...] = ()):
        self.folder, self.fetch, self.healthy = folder, fetch, set(healthy)
        self.commands: list[list[str]] = []
        self.running = "1.3.0"
        write_version(folder, "1.3.0")

    def __call__(self, command: list[str]) -> subprocess.CompletedProcess:
        self.commands.append(command)
        out, code = "", 0
        if command[:2] == ["git", "rev-parse"]:
            out = "a" * 40
        elif command[:2] == ["git", "fetch"]:
            code = 0 if self.fetch else 1
        elif "checkout" in command:
            target = command[-1]
            write_version(self.folder, target[1:] if target.startswith("v") else "1.3.0")
        elif command == ["deploy/lineup", "start"]:
            self.running = root.code_version(self.folder)
        elif command[-1] == root.HEALTH:
            code = 0 if self.running in self.healthy else 1
        elif command[-1] == root.VERSION:
            out = self.running + "\n"
        return subprocess.CompletedProcess(command, code, out, "")


class Clock:
    def __init__(self) -> None:
        self.now = 1_800_000_000.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def install(tmp_path: Path, server: Server, opener=None) -> object:
    clock = Clock()
    status = tmp_path / "status"
    status.mkdir(exist_ok=True)
    return root.Updater(
        server.folder,
        status,
        run=server,
        opener=opener or opener_of("v1.3.0", "v1.4.0"),
        clock=clock,
        sleep=clock.sleep,
        minutes=1,
        agent_gid=os.getgid(),
    )


def status_of(tmp_path: Path) -> dict:
    return json.loads((tmp_path / "status" / "update.json").read_text())


# --- deploy/self_update.py ------------------------------------------------------------------


def test_the_release_is_checked_out_started_and_checked(tmp_path):
    server = Server(tmp_path / "clone", healthy=("1.3.0", "1.4.0"))
    assert install(tmp_path, server).install("1.4.0") == "done"
    assert status_of(tmp_path) | {"at": "-"} == {
        "state": "done",
        "version": "1.4.0",
        "from": "1.3.0",
        "reason": None,
        "at": "-",
    }
    assert [
        "git",
        "fetch",
        "--quiet",
        "--no-tags",
        "origin",
        "+refs/tags/v1.4.0:refs/tags/v1.4.0",
    ] in (server.commands)
    assert server.commands[-1][-1] == root.VERSION
    # The agent's group reads the status, nothing else.
    assert oct((tmp_path / "status" / "update.json").stat().st_mode & 0o777) == "0o640"


def test_an_agent_that_does_not_answer_as_the_release_is_rolled_back(tmp_path):
    server = Server(tmp_path / "clone", healthy=("1.3.0",))
    assert install(tmp_path, server).install("1.4.0") == "rolled_back"
    assert status_of(tmp_path)["state"] == "rolled_back"
    assert status_of(tmp_path)["reason"] == "unhealthy"
    assert root.code_version(server.folder) == "1.3.0" and server.running == "1.3.0"
    assert [
        "git",
        "-c",
        "advice.detachedHead=false",
        "checkout",
        "--quiet",
        "--force",
        "a" * 40,
    ] in (server.commands)


def test_a_rollback_that_fails_too_says_the_server_is_broken(tmp_path):
    server = Server(tmp_path / "clone", healthy=())
    assert install(tmp_path, server).install("1.4.0") == "broken"
    assert status_of(tmp_path)["state"] == "broken"


def test_a_failed_download_changes_nothing(tmp_path):
    server = Server(tmp_path / "clone", fetch=False, healthy=("1.3.0", "1.4.0"))
    assert install(tmp_path, server).install("1.4.0") == "failed"
    assert status_of(tmp_path)["reason"] == "download"
    assert not [c for c in server.commands if "checkout" in c or c[0] == "deploy/lineup"]


@pytest.mark.parametrize(
    "version",
    ["1.3.0", "1.2.0", "2.0.0", "1.5.0", "1.8.0", "../../x", "1.4"],
    ids=["same", "older", "major", "unpublished", "prerelease", "path", "short"],
)
def test_only_a_published_later_release_of_the_same_major_is_installed(tmp_path, version):
    server = Server(tmp_path / "clone", healthy=("1.3.0", "1.4.0"))
    updates = install(
        tmp_path, server, opener_of("v1.3.0", "v1.4.0", "v2.0.0", prerelease="v1.8.0")
    )
    assert updates.install(version) == "failed"
    assert status_of(tmp_path)["reason"] == "refused"
    assert server.commands == []


def test_three_tries_a_day_at_most(tmp_path):
    server = Server(tmp_path / "clone", healthy=("1.3.0",))
    updates = install(tmp_path, server)
    assert [updates.install("1.4.0") for _ in range(4)] == [
        "rolled_back",
        "rolled_back",
        "rolled_back",
        "failed",
    ]
    assert status_of(tmp_path)["reason"] == "refused"
    updates.clock.now += 86401
    assert updates.install("1.4.0") == "rolled_back"


def test_the_agents_request_is_read_as_hostile_and_removed(tmp_path, monkeypatch):
    monkeypatch.setattr(root, "AGENT_UID", os.getuid())
    requests = tmp_path / "request"
    requests.mkdir()
    server = Server(tmp_path / "clone", healthy=("1.3.0", "1.4.0"))
    updates = install(tmp_path, server)
    assert updates.take(requests) is None
    for bad in ("v1.4.0; reboot", "1.4.0", "v1.4.0\nv1.5.0", "x" * 70_000):
        (requests / "update").write_text(bad)
        assert updates.take(requests) == "failed"
        assert not (requests / "update").exists()
    (tmp_path / "elsewhere").write_text("v1.4.0\n")
    (requests / "update").symlink_to(tmp_path / "elsewhere")
    assert updates.take(requests) == "failed"
    assert server.commands == []
    (requests / "update").write_text("v1.4.0\n")
    assert updates.take(requests) == "done"
    assert not (requests / "update").exists()


def test_by_hand_the_newest_release_of_the_major_is_installed(tmp_path):
    server = Server(tmp_path / "clone", healthy=("1.3.0", "1.6.0"))
    updates = install(tmp_path, server, opener_of("v1.4.0", "v1.6.0", "v2.1.0"))
    assert updates.latest() == "done"
    assert server.running == "1.6.0"
    write_version(server.folder, "1.6.0")
    assert updates.latest() is None


class Overlay:
    """A server that runs the release through its own apply command, no clone of the project."""

    TAGS = {"1.3.0": "3" * 40, "1.4.0": "4" * 40}

    def __init__(self, healthy: tuple[str, ...] = (), *, tags: dict | None = None):
        self.healthy, self.tags = set(healthy), tags or self.TAGS
        self.running = "1.3.0"
        self.commands: list[list[str]] = []

    def __call__(self, command: list[str]) -> subprocess.CompletedProcess:
        self.commands.append(command)
        out, code = "", 0
        if command[:2] == ["git", "ls-remote"]:
            wanted = command[3].removeprefix("refs/tags/v")
            if wanted in self.tags:
                tag = f"refs/tags/v{wanted}"
                out = f"{'f' * 40}\t{tag}\n{self.tags[wanted]}\t{tag}^{{}}\n"
        elif command[0] == "/opt/apply":
            self.running = command[2]
        elif command[-1] == root.HEALTH:
            code = 0 if self.running in self.healthy else 1
        elif command[-1] == root.VERSION:
            out = self.running + "\n"
        return subprocess.CompletedProcess(command, code, out, "")


def overlay(tmp_path: Path, server: Overlay, opener=None, *, seed: bool = True):
    clock = Clock()
    (tmp_path / "update" / "status").mkdir(parents=True, exist_ok=True)
    if seed:
        (tmp_path / "update" / "current").write_text(f"1.3.0 {'3' * 40}\n")
    return root.Updater(
        tmp_path / "overlay",
        tmp_path / "update" / "status",
        run=server,
        opener=opener or opener_of("v1.3.0", "v1.4.0"),
        clock=clock,
        sleep=clock.sleep,
        minutes=1,
        agent_gid=os.getgid(),
        apply_command=["/opt/apply", "--quiet"],
    )


def current_of(tmp_path: Path) -> str:
    return (tmp_path / "update" / "current").read_text().strip()


def test_overlay_applies_the_tags_commit_and_keeps_it(tmp_path):
    server = Overlay(healthy=("1.3.0", "1.4.0"))
    assert overlay(tmp_path, server).install("1.4.0") == "done"
    assert ["/opt/apply", "--quiet", "1.4.0", "4" * 40] in server.commands
    assert not [c for c in server.commands if c[0] in ("deploy/lineup", "git") and "checkout" in c]
    assert current_of(tmp_path) == f"1.4.0 {'4' * 40}"
    assert status_of(tmp_path / "update")["state"] == "done"
    assert status_of(tmp_path / "update")["from"] == "1.3.0"


def test_overlay_rolls_back_to_what_was_kept(tmp_path):
    server = Overlay(healthy=("1.3.0",))
    updates = overlay(tmp_path, server)
    (tmp_path / "update" / "current").write_text(f"1.3.0 {'a' * 40}\n")
    assert updates.install("1.4.0") == "rolled_back"
    applied = [c[2:] for c in server.commands if c[0] == "/opt/apply"]
    assert applied == [["1.4.0", "4" * 40], ["1.3.0", "a" * 40]]
    assert current_of(tmp_path) == f"1.3.0 {'a' * 40}"
    assert status_of(tmp_path / "update")["reason"] == "unhealthy"


def test_overlay_that_cannot_come_back_is_broken(tmp_path):
    server = Overlay(healthy=())
    assert overlay(tmp_path, server).install("1.4.0") == "broken"
    assert status_of(tmp_path / "update")["state"] == "broken"
    assert current_of(tmp_path) == f"1.3.0 {'3' * 40}"


def test_overlay_without_a_commit_for_a_tag_changes_nothing(tmp_path):
    server = Overlay(healthy=("1.3.0", "1.4.0"), tags={"1.3.0": "3" * 40})
    assert overlay(tmp_path, server).install("1.4.0") == "failed"
    assert not [c for c in server.commands if c[0] == "/opt/apply"]


@pytest.mark.parametrize("content", [None, "", "1.3.0\n", "1.3.0 zz\n", "v1.3.0 " + "3" * 40])
def test_overlay_without_a_valid_current_refuses_and_never_asks_the_agent(tmp_path, content):
    server = Overlay(healthy=("1.3.0", "1.4.0"))
    updates = overlay(tmp_path, server, seed=False)
    if content is not None:
        (tmp_path / "update" / "current").write_text(content)
    assert updates.install("1.4.0") == "failed"
    assert status_of(tmp_path / "update")["reason"] == "refused"
    assert server.commands == []


def test_overlay_checks_the_request_as_before(tmp_path, monkeypatch):
    monkeypatch.setattr(root, "AGENT_UID", os.getuid())
    server = Overlay(healthy=("1.3.0", "1.4.0"))
    updates = overlay(tmp_path, server)
    for version in ("1.3.0", "2.0.0", "1.9.9", "../../x"):
        assert updates.install(version) == "failed"
    requests = tmp_path / "request"
    requests.mkdir()
    (requests / "update").write_text("v1.4.0; reboot")
    assert updates.take(requests) == "failed"
    assert not [c for c in server.commands if c[0] == "/opt/apply"]
    (requests / "update").write_text("v1.4.0\n")
    assert updates.take(requests) == "done"


def test_the_apply_command_comes_from_the_option_or_the_environment(tmp_path, monkeypatch):
    seen = {}

    class Fake(root.Updater):
        def take(self, requests):
            seen["command"] = self.apply_command
            return None

    monkeypatch.setattr(root, "Updater", Fake)
    args = ["take", "--requests", str(tmp_path), "--status", str(tmp_path), "--dir", str(tmp_path)]
    monkeypatch.setenv("LINEUP_APPLY_COMMAND", "/opt/apply 'a b'")
    assert root.main(args) == 0 and seen["command"] == ["/opt/apply", "a b"]
    monkeypatch.delenv("LINEUP_APPLY_COMMAND")
    assert root.main(args) == 0 and seen["command"] is None
    assert root.main([*args, "--apply-command", "/x"]) == 0 and seen["command"] == ["/x"]


@pytest.mark.parametrize(
    ("repo", "answer", "expected"),
    [
        ("https://github.com/robinalexandre/lineup.git", '  "tag_name": "v1.4.0",', "v1.4.0"),
        ("https://github.com/sam/lineup", '  "tag_name": "v2.0.1",', "v2.0.1"),
        ("https://github.com/robinalexandre/lineup.git", '  "tag_name": "v1.4.0; rm",', ""),
        ("https://github.com/robinalexandre/lineup.git", "", ""),
        ("https://git.example.com/lineup.git", '  "tag_name": "v1.4.0",', ""),
    ],
)
def test_a_fresh_install_takes_the_latest_release(tmp_path, repo, answer, expected):
    """deploy/install.sh: LINEUP_REF unset is the newest published release, read from the
    repository's releases; nothing usable, and the install says so and takes main."""
    script = (ROOT / "deploy" / "install.sh").read_text()
    function = re.search(r"^latest_release\(\) \{\n.*?^\}\n", script, re.S | re.M).group()
    curl = tmp_path / "curl"
    curl.write_text(f"#!/bin/sh\nprintf '%s\\n' '{{' '{answer}' '}}'\n")
    curl.chmod(0o755)
    found = subprocess.run(  # noqa: S603
        ["sh", "-c", f"{function}latest_release", "sh"],  # noqa: S607
        env={"PATH": f"{tmp_path}:/usr/bin:/bin", "LINEUP_REPO": repo},
        capture_output=True,
        text=True,
    )
    assert found.stdout.strip() == expected
    assert "LINEUP_REF=${LINEUP_REF:-}" in script and "LINEUP_REF=main" in script
    assert "# LINEUP_REF=main" in (ROOT / "deploy" / "cloud-init.yaml").read_text()


def test_the_command_and_the_units_run_it_as_root():
    script = (ROOT / "deploy" / "lineup").read_text()
    assert "python3 deploy/self_update.py take --requests" in script
    assert 'install -d -m 700 -o "$AGENT_UID" -g "$AGENT_UID" "$REQUESTS"' in script
    path = (ROOT / "deploy" / "lineup-update.path").read_text()
    assert "PathExists=/var/lib/lineup/update/request/update" in path
    service = (ROOT / "deploy" / "lineup-update.service").read_text()
    assert "ExecStart=/usr/local/bin/lineup self-update" in service
    for unit in (
        "lineup.service",
        "lineup-apply.service",
        "lineup-update.service",
        "lineup-supervisor.service",
    ):
        assert "Environment=HOME=/root" in (ROOT / "deploy" / unit).read_text(), unit
    install_sh = (ROOT / "deploy" / "install.sh").read_text()
    assert "lineup-update.path" in install_sh and "lineup-update.service" in install_sh
    compose = (ROOT / "compose" / "deploy.yml").read_text()
    assert "update}/request:/app/update/request" in compose
    assert "update}/status:/app/update/status:ro" in compose


# --- The warden's relay (Hostinger) ----------------------------------------------------------


def relay(tmp_path: Path, opener=None) -> object:
    code = tmp_path / "app"
    write_version(code, "1.3.0")
    logged: list[str] = []
    found = drop.UpdateRelay(
        tmp_path / "queue",
        tmp_path / "config",
        code,
        agent_gid=os.getgid(),
        opener=opener or opener_of("v1.4.0"),
        log=logged.append,
    )
    (tmp_path / "queue").mkdir()
    (tmp_path / "config").mkdir()
    found.logged = logged
    return found


def test_the_warden_hands_on_a_checked_release_only(tmp_path):
    warden = relay(tmp_path)
    for bad in ("v9.9.9", "v1.3.0", "1.4.0", "v1.4.0 --force"):
        warden.ask(bad)
        assert not (tmp_path / "queue" / "request").exists()
    assert len(warden.logged) == 4
    warden.ask("v1.4.0")
    assert (tmp_path / "queue" / "request").read_text() == "v1.4.0\n"
    # One waiting at a time.
    warden.ask("v1.4.0")
    assert "already waiting" in warden.logged[-1]


def test_the_warden_copies_the_updaters_status_for_the_agent(tmp_path):
    warden = relay(tmp_path)
    status = {"state": "done", "version": "1.4.0", "from": "1.3.0", "reason": None, "at": "t"}
    (tmp_path / "queue" / "status.json").write_text(json.dumps({**status, "extra": "x"}))
    warden.relay_status()
    assert json.loads((tmp_path / "config" / "update.json").read_text()) == status


def test_the_agents_ask_beside_the_switches_goes_to_the_relay(tmp_path):
    asked: list[str] = []

    class Relay:
        def ask(self, text):
            asked.append(text)

        def relay_status(self):
            pass

        def prepare(self):
            pass

    gates = drop.Gates(
        tmp_path / "gates",
        tmp_path / "switches",
        tmp_path / "config",
        tmp_path / "files",
        "203.0.113.5",
        agent_uid=os.getuid(),
        agent_gid=os.getgid(),
        updates=Relay(),
        log=lambda text: None,
    )
    (tmp_path / "switches").mkdir()
    (tmp_path / "switches" / "update").write_text("v1.4.0\n")
    gates.take_requests()
    assert asked == ["v1.4.0"] and not (tmp_path / "switches" / "update").exists()


# --- deploy/updater.py (Hostinger) -----------------------------------------------------------

IMAGE = updater.IMAGE


def container(cid: str, service: str, image_id: str, *, networks=None, health=True) -> dict:
    networks = networks or {"lineup_default": {"Aliases": [service, cid[:12]], "IPAMConfig": None}}
    return {
        "Id": cid,
        "Name": f"/lineup-{service}-1",
        "Image": image_id,
        "Config": {
            "Image": f"{IMAGE}:1",
            "Hostname": cid[:12],
            "Env": ["PATH=/usr/bin", "DATA_DIR=/app/data"]
            if service == "agent"
            else ["PATH=/usr/bin"],
            "Cmd": ["uvicorn"],
            "Labels": {
                "com.docker.compose.project": "lineup",
                "com.docker.compose.service": service,
                "org.opencontainers.image.version": "1.3.0",
            },
        },
        "HostConfig": {"NetworkMode": next(iter(networks)), "ReadonlyRootfs": True},
        "NetworkSettings": {"Networks": networks},
        "State": {"Running": True, **({"Health": {"Status": "healthy"}} if health else {})},
    }


class FakeDocker:
    """The Docker API as the updater sees it, with the project of deploy/hostinger.yml."""

    def __init__(self, *, pull_ok: bool = True, new_healthy: bool = True) -> None:
        self.calls: list[tuple[str, str, dict, object]] = []
        self.pull_ok, self.new_healthy = pull_ok, new_healthy
        old = "sha256:" + "0" * 64
        self.images = {
            old: {
                "Id": old,
                "Config": {
                    "Env": ["PATH=/usr/bin"],
                    "Cmd": ["uvicorn"],
                    "Labels": {"org.opencontainers.image.version": "1.3.0"},
                },
            },
        }
        self.containers = {
            "f" * 64: container("f" * 64, "files", old, health=False),
            "e" * 64: container("e" * 64, "warden", old, health=False),
            "a" * 64: container(
                "a" * 64,
                "agent",
                old,
                networks={
                    "lineup_default": {"Aliases": ["agent"], "IPAMConfig": None},
                    "lineup_browser": {
                        "Aliases": ["agent"],
                        "IPAMConfig": {"IPv4Address": "10.89.42.20"},
                    },
                },
            ),
            "d" * 64: container("d" * 64, "kb", old, health=False),
            "b" * 64: container("b" * 64, "updater", old, health=False),
            "c" * 64: container("c" * 64, "caddy", old),
        }
        self.containers["f" * 64]["State"] = {"Running": False, "ExitCode": 0}
        self.created = 0
        self.fail_create: str | None = None

    def find(self, key: str) -> dict:
        for cid, info in self.containers.items():
            if cid.startswith(key) or info["Name"].lstrip("/") == key:
                return info
        raise KeyError(key)

    def call(self, method, path, query=None, body=None):
        updater.allowed(method, path, query, body)
        self.calls.append((method, path, query or {}, body))
        parts = path.strip("/").split("/")
        if path == "/containers/json":
            return 200, [
                {"Id": c, "Labels": i["Config"]["Labels"]} for c, i in self.containers.items()
            ]
        if parts[0] == "containers" and parts[-1] == "json":
            return 200, self.find(parts[1])
        if parts[0] == "images" and parts[-1] == "json":
            return 200, self.images[parts[1]]
        if path == "/images/create":
            if not self.pull_ok:
                return 200, [{"status": "Pulling"}, {"error": "manifest unknown"}]
            new = "sha256:" + "1" * 64
            self.images[new] = {
                "Id": new,
                "Config": {
                    "Env": ["PATH=/usr/bin"],
                    "Cmd": ["uvicorn"],
                    "Labels": {"org.opencontainers.image.version": query["tag"]},
                },
            }
            return 200, [{"status": "Downloaded newer image"}]
        if path == "/containers/create":
            service = body["Labels"]["com.docker.compose.service"]
            if service == self.fail_create:
                return 500, {"message": "no space left on device"}
            self.created += 1
            cid = f"{self.created:x}".rjust(64, "9")
            healthy = self.new_healthy or service != "agent"
            self.containers[cid] = {
                **container(cid, service, "sha256:" + "1" * 64),
                "Name": "/" + query["name"],
                "Config": body,
                "State": {
                    "Running": True,
                    "Health": {"Status": "healthy" if healthy else "unhealthy"},
                }
                if service == "agent"
                else {"Running": True},
            }
            return 201, {"Id": cid}
        if parts[0] == "containers" and parts[-1] == "rename":
            self.find(parts[1])["Name"] = "/" + query["name"]
            return 204, None
        if parts[0] == "containers" and parts[-1] == "wait":
            return 200, {"StatusCode": 0}
        if method == "DELETE":
            self.containers.pop(self.find(parts[1])["Id"])
            return 204, None
        return 204, None


def run_update(tmp_path: Path, docker: FakeDocker, version: str = "1.4.0") -> str:
    clock = Clock()
    (tmp_path / "queue").mkdir(exist_ok=True)
    tool = updater.Updater(
        docker, tmp_path / "queue", me="b" * 12, minutes=1, clock=clock, sleep=clock.sleep
    )
    return tool.install(version)


def names(docker: FakeDocker) -> dict[str, str]:
    return {i["Name"].lstrip("/"): cid for cid, i in docker.containers.items()}


def test_the_updater_recreates_the_three_services_from_the_release(tmp_path):
    docker = FakeDocker()
    assert run_update(tmp_path, docker) == "done"
    created = [body for method, path, _, body in docker.calls if path == "/containers/create"]
    assert [b["Labels"]["com.docker.compose.service"] for b in created] == [
        "files",
        "warden",
        "agent",
        "kb",
    ]
    agent, kb = created[2], created[3]
    assert agent["Image"] == f"{IMAGE}:1.4.0"
    # The knowledge base moves to its own image of the same release.
    assert kb["Image"] == f"{updater.KB_IMAGE}:1.4.0"
    pulled = [q for _, p, q, _ in docker.calls if p == "/images/create"]
    assert pulled == [
        {"fromImage": IMAGE, "tag": "1.4.0"},
        {"fromImage": updater.KB_IMAGE, "tag": "1.4.0"},
    ]
    # What the old image gave is left to the new one; what Compose set is kept.
    assert agent["Env"] == ["DATA_DIR=/app/data"] and "Cmd" not in agent
    assert "Hostname" not in agent and "org.opencontainers.image.version" not in agent["Labels"]
    assert agent["HostConfig"]["ReadonlyRootfs"] is True
    assert agent["NetworkingConfig"]["EndpointsConfig"]["lineup_default"]["Aliases"] == ["agent"]
    connected = [(p, b) for m, p, _, b in docker.calls if p.endswith("/connect")]
    assert connected[0][0] == "/networks/lineup_browser/connect"
    assert connected[0][1]["EndpointConfig"]["IPAMConfig"] == {"IPv4Address": "10.89.42.20"}
    # The old ones gone, the names kept, the major tag moved, the updater and Caddy untouched.
    assert sorted(names(docker)) == [
        "lineup-agent-1",
        "lineup-caddy-1",
        "lineup-files-1",
        "lineup-kb-1",
        "lineup-updater-1",
        "lineup-warden-1",
    ]
    assert "b" * 64 in docker.containers and "c" * 64 in docker.containers
    assert ("POST", f"/images/{IMAGE}:1.4.0/tag", {"repo": IMAGE, "tag": "1"}, None) in docker.calls
    kb_tag = {"repo": updater.KB_IMAGE, "tag": "1"}
    assert ("POST", f"/images/{updater.KB_IMAGE}:1.4.0/tag", kb_tag, None) in docker.calls
    status = json.loads((tmp_path / "queue" / "status.json").read_text())
    assert status["state"] == "done" and status["from"] == "1.3.0"


def test_an_unhealthy_agent_brings_the_old_containers_back(tmp_path):
    docker = FakeDocker(new_healthy=False)
    assert run_update(tmp_path, docker) == "rolled_back"
    assert names(docker)["lineup-agent-1"] == "a" * 64
    assert names(docker)["lineup-warden-1"] == "e" * 64
    assert names(docker)["lineup-files-1"] == "f" * 64
    assert names(docker)["lineup-kb-1"] == "d" * 64
    assert not [c for c in docker.containers if c.startswith("9")]
    assert not [p for _, p, _, _ in docker.calls if p.endswith("/tag")]
    assert json.loads((tmp_path / "queue" / "status.json").read_text())["reason"] == "unhealthy"


def test_a_container_that_cannot_be_made_puts_every_one_back(tmp_path):
    docker = FakeDocker()
    docker.fail_create = "agent"
    assert run_update(tmp_path, docker) == "rolled_back"
    assert names(docker)["lineup-agent-1"] == "a" * 64
    assert names(docker)["lineup-warden-1"] == "e" * 64
    assert names(docker)["lineup-files-1"] == "f" * 64
    assert not [c for c in docker.containers if c.startswith("9")]


def test_a_server_without_the_knowledge_base_pulls_only_the_agents_image(tmp_path):
    docker = FakeDocker()
    docker.containers.pop("d" * 64)
    assert run_update(tmp_path, docker) == "done"
    pulled = [q["fromImage"] for _, p, q, _ in docker.calls if p == "/images/create"]
    assert pulled == [IMAGE]


def test_a_failed_pull_touches_no_container(tmp_path):
    docker = FakeDocker(pull_ok=False)
    assert run_update(tmp_path, docker) == "failed"
    assert not [p for m, p, _, _ in docker.calls if m != "GET" and p != "/images/create"]


@pytest.mark.parametrize("version", ["1.3.0", "1.2.9", "2.0.0"])
def test_the_updater_goes_forward_in_the_major_only(tmp_path, version):
    with pytest.raises(updater.Refused):
        run_update(tmp_path, FakeDocker(), version)


@pytest.mark.parametrize(
    ("method", "path", "query", "body"),
    [
        ("POST", "/containers/" + "a" * 64 + "/exec", None, {"Cmd": ["sh"]}),
        ("POST", "/exec/x/start", None, None),
        ("POST", "/build", None, None),
        ("POST", "/volumes/create", None, None),
        ("GET", "/containers/" + "a" * 64 + "/archive", None, None),
        ("POST", "/images/create", {"fromImage": "alpine", "tag": "3"}, None),
        ("POST", "/images/create", {"fromImage": IMAGE, "tag": "latest"}, None),
        ("POST", f"/images/{IMAGE}:1.4.0/tag", {"repo": "evil/image", "tag": "1"}, None),
        ("POST", f"/images/{IMAGE}:1.4.0/tag", {"repo": updater.KB_IMAGE, "tag": "1"}, None),
        ("POST", "/images/create", {"fromImage": updater.KB_IMAGE, "tag": "latest"}, None),
        (
            "POST",
            "/containers/create",
            None,
            {"Image": f"{IMAGE}:1.4.0", "Labels": {"com.docker.compose.service": "kb"}},
        ),
        (
            "POST",
            "/containers/create",
            None,
            {
                "Image": f"{updater.KB_IMAGE}:1.4.0",
                "Labels": {"com.docker.compose.service": "agent"},
            },
        ),
        ("POST", "/containers/create", None, {"Image": "alpine:3", "Labels": {}}),
        (
            "POST",
            "/containers/create",
            None,
            {"Image": f"{IMAGE}:1.4.0", "Labels": {"com.docker.compose.service": "caddy"}},
        ),
        (
            "POST",
            "/containers/create",
            None,
            {
                "Image": f"{IMAGE}:1.4.0",
                "Labels": {"com.docker.compose.service": "agent"},
                "HostConfig": {"Binds": ["/var/run/docker.sock:/var/run/docker.sock"]},
            },
        ),
        (
            "POST",
            "/containers/create",
            None,
            {
                "Image": f"{IMAGE}:1.4.0",
                "Labels": {"com.docker.compose.service": "agent"},
                "HostConfig": {"Privileged": True},
            },
        ),
    ],
    ids=[
        "exec",
        "exec-start",
        "build",
        "volume",
        "archive",
        "other-image",
        "floating-tag",
        "other-repo-tag",
        "tag-across-images",
        "kb-floating-tag",
        "kb-from-the-agent-image",
        "agent-from-the-kb-image",
        "other-image-container",
        "other-service",
        "socket",
        "privileged",
    ],
)
def test_the_updater_refuses_every_other_docker_call(method, path, query, body):
    with pytest.raises(updater.Refused):
        updater.allowed(method, path, query, body)


def test_the_updater_reads_only_roots_small_request(tmp_path):
    request = tmp_path / "request"
    request.write_text("v1.4.0\n")
    if os.getuid() != 0:
        with pytest.raises(updater.Refused):
            updater.read_request(request)  # not root's
    bad = tmp_path / "bad"
    bad.symlink_to(request)
    with pytest.raises(OSError):
        updater.read_request(bad)
