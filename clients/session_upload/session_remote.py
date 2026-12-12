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
import base64
import binascii
import contextlib
import hashlib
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

VERSION = "1.1"
POLL_WAIT = 25
# A Claude Code process stays this long after its last turn, for a follow-up.
KEEP_ALIVE = 180.0
MAX_IMAGES = 4
MAX_IMAGE_BYTES = 3_750_000
IMAGE_TYPES = ("image/png", "image/jpeg", "image/gif", "image/webp")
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
MESSAGE_UUID = SESSION_ID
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


def hook_command(command_id: str, run_id: str, home: Path, live: str | None = None) -> str:
    """The PermissionRequest hook of one Claude Code process: this script, with the
    runner's own folder (its token and hub). ``live`` names the process's state file, which
    says the command whose turn runs; ``--command`` and ``--run`` are its first one."""
    script = str(Path(__file__).resolve())
    parts = [
        _quote(sys.executable),
        "-I",
        _quote(script),
        "permission",
        "--command",
        command_id,
        "--run",
        run_id,
    ]
    if live is not None:
        parts += ["--live", live]
    return " ".join([*parts, "--home", _quote(str(home))])


def claude_args(
    claude: str, command: dict[str, Any], settings_file: Path, resume: bool | None = None
) -> list[str]:
    """The command line: fixed flags and checked values only. The user's messages go on
    stdin as stream-json lines, never here, so nothing they type is read as an option or
    by a shell. ``resume`` continues the session (a send, or a start whose transcript is
    already here after a restart)."""
    mode = command["permission_mode"]
    if mode not in MODES:
        raise RuntimeError(f"permission mode {mode!r} refused")
    session_id = command["session_id"]
    if not SESSION_ID.fullmatch(session_id):
        raise RuntimeError("not a session id")
    resume = command["kind"] == "send" if resume is None else resume
    args = [claude, "-p", "--input-format", "stream-json", "--output-format", "stream-json"]
    args += ["--verbose", "--replay-user-messages", "--include-partial-messages"]
    # A host that answers prompts: without it a headless run drops AskUserQuestion and
    # ExitPlanMode. The run's PermissionRequest hook answers every prompt first (and denies
    # on any failure), so nothing waits on this stdin for an answer.
    args += ["--permission-prompt-tool", "stdio"]
    args += ["--permission-mode", mode, "--settings", str(settings_file)]
    args += ["--resume", session_id] if resume else ["--session-id", session_id]
    return args


# --- What goes in on stdin ---------------------------------------------------------------


def image_type(data: bytes) -> str | None:
    """The image type its first bytes say, whatever the hub declared."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def images_of(command: dict[str, Any]) -> list[dict[str, Any]]:
    """The command's images as Claude's image blocks, each checked again here: base64, a
    PNG, JPEG, GIF or WebP by its own bytes, within the size cap."""
    raw = command.get("attachments") or []
    if not isinstance(raw, list) or len(raw) > MAX_IMAGES:
        raise RuntimeError("too many images")
    blocks = []
    for item in raw:
        if not isinstance(item, dict) or item.get("type") != "image":
            raise RuntimeError("an attachment that is not an image")
        data = item.get("data")
        if not isinstance(data, str) or len(data) > (MAX_IMAGE_BYTES // 3 + 1) * 4:
            raise RuntimeError("an image without its data, or too large")
        try:
            decoded = base64.b64decode(data, validate=True)
        except (binascii.Error, ValueError):
            raise RuntimeError("an image that is not base64") from None
        kind = image_type(decoded)
        if not decoded or len(decoded) > MAX_IMAGE_BYTES or kind is None:
            raise RuntimeError("an image of an unknown type, or too large")
        if kind != item.get("media_type"):
            raise RuntimeError("an image whose bytes are not the type it says")
        blocks.append(
            {"type": "image", "source": {"type": "base64", "media_type": kind, "data": data}}
        )
    return blocks


def user_line(session_id: str, message_uuid: str, text: str, images: list[dict[str, Any]]) -> bytes:
    """One user message of Claude Code's stream-json input, under the command's uuid: the
    transcript keeps that uuid, which is how a restarted runner tells it was taken."""
    content: list[dict[str, Any]] = [{"type": "text", "text": text}, *images]
    message = {
        "type": "user",
        "message": {"role": "user", "content": content},
        "parent_tool_use_id": None,
        "session_id": session_id,
        "uuid": message_uuid,
    }
    return json.dumps(message).encode("ascii") + b"\n"


def interrupt_line(request_id: str) -> bytes:
    """The control request that ends the turn under way (what the Agent SDK's
    ``interrupt()`` sends); the messages written after it start the next turn."""
    request = {
        "type": "control_request",
        "request_id": request_id,
        "request": {"subtype": "interrupt"},
    }
    return json.dumps(request).encode("ascii") + b"\n"


def taken_in_transcript(paths: Any, session_id: str, message_uuid: str) -> bool:
    """Whether the session's transcript on this computer holds the user message written
    under ``message_uuid``: Claude took it, so it is never sent again."""
    if not SESSION_ID.fullmatch(session_id) or not MESSAGE_UUID.fullmatch(message_uuid):
        return False
    needle = message_uuid.encode("ascii")
    for transcript in paths.projects.glob(f"*/{session_id}.jsonl"):
        try:
            with transcript.open("rb") as fh:
                for raw in fh:
                    if needle not in raw:
                        continue
                    with contextlib.suppress(ValueError):
                        entry = json.loads(raw)
                        if not isinstance(entry, dict) or entry.get("type") != "user":
                            continue
                        if entry.get("uuid") == message_uuid:
                            return True
                        # A message whose turn was interrupted before it ran is listed as
                        # dropped by the interruption's own entry: Claude had it too.
                        dropped = entry.get("droppedPromptUuids")
                        if isinstance(dropped, list) and message_uuid in dropped:
                            return True
        except OSError:
            continue
    return False


def has_transcript(paths: Any, session_id: str) -> bool:
    return any(paths.projects.glob(f"*/{session_id}.jsonl"))


class Delivery:
    """One command handed to a Claude Code process: its message, under its uuid, and how
    far Claude got with it (written, taken, ended)."""

    def __init__(self, command: dict[str, Any], run_id: str) -> None:
        self.command, self.run_id = command, run_id
        given = command.get("message_uuid")
        self.uuid = given if isinstance(given, str) and MESSAGE_UUID.fullmatch(given) else None
        self.uuid = self.uuid or str(uuid.uuid4())
        attempt = command.get("attempt")
        self.attempt = attempt if isinstance(attempt, int) and attempt > 0 else 1
        self.written_at: float | None = None
        self.taken = False
        # Its turn was cut by a "send now" message written after it.
        self.interrupted = False
        # (state, detail) once Claude ended it, reported by the process's own thread.
        self.outcome: tuple[str, str | None] | None = None
        self.reported = False

    @property
    def id(self) -> str:
        return self.command["id"]

    @property
    def active(self) -> bool:
        return self.outcome is None


def folder_for(runner: Runner, command: dict[str, Any]) -> str:
    """Where a command runs: the folder its session started in (a send), or an allowed
    folder, in the branch's worktree when it names one (a start)."""
    config = runner.config
    if command["kind"] == "send":
        cwd = session_cwd(runner.paths, command["session_id"])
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


def tell(
    runner: Runner, delivery: Delivery, name: str, detail: str | None = None, **extra: Any
) -> bool:
    """One event of a command to the hub; answers whether the app asked to stop it."""
    body: dict[str, Any] = {"run_id": delivery.run_id, "event": name, **extra}
    if detail:
        body["detail"] = su.clean_line(detail, 500)
    try:
        answer = runner.hub.call(
            "POST", f"/sessions/remote/runner/commands/{delivery.id}/events", body
        )
    except (su.HubError, su.Unreachable) as error:
        log(runner.files, f"{delivery.id}: event {name}: {error}")
        return False
    return bool(answer.get("stop"))


ACTIVITY_EVERY = 1.0
MAX_ACTIVITY_ITEMS = 50
MAX_ACTIVITY_TEXT = 4_000
MAX_ACTIVITY_LINE = 300
VERBS = {
    "Bash": "Running",
    "Edit": "Editing",
    "MultiEdit": "Editing",
    "Write": "Writing",
    "NotebookEdit": "Editing",
    "Read": "Reading",
    "Glob": "Looking for",
    "Grep": "Searching",
    "WebFetch": "Fetching",
    "WebSearch": "Searching the web for",
    "Task": "Starting an agent:",
    "Agent": "Starting an agent:",
}


def activity_line(tool: str, tool_input: Any) -> str:
    """One short line of what a tool call does ("Running Bash: npm test", "Editing
    src/app.py"), from the same label the uploader sends, redacted."""
    tool = su.clean_line(tool, 100) or "a tool"
    label = su._label(tool_input)
    if tool == "Bash":
        line = f"Running Bash: {label}" if label else "Running Bash"
    elif tool == "AskUserQuestion":
        line = "Asking you a question"
    elif tool == "ExitPlanMode":
        line = "Presenting a plan"
    elif tool == "TodoWrite":
        line = "Updating its to-do list"
    elif tool in VERBS and label:
        line = f"{VERBS[tool]} {label}"
    else:
        line = f"Using {tool}: {label}" if label else f"Using {tool}"
    return su.clean_line(line, MAX_ACTIVITY_LINE)


def _whole_words(text: str) -> str:
    """The text up to its last whitespace: a word still streaming (half a key, say) never
    leaves before it is whole and the redaction can see all of it."""
    cut_at = max(text.rfind(" "), text.rfind("\n"), text.rfind("\t"))
    return text[: cut_at + 1] if cut_at >= 0 else ""


class Activity:
    """What Claude does, gathered from its stream-json output per message: each tool call
    as one line, the reply's text as it streams (by message and block), and each turn's
    end. Taken at most once per ACTIVITY_EVERY seconds, redacted, for the hub."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self.last = 0.0
        self.items: dict[str, list[dict[str, Any]]] = {}
        self.texts: dict[tuple[str, str], str] = {}
        self.sent: dict[tuple[str, str], str] = {}
        self.final: set[tuple[str, str]] = set()
        self.dirty: set[tuple[str, str]] = set()
        self.tools: set[str] = set()
        self.streamed: set[str] = set()
        self.blocks: dict[str, int] = {}
        self.message_id = ""
        self.ended = False

    def _text(self, command_id: str, key: str, text: str, append: bool) -> None:
        slot = (command_id, key)
        before = self.texts.get(slot, "") if append else ""
        # Kept a little past what is sent, so the cut still sees whole words.
        self.texts[slot] = (before + text)[: MAX_ACTIVITY_TEXT + 200]
        self.dirty.add(slot)

    def add(self, command_id: str, event: dict[str, Any]) -> None:
        kind = event.get("type")
        if kind == "stream_event" and isinstance(event.get("event"), dict):
            inner = event["event"]
            if inner.get("type") == "message_start" and isinstance(inner.get("message"), dict):
                self.message_id = str(inner["message"].get("id") or "")[:60]
            delta = inner.get("delta")
            if (
                inner.get("type") == "content_block_delta"
                and isinstance(delta, dict)
                and delta.get("type") == "text_delta"
                and isinstance(delta.get("text"), str)
            ):
                self.streamed.add(self.message_id)
                key = f"{self.message_id}:{inner.get('index')}"
                self._text(command_id, key, delta["text"], append=True)
        elif kind == "assistant" and isinstance(event.get("message"), dict):
            message = event["message"]
            message_id = str(message.get("id") or "")[:60]
            content = message.get("content")
            for block in content if isinstance(content, list) else []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "tool_use":
                    tool_id = str(block.get("id") or "")
                    if tool_id and tool_id in self.tools:
                        continue
                    self.tools.add(tool_id)
                    line = activity_line(str(block.get("name") or ""), block.get("input"))
                    entry = {"kind": "tool", "tool": su.clean_line(block.get("name"), 100)}
                    self.items.setdefault(command_id, []).append({**entry, "text": line})
                elif (
                    block.get("type") == "text"
                    and isinstance(block.get("text"), str)
                    and message_id not in self.streamed
                ):
                    # Without partial messages: each text block whole, as it comes.
                    number = self.blocks.get(message_id, 0)
                    self.blocks[message_id] = number + 1
                    key = f"{message_id}:t{number}"
                    self._text(command_id, key, block["text"], append=False)
                    self.final.add((command_id, key))
        elif kind == "result":
            for slot in self.texts:
                if slot[0] == command_id:
                    self.final.add(slot)
                    self.dirty.add(slot)
            failed = event.get("is_error") is True
            subtype = su.clean_line(event.get("subtype"), 60) if failed else None
            text = f"Claude Code ended: {subtype}" if subtype else None
            self.items.setdefault(command_id, []).append({"kind": "turn_end", "text": text})
            self.ended = True

    def take(self, force: bool = False) -> dict[str, list[dict[str, Any]]]:
        """The items to send now, by command; nothing before ACTIVITY_EVERY passed since
        the last time, unless a turn ended or ``force``."""
        now = self.clock()
        if not (force or self.ended or now - self.last >= ACTIVITY_EVERY):
            return {}
        if not self.items and not self.dirty:
            return {}
        self.last, self.ended = now, False
        texts: dict[str, list[dict[str, Any]]] = {}
        for slot in sorted(self.dirty):
            raw = self.texts.get(slot, "")
            shown = raw if slot in self.final else _whole_words(raw)
            text = su.clean(shown, MAX_ACTIVITY_TEXT).rstrip() if shown.strip() else ""
            if text and text != self.sent.get(slot):
                self.sent[slot] = text
                texts.setdefault(slot[0], []).append({"kind": "text", "key": slot[1], "text": text})
        self.dirty = {slot for slot in self.dirty if slot not in self.final}
        due: dict[str, list[dict[str, Any]]] = {}
        for command_id in set(self.items) | set(texts):
            # The reply's text before the turn's end, then the latest lines.
            tools = [i for i in self.items.get(command_id, []) if i["kind"] == "tool"]
            ends = [i for i in self.items.get(command_id, []) if i["kind"] != "tool"]
            room = MAX_ACTIVITY_ITEMS - len(texts.get(command_id, [])) - len(ends)
            tools = tools[-max(room, 0) :] if room > 0 else []
            due[command_id] = [*tools, *texts.get(command_id, []), *ends][:MAX_ACTIVITY_ITEMS]
        self.items = {}
        return due


class Live:
    """One Claude Code process for one session, fed stream-json on a stdin it keeps open:
    a message sent while a turn runs is written into it (Claude takes it after the turn,
    or at once after an interrupt with "send now"), and the process stays a few minutes
    after its last turn so a follow-up skips the startup."""

    def __init__(self, runner: Runner, first: Delivery) -> None:
        self.runner, self.first = runner, first
        self.session_id: str = first.command["session_id"]
        self.mode: str = first.command["permission_mode"]
        self.key = first.id
        self.deliveries: list[Delivery] = [first]
        self.lock = threading.Lock()
        self.process: subprocess.Popen | None = None
        self.stops: set[str] = set()
        self.closing = False
        self.lifecycle = False
        self.interrupts = 0
        self.rights: dict[str, Any] | None = None
        self.activity = Activity()
        self.thread = threading.Thread(target=self._main, daemon=True)

    def start(self) -> None:
        self.thread.start()

    @property
    def files(self) -> Files:
        return self.runner.files

    @property
    def state_file(self) -> Path:
        return self.files.runs / f"{self.key}.live.json"

    def active_ids(self) -> list[str]:
        with self.lock:
            return [d.id for d in self.deliveries if not d.reported]

    def accepts(self, command: dict[str, Any]) -> bool:
        """A message for this process's session that it can take now."""
        process = self.process
        return (
            command["kind"] == "send"
            and command["permission_mode"] == self.mode
            and not self.closing
            and process is not None
            and process.poll() is None
        )

    def idle(self) -> bool:
        with self.lock:
            return all(not d.active for d in self.deliveries)

    def close(self) -> None:
        """Ends the process once it has nothing left: its stdin closed, Claude exits."""
        with self.lock:
            if self.closing:
                return
            self.closing = True
            stdin = self.process.stdin if self.process is not None else None
        if stdin is not None:
            with contextlib.suppress(OSError):
                stdin.close()

    def stop(self, command_id: str) -> None:
        with self.lock:
            if any(d.id == command_id for d in self.deliveries):
                self.stops.add(command_id)

    # --- Writing ---------------------------------------------------------------------

    def _write(self, delivery: Delivery, interrupt: bool) -> bool:
        """Under the lock: the message on stdin, an interrupt first for "send now"."""
        process = self.process
        if self.closing or process is None or process.stdin is None or process.poll() is not None:
            return False
        line = user_line(
            self.session_id,
            delivery.uuid,
            str(delivery.command["text"]),
            images_of(delivery.command),
        )
        try:
            if interrupt:
                self.interrupts += 1
                process.stdin.write(interrupt_line(f"lineup-{self.interrupts}"))
                for other in self.deliveries:
                    if other is not delivery and other.active:
                        other.interrupted = True
            process.stdin.write(line)
            process.stdin.flush()
        except OSError:
            return False
        delivery.written_at = time.monotonic()
        return True

    def add(self, delivery: Delivery) -> bool:
        """A message for the running process; False when it can no longer take one."""
        with self.lock:
            busy = any(d.active and d.written_at is not None for d in self.deliveries)
            self.deliveries.append(delivery)
            try:
                written = self._write(
                    delivery, interrupt=busy and delivery.command.get("now") is True
                )
            except RuntimeError as error:
                delivery.outcome = ("failed", str(error))
                written = True
            if not written:
                self.deliveries.remove(delivery)
                return False
        self._save_state()
        if tell(self.runner, delivery, "started", rights=self.rights) and delivery.active:
            self.stop(delivery.id)
        return True

    def _save_state(self) -> None:
        """The command the permission hook asks about: the turn under way."""
        with self.lock:
            open_ones = [d for d in self.deliveries if d.active and d.written_at is not None]
            taken = [d for d in open_ones if d.taken]
            current = (taken or open_ones or [self.first])[0]
            state = {"command": current.id, "run": current.run_id}
        with contextlib.suppress(OSError):
            su.write_json(self.state_file, state)

    # --- Reading ---------------------------------------------------------------------

    def _find(self, message_uuid: Any) -> Delivery | None:
        for delivery in self.deliveries:
            if delivery.uuid == message_uuid:
                return delivery
        return None

    def _current(self) -> Delivery | None:
        """Under the lock: the message whose turn runs, the one Claude's output is about."""
        open_ones = [d for d in self.deliveries if d.active and d.written_at is not None]
        taken = [d for d in open_ones if d.taken]
        return (taken or open_ones or [None])[0]

    def _flush(self, force: bool = False) -> None:
        """What Claude did since the last flush, to the hub: at most once per
        ACTIVITY_EVERY seconds, at once when a turn ended or ``force``."""
        with self.lock:
            due = self.activity.take(force)
            by_id = {d.id: d for d in self.deliveries}
        for command_id, items in due.items():
            delivery = by_id.get(command_id)
            if delivery is None or not items:
                continue
            if tell(self.runner, delivery, "activity", items=items) and delivery.active:
                self.stop(delivery.id)

    def on_event(self, event: dict[str, Any]) -> None:
        """One line of Claude Code's stream-json output. Only the messages under this
        runner's uuids count: a plugin or a hook may start turns of its own."""
        kind = event.get("type")
        changed = False
        with self.lock:
            current = self._current()
            if current is not None:
                self.activity.add(current.id, event)
            if kind == "user":
                delivery = self._find(event.get("uuid"))
                if delivery is not None and not delivery.taken:
                    delivery.taken = changed = True
            elif kind == "command_lifecycle":
                self.lifecycle = True
                delivery = self._find(event.get("command_uuid"))
                state = event.get("state")
                if delivery is not None and delivery.active:
                    if state == "started" and not delivery.taken:
                        delivery.taken = changed = True
                    elif state == "completed":
                        delivery.taken = True
                        delivery.outcome = ("done", None)
                        changed = True
                    elif state in ("cancelled", "canceled"):
                        delivery.taken = True
                        delivery.outcome = ("done", "Interrupted by a newer message.")
                        changed = True
            elif kind == "result" and not self.lifecycle:
                # Without lifecycle events, a turn's end ends the messages it took.
                failed = event.get("is_error") is True
                subtype = event.get("subtype")
                for delivery in self.deliveries:
                    if delivery.active and delivery.taken:
                        if delivery.interrupted:
                            delivery.outcome = ("done", "Interrupted by a newer message.")
                        elif failed:
                            delivery.outcome = ("failed", f"Claude Code ended: {subtype}")
                        else:
                            delivery.outcome = ("done", None)
                        changed = True
        if changed:
            self._save_state()

    def _read(self, stream: Any) -> None:
        for raw in stream:
            with contextlib.suppress(ValueError):
                event = json.loads(raw)
                if isinstance(event, dict):
                    self.on_event(event)

    # --- The process -----------------------------------------------------------------

    def _settings(self, cwd: str) -> dict[str, Any]:
        hook = hook_command(self.first.id, self.first.run_id, self.files.home, live=self.key)
        hooks = {
            "PermissionRequest": [
                {
                    "matcher": "*",
                    "hooks": [{"type": "command", "command": hook, "timeout": PROMPT_WAIT + 60}],
                }
            ]
        }
        settings: dict[str, Any] = {"hooks": hooks}
        # What the user allowed "always for this session" from the app, this session only.
        rules = session_rules(self.files, self.session_id)
        if rules:
            settings["permissions"] = {"allow": rules}
        return settings

    def _main(self) -> None:
        files = self.files
        settings_file = files.runs / f"{self.key}.settings.json"
        errors_file = files.runs / f"{self.key}.stderr"
        try:
            cwd = folder_for(self.runner, self.first.command)
            su.private_dir(files.runs)
            settings = self._settings(cwd)
            su.write_json(settings_file, settings)
            resume = self.first.command["kind"] == "send" or has_transcript(
                self.runner.paths, self.session_id
            )
            args = claude_args(self.runner.claude, self.first.command, settings_file, resume)
            # The rights the session gets from its folder, for the app's page about them.
            self.rights = rights_of(cwd, self.runner.config, self.mode, settings)
            if tell(self.runner, self.first, "started", rights=self.rights):
                self.stop(self.first.id)
            fd = os.open(str(errors_file), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as errors:
                self.process = subprocess.Popen(  # noqa: S603 (claude_args: checked values)
                    args,
                    cwd=cwd,
                    env=run_env(os.environ),
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=errors,
                    **spawn_options(),
                )
                with self.lock:
                    try:
                        written = self._write(self.first, interrupt=False)
                    except RuntimeError as error:
                        self.first.outcome = ("failed", str(error))
                        written = True
                if not written:
                    self.first.outcome = ("failed", "Claude Code did not take the message.")
                self._save_state()
                reader = threading.Thread(
                    target=self._read, args=(self.process.stdout,), daemon=True
                )
                reader.start()
                ending = self._watch(self.process)
                reader.join(5)
            self._settle(ending, errors_file)
        except Exception as error:  # noqa: BLE001 (any failure ends the run, told to the app)
            log(files, f"{self.key}: {type(error).__name__}: {error}")
            with self.lock:
                for delivery in self.deliveries:
                    if delivery.active:
                        delivery.outcome = ("failed", str(error))
            self._report()
        finally:
            with self.lock:
                self.closing = True
            for path in (settings_file, errors_file, self.state_file):
                with contextlib.suppress(OSError):
                    path.unlink()

    def _watch(self, process: subprocess.Popen) -> str | None:
        """Watches the process until it exits: stops asked from the app, the time limit,
        progress every PROGRESS_EVERY seconds, ended messages reported as they end, and the
        stdin closed once nothing is left past the keep-alive. Answers why it ended early:
        ``canceled``, the time limit, or None."""
        last = idle_since = time.monotonic()
        limit = 60 * self.runner.max_minutes
        while process.poll() is None:
            time.sleep(0.2)
            now = time.monotonic()
            if self.stops:
                _end(process)
                return "canceled"
            self._report()
            with self.lock:
                active = [d for d in self.deliveries if d.active]
            if active:
                idle_since = now
                oldest = min(d.written_at or now for d in active)
                if now - oldest > limit:
                    _end(process)
                    return f"stopped after {self.runner.max_minutes} minutes"
                if now - last >= PROGRESS_EVERY:
                    last = now
                    self.runner.upload()
                    for delivery in active:
                        if tell(self.runner, delivery, "progress"):
                            self.stop(delivery.id)
            elif not self.closing and (
                now - idle_since >= self.runner.keep_alive
                or open_in_a_terminal(self.runner.paths, self.session_id, self.runner.own_pids())
            ):
                self.close()
            elif self.closing and now - idle_since >= self.runner.keep_alive + 15:
                _end(process)
        return None

    def _settle(self, ending: str | None, errors_file: Path) -> None:
        """The process ended: every message still open gets its outcome. One Claude took
        ends as the process did; one it never took failed (the transcript checked first,
        in case the stream lost its echo)."""
        code = self.process.returncode if self.process is not None else None
        tail = _stderr_tail(errors_file)
        with self.lock:
            for delivery in self.deliveries:
                if not delivery.active:
                    continue
                taken = delivery.taken or taken_in_transcript(
                    self.runner.paths, self.session_id, delivery.uuid
                )
                if ending == "canceled":
                    delivery.outcome = ("canceled", "Stopped from the app.")
                elif ending:
                    delivery.outcome = ("failed", ending)
                elif not taken:
                    delivery.outcome = ("failed", "Claude Code ended before taking it: " + tail)
                elif code == 0:
                    delivery.outcome = ("done", None)
                else:
                    delivery.outcome = ("failed", tail)
        self._report()

    def _report(self) -> None:
        """Tells the hub of each message that ended, once, after the uploader sent what
        the transcript gained. Its last activity goes first."""
        with self.lock:
            ended = [d for d in self.deliveries if d.outcome is not None and not d.reported]
        self._flush(force=bool(ended))
        with self.lock:
            for delivery in ended:
                delivery.reported = True
        if not ended:
            return
        self.runner.upload()
        for delivery in ended:
            state, detail = delivery.outcome or ("failed", None)
            tell(self.runner, delivery, state, detail)


def _stderr_tail(path: Path) -> str:
    try:
        raw = path.read_bytes()[-2000:]
    except OSError:
        return "Claude Code failed"
    lines = [line for line in raw.decode("utf-8", "replace").splitlines() if line.strip()]
    return su.clean_line(lines[-1], 300) if lines else "Claude Code failed"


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
        keep = config.get("keep_alive_seconds")
        self.keep_alive = (
            float(keep) if isinstance(keep, (int, float)) and keep >= 0 else KEEP_ALIVE
        )
        # One Claude Code process per session, by session id.
        self.lives: dict[str, Live] = {}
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
            "running": sorted(self.running()),
            "held": dict(self.held),
            "wait": wait,
        }

    def running(self) -> list[str]:
        """The commands this runner holds: claimed and not yet reported ended."""
        return [command_id for live in self.lives.values() for command_id in live.active_ids()]

    def own_pids(self) -> set[int]:
        return {live.process.pid for live in self.lives.values() if live.process is not None}

    def join(self, seconds: float | None = None) -> None:
        for live in list(self.lives.values()):
            live.thread.join(seconds)

    def step(self, wait: int = POLL_WAIT) -> dict[str, Any]:
        """One poll: stops what the app asked to stop, then claims what waits, as far as
        this computer can take it now: a message to a session whose process still runs
        goes into that process, any other starts one."""
        for session_id in [k for k, live in self.lives.items() if not live.thread.is_alive()]:
            del self.lives[session_id]
        answer = self.hub.call(
            "POST", "/sessions/remote/runner/poll", self.report(wait), seconds=wait + 15
        )
        for command_id in answer.get("stop") or []:
            for live in self.lives.values():
                live.stop(command_id)
        self.held = {}
        for command in answer.get("commands") or []:
            if not _sane(command):
                log(self.files, f"skipped a command of an unknown shape: {command.get('id')}")
                continue
            live = self.lives.get(command["session_id"])
            if live is not None and live.thread.is_alive():
                if not live.accepts(command):
                    # Another permission mode: a new process once this one has nothing left.
                    if live.idle():
                        live.close()
                    self.held[command["id"]] = "busy"
                    continue
            else:
                live = None
                if len(self.lives) >= self.max_runs:
                    self.held[command["id"]] = "busy"
                    continue
                restarted = isinstance(command.get("attempt"), int) and command["attempt"] > 1
                if (command["kind"] == "send" or restarted) and open_in_a_terminal(
                    self.paths, command["session_id"], self.own_pids()
                ):
                    self.held[command["id"]] = "open_in_terminal"
                    continue
            delivery = self._claim(command)
            if delivery is None:
                continue
            if delivery.attempt > 1 and taken_in_transcript(
                self.paths, delivery.command["session_id"], delivery.uuid
            ):
                # Claude took it before this runner restarted: never sent twice.
                self.upload()
                tell(self, delivery, "started")
                tell(self, delivery, "done", "Claude had taken it before the runner restarted.")
                continue
            if live is not None and live.add(delivery):
                continue
            live = Live(self, delivery)
            self.lives[delivery.command["session_id"]] = live
            live.start()
        return answer

    def _claim(self, command: dict[str, Any]) -> Delivery | None:
        run_id = str(uuid.uuid4())
        try:
            claimed = self.hub.call(
                "POST",
                f"/sessions/remote/runner/commands/{command['id']}/claim",
                {"run_id": run_id},
            )["command"]
        except (su.HubError, KeyError, TypeError) as error:
            log(self.files, f"{command['id']}: not claimed: {error}")
            return None
        if not _sane(claimed) or claimed["id"] != command["id"]:
            return None
        return Delivery(claimed, run_id)


def _sane(command: Any) -> bool:
    """A command as the hub sends it; anything else is never run."""
    if not isinstance(command, dict):
        return False
    repo, branch = command.get("repo"), command.get("branch")
    message_uuid, attempt = command.get("message_uuid"), command.get("attempt")
    attachments = command.get("attachments")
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
        and (
            message_uuid is None
            or (isinstance(message_uuid, str) and bool(MESSAGE_UUID.fullmatch(message_uuid)))
        )
        and (attempt is None or (type(attempt) is int and attempt >= 1))
        and command.get("now") in (None, True, False)
        and (
            attachments is None
            or (
                isinstance(attachments, list)
                and len(attachments) <= MAX_IMAGES
                and all(
                    isinstance(a, dict)
                    and a.get("type") == "image"
                    and a.get("media_type") in IMAGE_TYPES
                    for a in attachments
                )
            )
        )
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
            runner.keep_alive = 0.0
            runner.join()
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


# --- Risk, and "always for this session" -------------------------------------------------

# Commands whose effect is hard to undo or reaches past this computer: each prompt for one
# says why, and the app's default answer turns to Deny. A hint for the user, never a gate.
_SHELL_RISKS = (
    (r"\brm\s+(-[a-z]*r[a-z]*|--recursive)\b", "recursive delete"),
    (r"\bfind\b[^;&|]*\s-delete\b", "deletes the files it finds"),
    (
        r"\bgit\s+push\b[^;&|]*(\s--force\b|\s--force-with-lease\b|\s-f\b|\s\+[\w./-]+)",
        "force push",
    ),
    (r"\bgit\s+push\b[^;&|]*(\s--delete\b|\s-d\b|\s:[\w./-]+)", "deletes a remote branch"),
    (r"\bgit\s+reset\b[^;&|]*\s--hard\b", "reset --hard"),
    (r"\bgit\s+clean\b[^;&|]*\s-[a-z]*f", "git clean"),
    (r"\bgit\s+branch\b[^;&|]*\s(-D|--delete\s+--force)\b", "deletes a branch"),
    (r"\bgit\s+(checkout|restore)\b[^;&|]*\s(--\s+)?\.(\s|$)", "discards local changes"),
    (r"\bgit\s+push\b[^;&|]*\s(origin\s+)?(main|master)\b", "pushes to main"),
    (r"\bgh\s+pr\s+merge\b", "merges a pull request"),
    (r"\bdrop\s+(table|database|schema|index|view)\b", "DROP"),
    (r"\btruncate\s+(table\s+)?[\w.\"`]+", "TRUNCATE"),
    (r"\bdelete\s+from\s+[\w.\"`]+\s*(;|$|\"|')", "DELETE without WHERE"),
    (
        r"\b(npm|yarn|pnpm|bun)\s+publish\b|\bcargo\s+publish\b|\btwine\s+upload\b"
        r"|\bpoetry\s+publish\b|\bgem\s+push\b|\bdocker\s+push\b|\bgh\s+release\s+create\b"
        r"|\bpod\s+trunk\s+push\b",
        "publishes",
    ),
    (
        r"\bdeploy\b|\bkubectl\s+(apply|delete|rollout|scale)\b|\bterraform\s+(apply|destroy)\b"
        r"|\bhelm\s+(install|upgrade|uninstall|rollback)\b|\bvercel\b[^;&|]*--prod\b"
        r"|\bfly(ctl)?\s+deploy\b|\bheroku\b[^;&|]*\b(releases:rollback|ps:scale)\b",
        "deploys",
    ),
    (r"\bsudo\b|\bdoas\b", "runs as root"),
    (r"\b(curl|wget)\b[^;&]*\|\s*(sudo\s+)?(ba|z|da)?sh\b", "runs a downloaded script"),
    (
        r"\b(chmod|chown)\s+(-[a-z]*R|--recursive)\b|\bchmod\s+[0-7]*777\b",
        "changes permissions widely",
    ),
    (r"\bmkfs\b|\bdd\b[^;&|]*\bof=/dev/|\bdiskutil\s+(erase|partition)", "writes a disk"),
    (r"\b(shutdown|reboot|halt|poweroff)\b", "shuts the computer down"),
    (r"\b(kill|pkill|killall)\s+-9\b", "kills processes"),
    (
        r"\bgit\s+filter-(branch|repo)\b|\bgit\s+rebase\b[^;&|]*\s(main|master)\b",
        "rewrites history",
    ),
)
_SHELL = tuple((re.compile(pattern, re.IGNORECASE), why) for pattern, why in _SHELL_RISKS)
MAX_RISK_TEXT = 20_000
_SECRET_FILE = re.compile(
    r"(^|[/\\])(\.env(\.[\w.-]+)?|\.ssh[/\\].*|id_(rsa|ed25519|ecdsa)\w*|\.aws[/\\].*"
    r"|\.netrc|\.npmrc|\.pypirc|credentials(\.json)?|\.git[/\\].*)$",
    re.IGNORECASE,
)
_RISKY_NAME = re.compile(r"(delete|remove|drop|destroy|purge|publish|deploy|merge|send|transfer)")


def risk_of(tool: str, tool_input: Any) -> dict[str, Any]:
    """How risky a tool call looks: ``high`` with its reasons (a recursive delete, a force
    push, reset --hard, DROP TABLE, a publish or a deploy, a write to a secrets file, a
    connector tool named for deleting or sending), else ``normal``. Pure."""
    tool_input = tool_input if isinstance(tool_input, dict) else {}
    reasons: list[str] = []
    command = tool_input.get("command")
    if isinstance(command, str):
        # Bounded, so a huge heredoc costs no more than a long command.
        command = command[:MAX_RISK_TEXT]
        for pattern, why in _SHELL:
            if pattern.search(command) and why not in reasons:
                reasons.append(why)
    if tool in ("Edit", "MultiEdit", "Write", "NotebookEdit"):
        path = tool_input.get("file_path") or tool_input.get("notebook_path")
        if isinstance(path, str) and _SECRET_FILE.search(path.strip()):
            reasons.append("writes a secrets or git file")
    if tool.startswith("mcp__"):
        found = _RISKY_NAME.search(tool.rsplit("__", 1)[-1].lower())
        if found:
            reasons.append(f"a connector tool that may {found.group(1)}")
    return {"level": "high" if reasons else "normal", "reasons": reasons[:5]}


SESSION_RULE = re.compile(r"[A-Za-z0-9_]{1,100}(\(.{1,300}\))?", re.DOTALL)
SAFE_MODES = ("acceptEdits",)


def session_updates(
    request: dict[str, Any], config: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    """Claude Code's own suggestions for this request, kept to what may hold for the
    session only: allow rules, folders inside the allowed ones, and the acceptEdits mode.
    Every entry's destination is ``session``, never a settings file."""
    raw = request.get("permission_suggestions")
    kept: list[dict[str, Any]] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        kind = item.get("type")
        if kind == "addRules" and item.get("behavior") == "allow":
            rules = [
                {
                    "toolName": r["toolName"],
                    **(
                        {"ruleContent": r["ruleContent"]}
                        if isinstance(r.get("ruleContent"), str)
                        else {}
                    ),
                }
                for r in item.get("rules") or []
                if isinstance(r, dict)
                and isinstance(r.get("toolName"), str)
                and SESSION_RULE.fullmatch(rule_text(r) or "")
            ]
            if rules:
                kept.append(
                    {
                        "type": "addRules",
                        "rules": rules,
                        "behavior": "allow",
                        "destination": "session",
                    }
                )
        elif kind == "addDirectories":
            folders = [
                d
                for d in item.get("directories") or []
                if isinstance(d, str) and config is not None and allowed(config, d)
            ]
            if folders:
                kept.append(
                    {"type": "addDirectories", "directories": folders, "destination": "session"}
                )
        elif kind == "setMode" and item.get("mode") in SAFE_MODES:
            kept.append({"type": "setMode", "mode": item["mode"], "destination": "session"})
    return session_offer(kept)[0]


MAX_SHOWN = 10


def session_offer(updates: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    """What "always for this session" applies, and the lines the app shows of it: one line
    per rule, folder or mode, at most MAX_SHOWN, and exactly those. A rule or a folder the
    redaction or the length cut would change is left out of both, so what the user saw is
    what Claude Code gets. A rule for a whole tool says so in its line."""
    applied: list[dict[str, Any]] = []
    shown: list[str] = []
    for update in updates:
        if len(shown) >= MAX_SHOWN:
            break
        if update["type"] == "addRules":
            rules = []
            for rule in update["rules"]:
                text = rule_text(rule) or ""
                if len(shown) >= MAX_SHOWN or not text or su.clean_line(text, 300) != text:
                    continue
                rules.append(rule)
                shown.append(text if "ruleContent" in rule else f"{text} (every call)")
            if rules:
                applied.append({**update, "rules": rules})
        elif update["type"] == "addDirectories":
            folders = []
            for folder in update["directories"]:
                line = f"Files in {folder}"
                if len(shown) >= MAX_SHOWN or su.clean_line(line, 300) != line:
                    continue
                folders.append(folder)
                shown.append(line)
            if folders:
                applied.append({**update, "directories": folders})
        elif update["type"] == "setMode":
            applied.append(update)
            shown.append("Accept edits without asking")
    return applied, shown


def offer_digest(updates: list[dict[str, Any]]) -> str | None:
    """Binds an "always for this session" answer to the exact updates shown."""
    if not updates:
        return None
    raw = json.dumps(updates, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def whole_tool_rules(updates: list[dict[str, Any]]) -> list[str]:
    return [
        rule["toolName"]
        for update in updates
        if update["type"] == "addRules"
        for rule in update["rules"]
        if "ruleContent" not in rule
    ]


def rule_text(rule: dict[str, Any]) -> str | None:
    """``Bash(npm test:*)``, as permission rules are written in settings files."""
    name = rule.get("toolName")
    if not isinstance(name, str):
        return None
    content = rule.get("ruleContent")
    return f"{name}({content})" if isinstance(content, str) and content else name


def remember_rules(files: Files, session_id: Any, updates: list[dict[str, Any]]) -> None:
    """The allow rules the user chose for this session, kept beside the runner so a later
    process of the same session starts with them (``--settings``), and no other session."""
    if not isinstance(session_id, str) or not SESSION_ID.fullmatch(session_id):
        return
    rules = [rule_text(r) for u in updates if u["type"] == "addRules" for r in u["rules"]]
    rules = [r for r in rules if r]
    if not rules:
        return
    path = files.home / "remote-session-rules" / f"{session_id}.json"
    known = session_rules(files, session_id)
    su.private_dir(path.parent)
    su.write_json(path, {"allow": (known + [r for r in rules if r not in known])[:MAX_RULES]})


def session_rules(files: Files, session_id: str) -> list[str]:
    if not SESSION_ID.fullmatch(session_id):
        return []
    data = su.read_json(files.home / "remote-session-rules" / f"{session_id}.json", {})
    rules = data.get("allow") if isinstance(data, dict) else None
    return [r for r in rules or [] if isinstance(r, str) and SESSION_RULE.fullmatch(r)][:MAX_RULES]


def prompt_of(request: dict[str, Any], config: dict[str, Any] | None = None) -> dict[str, Any]:
    """What the app shows of a permission request, redacted here first: with how risky it
    looks, and what "always for this session" would allow."""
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
    updates = session_updates(request, config)
    risk = risk_of(tool, tool_input)
    for name in whole_tool_rules(updates):
        # Shown plainly and flagged: the owner decides; never refused here.
        risk["reasons"] = [*risk["reasons"], f"always would allow every {name} call"][:5]
        risk["level"] = "high"
    return {
        "kind": "permission",
        "tool": su.clean_line(tool, 100),
        "summary": su.clean_line(_label(tool, tool_input), 200),
        "detail": su.clean(_detail(tool, tool_input), MAX_DETAIL),
        # Judged on the command as Claude wrote it, before the redaction.
        "risk": risk,
        "session_rules": session_offer(updates)[1],
        "session_digest": offer_digest(updates),
    }


def decision_of(
    request: dict[str, Any],
    sent: dict[str, Any],
    prompt: dict[str, Any] | None,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """The hook's answer to Claude Code: the user's allow (with their answers for a
    question; with Claude Code's own suggestions, kept to this session, for "always for
    this session"), else a deny that says why."""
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
        elif prompt.get("scope") == "session":
            # Only the very updates shown: the answer carries their digest back.
            updates = session_updates(request, config)
            digest = offer_digest(updates)
            if digest is not None and prompt.get("session_digest") == digest:
                decision["updatedPermissions"] = updates
    return {"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": decision}}


def current_command(
    files: Files, live: str | None, command_id: str, run_id: str
) -> tuple[str, str]:
    """The command whose turn runs in the process ``live`` names, as its runner last wrote
    it; the first one when there is no such file."""
    if live is None or not COMMAND_ID.fullmatch(live):
        return command_id, run_id
    state = su.read_json(files.runs / f"{live}.live.json", {})
    if isinstance(state, dict):
        found, run = state.get("command"), state.get("run")
        if isinstance(found, str) and COMMAND_ID.fullmatch(found):
            if isinstance(run, str) and RUN_ID.fullmatch(run):
                return found, run
    return command_id, run_id


def permission(
    files: Files, command_id: str, run_id: str, stdin: Any = None, live: str | None = None
) -> dict[str, Any]:
    """Asks the app, waits for its answer, and always answers Claude Code: a deny when
    anything goes wrong, so nothing is allowed that the user did not allow."""
    try:
        request = json.loads((stdin or sys.stdin).read() or "{}")
    except ValueError:
        request = {}
    command_id, run_id = current_command(files, live, command_id, run_id)
    request = request if isinstance(request, dict) else {}
    config = load_config(files)
    sent = prompt_of(request, config)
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
    answer = decision_of(request, sent, prompt, config)
    updates = answer["hookSpecificOutput"]["decision"].get("updatedPermissions")
    if updates:
        with contextlib.suppress(OSError):
            remember_rules(files, request.get("session_id"), updates)
    return answer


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
    pe.add_argument("--live", help="the Claude Code process's state file, by its key")
    pe.add_argument("--home", help="the runner's folder, as the runner wrote it")
    return parser


def main(argv: list[str] | None = None, files: Files | None = None) -> int:
    args = _parser().parse_args(argv)
    files = files or Files.default()
    if args.command == "permission":
        if args.home:
            paths = files.paths
            files = Files(su.Paths(claude=paths.claude, home=Path(args.home), sync=paths.sync))
        print(json.dumps(permission(files, args.command_id, args.run, live=args.live)))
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
