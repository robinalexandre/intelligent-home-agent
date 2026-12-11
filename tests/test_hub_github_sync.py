import asyncio
import base64
import hashlib
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi import FastAPI

from lineup_agent import hub_dev, hub_github_sync, hub_overview
from lineup_agent.github_limits import SEARCH, GitHubLimits
from lineup_agent.hub_cache import HubCache
from lineup_agent.hub_github import HubGitHub, record_name
from lineup_agent.hub_github_sync import (
    ConditionalHost,
    GitHubSync,
    open_github_sync,
    targets_of,
)
from lineup_agent.tools.assistant_notes import FileVersion, NotesRepo, WriteConflict
from tests.test_hub_cache import CRYPT, START, Clock, FakeGitHub, blob_sha
from tests.test_hub_github import (
    ADO_RECORD,
    ENTRY,
    RECORD,
    REVIEW_URL,
    URL,
    FakeHost,
    repo_files,
)

MINE_URL = "https://github.com/acme/widgets/pull/413"
INVOLVED_URL = "https://github.com/acme/tools/pull/5"
DISMISSED_URL = "https://github.com/acme/tools/pull/6"
ENDED_URL = "https://github.com/acme/tools/pull/7"
ISSUE_URL = "https://github.com/acme/widgets/issues/9"
DONE_RECORD = f"pr-watch/done/{record_name(ENDED_URL)}"


def _item(url: str, author: str, title: str = "a PR", **more) -> dict:
    return {
        "html_url": url,
        "title": title,
        "user": {"login": author},
        "assignees": [],
        "updated_at": "2026-11-26T12:00:00Z",
        **more,
    }


def _run(run_id: int, event: str, conclusion: str | None = "failure", **more) -> dict:
    return {
        "id": run_id,
        "html_url": f"https://github.com/acme/widgets/actions/runs/{run_id}",
        "name": "CI",
        "head_branch": "main",
        "status": "completed" if conclusion else "in_progress",
        "conclusion": conclusion,
        "event": event,
        "pull_requests": [],
        "actor": {"login": "ana"},
        "head_commit": {"message": "fix: it\n\nbody"},
        "created_at": "2026-11-26T13:00:00Z",
        "run_started_at": "2026-11-26T13:00:10Z",
        "updated_at": "2026-11-26T13:05:00Z",
        **more,
    }


class FakeConfig(FakeGitHub):
    """The notes repository with the git data API too, as ``NotesRepo.commit`` uses it."""

    def __init__(self, files: dict[str, str]) -> None:
        super().__init__(files)
        self.blobs: dict[str, bytes] = {}
        self.trees: dict[str, list[dict]] = {}
        self.made_commits: dict[str, tuple[str, str, str]] = {}
        self.made: list[str] = []
        # Called right before the branch moves: a computer's push landing in between.
        self.before_move = None

    async def handle(self, request: httpx.Request) -> httpx.Response:
        rest = request.url.path.removeprefix("/repos/me/config").lstrip("/")
        body = json.loads(request.content) if request.content else {}
        if request.method == "GET" and rest == "":
            return httpx.Response(200, json={"default_branch": "main"})
        if request.method == "POST" and rest == "git/blobs":
            data = base64.b64decode(body["content"])
            self.blobs[blob_sha(data)] = data
            return httpx.Response(201, json={"sha": blob_sha(data)})
        if request.method == "POST" and rest == "git/trees":
            sha = f"t{len(self.trees)}"
            self.trees[sha] = body["tree"]
            return httpx.Response(201, json={"sha": sha})
        if request.method == "POST" and rest == "git/commits":
            sha = f"c{len(self.made_commits)}"
            self.made_commits[sha] = (body["parents"][0], body["tree"], body["message"])
            return httpx.Response(201, json={"sha": sha})
        if request.method == "PATCH" and rest == "git/refs/heads/main":
            if self.before_move is not None:
                move, self.before_move = self.before_move, None
                move()
            parent, tree, message = self.made_commits[body["sha"]]
            if parent != self.commit:
                return httpx.Response(422, json={"message": "Update is not a fast forward"})
            for entry in self.trees[tree]:
                if entry["sha"] is None:
                    self.files.pop(entry["path"], None)
                else:
                    self.files[entry["path"]] = self.blobs[entry["sha"]]
            self.commits += 1
            self.made.append(message)
            return httpx.Response(200, json={})
        return await super().handle(request)


class SyncHost(FakeHost):
    """GitHub with its searches, followed issues, events and runs, answering ``304`` to a
    conditional read of an unchanged answer, and its rate limit."""

    def __init__(self) -> None:
        super().__init__()
        self.pulls[("acme", "widgets", 413)] = self._pull("feat: mine", "feat/mine")
        self.pulls[("acme", "tools", 5)] = self._pull("feat: theirs", "feat/theirs")
        # The review request the search lists: the PR itself asks the user too.
        self.pulls[("acme", "gadgets", 77)]["requested_reviewers"] = [{"login": "ana"}]
        self.involved = [
            _item(URL, "ana"),
            _item(MINE_URL, "ana", "feat: mine"),
            _item(INVOLVED_URL, "jane", "feat: theirs"),
            _item(DISMISSED_URL, "jane"),
            _item(ENDED_URL, "jane"),
        ]
        self.requested = [_item(REVIEW_URL, "jane", "feat: dials", pull_request={})]
        self.subscribed: list[dict] = []
        self.issue_search: list[dict] = []
        self.events: list[dict] = []
        self.runs: dict[tuple[str, str], list[dict]] = {}
        self.not_modified = 0
        # The next answers: (status, headers, message), one per request.
        self.limits: list[tuple[int, dict[str, str], str]] = []
        # When each search came in (the wiring's clock), and how many ran at once at most.
        self.clock: Clock = Clock()
        self.searched_at: list[datetime] = []
        self.searching = 0
        self.most_searching = 0
        # The rate limit headers each resource's answers carry: (used, limit).
        self.window: dict[str, tuple[str, str]] = {}

    def got(self) -> list[str]:
        return [p for m, p, _ in self.calls if m == "GET"]

    async def answer(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.strip("/")
        for prefix, (status, message) in self.refuse.items():
            if path.startswith(prefix.rstrip("!")) and prefix.endswith("!"):
                self.calls.append((request.method, path, None))
                return httpx.Response(status, json={"message": message})
        if path == "search/issues":
            self.calls.append(("GET", path, None))
            self.searched_at.append(self.clock())
            self.searching += 1
            await asyncio.sleep(0)
            self.most_searching = max(self.most_searching, self.searching)
            self.searching -= 1
            query = request.url.params["q"]
            if "review-requested:" in query:
                items = self.requested
            elif "is:issue" in query:
                items = self.issue_search
            else:
                items = self.involved
            return httpx.Response(200, json={"total_count": len(items), "items": items})
        if path == "issues":
            self.calls.append(("GET", path, None))
            open_ = request.url.params["state"] == "open"
            found = [i for i in self.subscribed if (i["state"] == "open") == open_]
            return httpx.Response(200, json=found)
        if path == "users/ana/events":
            self.calls.append(("GET", path, None))
            return httpx.Response(200, json=self.events)
        parts = path.split("/")
        if parts[0] == "repos" and parts[3:5] == ["actions", "runs"] and len(parts) == 5:
            self.calls.append(("GET", path, None))
            runs = self.runs.get((parts[1], parts[2]), [])
            return httpx.Response(200, json={"workflow_runs": runs})
        return await super().handle(request)

    async def handle(self, request: httpx.Request) -> httpx.Response:
        if self.limits:
            status, headers, message = self.limits.pop(0)
            self.calls.append((request.method, request.url.path.strip("/"), None))
            return httpx.Response(status, headers=headers, json={"message": message})
        resp = await self.answer(request)
        resource = "search" if request.url.path.startswith("/search/") else "core"
        window: dict[str, str] = {}
        if resource in self.window:
            used, limit = self.window[resource]
            window = {
                "x-ratelimit-resource": resource,
                "x-ratelimit-used": used,
                "x-ratelimit-limit": limit,
            }
        resp.headers.update(window)
        if request.method != "GET" or resp.status_code != 200:
            return resp
        content = resp.read()
        etag = '"' + hashlib.sha1(content, usedforsecurity=False).hexdigest() + '"'
        if request.headers.get("if-none-match") == etag:
            self.not_modified += 1
            return httpx.Response(304, headers={"etag": etag, **window})
        return httpx.Response(200, content=content, headers={"etag": etag, **window})


class Wiring:
    def __init__(self, tmp_path, files: dict[str, str] | None = None) -> None:
        self.repo = FakeConfig(files if files is not None else sync_files())
        self.host = SyncHost()
        self.clock = self.host.clock
        self.http = httpx.AsyncClient(transport=httpx.MockTransport(self.handle))
        self.writer = NotesRepo(self.http, "ghp_test", "me/config", crypt=CRYPT)
        self.cache = HubCache(
            self.writer, tmp_path / "hub" / "cache.json", clock=self.clock, pr_watch=True
        )
        # The searches' spacing moves the fake clock instead of waiting.
        self.limits = GitHubLimits(self.clock, self.nap)
        self.conditional = ConditionalHost(
            self.http, "ghp_test", clock=self.clock, limits=self.limits
        )
        self.github = HubGitHub(
            self.conditional,
            self.cache,
            self.writer,
            tmp_path / "hub" / "github.json",
            True,
            self.clock,
        )
        self.sync = GitHubSync(
            self.github, self.conditional, tmp_path / "hub" / "github-sync.json", 180, self.clock
        )

    async def nap(self, seconds: float) -> None:
        self.clock.now += timedelta(seconds=seconds)

    async def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/repos/me/config" or path.startswith("/repos/me/config/"):
            return await self.repo.handle(request)
        return await self.host.handle(request)

    def record(self, path: str = RECORD) -> dict:
        return json.loads(self.repo.files[path])

    def request(self) -> SimpleNamespace:
        state = SimpleNamespace(
            hub_cache=self.cache,
            hub_github=self.github,
            hub_github_sync=self.sync,
            hub_pr_snapshot=None,
            settings=None,
        )
        return SimpleNamespace(app=SimpleNamespace(state=state))

    def context(self) -> hub_dev.Context:
        return hub_dev.Context(self.clock(), ZoneInfo("Europe/Paris"), [], False)

    def view(self) -> hub_dev.DevView:
        return hub_dev.dev_view_now(self.request(), self.context())


def sync_files() -> dict[str, str]:
    ended = {**ENTRY, "url": ENDED_URL, "ended": "2026-11-25T10:00Z"}
    return {
        **repo_files(),
        "pr-watch/dismissed.txt": f"{DISMISSED_URL}\n",
        DONE_RECORD: json.dumps(ended, indent=1) + "\n",
    }


@pytest.fixture
async def wired(tmp_path):
    wiring = Wiring(tmp_path)
    await wiring.cache.refresh("startup")
    yield wiring
    await wiring.http.aclose()


# --- Discovery -------------------------------------------------------------------------------


async def test_a_poll_tracks_the_users_new_prs_in_one_commit(wired):
    written = await wired.github.refresh("poll")
    mine, theirs = f"pr-watch/{record_name(MINE_URL)}", f"pr-watch/{record_name(INVOLVED_URL)}"
    assert written == sorted([mine, theirs])
    assert wired.repo.made == ["chore(sync): refresh 2 GitHub PRs in pr-watch from assistant"]
    record = wired.record(mine)
    assert record["auto"] == "opened"
    assert record["note"] == "opened by you"
    assert record["seen"]["title"] == "feat: mine"
    assert record["added"] == record["checked"] == "2026-11-26T14:00Z"
    assert wired.record(theirs)["auto"] == "involved"
    # Neither the dismissed PR nor the ended one comes back.
    assert not [p for p in wired.repo.files if record_name(DISMISSED_URL) in p]
    assert list(wired.repo.files).count(DONE_RECORD) == 1
    assert not [p for p in wired.host.got() if p.startswith("repos/acme/tools/pulls/6")]
    # The cache took the commit at once: the next poll knows them.
    assert wired.cache.file(mine) is not None


async def test_an_approved_pr_is_tracked_as_reviewed(wired):
    wired.host.involved = [_item(INVOLVED_URL, "jane")]
    wired.host.reviews[5] = [{"id": 1, "user": {"login": "ana"}, "state": "APPROVED", "body": ""}]
    await wired.github.refresh("poll")
    record = wired.record(f"pr-watch/{record_name(INVOLVED_URL)}")
    assert (record["auto"], record["note"], record["reviewed"]) == (
        "approved",
        "approved by you",
        True,
    )


async def test_auto_track_and_open_prs_turned_off_add_nothing(tmp_path):
    files = {**sync_files(), "pr-watch/config.json": json.dumps({"autoTrack": ["assigned"]})}
    wiring = Wiring(tmp_path, files)
    await wiring.cache.refresh("startup")
    assert await wiring.github.refresh("poll") == []
    assert wiring.repo.made == []
    await wiring.http.aclose()


async def test_review_requests_issues_and_runs_come_from_the_server(tmp_path):
    issues = {
        "checked": "2027-01-01T00:00Z",
        "issues": [],
        "seen": {
            ISSUE_URL: {
                "state": "open",
                "reason": "",
                "labels": [],
                "comments": 2,
                "at": "2026-11-26T10:00:00Z",
            }
        },
        "unread": {},
        "dismissed": [],
    }
    # A computer's lists, newer than the server's look: the server's are shown all the same.
    reviews = {"checked": "2027-01-01T00:00Z", "reviews": [], "announced": []}
    files = {
        **sync_files(),
        "pr-watch/issues.json": json.dumps(issues),
        "pr-watch/reviews.json": json.dumps(reviews),
    }
    wired = Wiring(tmp_path, files)
    await wired.cache.refresh("startup")
    wired.host.subscribed = [
        {
            **_item(ISSUE_URL, "jane", "bug: it breaks"),
            "state": "open",
            "state_reason": None,
            "labels": [{"name": "bug"}],
            "comments": 3,
            "updated_at": "2026-11-26T13:30:00Z",
            "closed_at": None,
        }
    ]
    wired.host.issue_comments[9] = [
        {
            "id": 1,
            "user": {"login": "jane"},
            "body": "still broken",
            "created_at": "2026-11-26T13:30:00Z",
        },
        {"id": 2, "user": {"login": "ana"}, "body": "mine", "created_at": "2026-11-26T13:31:00Z"},
    ]
    wired.host.runs[("acme", "widgets")] = [
        _run(900, "push"),
        _run(901, "workflow_dispatch", None),
        _run(902, "push", pull_requests=[{"number": 412}]),
        _run(903, "pull_request"),
    ]
    await wired.github.refresh("poll")
    view = wired.view()
    assert [r["url"] for r in view.reviews] == [REVIEW_URL]
    assert view.reviews[0]["title"] == "feat: dials"
    github = [b for b in view.builds if b["host"] == "github"]
    assert [b["number"] for b in github] == ["901", "900"]
    assert github[0]["status"] == "running"
    assert github[1]["status"] == "failed" and github[1]["commit"] == "fix: it"
    # The Azure DevOps run still comes from a computer's builds.json, never from the server.
    assert [b["number"] for b in view.builds if b["host"] == "ado"] == ["55"]
    assert [i["url"] for i in view.issues] == [ISSUE_URL]
    assert [c["text"] for c in view.issues[0]["changes"]] == [
        "labeled bug",
        "new comment by jane: still broken",
    ]
    assert view.sources["github"]["refreshed_by"] == "assistant"
    assert view.sources["github"]["errors"] == []
    # Kept across a restart.
    saved = json.loads(wired.sync._file.read_text())
    assert saved["section"]["by"] == "assistant"
    again = GitHubSync(wired.github, wired.conditional, wired.sync._file)
    again.load()
    assert again.section["reviews"] == wired.sync.section["reviews"]
    await wired.http.aclose()


async def test_a_dismissed_issue_is_not_listed(tmp_path):
    files = {**sync_files(), "pr-watch/issues.json": json.dumps({"dismissed": [ISSUE_URL]})}
    wired = Wiring(tmp_path, files)
    await wired.cache.refresh("startup")
    wired.host.issue_search = [
        {**_item(ISSUE_URL, "jane"), "state": "open", "labels": [], "comments": 0}
    ]
    await wired.github.refresh("poll")
    assert wired.sync.section["issues"] == []
    await wired.http.aclose()


async def test_a_repo_that_does_not_answer_keeps_its_runs_marked_stale(wired):
    wired.host.runs[("acme", "widgets")] = [_run(900, "push")]
    await wired.github.refresh("poll")
    wired.clock.now += timedelta(minutes=3)
    wired.host.refuse["repos/acme/widgets/actions/runs!"] = (500, "boom")
    await wired.github.refresh("poll")
    rows = wired.sync.section["builds"]
    assert [(r["number"], r.get("stale")) for r in rows] == [("900", True)]
    assert any("pipeline runs of acme/widgets" in e for e in wired.github.freshness()["errors"])


async def test_a_renamed_repos_runs_are_listed_once(wired):
    # A pushed event still names the repo as it was: GitHub answers both names alike.
    wired.host.events = [
        {"type": "PushEvent", "repo": {"name": name}, "created_at": wired.clock().isoformat()}
        for name in ("acme/old-widgets", "Acme/Widgets", "acme/widgets")
    ]

    def github_shows(*runs: dict) -> None:
        wired.host.runs[("acme", "widgets")] = list(runs)
        wired.host.runs[("acme", "old-widgets")] = list(runs)

    github_shows(_run(2, "push", None, head_branch="ci/x"), _run(1, "push", "success"))
    await wired.github.refresh("poll")
    assert [(b["number"], b["repo"]) for b in wired.sync.section["builds"]] == [
        ("2", "widgets"),
        ("1", "widgets"),
    ]
    overview = hub_overview.dev_sections(wired.view(), wired.context())
    assert len(overview["running"]) == len(overview["news"]) == 1
    asked = [p for p in wired.host.got() if p.lower() == "repos/acme/widgets/actions/runs"]
    assert len(asked) == 1
    # The new name's webhook speaks, so the poll reads the old name alone: what it finds
    # replaces the rows kept, the run that ended included.
    await kicked(wired, "workflow_run", _delivery("workflow_run", workflow_run={}))
    github_shows(_run(2, "push", "success", head_branch="ci/x"), _run(1, "push", "success"))
    for _ in range(3):
        wired.clock.now += timedelta(minutes=3)
        await wired.github.refresh("poll")
    assert [(b["number"], b["status"]) for b in wired.sync.section["builds"]] == [
        ("2", "succeeded"),
        ("1", "succeeded"),
    ]


async def test_runs_saved_twice_before_are_shown_once(wired):
    await wired.github.refresh("poll")
    row = hub_github_sync._run_row(_run(1, "push", None), "widgets")
    renamed = {**row, "repo": "old", "url": row["url"].replace("acme/widgets", "Acme/old")}
    wired.sync.section["builds"] = [row, row, renamed]
    shown = [b for b in wired.view().builds if b["host"] == "github"]
    assert [(b["repo"], b["number"]) for b in shown] == [("widgets", "1")]


async def test_a_review_approved_from_the_app_leaves_the_list_at_once(wired):
    await wired.github.refresh("poll")
    assert [r["url"] for r in wired.sync.section["reviews"]] == [REVIEW_URL]
    wired.github.on_approved(REVIEW_URL)
    assert wired.sync.section["reviews"] == []


async def test_a_review_request_leaves_once_its_pr_no_longer_asks_even_while_search_waits(wired):
    await wired.github.refresh("poll")
    assert [r["url"] for r in wired.sync.section["reviews"]] == [REVIEW_URL]
    # The user reviewed it on GitHub, which takes them out of the requested reviewers; the
    # search, refused meanwhile, still lists it.
    wired.host.pulls[("acme", "gadgets", 77)]["requested_reviewers"] = []
    wired.host.refuse["search/issues!"] = (403, "API rate limit exceeded")
    wired.clock.now += timedelta(minutes=3)
    await wired.github.refresh("poll")
    assert wired.sync.section["reviews"] == []
    assert REVIEW_URL not in [r["url"] for r in wired.view().reviews]


@pytest.mark.parametrize(
    "change",
    [
        {"state": "closed"},
        {"draft": True},
        {"requested_reviewers": [], "requested_teams": []},
    ],
)
async def test_a_review_request_goes_with_its_pr_closed_drafted_or_taken_back(wired, change):
    await wired.github.refresh("poll")
    wired.host.pulls[("acme", "gadgets", 77)].update(change)
    wired.clock.now += timedelta(minutes=3)
    await wired.github.refresh("poll")
    assert wired.sync.section["reviews"] == []


async def test_a_team_asked_keeps_the_row_the_search_found(wired):
    wired.host.pulls[("acme", "gadgets", 77)].update(
        requested_reviewers=[], requested_teams=[{"slug": "core"}]
    )
    await wired.github.refresh("poll")
    assert [r["url"] for r in wired.sync.section["reviews"]] == [REVIEW_URL]


async def test_a_tracked_pr_asking_the_users_review_has_its_row_from_the_pr_itself(wired):
    wired.host.requested = []
    wired.host.pulls[("acme", "widgets", 412)]["requested_reviewers"] = [{"login": "Ana"}]
    wired.host.pulls[("acme", "widgets", 412)]["user"] = {"login": "jane"}
    await wired.github.refresh("poll")
    rows = wired.sync.section["reviews"]
    assert [(r["url"], r["author"], r["title"]) for r in rows] == [
        (URL, "jane", "fix(deps): bump foo")
    ]
    assert next(p for p in wired.view().prs if p["url"] == URL)["review_requested"]
    wired.host.pulls[("acme", "widgets", 412)]["requested_reviewers"] = []
    wired.clock.now += timedelta(minutes=3)
    await wired.github.refresh("poll")
    assert wired.sync.section["reviews"] == []
    assert not next(p for p in wired.view().prs if p["url"] == URL)["review_requested"]


async def _theirs_under_review(tmp_path) -> Wiring:
    """PR 412 is someone else's, followed because the user is in it, and its review is
    asked of the user; the search lists no review request (it is refused later on)."""
    files = {
        **sync_files(),
        RECORD: json.dumps({**ENTRY, "note": "involves you", "auto": "involved"}),
    }
    wiring = Wiring(tmp_path, files)
    pull = wiring.host.pulls[("acme", "widgets", 412)]
    pull.update(user={"login": "jane"}, requested_reviewers=[{"login": "ana"}])
    wiring.host.requested = []
    await wiring.cache.refresh("startup")
    return wiring


def _review_rows(wiring: Wiring) -> list[tuple[str, str]]:
    """What "À traiter" shows of PR 412: (kind, reason) of its rows."""
    ctx = hub_dev.Context(wiring.clock(), ZoneInfo("Europe/Paris"), [], False)
    sections = hub_overview.dev_sections(wiring.view(), ctx)
    return [(i["kind"], i["reason"]) for i in sections["attention"] if i["ref"] == "widgets #412"]


async def _reviewed_then_answered(wiring: Wiring) -> None:
    """The user reviews (GitHub takes them out of the requested reviewers), then the author
    answers their comment."""
    await wiring.github.refresh("poll")
    assert _review_rows(wiring) == [("pr", "review_requested")]
    wiring.host.pulls[("acme", "widgets", 412)]["requested_reviewers"] = []
    wiring.host.reviews[412] = [
        {"id": 20, "user": {"login": "ana"}, "state": "COMMENTED", "body": ""}
    ]
    wiring.host.review_comments[412] = [
        {"id": 21, "user": {"login": "ana"}, "body": "Rename it?", "path": "a.py"}
    ]
    wiring.clock.now += timedelta(minutes=3)
    await wiring.github.refresh("poll")
    assert wiring.sync.section["reviews"] == [] and _review_rows(wiring) == []
    wiring.host.review_comments[412].append(
        {"id": 22, "user": {"login": "jane"}, "body": "Fixed in 1a2b3c4.", "path": "a.py"}
    )
    wiring.clock.now += timedelta(minutes=3)
    await wiring.github.refresh("poll")
    assert wiring.record()["unread"] == ["new comment by jane on a.py: Fixed in 1a2b3c4."]
    assert _review_rows(wiring) == []


async def test_a_review_asked_again_comes_back_at_the_next_poll(tmp_path):
    wiring = await _theirs_under_review(tmp_path)
    await _reviewed_then_answered(wiring)
    # "Re-request review": the user is asked again; their first review stays on the PR,
    # and the search is refused meanwhile.
    wiring.host.pulls[("acme", "widgets", 412)]["requested_reviewers"] = [{"login": "ana"}]
    wiring.host.refuse["search/issues!"] = (403, "API rate limit exceeded")
    wiring.clock.now += timedelta(minutes=3)
    await wiring.github.refresh("poll")
    assert [r["url"] for r in wiring.sync.section["reviews"]] == [URL]
    assert _review_rows(wiring) == [("pr", "review_requested")]
    await wiring.http.aclose()


async def test_a_review_asked_again_comes_back_with_its_webhook_at_once(tmp_path):
    wiring = await _theirs_under_review(tmp_path)
    await _reviewed_then_answered(wiring)
    wiring.host.pulls[("acme", "widgets", 412)]["requested_reviewers"] = [{"login": "ana"}]
    wiring.host.refuse["search/issues!"] = (403, "API rate limit exceeded")
    wiring.clock.now += timedelta(seconds=30)
    payload = _pr_payload(URL, "jane", requested_reviewers=[{"login": "ana"}])
    await kicked(
        wiring,
        "pull_request",
        _delivery("pull_request", action="review_requested", pull_request=payload),
    )
    assert [r["url"] for r in wiring.sync.section["reviews"]] == [URL]
    assert _review_rows(wiring) == [("pr", "review_requested")]
    await wiring.http.aclose()


async def test_the_users_own_reply_on_github_reads_what_came_before_it(wired):
    await wired.github.refresh("poll")
    wired.clock.now += timedelta(minutes=3)
    wired.host.issue_comments[412].append({"id": 2, "user": {"login": "jane"}, "body": "Fixed"})
    await wired.github.refresh("poll")
    assert wired.record()["unread"] == ["new comment by jane: Fixed"]
    assert wired.record()["newsAt"] == "2026-11-26T14:03Z"
    wired.clock.now += timedelta(minutes=3)
    wired.host.issue_comments[412].append({"id": 3, "user": {"login": "ana"}, "body": "Thanks"})
    await wired.github.refresh("poll")
    assert wired.record()["unread"] == []
    assert wired.record()["newsAt"] == "2026-11-26T14:03Z"


async def test_the_users_own_vote_is_no_news(wired):
    await wired.github.refresh("poll")
    wired.clock.now += timedelta(minutes=3)
    wired.host.reviews[412] = [
        {"id": 7, "user": {"login": "ana"}, "state": "APPROVED", "body": ""},
        {"id": 8, "user": {"login": "jane"}, "state": "APPROVED", "body": ""},
    ]
    await wired.github.refresh("poll")
    assert wired.record()["unread"] == ["jane voted approved"]


@pytest.mark.parametrize(
    ("ended", "closer", "own"),
    [
        ({"merged_at": "2026-11-26T14:01:00Z", "merged_by": {"login": "ana"}}, None, True),
        ({"merged_at": "2026-11-26T14:01:00Z", "merged_by": {"login": "jane"}}, None, False),
        ({}, "ana", True),
        ({}, "jane", False),
    ],
)
async def test_a_pr_the_user_merged_or_closed_on_github_ends_as_their_own(
    wired, ended, closer, own
):
    await wired.github.refresh("poll")
    wired.clock.now += timedelta(minutes=3)
    wired.host.pulls[("acme", "widgets", 412)].update(state="closed", **ended)
    if closer:
        wired.host.closed_by[412] = closer
    await wired.github.refresh("poll")
    done = wired.record(f"pr-watch/done/{record_name(URL)}")
    assert done.get("endedByUser", False) is own


# --- The records ---------------------------------------------------------------------------


async def test_a_poll_with_no_news_writes_nothing_and_asks_conditionally(wired):
    await wired.github.refresh("poll")
    made, puts = list(wired.repo.made), wired.repo.count(f"PUT {RECORD}")
    before, unchanged = len(wired.host.got()), wired.host.not_modified
    wired.clock.now += timedelta(minutes=3)
    assert await wired.github.refresh("poll") == []
    assert wired.repo.made == made
    assert wired.repo.count(f"PUT {RECORD}") == puts
    # Every read of the second poll was answered 304, which the rate limit does not count.
    asked = len(wired.host.got()) - before
    assert asked > 0 and wired.host.not_modified - unchanged == asked


async def test_every_poll_brings_each_record_up_to_date_in_one_commit(wired):
    await wired.github.refresh("poll")
    wired.clock.now += timedelta(minutes=3)
    wired.host.reviews[412] = [
        {"id": 7, "user": {"login": "jane"}, "state": "APPROVED", "body": ""}
    ]
    wired.host.pulls[("acme", "widgets", 413)].update(
        state="closed", merged_at="2026-11-26T14:01:00Z"
    )
    commits = len(wired.repo.made)
    written = await wired.github.refresh("poll")
    mine = record_name(MINE_URL)
    assert written == sorted([RECORD, f"pr-watch/done/{mine}"])
    assert len(wired.repo.made) == commits + 1
    assert wired.record()["unread"] == ["jane voted approved"]
    assert wired.record()["checked"] == "2026-11-26T14:03Z"
    assert f"pr-watch/{mine}" not in wired.repo.files
    assert wired.record(f"pr-watch/done/{mine}")["seen"]["status"] == "merged"
    # Shown with the server's look, whatever the computers' snapshot says.
    pr = next(p for p in wired.view().prs if p["url"] == URL)
    assert pr["waiting_code"] == "merge"
    assert pr["checked"] == "2026-11-26T14:03:00Z"


async def test_azure_devops_records_stay_the_computers(wired):
    ado = wired.repo.files[ADO_RECORD]
    await wired.github.refresh("poll")
    assert wired.repo.files[ADO_RECORD] == ado
    assert not [p for _, p, _ in wired.host.calls if "contoso" in p or "azure" in p]
    assert "ado" not in (wired.sync.section or {}).get("prs", {})
    # The Azure DevOps run is a computer's builds.json row, shown as before.
    assert any(b["host"] == "ado" for b in wired.view().builds)


async def test_a_record_a_computer_rewrote_meanwhile_is_read_again(wired):
    await wired.github.refresh("poll")
    wired.clock.now += timedelta(minutes=3)
    wired.host.reviews[412] = [
        {"id": 7, "user": {"login": "jane"}, "state": "APPROVED", "body": ""}
    ]

    def computer_push() -> None:
        wired.repo.set(RECORD, json.dumps({**wired.record(), "unread": ["from the mac"]}))

    wired.repo.before_move = computer_push
    await wired.github.refresh("poll")
    # The commit made over the old version was refused, and made again over the mac's.
    assert wired.record()["unread"] == ["from the mac", "jane voted approved"]
    assert len(wired.repo.made) == 2


async def test_an_ended_record_already_in_done_is_replaced_only_as_it_was_read(wired):
    await wired.github.refresh("poll")
    wired.clock.now += timedelta(minutes=3)
    mine = record_name(MINE_URL)
    done = f"pr-watch/done/{mine}"
    wired.repo.set(done, json.dumps({**wired.record(f"pr-watch/{mine}"), "note": "old"}))
    wired.host.pulls[("acme", "widgets", 413)].update(
        state="closed", merged_at="2026-11-26T14:01:00Z"
    )

    def computer_push() -> None:
        wired.repo.set(done, json.dumps({**json.loads(wired.repo.files[done]), "note": "mac"}))

    wired.repo.before_move = computer_push
    commits = len(wired.repo.made)
    assert await wired.github.refresh("poll") == [done]
    # The commit over the done/ file read first was refused; the second, over the mac's, made.
    assert len(wired.repo.made) == commits + 1
    assert wired.record(done)["seen"]["status"] == "merged"
    assert f"pr-watch/{mine}" not in wired.repo.files


async def test_a_done_file_that_keeps_moving_is_never_overwritten(wired):
    await wired.github.refresh("poll")
    wired.clock.now += timedelta(minutes=3)
    mine = record_name(MINE_URL)
    done = f"pr-watch/done/{mine}"
    wired.host.pulls[("acme", "widgets", 413)].update(
        state="closed", merged_at="2026-11-26T14:01:00Z"
    )
    original = wired.writer.commit
    pushes: list[str] = []

    async def computer_wins(changes, why, **kwargs):
        # A computer writes the ended PR each time, between the read and the commit.
        pushes.append(f'{{"note": "mac {len(pushes)}"}}')
        wired.repo.set(done, pushes[-1])
        return await original(changes, why, **kwargs)

    wired.writer.commit = computer_wins
    commits = len(wired.repo.made)
    assert await wired.github.refresh("poll") == []
    assert len(wired.repo.made) == commits
    assert wired.repo.files[done] == pushes[-1].encode()
    assert "The notes repository kept moving" in " ".join(wired.github.freshness()["errors"])


async def test_a_conditional_commit_refuses_a_file_that_moved(wired):
    version = FileVersion("0" * 40, "{}", False)
    with pytest.raises(WriteConflict):
        await wired.writer.commit(
            {RECORD: "{}\n"}, "test", over={RECORD: version}, check_secrets=False
        )
    with pytest.raises(WriteConflict):
        await wired.writer.commit({RECORD: "{}\n"}, "test", over={RECORD: None})
    assert wired.repo.made == []


# --- Rate limits and the single flight -----------------------------------------------------


async def test_an_exhausted_rate_limit_is_waited_out(wired):
    reset = int((START + timedelta(minutes=10)).timestamp())
    headers = {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(reset)}
    wired.host.limits = [(403, headers, "API rate limit exceeded")]
    assert await wired.github.refresh("poll") == []
    assert wired.conditional.blocked() == START + timedelta(minutes=10)
    errors = wired.github.freshness()["errors"]
    assert errors[0] == "GitHub's rate limit is reached: asked again after 2026-11-26T14:10Z."
    asked = len(wired.host.calls)
    wired.clock.now += timedelta(minutes=3)
    await wired.github.refresh("poll")
    assert len(wired.host.calls) == asked
    assert wired.sync.pause() == pytest.approx(7 * 60 + 1)
    wired.clock.now += timedelta(minutes=8)
    await wired.github.refresh("poll")
    assert len(wired.host.calls) > asked
    assert wired.github.freshness()["errors"] == []


async def test_retry_after_is_followed(wired):
    wired.host.limits = [(429, {"retry-after": "90"}, "slow down")]
    await wired.github.refresh("poll")
    assert wired.conditional.blocked() == START + timedelta(seconds=90)


async def test_a_secondary_limit_without_a_time_waits_a_minute(wired):
    wired.host.limits = [(403, {}, "You have exceeded a secondary rate limit")]
    await wired.github.refresh("poll")
    assert wired.conditional.blocked() == START + timedelta(seconds=60)


async def test_a_search_limit_leaves_the_records_refreshed(wired):
    """The limit GitHub trips first is the search API's secondary one: a 403 naming it, no
    Retry-After. The tracked PRs are still read (their 304s are free) and written."""
    wired.host.refuse["search/issues!"] = (403, "You have exceeded a secondary rate limit")
    await wired.github.refresh("poll")
    assert "repos/acme/widgets/pulls/412" in wired.host.got()
    assert wired.host.got().count("search/issues") == 1
    assert wired.conditional.blocked() is None
    assert wired.conditional.blocked(SEARCH) == START + timedelta(seconds=60)
    errors = wired.github.freshness()["errors"]
    assert errors[0] == (
        "GitHub's search rate limit is reached: asked again after 2026-11-26T14:01Z."
    )
    assert wired.github.freshness()["refreshed_at"] is not None
    # The pipeline runs, read from core, came through.
    assert any(p.startswith("users/ana/events") for p in wired.host.got())
    # The poll's pause does not stretch for the search limit.
    assert wired.sync.pause() == 180


async def test_a_search_limit_met_again_doubles_its_wait(wired):
    wired.host.refuse["search/issues!"] = (403, "You have exceeded a secondary rate limit")
    await wired.github.refresh("poll")
    first = wired.conditional.blocked(SEARCH)
    assert first == START + timedelta(seconds=60)
    wired.clock.now = first + timedelta(seconds=1)
    await wired.github.refresh("poll")
    assert wired.conditional.blocked(SEARCH) == wired.clock.now + timedelta(seconds=120)
    searches = wired.host.got().count("search/issues")
    wired.clock.now += timedelta(seconds=30)
    await wired.github.refresh("poll")
    # Still blocked: no search went out, the records were read all the same.
    assert wired.host.got().count("search/issues") == searches
    assert wired.host.got().count("repos/acme/widgets/pulls/412") == 3
    # Once a search goes through again, the next refusal waits a minute, not four.
    del wired.host.refuse["search/issues!"]
    wired.clock.now += timedelta(minutes=3)
    await wired.github.refresh("poll")
    assert wired.conditional.blocked(SEARCH) is None
    wired.host.refuse["search/issues!"] = (403, "You have exceeded a secondary rate limit")
    wired.clock.now += timedelta(minutes=3)
    await wired.github.refresh("poll")
    assert wired.conditional.blocked(SEARCH) == wired.clock.now + timedelta(seconds=60)


async def test_searches_go_one_at_a_time_two_seconds_apart(wired):
    await wired.github.refresh("poll")
    assert wired.host.most_searching == 1
    moments = wired.host.searched_at
    # The first run finds each list: new PRs, review requests, and the issues in one search.
    assert len(moments) == 3
    gaps = [(b - a).total_seconds() for a, b in zip(moments, moments[1:], strict=False)]
    assert all(gap >= 2 for gap in gaps)


async def test_after_the_first_run_each_run_searches_one_list_the_stalest(wired):
    queries: list[str] = []
    answer = wired.host.answer

    async def noting(request):
        if request.url.path == "/search/issues":
            query = request.url.params["q"]
            queries.append(
                "reviews"
                if "review-requested" in query
                else "issues"
                if "is:issue" in query
                else "prs"
            )
        return await answer(request)

    wired.host.answer = noting
    await wired.github.refresh("poll")
    assert sorted(queries) == ["issues", "prs", "reviews"]
    for _ in range(4):
        wired.clock.now += timedelta(minutes=3)
        await wired.github.refresh("poll")
    assert queries[3:] == ["prs", "reviews", "issues", "prs"]
    # A restart goes on from where it was.
    again = GitHubSync(wired.github, wired.conditional, wired.sync._file)
    again.load()
    assert again._searched == wired.sync._searched


async def test_a_list_refused_by_the_search_limit_is_the_next_one_asked(wired):
    await wired.github.refresh("poll")
    wired.clock.now += timedelta(minutes=3)
    wired.host.refuse["search/issues!"] = (403, "API rate limit exceeded")
    await wired.github.refresh("poll")
    assert wired.sync._wanted == ["prs"]
    del wired.host.refuse["search/issues!"]
    wired.clock.now += timedelta(minutes=3)
    before = len(wired.host.searched_at)
    await wired.github.refresh("poll")
    assert len(wired.host.searched_at) == before + 1 and wired.sync._wanted == []


async def test_the_poll_logs_its_requests_and_the_windows(wired, caplog):
    wired.host.window = {"core": ("148", "5000"), "search": ("8", "30")}
    with caplog.at_level("INFO", logger="lineup_agent.hub_github_sync"):
        await wired.github.refresh("poll")
    line = next(r.message for r in caplog.records if "requests" in r.message)
    assert line.startswith("the hub's GitHub poll: ")
    assert line.endswith("windows: core 148/5000, search 8/30")


async def test_a_pull_to_refresh_joins_the_running_poll(wired):
    wired.host.gate = asyncio.Event()
    poll = asyncio.create_task(wired.github.refresh("poll"))
    await asyncio.sleep(0.05)
    manual = asyncio.create_task(wired.github.refresh("manual"))
    await asyncio.sleep(0.05)
    wired.host.gate.set()
    first, second = await asyncio.gather(poll, manual)
    assert first == second
    assert wired.host.got().count("repos/acme/widgets/pulls/412") == 1
    assert len(wired.repo.made) == 1


async def test_the_poll_loop_waits_for_the_cache_then_polls(tmp_path):
    wiring = Wiring(tmp_path)
    naps: list[float] = []

    async def nap(seconds: float) -> None:
        naps.append(seconds)
        if not wiring.cache.ready:
            await wiring.cache.refresh("startup")
        elif len(naps) >= 3:
            raise asyncio.CancelledError

    wiring.sync._sleep = nap
    with pytest.raises(asyncio.CancelledError):
        await wiring.sync.run_forever()
    assert naps == [hub_github_sync.READY_WAIT, 180, 180]
    assert wiring.repo.made
    await wiring.http.aclose()


async def test_a_poll_before_the_config_repo_was_read_asks_nothing(tmp_path):
    wiring = Wiring(tmp_path)
    assert await wiring.sync.run("poll") == []
    assert wiring.host.calls == []
    assert wiring.github.freshness()["refreshed_at"] is None
    await wiring.http.aclose()


def test_the_sync_is_off_with_no_interval_or_no_token(tmp_path):
    app = FastAPI()
    github = SimpleNamespace()
    http = httpx.AsyncClient()
    assert open_github_sync(app, http, "ghp_test", github, str(tmp_path), 0) is None
    assert app.state.hub_github_sync is None
    assert open_github_sync(app, http, None, github, str(tmp_path), 180) is None
    assert open_github_sync(app, http, "ghp_test", None, str(tmp_path), 180) is None


async def test_without_the_sync_the_view_keeps_the_computers_lists(wired):
    request = wired.request()
    request.app.state.hub_github_sync = None
    ctx = hub_dev.Context(datetime(2026, 11, 26, 14, tzinfo=UTC), ZoneInfo("UTC"), [], False)
    view = hub_dev.dev_view_now(request, ctx)
    assert [r["url"] for r in view.reviews][0] == REVIEW_URL
    assert view.watch.owned == frozenset()


# --- Webhooks ------------------------------------------------------------------------------------


def _delivery(event: str, repo: str = "acme/widgets", sender: str = "jane", **more) -> dict:
    return {"repository": {"full_name": repo}, "sender": {"login": sender}, **more}


def _pr_payload(url: str, author: str, **more) -> dict:
    return {
        "html_url": url,
        "title": "feat: mine",
        "user": {"login": author},
        "assignees": [],
        "requested_reviewers": [],
        "updated_at": "2026-11-26T14:00:00Z",
        **more,
    }


def test_a_delivery_names_what_to_read():
    opened = targets_of(
        "pull_request",
        _delivery("pull_request", action="opened", pull_request=_pr_payload(MINE_URL, "ana")),
        "ana",
    )
    assert opened.prs == {MINE_URL.lower()} and opened.repos == {"acme/widgets"}
    assert opened.candidates[MINE_URL]["user"] == {"login": "ana"}
    assert not opened.reviews and not opened.issues and not opened.builds
    asked = targets_of(
        "pull_request",
        _delivery(
            "pull_request",
            action="review_requested",
            pull_request=_pr_payload(URL, "jane", requested_reviewers=[{"login": "Ana"}]),
        ),
        "ana",
    )
    assert asked.reviews and asked.candidates[URL]["involved"]
    checks = targets_of(
        "check_run",
        _delivery("check_run", check_run={"pull_requests": [{"number": 412}, {"number": "x"}]}),
        "ana",
    )
    assert checks.prs == {URL.lower()}
    run = targets_of(
        "workflow_run", _delivery("workflow_run", workflow_run={"pull_requests": []}), "ana"
    )
    assert run.builds == {"acme/widgets"} and run.prs == set()
    comment = targets_of(
        "issue_comment",
        _delivery(
            "issue_comment",
            sender="ana",
            issue={**_pr_payload(INVOLVED_URL, "jane"), "pull_request": {}},
        ),
        "ana",
    )
    assert comment.prs == {INVOLVED_URL.lower()} and comment.candidates[INVOLVED_URL]["involved"]
    assert targets_of("issues", _delivery("issues"), "ana").issues
    assert targets_of("status", _delivery("status"), "ana").prs == {"acme/widgets/*"}
    assert targets_of("pull_request", {"repository": {"full_name": "nope"}}, "ana") is None
    assert targets_of("deployment", _delivery("deployment"), "ana") is None


async def kicked(wiring: Wiring, event: str, payload: dict) -> None:
    wiring.sync._kick_delay = 0
    assert wiring.sync.kick(event, payload)
    await wiring.sync._drain


async def test_a_delivery_reads_the_named_pr_alone(wired):
    await wired.github.refresh("poll")
    before = len(wired.host.got())
    wired.host.pulls[("acme", "widgets", 412)]["title"] = "fix(deps): bump foo to 2"
    wired.clock.now += timedelta(seconds=30)
    await kicked(
        wired,
        "pull_request",
        _delivery("pull_request", action="edited", pull_request=_pr_payload(URL, "jane")),
    )
    asked = wired.host.got()[before:]
    assert "repos/acme/widgets/pulls/412" in asked
    assert not [p for p in asked if p.startswith(("search/", "users/", "repos/acme/tools"))]
    assert wired.record()["seen"]["title"] == "fix(deps): bump foo to 2"
    # The other PRs stay in the section as the poll left them.
    assert set(wired.sync.section["prs"]) >= {URL, MINE_URL, INVOLVED_URL}
    assert wired.github.freshness()["errors"] == []


async def test_a_pr_the_user_opens_arrives_by_webhook_without_a_search(wired):
    wired.host.involved = []
    await wired.github.refresh("poll")
    before = len(wired.host.got())
    await kicked(
        wired,
        "pull_request",
        _delivery("pull_request", action="opened", pull_request=_pr_payload(MINE_URL, "ana")),
    )
    mine = f"pr-watch/{record_name(MINE_URL)}"
    assert wired.record(mine)["auto"] == "opened"
    assert not [p for p in wired.host.got()[before:] if p.startswith("search/")]
    # A PR of someone else's that nothing shows the user in is left to the search.
    other = _pr_payload("https://github.com/acme/widgets/pull/414", "jane")
    wired.host.pulls[("acme", "widgets", 414)] = wired.host._pull("feat: theirs", "x")
    await kicked(
        wired, "pull_request", _delivery("pull_request", action="opened", pull_request=other)
    )
    assert not [p for p in wired.repo.files if "414" in p]
    assert "repos/acme/widgets/pulls/414" not in wired.host.got()


async def test_a_repo_whose_webhook_speaks_is_read_at_the_resync_only(wired, tmp_path):
    await wired.github.refresh("poll")
    await kicked(
        wired, "check_run", _delivery("check_run", check_run={"pull_requests": [{"number": 412}]})
    )
    reads = wired.host.got().count("repos/acme/widgets/pulls/412")
    wired.clock.now += timedelta(minutes=3)
    await wired.github.refresh("poll")
    # Not read by the poll: its webhook spoke and it was read less than 30 minutes ago.
    assert wired.host.got().count("repos/acme/widgets/pulls/412") == reads
    # The lists still come from a search: one, the list found longest ago.
    assert wired.host.got().count("search/issues") == 4
    wired.clock.now += timedelta(minutes=28)
    await wired.github.refresh("poll")
    assert wired.host.got().count("repos/acme/widgets/pulls/412") == reads + 1
    # A pull to refresh reads everything.
    wired.clock.now += timedelta(minutes=1)
    await wired.github.refresh("manual")
    assert wired.host.got().count("repos/acme/widgets/pulls/412") == reads + 2
    # A restart reads everything once, then trusts the webhook again.
    again = Wiring(tmp_path)
    again.host.pulls = wired.host.pulls
    again.clock.now = wired.clock.now + timedelta(minutes=3)
    await again.cache.refresh("startup")
    again.sync.load()
    assert again.sync.trusts("acme/widgets", again.clock.now)
    await again.github.refresh("poll")
    assert again.host.got().count("repos/acme/widgets/pulls/412") == 1
    again.clock.now += timedelta(minutes=3)
    await again.github.refresh("poll")
    assert again.host.got().count("repos/acme/widgets/pulls/412") == 1
    # A webhook silent for a day no longer counts: the poll reads the repo as before.
    again.clock.now += timedelta(hours=25)
    await again.github.refresh("poll")
    assert again.host.got().count("repos/acme/widgets/pulls/412") == 2
    await again.http.aclose()


async def test_a_workflow_run_delivery_reads_that_repos_runs_alone(wired):
    wired.host.runs[("acme", "widgets")] = [_run(1, "push")]
    await wired.github.refresh("poll")
    before = len(wired.host.got())
    wired.host.runs[("acme", "widgets")] = [_run(2, "workflow_dispatch", None), _run(1, "push")]
    wired.clock.now += timedelta(seconds=20)
    await kicked(wired, "workflow_run", _delivery("workflow_run", workflow_run={}))
    asked = wired.host.got()[before:]
    assert asked == ["repos/acme/widgets/actions/runs"]
    assert [b["number"] for b in wired.sync.section["builds"]] == ["2", "1"]
    # The next poll leaves that repo's runs alone and keeps them listed.
    wired.clock.now += timedelta(minutes=3)
    await wired.github.refresh("poll")
    assert wired.host.got().count("repos/acme/widgets/actions/runs") == 2
    assert [b["number"] for b in wired.sync.section["builds"]] == ["2", "1"]


async def test_a_run_that_fails_keeps_the_targets_for_the_next_poll(wired, caplog):
    await wired.github.refresh("poll")
    wired.host.down = True
    with caplog.at_level("ERROR"):
        await kicked(
            wired,
            "check_run",
            _delivery("check_run", check_run={"pull_requests": [{"number": 412}]}),
        )
    # GitHub down is an error line, not a lost target: the PR is named again.
    assert wired.github.freshness()["errors"]
    wired.host.down = False
    wired.clock.now += timedelta(minutes=3)
    reads = wired.host.got().count("repos/acme/widgets/pulls/412")
    await wired.github.refresh("poll")
    assert wired.host.got().count("repos/acme/widgets/pulls/412") == reads + 1


async def test_deliveries_close_together_make_one_run(wired):
    await wired.github.refresh("poll")
    before = len(wired.host.got())
    wired.sync._kick_delay = 0.01
    for _ in range(3):
        wired.sync.kick(
            "check_run", _delivery("check_run", check_run={"pull_requests": [{"number": 412}]})
        )
    await wired.sync._drain
    assert wired.host.got()[before:].count("repos/acme/widgets/pulls/412") == 1


def test_an_unknown_event_is_not_kicked(wired):
    assert not wired.sync.kick("deployment", _delivery("deployment"))
    assert wired.sync._drain is None
