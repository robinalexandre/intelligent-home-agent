from datetime import timedelta
from types import SimpleNamespace
from urllib.parse import quote

import httpx
import pytest

from lineup_agent import hub_dev, hub_github
from lineup_agent.hub_github import LOG_BYTES, LOG_LINES, job_state, log_excerpt
from lineup_agent.hub_space import SpaceSettings
from tests.test_hub import assert_error
from tests.test_hub_github import (
    ADO_RECORD,
    BASE,
    ENTRY,
    JOB,
    PR_ID,
    RECORD,
    Wiring,
    make_app,
)

TOKEN = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"

STEPS = [
    {"number": 1, "name": "Set up job", "conclusion": "success"},
    {"number": 2, "name": "Run actions/checkout@v4", "conclusion": "success"},
    {"number": 3, "name": "Tests", "conclusion": "failure"},
    {"number": 4, "name": "Upload coverage", "conclusion": "skipped"},
    {"number": 5, "name": "Post Run actions/checkout@v4", "conclusion": "success"},
    {"number": 6, "name": "Complete job", "conclusion": "success"},
]

LOG = "\n".join(
    f"2026-11-26T12:01:0{i % 10}.1234567Z {line}"
    for i, line in enumerate(
        [
            "﻿Current runner version: '2.320.0'",
            "##[group]Operating System",
            "Ubuntu",
            "##[endgroup]",
            "##[group]Run actions/checkout@v4",
            "with:",
            "##[endgroup]",
            "Syncing repository: acme/widgets",
            "##[group]Run pytest -q",
            "\x1b[36;1mpytest -q\x1b[0m",
            "##[endgroup]",
            "\x1b[31mFAILED\x1b[0m tests/test_a.py::test_x - assert 1 == 2",
            f"GITHUB_TOKEN={TOKEN}",
            "##[error]Process completed with exit code 1.",
            "Post job cleanup.",
            "[command]/usr/bin/git version",
            "Cleaning up orphan processes",
        ]
    )
)


def github_job(conclusion="failure", status="completed"):
    return {
        "id": 88,
        "run_id": 77,
        "head_sha": "abc",
        "name": "build",
        "status": status,
        "conclusion": conclusion if status == "completed" else None,
        "started_at": "2026-11-26T12:01:00Z",
        "completed_at": "2026-11-26T12:03:10Z" if status == "completed" else None,
        "html_url": JOB,
        "steps": [
            {
                **step,
                "status": "completed",
                "started_at": f"2026-11-26T12:0{step['number']}:00.000Z",
                "completed_at": f"2026-11-26T12:0{step['number']}:30.000Z",
            }
            for step in STEPS
        ],
    }


@pytest.fixture
async def routes(tmp_path):
    wired = Wiring(tmp_path)
    wired.host.jobs[88] = github_job()
    wired.host.logs[88] = LOG
    await wired.cache.refresh("startup")
    app, token, uploader = make_app(wired, tmp_path)
    app.include_router(hub_dev.router)
    app.state.hub_space = SpaceSettings(tmp_path / "hub" / "settings.json", "Europe/Paris")
    app.state.settings = SimpleNamespace(timezone="Europe/Paris", hub_github_actions=False)
    # The hub's GitHub says whether actions are allowed, as the server sets it from the setting.
    wired.github.actions = False
    yield SimpleNamespace(app=app, token=token, uploader=uploader, w=wired)
    await wired.http.aclose()


async def get(app, path: str, token: str | None) -> httpx.Response:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://hub") as client:
        return await client.get(f"{BASE}{path}", headers=headers)


def route(name: str = "build", pr_id: str = PR_ID) -> str:
    return f"/dev/prs/{pr_id}/checks/{quote(name, safe='')}"


async def with_checks(w, checks: dict) -> None:
    w.write(RECORD, {**ENTRY, "seen": {**ENTRY["seen"], "checks": checks}})
    await w.cache.refresh("poll")


# --- The route ---------------------------------------------------------------------------------


async def test_a_failed_job_shows_its_steps_and_the_failed_steps_log(routes):
    await with_checks(routes.w, {"build": {"state": "failed", "link": JOB, "run": 88}})
    answer = await get(routes.app, route(), routes.token)
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["check"] == {
        "name": "build",
        "state": "failed",
        "required": True,
        "link": JOB,
        "can_rerun": False,
    }
    assert body["job"] == {
        "id": 88,
        "name": "build",
        "state": "failed",
        "status": "completed",
        "conclusion": "failure",
        "started": "2026-11-26T12:01:00Z",
        "completed": "2026-11-26T12:03:10Z",
        "url": JOB,
    }
    assert [(s["number"], s["name"], s["state"]) for s in body["steps"]] == [
        (1, "Set up job", "passed"),
        (2, "Run actions/checkout@v4", "passed"),
        (3, "Tests", "failed"),
        (4, "Upload coverage", "skipped"),
        (5, "Post Run actions/checkout@v4", "passed"),
        (6, "Complete job", "passed"),
    ]
    assert body["steps"][2]["started"] == "2026-11-26T12:03:00Z"
    assert body["steps"][2]["completed"] == "2026-11-26T12:03:30Z"
    assert body["failed_step"] == 3
    log = body["log"]
    assert log["step"] == 3 and body["log_error"] is None
    assert log["text"].split("\n") == [
        "Run pytest -q",
        "pytest -q",
        "FAILED tests/test_a.py::test_x - assert 1 == 2",
        "GITHUB_TOKEN=[redacted]",
        "Error: Process completed with exit code 1.",
    ]
    assert log["lines"] == 5 and log["truncated"] is False
    assert TOKEN not in answer.text
    assert routes.w.host.asked("GET", "repos/acme/widgets/actions/jobs") == [
        "repos/acme/widgets/actions/jobs/88",
        "repos/acme/widgets/actions/jobs/88/logs",
    ]
    # The signed address is asked without the server's token.
    assert routes.w.host.asked("GET", "logs/") == ["logs/88"]
    assert "authorization" not in routes.w.host.blob_headers[0]
    assert routes.w.host.asked("POST") == []


async def test_a_passed_job_shows_its_steps_without_a_log(routes):
    routes.w.host.jobs[88] = github_job("success")
    routes.w.host.jobs[88]["steps"][2]["conclusion"] = "success"
    answer = await get(routes.app, route(), routes.token)
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["job"]["state"] == "passed" and body["failed_step"] is None
    assert body["log"] is None and body["log_error"] is None
    assert routes.w.host.asked("GET", "logs/") == []
    assert not [p for p in routes.w.host.asked("GET") if p.endswith("/logs")]


async def test_a_name_with_a_slash_is_one_check(routes):
    await with_checks(routes.w, {"lint / ruff": {"state": "failed", "link": JOB, "run": 88}})
    answer = await get(routes.app, route("lint / ruff"), routes.token)
    assert answer.status_code == 200, answer.text
    assert answer.json()["check"]["name"] == "lint / ruff"


async def test_a_finished_job_is_kept_a_few_minutes(routes):
    for _ in range(3):
        assert (await get(routes.app, route(), routes.token)).status_code == 200
    assert routes.w.host.asked("GET", "repos/acme/widgets/actions/jobs/88") == [
        "repos/acme/widgets/actions/jobs/88",
        "repos/acme/widgets/actions/jobs/88/logs",
    ]
    routes.w.clock.now += hub_github.JOB_KEPT + timedelta(seconds=1)
    assert (await get(routes.app, route(), routes.token)).status_code == 200
    assert len(routes.w.host.asked("GET", "repos/acme/widgets/actions/jobs/88")) == 4


async def test_a_running_job_is_asked_again_soon(routes):
    routes.w.host.jobs[88] = github_job(status="in_progress")
    assert (await get(routes.app, route(), routes.token)).json()["job"]["state"] == "running"
    routes.w.clock.now += hub_github.JOB_RUNNING_KEPT + timedelta(seconds=1)
    routes.w.host.jobs[88] = github_job()
    body = (await get(routes.app, route(), routes.token)).json()
    assert body["job"]["state"] == "failed" and body["log"]["step"] == 3


async def test_a_log_github_cannot_give_leaves_the_steps(routes):
    routes.w.host.log_status = 404
    answer = await get(routes.app, route(), routes.token)
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["log"] is None and "404" in body["log_error"]
    assert len(body["steps"]) == 6


async def test_github_down_is_upstream(routes):
    routes.w.host.down = True
    assert_error(await get(routes.app, route(), routes.token), 502, "upstream")


async def test_a_job_github_puts_in_another_run_is_refused(routes):
    routes.w.host.jobs[88]["run_id"] = 99
    assert_error(await get(routes.app, route(), routes.token), 409, "host_refused")


async def test_an_azure_devops_pr_never_asks_github(routes):
    answer = await get(routes.app, route(pr_id=ADO_RECORD[9:-5]), routes.token)
    assert_error(answer, 409, "not_github")
    assert routes.w.host.calls == []


@pytest.mark.parametrize(
    "check",
    [
        # A commit status, whatever its link: anyone who may set one picks it.
        {"state": "failed", "link": JOB},
        {"state": "failed", "link": "https://github.com/evil/x/actions/runs/77/job/88", "run": 5},
        {"state": "failed", "link": "https://codecov.io/x", "run": 600},
        {"state": "failed", "link": JOB + "?pr=412", "run": 88},
        {"state": "failed", "link": None, "run": 88},
    ],
)
async def test_a_check_that_is_not_an_actions_job_of_the_pr_is_not_github(routes, check):
    await with_checks(routes.w, {"build": check})
    assert_error(await get(routes.app, route(), routes.token), 409, "not_github")
    assert routes.w.host.calls == []


@pytest.mark.parametrize(
    "path",
    [route("nope"), route(pr_id="nope"), route(pr_id="widgets-1-00000000"), "/dev/prs/../checks/x"],
)
async def test_an_unknown_pr_or_check_is_not_found(routes, path):
    answer = await get(routes.app, path, routes.token)
    assert answer.status_code == 404, answer.text
    assert routes.w.host.calls == []


async def test_the_route_needs_an_app_token(routes):
    assert_error(await get(routes.app, route(), None), 401, "unauthorized")
    assert_error(await get(routes.app, route(), routes.uploader), 403, "forbidden")


async def test_the_main_app_mounts_the_route():
    from lineup_agent.main import app

    # Mounted: the path matches one of the app's routes (each answers 404 with the hub off).
    scope = {"type": "http", "method": "GET", "path": f"/hub/v1{route()}"}
    assert any(r.matches(scope)[0].name == "FULL" for r in app.routes)


# --- The log excerpt ---------------------------------------------------------------------------


def steps(*states: str) -> list[dict]:
    return [{"number": i + 1, "name": f"Step {i}", "state": s} for i, s in enumerate(states)]


def test_a_log_without_steps_keeps_its_last_lines_within_the_bounds():
    raw = "\n".join(f"2026-11-26T12:00:00.0000000Z line {i} " + "x" * 200 for i in range(400))
    excerpt = log_excerpt(raw, steps("failed"), 1)
    lines = excerpt["text"].split("\n")
    assert excerpt["step"] is None and excerpt["truncated"] is True
    assert len(lines) <= LOG_LINES and len(excerpt["text"].encode()) <= LOG_BYTES
    assert lines[-1].startswith("line 399 ") and excerpt["lines"] == len(lines)


def test_a_composite_step_falls_back_to_the_part_with_the_error():
    raw = "\n".join(
        [
            "##[group]Run ./.github/actions/setup",
            "##[group]Run npm ci",
            "added 3 packages",
            "##[endgroup]",
            "##[group]Run npm test",
            "1 failing",
            "##[error]Process completed with exit code 1.",
        ]
    )
    excerpt = log_excerpt(raw, steps("passed", "failed"), 2)
    assert excerpt["step"] == 2
    assert excerpt["text"] == "Run npm test\n1 failing\nError: Process completed with exit code 1."


def test_a_long_line_is_clipped_after_it_was_redacted():
    raw = f"##[group]Run x\nexport GITHUB_TOKEN={TOKEN} " + "y" * 5000 + "\n##[error]boom"
    excerpt = log_excerpt(raw, steps("failed"), 1)
    assert TOKEN not in excerpt["text"] and "[redacted]" in excerpt["text"]
    assert excerpt["truncated"] is True and excerpt["text"].split("\n")[1].endswith("…")


@pytest.mark.parametrize(
    "status, conclusion, state",
    [
        ("completed", "success", "passed"),
        ("completed", "failure", "failed"),
        ("completed", "timed_out", "failed"),
        ("completed", "cancelled", "canceled"),
        ("completed", "skipped", "skipped"),
        ("completed", None, "failed"),
        ("in_progress", None, "running"),
        ("queued", None, "queued"),
        ("waiting", None, "queued"),
    ],
)
def test_job_states(status, conclusion, state):
    assert job_state(status, conclusion) == state
