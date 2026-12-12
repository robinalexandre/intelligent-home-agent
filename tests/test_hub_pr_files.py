"""A GitHub PR's changed files for the app's diff view (hub_pr_files.py, API §7.1)."""

import json
from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
import pytest

from lineup_agent import hub_dev, hub_features, hub_pr_files
from lineup_agent.hub_space import SpaceSettings
from tests.test_hub import assert_error
from tests.test_hub_github import ADO_RECORD, BASE, PR_ID, Wiring, make_app

HEAD = "a" * 40
PATCH = (
    "@@ -1,3 +1,4 @@ def main():\n"
    " import os\n"
    "-x = 1\n"
    "+x = 2\n"
    "+y = '‮hidden'\n"
    " print(x)\n"
    "@@ -20,2 +21,2 @@\n"
    "-a\n"
    "+b\n"
    "\\ No newline at end of file"
)
FILES = [
    {
        "filename": "src/app.py",
        "status": "modified",
        "additions": 3,
        "deletions": 2,
        "patch": PATCH,
    },
    {
        "filename": "docs/new name.md",
        "previous_filename": "docs/old.md",
        "status": "renamed",
        "additions": 0,
        "deletions": 0,
    },
    {"filename": "logo.png", "status": "added", "additions": 0, "deletions": 0},
]


class NoSnapshot:
    sections: dict = {}
    error = None

    async def fresh(self) -> None:
        return None


def serve_files(wired: Wiring, files: list, changed: int | None = None) -> list[str]:
    """GitHub's files of PR 412, page by page; answers the paths asked."""
    pull = wired.host.pulls[("acme", "widgets", 412)]
    pull["head"]["sha"] = HEAD
    pull["changed_files"] = len(files) if changed is None else changed
    asked: list[str] = []
    handle = wired.host.handle

    async def with_files(request: httpx.Request) -> httpx.Response:
        path = request.url.path.strip("/")
        if path == "repos/acme/widgets/pulls/412/files":
            page = int(request.url.params.get("page", "1"))
            asked.append(f"{path}?page={page}")
            return httpx.Response(200, json=files[(page - 1) * 100 : page * 100])
        return await handle(request)

    wired.host.handle = with_files
    return asked


@pytest.fixture
async def routes(tmp_path, monkeypatch):
    monkeypatch.setattr(hub_dev, "utcnow", lambda: datetime(2026, 11, 26, 14, 0, tzinfo=UTC))
    wired = Wiring(tmp_path)
    await wired.cache.refresh("startup")
    app, token, uploader = make_app(wired, tmp_path)
    app.include_router(hub_pr_files.router)
    app.include_router(hub_dev.router)
    app.state.hub_space = SpaceSettings(tmp_path / "hub" / "settings.json", "Europe/Paris")
    app.state.hub_pr_snapshot = NoSnapshot()
    yield SimpleNamespace(app=app, token=token, uploader=uploader, w=wired)
    await wired.http.aclose()


async def get(routes, path: str, token: str | None = None) -> httpx.Response:
    transport = httpx.ASGITransport(app=routes.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://hub") as client:
        return await client.get(
            f"{BASE}{path}", headers={"Authorization": f"Bearer {token or routes.token}"}
        )


async def test_the_files_of_a_pr_come_with_their_hunks_at_the_head_commit(routes):
    serve_files(routes.w, FILES)
    answer = await get(routes, f"/dev/prs/{PR_ID}/files")
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["head"] == HEAD and body["base"] == "main"
    assert body["changed_files"] == 3 and body["truncated"] is False
    code, renamed, picture = body["files"]
    assert code["path"] == "src/app.py" and code["status"] == "modified"
    assert code["no_patch"] is False and code["truncated"] is False
    first, second = code["hunks"]
    assert first == {
        "index": 0,
        "old_start": 1,
        "old_lines": 3,
        "new_start": 1,
        "new_lines": 4,
        "section": "def main():",
        "lines": [" import os", "-x = 1", "+x = 2", "+y = '�hidden'", " print(x)"],
    }
    # A bidirectional override is shown as a mark: what a reader sees is what runs.
    assert second["index"] == 1 and second["new_start"] == 21
    assert second["lines"] == ["-a", "+b", "\\ No newline at end of file"]
    assert renamed["previous_path"] == "docs/old.md" and renamed["hunks"] == []
    assert picture["no_patch"] is True and picture["status"] == "added"


async def test_a_large_pr_reads_three_pages_and_says_it_is_cut(routes):
    many = [{**FILES[0], "filename": f"f{i}.py"} for i in range(350)]
    asked = serve_files(routes.w, many, changed=350)
    body = (await get(routes, f"/dev/prs/{PR_ID}/files")).json()
    assert len(body["files"]) == 300 and body["truncated"] is True
    assert [a.rpartition("=")[2] for a in asked] == ["1", "2", "3"]
    # Past the lines budget, a file's hunks are left out and it says so.
    lines = sum(len(h["lines"]) for f in body["files"] for h in f["hunks"])
    assert lines <= hub_pr_files.LINES_TOTAL


async def test_a_file_cut_at_its_lines_budget_says_so():
    patch = "@@ -1,1 +1,3 @@\n+a\n+b\n+c\n@@ -9 +11 @@\n+d"
    hunks, used, cut = hub_pr_files.hunks_of(patch, 2)
    assert used == 2 and cut is True and hunks[0]["lines"] == ["+a", "+b"]
    assert hunks[0]["old_lines"] == 1
    hunks, _, cut = hub_pr_files.hunks_of(patch, 10)
    assert cut is False and hunks[1]["old_lines"] == 1 and hunks[1]["new_start"] == 11


async def test_the_same_head_is_read_once_in_a_while(routes):
    asked = serve_files(routes.w, FILES)
    for _ in range(2):
        assert (await get(routes, f"/dev/prs/{PR_ID}/files")).status_code == 200
    assert len(asked) == 1
    # A push makes another head: its files are read again.
    routes.w.host.pulls[("acme", "widgets", 412)]["head"]["sha"] = "b" * 40
    body = (await get(routes, f"/dev/prs/{PR_ID}/files")).json()
    assert body["head"] == "b" * 40 and len(asked) == 2


async def test_an_azure_devops_pr_or_an_unknown_one_is_refused(routes):
    serve_files(routes.w, FILES)
    ado = ADO_RECORD.removeprefix("pr-watch/").removesuffix(".json")
    assert_error(await get(routes, f"/dev/prs/{ado}/files"), 409, "not_github")
    assert_error(await get(routes, "/dev/prs/widgets-1-00000000/files"), 404, "not_found")


async def test_github_refusing_or_down_is_said(routes):
    serve_files(routes.w, FILES)
    routes.w.host.refuse["repos/acme/widgets/pulls/412!"] = (404, "Not Found")
    assert_error(await get(routes, f"/dev/prs/{PR_ID}/files"), 409, "host_refused")
    routes.w.host.refuse.clear()
    routes.w.host.down = True
    assert_error(await get(routes, f"/dev/prs/{PR_ID}/files"), 502, "upstream")


async def test_no_github_token_means_disabled_and_only_an_app_reads(routes):
    serve_files(routes.w, FILES)
    assert_error(await get(routes, f"/dev/prs/{PR_ID}/files", routes.uploader), 403, "forbidden")
    routes.app.state.hub_github = None
    assert_error(await get(routes, f"/dev/prs/{PR_ID}/files"), 503, "disabled")


def test_the_feature_comes_with_the_dev_activity_and_the_main_app_mounts_the_route():
    from lineup_agent.main import app

    dev = next(f for f in hub_features.FEATURES if f.name == "dev")
    assert "dev_pr_files" in dev.names
    scope = {"type": "http", "method": "GET", "path": f"{BASE}/dev/prs/{PR_ID}/files"}
    assert any(r.matches(scope)[0].name == "FULL" for r in app.routes)


def test_a_file_github_lists_oddly_is_left_out():
    assert hub_pr_files.file_of({"status": "added"}, 10) == (None, 0)
    shown, _ = hub_pr_files.file_of({"filename": "a", "status": "weird", "patch": None}, 10)
    assert shown is not None and shown["status"] == "changed" and shown["no_patch"] is True
    assert json.dumps(shown)
