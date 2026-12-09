"""The provider adapters (dev_providers.py) against recorded answers of GitHub, GitLab and
Azure DevOps (tests/fixtures/dev_providers): sign-in, who the token is, the repositories,
and what the followed ones hold, in pr-watch's row shapes. No network: respx answers."""

import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
import respx

from lineup_agent import dev_providers, hub_prs
from lineup_agent.dev_providers import (
    AzureDevOps,
    GitHub,
    GitLab,
    Granted,
    ProviderDown,
    ProviderRefused,
)

FIXTURES = Path(__file__).parent / "fixtures" / "dev_providers"
NOW = datetime(2026, 12, 9, 9, 0, tzinfo=UTC)


def answers(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text())


GH, GL, ADO = answers("github"), answers("gitlab"), answers("ado")


@pytest.fixture
async def http():
    async with httpx.AsyncClient() as client:
        yield client


# --- GitHub ------------------------------------------------------------------------------------


@respx.mock
async def test_github_says_whose_token_and_lists_repos_live_first(http):
    me = respx.get("https://api.github.com/user").mock(
        return_value=httpx.Response(200, json=GH["user"])
    )
    respx.get(url__startswith="https://api.github.com/user/repos").mock(
        return_value=httpx.Response(200, json=GH["user_repos"])
    )
    github = GitHub(http, token="t-read")

    assert await github.whoami() == "sam"
    assert me.calls.last.request.headers["Authorization"] == "Bearer t-read"
    repos = await github.repos()
    assert [r.path for r in repos] == ["acme/widgets", "acme/gears", "sam/old-notes"]
    assert repos[0].private and repos[0].description == "Widgets for everyone"
    assert repos[-1].archived
    assert [r.path for r in await github.repos("gear")] == ["acme/gears"]


@respx.mock
async def test_github_enterprise_uses_its_own_api_and_device_urls(http):
    respx.get("https://git.example.com/api/v3/user").mock(
        return_value=httpx.Response(200, json=GH["user"])
    )
    start = respx.post("https://git.example.com/login/device/code").mock(
        return_value=httpx.Response(200, json=GH["device_code"])
    )
    github = GitHub(http, host="git.example.com", token="t")
    assert await github.whoami() == "sam"
    code = await github.start_device("client-1", write=False)
    assert code.user_code == "WDJB-MJHT" and code.interval == 5
    sent = start.calls.last.request.content.decode()
    assert "client_id=client-1" in sent and "scope=repo+read%3Aorg+read%3Auser" in sent


@respx.mock
async def test_the_device_flow_waits_slows_down_and_gives_the_token(http):
    route = respx.post("https://github.com/login/oauth/access_token")
    route.side_effect = [
        httpx.Response(200, json=GH["token_pending"]),
        httpx.Response(200, json=GH["token_slow_down"]),
        httpx.Response(200, json=GH["token_denied"]),
        httpx.Response(200, json=GH["token_granted"]),
    ]
    github = GitHub(http)
    assert await github.poll_device("c", "d") == "authorization_pending"
    assert await github.poll_device("c", "d") == "slow_down"
    assert await github.poll_device("c", "d") == "access_denied"
    granted = await github.poll_device("c", "d")
    assert isinstance(granted, Granted)
    assert granted.token == "example-oauth-token-0001"
    assert granted.scopes == ("repo", "read:org", "read:user")


async def test_write_scopes_are_asked_only_with_the_opt_in():
    for cls in (GitHub, GitLab):
        assert set(cls.write_scopes).isdisjoint(cls(None).scopes(write=False))  # type: ignore[arg-type]
        assert set(cls.write_scopes) <= set(cls(None).scopes(write=True))  # type: ignore[arg-type]
    assert GitLab.read_scopes == ("read_api", "read_user")


@respx.mock
async def test_a_refused_token_and_a_down_host_are_told_apart(http):
    respx.get("https://api.github.com/user").mock(return_value=httpx.Response(401))
    with pytest.raises(ProviderRefused) as refused:
        await GitHub(http, token="bad").whoami()
    assert refused.value.status == 401
    respx.get("https://gitlab.com/api/v4/user").mock(return_value=httpx.Response(503))
    with pytest.raises(ProviderDown):
        await GitLab(http, token="t").whoami()
    respx.get("https://dev.azure.com/contoso/_apis/connectionData").mock(
        return_value=httpx.Response(302, headers={"Location": "https://login.example.com"})
    )
    with pytest.raises(ProviderRefused):
        await AzureDevOps(http, token="bad", org="contoso").whoami()


def test_github_paths_of_links():
    github = GitHub(None)  # type: ignore[arg-type]
    assert github.path_of("https://github.com/acme/widgets/pull/4") == "acme/widgets"
    assert github.path_of("https://github.com/acme/widgets/actions/runs/1") == "acme/widgets"
    assert github.path_of("https://gitlab.com/acme/widgets/-/merge_requests/1") is None


# --- GitLab ------------------------------------------------------------------------------------


@respx.mock
async def test_gitlab_lists_projects_with_its_search(http):
    projects = respx.get(url__startswith="https://gitlab.com/api/v4/projects").mock(
        return_value=httpx.Response(200, json=GL["projects"])
    )
    repos = await GitLab(http, token="t").repos("widgets")
    assert [r.path for r in repos] == ["acme/platform/widgets"]
    assert "search=widgets" in str(projects.calls.last.request.url)
    assert "membership=true" in str(projects.calls.last.request.url)


@respx.mock
async def test_gitlab_device_flow_and_refresh(http):
    respx.post("https://gitlab.com/oauth/authorize_device").mock(
        return_value=httpx.Response(200, json=GL["device_code"])
    )
    token = respx.post("https://gitlab.com/oauth/token")
    token.side_effect = [
        httpx.Response(400, json={"error": "authorization_pending"}),
        httpx.Response(200, json=GL["token_granted"]),
        httpx.Response(200, json=GL["token_refreshed"]),
    ]
    gitlab = GitLab(http)
    code = await gitlab.start_device("app-1", write=True)
    assert code.verification_uri_complete.endswith("user_code=0A44L90H")
    assert await gitlab.poll_device("app-1", code.device_code) == "authorization_pending"
    granted = await gitlab.poll_device("app-1", code.device_code)
    assert isinstance(granted, Granted)
    assert granted.refresh == "glrt-example-refresh-0001" and granted.expires_at
    renewed = await gitlab.refresh("app-1", granted.refresh)
    assert renewed is not None and renewed.token == "glat-example-access-0002"
    assert "grant_type=refresh_token" in token.calls.last.request.content.decode()


@respx.mock
async def test_gitlab_activity_reads_only_what_is_followed(http):
    def answer(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "scope=created_by_me" in url:
            return httpx.Response(200, json=GL["my_merge_requests"])
        if "reviewer_username=sam" in url:
            return httpx.Response(200, json=GL["review_requests"])
        if "/issues?" in url:
            return httpx.Response(200, json=GL["issues"])
        if "/pipelines?" in url:
            return httpx.Response(200, json=GL["pipelines"])
        return httpx.Response(404)

    route = respx.get(url__startswith="https://gitlab.com/api/v4/").mock(side_effect=answer)
    followed = {"acme/platform/widgets": {"prs", "ci", "issues"}, "acme/gears": {"prs"}}
    found = await GitLab(http, token="t").activity("sam", followed, 20, NOW)

    url = "https://gitlab.com/acme/platform/widgets/-/merge_requests/7"
    assert list(found.prs) == [url]
    assert found.prs[url]["status"] == "open" and found.prs[url]["target"] == "main"
    assert hub_prs.is_seen(found.prs[url])
    assert [r["number"] for r in found.reviews] == ["9"]  # the draft is left out
    assert all(hub_prs.is_review(r) for r in found.reviews)
    assert [i["title"] for i in found.issues] == ["Widgets squeak"]
    assert all(hub_prs.is_issue(i) for i in found.issues)
    assert [(b["number"], b["status"]) for b in found.builds] == [
        ("9001", "failed"),
        ("9002", "running"),
    ]
    assert all(hub_prs.is_build(b) for b in found.builds)
    # Pipelines only of the repositories followed for their runs.
    asked = [str(c.request.url) for c in route.calls]
    assert not any("acme%2Fgears/pipelines" in u for u in asked)


@respx.mock
async def test_a_merge_request_that_left_the_open_list_is_asked_alone(http):
    respx.get("https://gitlab.com/api/v4/projects/acme%2Fplatform%2Fwidgets/merge_requests/7").mock(
        return_value=httpx.Response(200, json=GL["merged_mr"])
    )
    seen = await GitLab(http, token="t").pull(
        "https://gitlab.com/acme/platform/widgets/-/merge_requests/7"
    )
    assert seen is not None and seen["status"] == "merged"
    assert seen["checks"]["pipeline"]["state"] == "succeeded"


def test_gitlab_links_are_a_host_of_their_own():
    url = "https://git.example.com/acme/platform/widgets/-/merge_requests/7"
    assert hub_prs.host_of(url) == "gitlab"
    assert hub_prs.record_name(url).startswith("widgets-7-")
    assert hub_prs.place_id(url) == "acme-platform-widgets-mr-7"
    assert GitLab(None, host="git.example.com").path_of(url) == "acme/platform/widgets"  # type: ignore[arg-type]


# --- Azure DevOps ------------------------------------------------------------------------------


@respx.mock
async def test_ado_whoami_repos_and_basic_auth(http):
    connection = respx.get("https://dev.azure.com/contoso/_apis/connectionData").mock(
        return_value=httpx.Response(200, json=ADO["connection"])
    )
    respx.get(url__startswith="https://dev.azure.com/contoso/_apis/git/repositories").mock(
        return_value=httpx.Response(200, json=ADO["repositories"])
    )
    ado = AzureDevOps(http, token="pat", org="contoso")
    assert await ado.whoami() == "6f1c2d3e-0000-4000-8000-000000000042"
    assert connection.calls.last.request.headers["Authorization"] == "Basic OnBhdA=="
    assert [r.path for r in await ado.repos()] == ["contoso/Shop/widgets"]


@respx.mock
async def test_ado_refuses_a_sign_in_page_for_a_bad_token(http):
    # A token Azure DevOps does not take is answered with its sign-in page, as 203.
    respx.get("https://dev.azure.com/contoso/_apis/connectionData").mock(
        return_value=httpx.Response(203, text="<html>Sign in</html>")
    )
    with pytest.raises(ProviderRefused):
        await AzureDevOps(http, token="pat", org="contoso").whoami()


@respx.mock
async def test_ado_activity_in_pr_watch_shapes(http):
    me = "6f1c2d3e-0000-4000-8000-000000000042"

    def answer(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "creatorId" in url:
            return httpx.Response(200, json=ADO["my_pull_requests"])
        if "reviewerId" in url:
            return httpx.Response(200, json=ADO["review_requests"])
        if "/_apis/build/builds" in url:
            return httpx.Response(200, json=ADO["builds"])
        return httpx.Response(404)

    respx.get(url__startswith="https://dev.azure.com/contoso/").mock(side_effect=answer)
    found = await AzureDevOps(http, token="pat", org="contoso").activity(
        me, {"contoso/Shop/widgets": {"prs", "ci"}}, 20, NOW
    )
    url = "https://dev.azure.com/contoso/Shop/_git/widgets/pullrequest/77"
    assert list(found.prs) == [url]
    seen = found.prs[url]
    assert seen["votes"] == {"Jo": "approved"} and seen["conflicts"] is True
    assert hub_prs.is_seen(seen) and hub_prs.host_of(url) == "ado"
    assert [r["number"] for r in found.reviews] == ["78"]
    assert [(b["number"], b["status"]) for b in found.builds] == [("20261209.1", "failed")]
    assert dev_providers.ado_path(found.builds[0]["url"], found.builds[0]) == (
        "contoso/Shop/widgets"
    )


def test_hosts_are_cleaned_and_odd_ones_refused():
    assert dev_providers.clean_host("https://GitLab.Example.com/", "gitlab.com") == (
        "gitlab.example.com"
    )
    assert dev_providers.clean_host("", "gitlab.com") == "gitlab.com"
    for bad in ("http://gitlab.example.com", "not a host", "localhost"):
        with pytest.raises(ValueError):
            dev_providers.clean_host(bad, "gitlab.com")
    with pytest.raises(ValueError):
        dev_providers.valid_org("../contoso")


def test_every_provider_describes_itself_and_later_ones_are_named():
    described = [cls.describe(client_id=False) for cls in dev_providers.PROVIDERS.values()]
    assert [d["kind"] for d in described] == ["github", "gitlab", "ado"]
    assert all(not d["device_flow"] for d in described)
    assert GitHub.describe(client_id=True)["device_flow"] is True
    assert AzureDevOps.describe(client_id=True)["device_flow"] is False
    assert dev_providers.LATER == ("bitbucket", "gitea")
