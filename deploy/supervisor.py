#!/usr/bin/env python3
"""Root's supervisor of the server's optional parts, on a server installed by
deploy/install.sh (docs/install.md, "Adding a part from the app"). lineup-supervisor.service
runs it through the lineup command:

    supervisor.py serve --dir /opt/lineup --state /var/lib/lineup/supervisor \\
        --key /etc/lineup/supervisor.key

The agent asks it, once the owner tapped "Add to the server" in a paired Lineup app and
confirmed, to add or remove one part of a closed list: a container next to the agent
(``BRICKS``: a Compose file of compose/, the secrets it needs made here) or an optional part
of the agent's image (``EXTRAS``). It does the work with the stack's own command
(``deploy/lineup stack``: docker compose exactly as ``lineup start`` runs it), checks that the
agent answers within ``--minutes`` and that the part runs, and puts ``.env`` and the stack
back as they were otherwise.

Why a unit of the host rather than a container holding the Docker socket: this server's root
side already runs here (the lineup command, the setup's and the updates' path units), and
``docker compose`` with the stack's own files is the one way to add a part that keeps it what
``lineup start`` would make. As a unit of root, no container gets the socket at all; a
container with it would be root on the server too, and one more thing to reach.

Its API is on a Unix socket in a folder only the agent's group may enter, which
compose/deploy.yml mounts read-only into the agent's container alone; never on a network:

    GET  /v1/status    what may be added here, what is on, the last job and its steps
    POST /v1/change    {"kind": "brick" | "extra", "name": <one of the lists>, "on": bool}
    POST /v1/restart   {}: the stack again, as .env says

Every request is signed with the key the install made (``sign``: HMAC-SHA256 over the
method, the path, the time, a nonce and the body's SHA-256), within a minute of its time,
each nonce once. A name, a kind or a key it does not know refuses the whole request: the
caller never names an image, a command, a mount, a path or a value; every value written to
``.env`` is this file's own. One job at a time, ``JOBS_A_DAY`` a day, never during an update
(the stack's lock, deploy/self_update.py takes it too).

Standard library only: it runs on the host.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import hmac
import http.server
import json
import os
import re
import secrets
import socket
import socketserver
import stat
import subprocess
import sys
import threading
import time
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from setup_drop import Tries, write_root_file  # noqa: E402

AGENT_GID = 10001
SOCKET_NAME = "supervisor.sock"
JOB_FILE = "job.json"
TRIES_FILE = "tries.json"
LOCK_NAME = "stack.lock"
JOBS_A_DAY = 6
MAX_BODY = 1024
SIGNATURE_WINDOW = 60
HEALTH = "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=5)"
# What the supervisor writes into .env, under this line at its end.
MARK = "# Added from the Lineup app (deploy/supervisor.py)"


@dataclass(frozen=True)
class Brick:
    """A container next to the agent: its Compose file, the services it adds, the secrets
    the file needs (made here once, kept in .env) and about how much the first start
    downloads."""

    file: str
    services: tuple[str, ...]
    download_mb: int
    secrets: tuple[str, ...] = ()


BRICKS: dict[str, Brick] = {
    # Its image and the embedding model it fetches at its first start (about 500 MB).
    "kb": Brick("compose/kb.yml", ("kb",), 900),
    # WAHA's image; the number is linked from the app's QR code, then learnt here.
    "whatsapp": Brick(
        "compose/waha.yml", ("waha",), 1100, ("WAHA_API_KEY", "WAHA_DASHBOARD_PASSWORD")
    ),
}

# An optional part of the agent's image (pyproject.toml), the module that proves it is in,
# and what it downloads besides the image (the speech model at its first use).
EXTRAS: dict[str, tuple[str, int]] = {
    "voice": ("faster_whisper", 500),
    "video": ("av", 0),
    "icloud": ("pyicloud", 0),
    "investments": ("pytr", 0),
}
# The published image with every optional part (AGENT_VARIANT=full, images.yml) is about
# this much more to download than the default one.
FULL_VARIANT_MB = 300
# The variant that has what EXTRAS names (scripts/setup.py, agent_variant): kept in step by
# tests/test_supervisor.py.
PUBLISHED_EXTRAS = {"documents", "subscription", "browser"}
FULL_EXTRAS = {
    *PUBLISHED_EXTRAS,
    *("voice", "video", "icloud", "browser", "devices", "curation", "investments"),
    *("petkit", "android-tv", "apple", "bitwarden", "onepassword"),
}
# The order of compose/'s files in COMPOSE_FILE (scripts/setup.py, COMPOSE_ORDER).
COMPOSE_ORDER = [
    "prebuilt",
    "deploy",
    "deploy-tailscale",
    "deploy-http",
    "caddy",
    "traefik",
    "tailscale",
    "cloudflared",
    "browser",
    "browser-login",
    "browser-caddy",
    "browser-traefik",
    "vpn",
    "browser-home",
    "ollama",
    "searxng",
    "kb",
    "syncthing",
    "drive",
    "waha",
    "coder",
]
KINDS = ("brick", "extra")
STATES = (
    "preparing",
    "pulling",
    "building",
    "starting",
    "checking",
    "done",
    "failed",
    "rolled_back",
    "broken",
)
FINAL = ("done", "failed", "rolled_back", "broken")
REASONS = ("busy", "limit", "download", "build", "start", "unhealthy", "missing")
_NONCE = re.compile(r"[0-9a-f]{16,64}")
_HEX = re.compile(r"[0-9a-f]{64}")
_WHATSAPP_ID = re.compile(r"\d{6,15}@c\.us")

Run = Callable[[list[str]], subprocess.CompletedProcess]


class Refused(Exception):
    """A request the supervisor never takes: ``code`` for the agent, the message for the log."""

    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status, self.code = status, code


# --- The signature ---------------------------------------------------------------------------


def sign(key: bytes, method: str, path: str, stamp: str, nonce: str, body: bytes) -> str:
    """The request's HMAC-SHA256, hexadecimal (src/lineup_agent/server_bricks.py signs the
    same way)."""
    message = "\n".join([method, path, stamp, nonce, hashlib.sha256(body).hexdigest()])
    return hmac.new(key, message.encode(), hashlib.sha256).hexdigest()


class Signatures:
    """Checks a request's signature, its time and that its nonce was never seen."""

    def __init__(self, key: bytes, clock: Callable[[], float] = time.time) -> None:
        if len(key) < 32:
            raise ValueError("the supervisor's key is too short")
        self.key, self.clock = key, clock
        self._seen: dict[str, float] = {}
        self._lock = threading.Lock()

    def check(self, method: str, path: str, headers: Any, body: bytes) -> None:
        stamp = headers.get("X-Lineup-Time") or ""
        nonce = headers.get("X-Lineup-Nonce") or ""
        given = headers.get("X-Lineup-Signature") or ""
        if not stamp.isdigit() or not _NONCE.fullmatch(nonce) or not _HEX.fullmatch(given):
            raise Refused(401, "unsigned", "no signature")
        now = self.clock()
        if abs(now - int(stamp)) > SIGNATURE_WINDOW:
            raise Refused(401, "unsigned", "a signature out of its minute")
        expected = sign(self.key, method, path, stamp, nonce, body)
        if not hmac.compare_digest(expected, given):
            raise Refused(401, "unsigned", "a wrong signature")
        with self._lock:
            for seen, at in list(self._seen.items()):
                if now - at > 2 * SIGNATURE_WINDOW:
                    del self._seen[seen]
            if nonce in self._seen:
                raise Refused(401, "unsigned", "a nonce seen already")
            self._seen[nonce] = now


def read_key(path: Path) -> bytes:
    """Root's key file: a regular file of root's, mode 600, 64 hexadecimal characters."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
            raise ValueError(f"{path}: not a plain file of mode 600")
        text = os.read(fd, 200).decode(errors="replace").strip()
    finally:
        os.close(fd)
    if not _HEX.fullmatch(text):
        raise ValueError(f"{path}: not 64 hexadecimal characters")
    return text.encode()


# --- .env ------------------------------------------------------------------------------------


def env_values(text: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for line in text.split("\n"):
        key, sep, value = line.partition("=")
        if sep and re.fullmatch(r"[A-Z][A-Z0-9_]*", key):
            found[key] = value
    return found


def with_values(text: str, values: dict[str, str]) -> str:
    """``text`` with each key of ``values`` set: its first line replaced, any other line of it
    dropped, a key not there yet added under MARK at the end."""
    lines = text.rstrip("\n").split("\n") if text.strip() else []
    done: set[str] = set()
    out: list[str] = []
    for line in lines:
        key = line.partition("=")[0]
        if "=" in line and key in values:
            if key not in done:
                out.append(f"{key}={values[key]}")
                done.add(key)
            continue
        out.append(line)
    missing = [key for key in values if key not in done]
    if missing:
        if MARK not in out:
            out += ["", MARK]
        out += [f"{key}={values[key]}" for key in missing]
    return "\n".join(out) + "\n"


def compose_files(env: dict[str, str]) -> list[str]:
    return [f for f in env.get("COMPOSE_FILE", "").split(":") if f]


def ordered(files: list[str]) -> list[str]:
    """docker-compose.yml first, compose/'s files in COMPOSE_ORDER, the user's own after."""
    known = [f"compose/{name}.yml" for name in COMPOSE_ORDER]
    rest = [f for f in files if f != "docker-compose.yml"]
    return [
        "docker-compose.yml",
        *[f for f in known if f in rest],
        *[f for f in rest if f not in known],
    ]


def extras_of(env: dict[str, str]) -> list[str]:
    return [e for e in env.get("EXTRAS", "documents").split(",") if e]


def variant(extras: list[str], packages: str) -> str | None:
    """The published image that has ``extras``: "" (the default), "full", or None."""
    chosen, wanted = set(extras), set(packages.split()) - {""}
    if chosen <= PUBLISHED_EXTRAS and not wanted:
        return ""
    if chosen <= FULL_EXTRAS and wanted <= {"adb"}:
        return "full"
    return None


# --- The supervisor --------------------------------------------------------------------------


class Supervisor:
    def __init__(
        self,
        folder: Path,
        state: Path,
        *,
        run: Run | None = None,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
        minutes: float = 5,
        build: bool = False,
        agent_gid: int = AGENT_GID,
        lock: Path | None = None,
        opener=urllib.request.urlopen,
        background: bool = True,
    ) -> None:
        self.folder, self.state = folder, state
        self.run = run or self._run
        self.clock, self.sleep = clock, sleep
        self.minutes = minutes
        self.build = build
        self.agent_gid = agent_gid
        self.lock_file = lock or state.parent / LOCK_NAME
        self.opener = opener
        self.background = background
        self.tries = Tries(state / TRIES_FILE, clock)
        self._busy = threading.Lock()
        self._asked_waha = 0.0
        self.env_file = folder / ".env"

    def _run(self, command: list[str]) -> subprocess.CompletedProcess:
        # Commands of this file only: deploy/lineup stack with Compose's own words, and the
        # services or the modules of BRICKS and EXTRAS.
        return subprocess.run(  # noqa: S603
            command, cwd=self.folder, capture_output=True, text=True, check=False, timeout=3600
        )

    def stack(self, *args: str) -> subprocess.CompletedProcess:
        return self.run(["deploy/lineup", "stack", *args])

    def ok(self, *args: str) -> bool:
        return self.stack(*args).returncode == 0

    # --- What is there -------------------------------------------------------------------

    def env(self) -> dict[str, str]:
        try:
            return env_values(self.env_file.read_text())
        except OSError:
            return {}

    def brick_on(self, name: str, env: dict[str, str] | None = None) -> bool:
        return BRICKS[name].file in compose_files(env if env is not None else self.env())

    def extra_on(self, name: str, env: dict[str, str] | None = None) -> bool:
        return name in extras_of(env if env is not None else self.env())

    def extra_download(self, name: str, env: dict[str, str]) -> int:
        """What adding ``name`` downloads: the image with it, unless built here or already
        that image, and what the part fetches at its first use."""
        extra = EXTRAS[name][1]
        if self.build:
            return extra
        now = variant(extras_of(env), env.get("SYSTEM_PACKAGES", ""))
        after = variant([*extras_of(env), name], env.get("SYSTEM_PACKAGES", ""))
        return extra + (FULL_VARIANT_MB if now == "" and after == "full" else 0)

    def extra_addable(self, name: str, env: dict[str, str]) -> bool:
        """Built here, or a published image has it with what is there already."""
        wanted = [*extras_of(env), name]
        return self.build or variant(wanted, env.get("SYSTEM_PACKAGES", "")) is not None

    def status(self) -> dict[str, Any]:
        env = self.env()
        return {
            "version": 1,
            "set_up": bool(env.get("AGENT_API_TOKEN")),
            "build": self.build,
            "bricks": {
                name: {"on": self.brick_on(name, env), "download_mb": brick.download_mb}
                for name, brick in BRICKS.items()
            },
            "extras": {
                name: {
                    "on": self.extra_on(name, env),
                    "download_mb": self.extra_download(name, env),
                    "addable": self.extra_addable(name, env),
                }
                for name in EXTRAS
            },
            "busy": self._busy.locked(),
            "job": self.job(),
            "jobs_left": max(0, JOBS_A_DAY - len(self.tries.recent())),
        }

    def job(self) -> dict[str, Any] | None:
        try:
            data = json.loads((self.state / JOB_FILE).read_text())
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def say(self, job: dict[str, Any], state: str, reason: str | None = None) -> None:
        job.update(
            state=state,
            reason=reason,
            at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.clock())),
        )
        job.setdefault("steps", []).append(state)
        write_root_file(self.state / JOB_FILE, json.dumps(job) + "\n", 0o600)
        detail = f"{job['kind']} {job['name']} {'on' if job['on'] else 'off'}"
        print(f"supervisor: {state} {detail}{' (' + reason + ')' if reason else ''}", flush=True)

    # --- Requests -------------------------------------------------------------------------

    def change(self, body: Any) -> dict[str, Any]:
        """``{"kind", "name", "on"}`` and nothing else, each from its list; the job started."""
        if not isinstance(body, dict) or set(body) != {"kind", "name", "on"}:
            raise Refused(400, "invalid", "a change is kind, name and on, nothing else")
        kind, name, on = body["kind"], body["name"], body["on"]
        if kind not in KINDS or not isinstance(on, bool) or not isinstance(name, str):
            raise Refused(400, "invalid", "kind is brick or extra, on is true or false")
        if name not in (BRICKS if kind == "brick" else EXTRAS):
            raise Refused(404, "unknown", f"{kind} {name[:40]!r}: not on the list")
        return self.start({"kind": kind, "name": name, "on": on})

    def restart(self, body: Any) -> dict[str, Any]:
        if body not in ({}, None):
            raise Refused(400, "invalid", "a restart takes nothing")
        return self.start({"kind": "stack", "name": "restart", "on": True})

    def start(self, asked: dict[str, Any]) -> dict[str, Any]:
        env = self.env()
        if not env.get("AGENT_API_TOKEN"):
            raise Refused(409, "not_set_up", "this server is not set up yet")
        if not self._busy.acquire(blocking=False):
            raise Refused(409, "busy", "a job is under way")
        try:
            if len(self.tries.recent()) >= JOBS_A_DAY:
                raise Refused(429, "limit", f"{JOBS_A_DAY} jobs in a day already")
            if asked["kind"] == "brick" and self.brick_on(asked["name"], env) == asked["on"]:
                raise Refused(409, "unchanged", "it is that way already")
            if asked["kind"] == "extra" and self.extra_on(asked["name"], env) == asked["on"]:
                raise Refused(409, "unchanged", "it is that way already")
            if (
                asked["kind"] == "extra"
                and asked["on"]
                and not self.extra_addable(asked["name"], env)
            ):
                raise Refused(409, "not_addable", "no published image has it with the rest")
            self.tries.add()
            job = {
                **asked,
                "id": secrets.token_hex(8),
                "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.clock())),
                "steps": [],
            }
            self.say(job, "preparing")
        except BaseException:
            self._busy.release()
            raise
        if self.background:
            threading.Thread(target=self._work, args=(job,), daemon=True).start()
        else:
            self._work(job)
        return job

    def _work(self, job: dict[str, Any]) -> None:
        try:
            with self.stack_lock():
                self.work(job)
        except BlockingIOError:
            self.say(job, "failed", "busy")
        except Exception as error:  # noqa: BLE001 (said, and the supervisor keeps serving)
            print(f"supervisor: {type(error).__name__}: {error}", flush=True)
            if job.get("state") not in FINAL:
                self.say(job, "broken", "unhealthy")
        finally:
            self._busy.release()

    @contextmanager
    def stack_lock(self) -> Iterator[None]:
        """The stack's lock, shared with the updates: never two at once."""
        fd = os.open(self.lock_file, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield
        finally:
            os.close(fd)

    # --- The work -------------------------------------------------------------------------

    def work(self, job: dict[str, Any]) -> str:
        before = self.env_file.read_text()
        env = env_values(before)
        if job["kind"] == "stack":
            return self.restart_stack(job)
        if job["kind"] == "brick":
            brick = BRICKS[job["name"]]
            new = self.brick_env(before, env, brick, job["on"])
            services = brick.services if job["on"] else ()
            if not job["on"]:
                # Its containers go while Compose still knows them.
                self.stack("rm", "--stop", "--force", *brick.services)
            pull = ["pull", "--quiet", *brick.services] if job["on"] else None
            build = ["build", *brick.services] if job["on"] else None
            module = None
        else:
            extras = [e for e in extras_of(env) if e != job["name"]]
            if job["on"]:
                extras.append(job["name"])
            new = with_values(before, {"EXTRAS": ",".join(extras or ["documents"])})
            pull = ["pull", "--quiet", "agent"]
            build = ["build", "agent"]
            services = ()
            module = EXTRAS[job["name"]][0] if job["on"] else None
        write_root_file(self.env_file, new, 0o600)
        if self.build and build is not None:
            self.say(job, "building")
            if not self.ok(*build):
                return self.back(job, before, "build")
        elif pull is not None:
            self.say(job, "pulling")
            if not self.ok(*pull):
                return self.back(job, before, "download")
        self.say(job, "starting")
        if not self.ok("up", "-d"):
            return self.back(job, before, "start")
        self.say(job, "checking")
        if not self.healthy(module=module, services=services):
            return self.back(job, before, "unhealthy")
        self.say(job, "done")
        return "done"

    def brick_env(self, text: str, env: dict[str, str], brick: Brick, on: bool) -> str:
        files = [f for f in compose_files(env) if f != brick.file]
        if on:
            files.append(brick.file)
        values = {"COMPOSE_PATH_SEPARATOR": ":", "COMPOSE_FILE": ":".join(ordered(files))}
        if on:
            # Made once and kept when it goes, so that it comes back as it was (the number
            # linked to WhatsApp).
            for name in brick.secrets:
                if not env.get(name):
                    values[name] = secrets.token_hex(32)
        return with_values(text, values)

    def back(self, job: dict[str, Any], before: str, reason: str) -> str:
        """.env and the stack as they were: the part's containers gone, the rest started."""
        if job["kind"] == "brick" and job["on"]:
            self.stack("rm", "--stop", "--force", *BRICKS[job["name"]].services)
        write_root_file(self.env_file, before, 0o600)
        if self.ok("up", "-d") and self.healthy():
            self.say(job, "rolled_back" if reason != "download" else "failed", reason)
            return job["state"]
        self.say(job, "broken", reason)
        return "broken"

    def restart_stack(self, job: dict[str, Any]) -> str:
        self.say(job, "starting")
        if not self.ok("up", "-d", "--force-recreate", "agent"):
            self.say(job, "broken", "start")
            return "broken"
        self.say(job, "checking")
        if not self.healthy():
            self.say(job, "broken", "unhealthy")
            return "broken"
        self.say(job, "done")
        return "done"

    def healthy(self, module: str | None = None, services: tuple[str, ...] = ()) -> bool:
        """The agent answers (and has ``module``), the part's services run, within the
        minutes."""
        deadline = self.clock() + self.minutes * 60
        while self.clock() < deadline:
            if self.ok("exec", "-T", "agent", "python", "-c", HEALTH):
                has = module is None or self.ok(
                    "exec", "-T", "agent", "python", "-c", f"import {module}"
                )
                if not has:
                    return False
                if not services:
                    return True
                running = self.stack("ps", "--status", "running", "--services")
                if running.returncode == 0 and set(services) <= set(running.stdout.split()):
                    return True
            self.sleep(10)
        return False

    # --- WhatsApp's number -----------------------------------------------------------------

    def learn_whatsapp_number(self) -> bool:
        """Once WhatsApp is linked from the app's QR code, its number is the chat the agent
        talks in: asked of WAHA every 30 seconds until known (deploy/setup_drop.py, Gates,
        does the same on the Hostinger path). True when it was learnt now."""
        env = self.env()
        if not self.brick_on("whatsapp", env) or env.get("WHATSAPP_CHAT_ID"):
            return False
        key = env.get("WAHA_API_KEY", "")
        port = env.get("WAHA_PORT", "3000")
        if not key or not port.isdigit() or self.clock() - self._asked_waha < 30:
            return False
        self._asked_waha = self.clock()
        request = urllib.request.Request(  # noqa: S310 (WAHA's port on this machine)
            f"http://127.0.0.1:{int(port)}/api/sessions/default/me", headers={"X-Api-Key": key}
        )
        try:
            with self.opener(request, timeout=5) as response:
                me = json.loads(response.read(4096) or b"null")
        except (OSError, ValueError):
            return False
        number = me.get("id") if isinstance(me, dict) else None
        if not isinstance(number, str) or not _WHATSAPP_ID.fullmatch(number):
            return False
        if not self._busy.acquire(blocking=False):
            return False
        try:
            with self.stack_lock():
                text = self.env_file.read_text()
                write_root_file(self.env_file, with_values(text, {"WHATSAPP_CHAT_ID": number}))
                self.ok("up", "-d", "agent")
        except BlockingIOError:
            return False
        finally:
            self._busy.release()
        print("supervisor: WhatsApp is linked: the agent talks in its own chat", flush=True)
        return True


# --- The socket --------------------------------------------------------------------------------


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "lineup-supervisor"
    protocol_version = "HTTP/1.1"
    server: Server

    def address_string(self) -> str:
        return "agent"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 (the base's name)
        return

    def reply(self, status: int, content: dict[str, Any]) -> None:
        data = json.dumps(content).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def handle_one(self, method: str) -> None:
        body = b""
        if self.headers.get("Transfer-Encoding"):
            self.reply(400, {"error": "invalid"})
            return
        length = self.headers.get("Content-Length") or "0"
        if not length.isdigit() or int(length) > MAX_BODY:
            self.reply(413, {"error": "too_large"})
            return
        if int(length):
            body = self.rfile.read(int(length))
        status, content = answer(
            self.server.supervisor, self.server.signatures, method, self.path, self.headers, body
        )
        self.reply(status, content)

    def do_GET(self) -> None:  # noqa: N802 (http.server's name)
        self.handle_one("GET")

    def do_POST(self) -> None:  # noqa: N802
        self.handle_one("POST")


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def __init__(self, path: Path, supervisor: Supervisor, signatures: Signatures) -> None:
        self.supervisor, self.signatures = supervisor, signatures
        if os.path.lexists(path):
            if not stat.S_ISSOCK(os.lstat(path).st_mode):
                raise ValueError(f"{path}: something else than a socket is there")
            path.unlink()
        super().__init__(str(path), Handler)


def answer(
    supervisor: Supervisor,
    signatures: Signatures,
    method: str,
    path: str,
    headers: Any,
    body: bytes,
) -> tuple[int, dict[str, Any]]:
    """One request: its signature first, then one of three calls; ``(status, content)``."""
    try:
        if len(body) > MAX_BODY:
            raise Refused(413, "too_large", "a body of a kilobyte at most")
        signatures.check(method, path, headers, body)
        if method == "GET" and path == "/v1/status":
            if body:
                raise Refused(400, "invalid", "a status takes no body")
            return 200, supervisor.status()
        if method == "POST" and path in ("/v1/change", "/v1/restart"):
            try:
                parsed = json.loads(body.decode()) if body else None
            except (UnicodeDecodeError, ValueError) as error:
                raise Refused(400, "invalid", "not JSON") from error
            if path == "/v1/change":
                return 202, {"job": supervisor.change(parsed)}
            return 202, {"job": supervisor.restart(parsed)}
        raise Refused(404, "not_found", "no such call")
    except Refused as error:
        print(f"supervisor: refused {method} {path[:60]!r}: {error}", flush=True)
        return error.status, {"error": error.code}


def serve(folder: Path, state: Path, key_file: Path, *, minutes: float, build: bool) -> None:
    agent = state / "agent"
    if not agent.is_dir() or agent.is_symlink():
        raise ValueError(f"{agent}: made by lineup start, root's and the agent's group's")
    supervisor = Supervisor(folder, state, minutes=minutes, build=build)
    signatures = Signatures(read_key(key_file))
    path = agent / SOCKET_NAME
    server = Server(path, supervisor, signatures)
    # The agent's group alone may connect; root alone answers.
    os.chown(path, 0, AGENT_GID)
    os.chmod(path, 0o660)
    print(f"supervisor: listening on {path}", flush=True)

    def watch() -> None:
        while True:
            try:
                supervisor.learn_whatsapp_number()
            except Exception as error:  # noqa: BLE001 (it keeps watching)
                print(f"supervisor: {type(error).__name__}: {error}", flush=True)
            time.sleep(10)

    threading.Thread(target=watch, daemon=True).start()
    server.serve_forever()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("what", choices=["serve"])
    parser.add_argument("--dir", type=Path, required=True, help="the clone (LINEUP_DIR)")
    parser.add_argument("--state", type=Path, required=True, help="the supervisor's folder")
    parser.add_argument("--key", type=Path, required=True, help="root's key file, mode 600")
    parser.add_argument("--minutes", type=float, default=5, help="for the agent to answer")
    parser.add_argument("--build", action="store_true", help="images built here (LINEUP_BUILD)")
    args = parser.parse_args(argv)
    socket.setdefaulttimeout(30)
    serve(args.dir, args.state, args.key, minutes=args.minutes, build=args.build)
    return 0


if __name__ == "__main__":
    sys.exit(main())
