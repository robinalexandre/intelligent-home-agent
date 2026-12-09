"""The followed repositories (followed_repos.py): what the filter lets through, pausing, the
migration of an older setup, and the tokens kept apart from what the apps are served; and
the server's own reads of GitLab and Azure DevOps (dev_provider_sync.py)."""

import json
import os
import stat
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
import respx

from lineup_agent import hub_prs
from lineup_agent.dev_provider_sync import ProviderSync
from lineup_agent.dev_providers import Granted
from lineup_agent.followed_repos import (
    LIST_FILE,
    TOKENS_FILE,
    FollowedRepos,
    ado_orgs,
    repo_id,
)
from lineup_agent.hub_push import IssueView, PrView, RunView, World, followed_only

GH_PR = "https://github.com/acme/widgets/pull/4"
GH_OTHER = "https://github.com/acme/gears/pull/2"
ADO_PR = "https://dev.azure.com/contoso/Shop/_git/widgets/pullrequest/77"
GL_MR = "https://gitlab.com/acme/platform/widgets/-/merge_requests/7"
NOW = datetime(2026, 12, 9, 9, 0, tzinfo=UTC)
FIXTURES = Path(__file__).parent / "fixtures" / "dev_providers"


def store_in(tmp_path: Path) -> FollowedRepos:
    store = FollowedRepos(tmp_path, clock=lambda: NOW)
    store.load()
    return store


def test_a_host_no_account_covers_is_not_filtered(tmp_path):
    store = store_in(tmp_path)
    assert store.allows(GH_PR, "prs") and store.allows(ADO_PR, "ci", {"repo": "widgets"})
    assert store.allows_github("acme/widgets", "jobs")


def test_a_new_account_follows_only_what_is_ticked_and_for_what(tmp_path):
    store = store_in(tmp_path)
    account = store.add_account("github", auth="token")
    store.follow(account["id"], "acme/widgets", "https://github.com/acme/widgets")
    assert store.allows(GH_PR, "prs") and store.allows(GH_PR, "ci")
    assert not store.allows(GH_PR, "jobs") and not store.allows(GH_PR, "security")
    assert not store.allows(GH_OTHER, "prs")
    store.follow(account["id"], "acme/widgets", "", follow=["prs", "jobs"])
    assert store.allows_github("acme/widgets", "jobs") and not store.allows(GH_PR, "ci")


def test_pause_per_repository_and_per_account(tmp_path):
    store = store_in(tmp_path)
    account = store.add_account("github", auth="token")
    entry = store.follow(account["id"], "acme/widgets", "https://github.com/acme/widgets")
    store.update_repo(entry["id"], paused=True)
    assert not store.allows(GH_PR, "prs")
    assert store.repo_json(entry)["paused"] is True
    store.update_repo(entry["id"], paused=False)
    store.update_account(account["id"], paused=True)
    assert not store.allows(GH_PR, "prs")
    assert store.followed(account["id"]) == {}
    assert store.repo_json(entry)["paused"] is True
    store.update_account(account["id"], paused=False)
    assert store.allows(GH_PR, "prs")


def test_everything_follows_all_but_what_is_listed_otherwise(tmp_path):
    store = store_in(tmp_path)
    account = store.add_account("github", auth="server", everything=True)
    assert store.allows(GH_OTHER, "jobs")
    store.follow(account["id"], "acme/gears", "", follow=[])
    assert not store.allows(GH_OTHER, "prs") and store.allows(GH_PR, "prs")


def test_azure_devops_accounts_are_told_apart_by_org(tmp_path):
    store = store_in(tmp_path)
    contoso = store.add_account("ado", org="contoso", auth="computers")
    store.add_account("ado", org="fabrikam", auth="computers", everything=True)
    store.follow(contoso["id"], "contoso/Shop/widgets", "")
    assert store.allows(ADO_PR, "prs")
    other = "https://dev.azure.com/contoso/Shop/_git/legacy/pullrequest/1"
    assert not store.allows(other, "prs")
    run = "https://dev.azure.com/contoso/Shop/_build/results?buildId=3001"
    assert store.allows(run, "ci", {"repo": "widgets"})
    assert not store.allows(run, "ci", {"repo": "legacy"})
    assert store.allows("https://dev.azure.com/fabrikam/X/_git/y/pullrequest/2", "prs")


def test_tokens_live_apart_readable_by_the_server_only(tmp_path):
    store = store_in(tmp_path)
    account = store.add_account("gitlab", auth="device")
    store.set_token(account["id"], Granted("glat-secret-1", ("read_api",), "glrt-secret-2", "x"))
    store.set_device(account["id"], {"device_code": "device-secret-3"})
    listed = (tmp_path / LIST_FILE).read_text()
    for secret in ("glat-secret-1", "glrt-secret-2", "device-secret-3"):
        assert secret not in listed
        assert secret not in json.dumps(store.account_json(account))
    assert "glat-secret-1" in (tmp_path / TOKENS_FILE).read_text()
    for name in (LIST_FILE, TOKENS_FILE):
        assert stat.S_IMODE(os.stat(tmp_path / name).st_mode) == 0o600
    again = store_in(tmp_path)
    assert again.token(account["id"]) == "glat-secret-1"
    assert again.account_json(again.account(account["id"]))["scopes"] == ["read_api"]
    again.remove_account(account["id"])
    assert "glat-secret-1" not in (tmp_path / TOKENS_FILE).read_text()


def test_the_migration_keeps_everything_an_older_setup_showed(tmp_path):
    store = store_in(tmp_path)
    assert store.migrate(True, True, {"contoso", "../bad"})
    github = store.account_for("github")
    assert github["auth"] == "server" and github["everything"] and github["write"]
    assert [a["id"] for a in store.accounts] == ["github-github.com", "ado-contoso"]
    assert store.allows(GH_OTHER, "jobs") and store.allows(ADO_PR, "prs")
    assert not store.migrate(True, False, set())  # once only
    added = store.seed([(GH_PR, None), (ADO_PR, None), (GH_PR, None), (GL_MR, None)])
    assert added == 2
    paths = sorted(r["path"] for r in store.repos)
    assert paths == ["acme/widgets", "contoso/Shop/widgets"]
    assert all(set(r["follow"]) == {"prs", "ci", "issues", "security", "jobs"} for r in store.repos)
    assert store.seed([(GH_OTHER, None)]) == 0


def test_a_server_without_github_token_migrates_to_nothing(tmp_path):
    store = store_in(tmp_path)
    store.migrate(False, False, set())
    assert store.accounts == [] and store.migrated
    assert store.allows(GH_PR, "prs")


def test_a_removed_account_leaves_its_host_unfollowed_until_added_again(tmp_path):
    store = store_in(tmp_path)
    store.migrate(True, False, {"contoso"})
    store.remove_account("github-github.com")
    assert not store.allows(GH_PR, "prs") and store.allows(ADO_PR, "prs")
    store.remove_account("ado-contoso")
    assert not store_in(tmp_path).allows(ADO_PR, "prs")
    assert store.allows("https://dev.azure.com/fabrikam/X/_git/y/pullrequest/2", "prs")
    store.add_account("github", auth="token", everything=True)
    assert store.allows(GH_PR, "prs") and store.removed == ["ado-contoso"]


def test_ado_orgs_come_from_records_and_config():
    assert ado_orgs([ADO_PR, GH_PR], {"azureOrgs": ["fabrikam", 3]}) == {"contoso", "fabrikam"}


def test_pushes_skip_what_is_not_followed(tmp_path):
    store = store_in(tmp_path)
    account = store.add_account("github", auth="token")
    store.follow(account["id"], "acme/widgets", "", follow=["prs"])

    def pr(url: str) -> PrView:
        return PrView(**{**{f: None for f in PrView.__dataclass_fields__}, "id": url, "url": url})

    world = World(
        prs={"a": pr(GH_PR), "b": pr(GH_OTHER)},
        reviews={GH_OTHER: {"url": GH_OTHER}},
        runs={
            "r": RunView(
                "r",
                "https://github.com/acme/widgets/actions/runs/1",
                "widgets",
                "ci",
                "main",
                True,
                "",
                True,
                False,
            )
        },
        issues={
            "i": IssueView("i", "https://github.com/acme/widgets/issues/3", "widgets", "3", "t", ())
        },
    )
    kept = followed_only(world, store.allows)
    assert list(kept.prs) == ["a"] and kept.reviews == {}
    assert kept.runs == {} and kept.issues == {}


# --- The server's reads of GitLab and Azure DevOps -----------------------------------------------


def gitlab_answers() -> dict:
    return json.loads((FIXTURES / "gitlab.json").read_text())


@pytest.fixture
async def http():
    async with httpx.AsyncClient() as client:
        yield client


def gitlab_store(tmp_path: Path) -> FollowedRepos:
    store = store_in(tmp_path)
    account = store.add_account("gitlab", auth="token")
    store.set_token(account["id"], "glpat-fake")
    store.follow(account["id"], "acme/platform/widgets", "https://gitlab.com/acme/platform/widgets")
    return store


def mock_gitlab(gl: dict, merged: bool = False):
    def answer(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/user"):
            return httpx.Response(200, json=gl["user"])
        if "scope=created_by_me" in url:
            return httpx.Response(200, json=[] if merged else gl["my_merge_requests"])
        if "reviewer_username" in url:
            return httpx.Response(200, json=gl["review_requests"])
        if "/issues?" in url:
            return httpx.Response(200, json=gl["issues"])
        if "/pipelines?" in url:
            return httpx.Response(200, json=gl["pipelines"])
        if url.endswith("/merge_requests/7"):
            return httpx.Response(200, json=gl["merged_mr"])
        return httpx.Response(404)

    return respx.get(url__startswith="https://gitlab.com/api/v4/").mock(side_effect=answer)


@respx.mock
async def test_the_sync_makes_a_gitlab_section_and_records_of_its_own(tmp_path, http):
    gl = gitlab_answers()
    store = gitlab_store(tmp_path)
    mock_gitlab(gl)
    sync = ProviderSync(store, http, tmp_path / "sync.json", clock=lambda: NOW)
    assert await sync.run()
    section = sync.sections["gitlab"]
    assert section["by"] == "assistant"
    assert [r["number"] for r in section["reviews"]] == ["9"]
    assert len(section["builds"]) == 2 and len(section["issues"]) == 1
    [(name, record)] = sync.records.items()
    assert record["url"] == GL_MR and hub_prs.is_record(record)
    # Read back from its file, as after a restart.
    again = ProviderSync(store, http, tmp_path / "sync.json")
    again.load()
    assert list(again.records) == [name] and again.sections["gitlab"]["reviews"]
    # Merged since: asked alone, moved to the recent ones.
    respx.reset()
    mock_gitlab(gl, merged=True)
    await sync.run()
    assert sync.records == {} and sync.done[name]["seen"]["status"] == "merged"


@respx.mock
async def test_nothing_is_asked_while_off_paused_or_unfollowed(tmp_path, http):
    store = gitlab_store(tmp_path)
    route = mock_gitlab(gitlab_answers())
    off = ProviderSync(store, http, tmp_path / "a.json", is_off=lambda: True)
    assert not await off.run() and not route.called
    account = store.account_for("gitlab")
    store.update_account(account["id"], paused=True)
    sync = ProviderSync(store, http, tmp_path / "b.json")
    assert not await sync.run() and not route.called
    store.update_account(account["id"], paused=False)
    store.update_repo(store.repos[0]["id"], paused=True)
    await sync.run()
    assert not route.called and sync.sections == {}


@respx.mock
async def test_a_stopped_merge_request_is_not_tracked_again(tmp_path, http):
    store = gitlab_store(tmp_path)
    mock_gitlab(gitlab_answers())
    sync = ProviderSync(store, http, tmp_path / "s.json", clock=lambda: NOW)
    await sync.run()
    [name] = sync.records
    assert sync.end(name, "2026-12-09T09:00Z", by_user=True)
    await sync.run()
    assert sync.records == {} and sync.done[name][hub_prs.ENDED_BY_USER]


@respx.mock
async def test_an_expiring_gitlab_sign_in_is_renewed_first(tmp_path, http):
    gl = gitlab_answers()
    store = store_in(tmp_path)
    account = store.add_account("gitlab", auth="device")
    store.set_token(account["id"], Granted("old", (), "glrt-1", "2026-12-09T09:02Z"))
    store.follow(account["id"], "acme/platform/widgets", "")
    respx.post("https://gitlab.com/oauth/token").mock(
        return_value=httpx.Response(200, json=gl["token_refreshed"])
    )
    calls = mock_gitlab(gl)
    sync = ProviderSync(
        store,
        http,
        tmp_path / "s.json",
        client_ids=lambda: {"gitlab.com": "app"},
        clock=lambda: NOW,
    )
    await sync.run()
    assert store.token(account["id"]) == "glat-example-access-0002"
    assert calls.calls.last.request.headers["Authorization"] == "Bearer glat-example-access-0002"


def test_repo_ids_are_stable_and_case_blind():
    assert repo_id("github-github.com", "Acme/Widgets") == repo_id(
        "github-github.com", "acme/widgets"
    )
