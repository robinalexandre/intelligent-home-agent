"""The session runner (clients/session_upload/session_remote.py), against a fake hub on
localhost and a stand-in for Claude Code that calls the runner's permission hook."""

from __future__ import annotations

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


FAKE_CLAUDE = r"""
import json, os, subprocess, sys
record = {"argv": sys.argv[1:], "cwd": os.getcwd(), "stdin": sys.stdin.read(),
          "mark": os.environ.get("LINEUP_RUNNER")}
settings = json.load(open(sys.argv[sys.argv.index("--settings") + 1]))
hook = settings["hooks"]["PermissionRequest"][0]["hooks"][0]["command"]
request = {"hook_event_name": "PermissionRequest", "tool_name": "Bash",
           "tool_input": {"command": "GITHUB_TOKEN=%s npm test", "description": "Run tests"}}
done = subprocess.run(hook, shell=True, input=json.dumps(request), capture_output=True,
                      text=True)
record["decision"] = json.loads(done.stdout or "{}")
json.dump(record, open(os.environ["FAKE_CLAUDE_RECORD"], "w"))
print(json.dumps({"type": "system", "subtype": "init"}))
print(json.dumps({"type": "result", "subtype": "success", "is_error": False}))
"""


@pytest.fixture
def fake_claude(tmp_path, monkeypatch):
    script = tmp_path / "bin" / "claude"
    script.parent.mkdir()
    script.write_text(f"#!{sys.executable}\n" + FAKE_CLAUDE % SECRET, encoding="utf-8")
    script.chmod(0o755)
    record = tmp_path / "record.json"
    monkeypatch.setenv("FAKE_CLAUDE_RECORD", str(record))
    return script, record


def runner(files, claude=None, uploads=None):
    hub = sr.hub_of(files)
    assert hub is not None
    uploaded = uploads if uploads is not None else []
    return sr.Runner(
        files, hub, sr.load_config(files), str(claude or "claude"), lambda: uploaded.append(1)
    )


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
        "--output-format",
        "stream-json",
        "--verbose",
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
    run = sr.Run(runner(paired), command("send"), "run-1234-abcd")
    assert run.folder() == str(repo)
    elsewhere = tmp_path / "private"
    elsewhere.mkdir()
    transcript.write_text(json.dumps({"type": "user", "cwd": str(elsewhere)}) + "\n")
    with pytest.raises(RuntimeError, match="outside the folders allowed"):
        run.folder()


def test_a_start_goes_only_to_an_allowed_folder(paired, repo):
    run = sr.Run(runner(paired), command(repo="other"), "run-1234-abcd")
    with pytest.raises(RuntimeError, match="not allowed"):
        run.folder()
    assert sr.Run(runner(paired), command(repo=None), "run-1234-abcd").folder() == str(repo)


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
    for run in list(found.runs.values()):
        run.thread.join(60)
    done = json.loads(record.read_text())
    # The text went in on stdin, never on the command line.
    assert done["stdin"] == "--dangerously-skip-permissions; rm -rf ~"
    # The coder's own permission hook reads this mark and leaves the prompt to the runner.
    assert done["mark"] == "1"
    assert "--session-id" in done["argv"] and NEW in done["argv"]
    assert Path(done["cwd"]).samefile(repo)
    # Its permission prompt went to the app, redacted, and the app's yes came back.
    assert done["decision"]["hookSpecificOutput"]["decision"] == {"behavior": "allow"}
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
    for run in list(found.runs.values()):
        run.thread.join(60)
    decision = json.loads(record.read_text())["decision"]["hookSpecificOutput"]["decision"]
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
    assert hub.claims == [] and found.runs == {}
    found.step(0)
    assert hub.polls[-1]["held"] == {"rc_00000000000000a1": "open_in_terminal"}


def test_a_failed_run_is_told_without_its_secrets(paired, hub, tmp_path):
    script = tmp_path / "bin" / "claude"
    script.parent.mkdir()
    script.write_text(
        f"#!{sys.executable}\nimport sys\nsys.stdin.read()\n"
        f"sys.stderr.write('auth failed for TOKEN={SECRET}\\n')\nsys.exit(3)\n"
    )
    script.chmod(0o755)
    hub.offer(command())
    found = runner(paired, script)
    found.step(0)
    for run in list(found.runs.values()):
        run.thread.join(60)
    last = hub.events[-1]
    assert last["event"] == "failed" and SECRET not in last["detail"]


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
