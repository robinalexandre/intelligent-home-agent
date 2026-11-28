"""The coder service's HTTP layer, with Claude Code replaced by a scripted turn."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from coder import app as coder
from coder import cleanup

AUTH = {"Authorization": "Bearer coder-secret"}


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(coder, "WORK", tmp_path)
    monkeypatch.setattr(coder, "TOKEN", "coder-secret")

    async def clone(repo: str, branch: str, into: Path) -> Path:
        target = into / repo.rsplit("/", 1)[-1]
        target.mkdir(parents=True)
        (target / "CLONED").write_text(f"{repo}@{branch}")
        return target

    monkeypatch.setattr(coder, "clone", clone)
    if hasattr(coder.app.state, "jobs"):
        del coder.app.state.jobs
    with TestClient(coder.app) as test_client:
        yield test_client


def wait_until(client: TestClient, job: str, status: str, timeout: float = 2) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        data = client.get(f"/jobs/{job}/events", headers=AUTH).json()
        if data["status"] == status:
            return data
        time.sleep(0.02)
    raise AssertionError(f"job {job} never became {status}: {data}")


def scripted(*turns: list[dict[str, Any]]):
    """A run_turn that plays one scripted turn per call and records what it was asked."""
    calls: list[dict[str, Any]] = []
    script = list(turns)

    async def run_turn(prompt, cwd, resume, keep=None, *, model="", remote=None):
        calls.append({"prompt": prompt, "cwd": cwd, "resume": resume, "model": model})
        for item in script.pop(0):
            yield item

    run_turn.calls = calls  # type: ignore[attr-defined]
    return run_turn


def test_a_job_clones_the_repo_runs_a_turn_and_keeps_its_events(client, monkeypatch, tmp_path):
    run_turn = scripted(
        [
            {"kind": "session", "text": "sess-1"},
            {"kind": "tool", "text": "Bash"},
            {"kind": "said", "text": "PR: https://github.com/me/shop/pull/1"},
            {"kind": "result", "text": "done", "is_error": False},
        ]
    )
    monkeypatch.setattr(coder, "run_turn", run_turn)

    resp = client.post(
        "/jobs",
        json={
            "id": "ab12",
            "title": "Fix",
            "brief": "Fix it.",
            "repo": "me/shop",
            "branch": "dev",
            "model": "claude-sonnet-5-5",
        },
        headers=AUTH,
    )
    assert resp.status_code == 200 and resp.json()["session"] == "ab12"
    data = wait_until(client, "ab12", "idle")

    assert run_turn.calls == [
        {
            "prompt": "Fix it.",
            "cwd": str(tmp_path / "ab12" / "shop"),
            "resume": "",
            "model": "claude-sonnet-5-5",
        }
    ]
    assert data["model"] == "claude-sonnet-5-5"
    assert (tmp_path / "ab12" / "shop" / "CLONED").read_text() == "me/shop@dev"
    assert [(e["n"], e["kind"], e["text"], e["status"]) for e in data["events"]] == [
        (1, "tool", "Bash", ""),
        (2, "said", "PR: https://github.com/me/shop/pull/1", ""),
        (3, "stopped", "", "idle"),
    ]
    assert data["session"] == "sess-1"
    assert client.get("/jobs/ab12/events?after=2", headers=AUTH).json()["events"][0]["n"] == 3
    saved = json.loads((tmp_path / "jobs" / "ab12.json").read_text())
    assert saved["session_id"] == "sess-1" and saved["status"] == "idle"
    assert saved["model"] == "claude-sonnet-5-5"
    assert (
        client.post(
            "/jobs", json={"id": "ab12", "title": "x", "brief": "y"}, headers=AUTH
        ).status_code
        == 409
    )


def test_a_follow_up_resumes_the_session_and_a_message_during_a_turn_waits(client, monkeypatch):
    gate = asyncio.Event()
    calls: list[dict[str, Any]] = []

    async def run_turn(prompt, cwd, resume, keep=None, *, model="", remote=None):
        calls.append({"prompt": prompt, "resume": resume})
        if len(calls) == 1:
            yield {"kind": "session", "text": "sess-1"}
            await gate.wait()
        yield {"kind": "said", "text": f"Answer to: {prompt}"}
        yield {"kind": "result", "text": "", "is_error": False}

    monkeypatch.setattr(coder, "run_turn", run_turn)
    client.post("/jobs", json={"id": "cd34", "title": "Fix", "brief": "Fix it."}, headers=AUTH)
    time.sleep(0.05)
    assert (
        client.post("/jobs/cd34/messages", json={"text": "And the cache?"}, headers=AUTH).json()[
            "status"
        ]
        == "running"
    )
    assert (
        client.post("/jobs/cd34/messages", json={"text": "With tests."}, headers=AUTH).status_code
        == 200
    )
    client.portal.call(gate.set)
    data = wait_until(client, "cd34", "idle")
    while len(calls) < 2 or data["events"][-1]["n"] < 4:
        time.sleep(0.02)
        data = client.get("/jobs/cd34/events", headers=AUTH).json()
        if data["status"] == "idle" and len(calls) == 2:
            break

    assert calls[1] == {"prompt": "And the cache?\n\nWith tests.", "resume": "sess-1"}
    kinds = [(e["kind"], e["text"]) for e in data["events"]]
    assert ("said", "Answer to: Fix it.") in kinds
    assert ("said", "Answer to: And the cache?\n\nWith tests.") in kinds
    assert kinds[-1] == ("stopped", "")

    # Once idle, a message starts a turn at once, resuming the session.
    client.post("/jobs/cd34/messages", json={"text": "Thanks."}, headers=AUTH)
    wait_until(client, "cd34", "idle")
    assert calls[2] == {"prompt": "Thanks.", "resume": "sess-1"}


def test_an_interrupt_ends_the_turn_and_drops_what_was_pending(client, monkeypatch):
    class FakeClient:
        def __init__(self) -> None:
            self.stop = asyncio.Event()

        async def interrupt(self) -> None:
            self.stop.set()

    async def run_turn(prompt, cwd, resume, keep=None, *, model="", remote=None):
        fake = FakeClient()
        keep(fake)
        yield {"kind": "said", "text": "Working."}
        await fake.stop.wait()
        yield {"kind": "result", "text": "", "is_error": False}

    monkeypatch.setattr(coder, "run_turn", run_turn)
    client.post("/jobs", json={"id": "ef56", "title": "Fix", "brief": "Fix it."}, headers=AUTH)
    time.sleep(0.05)
    client.post("/jobs/ef56/messages", json={"text": "later"}, headers=AUTH)
    assert client.post("/jobs/ef56/interrupt", headers=AUTH).status_code == 200
    data = wait_until(client, "ef56", "idle")
    assert [e["kind"] for e in data["events"]] == ["said", "stopped"]
    time.sleep(0.05)
    assert client.get("/jobs/ef56/events", headers=AUTH).json()["events"][-1]["n"] == 2


def test_a_failing_turn_is_reported(client, monkeypatch):
    async def run_turn(prompt, cwd, resume, keep=None, *, model="", remote=None):
        yield {"kind": "said", "text": "Hm."}
        raise RuntimeError("no network")

    monkeypatch.setattr(coder, "run_turn", run_turn)
    client.post("/jobs", json={"id": "aa11", "title": "Fix", "brief": "Fix it."}, headers=AUTH)
    data = wait_until(client, "aa11", "failed")
    assert data["events"][1]["text"] == "⚠️ The coder could not go on: no network"
    assert data["events"][2] == {**data["events"][2], "kind": "stopped", "status": "failed"}


def test_the_token_and_the_arguments_are_checked(client):
    assert client.post("/jobs", json={"id": "x", "title": "t", "brief": "b"}).status_code == 401
    bad = {"Authorization": "Bearer nope"}
    assert client.get("/jobs/x/events", headers=bad).status_code == 401
    assert client.get("/jobs/zz/events", headers=AUTH).status_code == 404
    body = {"id": "ab12", "title": "t", "brief": "b", "repo": "shop"}
    assert client.post("/jobs", json=body, headers=AUTH).status_code == 400
    assert client.post("/jobs", json={**body, "id": "Bad Id"}, headers=AUTH).status_code == 422
    bad_model = {**body, "repo": "me/shop", "model": "opus; rm -rf"}
    assert client.post("/jobs", json=bad_model, headers=AUTH).status_code == 422
    assert client.get("/health").json() == {"status": "ok"}


def test_a_turn_running_when_the_service_stopped_is_closed_on_restart(tmp_path):
    jobs_dir = tmp_path / "jobs"
    jobs_dir.mkdir()
    state = coder.JobState("gh78", "Fix", status="running", cwd=str(tmp_path))
    state.add("said", "Coding.")
    (jobs_dir / "gh78.json").write_text(json.dumps(coder.asdict(state)))

    jobs = coder.Jobs(tmp_path)
    job = jobs.get("gh78")
    assert job.status == "idle"
    assert [(e["kind"], e["status"]) for e in job.events] == [("said", ""), ("stopped", "idle")]
    assert "restarted" in job.events[1]["text"]


def test_house_rules_are_the_body_of_the_agent_file(tmp_path):
    assert coder.house_rules(
        Path(__file__).resolve().parents[1] / "agents" / "coder.md"
    ).startswith("You are a software engineer")
    assert coder.house_rules(tmp_path / "missing.md") == ""
    plain = tmp_path / "plain.md"
    plain.write_text("Just rules.\n")
    assert coder.house_rules(plain) == "Just rules."


def test_the_coder_says_its_own_words_in_the_users_language(monkeypatch, tmp_path):
    monkeypatch.setattr(coder, "SAYS", coder.TEXTS["fr"])
    jobs_dir = tmp_path / "jobs"
    jobs_dir.mkdir()
    state = coder.JobState("ij90", "Fix", status="running", cwd=str(tmp_path))
    (jobs_dir / "ij90.json").write_text(json.dumps(coder.asdict(state)))
    assert "redémarré" in coder.Jobs(tmp_path).get("ij90").events[0]["text"]
    assert set(coder.TEXTS["fr"]) == set(coder.TEXTS["en"])


class ControlChannel:
    """The SDK's internal control channel, answering each request from a script."""

    def __init__(self, *answers: Any) -> None:
        self.answers = list(answers)
        self.requests: list[dict[str, Any]] = []

    async def _send_control_request(self, request, **_: Any):
        self.requests.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


class FakeClient:
    def __init__(self, channel: ControlChannel) -> None:
        self._query = channel


def test_with_remote_control_on_a_job_shows_in_the_app_and_reattaches(client, monkeypatch):
    seen: list[Any] = []
    script = [
        [
            {"kind": "remote", "text": "cse_1", "url": "https://claude.ai/code/cse_1"},
            {"kind": "result", "text": "", "is_error": False},
        ],
        [{"kind": "result", "text": "", "is_error": False}],
    ]

    async def run_turn(prompt, cwd, resume, keep=None, *, model="", remote=None):
        seen.append(remote)
        for item in script.pop(0):
            yield item

    monkeypatch.setattr(coder, "run_turn", run_turn)
    monkeypatch.setattr(coder, "JOBS_REMOTE_CONTROL", True)
    monkeypatch.setattr(coder, "ASSISTANT_NAME", "Nova")
    monkeypatch.setattr(coder.remote_control, "ready", lambda: True)

    client.post("/jobs", json={"id": "rc1", "title": "Fix", "brief": "Go."}, headers=AUTH)
    data = wait_until(client, "rc1", "idle")
    assert data["remote_url"] == "https://claude.ai/code/cse_1"
    assert [e["kind"] for e in data["events"]] == ["stopped"]
    client.post("/jobs/rc1/messages", json={"text": "Again."}, headers=AUTH)
    wait_until(client, "rc1", "idle")
    assert seen == [coder.Remote("Nova · Fix", ""), coder.Remote("Nova · Fix", "cse_1")]


def test_without_the_login_or_the_setting_a_job_stays_out_of_the_app(client, monkeypatch):
    seen: list[Any] = []

    async def run_turn(prompt, cwd, resume, keep=None, *, model="", remote=None):
        seen.append(remote)
        yield {"kind": "result", "text": "", "is_error": False}

    monkeypatch.setattr(coder, "run_turn", run_turn)
    monkeypatch.setattr(coder, "JOBS_REMOTE_CONTROL", True)
    monkeypatch.setattr(coder.remote_control, "ready", lambda: False)
    client.post("/jobs", json={"id": "rc2", "title": "Fix", "brief": "Go."}, headers=AUTH)
    wait_until(client, "rc2", "idle")
    monkeypatch.setattr(coder, "JOBS_REMOTE_CONTROL", False)
    monkeypatch.setattr(coder.remote_control, "ready", lambda: True)
    client.post("/jobs", json={"id": "rc3", "title": "Fix", "brief": "Go."}, headers=AUTH)
    wait_until(client, "rc3", "idle")
    assert seen == [None, None]


def test_open_remote_control_reattaches_and_falls_back_to_a_fresh_session():
    channel = ControlChannel(
        Exception("no such session"),
        {"bridge_session_id": "cse_2", "session_url": "https://claude.ai/code/cse_2"},
    )
    opened = asyncio.run(
        coder.open_remote_control(FakeClient(channel), coder.Remote("Nova · Fix", "cse_1"))
    )
    assert opened == {"session": "cse_2", "url": "https://claude.ai/code/cse_2"}
    base = {
        "subtype": "remote_control",
        "enabled": True,
        "name": "Nova · Fix",
        "keep_session_on_exit": True,
    }
    assert channel.requests == [dict(base, reattach_session_id="cse_1"), base]


def test_open_remote_control_gives_up_quietly():
    channel = ControlChannel(Exception("Claude.ai login was rejected"))
    assert asyncio.run(coder.open_remote_control(FakeClient(channel), coder.Remote("x"))) is None
    channel = ControlChannel({})
    assert asyncio.run(coder.open_remote_control(FakeClient(channel), coder.Remote("x"))) is None


def test_a_turn_on_the_login_empties_only_the_variables_that_are_set(monkeypatch):
    for name in coder.remote_control.DROPPED:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "sk-ant-oat01-x")
    assert coder.login_environment() == {"CLAUDE_CODE_OAUTH_TOKEN": ""}


def fake_sdk(monkeypatch, answer: Any = None) -> list[Any]:
    """A stand-in claude_agent_sdk: each client records its options and prompt, answers
    the remote_control request with ``answer`` and ends its turn at once."""
    import sys
    import types

    clients: list[Any] = []

    class Options:
        def __init__(self, **kw: Any) -> None:
            self.given = kw
            self.env = kw.get("env", {})

    class HookMatcher:
        def __init__(self, matcher: str | None = None, hooks: list[Any] | None = None) -> None:
            self.matcher, self.hooks = matcher, hooks or []

    class Result:
        session_id = "sess"
        result = "done"
        is_error = False

    class Client:
        def __init__(self, options: Options) -> None:
            self.options, self.prompts = options, []
            self._query = ControlChannel(answer)
            clients.append(self)

        async def __aenter__(self) -> Client:
            return self

        async def __aexit__(self, *exc: Any) -> None:
            return None

        async def query(self, prompt: str) -> None:
            self.prompts.append(prompt)

        async def receive_response(self):
            yield Result()

    sdk = types.ModuleType("claude_agent_sdk")
    sdk.ClaudeAgentOptions, sdk.ClaudeSDKClient, sdk.ResultMessage = Options, Client, Result
    sdk.HookMatcher = HookMatcher
    for name in ("AssistantMessage", "SystemMessage", "TextBlock", "ToolUseBlock"):
        setattr(sdk, name, type(name, (), {}))
    monkeypatch.setitem(sys.modules, "claude_agent_sdk", sdk)
    for name in coder.remote_control.DROPPED:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "sk-ant-oat01-x")
    monkeypatch.setattr(coder, "house_rules", lambda: "")
    return clients


async def collect(**kw: Any) -> list[dict[str, Any]]:
    return [item async for item in coder.run_turn("Go.", "/w", "", **kw)]


def test_a_turn_cannot_wait_in_the_background(monkeypatch):
    """The session lives only while a turn runs: the tools that wait for the harness are
    off, and a Bash command asked for in the background is refused with the reason."""
    clients = fake_sdk(monkeypatch)
    items = asyncio.run(collect())
    assert [i["kind"] for i in items] == ["session", "result"]
    given = clients[0].options.given
    assert given["disallowed_tools"] == coder.DISALLOWED_TOOLS
    assert set(given["disallowed_tools"]) >= {"ScheduleWakeup", "Monitor", "CronCreate"}
    [matcher] = given["hooks"]["PreToolUse"]
    assert matcher.matcher == "Bash" and matcher.hooks == [coder.deny_background]

    def decide(tool: str, tool_input: dict[str, Any]) -> dict[str, Any]:
        call = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input}
        return asyncio.run(coder.deny_background(call, "toolu_1", None))

    watch = "gh pr checks 12 --watch"
    denied = decide("Bash", {"command": watch, "run_in_background": True})
    assert denied["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "foreground" in denied["hookSpecificOutput"]["permissionDecisionReason"]
    assert decide("Bash", {"command": watch, "timeout": 600000}) == {}
    assert decide("Bash", {"command": "ls", "run_in_background": False}) == {}
    assert decide("Read", {"file_path": "/x", "run_in_background": True}) == {}


def test_a_turn_shown_in_the_app_runs_on_the_login_in_the_same_session(monkeypatch):
    clients = fake_sdk(monkeypatch, {"bridge_session_id": "cse_1", "session_url": "u"})
    items = asyncio.run(collect(remote=coder.Remote("Nova · Fix")))
    assert items[0] == {"kind": "remote", "text": "cse_1", "url": "u"}
    assert items[-1]["kind"] == "result"
    assert len(clients) == 1 and clients[0].prompts == ["Go."]
    assert clients[0].options.env == {"CLAUDE_CODE_OAUTH_TOKEN": ""}


def test_a_turn_remote_control_refuses_runs_again_on_the_setup_token(monkeypatch):
    clients = fake_sdk(monkeypatch, Exception("Claude.ai login was rejected"))
    items = asyncio.run(collect(remote=coder.Remote("Nova · Fix")))
    assert [i["kind"] for i in items] == ["session", "result"]
    assert [c.prompts for c in clients] == [[], ["Go."]]
    assert [c.options.env for c in clients] == [{"CLAUDE_CODE_OAUTH_TOKEN": ""}, {}]


def test_a_closed_job_is_removed_and_a_follow_up_refused(client, monkeypatch, tmp_path):
    monkeypatch.setattr(cleanup, "WORK", tmp_path)
    monkeypatch.setattr(cleanup, "REPOS", tmp_path / "repos")
    monkeypatch.setattr(cleanup, "CACHES", ())
    monkeypatch.setattr(cleanup.claude_sessions, "sessions", lambda *_a, **_k: [])
    release = asyncio.Event()

    async def run_turn(prompt, cwd, resume, keep=None, *, model="", remote=None):
        if prompt == "Wait.":
            await asyncio.wait_for(release.wait(), 2)
        yield {"kind": "result", "text": "", "is_error": False}

    monkeypatch.setattr(coder, "run_turn", run_turn)
    body = {"id": "ab12", "title": "Fix", "brief": "Fix it.", "repo": "me/shop"}
    client.post("/jobs", json=body, headers=AUTH)
    wait_until(client, "ab12", "idle")
    modules = tmp_path / "ab12" / "shop" / "node_modules" / "react"
    modules.mkdir(parents=True)
    (modules / "index.js").write_bytes(b"x" * 8192)

    client.post("/jobs/ab12/messages", json={"text": "Wait."}, headers=AUTH)
    busy = client.post("/jobs/ab12/cleanup", headers=AUTH).json()
    assert busy == {"cleaned": False, "freed_bytes": 0} and modules.exists()
    release.set()
    wait_until(client, "ab12", "idle")

    done = client.post("/jobs/ab12/cleanup", headers=AUTH).json()
    assert done["cleaned"] and done["freed_bytes"] > 0
    # Nothing there but a clone: it goes whole.
    assert not (tmp_path / "ab12").exists()
    assert client.post("/jobs/nope/cleanup", headers=AUTH).status_code == 404
    refused = client.post("/jobs/ab12/messages", json={"text": "Again."}, headers=AUTH)
    assert refused.status_code == 409 and "start a new job" in refused.json()["detail"]

    disk = client.get("/disk", headers=AUTH).json()
    assert disk["jobs"]["count"] == 0 and disk["disk"]["total_bytes"] > 0
    assert disk["retention_days"] == 7
    assert client.get("/disk").status_code == 401
