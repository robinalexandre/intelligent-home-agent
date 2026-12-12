"""A GitHub PR's conversation and the actions taken in it (hub_pr_actions.py, API §7.4)."""

import json
from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
import pytest

from lineup_agent import hub_dev, hub_features, hub_pr_actions
from lineup_agent.hub_space import SpaceSettings
from tests.test_hub import assert_error
from tests.test_hub_check_job import TOKEN
from tests.test_hub_github import ADO_RECORD, BASE, PR_ID, RECORD, Wiring, make_app

HEAD = "c" * 40
DONE_RECORD = RECORD.replace("pr-watch/", "pr-watch/done/")


class NoSnapshot:
    sections: dict = {}
    error = None

    async def fresh(self) -> None:
        return None


class Writes:
    """What GitHub was asked to write, past the fake's reads."""

    def __init__(self, wired: Wiring) -> None:
        self.calls: list[tuple[str, str, dict | None]] = []
        self.graphql_error: str | None = None
        host = wired.host
        pull = host.pulls[("acme", "widgets", 412)]
        pull.update(node_id="PR_kw1", draft=False, user={"login": "ana"})
        pull["head"]["sha"] = HEAD
        host.check_runs[HEAD] = host.check_runs["abc"]
        host.issue_comments[412] = [
            {
                "id": 1,
                "user": {"login": "jane", "type": "User"},
                "body": f"Looks good, token {TOKEN}",
                "created_at": "2026-11-26T09:00:00Z",
                "html_url": "https://github.com/acme/widgets/pull/412#issuecomment1",
                "reactions": {"+1": 2, "heart": 0, "total_count": 2},
            }
        ]
        host.review_comments[412] = [
            {
                "id": 7,
                "user": {"login": "bob"},
                "body": "Rename this.",
                "path": "src/a.py",
                "line": 12,
                "side": "RIGHT",
                "created_at": "2026-11-26T10:00:00Z",
                "html_url": "https://github.com/acme/widgets/pull/412#discussion_r7",
            },
            {
                "id": 8,
                "user": {"login": "renovate[bot]", "type": "Bot"},
                "body": "Done.",
                "path": "src/a.py",
                "line": None,
                "in_reply_to_id": 7,
                "created_at": "2026-11-26T11:00:00Z",
            },
        ]
        handle = host.handle

        async def writes(request: httpx.Request) -> httpx.Response:
            path = request.url.path.strip("/")
            body = json.loads(request.content) if request.content else None
            if request.method == "GET" or path.startswith("repos/me/config"):
                return await handle(request)
            self.calls.append((request.method, path, body))
            if host.refuse.get(path):
                status, message = host.refuse[path]
                return httpx.Response(status, json={"message": message})
            if path == "graphql":
                if self.graphql_error:
                    return httpx.Response(200, json={"errors": [{"message": self.graphql_error}]})
                pull["draft"] = "convertPullRequestToDraft" in body["query"]
                return httpx.Response(200, json={"data": {}})
            if request.method == "PATCH" and path == "repos/acme/widgets/pulls/412":
                pull["state"] = body["state"]
                return httpx.Response(200, json=pull)
            if path.endswith("/reactions"):
                return httpx.Response(201, json={"id": 3, "content": body["content"]})
            posted = {
                "id": 99,
                "user": {"login": "ana"},
                "body": body["body"],
                "created_at": "2026-11-26T12:00:00Z",
                **({"path": body["path"], "line": body["line"]} if "path" in body else {}),
            }
            return httpx.Response(201, json=posted)

        host.handle = writes

    def paths(self) -> list[str]:
        return [f"{m} {p}" for m, p, _ in self.calls]


@pytest.fixture
async def routes(tmp_path, monkeypatch):
    monkeypatch.setattr(hub_dev, "utcnow", lambda: datetime(2026, 11, 26, 14, 0, tzinfo=UTC))
    wired = Wiring(tmp_path)
    writes = Writes(wired)
    await wired.cache.refresh("startup")
    app, token, uploader = make_app(wired, tmp_path)
    app.include_router(hub_pr_actions.router)
    app.include_router(hub_dev.router)
    app.state.hub_space = SpaceSettings(tmp_path / "hub" / "settings.json", "Europe/Paris")
    app.state.hub_pr_snapshot = NoSnapshot()
    yield SimpleNamespace(app=app, token=token, uploader=uploader, w=wired, writes=writes)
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


def pr(path: str) -> str:
    return f"/dev/prs/{PR_ID}{path}"


# --- The conversation ----------------------------------------------------------------------


async def test_the_conversation_shows_comments_threads_and_the_head(routes):
    answer = await call(routes, "GET", pr("/conversation"))
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["head"] == HEAD and body["state"] == "open" and body["draft"] is False
    assert body["can_act"] is True and body["author"] == "ana"
    first, review, reply = body["comments"]
    assert first["id"] == "issue/1" and first["reactions"] == {"+1": 2}
    # Someone else's words, redacted.
    assert TOKEN not in first["text"] and "[redacted]" in first["text"]
    assert review["file"] == "src/a.py" and review["line"] == 12 and review["side"] == "RIGHT"
    assert review["url"] == "https://github.com/acme/widgets/pull/412#discussion_r7"
    assert reply["reply_to"] == "review/7" and reply["bot"] is True and reply["outdated"] is True


async def test_the_conversation_is_read_without_actions_but_not_on_azure_devops(routes):
    routes.w.github.actions = False
    body = (await call(routes, "GET", pr("/conversation"))).json()
    assert body["can_act"] is False
    ado = ADO_RECORD[9:-5]
    assert_error(await call(routes, "GET", f"/dev/prs/{ado}/conversation"), 409, "host_unreachable")
    assert_error(
        await call(routes, "GET", "/dev/prs/widgets-1-00000000/conversation"), 404, "not_found"
    )


# --- Comments ------------------------------------------------------------------------------


async def test_a_conversation_comment_is_posted_at_the_head_shown(routes):
    answer = await call(routes, "POST", pr("/comments"), {"head": HEAD, "text": "Thanks!"})
    assert answer.status_code == 201, answer.text
    assert answer.json()["comment"]["id"] == "issue/99"
    assert routes.writes.calls == [
        ("POST", "repos/acme/widgets/issues/412/comments", {"body": "Thanks!"})
    ]


async def test_a_push_in_between_refuses_every_action(routes):
    other = "d" * 40
    for path, body in (
        ("/comments", {"head": other, "text": "Hi"}),
        ("/reactions", {"head": other, "on": "pr", "content": "+1"}),
        ("/ready", {"head": other, "draft": True}),
        ("/state", {"head": other, "state": "closed"}),
    ):
        assert_error(await call(routes, "POST", pr(path), body), 409, "head_moved")
    assert routes.writes.calls == []


async def test_a_reply_goes_in_its_review_thread(routes):
    body = {"head": HEAD, "text": "Done in the last commit.", "reply_to": "review/7"}
    answer = await call(routes, "POST", pr("/comments"), body)
    assert answer.status_code == 201, answer.text
    assert routes.writes.paths() == ["POST repos/acme/widgets/pulls/412/comments/7/replies"]
    unknown = {**body, "reply_to": "review/70"}
    assert_error(await call(routes, "POST", pr("/comments"), unknown), 404, "not_found")
    wrong = {**body, "reply_to": "issue/1"}
    assert_error(await call(routes, "POST", pr("/comments"), wrong), 422, "invalid", "reply_to")


async def test_a_line_comment_names_the_head_commit(routes):
    body = {"head": HEAD, "text": "Why?", "path": "src/a.py", "line": 14, "start_line": 12}
    answer = await call(routes, "POST", pr("/comments"), body)
    assert answer.status_code == 201, answer.text
    assert routes.writes.calls[0][2] == {
        "body": "Why?",
        "commit_id": HEAD,
        "path": "src/a.py",
        "line": 14,
        "side": "RIGHT",
        "start_line": 12,
        "start_side": "RIGHT",
    }
    for bad, field in (
        ({"line": 0}, "line"),
        ({"side": "UP"}, "side"),
        ({"start_line": 20}, "start_line"),
    ):
        answer = await call(routes, "POST", pr("/comments"), {**body, **bad})
        assert_error(answer, 422, "invalid", field)


@pytest.mark.parametrize(
    "body, field",
    [
        ({"text": "Hi"}, "head"),
        ({"head": "main", "text": "Hi"}, "head"),
        ({"head": HEAD, "text": " "}, "text"),
        ({"head": HEAD, "text": f"my token {TOKEN}"}, "text"),
        ({"head": HEAD, "text": "Hi", "reply_to": "review/7", "path": "a"}, "reply_to"),
    ],
)
async def test_a_malformed_comment_is_refused_and_nothing_posted(routes, body, field):
    assert_error(await call(routes, "POST", pr("/comments"), body), 422, "invalid", field)
    assert routes.writes.calls == []


async def test_actions_need_the_switch_and_github(routes):
    ado = ADO_RECORD[9:-5]
    body = {"head": HEAD, "text": "Hi"}
    assert_error(
        await call(routes, "POST", f"/dev/prs/{ado}/comments", body), 409, "host_unreachable"
    )
    routes.w.github.actions = False
    assert_error(await call(routes, "POST", pr("/comments"), body), 503, "disabled")
    assert_error(
        await call(routes, "POST", pr("/comments"), body, routes.uploader), 403, "forbidden"
    )
    assert routes.writes.calls == []


async def test_github_refusing_is_said_in_its_words(routes):
    routes.w.host.refuse["repos/acme/widgets/issues/412/comments"] = (
        403,
        "Resource not accessible",
    )
    answer = await call(routes, "POST", pr("/comments"), {"head": HEAD, "text": "Hi"})
    assert "Resource not accessible" in assert_error(answer, 409, "host_refused")["detail"]


# --- Reactions -----------------------------------------------------------------------------


async def test_a_reaction_on_the_pr_or_a_comment(routes):
    for on in ("pr", "issue/1", "review/7"):
        answer = await call(
            routes, "POST", pr("/reactions"), {"head": HEAD, "on": on, "content": "rocket"}
        )
        assert answer.status_code == 201, answer.text
    assert routes.writes.paths() == [
        "POST repos/acme/widgets/issues/412/reactions",
        "POST repos/acme/widgets/issues/comments/1/reactions",
        "POST repos/acme/widgets/pulls/comments/7/reactions",
    ]
    bad = {"head": HEAD, "on": "pr", "content": "fire"}
    assert_error(await call(routes, "POST", pr("/reactions"), bad), 422, "invalid", "content")
    gone = {"head": HEAD, "on": "issue/5", "content": "+1"}
    assert_error(await call(routes, "POST", pr("/reactions"), gone), 404, "not_found")


# --- Ready, draft, close, reopen -----------------------------------------------------------


async def test_draft_and_ready_for_review_through_graphql(routes):
    answer = await call(routes, "POST", pr("/ready"), {"head": HEAD, "draft": True})
    assert answer.status_code == 200, answer.text
    assert answer.json()["draft"] is True and answer.json()["pr"]["id"] == PR_ID
    method, path, body = routes.writes.calls[0]
    assert (method, path) == ("POST", "graphql") and body["variables"] == {"id": "PR_kw1"}
    assert "convertPullRequestToDraft" in body["query"]
    await call(routes, "POST", pr("/ready"), {"head": HEAD, "draft": False})
    assert "markPullRequestReadyForReview" in routes.writes.calls[1][2]["query"]
    # Already as asked: nothing more is asked of GitHub.
    await call(routes, "POST", pr("/ready"), {"head": HEAD, "draft": False})
    assert len(routes.writes.calls) == 2


async def test_graphql_refusing_is_a_host_refusal(routes):
    routes.writes.graphql_error = "Resource not accessible by integration"
    answer = await call(routes, "POST", pr("/ready"), {"head": HEAD, "draft": True})
    assert "not accessible" in assert_error(answer, 409, "host_refused")["detail"]


async def test_close_then_reopen(routes):
    answer = await call(routes, "POST", pr("/state"), {"head": HEAD, "state": "closed"})
    assert answer.status_code == 200, answer.text
    assert routes.writes.calls[0] == ("PATCH", "repos/acme/widgets/pulls/412", {"state": "closed"})
    # The user's own close: the record ends, and it is no news.
    done = json.loads(routes.w.repo.files[DONE_RECORD])
    assert done["seen"]["status"] == "closed" and done["endedByUser"] is True
    assert RECORD not in routes.w.repo.files
    await routes.w.cache.refresh("poll")

    answer = await call(routes, "POST", pr("/state"), {"head": HEAD, "state": "open"})
    assert answer.status_code == 200, answer.text
    assert answer.json()["pr"]["status"] == "open"
    assert json.loads(routes.w.repo.files[RECORD])["seen"]["status"] == "open"
    assert DONE_RECORD not in routes.w.repo.files


async def test_a_merged_pr_is_neither_closed_nor_drafted(routes):
    routes.w.host.pulls[("acme", "widgets", 412)].update(
        state="closed", merged_at="2026-11-26T13:00:00Z"
    )
    for path, body in (("/state", {"state": "closed"}), ("/ready", {"draft": True})):
        answer = await call(routes, "POST", pr(path), {"head": HEAD, **body})
        assert_error(answer, 409, "host_refused")
    assert routes.writes.calls == []


def test_the_feature_comes_with_the_dev_activity_and_the_main_app_mounts_the_routes():
    from lineup_agent.main import app

    dev = next(f for f in hub_features.FEATURES if f.name == "dev")
    assert "dev_pr_actions" in dev.names
    for method, path in (
        ("GET", "/conversation"),
        ("POST", "/comments"),
        ("POST", "/reactions"),
        ("POST", "/ready"),
        ("POST", "/state"),
    ):
        scope = {"type": "http", "method": method, "path": f"{BASE}{pr(path)}"}
        assert any(r.matches(scope)[0].name == "FULL" for r in app.routes), path
