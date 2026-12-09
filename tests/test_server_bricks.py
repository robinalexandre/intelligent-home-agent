"""Parts of the server added from the Lineup app (server_bricks.py, docs/hub-api.md §2.9):
only a paired app's confirmed tap reaches root's supervisor, signed with the key next to its
socket; no tool of the assistant can. The supervisor here is the real one
(deploy/supervisor.py) over a fake stack, behind the agent's own client."""

from __future__ import annotations

import ast
import logging
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from lineup_agent import main, server_bricks
from lineup_agent.config import get_settings
from tests import test_supervisor as root
from tests.test_hub_features import _app, env, features  # noqa: F401 (env is a fixture)
from tests.test_hub_guides import AGENT_TOKEN, BASE, _pair, assert_error

SRC = Path(__file__).resolve().parent.parent / "src" / "lineup_agent"
KEY = "ab" * 32


def wire(client: TestClient, supervisor, key: str = KEY, key_file: Path | None = None) -> None:
    """The agent's client to ``supervisor``, through the same checks as its socket."""
    signatures = root.sup.Signatures(KEY.encode())

    def handler(request: httpx.Request) -> httpx.Response:
        status, content = root.sup.answer(
            supervisor,
            signatures,
            request.method,
            request.url.raw_path.decode(),
            request.headers,
            request.content,
        )
        return httpx.Response(status, json=content)

    assert key_file is not None
    key_file.write_text(key + "\n")
    client.app.state.supervisor = server_bricks.Supervisor(
        "/nowhere.sock", str(key_file), transport=httpx.MockTransport(handler)
    )


@pytest.fixture
def served(env, monkeypatch):  # noqa: F811 (the fixture of test_hub_features)
    key_file = env / "supervisor-key"
    monkeypatch.setenv("SUPERVISOR_SOCKET", str(env / "supervisor.sock"))
    monkeypatch.setenv("SUPERVISOR_KEY_FILE", str(key_file))
    get_settings.cache_clear()
    server_bricks.CHANGES._hits.clear()
    supervisor, stack = root.make(env / "root")
    with TestClient(main.app) as client:
        wire(client, supervisor, key_file=key_file)
        yield _app(client), supervisor, stack


def parts(client, **headers) -> dict:
    answer = client.get(f"{BASE}/server/bricks", headers=headers)
    assert answer.status_code == 200, answer.text
    return answer.json()


def add(client, name: str, kind: str = "brick", **extra):
    body = {"kind": kind, "name": name, "on": True, "confirmed": True, **extra}
    return client.post(f"{BASE}/server/bricks", json=body)


# --- What the app reads -----------------------------------------------------------------------


def test_the_app_sees_what_may_be_added_and_the_rows_offer_it(served):
    client, _, _ = served
    assert "server_bricks" in client.get(f"{BASE}/about").json()["features"]
    seen = parts(client)
    assert seen["mode"] == "supervisor" and seen["available"] is True and seen["job"] is None
    items = {(i["kind"], i["name"]): i for i in seen["items"]}
    assert set(items) == set(server_bricks.PARTS)
    kb = items[("brick", "kb")]
    assert kb["on"] is False and kb["download_mb"] == 900 and kb["features"] == ["kb"]
    assert "900 MB" in kb["confirm"] and "restarts" in kb["confirm"]
    assert items[("extra", "voice")]["features"] == ["voice_messages"]
    rows = features(client)
    assert rows["kb"]["server_add"]["name"] == "kb"
    assert rows["whatsapp"]["server_add"]["download_mb"] == 1100
    # Voice: the image here has no speech model's library.
    assert rows["voice_messages"]["server_add"]["kind"] == "extra"
    # iCloud's library is in this image: nothing to add.
    assert rows["icloud"]["server_add"] is None
    assert rows["meals"]["server_add"] is None
    french = features(client, **{"Accept-Language": "fr"})
    assert "Mo à télécharger" in french["kb"]["server_add"]["confirm"]


def test_a_confirmed_tap_adds_the_part_and_its_progress_is_said(served):
    client, supervisor, stack = served
    answer = add(client, "kb")
    assert answer.status_code == 202, answer.text
    job = answer.json()["job"]
    assert job["name"] == "kb" and job["state"] == "done" and job["final"] is True
    assert job["steps"] == ["preparing", "pulling", "starting", "checking", "done"]
    assert ["pull", "--quiet", "kb"] in stack.calls()
    seen = parts(client, **{"Accept-Language": "fr"})
    assert seen["job"]["state_label"] == "Terminé"
    assert {(i["name"], i["on"]) for i in seen["items"]} >= {("kb", True)}
    assert features(client)["kb"]["server_add"] is None


def test_a_rolled_back_part_says_why_in_the_apps_language(env, monkeypatch):  # noqa: F811
    key_file = env / "supervisor-key"
    monkeypatch.setenv("SUPERVISOR_SOCKET", str(env / "supervisor.sock"))
    monkeypatch.setenv("SUPERVISOR_KEY_FILE", str(key_file))
    get_settings.cache_clear()
    server_bricks.CHANGES._hits.clear()
    supervisor, _ = root.make(env / "root", {"healthy": lambda text: "waha" not in text})
    with TestClient(main.app) as raw:
        wire(raw, supervisor, key_file=key_file)
        client = _app(raw)
        job = add(client, "whatsapp").json()["job"]
        assert job["state"] == "rolled_back" and job["reason"] == "unhealthy"
        spanish = parts(client, **{"Accept-Language": "es"})["job"]
        assert spanish["state_label"] == "Vuelto a como estaba"
        assert spanish["reason_text"].startswith("El servidor no respondió")


def test_only_a_paired_app_confirming_reaches_it(served):
    client, supervisor, stack = served
    for headers in ({"Authorization": f"Bearer {AGENT_TOKEN}"}, {"Authorization": "Bearer x"}):
        assert client.get(f"{BASE}/server/bricks", headers=headers).status_code in (401, 403)
        answer = client.post(
            f"{BASE}/server/bricks",
            json={"kind": "brick", "name": "kb", "on": True, "confirmed": True},
            headers=headers,
        )
        assert answer.status_code in (401, 403)
    computer = _pair(client, kind="uploader")
    answer = client.post(
        f"{BASE}/server/bricks",
        json={"kind": "brick", "name": "kb", "on": True, "confirmed": True},
        headers={"Authorization": f"Bearer {computer}"},
    )
    assert_error(answer, 403, "forbidden")
    body = assert_error(
        client.post(f"{BASE}/server/bricks", json={"kind": "brick", "name": "kb", "on": True}),
        428,
        "confirmation_needed",
    )
    assert "Confirm first" in body["detail"]
    assert_error(add(client, "coder"), 422, "invalid", "name")
    assert_error(add(client, "kb", kind="compose"), 422, "invalid", "kind")
    assert_error(add(client, "kb", on="yes"), 422, "invalid", "on")
    assert stack.commands == []


def test_three_changes_in_ten_minutes_per_device(served):
    client, _, _ = served
    assert add(client, "kb").status_code == 202
    assert (
        client.post(
            f"{BASE}/server/bricks",
            json={"kind": "brick", "name": "kb", "on": False, "confirmed": True},
        ).status_code
        == 202
    )
    assert add(client, "kb").status_code == 202
    answer = add(client, "whatsapp")
    assert_error(answer, 429, "rate_limited")
    assert int(answer.headers["Retry-After"]) > 0


def test_what_the_supervisor_refuses_is_said_in_the_apps_language(served):
    client, supervisor, _ = served
    for _ in range(root.sup.JOBS_A_DAY):
        supervisor.tries.add()
    answer = client.post(
        f"{BASE}/server/bricks",
        json={"kind": "brick", "name": "kb", "on": True, "confirmed": True},
        headers={"Accept-Language": "fr"},
    )
    body = assert_error(answer, 429, "limit")
    assert body["detail"].startswith("Six changements par jour")


def test_a_wrong_key_is_refused_by_the_supervisor(served, env):  # noqa: F811
    client, supervisor, stack = served
    wire(client, supervisor, key="cd" * 32, key_file=env / "other-key")
    seen = parts(client)
    assert seen["mode"] == "unreachable" and seen["available"] is False and seen["items"] == []
    assert features(client)["kb"]["server_add"] is None
    answer = add(client, "kb")
    assert answer.status_code == 502
    assert stack.commands == []


def test_the_key_never_leaves_the_agent(served, caplog):
    client, _, _ = served
    caplog.set_level(logging.DEBUG)
    texts = [client.get(f"{BASE}/server/bricks").text, add(client, "kb").text]
    texts.append(client.get(f"{BASE}/features").text)
    for text in [*texts, caplog.text]:
        assert KEY not in text


# --- Elsewhere ----------------------------------------------------------------------------------


def test_without_a_supervisor_the_rows_keep_their_words(env, monkeypatch):  # noqa: F811
    with TestClient(main.app) as raw:
        client = _app(raw)
        seen = parts(client)
        # Tests run outside Docker: the app is told it is done by hand.
        assert seen["mode"] == "not_docker" and seen["available"] is False
        assert "docs/install.md" in seen["manual"]
        rows = features(client)
        assert rows["kb"]["server_add"] is None
        assert "compose/kb.yml" in rows["kb"]["not_in_app"]
        assert rows["kb"]["not_in_app"].endswith(server_bricks.manual_text("en"))
        raw.app.state.restart_available = True
        assert parts(client)["mode"] == "manual"
        assert features(client)["kb"]["not_in_app"].endswith("added on the server.")
        assert "server_bricks" not in client.get(f"{BASE}/about").json()["features"]
        answer = add(client, "kb")
        body = assert_error(answer, 409, "not_available")
        assert "add it on the server" in body["detail"]


def test_the_one_click_deploy_keeps_its_warden(env, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setenv("SERVICE_SWITCHES_DIR", str(tmp_path / "switches"))
    get_settings.cache_clear()
    with TestClient(main.app) as raw:
        client = _app(raw)
        assert parts(client)["mode"] == "one_click"
        assert features(client)["kb"]["server_add"] is None


# --- Never from a tool ---------------------------------------------------------------------------


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text())
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
            found.update(f"{node.module}.{alias.name}" for alias in node.names)
        elif isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
    return found


def test_no_tool_reaches_the_supervisor():
    """The model's tools (tools/, the agent's loop, the engines) never import the client nor
    read where it is kept; only main.py opens it and only the hub's routes call it."""
    users = []
    for path in sorted(SRC.rglob("*.py")):
        if path.name == "server_bricks.py":
            continue
        text = path.read_text()
        if any("server_bricks" in name for name in _imports(path)):
            users.append(path.relative_to(SRC).as_posix())
        if path.parent.name == "tools" or path.name.startswith(("agent", "engine")):
            assert "server_bricks" not in text, path
            assert "supervisor" not in text.lower(), path
            assert "SUPERVISOR_" not in text, path
    assert users == ["hub_features.py", "main.py"]
    main_text = (SRC / "main.py").read_text()
    assert main_text.count("app.state.supervisor") == 2


def test_no_tool_of_a_running_agent_is_the_supervisors(served):
    client, _, _ = served
    tools = client.app.state.agent.tools.tools()
    assert tools
    for tool in tools:
        handler = getattr(tool, "handler", None)
        assert getattr(handler, "__module__", "") != "lineup_agent.server_bricks", tool.name
        assert "supervisor" not in tool.name and "brick" not in tool.name
    # The settings the tools are built with hold a path, never the key.
    settings = client.app.state.settings
    assert settings.supervisor_key_file and KEY not in settings.model_dump_json()
