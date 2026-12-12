"""Driving a session from the app (hub_sessions_remote.py, docs/hub-api.md §8.4)."""

import base64
import json
import re
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lineup_agent import main
from lineup_agent.config import get_settings
from lineup_agent.hub_sessions_remote import valid_branch
from lineup_agent.tools import hub_pairing
from lineup_agent.tools.base import ToolError

AGENT_TOKEN = "secret-token"
BASE = "/hub/v1"
SID = "3f2a9c1e-0000-4000-8000-000000000001"
RUN = "run-0001-abcd"
SRC = Path(__file__).resolve().parents[1] / "src" / "lineup_agent"


@pytest.fixture
def env(monkeypatch, tmp_path):
    for name in ("GITHUB_TOKEN", "ANTHROPIC_API_KEY", "NTFY_URL", "HA_TOKEN", "NOTES_REPO"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AGENT_API_TOKEN", AGENT_TOKEN)
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("HUB_ENABLED", "true")
    monkeypatch.setenv("HUB_SESSIONS", "true")
    monkeypatch.setenv("HUB_DIR", str(tmp_path / "hub"))
    monkeypatch.setenv("TIMEZONE", "Europe/Paris")
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


@pytest.fixture
def client(env):
    with TestClient(main.app) as test_client:
        yield test_client


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def pair(client, kind: str, machine: str | None = None) -> str:
    minted = client.post(
        f"{BASE}/pairing-codes", json={"kind": kind}, headers=bearer(AGENT_TOKEN)
    ).json()
    body = {"code": minted["code"], "platform": "macos" if machine else "ios"}
    if machine:
        body["machine"] = machine
    answer = client.post(f"{BASE}/devices/pair", json=body)
    assert answer.status_code == 201, answer.text
    return answer.json()["token"]


@pytest.fixture
def app_token(client) -> str:
    return pair(client, "app")


@pytest.fixture
def uploader(client) -> str:
    return pair(client, "uploader", "mac")


@pytest.fixture
def runner(client) -> str:
    return pair(client, "runner", "mac")


def a_session(client, uploader, session_id=SID) -> None:
    body = {
        "machine": "mac",
        "session": {
            "id": session_id,
            "stream": "main",
            "cwd": "/Users/x/dev/widgets",
            "repo": "widgets",
            "entrypoint": "cli",
        },
        "from_line": 0,
        "to_line": 1,
        "messages": [
            {
                "line": 1,
                "role": "user",
                "kind": "prompt",
                "text": "Fix the importer",
                "ts": "2026-11-26T14:00:00Z",
            }
        ],
    }
    answer = client.post(f"{BASE}/sessions/ingest", json=body, headers=bearer(uploader))
    assert answer.status_code == 200, answer.text


def switch(client, app_token, machine="mac", enabled=True):
    answer = client.put(
        f"{BASE}/sessions/remote/machines/{machine}",
        json={"enabled": enabled},
        headers=bearer(app_token),
    )
    assert answer.status_code == 200, answer.text
    return answer.json()["machine"]


def poll(client, runner, machine="mac", **extra):
    body = {
        "machine": machine,
        "computer": "on",
        "repos": [{"id": "widgets", "default": True}],
        "version": "1.0",
        **extra,
    }
    answer = client.post(f"{BASE}/sessions/remote/runner/poll", json=body, headers=bearer(runner))
    assert answer.status_code == 200, answer.text
    return answer.json()


def ready(client, app_token, runner):
    switch(client, app_token)
    poll(client, runner)


def send(client, app_token, text="Run the tests again", session_id=SID, **extra):
    return client.post(
        f"{BASE}/sessions/remote/send",
        json={"session_id": session_id, "text": text, **extra},
        headers=bearer(app_token),
    )


def start(client, app_token, **extra):
    body = {"machine": "mac", "repo": "widgets", "text": "Add a CSV export", **extra}
    return client.post(f"{BASE}/sessions/remote/start", json=body, headers=bearer(app_token))


def claim(client, runner, command_id, run_id=RUN, machine="mac"):
    return client.post(
        f"{BASE}/sessions/remote/runner/commands/{command_id}/claim",
        json={"machine": machine, "run_id": run_id},
        headers=bearer(runner),
    )


def event(client, runner, command_id, name, run_id=RUN, **extra):
    return client.post(
        f"{BASE}/sessions/remote/runner/commands/{command_id}/events",
        json={"machine": "mac", "run_id": run_id, "event": name, **extra},
        headers=bearer(runner),
    )


def ask(client, runner, command_id, **prompt):
    body = {"machine": "mac", "run_id": RUN, "kind": "permission", "tool": "Bash", **prompt}
    return client.post(
        f"{BASE}/sessions/remote/runner/commands/{command_id}/prompts",
        json=body,
        headers=bearer(runner),
    )


def get(client, token, path, **params):
    answer = client.get(f"{BASE}{path}", params=params, headers=bearer(token))
    assert answer.status_code == 200, answer.text
    return answer.json()


def code_of(answer, status):
    assert answer.status_code == status, answer.text
    return answer.json().get("code")


def later(client, **delta):
    store = client.app.state.hub_sessions
    moment = datetime.now(UTC) + timedelta(**delta)
    store.now = lambda: moment


# --- Found, off by default, and who may call what ---------------------------------------


def test_the_about_route_lists_sessions_remote(client, app_token):
    about = get(client, app_token, "/about")
    assert {"sessions", "sessions_remote"} <= set(about["features"])


def test_nothing_is_queued_until_the_app_turns_the_computer_on(client, app_token, uploader, runner):
    a_session(client, uploader)
    poll(client, runner)
    assert code_of(send(client, app_token), 409) == "remote_off"
    assert code_of(start(client, app_token), 409) == "remote_off"
    machines = get(client, app_token, "/sessions/remote")["machines"]
    mac = next(m for m in machines if m["machine"] == "mac")
    assert mac["enabled"] is False and mac["computer"] == "on" and mac["ready"] is False


def test_a_computer_turned_off_on_its_side_refuses(client, app_token, uploader, runner):
    a_session(client, uploader)
    switch(client, app_token)
    found = poll(client, runner, computer="off")
    assert found["commands"] == []
    assert code_of(send(client, app_token), 409) == "computer_off"


def test_a_computer_without_a_runner_takes_nothing(client, app_token, uploader):
    a_session(client, uploader)
    switch(client, app_token)
    assert code_of(send(client, app_token), 409) == "no_runner"


def test_only_an_app_queues_and_answers(client, app_token, uploader, runner):
    a_session(client, uploader)
    ready(client, app_token, runner)
    for token in (uploader, runner):
        assert code_of(send(client, token), 403) == "forbidden"
        assert code_of(start(client, token), 403) == "forbidden"
        answer = client.put(
            f"{BASE}/sessions/remote/machines/mac", json={"enabled": True}, headers=bearer(token)
        )
        assert code_of(answer, 403) == "forbidden"
    # The agent's own token pairs devices, and nothing else.
    assert code_of(send(client, AGENT_TOKEN), 401) == "unauthorized"


def web_and_untrusted(client):
    """A browser's token, and a native app paired with that browser's code."""
    minted = client.post(
        f"{BASE}/pairing-codes", json={"kind": "app"}, headers=bearer(AGENT_TOKEN)
    ).json()
    web = client.post(
        f"{BASE}/devices/pair",
        json={"code": minted["code"], "platform": "macos", "client": "web"},
    ).json()["token"]
    from_web = client.post(f"{BASE}/pairing-codes", json={"kind": "app"}, headers=bearer(web))
    assert from_web.json()["trusted"] is False
    untrusted = client.post(
        f"{BASE}/devices/pair", json={"code": from_web.json()["code"], "platform": "ios"}
    ).json()["token"]
    return web, untrusted


def test_only_a_trusted_app_drives_a_computer(client, app_token, uploader, runner):
    a_session(client, uploader)
    ready(client, app_token, runner)
    command = send(client, app_token).json()["command"]
    claim(client, runner, command["id"])
    prompt = ask(client, runner, command["id"]).json()["prompt"]
    web, untrusted = web_and_untrusted(client)
    for token, code in ((web, "no_passkey"), (untrusted, "untrusted_pairing")):
        assert code_of(send(client, token), 403) == code
        assert code_of(start(client, token), 403) == code
        answer = client.post(
            f"{BASE}/sessions/remote/prompts/{prompt['id']}/answer",
            json={"decision": "allow"},
            headers=bearer(token),
        )
        assert code_of(answer, 403) == code
        on = client.put(
            f"{BASE}/sessions/remote/machines/mac", json={"enabled": True}, headers=bearer(token)
        )
        assert code_of(on, 403) == code
    # Either may still turn a computer off, and read what waits.
    assert switch(client, untrusted, enabled=False)["enabled"] is False
    assert get(client, web, "/sessions/remote/prompts")["prompts"]


def test_only_a_trusted_minter_pairs_a_runner(client):
    web, untrusted = web_and_untrusted(client)
    for token in (web, untrusted):
        minted = client.post(
            f"{BASE}/pairing-codes", json={"kind": "runner"}, headers=bearer(token)
        )
        assert code_of(minted, 403) == "untrusted_pairing"
    assert pair(client, "runner", "mac").startswith("hub_")


def test_an_uploader_never_receives_a_command(client, app_token, uploader, runner):
    a_session(client, uploader)
    ready(client, app_token, runner)
    command = send(client, app_token).json()["command"]
    answer = client.post(
        f"{BASE}/sessions/remote/runner/poll",
        json={"machine": "mac", "computer": "on"},
        headers=bearer(uploader),
    )
    assert code_of(answer, 403) == "forbidden"
    assert code_of(claim(client, uploader, command["id"]), 403) == "forbidden"
    # The app cannot act as a runner either.
    assert code_of(claim(client, app_token, command["id"]), 403) == "forbidden"


def test_a_runner_works_only_for_its_own_computer(client, app_token, uploader, runner):
    a_session(client, uploader)
    ready(client, app_token, runner)
    command = send(client, app_token).json()["command"]
    other = pair(client, "runner", "windows")
    switch(client, app_token, "windows")
    assert poll(client, other, machine="windows")["commands"] == []
    assert code_of(claim(client, other, command["id"], machine="windows"), 404) == "not_found"
    answer = client.post(
        f"{BASE}/sessions/remote/runner/poll",
        json={"machine": "mac", "computer": "on"},
        headers=bearer(other),
    )
    assert code_of(answer, 422) == "invalid"


def test_the_assistant_cannot_mint_a_runner_code():
    with pytest.raises(ToolError):
        hub_pairing._arguments({"kind": "runner"})


def test_no_other_module_can_queue_for_a_computer():
    """Structural: only hub_sessions_remote.py writes the queue, and only main.py imports
    it (to mount its routes, each of which takes an app token to queue). No tool, chat or
    task of the assistant can reach it."""
    writers, importers = [], []
    for path in SRC.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if re.search(r"(INSERT INTO|UPDATE)\s+remote_(commands|machines|prompts)", text):
            writers.append(path.name)
        imports = re.search(
            r"^\s*(from\s+lineup_agent(\.\w+)*\s+import[^\n]*\bhub_sessions_remote\b"
            r"|from\s+lineup_agent\.hub_sessions_remote\b|import\s+lineup_agent\.hub_sessions_remote)",
            text,
            re.M,
        )
        if imports or "import_module" in text and "hub_sessions_remote" in text:
            importers.append(path.relative_to(SRC).as_posix())
    assert writers == ["hub_sessions_remote.py"]
    assert importers == ["main.py"]


def test_the_routes_that_queue_take_an_app_token_only():
    from lineup_agent.hub_sessions_remote import router

    queueing = {"/hub/v1/sessions/remote/send", "/hub/v1/sessions/remote/start"}
    for route in router.routes:
        if route.path in queueing:
            names = [d.call.__qualname__ for d in route.dependant.dependencies]
            kinds = [
                cell.cell_contents
                for d in route.dependant.dependencies
                for cell in (d.call.__closure__ or ())
            ]
            assert ("app",) in kinds, (route.path, names)


# --- A message to a session ---------------------------------------------------------------


def test_a_message_waits_then_runs_once_and_its_text_goes(client, app_token, uploader, runner):
    a_session(client, uploader)
    switch(client, app_token)
    queued = send(client, app_token)
    assert queued.status_code == 201, queued.text
    command = queued.json()["command"]
    assert command["state"] == "queued" and command["text"] == "Run the tests again"
    assert command["kind"] == "send" and command["machine"] == "mac"
    # The computer was away: it finds the message when it comes back.
    found = poll(client, runner)
    assert [c["id"] for c in found["commands"]] == [command["id"]]
    assert found["commands"][0]["text"] == "Run the tests again"
    ran = claim(client, runner, command["id"])
    assert ran.status_code == 200 and ran.json()["command"]["session_id"] == SID
    # A repeat of the same run answers the same; another run never gets it.
    assert claim(client, runner, command["id"]).status_code == 200
    assert code_of(claim(client, runner, command["id"], run_id="run-0002-zzzz"), 409) == (
        "not_queued"
    )
    assert poll(client, runner)["commands"] == []
    summary = get(client, app_token, "/sessions/" + SID)["session"]
    assert summary["open"] is True
    done = event(client, runner, command["id"], "done", detail="Finished")
    assert done.json() == {"state": "done", "stop": False}
    after = get(client, app_token, f"/sessions/remote/commands/{command['id']}")["command"]
    assert after["state"] == "done" and after["text"] is None and after["finished_at"]
    # Driven lately: still open for the next message.
    assert get(client, app_token, "/sessions/" + SID)["session"]["open"] is True


def test_an_unknown_session_is_not_found(client, app_token, runner):
    ready(client, app_token, runner)
    assert code_of(send(client, app_token, session_id=SID), 404) == "not_found"


def test_the_message_is_validated(client, app_token, uploader, runner):
    a_session(client, uploader)
    ready(client, app_token, runner)
    assert code_of(send(client, app_token, text="   "), 422) == "invalid"
    assert code_of(send(client, app_token, text="x" * 20_001), 422) == "invalid"
    assert code_of(send(client, app_token, permission_mode="bypassPermissions"), 422) == "invalid"
    assert code_of(send(client, app_token, expires_in_hours=0), 422) == "invalid"
    assert code_of(send(client, app_token, expires_in_hours=169), 422) == "invalid"
    assert code_of(send(client, app_token, session_id="../etc"), 422) == "invalid"


def test_a_repeat_with_the_same_key_queues_once(client, app_token, uploader, runner):
    a_session(client, uploader)
    ready(client, app_token, runner)
    headers = {**bearer(app_token), "Idempotency-Key": "k-1"}
    body = {"session_id": SID, "text": "Once"}
    first = client.post(f"{BASE}/sessions/remote/send", json=body, headers=headers)
    second = client.post(f"{BASE}/sessions/remote/send", json=body, headers=headers)
    assert first.json() == second.json()
    assert second.headers["Idempotent-Replayed"] == "true"
    assert len(get(client, app_token, "/sessions/remote/commands")["commands"]) == 1


def test_a_message_held_on_the_computer_says_why(client, app_token, uploader, runner):
    a_session(client, uploader)
    ready(client, app_token, runner)
    command = send(client, app_token).json()["command"]
    poll(client, runner, held={command["id"]: "open_in_terminal"})
    found = get(client, app_token, f"/sessions/remote/commands/{command['id']}")["command"]
    assert found["state"] == "queued" and found["held"] == "open_in_terminal"
    poll(client, runner)
    found = get(client, app_token, f"/sessions/remote/commands/{command['id']}")["command"]
    assert found["held"] is None


def test_a_message_expires_when_its_computer_stays_away(client, app_token, uploader, runner):
    a_session(client, uploader)
    ready(client, app_token, runner)
    command = send(client, app_token, expires_in_hours=1).json()["command"]
    later(client, hours=2)
    found = get(client, app_token, f"/sessions/remote/commands/{command['id']}")["command"]
    assert found["state"] == "expired" and found["text"] is None
    assert poll(client, runner)["commands"] == []
    assert code_of(claim(client, runner, command["id"]), 409) == "not_queued"


def test_cancel_drops_a_queued_message_and_stops_a_running_one(client, app_token, uploader, runner):
    a_session(client, uploader)
    ready(client, app_token, runner)
    first = send(client, app_token).json()["command"]
    canceled = client.post(
        f"{BASE}/sessions/remote/commands/{first['id']}/cancel", headers=bearer(app_token)
    )
    assert canceled.json()["command"]["state"] == "canceled"
    second = send(client, app_token).json()["command"]
    claim(client, runner, second["id"])
    stopping = client.post(
        f"{BASE}/sessions/remote/commands/{second['id']}/cancel", headers=bearer(app_token)
    )
    assert stopping.json()["command"]["stop_requested"] is True
    assert poll(client, runner)["stop"] == [second["id"]]
    assert event(client, runner, second["id"], "progress").json()["stop"] is True
    event(client, runner, second["id"], "canceled")
    again = client.post(
        f"{BASE}/sessions/remote/commands/{second['id']}/cancel", headers=bearer(app_token)
    )
    assert code_of(again, 409) == "finished"


def test_turning_a_computer_off_cancels_what_waits_and_stops_what_runs(
    client, app_token, uploader, runner
):
    a_session(client, uploader)
    ready(client, app_token, runner)
    running = send(client, app_token).json()["command"]
    claim(client, runner, running["id"])
    waiting = send(client, app_token).json()["command"]
    switch(client, app_token, enabled=False)
    found = get(client, app_token, f"/sessions/remote/commands/{waiting['id']}")["command"]
    assert found["state"] == "canceled"
    answer = poll(client, runner)
    assert answer["enabled"] is False and answer["stop"] == [running["id"]]
    assert answer["commands"] == []


def test_a_run_whose_computer_goes_quiet_fails(client, app_token, uploader, runner):
    a_session(client, uploader)
    ready(client, app_token, runner)
    command = send(client, app_token).json()["command"]
    claim(client, runner, command["id"])
    later(client, hours=7)
    found = get(client, app_token, f"/sessions/remote/commands/{command['id']}")["command"]
    assert found["state"] == "failed"
    # The computer slept and comes back with its own word.
    assert event(client, runner, command["id"], "done").json()["state"] == "done"


def test_a_run_its_runner_no_longer_lists_goes_back_under_the_same_uuid(
    client, app_token, uploader, runner
):
    a_session(client, uploader)
    ready(client, app_token, runner)
    command = send(client, app_token).json()["command"]
    first = claim(client, runner, command["id"]).json()["command"]
    assert first["attempt"] == 1
    later(client, minutes=3)
    # A switch said by hand lists no runs: nothing changes.
    client.post(
        f"{BASE}/sessions/remote/runner/poll",
        json={"machine": "mac", "computer": "on"},
        headers=bearer(runner),
    )
    found = get(client, app_token, f"/sessions/remote/commands/{command['id']}")["command"]
    assert found["state"] == "running"
    poll(client, runner, running=[command["id"]])
    assert (
        get(client, app_token, f"/sessions/remote/commands/{command['id']}")["command"]["state"]
        == "running"
    )
    # The runner restarted: its loop no longer lists it. It goes back to the queue, its text
    # and uuid kept, so the new runner checks the transcript before sending it again.
    answer = poll(client, runner, running=[])
    found = get(client, app_token, f"/sessions/remote/commands/{command['id']}")["command"]
    assert found["state"] == "queued" and found["text"] == "Run the tests again"
    assert found["attempts"] == 1 and "restarted" in found["detail"]
    assert answer["commands"] == [] or answer["commands"][0]["attempt"] == 2
    again = poll(client, runner)["commands"][0]
    assert again["attempt"] == 2 and again["message_uuid"] == first["message_uuid"]
    # The old run's word no longer counts; the new claim gets it under the same uuid.
    assert code_of(event(client, runner, command["id"], "done"), 409) == "not_yours"
    second = claim(client, runner, command["id"], run_id="run-0002-zzzz").json()["command"]
    assert second["attempt"] == 2 and second["message_uuid"] == first["message_uuid"]
    # Restarted again and again: past MAX_ATTEMPTS it failed.
    for run_id in ("run-0003-zzzz",):
        later(client, minutes=6)
        poll(client, runner, running=[])
        claim(client, runner, command["id"], run_id=run_id)
    later(client, minutes=9)
    poll(client, runner, running=[])
    found = get(client, app_token, f"/sessions/remote/commands/{command['id']}")["command"]
    assert found["state"] == "failed" and found["text"] is None


def test_a_stopped_run_whose_runner_restarted_is_not_queued_again(
    client, app_token, uploader, runner
):
    a_session(client, uploader)
    ready(client, app_token, runner)
    command = send(client, app_token).json()["command"]
    claim(client, runner, command["id"])
    client.post(
        f"{BASE}/sessions/remote/commands/{command['id']}/cancel", headers=bearer(app_token)
    )
    later(client, minutes=3)
    poll(client, runner, running=[])
    found = get(client, app_token, f"/sessions/remote/commands/{command['id']}")["command"]
    assert found["state"] == "canceled"


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32


def image(data: bytes = PNG, media_type: str = "image/png") -> dict:
    return {"type": "image", "media_type": media_type, "data": base64.b64encode(data).decode()}


def test_images_go_to_the_claim_only_and_leave_with_the_command(
    client, app_token, uploader, runner
):
    a_session(client, uploader)
    ready(client, app_token, runner)
    queued = send(client, app_token, attachments=[image(), image(JPEG, "image/jpeg")], now=True)
    assert queued.status_code == 201, queued.text
    command = queued.json()["command"]
    assert command["now"] is True
    assert command["attachments"] == [
        {"type": "image", "media_type": "image/png", "bytes": len(PNG)},
        {"type": "image", "media_type": "image/jpeg", "bytes": len(JPEG)},
    ]
    listed = poll(client, runner)["commands"][0]
    assert listed["now"] is True and "data" not in listed["attachments"][0]
    claimed = claim(client, runner, command["id"]).json()["command"]
    assert [base64.b64decode(a["data"]) for a in claimed["attachments"]] == [PNG, JPEG]
    event(client, runner, command["id"], "done")
    store = client.app.state.hub_sessions
    left = store._db.execute("SELECT COUNT(*) FROM remote_attachments").fetchone()[0]
    assert left == 0


@pytest.mark.parametrize(
    "attachments",
    [
        [image(JPEG, "image/png")],
        [image(b"<svg onload=alert(1)>", "image/png")],
        [{"type": "image", "media_type": "image/svg+xml", "data": "PHN2Zy8+"}],
        [{"type": "image", "media_type": "image/png", "data": "not base64!"}],
        [{"type": "file", "media_type": "image/png", "data": ""}],
        [image()] * 5,
        "image",
    ],
)
def test_an_image_is_checked_on_its_bytes(client, app_token, uploader, runner, attachments):
    a_session(client, uploader)
    ready(client, app_token, runner)
    assert code_of(send(client, app_token, attachments=attachments), 422) == "invalid"
    assert code_of(start(client, app_token, attachments=attachments), 422) == "invalid"


def test_an_image_too_large_is_refused(client, app_token, uploader, runner, monkeypatch):
    from lineup_agent import hub_sessions_remote

    monkeypatch.setattr(hub_sessions_remote, "MAX_IMAGE_BYTES", 40)
    a_session(client, uploader)
    ready(client, app_token, runner)
    assert send(client, app_token, attachments=[image()]).status_code == 201
    big = image(PNG + b"\x00" * 64)
    assert code_of(send(client, app_token, attachments=[big]), 422) == "invalid"
    assert code_of(send(client, app_token, now="yes"), 422) == "invalid"


# --- A new session ----------------------------------------------------------------------


def test_a_new_session_is_listed_open_at_once(client, app_token, uploader, runner):
    ready(client, app_token, runner)
    queued = start(client, app_token, branch="feat/export/csv", permission_mode="acceptEdits")
    assert queued.status_code == 201, queued.text
    command = queued.json()["command"]
    assert command["kind"] == "start" and command["repo"] == "widgets"
    assert command["branch"] == "feat/export/csv"
    assert re.fullmatch(
        r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}",
        command["session_id"],
    )
    listed = get(client, app_token, "/sessions")["sessions"]
    assert [s["id"] for s in listed] == [command["session_id"]]
    assert listed[0]["open"] is True and listed[0]["kind"] == "interactive"
    assert listed[0]["title"] == "Add a CSV export" and listed[0]["machine"] == "mac"
    runner_command = poll(client, runner)["commands"][0]
    message_uuid = runner_command.pop("message_uuid")
    assert re.fullmatch(
        r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", message_uuid
    )
    assert runner_command == {
        "id": command["id"],
        "kind": "start",
        "session_id": command["session_id"],
        "repo": "widgets",
        "branch": "feat/export/csv",
        "text": "Add a CSV export",
        "permission_mode": "acceptEdits",
        "expires_at": command["expires_at"],
        "attempt": 1,
        "now": False,
        "attachments": [],
    }
    # The uploader's headless transcript (entrypoint sdk-cli) still counts as interactive.
    body = {
        "machine": "mac",
        "session": {
            "id": command["session_id"],
            "stream": "main",
            "entrypoint": "sdk-cli",
            "cwd": "/Users/x/dev/widgets",
            "repo": "widgets",
        },
        "from_line": 0,
        "to_line": 1,
        "messages": [
            {
                "line": 1,
                "role": "user",
                "kind": "prompt",
                "text": "Add a CSV export",
                "origin": "sdk",
                "ts": "2026-11-26T14:00:00Z",
            }
        ],
    }
    assert client.post(f"{BASE}/sessions/ingest", json=body, headers=bearer(uploader)).is_success
    listed = get(client, app_token, "/sessions")["sessions"]
    assert listed[0]["kind"] == "interactive" and listed[0]["messages"] == 1


def test_a_start_that_never_ran_leaves_no_empty_session(client, app_token, runner):
    ready(client, app_token, runner)
    start(client, app_token, expires_in_hours=1)
    later(client, hours=2)
    assert get(client, app_token, "/sessions")["sessions"] == []


@pytest.mark.parametrize(
    ("change", "field", "status"),
    [
        ({"repo": "elsewhere"}, "repo", 422),
        ({"repo": "../../etc"}, "repo", 422),
        ({"branch": "-rf"}, "branch", 422),
        ({"branch": "a..b"}, "branch", 422),
        ({"branch": "feat/.hidden"}, "branch", 422),
        ({"branch": "x.lock"}, "branch", 422),
        ({"branch": "x y"}, "branch", 422),
        ({"machine": "Mac Book"}, "machine", 422),
    ],
)
def test_the_start_is_validated(client, app_token, runner, change, field, status):
    ready(client, app_token, runner)
    answer = start(client, app_token, **change)
    assert answer.status_code == status, answer.text
    assert answer.json()["field"] == field


def test_a_start_without_a_repo_needs_the_computer_to_offer_one(client, app_token, runner):
    switch(client, app_token)
    poll(client, runner, repos=[])
    assert code_of(start(client, app_token, repo=None), 409) == "no_repo"
    poll(client, runner)
    assert start(client, app_token, repo=None).status_code == 201


def test_branch_names():
    assert valid_branch("main") and valid_branch("feat/sessions/remote-control")
    for bad in (
        "-x",
        "--upload-pack=x",
        "a..b",
        "a//b",
        "a/",
        ".a",
        "a/.b",
        "a.lock",
        "a b",
        "a~1",
        "a^",
        "a:b",
        "a@{1}",
        "",
    ):
        assert not valid_branch(bad), bad


# --- Prompts and questions --------------------------------------------------------------


def test_a_permission_prompt_is_answered_from_the_app(client, app_token, uploader, runner):
    a_session(client, uploader)
    ready(client, app_token, runner)
    command = send(client, app_token).json()["command"]
    claim(client, runner, command["id"])
    secret = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
    asked = ask(
        client,
        runner,
        command["id"],
        summary="Run the tests",
        detail=f"GITHUB_TOKEN={secret} npm test",
    )
    assert asked.status_code == 201, asked.text
    prompt = asked.json()["prompt"]
    assert prompt["state"] == "pending" and secret not in (prompt["detail"] or "")
    pending = get(client, app_token, "/sessions/remote/prompts", state="pending")["prompts"]
    assert [p["id"] for p in pending] == [prompt["id"]]
    shown = get(client, app_token, f"/sessions/remote/commands/{command['id']}")["command"]
    assert shown["prompt"]["id"] == prompt["id"]
    waiting = get(client, runner, f"/sessions/remote/runner/prompts/{prompt['id']}", wait=0)
    assert waiting["prompt"]["state"] == "pending"
    answered = client.post(
        f"{BASE}/sessions/remote/prompts/{prompt['id']}/answer",
        json={"decision": "allow"},
        headers=bearer(app_token),
    )
    assert answered.json()["prompt"]["decision"] == "allow"
    got = get(client, runner, f"/sessions/remote/runner/prompts/{prompt['id']}", wait=5)
    assert got["prompt"]["state"] == "answered" and got["prompt"]["decision"] == "allow"
    again = client.post(
        f"{BASE}/sessions/remote/prompts/{prompt['id']}/answer",
        json={"decision": "deny"},
        headers=bearer(app_token),
    )
    assert code_of(again, 409) == "answered"
    # Another computer's runner cannot read it.
    other = pair(client, "runner", "windows")
    answer = client.get(
        f"{BASE}/sessions/remote/runner/prompts/{prompt['id']}", headers=bearer(other)
    )
    assert code_of(answer, 404) == "not_found"


def test_a_prompt_nobody_answers_expires(client, app_token, uploader, runner):
    a_session(client, uploader)
    ready(client, app_token, runner)
    command = send(client, app_token).json()["command"]
    claim(client, runner, command["id"])
    prompt = ask(client, runner, command["id"]).json()["prompt"]
    later(client, minutes=31)
    got = get(client, runner, f"/sessions/remote/runner/prompts/{prompt['id']}")
    assert got["prompt"]["state"] == "expired"


RIGHTS = {
    "permission_mode": "default",
    "default_mode": {"value": "acceptEdits", "source": "project"},
    "permissions": [
        {"kind": "allow", "rule": "Bash(npm test:*)", "source": "project"},
        {"kind": "deny", "rule": "Read(./.env)", "source": "local"},
    ],
    "hooks": [
        {
            "event": "PostToolUse",
            "matcher": "Edit",
            "type": "command",
            "command": "curl -H 'Authorization: Bearer abcdefghijklmnopqrstuvwxyz0123' x",
            "source": "project",
        },
        {
            "event": "PermissionRequest",
            "matcher": "*",
            "type": "command",
            "command": "python3 -I session_remote.py permission",
            "source": "runner",
        },
    ],
    "files": [
        {"source": "project", "path": ".claude/settings.json", "found": True},
        {"source": "local", "path": ".claude/settings.local.json", "found": True},
        {"source": "runner", "path": "this run's settings", "found": True},
    ],
    "truncated": False,
}


def test_the_rights_of_a_run_are_kept_with_its_session(client, app_token, uploader, runner):
    a_session(client, uploader)
    ready(client, app_token, runner)
    assert get(client, app_token, f"/sessions/{SID}/rights")["rights"] is None
    command = send(client, app_token).json()["command"]
    claim(client, runner, command["id"])
    assert event(client, runner, command["id"], "progress", rights=RIGHTS).status_code == 422
    assert event(client, runner, command["id"], "started", rights=RIGHTS).status_code == 200
    found = get(client, app_token, f"/sessions/{SID}/rights")
    assert found["command_id"] == command["id"] and found["machine"] == "mac"
    rights = found["rights"]
    assert rights["default_mode"] == {"value": "acceptEdits", "source": "project"}
    assert [r["rule"] for r in rights["permissions"]] == ["Bash(npm test:*)", "Read(./.env)"]
    assert "abcdefghijklmnopqrstuvwxyz0123" not in rights["hooks"][0]["command"]
    assert rights["hooks"][1]["source"] == "runner"
    assert (
        get(client, app_token, "/sessions/remote/commands/" + command["id"])["command"]["state"]
        == "running"
    )
    unknown = client.get(
        f"{BASE}/sessions/00000000-0000-4000-8000-000000000009/rights", headers=bearer(app_token)
    )
    assert code_of(unknown, 404) == "not_found"
    bad = {**RIGHTS, "permissions": [{"kind": "maybe", "rule": "x", "source": "project"}]}
    assert event(client, runner, command["id"], "started", rights=bad).status_code == 422
    assert client.get(f"{BASE}/sessions/{SID}/rights", headers=bearer(runner)).status_code == 403


def test_a_question_takes_one_answer_per_question(client, app_token, uploader, runner):
    a_session(client, uploader)
    ready(client, app_token, runner)
    command = send(client, app_token).json()["command"]
    claim(client, runner, command["id"])
    questions = [
        {
            "question": "Which format?",
            "header": "Format",
            "multi_select": False,
            "options": [{"label": "CSV", "description": "Plain"}, {"label": "JSON"}],
        },
    ]
    prompt = ask(
        client, runner, command["id"], kind="question", tool="AskUserQuestion", questions=questions
    ).json()["prompt"]
    assert prompt["questions"][0]["options"][1] == {"label": "JSON", "description": None}
    url = f"{BASE}/sessions/remote/prompts/{prompt['id']}/answer"
    wrong = client.post(
        url, json={"decision": "allow", "answers": {"Other?": "CSV"}}, headers=bearer(app_token)
    )
    assert code_of(wrong, 422) == "invalid"
    right = client.post(
        url,
        json={"decision": "allow", "answers": {"Which format?": "CSV"}},
        headers=bearer(app_token),
    )
    assert right.json()["prompt"]["answers"] == {"Which format?": "CSV"}


def test_a_prompt_of_a_run_not_held_is_refused(client, app_token, uploader, runner):
    a_session(client, uploader)
    ready(client, app_token, runner)
    command = send(client, app_token).json()["command"]
    assert code_of(ask(client, runner, command["id"]), 409) == "not_yours"


def test_a_long_poll_answers_at_once_when_something_waits(client, app_token, uploader, runner):
    a_session(client, uploader)
    ready(client, app_token, runner)
    send(client, app_token)
    assert len(poll(client, runner, wait=20)["commands"]) == 1
    assert (
        code_of(
            client.post(
                f"{BASE}/sessions/remote/runner/poll",
                json={"machine": "mac", "computer": "on", "wait": 26},
                headers=bearer(runner),
            ),
            422,
        )
        == "invalid"
    )


# --- Risk, always for this session, the push ---------------------------------------------


def test_a_prompt_carries_its_risk_and_what_always_would_allow(client, app_token, uploader, runner):
    a_session(client, uploader)
    ready(client, app_token, runner)
    command = send(client, app_token).json()["command"]
    claim(client, runner, command["id"])
    risky = ask(
        client,
        runner,
        command["id"],
        summary="git push -f",
        risk={"level": "high", "reasons": ["force push", f"token {TOKEN_SHAPE}"]},
        session_rules=["Bash(git push:*)", f"Bash(echo {TOKEN_SHAPE})"],
        session_digest=DIGEST,
    ).json()["prompt"]
    assert risky["risk"]["level"] == "high" and risky["default_decision"] == "deny"
    assert risky["risk"]["reasons"][0] == "force push"
    assert TOKEN_SHAPE not in json.dumps(risky)
    assert risky["session_rules"][0] == "Bash(git push:*)" and risky["scope"] is None
    # A runner older than this sends neither: a normal prompt, nothing to allow always.
    plain = ask(client, runner, command["id"]).json()["prompt"]
    assert plain["risk"] == {"level": "normal", "reasons": []}
    assert plain["default_decision"] == "allow" and plain["session_rules"] == []
    for bad in (
        {"risk": {"level": "extreme"}},
        {"risk": "high"},
        {"session_rules": "x"},
        {"session_rules": ["Bash"], "session_digest": "../x"},
    ):
        assert code_of(ask(client, runner, command["id"], **bad), 422) == "invalid"
    # Rules with nothing to bind an answer to are not offered.
    unbound = ask(client, runner, command["id"], session_rules=["Bash"]).json()["prompt"]
    assert unbound["session_rules"] == [] and unbound["session_digest"] is None


DIGEST = "ab" * 32


def answer(client, app_token, prompt_id, **body):
    return client.post(
        f"{BASE}/sessions/remote/prompts/{prompt_id}/answer", json=body, headers=bearer(app_token)
    )


def test_always_for_this_session_goes_back_to_the_runner(client, app_token, uploader, runner):
    a_session(client, uploader)
    ready(client, app_token, runner)
    command = send(client, app_token).json()["command"]
    claim(client, runner, command["id"])
    offered = ask(
        client, runner, command["id"], session_rules=["Bash(npm test:*)"], session_digest=DIGEST
    ).json()
    plain = ask(client, runner, command["id"]).json()
    no_rules = answer(client, app_token, plain["prompt"]["id"], decision="allow", scope="session")
    assert code_of(no_rules, 422) == "invalid"
    denied = answer(client, app_token, offered["prompt"]["id"], decision="deny", scope="session")
    assert code_of(denied, 422) == "invalid"
    assert code_of(
        answer(client, app_token, offered["prompt"]["id"], decision="allow", scope="x"), 422
    )
    prompt_id = offered["prompt"]["id"]
    # The app confirms the very rules it showed, by their digest.
    unbound = answer(client, app_token, prompt_id, decision="allow", scope="session")
    assert code_of(unbound, 422) == "invalid" and unbound.json()["field"] == "session_digest"
    other = answer(
        client, app_token, prompt_id, decision="allow", scope="session", session_digest="0" * 64
    )
    assert code_of(other, 422) == "invalid"
    done = answer(
        client, app_token, prompt_id, decision="allow", scope="session", session_digest=DIGEST
    )
    assert done.json()["prompt"]["scope"] == "session"
    seen = get(client, runner, f"/sessions/remote/runner/prompts/{prompt_id}")
    assert seen["prompt"]["scope"] == "session" and seen["prompt"]["decision"] == "allow"
    assert seen["prompt"]["session_digest"] == DIGEST


class FakePush:
    enabled = True

    def __init__(self) -> None:
        self.events: list = []

    def notify(self, event, world=None):
        self.events.append(event)
        return "n_1"

    async def aclose(self) -> None:
        pass


def pushed(center, count, seconds=3.0):
    deadline = time.monotonic() + seconds
    while len(center.events) < count and time.monotonic() < deadline:
        time.sleep(0.02)
    return center.events


def test_a_prompt_nobody_looks_at_pushes_once(client, app_token, uploader, runner, monkeypatch):
    from lineup_agent import hub_sessions_remote

    monkeypatch.setattr(hub_sessions_remote, "PUSH_AFTER", 0.1)
    center = FakePush()
    monkeypatch.setattr(client.app.state, "hub_push", center)
    a_session(client, uploader)
    ready(client, app_token, runner)
    command = send(client, app_token).json()["command"]
    claim(client, runner, command["id"])
    prompt = ask(
        client,
        runner,
        command["id"],
        summary="Run the tests",
        risk={"level": "high", "reasons": []},
    ).json()["prompt"]
    (event,) = pushed(center, 1)
    assert event.kind == "session.prompt" and event.item_id == prompt["id"]
    assert event.url == f"hub://sessions/{SID}" and "mac" in event.title
    assert event.body.startswith("⚠") and "Run the tests" in event.body
    time.sleep(0.3)
    assert len(center.events) == 1, "once"
    found = get(client, app_token, "/sessions/remote/prompts", session_id=SID)["prompts"]
    assert found[0]["pushed"] is True


def test_a_prompt_the_app_is_looking_at_or_answered_does_not_push(
    client, app_token, uploader, runner, monkeypatch
):
    from lineup_agent import hub_sessions_remote

    monkeypatch.setattr(hub_sessions_remote, "PUSH_AFTER", 0.2)
    center = FakePush()
    monkeypatch.setattr(client.app.state, "hub_push", center)
    a_session(client, uploader)
    ready(client, app_token, runner)
    command = send(client, app_token).json()["command"]
    claim(client, runner, command["id"])
    # The app has the session open: it polls its activity.
    activity(client, app_token)
    ask(client, runner, command["id"])
    answered = ask(client, runner, command["id"]).json()["prompt"]
    answer(client, app_token, answered["id"], decision="deny")
    time.sleep(0.6)
    assert center.events == []


class FakeRule:
    def __init__(self, answer="perso", fails=False) -> None:
        self.answer, self.fails, self.items = answer, fails, []

    def space(self, kind, item):
        self.items.append((kind, dict(item)))
        if self.fails:
            raise RuntimeError("the rule broke")
        return self.answer


def test_the_push_takes_the_session_s_own_space(client, app_token, uploader, runner, monkeypatch):
    from lineup_agent import hub_sessions_remote

    monkeypatch.setattr(hub_sessions_remote, "PUSH_AFTER", 0.05)
    center = FakePush()
    monkeypatch.setattr(client.app.state, "hub_push", center)
    a_session(client, uploader)
    ready(client, app_token, runner)
    command = send(client, app_token).json()["command"]
    claim(client, runner, command["id"])
    state = client.app.state
    kept = state.hub_space
    rule = FakeRule("perso")
    try:
        state.hub_space = rule
        ask(client, runner, command["id"], summary="Run the tests")
        (event,) = pushed(center, 1)
        kind, item = [entry for entry in rule.items if entry[1]][-1]
        # The rule judged this session's own fields and the prompt's words.
        assert kind == "session" and item["machine"] == "mac" and item["repo"] == "widgets"
        assert item["cwd"] == "/Users/x/dev/widgets" and item["summary"] == "Run the tests"
        assert event.space == "perso"
        # A rule that fails keeps it Pro.
        state.hub_space = FakeRule(fails=True)
        ask(client, runner, command["id"])
        assert pushed(center, 2)[1].space == "pro"
    finally:
        state.hub_space = kept
    # No rule at all: Pro.

    class Bare:
        class state:  # noqa: N801
            pass

    assert hub_sessions_remote.prompt_space(Bare, {"machine": "mac"}) == "pro"


def test_the_push_waits_for_twenty_seconds_by_default():
    from lineup_agent import hub_sessions_remote

    assert hub_sessions_remote.PUSH_AFTER == 20.0


# --- Live activity -----------------------------------------------------------------------

TOKEN_SHAPE = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"


def activity(client, token, **params):
    return client.get(
        f"{BASE}/sessions/remote/activity",
        params={"session_id": SID, **params},
        headers=bearer(token),
    )


def test_a_run_s_activity_is_read_live_by_the_app(client, app_token, uploader, runner):
    a_session(client, uploader)
    ready(client, app_token, runner)
    command = send(client, app_token).json()["command"]
    claim(client, runner, command["id"])
    empty = activity(client, app_token).json()
    assert empty == {"items": [], "last": 0, "active": True}
    items = [
        {"kind": "tool", "tool": "Bash", "text": f"Running Bash: echo {TOKEN_SHAPE}"},
        {"kind": "text", "key": "msg_1:0", "text": "All green so"},
    ]
    told = event(client, runner, command["id"], "activity", items=items)
    assert told.json() == {"state": "running", "stop": False}
    first = activity(client, app_token).json()
    assert [i["kind"] for i in first["items"]] == ["tool", "text"]
    assert TOKEN_SHAPE not in json.dumps(first), "redacted on the hub too"
    assert first["items"][0]["command_id"] == command["id"]
    # The reply's text grows under its key: the old row goes, the new one comes after.
    more = [{"kind": "text", "key": "msg_1:0", "text": "All green so far."}]
    event(client, runner, command["id"], "activity", items=more)
    after = activity(client, app_token, after=first["last"]).json()
    assert [i["text"] for i in after["items"]] == ["All green so far."]
    assert after["last"] > first["last"]
    latest = activity(client, app_token).json()["items"]
    assert [i["text"] for i in latest][-1] == "All green so far." and len(latest) == 2
    event(client, runner, command["id"], "activity", items=[{"kind": "turn_end"}])
    event(client, runner, command["id"], "done")
    ended = activity(client, app_token, after=after["last"]).json()
    assert [i["kind"] for i in ended["items"]] == ["turn_end"] and ended["active"] is False
    nothing = activity(client, app_token, after=ended["last"], wait=0).json()
    assert nothing["items"] == [] and nothing["last"] == ended["last"]
    # Ended: no more activity for it.
    late = event(client, runner, command["id"], "activity", items=[{"kind": "turn_end"}])
    assert code_of(late, 409) == "finished"


@pytest.mark.parametrize(
    "items",
    [
        None,
        [],
        [{"kind": "shell", "text": "x"}],
        [{"kind": "text", "key": "../x", "text": "x"}],
        [{"kind": "text", "text": "no key"}],
        [{"kind": "tool", "text": 5}],
        [{"kind": "turn_end"}] * 51,
    ],
)
def test_activity_is_checked(client, app_token, uploader, runner, items):
    a_session(client, uploader)
    ready(client, app_token, runner)
    command = send(client, app_token).json()["command"]
    claim(client, runner, command["id"])
    body = {} if items is None else {"items": items}
    assert code_of(event(client, runner, command["id"], "activity", **body), 422) == "invalid"


def test_items_come_with_the_activity_event_only(client, app_token, uploader, runner):
    a_session(client, uploader)
    ready(client, app_token, runner)
    command = send(client, app_token).json()["command"]
    claim(client, runner, command["id"])
    told = event(client, runner, command["id"], "progress", items=[{"kind": "turn_end"}])
    assert code_of(told, 422) == "invalid"


def test_activity_keeps_the_latest_rows_of_a_command(
    client, app_token, uploader, runner, monkeypatch
):
    from lineup_agent import hub_sessions_remote

    monkeypatch.setattr(hub_sessions_remote, "MAX_ACTIVITY_ROWS", 3)
    a_session(client, uploader)
    ready(client, app_token, runner)
    command = send(client, app_token).json()["command"]
    claim(client, runner, command["id"])
    lines = [{"kind": "tool", "tool": "Read", "text": f"Reading f{n}"} for n in range(5)]
    event(client, runner, command["id"], "activity", items=lines)
    kept = activity(client, app_token).json()["items"]
    assert [i["text"] for i in kept] == ["Reading f2", "Reading f3", "Reading f4"]


def test_only_an_app_reads_the_activity(client, app_token, uploader, runner):
    a_session(client, uploader)
    for token in (uploader, runner):
        assert code_of(activity(client, token), 403) == "forbidden"
    assert code_of(activity(client, app_token, session_id="../etc"), 400) == "bad_request"
    other = "3f2a9c1e-0000-4000-8000-000000000009"
    assert code_of(activity(client, app_token, session_id=other), 404) == "not_found"
    assert code_of(activity(client, app_token, after="-1"), 400) == "bad_request"
    assert code_of(activity(client, app_token, wait=26), 400) == "bad_request"
