"""What reads the followed repositories besides the dev view: GitHub's poll, the coding jobs,
the security watch and the pull requests tool (docs/dev-activity.md)."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from test_hub_github_sync import INVOLVED_URL, MINE_URL, Wiring

from lineup_agent.followed_repos import FollowedRepos
from lineup_agent.hub_github import record_name
from lineup_agent.jobs import JobRunner
from lineup_agent.tools.base import ToolError
from lineup_agent.tools.vulnerabilities import _owned_repo


def followed(tmp_path: Path, *repos: str, everything: bool = False, **follow) -> FollowedRepos:
    store = FollowedRepos(tmp_path / "followed")
    store.load()
    account = store.add_account("github", auth="server", everything=everything)
    for repo in repos:
        store.follow(account["id"], repo, f"https://github.com/{repo}", **follow)
    return store


@pytest.fixture
async def wired(tmp_path):
    wiring = Wiring(tmp_path)
    await wiring.cache.refresh("startup")
    yield wiring
    await wiring.http.aclose()


async def test_the_poll_tracks_only_prs_of_followed_repositories(wired, tmp_path):
    wired.sync.followed = followed(tmp_path, "acme/widgets")
    written = await wired.github.refresh("poll")
    assert written == [f"pr-watch/{record_name(MINE_URL)}"]
    assert not [p for p in wired.repo.files if record_name(INVOLVED_URL) in p]


async def test_a_paused_account_or_the_dev_activity_off_asks_github_nothing(wired, tmp_path):
    store = followed(tmp_path, "acme/widgets")
    wired.sync.followed = store
    store.update_account("github-github.com", paused=True)
    assert await wired.github.refresh("poll") == []
    assert wired.host.got() == []
    store.update_account("github-github.com", paused=False)
    wired.sync.is_off = lambda: True
    assert await wired.github.refresh("poll") == []
    assert wired.host.got() == []


async def test_a_removed_github_account_asks_github_nothing(wired, tmp_path):
    store = followed(tmp_path, "acme/widgets")
    store.remove_account("github-github.com")
    wired.sync.followed = store
    assert await wired.github.refresh("poll") == []
    assert wired.host.got() == []


async def test_runs_are_read_for_the_repositories_followed_for_them(wired, tmp_path):
    wired.sync.followed = followed(tmp_path, "acme/gears", follow=["ci"])
    await wired.github.refresh("poll")
    asked = wired.host.got()
    assert any(p.startswith("repos/acme/gears/actions/runs") for p in asked)
    assert not any(p.startswith("repos/acme/widgets/actions/runs") for p in asked)


def runner_with(store: FollowedRepos | None) -> JobRunner:
    runner = JobRunner.__new__(JobRunner)
    runner.followed = store
    return runner


async def test_a_coding_job_runs_only_where_jobs_are_allowed(tmp_path):
    store = followed(tmp_path, "acme/widgets", follow=["prs", "jobs"])
    store.follow("github-github.com", "acme/gears", "", follow=["prs", "security"])
    runner = runner_with(store)
    with pytest.raises(ToolError, match="not allowed on acme/gears"):
        await runner.start("t", "r", "acme/gears")
    with pytest.raises(ToolError, match="not allowed on acme/elsewhere"):
        await runner.start("t", "r", "acme/elsewhere")
    # The security watch's upgrade runs under the repository's security follow.
    with pytest.raises(Exception) as other:
        await runner.start("t", "r", "acme/gears", followed_for="security")
    assert not isinstance(other.value, ToolError)


async def test_the_security_watch_checks_only_followed_repositories(tmp_path):
    async def owned():
        return [{"repo": "acme/widgets"}, {"repo": "acme/gears"}]

    vulns = SimpleNamespace(repos=SimpleNamespace(owned=owned), followed=None)
    assert await _owned_repo(vulns, {"repo": "acme/gears"}) == "acme/gears"
    vulns.followed = followed(tmp_path, "acme/widgets", follow=["security"])
    assert await _owned_repo(vulns, {"repo": "acme/widgets"}) == "acme/widgets"
    with pytest.raises(ToolError, match="security watch"):
        await _owned_repo(vulns, {"repo": "acme/gears"})


async def test_the_pull_requests_tool_lists_only_followed_ones(tmp_path):
    from lineup_agent.tools.github import build_github_tools

    class Search:
        followed = followed(tmp_path, "acme/widgets")

        async def search_pull_requests(self, query):
            items = [
                {
                    "html_url": "https://github.com/acme/widgets/pull/1",
                    "repository_url": "https://api.github.com/repos/acme/widgets",
                    "title": "a",
                    "created_at": "2026-12-01T00:00:00Z",
                },
                {
                    "html_url": "https://github.com/acme/gears/pull/2",
                    "repository_url": "https://api.github.com/repos/acme/gears",
                    "title": "b",
                    "created_at": "2026-12-01T00:00:00Z",
                },
            ]
            return {"total_count": 2, "items": items}

    (tool,) = build_github_tools(Search())  # type: ignore[arg-type]
    found = await tool.handler({}, None)
    for group in found.values():
        assert group["count"] == 1
        assert [pr["repo"] for pr in group["pull_requests"]] == ["acme/widgets"]
