import asyncio
import copy
import hashlib
import json
import logging
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI

from lineup_agent import hub_cache, hub_github
from lineup_agent.hub import install
from lineup_agent.hub_cache import CachedFile, HubCache
from lineup_agent.hub_github import (
    Advance,
    GitHubHost,
    HubGitHub,
    advance,
    build_id,
    change_lines,
    change_of,
    checks_from,
    ci_summary,
    host_of,
    newest,
    open_github,
    pr_view,
    pull_ref,
    record_name,
    review_id,
    run_ref,
    seen_from,
    steps_path,
    waiting_code,
    waiting_for,
)
from lineup_agent.hub_store import HubStore
from lineup_agent.tools.assistant_notes import NotesRepo, WriteConflict
from tests.test_hub import assert_error
from tests.test_hub_cache import CRYPT, Clock, FakeGitHub
from tests.test_redaction import MUST_MASK, MUST_PASS

BASE = "/hub/v1"
URL = "https://github.com/acme/widgets/pull/412"
RECORD = f"pr-watch/{record_name(URL)}"
PR_ID = RECORD.removeprefix("pr-watch/").removesuffix(".json")
ADO_URL = "https://dev.azure.com/contoso/proj/_git/app/pullrequest/7"
ADO_RECORD = f"pr-watch/{record_name(ADO_URL)}"
REVIEW_URL = "https://github.com/acme/gadgets/pull/77"
ADO_REVIEW_URL = "https://dev.azure.com/contoso/proj/_git/app/pullrequest/9"
RUN_URL = "https://github.com/acme/widgets/actions/runs/900"
ADO_RUN_URL = "https://dev.azure.com/contoso/proj/_build/results?buildId=55"
JOB = "https://github.com/acme/widgets/actions/runs/77/job/88"
BLOB_HOST = "blob.example"

SEEN = {
    "title": "fix(deps): bump foo",
    "description": "Bumps foo.",
    "status": "open",
    "target": "main",
    "source": "fix/deps/bump-foo",
    "conflicts": False,
    "votes": {},
    "comments": {
        "issue/1": {"author": "jane", "author_id": "jane", "text": "Looks good", "file": None}
    },
    "checks": {"build": {"state": "passed", "required": None, "link": JOB, "run": 501}},
    "updated": "2026-11-26T09:25Z",
}
ENTRY = {
    "url": URL,
    "note": "opened by you",
    "added": "2026-11-20T09:00Z",
    "checked": "2026-11-26T13:00Z",
    "seen": SEEN,
    "unread": [],
}
ADO_ENTRY = {"url": ADO_URL, "note": "", "added": "2026-11-20T09:00Z", "seen": {**SEEN}}
REVIEWS = {
    "checked": "2026-11-26T13:00Z",
    "reviews": [
        {
            "url": REVIEW_URL,
            "repo": "gadgets",
            "number": "77",
            "title": "feat: dials",
            "author": "jane",
            "updated": "2026-11-26T12:00Z",
        },
    ],
    "announced": [REVIEW_URL],
}
ADO_REVIEW = {**REVIEWS["reviews"][0], "url": ADO_REVIEW_URL, "repo": "app", "number": "9"}
REVIEWS["reviews"].append(ADO_REVIEW)
RUN_ROW = {
    "url": RUN_URL,
    "repo": "widgets",
    "pipeline": "deploy",
    "number": "900",
    "branch": "main",
    "status": "failed",
    "requestedBy": "ana",
    "trigger": "manual",
    "commit": "fix: it",
    "queued": "2026-11-26T12:00Z",
    "started": "2026-11-26T12:01Z",
    "ended": "2026-11-26T12:09Z",
}
ADO_RUN_ROW = {**RUN_ROW, "url": ADO_RUN_URL, "number": "55"}
BUILDS = {"checked": "2026-11-26T13:00Z", "builds": [RUN_ROW, ADO_RUN_ROW]}


def repo_files() -> dict[str, str]:
    return {
        RECORD: json.dumps(ENTRY, indent=1) + "\n",
        ADO_RECORD: json.dumps(ADO_ENTRY, indent=1) + "\n",
        "pr-watch/reviews.json": json.dumps(REVIEWS),
        "pr-watch/builds.json": json.dumps(BUILDS),
        "pr-watch/acks.json": "{}",
        "pr-watch/config.json": json.dumps({"bots": ["renovate"]}),
        steps_path(RUN_URL): '{"steps": []}',
    }


class FakeHost:
    """GitHub's REST API for one repo's PRs, runs and checks."""

    def __init__(self) -> None:
        self.login = "ana"
        self.pulls = {
            ("acme", "widgets", 412): self._pull("fix(deps): bump foo", "fix/deps/bump-foo"),
            ("acme", "gadgets", 77): self._pull("feat: dials", "feat/dials"),
        }
        self.issue_comments = {412: [{"id": 1, "user": {"login": "jane"}, "body": "Looks good"}]}
        self.review_comments: dict[int, list] = {}
        self.reviews: dict[int, list] = {}
        # Who closed each PR, as its issue says.
        self.closed_by: dict[int, str] = {}
        self.check_runs = {
            "abc": [
                {
                    "name": "build",
                    "status": "completed",
                    "conclusion": "success",
                    "html_url": JOB,
                    "id": 501,
                }
            ],
        }
        self.statuses: dict[str, list] = {}
        self.jobs: dict[int, dict] = {88: {"id": 88, "run_id": 77, "head_sha": "abc"}}
        # Workflow runs, their jobs and the jobs' annotations.
        self.runs: dict[int, dict] = {}
        self.run_jobs: dict[int, list] = {}
        self.annotations: dict[int, list] = {}
        # Jobs' logs, served behind a redirect to a signed address as Actions serves them.
        self.logs: dict[int, str] = {}
        self.log_status = 200
        self.blob_headers: list[httpx.Headers] = []
        # How many check runs GitHub says the head has, when more than it lists.
        self.check_total: int | None = None
        self.repo = {"allow_squash_merge": True, "allow_merge_commit": True}
        self.calls: list[tuple[str, str, dict | None]] = []
        # Path prefixes that answer this status, with GitHub's message.
        self.refuse: dict[str, tuple[int, str]] = {}
        self.down = False
        self.gate: asyncio.Event | None = None
        # Repos GitHub answers a redirect for (renamed or transferred): old -> new name.
        self.renamed: dict[tuple[str, str], tuple[str, str]] = {}

    @staticmethod
    def _pull(title: str, source: str) -> dict:
        return {
            "title": title,
            "body": "Bumps foo.",
            "state": "open",
            "merged_at": None,
            "base": {"ref": "main"},
            "head": {"ref": source, "sha": "abc"},
            "mergeable_state": "clean",
            "updated_at": "2026-11-26T09:25:31Z",
        }

    def asked(self, method: str, start: str = "") -> list[str]:
        return [p for m, p, _ in self.calls if m == method and p.startswith(start)]

    def approve_412(self) -> None:
        """Jane approved: the PR waits for the merge."""
        self.reviews[412] = [{"id": 7, "user": {"login": "jane"}, "state": "APPROVED", "body": ""}]

    async def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.strip("/")
        body = json.loads(request.content) if request.content else None
        self.calls.append((request.method, path, body))
        if self.down:
            return httpx.Response(503)
        # A prefix ending in "!" refuses reads too.
        for prefix, (status, message) in self.refuse.items():
            reads = prefix.endswith("!")
            if path.startswith(prefix.rstrip("!")) and (reads or request.method != "GET"):
                return httpx.Response(status, json={"message": message})
        if self.gate is not None:
            await self.gate.wait()
        if request.url.host == BLOB_HOST:
            self.blob_headers.append(request.headers)
            job = int(path.rpartition("/")[2])
            if self.log_status != 200 or job not in self.logs:
                return httpx.Response(self.log_status if self.log_status != 200 else 404)
            return httpx.Response(200, text=self.logs[job])
        parts = path.split("/")
        if path == "user":
            return httpx.Response(200, json={"login": self.login})
        if parts[0] != "repos":
            return httpx.Response(404, json={"message": "Not Found"})
        key = (parts[1], parts[2])
        if key in self.renamed:
            moved = "/".join(["repos", *self.renamed[key], *parts[3:]])
            query = f"?{request.url.query.decode()}" if request.url.query else ""
            status = 301 if request.method == "GET" else 307
            return httpx.Response(status, headers={"Location": f"/{moved}{query}"})
        key = next((old for old, new in self.renamed.items() if new == key), key)
        rest = parts[3:]
        if not rest:
            return httpx.Response(200, json=self.repo)
        if rest[0] == "pulls":
            number = int(rest[1])
            pull = self.pulls.get((*key, number))
            if pull is None:
                return httpx.Response(404, json={"message": "Not Found"})
            if len(rest) == 2:
                return httpx.Response(200, json=pull)
            if rest[2] == "comments":
                return httpx.Response(200, json=self.review_comments.get(number, []))
            if rest[2] == "reviews" and request.method == "POST":
                self.reviews.setdefault(number, []).append(
                    {"id": 9, "user": {"login": self.login}, "state": "APPROVED", "body": ""}
                )
                return httpx.Response(200, json={"id": 9})
            if rest[2] == "reviews":
                return httpx.Response(200, json=self.reviews.get(number, []))
            if rest[2] == "merge":
                if body.get("sha") != pull["head"]["sha"]:
                    return httpx.Response(409, json={"message": "Head branch was modified."})
                pull.update(state="closed", merged_at="2026-11-26T14:00:00Z")
                return httpx.Response(200, json={"merged": True})
        if rest[0] == "issues" and len(rest) == 2:
            closer = self.closed_by.get(int(rest[1]))
            return httpx.Response(200, json={"closed_by": {"login": closer} if closer else None})
        if rest[0] == "issues":
            return httpx.Response(200, json=self.issue_comments.get(int(rest[1]), []))
        if rest[0] == "commits" and rest[2] == "check-runs":
            runs = self.check_runs.get(rest[1], [])
            total = len(runs) if self.check_total is None else self.check_total
            return httpx.Response(200, json={"check_runs": runs, "total_count": total})
        if rest[0] == "commits" and rest[2] == "status":
            return httpx.Response(200, json={"statuses": self.statuses.get(rest[1], [])})
        if rest[:2] == ["actions", "jobs"] and rest[3:] == ["logs"] and request.method == "GET":
            blob = f"https://{BLOB_HOST}/logs/{int(rest[2])}?sig=s3cr3t"
            return httpx.Response(302, headers={"Location": blob})
        if rest[:2] == ["actions", "jobs"] and request.method == "GET":
            job = self.jobs.get(int(rest[2]))
            if job is None:
                return httpx.Response(404, json={"message": "Not Found"})
            return httpx.Response(200, json=job)
        if rest[:2] == ["actions", "runs"] and request.method == "GET":
            run = int(rest[2])
            if run not in self.runs:
                return httpx.Response(404, json={"message": "Not Found"})
            if rest[3:] == ["jobs"]:
                return httpx.Response(200, json={"jobs": self.run_jobs.get(run, [])})
            return httpx.Response(200, json=self.runs[run])
        if rest[0] == "check-runs" and rest[2:] == ["annotations"] and request.method == "GET":
            return httpx.Response(200, json=self.annotations.get(int(rest[1]), []))
        if rest[0] in ("actions", "check-runs") and request.method == "POST":
            return httpx.Response(201)
        return httpx.Response(404, json={"message": "Not Found"})


class Wiring:
    def __init__(self, tmp_path: Path, actions: bool = True) -> None:
        self.repo = FakeGitHub(repo_files())
        self.host = FakeHost()
        self.messages: list[str] = []
        self.clock = Clock()
        self.http = httpx.AsyncClient(transport=httpx.MockTransport(self.handle))
        self.writer = NotesRepo(self.http, "ghp_test", "me/config", crypt=CRYPT)
        self.cache = HubCache(
            self.writer, tmp_path / "hub" / "cache.json", clock=self.clock, pr_watch=True
        )
        self.github = HubGitHub(
            GitHubHost(self.http, "ghp_test"),
            self.cache,
            self.writer,
            tmp_path / "hub" / "github.json",
            actions,
            self.clock,
        )

    async def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/repos/me/config/"):
            if request.method in ("PUT", "DELETE") and request.content:
                self.messages.append(json.loads(request.content)["message"])
            return await self.repo.handle(request)
        return await self.host.handle(request)

    def record(self, path: str = RECORD) -> dict:
        return json.loads(self.repo.files[path])

    def write(self, path: str, data) -> None:
        self.repo.set(path, json.dumps(data, indent=1) + "\n")


@pytest.fixture
async def wired(tmp_path):
    wiring = Wiring(tmp_path)
    await wiring.cache.refresh("startup")
    yield wiring
    await wiring.http.aclose()


# --- Ids and places ------------------------------------------------------------------------


def test_record_names_match_pr_watch_entry_path():
    digest = hashlib.sha1(URL.encode(), usedforsecurity=False).hexdigest()[:8]
    assert record_name(URL) == f"widgets-412-{digest}.json"
    ado = hashlib.sha1(ADO_URL.encode(), usedforsecurity=False).hexdigest()[:8]
    assert record_name(ADO_URL) == f"app-7-{ado}.json"
    assert record_name("https://example.com/x") == (
        f"pr-0-{hashlib.sha1(b'https://example.com/x', usedforsecurity=False).hexdigest()[:8]}.json"
    )


def test_ids_of_reviews_runs_and_steps():
    assert review_id(REVIEW_URL) == "acme-gadgets-77"
    # As hub_prs.place_id names them.
    assert review_id(ADO_URL) == "proj-app-7"
    assert review_id("https://contoso.visualstudio.com/My%20Proj/_git/app/pullrequest/7") == (
        "My-Proj-app-7"
    )
    assert review_id("https://example.com/x").startswith("x-")
    digest = hashlib.sha1(RUN_URL.encode(), usedforsecurity=False).hexdigest()
    assert build_id(RUN_URL) == f"b_{digest[:8]}"
    assert steps_path(RUN_URL) == f"pr-watch/steps/{digest[:16]}.json"


@pytest.mark.parametrize(
    ("url", "host"),
    [
        (URL, "github"),
        (ADO_URL, "ado"),
        ("https://contoso.visualstudio.com/proj/_git/app/pullrequest/7", "ado"),
        ("https://gitlab.com/a/b/-/merge_requests/1", "gitlab"),
        ("nonsense", None),
    ],
)
def test_host_of_splits_as_pr_watch_sections(url, host):
    assert host_of(url) == host


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/acme/../pull/1",
        "https://github.com/../widgets/pull/1",
        "https://github.com/acme/widgets/pull/1?x=1",
        "https://github.com/acme/wid gets/pull/1",
        "https://github.com/acme/widgets/pull/1/files",
        "https://github.com/acme/widgets/issues/1",
    ],
)
def test_only_plain_pr_urls_become_api_calls(url):
    assert pull_ref(url) is None


def test_runs_and_prs_parse():
    ref = pull_ref(URL)
    assert ref is not None and (ref.owner, ref.repo, ref.number) == ("acme", "widgets", 412)
    assert ref.label == "widgets #412"
    run = run_ref(RUN_URL)
    assert run is not None and run.run == 900
    assert run_ref("https://github.com/acme/../actions/runs/1") is None


# --- The pr-watch rules --------------------------------------------------------------------


def check(state, required=None, **extra):
    return {"state": state, "required": required, "link": None, **extra}


@pytest.mark.parametrize(
    ("checks", "summary"),
    [
        ({}, "no CI"),
        ({"a": check("passed"), "b": check("skipped")}, "CI green"),
        ({"a": check("passed"), "b": check("running")}, "CI running"),
        ({"a": check("failed"), "b": check("running")}, "CI failed"),
        (
            {"a": check("passed"), "lint": check("failed", False)},
            "CI green (optional failed: lint)",
        ),
        ({"a": check("expired")}, "CI failed"),
    ],
)
def test_ci_summary_follows_the_required_checks(checks, summary):
    assert ci_summary(checks) == summary


def seen(**changes):
    return {**copy.deepcopy(SEEN), **changes}


@pytest.mark.parametrize(
    ("state", "waiting", "code"),
    [
        (seen(status="merged"), "merged", "merged"),
        (seen(conflicts=True), "a conflict fix", "conflict_fix"),
        (
            seen(votes={"j": "approved"}, checks={"a": check("expired")}),
            "CI to be queued again",
            "ci_requeue",
        ),
        (seen(checks={"a": check("failed")}), "a CI fix", "ci_fix"),
        (seen(votes={"j": "changes requested"}), "changes from us", "changes_from_us"),
        (
            seen(checks={}, target="feat/base"),
            "the PR into feat/base to merge first",
            "merge_first",
        ),
        (seen(checks={"a": check("running")}), "CI", "ci"),
        (seen(), "a review", "review"),
        (
            seen(checks={"a": check("expired")}),
            "a review, then CI queued again",
            "review_then_ci_requeue",
        ),
        (seen(votes={"j": "approved"}), "the merge", "merge"),
    ],
)
def test_waiting_for_and_its_code(state, waiting, code):
    assert waiting_for(state) == waiting
    assert waiting_code(waiting) == code


def test_change_lines_say_what_changed_as_pr_watch_does():
    entry = {"url": URL, "seen": seen(votes={"bob": "approved"}, conflicts=True)}
    now = seen(
        status="closed",
        votes={"jane": "changes requested"},
        comments={
            **SEEN["comments"],
            "review/2": {
                "author": "jane",
                "author_id": "jane",
                "text": "Why\n this?",
                "file": "src/a.py",
            },
            "issue/3": {
                "author": "renovate",
                "author_id": "renovate",
                "text": "bump",
                "file": None,
            },
            "issue/4": {"author": "ana", "author_id": "ana", "text": "mine", "file": None},
        },
        checks={"build": {**SEEN["checks"]["build"], "state": "failed"}},
    )
    lines = change_lines(entry, now, {"ana"}, {"renovate"})
    name = "widgets #412 (fix(deps): bump foo)"
    assert lines == [
        f"{name}: open -> closed",
        f"{name}: jane voted changes requested",
        f"{name}: bob's vote (approved) was reset or dismissed",
        f"{name}: new comment by jane on src/a.py: Why this?",
        f"{name}: new comment by renovate (bot): bump",
        f"{name}: build passed -> failed {JOB}",
        f"{name}: CI failed",
    ]


def test_conflicts_appear_and_resolve():
    entry = {"url": URL, "seen": seen()}
    assert change_lines(entry, seen(conflicts=True), set(), set()) == [
        "widgets #412 (fix(deps): bump foo): merge conflicts with main"
    ]
    entry = {"url": URL, "seen": seen(conflicts=True)}
    assert change_lines(entry, seen(), set(), set())[-1].endswith("merge conflicts resolved")


def test_a_long_title_is_cut_in_the_label():
    entry = {"url": URL, "seen": seen(title="x" * 70)}
    line = change_lines(entry, seen(title="x" * 70, status="merged"), set(), set())[0]
    assert line.startswith(f"widgets #412 ({'x' * 57}...): ")


def test_advance_keeps_the_changes_unread_and_capped():
    entry = {**copy.deepcopy(ENTRY), "unread": [f"old {i}" for i in range(19)]}
    step = advance(
        entry, seen(status="open", votes={"jane": "approved"}), "2026-11-26T14:00Z", set(), set()
    )
    assert step.changed and not step.final
    assert step.lines == ["jane voted approved"]
    assert step.entry["unread"][-1] == "jane voted approved"
    assert len(step.entry["unread"]) == 20
    assert step.entry["checked"] == "2026-11-26T14:00Z"
    assert step.entry["note"] == "opened by you"
    again = advance(step.entry, step.entry["seen"], "2026-11-26T15:00Z", set(), set())
    assert again == Advance({**step.entry, "checked": "2026-11-26T15:00Z"}, False, False, [])
    step = advance({**entry, "unread": [f"line {i}" for i in range(25)]}, seen(), "t", set(), set())
    assert len(step.entry["unread"]) == 20


def test_advance_of_a_parked_pr_records_without_lines():
    entry = {**copy.deepcopy(ENTRY), "parked": "2026-11-20T10:00Z"}
    step = advance(entry, seen(votes={"jane": "approved"}), "t", set(), set())
    assert step.changed and step.entry["unread"] == []
    assert step.entry["seen"]["votes"] == {"jane": "approved"}


def test_advance_of_a_final_pr_ends_it():
    step = advance(copy.deepcopy(ENTRY), seen(status="merged"), "2026-11-26T14:00Z", set(), set())
    assert step.final and step.changed
    assert step.entry["ended"] == step.entry["checked"] == "2026-11-26T14:00Z"
    assert step.entry["seen"]["status"] == "merged"


def test_seen_is_built_from_githubs_answers_as_pr_watch_records_it():
    pull = FakeHost._pull("t", "feat/x") | {
        "mergeable_state": "dirty",
        "merged_at": "x",
        "updated_at": "2026-11-26T09:25:31.123Z",
    }
    found = seen_from(
        pull,
        [{"id": 1, "user": None, "body": "deleted account"}],
        [{"id": 2, "user": {"login": "jane"}, "body": "x" * 500, "path": "a.py"}],
        [
            {"id": 3, "user": {"login": "jane"}, "state": "COMMENTED", "body": ""},
            {"id": 4, "user": {"login": "jane"}, "state": "CHANGES_REQUESTED", "body": "fix"},
            {"id": 5, "user": {"login": "bob"}, "state": "APPROVED", "body": ""},
            "odd",
        ],
        {},
    )
    assert found["status"] == "merged" and found["conflicts"] is True
    assert found["updated"] == "2026-11-26T09:25Z"
    assert found["votes"] == {"jane": "changes requested", "bob": "approved"}
    assert found["comments"]["issue/1"]["author"] == "ghost"
    assert len(found["comments"]["review/2"]["text"]) == 400
    assert found["comments"]["review/2"]["file"] == "a.py"
    assert set(found["comments"]) == {"issue/1", "review/2", "summary/4"}


def test_checks_come_from_check_runs_and_statuses():
    checks = checks_from(
        {
            "check_runs": [
                {
                    "name": "build",
                    "status": "in_progress",
                    "conclusion": None,
                    "html_url": JOB,
                    "id": 1,
                },
                {"name": "lint", "status": "completed", "conclusion": "neutral", "id": 2},
                {"name": "odd", "status": "completed", "conclusion": "stale", "id": 3},
            ]
        },
        {"statuses": [{"context": "ci/vercel", "state": "error", "target_url": "https://v"}]},
    )
    assert checks["build"] == {"state": "running", "required": None, "link": JOB, "run": 1}
    assert checks["lint"]["state"] == "skipped"
    assert checks["odd"]["state"] == "stale"
    assert checks["ci/vercel"] == {"state": "failed", "required": None, "link": "https://v"}


@pytest.mark.parametrize(
    ("line", "kind", "author", "bot", "file", "excerpt"),
    [
        (
            "new comment by jane on src/a.py: Why: this?",
            "comment",
            "jane",
            False,
            "src/a.py",
            "Why: this?",
        ),
        ("new comment by Jane Doe (bot): bump", "comment", "Jane Doe", True, None, "bump"),
        ("jane voted approved", "vote", "jane", False, None, None),
        ("bob's vote (approved) was reset or dismissed", "vote", "bob", False, None, None),
        ("merge conflicts with main", "conflict", None, False, None, None),
        ("CI green", "ci_green", None, False, None, None),
        ("open -> merged", "status", None, False, None, None),
        ("build passed -> failed https://x", "check", None, False, None, None),
    ],
)
def test_unread_lines_become_changes(line, kind, author, bot, file, excerpt):
    change = change_of(line)
    assert change == {
        "kind": kind,
        "text": line,
        "author": author,
        "bot": bot,
        "file": file,
        "excerpt": excerpt,
    }


# --- The PR view ---------------------------------------------------------------------------


def view(entry, acks=None, actions=True, today="2026-11-26"):
    return pr_view(CachedFile(RECORD, "r", json.dumps(entry)), acks or {}, actions, today)


def test_the_pr_view_has_every_field_of_the_api():
    found = view({**ENTRY, "unread": ["jane voted approved"]})
    assert set(found) == {
        "id",
        "space",
        "host",
        "url",
        "repo",
        "number",
        "title",
        "description",
        "status",
        "source",
        "target",
        "after",
        "conflicts",
        "waiting",
        "waiting_code",
        "waiting_for",
        "ci",
        "ci_state",
        "checks",
        "votes",
        "changes",
        "unread",
        "note",
        "auto",
        "reviewed",
        "parked",
        "ack",
        "attention",
        "tone",
        "can_merge",
        "host_actions",
        "updated",
        "checked",
    }
    assert found["id"] == PR_ID and found["space"] == "perso" and found["number"] == 412
    # PRs are Pro once the user's rule set says so (API §3).
    pro = pr_view(CachedFile(RECORD, "r", json.dumps(ENTRY)), {}, True, "2026-11-26", ["pr"])
    assert pro["space"] == "pro"
    assert found["ci"] == "CI green" and found["ci_state"] == "green"
    assert found["checks"] == [
        {"name": "build", "state": "passed", "required": True, "link": JOB, "can_rerun": False}
    ]
    assert found["updated"] == "2026-11-26T09:25:00Z"
    assert found["checked"] == "2026-11-26T13:00:00Z"
    assert found["unread"] == 1 and found["changes"][0]["kind"] == "vote"
    assert found["host_actions"] is True and found["attention"] is False


def test_the_pr_view_follows_attention_ack_and_merge_rules():
    failing = {
        **ENTRY,
        "seen": seen(checks={"build": {**SEEN["checks"]["build"], "state": "failed"}}),
    }
    found = view(failing)
    assert found["attention"] and found["tone"] == "attention" and found["waiting_code"] == "ci_fix"
    assert found["checks"][0]["can_rerun"] is True
    assert view(failing, actions=False)["checks"][0]["can_rerun"] is False
    acks = {
        URL: {
            "until": "2026-12-02",
            "note": "later",
            "at": "2026-11-26T09:00Z",
            "alert": {"waiting": "a CI fix", "conflicts": False, "comments": []},
        }
    }
    held = view(failing, acks)
    assert held["attention"] is False and held["ack"] == {
        "until": "2026-12-02",
        "note": "later",
        "at": "2026-11-26T09:00:00Z",
    }
    assert view(failing, acks, today="2026-12-03")["ack"] is None
    comment = "new comment by jane: hm"
    assert view({**failing, "unread": [comment]}, acks)["ack"] is None
    assert view({**failing, "reviewed": True})["attention"] is False
    parked = view({**failing, "parked": "2026-11-20T10:00Z", "parkedWhy": "later"})
    assert parked["attention"] is False and parked["tone"] == "quiet"
    assert parked["parked"] == {"at": "2026-11-20T10:00:00Z", "why": "later"}
    ready = view({**ENTRY, "seen": seen(votes={"jane": "approved"})})
    assert ready["can_merge"] and ready["tone"] == "ok"
    bot = view({**ENTRY, "unread": ["new comment by renovate (bot): bump"]})
    assert bot["attention"] is False
    human = view({**ENTRY, "unread": ["new comment by jane: why?"]})
    assert human["attention"] is True


def test_an_azure_devops_pr_never_offers_host_actions():
    found = pr_view(CachedFile(ADO_RECORD, "r", json.dumps(ADO_ENTRY)), {}, True, "2026-11-26")
    assert found["host"] == "ado" and found["host_actions"] is False


def test_newest_keeps_the_entry_refreshed_last():
    mac = {"refreshed_at": "2026-11-26T14:28:00Z", "refreshed_by": "mac"}
    assistant = {"refreshed_at": "2026-11-26T14:30:00Z", "refreshed_by": "assistant"}
    never = {"refreshed_at": None, "refreshed_by": None}
    assert newest(mac, assistant, None) is assistant
    assert newest(never, mac) is mac
    assert newest(never) is never
    assert newest(None) is None


# --- The live refresh ------------------------------------------------------------------------


async def test_a_refresh_with_no_news_writes_nothing(wired):
    assert await wired.github.refresh("manual") == []
    assert wired.messages == []
    # Only the GitHub record was asked: Azure DevOps stays with the computers.
    assert wired.host.asked("GET", "repos/acme/widgets/pulls/412")
    assert not [p for _, p, _ in wired.host.calls if "contoso" in p]
    fresh = wired.github.freshness()
    assert fresh == {
        "refreshed_at": "2026-11-26T14:00:00Z",
        "refreshed_by": "assistant",
        "stale": False,
        "low_power": False,
        "errors": [],
    }


async def test_a_refresh_writes_the_news_into_the_record_as_assistant(wired):
    wired.host.reviews[412] = [
        {"id": 7, "user": {"login": "jane"}, "state": "APPROVED", "body": "Ship it"}
    ]
    wired.host.issue_comments[412].append({"id": 2, "user": {"login": "ana"}, "body": "mine"})
    written = await wired.github.refresh("manual")
    assert written == [RECORD]
    record = wired.record()
    assert record["unread"] == ["jane voted approved", "new comment by jane: Ship it"]
    assert record["seen"]["votes"] == {"jane": "approved"}
    assert record["checked"] == "2026-11-26T14:00Z"
    assert record["note"] == "opened by you"
    assert wired.messages == [f"chore(sync): refresh {RECORD} from assistant"]
    assert wired.repo.files[RECORD].endswith(b"}\n")
    # The cache took the write at once.
    assert wired.cache.file(RECORD).data["unread"] == record["unread"]


async def test_a_refresh_keeps_what_a_computer_wrote_since_the_cache_read(wired):
    wired.write(RECORD, {**ENTRY, "unread": ["from the mac"], "reviewed": True})
    wired.host.reviews[412] = [
        {"id": 7, "user": {"login": "jane"}, "state": "APPROVED", "body": ""}
    ]
    await wired.github.refresh("manual")
    record = wired.record()
    assert record["unread"] == ["from the mac", "jane voted approved"]
    assert record["reviewed"] is True


async def test_a_record_removed_meanwhile_is_not_brought_back(wired):
    wired.repo.remove(RECORD)
    wired.host.reviews[412] = [
        {"id": 7, "user": {"login": "jane"}, "state": "APPROVED", "body": ""}
    ]
    assert await wired.github.refresh("manual") == []
    assert RECORD not in wired.repo.files


async def test_a_merged_pr_moves_to_done(wired):
    wired.host.pulls[("acme", "widgets", 412)].update(state="closed", merged_at="x")
    written = await wired.github.refresh("manual")
    done = RECORD.replace("pr-watch/", "pr-watch/done/")
    assert written == [done]
    assert RECORD not in wired.repo.files
    ended = wired.record(done)
    assert ended["seen"]["status"] == "merged" and ended["ended"] == "2026-11-26T14:00Z"
    assert wired.cache.file(RECORD) is None and wired.cache.file(done) is not None


async def test_parked_prs_follow_config_json(wired):
    wired.write(RECORD, {**ENTRY, "parked": "2026-11-20T10:00Z"})
    wired.write("pr-watch/config.json", {"parked": False})
    await wired.cache.refresh("poll")
    await wired.github.refresh("poll")
    assert not wired.host.asked("GET", "repos/acme/widgets/pulls")


async def test_ignore_authors_from_config_json_are_no_news(wired):
    wired.write("pr-watch/config.json", {"ignoreAuthors": ["ci-bot"]})
    await wired.cache.refresh("poll")
    wired.host.issue_comments[412].append({"id": 2, "user": {"login": "ci-bot"}, "body": "x"})
    await wired.github.refresh("poll")
    assert wired.record()["unread"] == []
    assert "issue/2" in wired.record()["seen"]["comments"]


async def test_a_pr_github_cannot_give_is_an_error_and_the_rest_goes_on(wired):
    other = "https://github.com/acme/gadgets/pull/77"
    path = f"pr-watch/{record_name(other)}"
    wired.write(path, {**ENTRY, "url": other, "seen": seen(title="feat: dials")})
    await wired.cache.refresh("poll")
    wired.host.refuse["repos/acme/widgets/pulls/412!"] = (404, "Not Found")
    wired.host.reviews[77] = [{"id": 7, "user": {"login": "jane"}, "state": "APPROVED", "body": ""}]
    assert await wired.github.refresh("manual") == [path]
    errors = wired.github.freshness()["errors"]
    assert errors == ["widgets #412: GitHub HTTP 404: Not Found"]
    assert wired.github.freshness()["refreshed_at"] == "2026-11-26T14:00:00Z"


async def test_github_down_keeps_the_last_good_time_and_says_why(wired, caplog):
    await wired.github.refresh("manual")
    wired.clock.now += hub_github.STALE_AFTER * 2
    wired.host.down = True
    with caplog.at_level(logging.WARNING):
        assert await wired.github.refresh("manual") == []
    fresh = wired.github.freshness()
    assert fresh["refreshed_at"] == "2026-11-26T14:00:00Z" and fresh["stale"] is True
    assert fresh["errors"] == ["widgets #412: GitHub HTTP 503"]
    assert "widgets #412" in caplog.text
    wired.host.down = False
    await wired.github.refresh("manual")
    assert wired.github.freshness()["errors"] == []


async def test_a_pull_to_refresh_right_after_a_good_one_asks_nothing(wired):
    await wired.github.refresh("manual")
    asked = len(wired.host.calls)
    wired.clock.now += hub_github.MANUAL_COOLDOWN / 2
    await wired.github.refresh("manual")
    assert len(wired.host.calls) == asked
    wired.clock.now += hub_github.MANUAL_COOLDOWN
    await wired.github.refresh("manual")
    assert len(wired.host.calls) > asked


async def test_calls_made_while_a_refresh_runs_join_it(wired):
    wired.host.gate = asyncio.Event()
    first = asyncio.create_task(wired.github.refresh("manual"))
    second = asyncio.create_task(wired.github.refresh("poll"))
    await asyncio.sleep(0.01)
    wired.host.gate.set()
    await asyncio.gather(first, second)
    assert len(wired.host.asked("GET", "repos/acme/widgets/pulls/412/reviews")) == 1


async def test_a_comment_that_looks_like_a_key_is_redacted_and_the_record_moves_on(wired):
    wired.host.issue_comments[412].append(
        {"id": 2, "user": {"login": "jane"}, "body": "token ghp_abcdefghijklmnop leaked"}
    )
    assert await wired.github.refresh("manual") == [RECORD]
    record = wired.record()
    assert record["unread"] == ["new comment by jane: token [redacted] leaked"]
    assert record["seen"]["comments"]["issue/2"]["text"] == "token [redacted] leaked"
    assert wired.github.freshness()["errors"] == []
    # A computer that wrote the key in its own record: no commit each refresh to redact it.
    raw = copy.deepcopy(record)
    raw["seen"]["comments"]["issue/2"]["text"] = "token ghp_abcdefghijklmnop leaked"
    wired.write(RECORD, raw)
    await wired.cache.refresh("poll")
    count = len(wired.messages)
    wired.clock.now += hub_github.MANUAL_COOLDOWN * 2
    assert await wired.github.refresh("manual") == []
    assert len(wired.messages) == count


async def test_a_merged_pr_whose_description_holds_a_key_still_moves_to_done(wired):
    wired.host.pulls[("acme", "widgets", 412)].update(
        state="closed", merged_at="x", body="-----BEGIN RSA PRIVATE KEY-----"
    )
    done = RECORD.replace("pr-watch/", "pr-watch/done/")
    assert await wired.github.refresh("manual") == [done]
    assert wired.record(done)["seen"]["description"] == "[redacted]"
    assert RECORD not in wired.repo.files


@pytest.mark.parametrize(
    "case",
    [*MUST_MASK, *({"text": text, "leaks": []} for text in MUST_PASS)],
    ids=lambda case: case["text"][:50],
)
async def test_a_record_holding_any_corpus_text_is_still_written(wired, case):
    # Masked string by string, a record never meets the rules again over its JSON syntax.
    text = case["text"]
    wired.host.pulls[("acme", "widgets", 412)].update(
        title=text, state="closed", merged_at="x", body=text
    )
    wired.host.issue_comments[412].append({"id": 2, "user": {"login": "bob"}, "body": text})
    done = RECORD.replace("pr-watch/", "pr-watch/done/")
    assert await wired.github.refresh("manual") == [done]
    record = wired.record(done)
    written = json.dumps(record, ensure_ascii=False)
    for leak in case["leaks"]:
        assert leak not in written
    seen = record["seen"]
    if not case["leaks"]:
        assert seen["title"] == text[: len(seen["title"])]
        assert seen["comments"]["issue/2"]["text"] == text[: hub_github.EXCERPT]


@pytest.mark.parametrize(
    "body",
    [
        'token = os.getenv("GITHUB_TOKEN")',
        'curl -H "Authorization: Bearer $GITHUB_TOKEN"',
        "password='hunter22 and the rest",
        "Rotate the token:\nhttps://dashboard.example.com/apps/12345",
    ],
)
async def test_a_merged_pr_whose_comment_holds_code_moves_to_done(wired, body):
    wired.host.pulls[("acme", "widgets", 412)].update(state="closed", merged_at="x", body=body)
    wired.host.issue_comments[412].append({"id": 2, "user": {"login": "bob"}, "body": body})
    done = RECORD.replace("pr-watch/", "pr-watch/done/")
    assert await wired.github.refresh("manual") == [done]
    assert RECORD not in wired.repo.files


async def test_votes_and_checks_keep_logins_and_check_names_named_like_secrets(wired):
    wired.host.reviews[412] = [
        {"id": 7, "user": {"login": "token-bot"}, "state": "APPROVED", "body": ""}
    ]
    wired.host.check_runs["abc"][0]["name"] = "secret-scan"
    assert await wired.github.refresh("manual") == [RECORD]
    seen = wired.record()["seen"]
    assert seen["votes"] == {"token-bot": "approved"}
    assert seen["checks"]["secret-scan"]["state"] == "passed"


@pytest.mark.parametrize("name", ["Token: lint", "test (API_KEY=ci)", "pass: unit"])
async def test_a_check_name_the_masking_changes_is_no_news_the_next_time(wired, name):
    wired.host.check_runs["abc"][0]["name"] = name
    wired.host.check_runs["abc"][0]["html_url"] = f"{JOB}?token=abc123def456"
    assert await wired.github.refresh("timer") == [RECORD]
    written = wired.repo.files[RECORD]
    count = len(wired.messages)
    wired.clock.now += hub_github.MANUAL_COOLDOWN * 2
    await wired.cache.refresh("poll")
    assert await wired.github.refresh("timer") == []
    assert len(wired.messages) == count
    assert wired.repo.files[RECORD] == written


async def test_a_write_landing_between_the_read_and_the_put_is_kept(wired):
    real = wired.writer.version
    landed = []

    async def version(path):
        found = await real(path)
        if path == RECORD and not landed:
            landed.append(path)
            wired.write(RECORD, {**ENTRY, "parked": "2026-11-26T13:59Z"})
        return found

    wired.writer.version = version
    wired.host.approve_412()
    assert await wired.github.refresh("manual") == [RECORD]
    record = wired.record()
    assert record["parked"] == "2026-11-26T13:59Z"
    assert record["seen"]["votes"] == {"jane": "approved"}


async def test_writes_are_based_on_the_version_read(wired):
    found = await wired.writer.version(RECORD)
    reads = wired.repo.count(f"GET {RECORD}")
    await wired.writer.put(RECORD, '{"a": 1}\n', "refresh", over=found)
    # The version read gives the sha: no second read before the write.
    assert wired.repo.count(f"GET {RECORD}") == reads
    with pytest.raises(WriteConflict):
        await wired.writer.put(RECORD, '{"a": 2}\n', "refresh", over=found)
    with pytest.raises(WriteConflict):
        await wired.writer.put(RECORD, '{"a": 2}\n', "refresh", new=True)
    with pytest.raises(WriteConflict):
        await wired.writer.delete(RECORD, over=found)
    assert json.loads(wired.repo.files[RECORD]) == {"a": 1}


async def test_an_action_during_a_running_refresh_is_not_undone(routes):
    w = routes.w
    real = w.github.host.snapshot
    before = await real(pull_ref(URL))
    released = asyncio.Event()
    asked = []

    async def snapshot(ref):
        asked.append(ref)
        if len(asked) == 1:
            # The refresh's look, answered before the approval and applied after it.
            await released.wait()
            return copy.deepcopy(before)
        return await real(ref)

    w.github.host.snapshot = snapshot
    w.host.issue_comments[412].append({"id": 2, "user": {"login": "jane"}, "body": "hm"})
    before["comments"]["issue/2"] = {
        "author": "jane",
        "author_id": "jane",
        "text": "hm",
        "file": None,
    }
    running = asyncio.create_task(w.github.refresh("manual"))
    await asyncio.sleep(0.01)
    answer = await post(routes.app, f"/dev/prs/{PR_ID}/approve", routes.token)
    assert answer.status_code == 200, answer.text
    released.set()
    await running
    record = w.record()
    assert record["seen"]["votes"] == {"ana": "approved"}
    assert record["unread"] == ["new comment by jane: hm"]
    # The next refresh finds no news: the approval is not announced late.
    w.clock.now += hub_github.MANUAL_COOLDOWN * 2
    await w.github.refresh("manual")
    assert w.record()["unread"] == ["new comment by jane: hm"]


async def test_a_record_that_saw_the_pr_later_is_not_put_back(wired):
    later = seen(votes={"jane": "approved"}, updated="2026-11-26T13:50Z")
    wired.write(RECORD, {**ENTRY, "seen": later, "unread": []})
    wired.host.issue_comments[412].append({"id": 2, "user": {"login": "jane"}, "body": "hm"})
    assert await wired.github.refresh("manual") == []
    assert wired.record()["seen"] == later
    assert wired.github.freshness()["errors"] == []


async def test_one_odd_record_does_not_stop_the_refresh(wired, caplog):
    other = "https://github.com/acme/gadgets/pull/77"
    path = f"pr-watch/{record_name(other)}"
    wired.write(path, {**ENTRY, "url": other, "seen": seen(title="feat: dials")})
    await wired.cache.refresh("poll")
    wired.host.approve_412()
    wired.host.reviews[77] = [{"id": 7, "user": {"login": "jane"}, "state": "APPROVED", "body": ""}]
    real = wired.writer.version

    async def version(found):
        if found == RECORD:
            raise KeyError("sha")
        return await real(found)

    wired.writer.version = version
    with caplog.at_level(logging.ERROR):
        assert await wired.github.refresh("manual") == [path]
    fresh = wired.github.freshness()
    assert fresh["errors"] == ["widgets #412: its record could not be updated (KeyError)."]
    assert fresh["refreshed_at"] == "2026-11-26T14:00:00Z"
    assert "widgets #412" in caplog.text
    assert json.loads((wired.github._file).read_text())["errors"] == fresh["errors"]


def odd(change: str) -> dict:
    entry = copy.deepcopy(ENTRY)
    if change == "votes":
        entry["seen"]["votes"] = ["jane"]
    elif change == "checks":
        entry["seen"]["checks"] = ["build"]
    elif change == "check":
        entry["seen"]["checks"] = {"build": "passed"}
    elif change == "unread":
        entry["unread"] = [{"line": "x"}]
    elif change == "title":
        entry["seen"]["title"] = 3
    return entry


ODD = ["votes", "checks", "check", "unread", "title"]
GADGETS = f"pr-watch/{record_name(REVIEW_URL)}"


async def track_gadgets(w) -> None:
    """A second tracked PR, approved since: the refresh has news for it."""
    w.write(GADGETS, {**ENTRY, "url": REVIEW_URL, "seen": seen(title="feat: dials")})
    w.host.reviews[77] = [{"id": 7, "user": {"login": "jane"}, "state": "APPROVED", "body": ""}]


@pytest.mark.parametrize("change", ODD)
async def test_a_record_with_odd_content_is_skipped_and_named(wired, change):
    await track_gadgets(wired)
    wired.write(RECORD, odd(change))
    await wired.cache.refresh("poll")
    wired.host.approve_412()
    assert await wired.github.refresh("manual") == [GADGETS]
    fresh = wired.github.freshness()
    assert fresh["errors"] == [f"{RECORD}: not a record pr-watch reads, skipped."]
    assert fresh["refreshed_at"] == "2026-11-26T14:00:00Z"
    assert wired.record() == odd(change)
    assert not wired.host.asked("GET", "repos/acme/widgets/pulls/412")


@pytest.mark.parametrize("change", ODD)
async def test_odd_content_written_after_the_cache_read_is_an_error_line(wired, change):
    await track_gadgets(wired)
    await wired.cache.refresh("poll")
    wired.write(RECORD, odd(change))
    wired.host.approve_412()
    assert await wired.github.refresh("manual") == [GADGETS]
    fresh = wired.github.freshness()
    assert fresh["errors"] == [f"widgets #412: {RECORD} is not a record pr-watch reads"]
    assert fresh["refreshed_at"] == "2026-11-26T14:00:00Z"
    assert wired.record() == odd(change)


async def test_a_computers_newer_check_state_is_not_overwritten(wired):
    """A check run changing state leaves the PR's updated_at as it was."""
    wired.host.check_runs["abc"][0].update(status="in_progress", conclusion=None)
    await wired.github.host.me()
    wired.host.gate = asyncio.Event()
    running = asyncio.create_task(wired.github.refresh("manual"))
    await asyncio.sleep(0.01)
    newer = seen(checks={"build": {**SEEN["checks"]["build"], "state": "failed"}})
    computer = {
        **ENTRY,
        "checked": "2026-11-26T14:00Z",
        "seen": newer,
        "unread": ["build passed -> failed"],
    }
    wired.write(RECORD, computer)
    wired.host.gate.set()
    assert await running == []
    assert wired.record() == computer


async def test_a_record_left_as_it_was_refresh_after_refresh_is_named(wired):
    later = seen(updated="2026-11-26T13:50Z")
    wired.write(RECORD, {**ENTRY, "seen": later})
    await wired.cache.refresh("poll")
    wired.host.approve_412()
    for _ in range(hub_github.SKIPS_SHOWN - 1):
        await wired.github.refresh("manual")
        wired.clock.now += hub_github.MANUAL_COOLDOWN * 2
        assert wired.github.freshness()["errors"] == []
    await wired.github.refresh("manual")
    assert wired.github.freshness()["errors"] == [
        f"widgets #412: not updated for {hub_github.SKIPS_SHOWN} refreshes in a row, its "
        "record showing a later look than GitHub's."
    ]
    assert wired.record()["seen"] == later


async def test_aclose_stops_a_running_refresh(wired):
    wired.host.approve_412()
    wired.host.gate = asyncio.Event()
    running = asyncio.create_task(wired.github.refresh("manual"))
    await asyncio.sleep(0.01)
    await wired.github.aclose()
    wired.host.gate.set()
    with pytest.raises(asyncio.CancelledError):
        await running
    assert wired.messages == []
    await wired.github.aclose()


async def test_a_refresh_before_the_config_repo_was_read_claims_nothing(tmp_path):
    wiring = Wiring(tmp_path)
    try:
        assert await wiring.github.refresh("manual") == []
        fresh = wiring.github.freshness()
        assert fresh["refreshed_at"] is None and fresh["stale"] is True
        assert fresh["errors"] == ["The notes repository was not read yet: no PR was asked."]
        assert wiring.host.calls == []
        # No cooldown either: once the repo is read, the next pull asks GitHub.
        await wiring.cache.refresh("startup")
        await wiring.github.refresh("manual")
        assert wiring.github.freshness()["refreshed_at"] == "2026-11-26T14:00:00Z"
    finally:
        await wiring.http.aclose()


async def test_a_refresh_follows_a_renamed_repo(wired):
    wired.host.renamed[("acme", "widgets")] = ("acme", "gizmos")
    wired.host.approve_412()
    assert await wired.github.refresh("manual") == [RECORD]
    assert wired.record()["unread"] == ["jane voted approved"]
    assert wired.host.asked("GET", "repos/acme/gizmos/pulls/412")
    assert wired.github.freshness()["errors"] == []


async def test_an_odd_answer_from_github_is_not_taken_for_one(wired):
    wired.host.refuse["repos/acme/widgets/pulls/412!"] = (304, "")
    await wired.github.refresh("manual")
    assert wired.github.freshness()["errors"] == ["widgets #412: GitHub answered oddly."]


async def test_the_refresh_state_survives_a_restart(wired, tmp_path):
    await wired.github.refresh("manual")
    again = HubGitHub(
        wired.github.host,
        wired.cache,
        wired.writer,
        tmp_path / "hub" / "github.json",
        True,
        wired.clock,
    )
    again.load()
    assert again.freshness() == wired.github.freshness()


@pytest.mark.parametrize("content", ["not json", '{"version": 99}', "[]"])
def test_an_unreadable_state_file_starts_empty(wired, tmp_path, caplog, content):
    file = tmp_path / "github.json"
    file.write_text(content)
    github = HubGitHub(wired.github.host, wired.cache, wired.writer, file)
    with caplog.at_level(logging.WARNING):
        github.load()
    assert github.freshness()["refreshed_at"] is None
    assert "github.json is unreadable" in caplog.text


# --- Routes -----------------------------------------------------------------------------------


def make_app(wiring: Wiring | None, tmp_path: Path) -> tuple[FastAPI, str, str]:
    app = FastAPI()
    install(app)
    app.include_router(hub_github.router)
    app.include_router(hub_cache.router)
    store = HubStore(tmp_path / "store" / "hub.sqlite")
    app.state.hub = store
    app.state.settings = SimpleNamespace(timezone="Europe/Paris")
    app.state.hub_cache = wiring.cache if wiring else None
    app.state.hub_github = wiring.github if wiring else None
    # As open_github and main.start_dev do: POST /refresh asks GitHub through it, and leaves
    # Azure DevOps to the computers.
    app.state.hub_refreshers = {"github": wiring.github} if wiring else {}
    app.state.hub_refresh_skips = {"ado": "pc_only"} if wiring else {}
    tokens = []
    for kind in ("app", "uploader"):
        minted = store.mint_code(kind, None, "agent")
        _, token = store.pair(minted.code, None, "ios", None, None, "iPhone")
        tokens.append(token)
    return app, tokens[0], tokens[1]


async def post(app: FastAPI, path: str, token: str | None, body=None) -> httpx.Response:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://hub") as client:
        return await client.post(f"{BASE}{path}", json=body, headers=headers)


async def post_raw(app: FastAPI, path: str, token: str, content: bytes) -> httpx.Response:
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://hub") as client:
        return await client.post(f"{BASE}{path}", content=content, headers=headers)


@pytest.fixture
def routes(wired, tmp_path):
    app, token, uploader = make_app(wired, tmp_path)
    return SimpleNamespace(app=app, token=token, uploader=uploader, w=wired)


async def test_approve_a_tracked_pr(routes):
    answer = await post(routes.app, f"/dev/prs/{PR_ID}/approve", routes.token)
    assert answer.status_code == 200, answer.text
    assert answer.headers["Cache-Control"] == "no-store"
    pr = answer.json()["pr"]
    assert pr["reviewed"] is True and pr["id"] == PR_ID
    assert pr["votes"] == [{"reviewer": "ana", "vote": "approved"}]
    assert routes.w.host.asked("POST") == ["repos/acme/widgets/pulls/412/reviews"]
    record = routes.w.record()
    assert record["reviewed"] is True
    assert record["seen"]["votes"] == {"ana": "approved"}
    # The approval just made is no news; what came meanwhile stays.
    assert record["unread"] == []


async def test_approve_keeps_the_other_news_unread(routes):
    routes.w.host.issue_comments[412].append({"id": 2, "user": {"login": "jane"}, "body": "hm"})
    await post(routes.app, f"/dev/prs/{PR_ID}/approve", routes.token)
    assert routes.w.record()["unread"] == ["new comment by jane: hm"]


async def test_approve_twice_writes_once(routes):
    await post(routes.app, f"/dev/prs/{PR_ID}/approve", routes.token)
    count = len(routes.w.messages)
    answer = await post(routes.app, f"/dev/prs/{PR_ID}/approve", routes.token)
    assert answer.status_code == 200
    assert len(routes.w.messages) == count


async def test_approve_a_review_request_tracks_it_as_reviewed(routes):
    answer = await post(routes.app, "/dev/prs/acme-gadgets-77/approve", routes.token)
    assert answer.status_code == 200, answer.text
    path = f"pr-watch/{record_name(REVIEW_URL)}"
    record = routes.w.record(path)
    assert record["url"] == REVIEW_URL and record["reviewed"] is True
    assert record["added"] == "2026-11-26T14:00Z" and record["seen"]["title"] == "feat: dials"
    reviews = json.loads(routes.w.repo.files["pr-watch/reviews.json"])
    assert reviews["reviews"] == [ADO_REVIEW] and reviews["announced"] == [REVIEW_URL]
    assert answer.json()["pr"]["id"] == path.removeprefix("pr-watch/").removesuffix(".json")


async def test_an_approval_whose_record_cannot_be_written_still_answers(routes):
    routes.w.host.refuse["repos/acme/gadgets/pulls/77!"] = (500, "boom")

    async def approve_only(ref):
        routes.w.host.calls.append(("POST", f"{ref.path}/reviews", None))

    routes.w.github.host.approve = approve_only
    answer = await post(routes.app, "/dev/prs/acme-gadgets-77/approve", routes.token)
    assert answer.status_code == 200, answer.text
    pr = answer.json()["pr"]
    assert pr["reviewed"] is True and pr["title"] == "feat: dials"


BAD_BODIES = {
    "approve": [None],
    "merge": [{}, {"method": "fast-forward"}],
    "checks/rerun": [{"name": "build"}, {}, {"name": 3}],
}


def bodies(route: str) -> list:
    return BAD_BODIES.get(route.rpartition("/prs/")[2].partition("/")[2], [None])


@pytest.mark.parametrize(
    "route",
    [
        f"/dev/prs/{PR_ID}/approve",
        f"/dev/prs/{PR_ID}/merge",
        f"/dev/prs/{PR_ID}/checks/rerun",
        f"/dev/builds/{build_id(RUN_URL)}/rerun",
    ],
)
async def test_host_actions_are_off_unless_turned_on(routes, route):
    routes.w.github.actions = False
    # Off comes before the body's own checks (API §7.3).
    for body in bodies(route):
        assert_error(await post(routes.app, route, routes.token, body), 503, "disabled")
    assert routes.w.host.asked("POST") == routes.w.host.asked("PUT") == []


@pytest.mark.parametrize(
    "route",
    [
        f"/dev/prs/{ADO_RECORD[9:-5]}/approve",
        "/dev/prs/proj-app-9/approve",
        f"/dev/prs/{ADO_RECORD[9:-5]}/merge",
        f"/dev/prs/{ADO_RECORD[9:-5]}/checks/rerun",
        f"/dev/builds/{build_id(ADO_RUN_URL)}/rerun",
    ],
)
async def test_azure_devops_items_are_unreachable_even_when_actions_are_off(routes, route):
    for actions in (True, False):
        routes.w.github.actions = actions
        for body in bodies(route):
            answer = await post(routes.app, route, routes.token, body)
            assert_error(answer, 409, "host_unreachable")
    assert routes.w.host.calls == []
    assert routes.w.messages == []


@pytest.mark.parametrize(
    "route",
    [
        "/dev/prs/nope/approve",
        "/dev/prs/nope/merge",
        "/dev/prs/nope/checks/rerun",
        "/dev/prs/../approve",
        "/dev/prs/acme-gadgets-78/approve",
        "/dev/builds/b_00000000/rerun",
        "/dev/builds/nope/rerun",
    ],
)
async def test_unknown_items_are_not_found(routes, route):
    for body in [{"name": "build"}, *bodies(route)]:
        answer = await post(routes.app, route, routes.token, body)
        assert answer.status_code == 404, answer.text
        assert answer.json()["code"] == "not_found"


async def test_the_body_is_read_before_the_id_is_looked_up(routes):
    route = "/dev/prs/nope/merge"
    answer = await post_raw(routes.app, route, routes.token, b"{not json")
    assert_error(answer, 400, "bad_request")


async def test_a_review_id_two_prs_share_approves_neither(routes):
    rows = [
        {**REVIEWS["reviews"][0], "url": "https://github.com/acme-gadgets/x/pull/1"},
        {**REVIEWS["reviews"][0], "url": "https://github.com/acme/gadgets-x/pull/1"},
    ]
    routes.w.write("pr-watch/reviews.json", {"reviews": rows})
    await routes.w.cache.refresh("poll")
    answer = await post(routes.app, "/dev/prs/acme-gadgets-x-1/approve", routes.token)
    assert_error(answer, 404, "not_found")
    assert routes.w.host.calls == []


async def test_host_actions_need_an_app_token_and_a_config_repo(routes, tmp_path):
    route = f"/dev/prs/{PR_ID}/approve"
    assert_error(await post(routes.app, route, None), 401, "unauthorized")
    assert_error(await post(routes.app, route, routes.uploader), 403, "forbidden")
    bare, token, _ = make_app(None, tmp_path / "bare")
    assert_error(await post(bare, route, token), 404, "not_found")


async def test_github_refusing_is_a_conflict_with_its_reason(routes):
    routes.w.host.refuse["repos/acme/widgets/pulls/412/reviews"] = (
        422,
        "Can not approve your own pull request",
    )
    answer = await post(routes.app, f"/dev/prs/{PR_ID}/approve", routes.token)
    body = assert_error(answer, 409, "host_refused")
    assert body["detail"] == "GitHub HTTP 422: Can not approve your own pull request"
    assert "reviewed" not in routes.w.record()


async def test_github_down_is_upstream(routes):
    routes.w.host.approve_412()
    routes.w.host.refuse["repos/acme/widgets/pulls/412/merge"] = (502, "Bad gateway")
    assert_error(await post(routes.app, f"/dev/prs/{PR_ID}/merge", routes.token), 502, "upstream")

    async def unreachable(request):
        raise httpx.ConnectError("no route")

    routes.w.github.host._http = httpx.AsyncClient(transport=httpx.MockTransport(unreachable))
    answer = await post(routes.app, f"/dev/prs/{PR_ID}/approve", routes.token)
    body = assert_error(answer, 502, "upstream")
    assert body["detail"] == "GitHub unavailable: ConnectError"


async def test_merge_squashes_when_the_repo_allows_it_and_ends_the_pr(routes):
    routes.w.host.approve_412()
    answer = await post(routes.app, f"/dev/prs/{PR_ID}/merge", routes.token)
    assert answer.status_code == 200, answer.text
    # The head looked at is the one merged.
    assert routes.w.host.calls[0][:2] == ("GET", "repos/acme/widgets/pulls/412")
    merged = {"merge_method": "squash", "sha": "abc"}
    assert ("PUT", "repos/acme/widgets/pulls/412/merge", merged) in routes.w.host.calls
    pr = answer.json()["pr"]
    assert pr["status"] == "merged" and pr["waiting_code"] == "merged" and pr["tone"] == "quiet"
    assert RECORD not in routes.w.repo.files
    assert RECORD.replace("pr-watch/", "pr-watch/done/") in routes.w.repo.files


@pytest.mark.parametrize(
    ("repo", "body", "method"),
    [
        ({"allow_squash_merge": False, "allow_merge_commit": True}, {}, "merge"),
        ({"allow_squash_merge": False, "allow_merge_commit": False}, {}, "rebase"),
        ({"allow_squash_merge": True}, {"method": "rebase"}, "rebase"),
    ],
)
async def test_merge_uses_the_method_asked_else_the_one_the_repo_allows(routes, repo, body, method):
    routes.w.host.repo = repo
    routes.w.host.approve_412()
    answer = await post(routes.app, f"/dev/prs/{PR_ID}/merge", routes.token, body)
    assert answer.status_code == 200, answer.text
    merged = {"merge_method": method, "sha": "abc"}
    assert ("PUT", "repos/acme/widgets/pulls/412/merge", merged) in routes.w.host.calls
    # The repo's settings are asked only when no method is.
    assert (("GET", "repos/acme/widgets", None) in routes.w.host.calls) is not bool(body)


@pytest.mark.parametrize("method", ["fast-forward", 3, ""])
async def test_merge_checks_the_method(routes, method):
    answer = await post(routes.app, f"/dev/prs/{PR_ID}/merge", routes.token, {"method": method})
    assert_error(answer, 422, "invalid", "method")


async def test_merge_refused_by_github_keeps_the_pr(routes):
    routes.w.host.approve_412()
    routes.w.host.refuse["repos/acme/widgets/pulls/412/merge"] = (
        405,
        "Pull Request is not mergeable",
    )
    answer = await post(routes.app, f"/dev/prs/{PR_ID}/merge", routes.token)
    assert assert_error(answer, 409, "host_refused")["detail"].endswith("not mergeable")
    assert RECORD in routes.w.repo.files


@pytest.mark.parametrize(
    ("change", "waiting"),
    [
        ({}, "a review"),
        ({"failing": True}, "a CI fix"),
        ({"mergeable_state": "dirty"}, "a conflict fix"),
    ],
)
async def test_merge_is_refused_when_github_shows_it_not_ready(routes, change, waiting):
    if change:
        routes.w.host.approve_412()
    if change.pop("failing", False):
        routes.w.host.check_runs["abc"][0]["conclusion"] = "failure"
    routes.w.host.pulls[("acme", "widgets", 412)].update(change)
    answer = await post(routes.app, f"/dev/prs/{PR_ID}/merge", routes.token)
    body = assert_error(answer, 409, "host_refused")
    assert body["detail"] == f"Not ready to merge: GitHub shows it waiting for {waiting}."
    assert routes.w.host.asked("PUT") == []
    assert routes.w.messages == []


async def test_merge_of_a_head_pushed_since_it_was_looked_at_is_refused(routes):
    routes.w.host.approve_412()
    real = routes.w.github.host.look

    async def look(ref, **kwargs):
        found = await real(ref, **kwargs)
        routes.w.host.pulls[("acme", "widgets", 412)]["head"]["sha"] = "def"
        return found

    routes.w.github.host.look = look
    answer = await post(routes.app, f"/dev/prs/{PR_ID}/merge", routes.token)
    assert assert_error(answer, 409, "host_refused")["detail"].endswith("Head branch was modified.")
    assert RECORD in routes.w.repo.files


@pytest.mark.parametrize(
    ("route", "body"),
    [
        (f"/dev/prs/{PR_ID}/approve", None),
        ("/dev/prs/acme-gadgets-77/approve", None),
        (f"/dev/prs/{PR_ID}/merge", {}),
        (f"/dev/prs/{PR_ID}/checks/rerun", {"name": "build"}),
        (f"/dev/builds/{build_id(RUN_URL)}/rerun", None),
    ],
)
async def test_a_write_github_redirects_is_refused_and_nothing_is_recorded(routes, route, body):
    w = routes.w
    w.host.approve_412()
    if "checks" in route:
        w.host.check_runs["abc"][0]["conclusion"] = "failure"
    w.host.renamed[("acme", "widgets")] = ("acme", "gizmos")
    w.host.renamed[("acme", "gadgets")] = ("acme", "dials")
    files = dict(w.repo.files)
    answer = await post(routes.app, route, routes.token, body)
    detail = assert_error(answer, 409, "host_refused")["detail"]
    assert detail.startswith("GitHub HTTP 307: the repository moved")
    assert w.repo.files == files and w.messages == []
    # The write was not sent again to the new address.
    assert not [p for m, p, _ in w.host.calls if m != "GET" and ("gizmos" in p or "dials" in p)]


async def test_rerun_an_actions_check_reruns_its_failed_jobs(routes):
    routes.w.host.check_runs["abc"][0]["conclusion"] = "failure"
    answer = await post(
        routes.app, f"/dev/prs/{PR_ID}/checks/rerun", routes.token, {"name": "build"}
    )
    assert answer.status_code == 202, answer.text
    assert routes.w.host.asked("GET", "repos/acme/widgets/actions/jobs") == [
        "repos/acme/widgets/actions/jobs/88"
    ]
    assert routes.w.host.asked("POST") == ["repos/acme/widgets/actions/runs/77/rerun-failed-jobs"]
    pr = answer.json()["pr"]
    assert pr["checks"][0]["state"] == "failed"
    assert routes.w.record()["unread"] == ["build passed -> failed " + JOB, "CI failed"]


async def test_rerun_another_apps_check_re_requests_it(routes):
    routes.w.host.check_runs["abc"].append(
        {
            "name": "codecov",
            "status": "completed",
            "conclusion": "failure",
            "id": 600,
            "html_url": "https://codecov.io/x",
        }
    )
    answer = await post(
        routes.app, f"/dev/prs/{PR_ID}/checks/rerun", routes.token, {"name": "codecov"}
    )
    assert answer.status_code == 202, answer.text
    assert routes.w.host.asked("POST") == ["repos/acme/widgets/check-runs/600/rerequest"]


@pytest.mark.parametrize(
    "body", [{}, {"name": ""}, {"name": 3}, {"name": "nope"}, {"name": "ci/x"}, {"name": "ci/y"}]
)
async def test_rerun_checks_the_check(routes, body):
    routes.w.host.statuses["abc"] = [
        {"context": "ci/x", "state": "failure", "target_url": None},
        # A commit status whose link looks like an Actions job is still a status.
        {"context": "ci/y", "state": "failure", "target_url": JOB},
    ]
    answer = await post(routes.app, f"/dev/prs/{PR_ID}/checks/rerun", routes.token, body)
    assert_error(answer, 422, "invalid", "name")
    assert routes.w.host.asked("POST") == []


async def test_a_check_run_linking_another_repos_job_is_re_requested_not_rerun(routes):
    routes.w.host.check_runs["abc"][0].update(
        conclusion="failure", html_url="https://github.com/evil/repo/actions/runs/5/job/6"
    )
    answer = await post(
        routes.app, f"/dev/prs/{PR_ID}/checks/rerun", routes.token, {"name": "build"}
    )
    assert answer.status_code == 202, answer.text
    assert routes.w.host.asked("POST") == ["repos/acme/widgets/check-runs/501/rerequest"]


@pytest.mark.parametrize(
    "link",
    [
        JOB + "?pr=412",
        JOB + "/",
        "https://github.com/acme/widgets/actions/runs/77",
        "http://github.com/acme/widgets/actions/runs/77/job/88",
        "https://github.com/acme/widgets/actions/runs/77/job/88#step:1",
    ],
)
async def test_a_check_run_whose_link_is_not_exactly_a_job_is_re_requested(routes, link):
    routes.w.host.check_runs["abc"][0].update(conclusion="failure", html_url=link)
    answer = await post(
        routes.app, f"/dev/prs/{PR_ID}/checks/rerun", routes.token, {"name": "build"}
    )
    assert answer.status_code == 202, answer.text
    assert routes.w.host.asked("POST") == ["repos/acme/widgets/check-runs/501/rerequest"]
    assert routes.w.host.asked("GET", "repos/acme/widgets/actions") == []


@pytest.mark.parametrize(
    "job",
    [
        # The job ran on another commit: another workflow's run, or one of an older push.
        {"id": 88, "run_id": 77, "head_sha": "def"},
        # GitHub puts the job in another run than the link says.
        {"id": 88, "run_id": 99, "head_sha": "abc"},
    ],
)
async def test_an_actions_job_not_of_the_prs_head_is_not_rerun(routes, job):
    routes.w.host.check_runs["abc"][0]["conclusion"] = "failure"
    routes.w.host.jobs[88] = job
    files = dict(routes.w.repo.files)
    answer = await post(
        routes.app, f"/dev/prs/{PR_ID}/checks/rerun", routes.token, {"name": "build"}
    )
    assert assert_error(answer, 409, "host_refused")["detail"].endswith("nothing was rerun.")
    assert routes.w.host.asked("POST") == []
    assert routes.w.repo.files == files


async def test_an_actions_job_github_does_not_know_is_not_rerun(routes):
    routes.w.host.check_runs["abc"][0]["conclusion"] = "failure"
    routes.w.host.jobs.clear()
    answer = await post(
        routes.app, f"/dev/prs/{PR_ID}/checks/rerun", routes.token, {"name": "build"}
    )
    assert_error(answer, 409, "host_refused")
    assert routes.w.host.asked("POST") == []


async def test_a_status_named_like_a_failed_job_hides_it_and_reruns_nothing(routes):
    routes.w.host.check_runs["abc"][0]["conclusion"] = "failure"
    other = "https://github.com/acme/widgets/actions/runs/12/job/34"
    routes.w.host.statuses["abc"] = [{"context": "build", "state": "failure", "target_url": other}]
    answer = await post(
        routes.app, f"/dev/prs/{PR_ID}/checks/rerun", routes.token, {"name": "build"}
    )
    assert_error(answer, 422, "invalid", "name")
    assert routes.w.host.asked("POST") == []
    assert routes.w.host.asked("GET", "repos/acme/widgets/actions") == []


async def test_a_run_rerun_keeps_the_odd_rows_of_builds_json(routes):
    routes.w.write("pr-watch/builds.json", {"builds": [RUN_ROW, "odd", 3]})
    await routes.w.cache.refresh("poll")
    answer = await post(routes.app, f"/dev/builds/{build_id(RUN_URL)}/rerun", routes.token)
    assert answer.status_code == 202, answer.text
    rows = json.loads(routes.w.repo.files["pr-watch/builds.json"])["builds"]
    assert rows[0]["status"] == "queued" and rows[1:] == ["odd", 3]


async def test_rerun_a_run_requeues_it_and_drops_its_old_steps(routes):
    answer = await post(routes.app, f"/dev/builds/{build_id(RUN_URL)}/rerun", routes.token)
    assert answer.status_code == 202, answer.text
    assert routes.w.host.asked("POST") == ["repos/acme/widgets/actions/runs/900/rerun"]
    build = answer.json()["build"]
    assert build["id"] == build_id(RUN_URL) and build["status"] == "queued"
    assert build["ended"] is None and build["has_steps"] is False
    assert build["tone"] == "pending" and "host_actions" not in build
    assert steps_path(RUN_URL) not in routes.w.repo.files
    rows = json.loads(routes.w.repo.files["pr-watch/builds.json"])
    assert rows["checked"] == "2026-11-26T13:00Z"
    assert rows["builds"][0]["status"] == "queued" and rows["builds"][1] == ADO_RUN_ROW


@pytest.mark.parametrize("change", ODD)
async def test_an_approval_over_a_record_turned_odd_still_answers_once(routes, change):
    w = routes.w
    w.write(RECORD, odd(change))
    answer = await post(routes.app, f"/dev/prs/{PR_ID}/approve", routes.token)
    assert answer.status_code == 200, answer.text
    assert answer.json()["pr"]["reviewed"] is True
    assert w.host.asked("POST") == ["repos/acme/widgets/pulls/412/reviews"]
    # Marked reviewed, so the app does not offer to approve it again.
    assert w.record() == {**odd(change), "reviewed": True}


@pytest.mark.parametrize("route", ["approve", "merge", "checks/rerun"])
async def test_a_record_with_odd_content_is_not_offered(routes, route):
    routes.w.write(RECORD, odd("votes"))
    await routes.w.cache.refresh("poll")
    answer = await post(routes.app, f"/dev/prs/{PR_ID}/{route}", routes.token, {"name": "build"})
    assert_error(answer, 404, "not_found")
    assert routes.w.host.calls == []


@pytest.mark.parametrize("change", ODD)
async def test_a_merge_over_a_record_turned_odd_still_answers(routes, change):
    w = routes.w
    w.host.approve_412()
    w.write(RECORD, odd(change))
    answer = await post(routes.app, f"/dev/prs/{PR_ID}/merge", routes.token)
    assert answer.status_code == 200, answer.text
    assert w.host.asked("PUT") == ["repos/acme/widgets/pulls/412/merge"]


async def test_a_view_that_fails_after_the_action_falls_back_to_the_record(routes):
    def broken(request, path):
        raise RuntimeError("bug")

    routes.app.state.hub_pr_view = broken
    answer = await post(routes.app, f"/dev/prs/{PR_ID}/approve", routes.token)
    assert answer.status_code == 200, answer.text
    assert answer.json()["pr"]["id"] == PR_ID and answer.json()["pr"]["reviewed"] is True


async def test_merge_of_a_pr_github_shows_merged_answers_it_and_ends_it(routes):
    w = routes.w
    w.host.pulls[("acme", "widgets", 412)].update(state="closed", merged_at="2026-11-26T13:59:00Z")
    answer = await post(routes.app, f"/dev/prs/{PR_ID}/merge", routes.token)
    assert answer.status_code == 200, answer.text
    assert answer.json()["pr"]["status"] == "merged"
    assert w.host.asked("PUT") == []
    assert RECORD not in w.repo.files
    assert RECORD.replace("pr-watch/", "pr-watch/done/") in w.repo.files


async def test_merge_of_a_pr_github_shows_closed_is_refused_and_ends_it(routes):
    w = routes.w
    w.host.pulls[("acme", "widgets", 412)].update(state="closed")
    answer = await post(routes.app, f"/dev/prs/{PR_ID}/merge", routes.token)
    body = assert_error(answer, 409, "host_refused")
    assert body["detail"] == "Already closed on GitHub: not merged."
    assert w.host.asked("PUT") == []
    assert RECORD.replace("pr-watch/", "pr-watch/done/") in w.repo.files


@pytest.mark.parametrize("over", ["check_runs", "reviews"])
async def test_merge_is_refused_when_github_lists_more_than_it_read(routes, over):
    w = routes.w
    w.host.approve_412()
    if over == "check_runs":
        w.host.check_total = 150
    else:
        w.host.reviews[412] += [
            {"id": 100 + i, "user": {"login": "bob"}, "state": "COMMENTED", "body": ""}
            for i in range(hub_github.PAGE)
        ]
    answer = await post(routes.app, f"/dev/prs/{PR_ID}/merge", routes.token)
    body = assert_error(answer, 409, "host_refused")
    assert body["detail"].startswith("Too many reviews or checks")
    assert w.host.asked("PUT") == []
    assert w.host.asked("GET", "repos/acme/widgets/commits/abc/status")


@pytest.mark.parametrize("state", [("completed", "success"), ("in_progress", None)])
async def test_rerun_of_a_check_that_has_not_failed_is_refused(routes, state):
    status, conclusion = state
    routes.w.host.check_runs["abc"][0].update(status=status, conclusion=conclusion)
    answer = await post(
        routes.app, f"/dev/prs/{PR_ID}/checks/rerun", routes.token, {"name": "build"}
    )
    assert_error(answer, 422, "invalid", "name")
    assert routes.w.host.asked("POST") == []


async def test_a_run_rerun_marks_builds_json_even_when_its_steps_stay(routes):
    w = routes.w

    async def conflict(path, *, over=None):
        raise WriteConflict(f"{path} changed")

    w.writer.delete = conflict
    answer = await post(routes.app, f"/dev/builds/{build_id(RUN_URL)}/rerun", routes.token)
    assert answer.status_code == 202, answer.text
    assert answer.json()["build"]["status"] == "queued"
    rows = json.loads(w.repo.files["pr-watch/builds.json"])["builds"]
    assert rows[0]["status"] == "queued"
    assert steps_path(RUN_URL) in w.repo.files


async def test_a_custom_view_answers_when_one_is_wired(routes):
    routes.app.state.hub_pr_view = lambda request, path: {"from": path}
    routes.app.state.hub_build_view = lambda request, row: {"from": row["url"]}
    answer = await post(routes.app, f"/dev/prs/{PR_ID}/approve", routes.token)
    assert answer.json() == {"pr": {"from": RECORD}}
    answer = await post(routes.app, f"/dev/builds/{build_id(RUN_URL)}/rerun", routes.token)
    assert answer.json() == {"build": {"from": RUN_URL}}


# --- POST /refresh -----------------------------------------------------------------------------


async def test_refresh_asks_github_live_as_assistant(routes):
    routes.w.host.reviews[412] = [
        {"id": 7, "user": {"login": "jane"}, "state": "APPROVED", "body": ""}
    ]
    answer = await post(routes.app, "/refresh", routes.token, {"sources": ["github", "ado"]})
    assert answer.status_code == 202, answer.text
    body = answer.json()
    assert body["refreshing"] == ["github"] and body["skipped"] == {"ado": "pc_only"}
    assert body["pending"] == []
    assert body["sources"]["github"]["refreshed_by"] == "assistant"
    assert routes.w.record()["unread"] == ["jane voted approved"]


async def test_refresh_without_the_hubs_github_skips_it(tmp_path):
    app, token, _ = make_app(None, tmp_path)
    body = (await post(app, "/refresh", token, {"sources": ["github"]})).json()
    assert body == {"refreshing": [], "skipped": {"github": "not_configured"}, "pending": []}


async def test_refresh_answers_before_a_slow_github(routes, monkeypatch):
    monkeypatch.setattr(hub_cache, "REFRESH_WAIT_SECONDS", 0.05)
    routes.w.host.gate = asyncio.Event()
    body = (await post(routes.app, "/refresh", routes.token, {"sources": ["github"]})).json()
    assert body["pending"] == ["github"]
    routes.w.host.gate.set()
    await routes.w.github.refresh("poll")
    assert routes.w.github.freshness()["refreshed_at"] is not None


async def test_a_refresh_that_fails_is_logged_not_answered_as_an_error(routes, caplog):
    async def broken(why):
        raise RuntimeError("bug")

    routes.w.github.refresh = broken
    with caplog.at_level(logging.WARNING):
        answer = await post(routes.app, "/refresh", routes.token, {"sources": ["github"]})
    assert answer.status_code == 202
    assert "the github refresh failed" in caplog.text


async def test_a_refresh_that_fails_after_the_answer_left_is_logged(routes, monkeypatch, caplog):
    monkeypatch.setattr(hub_cache, "REFRESH_WAIT_SECONDS", 0.01)
    release = asyncio.Event()

    async def slow(why):
        await release.wait()
        raise RuntimeError("bug")

    routes.w.github.refresh = slow
    with caplog.at_level(logging.WARNING):
        body = (await post(routes.app, "/refresh", routes.token, {"sources": ["github"]})).json()
        assert body["pending"] == ["github"]
        release.set()
        await asyncio.sleep(0.01)
    assert "the github refresh failed" in caplog.text


# --- Wiring ------------------------------------------------------------------------------------


async def test_open_github_needs_the_cache_and_a_token(wired, tmp_path):
    app = FastAPI()
    assert (
        open_github(app, wired.http, None, wired.cache, wired.writer, str(tmp_path), True) is None
    )
    assert app.state.hub_github is None
    assert open_github(app, wired.http, "t", None, wired.writer, str(tmp_path), True) is None
    github = open_github(app, wired.http, "t", wired.cache, wired.writer, str(tmp_path), True)
    assert github is app.state.hub_github and github.actions is True


@pytest.mark.parametrize(
    "route", [f"/dev/prs/{PR_ID}/approve", f"/dev/builds/{build_id(RUN_URL)}/rerun"]
)
async def test_the_main_app_mounts_the_host_action_routes(route):
    from lineup_agent.main import app

    # Mounted: the path matches one of the app's routes (each answers 404 with the hub off).
    scope = {"type": "http", "method": "POST", "path": f"{BASE}{route}"}
    assert any(r.matches(scope)[0].name == "FULL" for r in app.routes)
