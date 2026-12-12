"""Runs on a computer what the Lineup app sends to its Claude Code sessions.

The app sends a message to a session, or starts a new one; this runner asks the hub for
them through a channel it opens itself (a long poll, with a token of kind ``runner`` that
can read its own computer's queue and nothing else), runs Claude Code headless, relays its
permission prompts and questions to the app, and leaves the reply to the uploader
(session_upload.py, beside it), which sends the transcript as it always does.

Off until this computer says so (``session_remote.py on``, a local file the hub never
writes) and the app turns the computer on too. It starts sessions only in the folders
allowed here (``allow``), and continues only the sessions that worked in one of them.

Standard library only, Python 3.9 or later, macOS, Linux and Windows (Git Bash, with a
native Windows Python). docs/sessions.md and docs/hub-api.md §8.4 describe it.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from types import ModuleType
from typing import Any, Callable

VERSION = "1.0"
POLL_WAIT = 25
# A prompt waits 30 minutes on the hub; the hook waits a little longer, then denies.
PROMPT_WAIT = 31 * 60
PROGRESS_EVERY = 20.0
MAX_RUNS = 2
MAX_MINUTES = 120
MAX_DETAIL = 4_000
BACKOFF = (5.0, 15.0, 30.0, 60.0)
MODES = ("default", "acceptEdits", "plan")
COMMAND_ID = re.compile(r"rc_[0-9a-f]{16}")
PROMPT_ID = re.compile(r"rp_[0-9a-f]{16}")
RUN_ID = re.compile(r"[A-Za-z0-9-]{8,64}")
SESSION_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
REPO_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
BRANCH = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._/-]{0,199}")
# What Claude Code must not inherit from the shell that started the runner: a nested
# session marker, or a setting that would skip every permission prompt.
DROPPED_ENV = ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")


# --- The uploader, beside this script ----------------------------------------------------


def load_uploader(path: Path | None = None) -> ModuleType:
    """session_upload.py, loaded from its file (never from sys.path): its client, its
    files and its redaction are this runner's too."""
    path = path or Path(__file__).resolve().with_name("session_upload.py")
    spec = importlib.util.spec_from_file_location("session_upload", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"no uploader at {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("session_upload", module)
    spec.loader.exec_module(module)
    return module


su = load_uploader()


# --- Local files -------------------------------------------------------------------------


class Files:
    """The runner's files, beside the uploader's (``~/.claude/session-upload``)."""

    def __init__(self, paths: Any) -> None:
        self.paths = paths
        self.home: Path = paths.home

    @property
    def token(self) -> Path:
        return self.home / "runner-token"

    @property
    def config(self) -> Path:
        return self.home / "remote.json"

    @property
    def log(self) -> Path:
        return self.home / "remote.log"

    @property
    def runs(self) -> Path:
        return self.home / "remote-runs"

    @classmethod
    def default(cls, env: dict[str, str] | None = None) -> Files:
        return cls(su.Paths.default(env))


def load_config(files: Files) -> dict[str, Any]:
    config = su.read_json(files.config, {})
    if not isinstance(config, dict):
        config = {}
    repos = config.get("repos")
    config["repos"] = (
        {k: v for k, v in repos.items() if REPO_ID.fullmatch(str(k)) and isinstance(v, str)}
        if isinstance(repos, dict)
        else {}
    )
    config["enabled"] = config.get("enabled") is True
    if config.get("default") not in config["repos"]:
        config["default"] = next(iter(sorted(config["repos"])), None)
    return config


def save_config(files: Files, config: dict[str, Any]) -> None:
    su.private_dir(files.home)
    su.write_json(files.config, config)


def log(files: Files, message: str) -> None:
    try:
        su.private_dir(files.home)
        fd = os.open(str(files.log), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8", errors="replace") as fh:
            fh.write(f"{su.iso(time.time())} {su.safe_text(message)}\n")
    except OSError:
        pass


class Hub:
    """The runner's hub, only at the origin its token was paired with."""

    def __init__(self, url: str, token: str, machine: str) -> None:
        self.url, self.token, self.machine = url, token, machine

    def client(self, seconds: float = 40.0) -> Any:
        return su.Client(self.url, self.token, lambda: seconds)

    def call(self, method: str, path: str, body: Any = None, seconds: float = 40.0) -> Any:
        if isinstance(body, dict):
            body = {"machine": self.machine, **body}
        return self.client(seconds).call(method, path, body)


def hub_of(files: Files) -> Hub | None:
    config = load_config(files)
    try:
        lines = files.token.read_text(encoding="utf-8").split()
    except OSError:
        return None
    url = config.get("url")
    if len(lines) < 2 or not isinstance(url, str) or not config.get("machine"):
        return None
    url = su.check_url(url)
    if su.origin_of(url) != lines[1]:
        raise ValueError(f"the runner token was paired with {lines[1]}, not {su.origin_of(url)}")
    return Hub(url, lines[0], str(config["machine"]))


# --- Folders -----------------------------------------------------------------------------


def _real(path: str) -> str:
    return os.path.normcase(os.path.realpath(os.path.expanduser(path)))


def inside(path: str, folder: str) -> bool:
    """Whether ``path`` is ``folder`` or under it, links resolved."""
    real, root = _real(path), _real(folder)
    try:
        return os.path.commonpath([real, root]) == root
    except ValueError:
        return False


def allowed(config: dict[str, Any], path: str) -> bool:
    return any(inside(path, folder) for folder in config["repos"].values())


def offered(config: dict[str, Any]) -> list[dict[str, Any]]:
    default = config.get("default")
    return [{"id": name, "default": name == default} for name in sorted(config["repos"])]


def session_cwd(paths: Any, session_id: str) -> str | None:
    """The folder a session started in, from its transcript on this computer."""
    for transcript in paths.projects.glob(f"*/{session_id}.jsonl"):
        try:
            with transcript.open("rb") as fh:
                for count, raw in enumerate(fh):
                    if count > 500:
                        break
                    with contextlib.suppress(ValueError):
                        entry = json.loads(raw)
                        if isinstance(entry, dict) and isinstance(entry.get("cwd"), str):
                            return entry["cwd"]
        except OSError:
            continue
    return None


def valid_branch(name: str) -> bool:
    if not BRANCH.fullmatch(name) or ".." in name or "//" in name or name.endswith("/"):
        return False
    return not any(p.startswith(".") or p.endswith(".lock") or not p for p in name.split("/"))


def _git(repo: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(  # noqa: S603 (a list, no shell; every value checked)
        ["git", "-C", repo, *args],  # noqa: S607
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def worktree_for(repo: str, branch: str) -> str:
    """The folder to work on ``branch`` in: its worktree if it has one, else a new one under
    ``<repo>/.claude/worktrees/``, never the repo's own checkout switched under the user."""
    if not valid_branch(branch) or _git(repo, "check-ref-format", "--branch", branch).returncode:
        raise RuntimeError("not a plain branch name")
    listed = _git(repo, "worktree", "list", "--porcelain")
    if listed.returncode:
        raise RuntimeError("not a git repository")
    path = None
    for line in listed.stdout.splitlines():
        if line.startswith("worktree "):
            path = line[len("worktree ") :]
        elif line == f"branch refs/heads/{branch}" and path:
            return path
    target = str(Path(repo) / ".claude" / "worktrees" / ("lineup-" + branch.replace("/", "-")))
    if _git(repo, "show-ref", "--verify", "--quiet", f"refs/heads/{branch}").returncode == 0:
        added = _git(repo, "worktree", "add", target, branch)
    elif (
        _git(repo, "show-ref", "--verify", "--quiet", f"refs/remotes/origin/{branch}").returncode
        == 0
    ):
        added = _git(repo, "worktree", "add", "--track", "-b", branch, target, f"origin/{branch}")
    else:
        added = _git(repo, "worktree", "add", "-b", branch, target)
    if added.returncode:
        raise RuntimeError("git could not add a worktree: " + added.stderr.strip()[:200])
    return target


def open_in_a_terminal(paths: Any, session_id: str, own: set[int]) -> bool:
    """The session runs in a process this runner did not start (a terminal, an IDE)."""
    for record in paths.registry.glob("*.json"):
        data = su.read_json(record, {})
        if not isinstance(data, dict) or data.get("sessionId") != session_id:
            continue
        pid = data.get("pid")
        if su.alive(pid) and int(pid) not in own:
            return True
    return False


# --- One run -----------------------------------------------------------------------------


def _quote(value: str) -> str:
    if os.name == "nt":
        return '"' + value.replace("\\", "/").replace('"', "") + '"'
    return shlex.quote(value)


def hook_command(command_id: str, run_id: str, home: Path) -> str:
    """The PermissionRequest hook of one run: this script, asked about that run only, with
    the runner's own folder (its token and hub)."""
    script = str(Path(__file__).resolve())
    return " ".join(
        [
            _quote(sys.executable),
            "-I",
            _quote(script),
            "permission",
            "--command",
            command_id,
            "--run",
            run_id,
            "--home",
            _quote(str(home)),
        ]
    )


def claude_args(claude: str, command: dict[str, Any], settings_file: Path) -> list[str]:
    """The command line: fixed flags and checked values only. The user's text goes on
    stdin, never here, so nothing they type is read as an option or by a shell."""
    mode = command["permission_mode"]
    if mode not in MODES:
        raise RuntimeError(f"permission mode {mode!r} refused")
    session_id = command["session_id"]
    if not SESSION_ID.fullmatch(session_id):
        raise RuntimeError("not a session id")
    args = [claude, "-p", "--output-format", "stream-json", "--verbose"]
    args += ["--permission-mode", mode, "--settings", str(settings_file)]
    args += ["--resume", session_id] if command["kind"] == "send" else ["--session-id", session_id]
    return args


class Run:
    """One command running: its Claude Code process, watched until it ends."""

    def __init__(self, runner: Runner, command: dict[str, Any], run_id: str) -> None:
        self.runner, self.command, self.run_id = runner, command, run_id
        self.process: subprocess.Popen | None = None
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._main, daemon=True)

    @property
    def id(self) -> str:
        return self.command["id"]

    def start(self) -> None:
        self.thread.start()

    def _event(
        self, name: str, detail: str | None = None, rights: dict[str, Any] | None = None
    ) -> bool:
        """Tells the hub; answers whether the app asked to stop."""
        body: dict[str, Any] = {"run_id": self.run_id, "event": name}
        if detail:
            body["detail"] = su.clean_line(detail, 500)
        if rights is not None:
            body["rights"] = rights
        try:
            answer = self.runner.hub.call(
                "POST", f"/sessions/remote/runner/commands/{self.id}/events", body
            )
        except (su.HubError, su.Unreachable) as error:
            log(self.runner.files, f"{self.id}: event {name}: {error}")
            return False
        return bool(answer.get("stop"))

    def folder(self) -> str:
        config, command = self.runner.config, self.command
        if command["kind"] == "send":
            cwd = session_cwd(self.runner.paths, command["session_id"])
            if cwd is None:
                raise RuntimeError("this session's transcript is not on this computer")
            if not os.path.isdir(cwd) or not allowed(config, cwd):
                raise RuntimeError("this session worked outside the folders allowed here")
            return cwd
        repo = command.get("repo") or config.get("default")
        if not isinstance(repo, str) or repo not in config["repos"]:
            raise RuntimeError("this folder is not allowed here")
        folder = config["repos"][repo]
        if not os.path.isdir(folder):
            raise RuntimeError("this folder is gone")
        branch = command.get("branch")
        if branch:
            folder = worktree_for(folder, branch)
            if not allowed(config, folder):
                raise RuntimeError("that branch's worktree is outside the folders allowed here")
        return folder

    def _main(self) -> None:
        files = self.runner.files
        settings_file = files.runs / f"{self.id}.settings.json"
        errors_file = files.runs / f"{self.id}.stderr"
        try:
            cwd = self.folder()
            su.private_dir(files.runs)
            hooks = {
                "PermissionRequest": [
                    {
                        "matcher": "*",
                        "hooks": [
                            {
                                "type": "command",
                                "command": hook_command(self.id, self.run_id, files.home),
                                "timeout": PROMPT_WAIT + 60,
                            }
                        ],
                    }
                ]
            }
            su.write_json(settings_file, {"hooks": hooks})
            args = claude_args(self.runner.claude, self.command, settings_file)
            # The rights the session gets from its folder, for the app's page about them.
            rights = rights_of(
                cwd, self.runner.config, self.command["permission_mode"], {"hooks": hooks}
            )
            if self._event("started", rights=rights):
                self.stop.set()
            env = run_env(os.environ)
            fd = os.open(str(errors_file), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as errors:
                self.process = subprocess.Popen(  # noqa: S603 (claude_args: checked values)
                    args,
                    cwd=cwd,
                    env=env,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=errors,
                    **spawn_options(),
                )
                outcome = self._watch(self.process)
            if outcome == "done":
                self._finish("done", None)
            elif outcome == "canceled":
                self._finish("canceled", "Stopped from the app.")
            else:
                self._finish("failed", outcome or self._stderr_tail(errors_file))
        except Exception as error:  # noqa: BLE001 (any failure ends the run, told to the app)
            log(files, f"{self.id}: {type(error).__name__}: {error}")
            self._finish("failed", str(error))
        finally:
            for path in (settings_file, errors_file):
                with contextlib.suppress(OSError):
                    path.unlink()

    def _watch(self, process: subprocess.Popen) -> str | None:
        """Feeds the text, reads the events, tells the hub how it goes; ``done``,
        ``canceled``, or what went wrong."""
        assert process.stdin is not None and process.stdout is not None
        text = str(self.command.get("text") or "")
        try:
            process.stdin.write(text.encode("utf-8", "replace"))
            process.stdin.close()
        except OSError:
            pass
        result: dict[str, Any] = {}
        reader = threading.Thread(target=_read_events, args=(process.stdout, result), daemon=True)
        reader.start()
        deadline = time.monotonic() + 60 * self.runner.max_minutes
        last = time.monotonic()
        while process.poll() is None:
            time.sleep(0.5)
            if self.stop.is_set():
                _end(process)
                return "canceled"
            if time.monotonic() > deadline:
                _end(process)
                return f"stopped after {self.runner.max_minutes} minutes"
            if time.monotonic() - last >= PROGRESS_EVERY:
                last = time.monotonic()
                self.runner.upload()
                if self._event("progress"):
                    self.stop.set()
        reader.join(5)
        if process.returncode == 0 and not result.get("is_error"):
            return "done"
        subtype = result.get("subtype")
        return f"Claude Code ended: {subtype}" if subtype else None

    def _stderr_tail(self, path: Path) -> str:
        try:
            raw = path.read_bytes()[-2000:]
        except OSError:
            return "Claude Code failed"
        lines = [line for line in raw.decode("utf-8", "replace").splitlines() if line.strip()]
        return su.clean_line(lines[-1], 300) if lines else "Claude Code failed"

    def _finish(self, state: str, detail: str | None) -> None:
        self.runner.upload()
        self._event(state, detail)


def _read_events(stream: Any, result: dict[str, Any]) -> None:
    """Claude Code's stream-json: only the final result is kept (no text is read here; the
    transcript carries it)."""
    for raw in stream:
        with contextlib.suppress(ValueError):
            event = json.loads(raw)
            if isinstance(event, dict) and event.get("type") == "result":
                result.clear()
                result.update(
                    {"is_error": event.get("is_error") is True, "subtype": event.get("subtype")}
                )


MAX_RULES = 200
MAX_HOOKS = 50
RIGHTS_FILES = (("project", ".claude/settings.json"), ("local", ".claude/settings.local.json"))
PERMISSION_KINDS = ("allow", "ask", "deny")


def _settings_folder(cwd: str, config: dict[str, Any]) -> str:
    """Where the run's project settings sit: the first folder from ``cwd`` up to the allowed
    folder holding it that has a ``.claude`` folder, else ``cwd``."""
    roots = [folder for folder in config["repos"].values() if inside(cwd, folder)]
    root = _real(max(roots, key=len)) if roots else _real(cwd)
    here = Path(os.path.realpath(cwd))
    while True:
        if (here / ".claude").is_dir():
            return str(here)
        if os.path.normcase(str(here)) == root or here.parent == here:
            return cwd
        here = here.parent


def rights_of(
    cwd: str, config: dict[str, Any], mode: str, run_settings: dict[str, Any]
) -> dict[str, Any]:
    """What the run may do and what runs by itself in it, from the files Claude Code reads
    there (the project's settings and the local ones) and the runner's own settings for the
    run, each line with the file it comes from. Redacted, bounded."""
    folder = Path(_settings_folder(cwd, config))
    sources: list[tuple[str, str, Any]] = []
    files = []
    for source, name in RIGHTS_FILES:
        data = su.read_json(folder / name, None)
        found = isinstance(data, dict)
        files.append({"source": source, "path": name, "found": found})
        if found:
            sources.append((source, name, data))
    files.append({"source": "runner", "path": "this run's settings", "found": True})
    sources.append(("runner", "", run_settings))
    rights: dict[str, Any] = {
        "permission_mode": mode,
        "default_mode": None,
        "permissions": [],
        "hooks": [],
        "files": files,
        "truncated": False,
    }
    for source, _, data in sources:
        permissions = data.get("permissions")
        if isinstance(permissions, dict):
            default = permissions.get("defaultMode")
            if isinstance(default, str):
                rights["default_mode"] = {"value": su.clean_line(default, 40), "source": source}
            for kind in PERMISSION_KINDS:
                rules = permissions.get(kind)
                for rule in rules if isinstance(rules, list) else []:
                    if not isinstance(rule, str):
                        continue
                    if len(rights["permissions"]) >= MAX_RULES:
                        rights["truncated"] = True
                        break
                    entry = {"kind": kind, "rule": su.clean_line(rule, 300), "source": source}
                    rights["permissions"].append(entry)
        hooks = data.get("hooks")
        for event, groups in hooks.items() if isinstance(hooks, dict) else []:
            for group in groups if isinstance(groups, list) else []:
                if not isinstance(group, dict):
                    continue
                matcher = group.get("matcher")
                for hook in group.get("hooks") or []:
                    if not isinstance(hook, dict):
                        continue
                    if len(rights["hooks"]) >= MAX_HOOKS:
                        rights["truncated"] = True
                        break
                    kind = str(hook.get("type") or "command")
                    what = hook.get("command") or hook.get("url") or hook.get("prompt") or ""
                    rights["hooks"].append(
                        {
                            "event": su.clean_line(str(event), 60),
                            "matcher": su.clean_line(matcher, 200)
                            if isinstance(matcher, str) and matcher
                            else None,
                            "type": su.clean_line(kind, 20),
                            "command": su.clean_line(str(what), 500),
                            "source": source,
                        }
                    )
    return rights


def run_env(environ: Any) -> dict[str, str]:
    """The run's environment: the runner's, less what it must not inherit, and the mark the
    coder's own permission hook reads to leave this run's prompts to the runner's hook."""
    env = {k: v for k, v in environ.items() if k not in DROPPED_ENV}
    env["LINEUP_RUNNER"] = "1"
    return env


def _windows(windows: bool | None) -> bool:
    return os.name == "nt" if windows is None else windows


def spawn_options(windows: bool | None = None) -> dict[str, Any]:
    """Claude Code in a process group of its own, so stopping it stops what it started
    (node under claude.cmd on Windows, the commands it runs everywhere)."""
    if _windows(windows):
        return {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200)}
    return {"start_new_session": True}


def stop_command(pid: int) -> list[str]:
    """Windows: the whole tree, cmd.exe and the node it started."""
    return ["taskkill", "/T", "/F", "/PID", str(int(pid))]


def _end(process: subprocess.Popen, windows: bool | None = None) -> None:
    if _windows(windows):
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            subprocess.run(  # noqa: S603 (a fixed command and a process id)
                stop_command(process.pid),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=30,
                check=False,
            )
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(10)
        return
    signal_group(process.pid, signal.SIGTERM)
    try:
        process.wait(10)
    except subprocess.TimeoutExpired:
        signal_group(process.pid, getattr(signal, "SIGKILL", signal.SIGTERM))
        process.kill()


def signal_group(pid: int, sig: int) -> None:
    with contextlib.suppress(OSError):
        os.killpg(pid, sig)


def find_claude(name: str, path: str | None = None, windows: bool | None = None) -> str:
    """Claude Code's program: on Windows ``claude.exe`` before a ``claude.cmd`` wrapper,
    which a stop would not reach through."""
    if _windows(windows) and not name.lower().endswith(".exe"):
        stem = name[:-4] if name.lower().endswith((".cmd", ".bat")) else name
        exe = shutil.which(stem + ".exe", path=path)
        if exe:
            return exe
    return shutil.which(name, path=path) or name


# --- The loop ----------------------------------------------------------------------------


class Runner:
    def __init__(
        self,
        files: Files,
        hub: Hub,
        config: dict[str, Any],
        claude: str | None = None,
        uploader: Callable[[], None] | None = None,
    ) -> None:
        self.files, self.hub, self.config = files, hub, config
        self.paths = files.paths
        self.claude = claude or find_claude(str(config.get("claude") or "claude"))
        self.max_runs = int(config.get("max_runs") or MAX_RUNS)
        self.max_minutes = int(config.get("max_minutes") or MAX_MINUTES)
        self.runs: dict[str, Run] = {}
        self.held: dict[str, str] = {}
        self._uploader = uploader

    def upload(self) -> None:
        """The reply on its way: the uploader sends what the transcript gained."""
        if self._uploader is not None:
            self._uploader()
            return
        script = Path(su.__file__)
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            subprocess.run(  # noqa: S603 (this Python, the uploader beside this script)
                [sys.executable, "-I", str(script), "upload", "--budget", "8"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=20,
                check=False,
            )

    def report(self, wait: int, computer: str = "on") -> dict[str, Any]:
        return {
            "computer": computer,
            "repos": offered(self.config),
            "version": VERSION,
            "coder": bool(self.config.get("coder")) or self.config.get("machine") == "coder",
            "running": sorted(self.runs),
            "held": dict(self.held),
            "wait": wait,
        }

    def _own_pids(self) -> set[int]:
        return {run.process.pid for run in self.runs.values() if run.process is not None}

    def step(self, wait: int = POLL_WAIT) -> dict[str, Any]:
        """One poll: stops what the app asked to stop, then claims and starts what waits,
        as far as this computer can take it now."""
        for command_id in [k for k, run in self.runs.items() if not run.thread.is_alive()]:
            del self.runs[command_id]
        answer = self.hub.call(
            "POST", "/sessions/remote/runner/poll", self.report(wait), seconds=wait + 15
        )
        for command_id in answer.get("stop") or []:
            run = self.runs.get(command_id)
            if run is not None:
                run.stop.set()
        self.held = {}
        busy_sessions = {run.command["session_id"] for run in self.runs.values()}
        for command in answer.get("commands") or []:
            if not _sane(command):
                log(self.files, f"skipped a command of an unknown shape: {command.get('id')}")
                continue
            if command["session_id"] in busy_sessions or len(self.runs) >= self.max_runs:
                self.held[command["id"]] = "busy"
                continue
            if command["kind"] == "send" and open_in_a_terminal(
                self.paths, command["session_id"], self._own_pids()
            ):
                self.held[command["id"]] = "open_in_terminal"
                continue
            run_id = str(uuid.uuid4())
            try:
                claimed = self.hub.call(
                    "POST",
                    f"/sessions/remote/runner/commands/{command['id']}/claim",
                    {"run_id": run_id},
                )["command"]
            except (su.HubError, KeyError, TypeError) as error:
                log(self.files, f"{command['id']}: not claimed: {error}")
                continue
            if not _sane(claimed) or claimed["id"] != command["id"]:
                continue
            run = Run(self, claimed, run_id)
            self.runs[run.id] = run
            busy_sessions.add(claimed["session_id"])
            run.start()
        return answer


def _sane(command: Any) -> bool:
    """A command as the hub sends it; anything else is never run."""
    if not isinstance(command, dict):
        return False
    repo, branch = command.get("repo"), command.get("branch")
    return (
        isinstance(command.get("id"), str)
        and bool(COMMAND_ID.fullmatch(command["id"]))
        and command.get("kind") in ("send", "start")
        and isinstance(command.get("session_id"), str)
        and bool(SESSION_ID.fullmatch(command["session_id"]))
        and command.get("permission_mode") in MODES
        and isinstance(command.get("text"), str)
        and bool(command["text"].strip())
        and (repo is None or (isinstance(repo, str) and bool(REPO_ID.fullmatch(repo))))
        and (branch is None or (isinstance(branch, str) and valid_branch(branch)))
    )


def run_loop(files: Files, once: bool = False) -> int:
    """Asks the hub for work until stopped. Turned off here, or not paired, it asks nothing
    and looks again every minute."""
    failures = 0
    runner: Runner | None = None
    while True:
        config = load_config(files)
        try:
            hub = hub_of(files)
        except ValueError as error:
            log(files, f"run: {error}")
            hub = None
        if not config["enabled"] or hub is None:
            if once:
                return 1
            time.sleep(60)
            continue
        if runner is None or runner.hub.token != hub.token:
            runner = Runner(files, hub, config)
        runner.config = config
        try:
            runner.step(0 if once else POLL_WAIT)
            failures = 0
        except (su.HubError, su.Unreachable) as error:
            log(files, f"poll: {error}")
            if once:
                return 1
            time.sleep(BACKOFF[min(failures, len(BACKOFF) - 1)])
            failures += 1
        if once:
            for run in list(runner.runs.values()):
                run.thread.join()
            return 0


# --- The PermissionRequest hook ----------------------------------------------------------


def _label(tool: str, tool_input: dict[str, Any]) -> str:
    for key in ("description", "file_path", "notebook_path", "path", "pattern", "url"):
        value = tool_input.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip().splitlines()[0]
    command = tool_input.get("command")
    if isinstance(command, str) and command.strip():
        return command.strip().splitlines()[0]
    return tool


def _detail(tool: str, tool_input: dict[str, Any]) -> str:
    if isinstance(tool_input.get("command"), str):
        return tool_input["command"]
    if tool in ("Edit", "MultiEdit", "Write", "NotebookEdit"):
        parts = [str(tool_input.get("file_path") or tool_input.get("notebook_path") or "")]
        for key in ("old_string", "new_string", "content", "new_source"):
            if isinstance(tool_input.get(key), str):
                parts.append(f"{key}:\n{tool_input[key]}")
        return "\n".join(parts)
    return json.dumps(tool_input, ensure_ascii=False, indent=1)


def asked_questions(tool_input: dict[str, Any]) -> list[dict[str, Any]]:
    """The questions of an AskUserQuestion call as Claude wrote them, in order: the app
    sees them redacted, and its answers go back under these texts, by position."""
    raw = tool_input.get("questions")
    if not isinstance(raw, list):
        return []
    return [q for q in raw[:4] if isinstance(q, dict) and isinstance(q.get("question"), str)]


def prompt_of(request: dict[str, Any]) -> dict[str, Any]:
    """What the app shows of a permission request, redacted here first."""
    tool = str(request.get("tool_name") or "")
    tool_input = request.get("tool_input")
    tool_input = tool_input if isinstance(tool_input, dict) else {}
    if tool == "AskUserQuestion":
        questions = []
        for q in asked_questions(tool_input):
            options = [
                {
                    "label": su.clean_line(o["label"], 200),
                    "description": su.clean_line(o["description"], 500)
                    if isinstance(o.get("description"), str)
                    else None,
                }
                for o in (q.get("options") or [])[:10]
                if isinstance(o, dict) and isinstance(o.get("label"), str)
            ]
            header = q.get("header")
            questions.append(
                {
                    "question": su.clean_line(q["question"], 1000),
                    "header": su.clean_line(header, 60) if isinstance(header, str) else None,
                    "multi_select": q.get("multiSelect") is True,
                    "options": options,
                }
            )
        if questions:
            return {"kind": "question", "tool": tool, "summary": None, "questions": questions}
    if tool == "ExitPlanMode":
        plan = tool_input.get("plan")
        return {
            "kind": "plan",
            "tool": tool,
            "summary": "Plan",
            "detail": su.clean(plan, MAX_DETAIL) if isinstance(plan, str) else None,
        }
    return {
        "kind": "permission",
        "tool": su.clean_line(tool, 100),
        "summary": su.clean_line(_label(tool, tool_input), 200),
        "detail": su.clean(_detail(tool, tool_input), MAX_DETAIL),
    }


def decision_of(
    request: dict[str, Any], sent: dict[str, Any], prompt: dict[str, Any] | None
) -> dict[str, Any]:
    """The hook's answer to Claude Code: the user's allow (with their answers for a
    question), else a deny that says why."""
    tool_input = request.get("tool_input") if isinstance(request.get("tool_input"), dict) else {}
    if not prompt or prompt.get("state") != "answered" or prompt.get("decision") != "allow":
        if prompt and prompt.get("state") == "answered":
            message = prompt.get("message") or "The user said no from Lineup."
        else:
            message = "No answer from the user in Lineup in time."
        decision: dict[str, Any] = {"behavior": "deny", "message": str(message)}
    else:
        decision = {"behavior": "allow"}
        if sent["kind"] == "question":
            answers = prompt.get("answers") if isinstance(prompt.get("answers"), dict) else {}
            given = {}
            shown = prompt.get("questions") or []
            for original, asked in zip(asked_questions(tool_input), shown):
                value = answers.get(asked.get("question")) if isinstance(asked, dict) else None
                if isinstance(value, list):
                    value = ", ".join(str(v) for v in value)
                if isinstance(value, str):
                    given[original["question"]] = value
            decision["updatedInput"] = {**tool_input, "answers": given}
        elif sent["kind"] == "plan":
            decision["updatedInput"] = tool_input
    return {"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": decision}}


def permission(files: Files, command_id: str, run_id: str, stdin: Any = None) -> dict[str, Any]:
    """Asks the app, waits for its answer, and always answers Claude Code: a deny when
    anything goes wrong, so nothing is allowed that the user did not allow."""
    try:
        request = json.loads((stdin or sys.stdin).read() or "{}")
    except ValueError:
        request = {}
    request = request if isinstance(request, dict) else {}
    sent = prompt_of(request)
    prompt = None
    try:
        hub = hub_of(files)
        if hub is None or not COMMAND_ID.fullmatch(command_id) or not RUN_ID.fullmatch(run_id):
            raise ValueError("not paired")
        asked = hub.call(
            "POST",
            f"/sessions/remote/runner/commands/{command_id}/prompts",
            {"run_id": run_id, **sent},
        )["prompt"]
        prompt_id = str(asked.get("id"))
        if not PROMPT_ID.fullmatch(prompt_id):
            raise ValueError("the hub answered no prompt id")
        deadline = time.monotonic() + PROMPT_WAIT
        prompt = asked
        while prompt.get("state") == "pending" and time.monotonic() < deadline:
            try:
                prompt = hub.call(
                    "GET",
                    f"/sessions/remote/runner/prompts/{prompt_id}?wait={POLL_WAIT}",
                    seconds=POLL_WAIT + 15,
                )["prompt"]
            except su.Unreachable:
                time.sleep(5)
        if sent["kind"] == "question":
            prompt.setdefault("questions", asked.get("questions"))
    except (su.HubError, su.Unreachable, ValueError, KeyError, TypeError) as error:
        log(files, f"permission {command_id}: {error}")
        prompt = None
    return decision_of(request, sent, prompt)


# --- Commands ----------------------------------------------------------------------------


def pair(files: Files, url: str, code: str, name: str | None, machine: str | None) -> str:
    base = su.check_url(url)
    machine = machine or su.machine_name(files.paths, su.read_json(files.paths.config, {}) or {})
    body = {
        "code": code.strip(),
        "name": (name or f"{machine} runner")[:60],
        "platform": su.platform_name(),
        "machine": machine,
        "app_version": f"session-remote {VERSION}",
    }
    answer = su.Client(base).call("POST", "/devices/pair", body)
    token = str(answer.get("token") or "")
    if not token:
        raise su.HubError(502, "upstream", "the Hub answered without a token")
    su.write_private(files.token, f"{token}\n{su.origin_of(base)}\n")
    config = load_config(files)
    config.update({"url": base, "machine": machine})
    device = answer.get("device")
    if isinstance(device, dict):
        config["device_id"] = device.get("id")
    save_config(files, config)
    return machine


def tell_hub(files: Files) -> str:
    """This computer's own switch, said to the hub once (on or off)."""
    try:
        hub = hub_of(files)
    except ValueError as error:
        return f"not told to the hub: {error}"
    if hub is None:
        return "not paired yet: the hub hears of it once paired"
    config = load_config(files)
    computer = "on" if config["enabled"] else "off"
    runner = Runner(files, hub, config)
    body = runner.report(0, computer)
    # What runs is the loop's to say: a switch said by hand lists nothing of it.
    body.pop("running")
    body.pop("held")
    if computer == "off":
        body["repos"] = []
    try:
        answer = hub.call("POST", "/sessions/remote/runner/poll", body)
    except (su.HubError, su.Unreachable) as error:
        return f"not told to the hub: {error}"
    if computer == "on" and not answer.get("enabled"):
        return "told to the hub; now turn this computer on in the app (Sessions)"
    return "told to the hub"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="session_remote", description="Run on this computer what Lineup sends to sessions."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    pa = commands.add_parser("pair", help="store this computer's runner token")
    pa.add_argument("--url", required=True)
    pa.add_argument("--code", required=True)
    pa.add_argument("--name")
    pa.add_argument("--machine")
    commands.add_parser("on", help="let the app drive sessions on this computer")
    commands.add_parser("off", help="refuse everything the app sends")
    al = commands.add_parser("allow", help="a folder the app may start sessions in")
    al.add_argument("folder")
    al.add_argument("--name", help="the name the app shows (default: the folder's)")
    al.add_argument("--default", action="store_true", help="where a start without a repo goes")
    di = commands.add_parser("disallow", help="take a folder back")
    di.add_argument("name")
    commands.add_parser("status", help="the switch, the folders, the hub")
    ru = commands.add_parser("run", help="ask the hub for work (a service, or --once)")
    ru.add_argument("--once", action="store_true")
    pe = commands.add_parser("permission", help="Claude Code's PermissionRequest hook")
    pe.add_argument("--command", dest="command_id", required=True)
    pe.add_argument("--run", required=True)
    pe.add_argument("--home", help="the runner's folder, as the runner wrote it")
    return parser


def main(argv: list[str] | None = None, files: Files | None = None) -> int:
    args = _parser().parse_args(argv)
    files = files or Files.default()
    if args.command == "permission":
        if args.home:
            paths = files.paths
            files = Files(su.Paths(claude=paths.claude, home=Path(args.home), sync=paths.sync))
        print(json.dumps(permission(files, args.command_id, args.run)))
        return 0
    if args.command == "pair":
        try:
            machine = pair(files, args.url, args.code, args.name, args.machine)
        except ValueError as error:
            print(f"Address refused: {error}.", file=sys.stderr)
            return 2
        except (su.HubError, su.Unreachable) as error:
            print(f"Pairing refused: {error}.", file=sys.stderr)
            return 1
        print(f"Paired as {machine}. Still off here: run 'on' and 'allow' when you want it.")
        return 0
    config = load_config(files)
    if args.command in ("on", "off"):
        config["enabled"] = args.command == "on"
        save_config(files, config)
        print(f"Sessions from Lineup: {args.command} on this computer ({tell_hub(files)}).")
        return 0
    if args.command == "allow":
        folder = os.path.realpath(os.path.expanduser(args.folder))
        if not os.path.isdir(folder):
            print(f"No such folder: {folder}", file=sys.stderr)
            return 2
        name = args.name or os.path.basename(folder.rstrip("/\\"))
        if not REPO_ID.fullmatch(name):
            print("The name is letters, digits and . _ - (give one with --name).", file=sys.stderr)
            return 2
        config["repos"][name] = folder
        if args.default or not config.get("default"):
            config["default"] = name
        save_config(files, config)
        print(f"Allowed: {name} = {folder}")
        return 0
    if args.command == "disallow":
        if config["repos"].pop(args.name, None) is None:
            print(f"Not allowed already: {args.name}", file=sys.stderr)
            return 1
        if config.get("default") == args.name:
            config["default"] = next(iter(sorted(config["repos"])), None)
        save_config(files, config)
        print(f"Taken back: {args.name}")
        return 0
    if args.command == "status":
        print(render_status(files, config))
        return 0
    return run_loop(files, once=args.once)


def render_status(files: Files, config: dict[str, Any]) -> str:
    try:
        hub = hub_of(files)
        where = hub.url if hub else "not paired · run 'pair'"
    except ValueError as error:
        where = f"refused: {error}"
    lines = [
        f"Sessions from Lineup · {config.get('machine') or 'not paired'}",
        "",
        f"  On this computer  {'on' if config['enabled'] else 'off · run on'}",
        f"  Hub               {where}",
        "  Folders           " + (", ".join(sorted(config["repos"])) or "none · run allow"),
        f"  Default           {config.get('default') or '-'}",
        f"  Log               {files.log}",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
