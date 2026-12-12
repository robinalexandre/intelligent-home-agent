"""GitHub deployments waiting for a review (hub_deployments.py, API §7.5)."""

import json
from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
import pytest

from lineup_agent import hub_deployments, hub_dev, hub_features, hub_push, push_relay
from lineup_agent.hub_space import SpaceSettings
from tests.test_hub import assert_error
from tests.test_hub_check_job import TOKEN
from tests.test_hub_github import BASE, Wiring, make_app

HEAD = "e" * 40
RUN = 4242
RUN_URL = f"https://github.com/acme/widgets/actions/runs/{RUN}"
DEPLOY = hub_deployments.deployment_id(RUN_URL)


def waiting_run(**over) -> dict:
    return {
        "id": RUN,
        "html_url": RUN_URL,
        "name": "deploy",
        "run_number": 31,
        "head_branch": "main",
        "head_sha": HEAD,
        "status": "waiting",
        "event": "push",
        "actor": {"login": "ana"},
        "head_commit": {"message": "feat: ship it\n\nbody"},
        "created_at": "2026-11-26T12:00:00Z",
        **over,
    }


def pending(can: bool = True, env_id: int = 7, name: str = "production") -> dict:
    return {
        "environment": {
            "id": env_id,
            "name": name,
            "html_url": f"https://github.com/acme/widgets/deployments/{name}",
        },
        "wait_timer": 0,
        "current_user_can_approve": can,
        "reviewers": [
            {"type": "User", "reviewer": {"login": "jane"}},
            {"type": "Team", "reviewer": {"slug": "ops"}},
        ],
    }


class GitHubActions:
    """GitHub's waiting runs and pending deployments of acme/widgets."""

    def __init__(self, wired: Wiring) -> None:
        self.runs = [waiting_run()]
        self.pending = [pending()]
        self.reviews: list[dict] = []
        self.refusal: tuple[int, str] | None = None
        self.down = False
        handle = wired.host.handle

        async def actions(request: httpx.Request) -> httpx.Response:
            path = request.url.path.strip("/")
            base = "repos/acme/widgets/actions/runs"
            if path == base and request.url.params.get("status") == "waiting":
                if self.down:
                    return httpx.Response(503)
                return httpx.Response(200, json={"workflow_runs": self.runs})
            if path == f"{base}/{RUN}/pending_deployments":
                if request.method == "POST" and self.refusal:
                    return httpx.Response(self.refusal[0], json={"message": self.refusal[1]})
                if request.method == "POST":
                    self.reviews.append(json.loads(request.content))
                    return httpx.Response(200, json=[])
                return httpx.Response(200, json=self.pending)
            if path == f"{base}/{RUN}" and request.method == "GET":
                found = next((r for r in self.runs if r["id"] == RUN), None)
                return httpx.Response(200 if found else 404, json=found or {"message": "Not Found"})
            if (
                path.startswith("repos/")
                and "/actions/runs" in path
                and "status" in request.url.params
            ):
                return httpx.Response(200, json={"workflow_runs": []})
            return await handle(request)

        wired.host.handle = actions


class NoSnapshot:
    sections: dict = {}
    error = None

    async def fresh(self) -> None:
        return None


class Pushes:
    enabled = True

    def __init__(self) -> None:
        self.events: list[hub_push.Event] = []
        self.sent: set[tuple[str, str]] = set()

    def world(self):
        return SimpleNamespace(space=lambda kind, item: "perso")

    def notify(self, event):
        key = (event.item_id, event.occurrence)
        if key in self.sent:
            return None
        self.sent.add(key)
        self.events.append(event)
        return "n1"


@pytest.fixture
async def routes(tmp_path, monkeypatch):
    monkeypatch.setattr(hub_dev, "utcnow", lambda: datetime(2026, 11, 26, 14, 0, tzinfo=UTC))
    wired = Wiring(tmp_path)
    gh = GitHubActions(wired)
    await wired.cache.refresh("startup")
    app, token, uploader = make_app(wired, tmp_path)
    app.include_router(hub_deployments.router)
    app.state.hub_space = SpaceSettings(tmp_path / "hub" / "settings.json", "Europe/Paris")
    app.state.hub_pr_snapshot = NoSnapshot()
    hub_deployments.open_deployments(app, wired.github)
    yield SimpleNamespace(app=app, token=token, uploader=uploader, w=wired, gh=gh)
    await wired.http.aclose()


async def call(routes, method: str, path: str, body=None, token=None) -> httpx.Response:
    transport = httpx.ASGITransport(app=routes.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://hub") as client:
        return await client.request(
            method,
            f"{BASE}{path}",
            json=body,
            headers={"Authorization": f"Bearer {token or routes.token}"},
        )


def review(**over) -> dict:
    return {"head": HEAD, "state": "approved", "comment": "Go.", **over}


async def test_a_waiting_deployment_is_listed_with_what_it_deploys(routes):
    answer = await call(routes, "GET", "/dev/deployments")
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["can_act"] is True and body["errors"] == []
    (item,) = body["deployments"]
    assert item["id"] == DEPLOY and item["repo"] == "widgets" and item["owner"] == "acme"
    assert item["workflow"] == "deploy" and item["number"] == 31 and item["branch"] == "main"
    assert item["commit"] == "feat: ship it" and item["head"] == HEAD and item["space"] == "perso"
    (env,) = item["environments"]
    assert env == {
        "id": 7,
        "name": "production",
        "url": "https://github.com/acme/widgets/deployments/production",
        "can_approve": True,
        "wait_timer": 0,
        "reviewers": ["jane", "team:ops"],
    }
    assert item["can_approve"] is True


async def test_approving_sends_the_environments_and_the_comment(routes):
    answer = await call(routes, "POST", f"/dev/deployments/{DEPLOY}/review", review())
    assert answer.status_code == 200, answer.text
    assert answer.json() == {"state": "approved", "environments": [7]}
    assert routes.gh.reviews == [{"environment_ids": [7], "state": "approved", "comment": "Go."}]


async def test_rejecting_works_the_same(routes):
    body = review(state="rejected", comment="Not on a Friday.", environments=[7])
    answer = await call(routes, "POST", f"/dev/deployments/{DEPLOY}/review", body)
    assert answer.status_code == 200, answer.text
    assert routes.gh.reviews[0]["state"] == "rejected"


async def test_a_push_in_between_or_a_run_no_longer_waiting_is_refused(routes):
    answer = await call(routes, "POST", f"/dev/deployments/{DEPLOY}/review", review(head="f" * 40))
    assert_error(answer, 409, "head_moved")
    routes.gh.runs[0]["status"] = "in_progress"
    answer = await call(routes, "POST", f"/dev/deployments/{DEPLOY}/review", review())
    assert_error(answer, 409, "not_waiting")
    assert routes.gh.reviews == []


async def test_only_the_reviewers_the_environment_names_may_review(routes):
    routes.gh.pending = [pending(can=False)]
    answer = await call(routes, "POST", f"/dev/deployments/{DEPLOY}/review", review())
    detail = assert_error(answer, 409, "not_reviewer")["detail"]
    assert "production: jane, team:ops" in detail
    assert routes.gh.reviews == []


@pytest.mark.parametrize(
    "body, field",
    [
        (review(head="main"), "head"),
        (review(state="maybe"), "state"),
        (review(comment="x" * 1001), "comment"),
        (review(comment=f"use {TOKEN}"), "comment"),
        (review(environments=["7"]), "environments"),
        (review(environments=[8]), "environments"),
    ],
)
async def test_a_malformed_review_is_refused(routes, body, field):
    answer = await call(routes, "POST", f"/dev/deployments/{DEPLOY}/review", body)
    assert_error(answer, 422, "invalid", field)
    assert routes.gh.reviews == []


async def test_actions_off_unknown_or_an_uploader_are_refused(routes):
    assert_error(
        await call(routes, "POST", "/dev/deployments/d_00000000/review", review()), 404, "not_found"
    )
    routes.w.github.actions = False
    assert_error(
        await call(routes, "POST", f"/dev/deployments/{DEPLOY}/review", review()), 503, "disabled"
    )
    answer = await call(routes, "GET", "/dev/deployments", token=routes.uploader)
    assert_error(answer, 403, "forbidden")


async def test_github_refusing_is_said_and_a_repo_that_fails_is_listed_as_an_error(routes):
    routes.gh.refusal = (422, "Required reviewers")
    answer = await call(routes, "POST", f"/dev/deployments/{DEPLOY}/review", review())
    assert "Required reviewers" in assert_error(answer, 409, "host_refused")["detail"]
    routes.app.state.hub_deployments.forget()
    routes.gh.down = True
    body = (await call(routes, "GET", "/dev/deployments")).json()
    assert body["deployments"] == [] and body["errors"][0].startswith("acme/widgets:")


async def test_each_waiting_deployment_is_pushed_once(routes):
    deployments = routes.app.state.hub_deployments
    pushes = Pushes()
    assert await deployments.announce(pushes, "en") == 1
    assert await deployments.announce(pushes, "en") == 0
    (event,) = pushes.events
    assert event.kind == "deploy.waiting" and event.item_id == DEPLOY
    assert event.title == "Deployment waiting for your review"
    assert (
        event.body == "widgets · deploy · production" and event.url == f"hub://deployment/{DEPLOY}"
    )
    # One the user may not review is not pushed.
    routes.gh.pending = [pending(can=False, env_id=9, name="staging")]
    assert await deployments.announce(pushes, "en") == 0


def test_the_push_kind_is_known_to_the_relay_and_the_feature_comes_with_dev():
    from lineup_agent.main import app

    assert "deploy.waiting" in push_relay.CATEGORIES and hub_push.CATEGORIES["deploy_waiting"]
    dev = next(f for f in hub_features.FEATURES if f.name == "dev")
    assert "dev_deployments" in dev.names
    for method, path in (
        ("GET", "/dev/deployments"),
        ("POST", f"/dev/deployments/{DEPLOY}/review"),
    ):
        scope = {"type": "http", "method": method, "path": f"{BASE}{path}"}
        assert any(r.matches(scope)[0].name == "FULL" for r in app.routes), path
