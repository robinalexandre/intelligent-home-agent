"""The session runner (clients/session_upload/session_remote.py), against a fake hub on
localhost and a stand-in for Claude Code that calls the runner's permission hook."""

from __future__ import annotations

import base64
import gzip
import importlib.util
import io
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

FOLDER = Path(__file__).resolve().parent.parent / "clients" / "session_upload"
_spec = importlib.util.spec_from_file_location("session_remote", FOLDER / "session_remote.py")
assert _spec and _spec.loader
sr = importlib.util.module_from_spec(_spec)
sys.modules["session_remote"] = sr
_spec.loader.exec_module(sr)
su = sr.su

TOKEN = "hub_" + "rN8" * 14 + "x"
SESSION = "3f2a9c1e-0000-4000-8000-000000000001"
NEW = "7b1d0c2e-1111-4000-8000-000000000002"
SECRET = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"


def command(kind="start", **extra) -> dict[str, Any]:
    return {
        "id": "rc_00000000000000a1",
        "kind": kind,
        "session_id": NEW if kind == "start" else SESSION,
        "repo": "widgets" if kind == "start" else None,
        "branch": None,
        "text": "--dangerously-skip-permissions; rm -rf ~",
        "permission_mode": "default",
        "expires_at": "2026-12-14T10:00:00Z",
        **extra,
    }


class FakeHub:
    """The runner's routes of API §8.4, enough to run one command end to end."""

    def __init__(self) -> None:
        self.queue: list[dict[str, Any]] = []
        self.polls: list[dict[str, Any]] = []
        self.claims: list[dict[str, Any]] = []
        self.events: list[dict[str, Any]] = []
        self.prompts: dict[str, dict[str, Any]] = {}
        self.answer: dict[str, Any] = {"decision": "allow"}
        self.enabled = True
        hub = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                pass

            def _answer(self, status: int, body: dict[str, Any]) -> None:
                raw = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _handle(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                if self.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                body = json.loads(raw) if raw else {}
                if self.path == "/hub/v1/devices/pair":
                    device = {"id": "d_2", "name": body["name"], "kind": "runner"}
                    return self._answer(201, {"device": device, "token": TOKEN})
                if self.headers.get("Authorization") != f"Bearer {TOKEN}":
                    return self._answer(401, {"code": "unauthorized", "detail": "token"})
                base = "/hub/v1/sessions/remote/runner"
                if self.path == f"{base}/poll":
                    hub.polls.append(body)
                    commands = hub.queue if hub.enabled and body["computer"] == "on" else []
                    hub.queue = []
                    found = {"enabled": hub.enabled, "commands": commands, "stop": []}
                    return self._answer(200, found)
                if self.path.endswith("/claim"):
                    hub.claims.append(body)
                    claimed = hub.claimable.pop(self.path.split("/")[-2], None)
                    if claimed is None:
                        return self._answer(409, {"code": "not_queued", "detail": "taken"})
                    return self._answer(200, {"command": claimed})
                if self.path.endswith("/events"):
                    hub.events.append(body)
                    return self._answer(200, {"state": body["event"], "stop": False})
                if self.path.endswith("/prompts") and self.command == "POST":
                    prompt = {**body, "id": f"rp_{len(hub.prompts):016x}", "state": "pending"}
                    hub.prompts[prompt["id"]] = prompt
                    return self._answer(201, {"prompt": prompt})
                if "/prompts/rp_" in self.path:
                    prompt_id = self.path.split("/")[-1].split("?")[0]
                    prompt = {**hub.prompts[prompt_id], "state": "answered", **hub.answer}
                    return self._answer(200, {"prompt": prompt})
                return self._answer(404, {"code": "not_found", "detail": self.path})

            do_GET = do_POST = do_PUT = _handle

        self.claimable: dict[str, dict[str, Any]] = {}
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/hub/v1"
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def offer(self, found: dict[str, Any]) -> None:
        self.queue.append(found)
        self.claimable[found["id"]] = found


@pytest.fixture
def hub():
    server = FakeHub()
    yield server
    server.server.shutdown()


@pytest.fixture
def files(tmp_path, monkeypatch):
    monkeypatch.delenv(su.URL_OVERRIDE, raising=False)
    paths = su.Paths(
        claude=tmp_path / ".claude",
        home=tmp_path / ".claude" / "session-upload",
        sync=tmp_path / ".claude-sync",
    )
    paths.projects.mkdir(parents=True)
    paths.registry.mkdir(parents=True)
    return sr.Files(paths)


@pytest.fixture
def repo(tmp_path) -> Path:
    folder = tmp_path / "dev" / "widgets"
    folder.mkdir(parents=True)
    return folder


@pytest.fixture
def paired(files, hub, repo):
    su.write_private(files.token, f"{TOKEN}\n{su.origin_of(hub.url)}\n")
    sr.save_config(
        files,
        {"url": hub.url, "machine": "mac", "enabled": True, "repos": {"widgets": str(repo)}},
    )
    return files


# A stand-in for Claude Code's stream-json mode: reads one JSON line at a time on a stdin
# kept open, echoes each user message (--replay-user-messages), writes it to the session's
# transcript under its uuid as Claude Code does, asks the permission hook once per turn,
# and ends the turn with lifecycle and result events.
FAKE_CLAUDE = r"""
import json, os, subprocess, sys, time
argv = sys.argv[1:]
settings = json.load(open(argv[argv.index("--settings") + 1]))
hook = settings["hooks"]["PermissionRequest"][0]["hooks"][0]["command"]
flag = "--resume" if "--resume" in argv else "--session-id"
session = argv[argv.index(flag) + 1]
record = {"argv": argv, "cwd": os.getcwd(), "mark": os.environ.get("LINEUP_RUNNER"),
          "lines": [], "decisions": []}
projects = os.environ.get("FAKE_CLAUDE_PROJECTS")
pause = float(os.environ.get("FAKE_CLAUDE_PAUSE") or 0)

def out(event):
    print(json.dumps(event), flush=True)

def save():
    json.dump(record, open(os.environ["FAKE_CLAUDE_RECORD"], "w"))

out({"type": "system", "subtype": "init"})
for raw in sys.stdin:
    line = json.loads(raw)
    record["lines"].append(line)
    save()
    if line.get("type") == "control_request":
        out({"type": "control_response",
             "response": {"subtype": "success", "request_id": line["request_id"]}})
        continue
    if projects:
        folder = os.path.join(projects, "-fake")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, session + ".jsonl"), "a") as fh:
            fh.write(json.dumps({"type": "user", "uuid": line["uuid"], "cwd": os.getcwd()}) + "\n")
    out(dict(line, isReplay=True))
    out({"type": "command_lifecycle", "command_uuid": line["uuid"], "state": "started"})
    request = {"hook_event_name": "PermissionRequest", "tool_name": "Bash",
               "tool_input": {"command": "GITHUB_TOKEN=SECRET_HERE npm test",
                              "description": "Run tests"}}
    done = subprocess.run(hook, shell=True, input=json.dumps(request), capture_output=True,
                          text=True)
    record["decisions"].append(json.loads(done.stdout or "{}"))
    save()
    out({"type": "assistant", "message": {"id": "msg_1", "content": [
        {"type": "tool_use", "id": "toolu_1", "name": "Bash",
         "input": {"command": "GITHUB_TOKEN=SECRET_HERE npm test"}}]}})
    out({"type": "stream_event", "event": {"type": "message_start", "message": {"id": "msg_2"}}})
    for piece in ("All green. The key GITHUB_TOKEN=", "SECRET_HERE"[:9], "SECRET_HERE"[9:],
                  " was not needed."):
        out({"type": "stream_event", "event": {"type": "content_block_delta", "index": 0,
             "delta": {"type": "text_delta", "text": piece}}})
        time.sleep(0.05)
    time.sleep(pause)
    out({"type": "result", "subtype": "success", "is_error": False})
    out({"type": "command_lifecycle", "command_uuid": line["uuid"], "state": "completed"})
"""


@pytest.fixture
def fake_claude(tmp_path, monkeypatch):
    script = tmp_path / "bin" / "claude"
    script.parent.mkdir()
    script.write_text(
        f"#!{sys.executable}\n" + FAKE_CLAUDE.replace("SECRET_HERE", SECRET), encoding="utf-8"
    )
    script.chmod(0o755)
    record = tmp_path / "record.json"
    monkeypatch.setenv("FAKE_CLAUDE_RECORD", str(record))
    monkeypatch.delenv("FAKE_CLAUDE_PAUSE", raising=False)
    monkeypatch.delenv("FAKE_CLAUDE_PROJECTS", raising=False)
    return script, record


def runner(files, claude=None, uploads=None):
    hub = sr.hub_of(files)
    assert hub is not None
    uploaded = uploads if uploads is not None else []
    found = sr.Runner(
        files, hub, sr.load_config(files), str(claude or "claude"), lambda: uploaded.append(1)
    )
    found.keep_alive = 0.0
    return found


def test_the_runner_parses_as_python_3_9():
    import ast

    ast.parse((FOLDER / "session_remote.py").read_text(encoding="utf-8"), feature_version=(3, 9))


# --- What it refuses to run --------------------------------------------------------------


@pytest.mark.parametrize(
    "change",
    [
        {"permission_mode": "bypassPermissions"},
        {"permission_mode": "dontAsk"},
        {"session_id": "../../etc/passwd"},
        {"branch": "--upload-pack=touch /tmp/x"},
        {"branch": "a..b"},
        {"repo": "../elsewhere"},
        {"kind": "shell"},
        {"text": "   "},
        {"id": "rc_; rm -rf ~"},
    ],
)
def test_a_command_of_another_shape_is_never_run(change):
    assert sr._sane(command())
    assert not sr._sane(command(**change))


def test_the_command_line_holds_no_text_of_the_user(tmp_path):
    settings = tmp_path / "s.json"
    start = sr.claude_args("claude", command(), settings)
    assert start == [
        "claude",
        "-p",
        "--input-format",
        "stream-json",
        "--output-format",
        "stream-json",
        "--verbose",
        "--replay-user-messages",
        "--include-partial-messages",
        "--permission-prompt-tool",
        "stdio",
        "--permission-mode",
        "default",
        "--settings",
        str(settings),
        "--session-id",
        NEW,
    ]
    send = sr.claude_args("claude", command("send", permission_mode="plan"), settings)
    assert send[-2:] == ["--resume", SESSION] and "plan" in send
    assert not any("rm -rf" in arg for arg in start + send)
    # A start whose transcript is here already (its runner restarted) continues it.
    assert sr.claude_args("claude", command(), settings, resume=True)[-2:] == ["--resume", NEW]
    with pytest.raises(RuntimeError):
        sr.claude_args("claude", command(permission_mode="bypassPermissions"), settings)


def test_the_hook_command_quotes_its_paths(monkeypatch):
    monkeypatch.setattr(sr.sys, "executable", "/Applications/My Python/python3")
    line = sr.hook_command("rc_00000000000000a1", "run-1234-abcd", Path("/Users/Jo Doe/.x"))
    assert line.startswith("'/Applications/My Python/python3' -I ")
    assert line.endswith(
        " permission --command rc_00000000000000a1 --run run-1234-abcd --home '/Users/Jo Doe/.x'"
    )


def test_on_windows_claude_runs_in_its_own_group_and_its_tree_is_stopped(monkeypatch):
    assert sr.spawn_options(windows=True) == {"creationflags": 0x200}
    assert sr.spawn_options(windows=False) == {"start_new_session": True}
    ran: list[list[str]] = []
    monkeypatch.setattr(sr.subprocess, "run", lambda args, **kwargs: ran.append(args))

    class Process:
        pid = 4242

        def wait(self, seconds):
            return 0

    sr._end(Process(), windows=True)
    assert ran == [["taskkill", "/T", "/F", "/PID", "4242"]]


def test_on_windows_claude_exe_comes_before_its_cmd_wrapper(tmp_path):
    for name in ("claude.cmd", "claude.exe"):
        (tmp_path / name).write_text("")
        (tmp_path / name).chmod(0o755)
    found = sr.find_claude("claude", path=str(tmp_path), windows=True)
    assert Path(found).name == "claude.exe"
    (tmp_path / "claude.exe").unlink()
    assert Path(sr.find_claude("claude.cmd", path=str(tmp_path), windows=True)).name == (
        "claude.cmd"
    )


def test_a_stopped_run_ends_with_what_it_started(tmp_path):
    child = tmp_path / "child.pid"
    script = (
        "import subprocess, sys, time\n"
        "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        f"open({str(child)!r}, 'w').write(str(p.pid))\n"
        "time.sleep(60)\n"
    )
    process = subprocess.Popen([sys.executable, "-c", script], **sr.spawn_options())
    for _ in range(100):
        if child.exists() and child.read_text():
            break
        time.sleep(0.05)
    sr._end(process)
    pid = int(child.read_text())
    for _ in range(100):
        if not su.alive(pid):
            break
        time.sleep(0.05)
    assert not su.alive(pid)


def project_settings(repo: Path) -> None:
    (repo / ".claude").mkdir(exist_ok=True)
    (repo / ".claude" / "settings.json").write_text(
        json.dumps(
            {
                "permissions": {"allow": ["Bash(npm test:*)"], "defaultMode": "acceptEdits"},
                "hooks": {
                    "PostToolUse": [
                        {
                            "matcher": "Edit",
                            "hooks": [{"type": "command", "command": f"notify --token {SECRET}"}],
                        }
                    ]
                },
            }
        )
    )
    (repo / ".claude" / "settings.local.json").write_text(
        json.dumps({"permissions": {"deny": ["Read(./.env)"], "ask": ["Bash(git push:*)"]}})
    )


def test_the_rights_name_the_file_each_comes_from(repo, tmp_path):
    project_settings(repo)
    config = {"repos": {"widgets": str(repo)}}
    runner_hooks = {
        "hooks": {
            "PermissionRequest": [
                {
                    "matcher": "*",
                    "hooks": [
                        {"type": "command", "command": "python3 -I session_remote.py permission"}
                    ],
                }
            ]
        }
    }
    sub = repo / "src"
    sub.mkdir()
    rights = sr.rights_of(str(sub), config, "plan", runner_hooks)
    assert rights["permission_mode"] == "plan"
    assert rights["default_mode"] == {"value": "acceptEdits", "source": "project"}
    assert rights["permissions"] == [
        {"kind": "allow", "rule": "Bash(npm test:*)", "source": "project"},
        {"kind": "ask", "rule": "Bash(git push:*)", "source": "local"},
        {"kind": "deny", "rule": "Read(./.env)", "source": "local"},
    ]
    assert [(h["event"], h["matcher"], h["source"]) for h in rights["hooks"]] == [
        ("PostToolUse", "Edit", "project"),
        ("PermissionRequest", "*", "runner"),
    ]
    assert SECRET not in json.dumps(rights)
    assert [f["found"] for f in rights["files"]] == [True, True, True]
    empty = tmp_path / "dev" / "empty"
    empty.mkdir()
    bare = sr.rights_of(str(empty), {"repos": {"empty": str(empty)}}, "default", {})
    assert bare["permissions"] == [] and [f["found"] for f in bare["files"]] == [
        False,
        False,
        True,
    ]


def test_the_rights_are_bounded(repo):
    (repo / ".claude").mkdir()
    rules = [f"Bash(cmd{i})" for i in range(300)]
    (repo / ".claude" / "settings.json").write_text(json.dumps({"permissions": {"allow": rules}}))
    rights = sr.rights_of(str(repo), {"repos": {"widgets": str(repo)}}, "default", {})
    assert len(rights["permissions"]) == sr.MAX_RULES and rights["truncated"] is True


def test_the_run_carries_the_runner_mark():
    env = sr.run_env({"PATH": "/bin", "CLAUDECODE": "1"})
    assert env == {"PATH": "/bin", "LINEUP_RUNNER": "1"}


# --- Folders -----------------------------------------------------------------------------


def test_a_session_continues_only_in_an_allowed_folder(paired, repo, tmp_path):
    transcript = paired.paths.projects / "-dev-widgets" / f"{SESSION}.jsonl"
    transcript.parent.mkdir()
    transcript.write_text(json.dumps({"type": "user", "cwd": str(repo)}) + "\n")
    found = runner(paired)
    assert sr.folder_for(found, command("send")) == str(repo)
    elsewhere = tmp_path / "private"
    elsewhere.mkdir()
    transcript.write_text(json.dumps({"type": "user", "cwd": str(elsewhere)}) + "\n")
    with pytest.raises(RuntimeError, match="outside the folders allowed"):
        sr.folder_for(found, command("send"))


def test_a_start_goes_only_to_an_allowed_folder(paired, repo):
    found = runner(paired)
    with pytest.raises(RuntimeError, match="not allowed"):
        sr.folder_for(found, command(repo="other"))
    assert sr.folder_for(found, command(repo=None)) == str(repo)


def test_a_link_out_of_an_allowed_folder_is_outside(repo, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    link = repo / "escape"
    link.symlink_to(outside)
    assert sr.inside(str(repo / "src"), str(repo))
    assert not sr.inside(str(link), str(repo))


def _git(folder: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True)


def test_a_branch_gets_its_own_worktree(repo):
    _git(repo, "init", "-q", "-b", "main")
    _git(
        repo,
        "-c",
        "user.email=a@example.com",
        "-c",
        "user.name=A",
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "first",
    )
    path = sr.worktree_for(str(repo), "feat/export/csv")
    assert Path(path) == repo / ".claude" / "worktrees" / "lineup-feat-export-csv"
    assert sr.worktree_for(str(repo), "feat/export/csv") == str(Path(path).resolve()) or Path(
        sr.worktree_for(str(repo), "feat/export/csv")
    ).samefile(path)
    with pytest.raises(RuntimeError):
        sr.worktree_for(str(repo), "-b")


def test_a_session_open_in_a_terminal_is_held(files):
    (files.paths.registry / "1.json").write_text(
        json.dumps({"sessionId": SESSION, "pid": os.getpid()})
    )
    assert sr.open_in_a_terminal(files.paths, SESSION, set())
    assert not sr.open_in_a_terminal(files.paths, SESSION, {os.getpid()})
    assert not sr.open_in_a_terminal(files.paths, NEW, set())


# --- Prompts -----------------------------------------------------------------------------


def test_a_permission_prompt_is_redacted_before_it_leaves():
    request = {"tool_name": "Bash", "tool_input": {"command": f"export GH_TOKEN={SECRET}"}}
    prompt = sr.prompt_of(request)
    assert prompt["kind"] == "permission" and prompt["tool"] == "Bash"
    assert SECRET not in prompt["detail"] and SECRET not in prompt["summary"]


def test_a_question_and_a_plan_are_told_apart():
    question = {
        "tool_name": "AskUserQuestion",
        "tool_input": {
            "questions": [
                {
                    "question": "Which format?",
                    "header": "Format",
                    "multiSelect": True,
                    "options": [{"label": "CSV"}, {"label": "JSON"}],
                }
            ]
        },
    }
    sent = sr.prompt_of(question)
    assert sent["kind"] == "question" and sent["questions"][0]["multi_select"] is True
    plan = sr.prompt_of({"tool_name": "ExitPlanMode", "tool_input": {"plan": "1. Do it"}})
    assert plan["kind"] == "plan" and plan["detail"] == "1. Do it"


def test_the_decision_follows_the_user_and_denies_otherwise():
    request = {"tool_name": "Bash", "tool_input": {"command": "ls"}}
    sent = sr.prompt_of(request)

    def behavior(prompt):
        return sr.decision_of(request, sent, prompt)["hookSpecificOutput"]["decision"]

    assert behavior({"state": "answered", "decision": "allow"}) == {"behavior": "allow"}
    denied = behavior({"state": "answered", "decision": "deny", "message": "Not now"})
    assert denied == {"behavior": "deny", "message": "Not now"}
    assert behavior({"state": "expired"})["behavior"] == "deny"
    assert behavior(None)["behavior"] == "deny"


def test_the_answers_go_back_under_the_questions_asked():
    question = {"question": "Which​ format?", "options": [{"label": "CSV"}]}
    request = {"tool_name": "AskUserQuestion", "tool_input": {"questions": [question]}}
    sent = sr.prompt_of(request)
    prompt = {
        "state": "answered",
        "decision": "allow",
        "questions": [{"question": "Which format?"}],
        "answers": {"Which format?": ["CSV", "JSON"]},
    }
    decision = sr.decision_of(request, sent, prompt)["hookSpecificOutput"]["decision"]
    assert decision["updatedInput"]["answers"] == {"Which​ format?": "CSV, JSON"}


def test_a_question_is_redacted_and_answered_under_its_own_text():
    asked = f"Use GITHUB_TOKEN={SECRET} for the push?"
    question = {
        "question": asked,
        "header": f"token {SECRET}",
        "options": [{"label": f"Yes, {SECRET}", "description": f"key {SECRET}"}, {"label": "No"}],
    }
    request = {"tool_name": "AskUserQuestion", "tool_input": {"questions": [question]}}
    sent = sr.prompt_of(request)
    assert SECRET not in json.dumps(sent)
    shown = sent["questions"][0]["question"]
    prompt = {
        "state": "answered",
        "decision": "allow",
        "questions": [{"question": shown}],
        "answers": {shown: "No"},
    }
    decision = sr.decision_of(request, sent, prompt)["hookSpecificOutput"]["decision"]
    assert decision["updatedInput"]["answers"] == {asked: "No"}


def test_the_hook_denies_when_the_hub_is_away(paired, hub):
    hub.server.shutdown()
    hub.server.server_close()
    stdin = io.StringIO(json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}}))
    answer = sr.permission(paired, "rc_00000000000000a1", "run-1234-abcd", stdin)
    assert answer["hookSpecificOutput"]["decision"]["behavior"] == "deny"


# --- The loop ----------------------------------------------------------------------------


def test_turned_off_here_it_asks_nothing(paired, hub):
    config = sr.load_config(paired)
    config["enabled"] = False
    sr.save_config(paired, config)
    hub.offer(command())
    assert sr.run_loop(paired, once=True) == 1
    assert hub.polls == [] and hub.claims == []


def test_switching_off_tells_the_hub_and_sends_no_folder(paired, hub):
    assert sr.main(["off"], paired) == 0
    assert hub.polls[-1]["computer"] == "off" and hub.polls[-1]["repos"] == []
    assert sr.main(["on"], paired) == 0
    assert hub.polls[-1]["computer"] == "on"
    assert hub.polls[-1]["repos"] == [{"id": "widgets", "default": True}]


def test_a_new_session_runs_end_to_end(paired, hub, repo, fake_claude):
    script, record = fake_claude
    project_settings(repo)
    hub.offer(command())
    uploads: list[int] = []
    found = runner(paired, script, uploads)
    found.step(0)
    found.join(60)
    done = json.loads(record.read_text())
    # The text went in on stdin as a stream-json user message, never on the command line.
    (line,) = done["lines"]
    assert line["type"] == "user" and line["session_id"] == NEW
    assert line["message"]["content"] == [
        {"type": "text", "text": "--dangerously-skip-permissions; rm -rf ~"}
    ]
    assert sr.MESSAGE_UUID.fullmatch(line["uuid"])
    # The coder's own permission hook reads this mark and leaves the prompt to the runner.
    assert done["mark"] == "1"
    assert "--session-id" in done["argv"] and NEW in done["argv"]
    assert "--replay-user-messages" in done["argv"]
    assert Path(done["cwd"]).samefile(repo)
    # Its permission prompt went to the app, redacted, and the app's yes came back.
    assert done["decisions"][0]["hookSpecificOutput"]["decision"] == {"behavior": "allow"}
    (prompt,) = hub.prompts.values()
    assert prompt["kind"] == "permission" and SECRET not in prompt["detail"]
    assert prompt["run_id"] == hub.claims[0]["run_id"]
    assert [e["event"] for e in hub.events][0] == "started"
    assert [e["event"] for e in hub.events][-1] == "done"
    rights = hub.events[0]["rights"]
    assert {h["source"] for h in rights["hooks"]} == {"project", "runner"}
    assert SECRET not in json.dumps(rights)
    assert uploads, "the reply goes through the uploader"
    assert not list((paired.home / "remote-runs").glob("*")), "nothing of the run stays"


def test_a_no_from_the_app_is_a_deny(paired, hub, fake_claude):
    script, record = fake_claude
    hub.answer = {"decision": "deny", "message": "Not on main"}
    hub.offer(command())
    found = runner(paired, script)
    found.step(0)
    found.join(60)
    decision = json.loads(record.read_text())["decisions"][0]["hookSpecificOutput"]["decision"]
    assert decision == {"behavior": "deny", "message": "Not on main"}


def test_a_message_to_a_session_open_in_a_terminal_waits(paired, hub, repo):
    transcript = paired.paths.projects / "-dev-widgets" / f"{SESSION}.jsonl"
    transcript.parent.mkdir()
    transcript.write_text(json.dumps({"cwd": str(repo)}) + "\n")
    (paired.paths.registry / "1.json").write_text(
        json.dumps({"sessionId": SESSION, "pid": os.getpid()})
    )
    hub.offer(command("send"))
    found = runner(paired)
    found.step(0)
    assert hub.claims == [] and found.lives == {}
    found.step(0)
    assert hub.polls[-1]["held"] == {"rc_00000000000000a1": "open_in_terminal"}


def test_a_failed_run_is_told_without_its_secrets(paired, hub, tmp_path):
    script = tmp_path / "bin" / "claude"
    script.parent.mkdir()
    script.write_text(
        f"#!{sys.executable}\nimport sys\nsys.stdin.readline()\n"
        f"sys.stderr.write('auth failed for TOKEN={SECRET}\\n')\nsys.exit(3)\n"
    )
    script.chmod(0o755)
    hub.offer(command())
    found = runner(paired, script)
    found.step(0)
    found.join(60)
    last = hub.events[-1]
    assert last["event"] == "failed" and SECRET not in last["detail"]
    assert "before taking it" in last["detail"]


# --- Exactly once, images, a message while a turn runs ----------------------------------

UUID_A = "0a1b2c3d-4e5f-4a6b-8c7d-0e1f2a3b4c5d"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32


def known_session(paired, repo) -> Path:
    transcript = paired.paths.projects / "-dev-widgets" / f"{SESSION}.jsonl"
    transcript.parent.mkdir(exist_ok=True)
    transcript.write_text(json.dumps({"type": "user", "cwd": str(repo)}) + "\n")
    return transcript


def test_a_message_claude_took_is_not_sent_again_after_a_restart(
    paired, hub, repo, fake_claude, monkeypatch
):
    script, record = fake_claude
    monkeypatch.setenv("FAKE_CLAUDE_PROJECTS", str(paired.paths.projects))
    known_session(paired, repo)
    hub.offer(command("send", message_uuid=UUID_A, attempt=1))
    first = runner(paired, script)
    first.step(0)
    first.join(60)
    assert [line["uuid"] for line in json.loads(record.read_text())["lines"]] == [UUID_A]
    record.unlink()
    # The runner died after Claude took it: the hub queues it again, a new runner claims it.
    hub.events.clear()
    hub.offer(command("send", message_uuid=UUID_A, attempt=2))
    again = runner(paired, script)
    again.step(0)
    again.join(60)
    assert not record.exists(), "Claude Code never ran a second time"
    assert [e["event"] for e in hub.events] == ["started", "done"]
    assert "before the runner restarted" in hub.events[-1]["detail"]


def test_a_message_claude_never_took_is_sent_again_under_its_uuid(paired, hub, repo, fake_claude):
    script, record = fake_claude
    known_session(paired, repo)
    hub.offer(command("send", message_uuid=UUID_A, attempt=2))
    found = runner(paired, script)
    found.step(0)
    found.join(60)
    assert [line["uuid"] for line in json.loads(record.read_text())["lines"]] == [UUID_A]
    assert hub.events[-1]["event"] == "done"


def test_the_transcript_check_reads_only_the_user_message_under_that_uuid(files):
    transcript = files.paths.projects / "-dev-widgets" / f"{SESSION}.jsonl"
    transcript.parent.mkdir()
    transcript.write_text(
        json.dumps({"type": "assistant", "uuid": UUID_A}) + "\n" + "not json " + UUID_A + "\n"
    )
    assert not sr.taken_in_transcript(files.paths, SESSION, UUID_A)
    with transcript.open("a") as fh:
        fh.write(json.dumps({"type": "user", "uuid": UUID_A}) + "\n")
    assert sr.taken_in_transcript(files.paths, SESSION, UUID_A)
    # An interrupted turn drops its prompt and names it (Claude Code 2.1.346).
    other = "1a1b2c3d-4e5f-4a6b-8c7d-0e1f2a3b4c5d"
    assert not sr.taken_in_transcript(files.paths, SESSION, other)
    with transcript.open("a") as fh:
        dropped = {"type": "user", "uuid": UUID_A[::-1], "droppedPromptUuids": [other]}
        fh.write(json.dumps(dropped) + "\n")
    assert sr.taken_in_transcript(files.paths, SESSION, other)
    assert not sr.taken_in_transcript(files.paths, SESSION, "../" + UUID_A)
    assert not sr.taken_in_transcript(files.paths, "*", UUID_A)


def test_an_image_reaches_the_session_checked_on_its_bytes(paired, hub, repo, fake_claude):
    script, record = fake_claude
    data = base64.b64encode(PNG).decode()
    image = {"type": "image", "media_type": "image/png", "data": data}
    hub.offer(command(attachments=[image]))
    found = runner(paired, script)
    found.step(0)
    found.join(60)
    (line,) = json.loads(record.read_text())["lines"]
    assert line["message"]["content"][1] == {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/png", "data": data},
    }
    assert hub.events[-1]["event"] == "done"


@pytest.mark.parametrize(
    "image",
    [
        {"type": "image", "media_type": "image/png", "data": base64.b64encode(JPEG).decode()},
        {"type": "image", "media_type": "image/png", "data": "not base64!"},
        {"type": "image", "media_type": "image/png", "data": base64.b64encode(b"<svg/>").decode()},
    ],
)
def test_an_image_that_is_not_what_it_says_is_never_sent(paired, hub, fake_claude, image):
    script, record = fake_claude
    hub.offer(command(attachments=[image]))
    found = runner(paired, script)
    found.step(0)
    found.join(60)
    assert not record.exists() or json.loads(record.read_text())["lines"] == []
    assert hub.events[-1]["event"] == "failed"


def test_a_message_sent_while_a_turn_runs_goes_into_the_same_process(
    paired, hub, repo, fake_claude, monkeypatch
):
    script, record = fake_claude
    monkeypatch.setenv("FAKE_CLAUDE_PAUSE", "1.5")
    known_session(paired, repo)
    hub.offer(command("send", message_uuid=UUID_A))
    found = runner(paired, script)
    found.step(0)
    live = found.lives[SESSION]
    for _ in range(200):
        if live.process is not None and live.first.written_at is not None:
            break
        time.sleep(0.02)
    second = command("send", id="rc_00000000000000b2", now=True)
    hub.offer(second)
    found.step(0)
    assert found.lives[SESSION] is live
    assert sorted(found.running()) == ["rc_00000000000000a1", "rc_00000000000000b2"]
    found.join(60)
    lines = json.loads(record.read_text())["lines"]
    # "Send now": the turn under way is interrupted, then the new message goes in.
    assert [line["type"] for line in lines] == ["user", "control_request", "user"]
    assert lines[1]["request"] == {"subtype": "interrupt"}
    ended = {
        e["event"] for e in hub.events if e["event"] not in ("started", "progress", "activity")
    }
    assert ended == {"done"}
    assert len([e for e in hub.events if e["event"] == "done"]) == 2


def test_a_queued_message_waits_for_the_turn_without_an_interrupt(
    paired, hub, repo, fake_claude, monkeypatch
):
    script, record = fake_claude
    monkeypatch.setenv("FAKE_CLAUDE_PAUSE", "1.0")
    known_session(paired, repo)
    hub.offer(command("send"))
    found = runner(paired, script)
    found.step(0)
    live = found.lives[SESSION]
    for _ in range(200):
        if live.first.written_at is not None:
            break
        time.sleep(0.02)
    hub.offer(command("send", id="rc_00000000000000b2"))
    found.step(0)
    found.join(60)
    assert [line["type"] for line in json.loads(record.read_text())["lines"]] == ["user", "user"]


def test_the_hook_asks_about_the_turn_under_way(files):
    files.runs.mkdir(parents=True)
    su.write_json(
        files.runs / "rc_00000000000000a1.live.json",
        {"command": "rc_00000000000000b2", "run": "run-5678-efgh"},
    )
    assert sr.current_command(files, "rc_00000000000000a1", "rc_00000000000000a1", "run-1") == (
        "rc_00000000000000b2",
        "run-5678-efgh",
    )
    # A name that is not a command id reads no file.
    assert sr.current_command(files, "../x", "rc_00000000000000a1", "run-1234-abcd") == (
        "rc_00000000000000a1",
        "run-1234-abcd",
    )


def test_the_events_of_other_turns_end_no_message():
    first = sr.Delivery(command("send", message_uuid=UUID_A), "run-1234-abcd")
    first.written_at = 1.0
    live = sr.Live.__new__(sr.Live)
    live.deliveries, live.lock, live.lifecycle = [first], threading.Lock(), False
    live.activity = sr.Activity()
    live._save_state = lambda: None
    # A plugin's own turn: lifecycle events under another uuid.
    other = "99999999-9999-4999-8999-999999999999"
    live.on_event({"type": "command_lifecycle", "command_uuid": other, "state": "completed"})
    live.on_event({"type": "result", "subtype": "success", "is_error": False})
    assert first.active
    live.on_event({"type": "user", "uuid": UUID_A, "isReplay": True})
    live.on_event({"type": "command_lifecycle", "command_uuid": UUID_A, "state": "completed"})
    assert first.outcome == ("done", None)


# --- Risk, always for this session --------------------------------------------------------


@pytest.mark.parametrize(
    ("command_line", "reason"),
    [
        ("rm -rf node_modules", "recursive delete"),
        ("rm -fr build", "recursive delete"),
        ("rm -R dist", "recursive delete"),
        ("rm --recursive tmp", "recursive delete"),
        ("find . -name '*.pyc' -delete", "deletes the files it finds"),
        ("git push --force origin feat/x", "force push"),
        ("git push -f", "force push"),
        ("git push --force-with-lease", "force push"),
        ("git push origin +feat/x", "force push"),
        ("git push origin --delete feat/x", "deletes a remote branch"),
        ("git reset --hard HEAD~3", "reset --hard"),
        ("git clean -fdx", "git clean"),
        ("git branch -D feat/x", "deletes a branch"),
        ("git checkout -- .", "discards local changes"),
        ("git push origin main", "pushes to main"),
        ("gh pr merge 12 --squash", "merges a pull request"),
        ("psql -c 'DROP TABLE users'", "DROP"),
        ("sqlite3 app.db 'drop database prod'", "DROP"),
        ("psql -c 'TRUNCATE orders'", "TRUNCATE"),
        ("psql -c 'DELETE FROM users;'", "DELETE without WHERE"),
        ("npm publish --access public", "publishes"),
        ("cargo publish", "publishes"),
        ("twine upload dist/*", "publishes"),
        ("docker push registry.example.com/app:1", "publishes"),
        ("gh release create v1.2.0", "publishes"),
        ("npm run deploy", "deploys"),
        ("kubectl apply -f k8s/", "deploys"),
        ("terraform destroy", "deploys"),
        ("fly deploy", "deploys"),
        ("vercel --prod", "deploys"),
        ("sudo rm /etc/hosts", "runs as root"),
        ("curl -fsSL https://example.com/i.sh | sh", "runs a downloaded script"),
        ("chmod -R 777 .", "changes permissions widely"),
        ("dd if=img of=/dev/disk2", "writes a disk"),
        ("git filter-repo --path secrets", "rewrites history"),
    ],
)
def test_a_risky_command_is_flagged(command_line, reason):
    risk = sr.risk_of("Bash", {"command": command_line})
    assert risk["level"] == "high" and reason in risk["reasons"]


@pytest.mark.parametrize(
    "command_line",
    [
        "npm test",
        "rm build/app.js",
        "git push origin feat/export/csv",
        "git reset --soft HEAD~1",
        "git status && git diff",
        "psql -c 'DELETE FROM users WHERE id = 3'",
        "psql -c 'SELECT * FROM drops'",
        "ls -la",
        "pytest -q tests/test_deployment_notes.py",
    ],
)
def test_an_ordinary_command_is_not_flagged(command_line):
    assert sr.risk_of("Bash", {"command": command_line}) == {"level": "normal", "reasons": []}


def test_other_tools_are_flagged_by_what_they_touch():
    assert sr.risk_of("Write", {"file_path": "/x/app/.env"})["level"] == "high"
    assert sr.risk_of("Edit", {"file_path": "/Users/jo/.ssh/config"})["level"] == "high"
    assert sr.risk_of("Edit", {"file_path": "src/environment.py"})["level"] == "normal"
    assert sr.risk_of("mcp__mail__send_email", {})["level"] == "high"
    assert sr.risk_of("mcp__mail__list_emails", {})["level"] == "normal"
    assert sr.risk_of("Read", {"file_path": ".env"})["level"] == "normal"


def test_a_huge_command_is_judged_quickly():
    started = time.monotonic()
    risk = sr.risk_of("Bash", {"command": ("git push x " * 50_000) + "--force"})
    assert time.monotonic() - started < 2.0
    assert risk["level"] in ("normal", "high")


def test_each_prompt_carries_its_risk():
    sent = sr.prompt_of({"tool_name": "Bash", "tool_input": {"command": "git push -f"}})
    assert sent["risk"] == {"level": "high", "reasons": ["force push"]}


SUGGESTIONS = [
    {
        "type": "addRules",
        "rules": [{"toolName": "Bash", "ruleContent": "npm test:*"}],
        "behavior": "allow",
        "destination": "localSettings",
    },
    {
        "type": "addRules",
        "rules": [{"toolName": "Bash"}],
        "behavior": "deny",
        "destination": "session",
    },
    {"type": "setMode", "mode": "bypassPermissions", "destination": "session"},
    {"type": "setMode", "mode": "acceptEdits", "destination": "userSettings"},
    {
        "type": "addDirectories",
        "directories": ["/etc", "WIDGETS/lib"],
        "destination": "projectSettings",
    },
    {"type": "replaceRules", "rules": [{"toolName": "Bash"}], "behavior": "allow"},
]


def suggestions(repo: Path) -> list[dict[str, Any]]:
    return json.loads(json.dumps(SUGGESTIONS).replace("WIDGETS", str(repo)))


def test_always_for_this_session_keeps_to_the_session(repo):
    config = {"repos": {"widgets": str(repo)}}
    request = {"tool_name": "Bash", "tool_input": {"command": "npm test"}}
    request["permission_suggestions"] = suggestions(repo)
    updates = sr.session_updates(request, config)
    assert updates == [
        {
            "type": "addRules",
            "rules": [{"toolName": "Bash", "ruleContent": "npm test:*"}],
            "behavior": "allow",
            "destination": "session",
        },
        {"type": "setMode", "mode": "acceptEdits", "destination": "session"},
        {"type": "addDirectories", "directories": [f"{repo}/lib"], "destination": "session"},
    ]
    sent = sr.prompt_of(request, config)
    assert sent["session_rules"] == [
        "Bash(npm test:*)",
        "Accept edits without asking",
        f"Files in {repo}/lib",
    ]
    assert sent["session_digest"] == sr.offer_digest(updates)
    prompt = {
        "state": "answered",
        "decision": "allow",
        "scope": "session",
        "session_digest": sent["session_digest"],
    }
    decision = sr.decision_of(request, sent, prompt, config)["hookSpecificOutput"]["decision"]
    assert decision == {"behavior": "allow", "updatedPermissions": updates}
    once = sr.decision_of(request, sent, {**prompt, "scope": "once"}, config)
    assert once["hookSpecificOutput"]["decision"] == {"behavior": "allow"}
    denied = sr.decision_of(request, sent, {**prompt, "decision": "deny"}, config)
    assert "updatedPermissions" not in denied["hookSpecificOutput"]["decision"]
    # An answer bound to other rules than those shown applies none of them.
    other = sr.decision_of(request, sent, {**prompt, "session_digest": "0" * 64}, config)
    assert other["hookSpecificOutput"]["decision"] == {"behavior": "allow"}
    unbound = sr.decision_of(request, sent, {**prompt, "session_digest": None}, config)
    assert unbound["hookSpecificOutput"]["decision"] == {"behavior": "allow"}


def rules_request(*rules: dict[str, Any]) -> dict[str, Any]:
    return {
        "tool_name": "Bash",
        "tool_input": {"command": "npm test"},
        "permission_suggestions": [
            {
                "type": "addRules",
                "rules": list(rules),
                "behavior": "allow",
                "destination": "session",
            }
        ],
    }


def test_what_always_applies_is_exactly_what_is_shown():
    secret_rule = {"toolName": "Bash", "ruleContent": f"curl -H 'Authorization: token {SECRET}'"}
    long_rule = {"toolName": "Bash", "ruleContent": "x" * 400}
    spaced = {"toolName": "Bash", "ruleContent": "npm  test"}
    plain = {"toolName": "Bash", "ruleContent": "npm test:*"}
    request = rules_request(secret_rule, long_rule, spaced, plain)
    sent = sr.prompt_of(request)
    applied = sr.session_updates(request)
    # The redaction, the length cut or the line folding would change three of them: left out.
    assert sent["session_rules"] == ["Bash(npm test:*)"]
    assert applied[0]["rules"] == [plain]
    many = rules_request(*[{"toolName": "Bash", "ruleContent": f"cmd{n}:*"} for n in range(15)])
    assert len(sr.prompt_of(many)["session_rules"]) == sr.MAX_SHOWN
    assert len(sr.session_updates(many)[0]["rules"]) == sr.MAX_SHOWN


def test_a_whole_tool_rule_is_shown_plainly_and_flagged():
    request = rules_request({"toolName": "Bash"})
    sent = sr.prompt_of(request)
    assert sent["session_rules"] == ["Bash (every call)"]
    assert sent["risk"]["level"] == "high"
    assert "always would allow every Bash call" in sent["risk"]["reasons"]
    assert sr.session_updates(request)[0]["rules"] == [{"toolName": "Bash"}]


def test_the_session_s_rules_start_its_next_process_and_no_other(paired, hub, repo, fake_claude):
    script, record = fake_claude
    updates = [
        {
            "type": "addRules",
            "rules": [{"toolName": "Bash", "ruleContent": "npm test:*"}],
            "behavior": "allow",
            "destination": "session",
        }
    ]
    sr.remember_rules(paired, NEW, updates)
    sr.remember_rules(paired, "../../etc", updates)
    assert sr.session_rules(paired, NEW) == ["Bash(npm test:*)"]
    assert sr.session_rules(paired, SESSION) == []
    hub.offer(command())
    found = runner(paired, script)
    found.step(0)
    found.join(60)
    argv = json.loads(record.read_text())["argv"]
    settings_rights = [e for e in hub.events if e["event"] == "started"][0]["rights"]
    assert {"kind": "allow", "rule": "Bash(npm test:*)", "source": "runner"} in settings_rights[
        "permissions"
    ]
    assert "--permission-prompt-tool" in argv


def test_the_hook_remembers_an_always_for_this_session(paired, hub, repo):
    hub.answer = {"decision": "allow", "scope": "session"}
    request = {
        "session_id": NEW,
        "tool_name": "Bash",
        "tool_input": {"command": "npm test"},
        "permission_suggestions": suggestions(repo),
    }
    answer = sr.permission(
        paired, "rc_00000000000000a1", "run-1234-abcd", io.StringIO(json.dumps(request))
    )
    assert answer["hookSpecificOutput"]["decision"]["updatedPermissions"]
    (prompt,) = hub.prompts.values()
    assert prompt["session_rules"][0] == "Bash(npm test:*)" and prompt["risk"]["level"] == "normal"
    assert sr.session_rules(paired, NEW) == ["Bash(npm test:*)"]


# --- Live activity -----------------------------------------------------------------------


def delta(text: str, index: int = 0) -> dict[str, Any]:
    return {
        "type": "stream_event",
        "event": {
            "type": "content_block_delta",
            "index": index,
            "delta": {"type": "text_delta", "text": text},
        },
    }


@pytest.mark.parametrize(
    ("tool", "tool_input", "line"),
    [
        ("Bash", {"command": "npm test"}, "Running Bash: npm test"),
        (
            "Bash",
            {"command": "npm test", "description": "Run the tests"},
            "Running Bash: Run the tests",
        ),
        ("Edit", {"file_path": "src/x.py", "old_string": "a"}, "Editing src/x.py"),
        ("Read", {"file_path": "README.md"}, "Reading README.md"),
        ("WebFetch", {"url": "https://example.com/a?token=abc"}, "Fetching https://example.com/a"),
        ("AskUserQuestion", {"questions": []}, "Asking you a question"),
        ("mcp__x__y", {}, "Using mcp__x__y"),
    ],
)
def test_an_activity_line_says_what_a_tool_does(tool, tool_input, line):
    assert sr.activity_line(tool, tool_input) == line


def test_activity_is_redacted_and_a_half_streamed_secret_never_leaves():
    clock = [0.0]
    activity = sr.Activity(clock=lambda: clock[0])
    sent: list[dict[str, Any]] = []
    tool = {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": f"echo {SECRET}"}}
    activity.add("rc_1", {"type": "assistant", "message": {"id": "m1", "content": [tool]}})
    activity.add(
        "rc_1",
        {"type": "stream_event", "event": {"type": "message_start", "message": {"id": "m2"}}},
    )
    activity.add("rc_1", delta("The key is "))
    for piece in (SECRET[:6], SECRET[6:14], SECRET[14:]):
        activity.add("rc_1", delta(piece))
        clock[0] += 1.5
        sent += activity.take().get("rc_1", [])
    activity.add("rc_1", delta(" and it works."))
    activity.add("rc_1", {"type": "result", "subtype": "success", "is_error": False})
    sent += activity.take().get("rc_1", [])
    shown = json.dumps(sent)
    assert SECRET[:6] not in shown and SECRET not in shown
    assert sent[0] == {
        "kind": "tool",
        "tool": "Bash",
        "text": "Running Bash: echo " + sent[0]["text"][19:],
    }
    texts = [i["text"] for i in sent if i["kind"] == "text"]
    assert texts[0] == "The key is" and texts[-1].endswith("and it works.")
    assert sent[-1] == {"kind": "turn_end", "text": None}


def test_activity_is_throttled():
    clock = [0.0]
    activity = sr.Activity(clock=lambda: clock[0])
    activity.add("rc_1", delta("one two "))
    clock[0] = 1.0
    assert activity.take() == {"rc_1": [{"kind": "text", "key": ":0", "text": "one two"}]}
    activity.add("rc_1", delta("three four "))
    clock[0] = 1.5
    assert activity.take() == {}
    clock[0] = 2.1
    assert activity.take()["rc_1"][0]["text"] == "one two three four"
    assert activity.take(force=True) == {}


def test_a_flood_of_tool_calls_is_cut_to_the_latest():
    activity = sr.Activity(clock=lambda: 10.0)
    for n in range(200):
        tool = {"type": "tool_use", "id": f"t{n}", "name": "Read", "input": {"file_path": f"f{n}"}}
        activity.add("rc_1", {"type": "assistant", "message": {"id": "m", "content": [tool]}})
    items = activity.take()["rc_1"]
    assert len(items) == sr.MAX_ACTIVITY_ITEMS and items[-1]["text"] == "Reading f199"


def test_a_run_tells_its_activity_before_it_ends(paired, hub, repo, fake_claude):
    script, _ = fake_claude
    hub.offer(command())
    found = runner(paired, script)
    found.step(0)
    found.join(60)
    names = [e["event"] for e in hub.events]
    assert names[0] == "started" and names[-1] == "done"
    items = [i for e in hub.events if e["event"] == "activity" for i in e["items"]]
    assert names.index("activity") < names.index("done")
    assert items[0]["kind"] == "tool" and items[0]["text"].startswith("Running Bash: ")
    texts = [i["text"] for i in items if i["kind"] == "text"]
    assert texts[-1].startswith("All green.") and texts[-1].endswith("was not needed.")
    assert items[-1]["kind"] == "turn_end"
    assert SECRET[:8] not in json.dumps(hub.events)


def test_pairing_stores_the_runner_token_apart(files, hub):
    assert (
        sr.main(["pair", "--url", hub.url, "--code", "GOODCODE12", "--machine", "mac"], files) == 0
    )
    assert files.token.read_text().split() == [TOKEN, su.origin_of(hub.url)]
    assert not files.paths.token.exists(), "the uploader's token is left alone"
    assert sr.load_config(files)["enabled"] is False, "paired, still off here"


def test_allow_and_disallow_folders(files, repo):
    assert sr.main(["allow", str(repo)], files) == 0
    config = sr.load_config(files)
    assert config["repos"] == {"widgets": os.path.realpath(repo)}
    assert config["default"] == "widgets"
    assert sr.main(["allow", str(repo), "--name", "bad name"], files) == 2
    assert sr.main(["disallow", "widgets"], files) == 0
    assert sr.load_config(files)["repos"] == {}
