"""The followed repositories in the app (docs/hub-api.md §29): accounts and their sign-in,
the repositories they reach, what is followed; no answer ever holds a token. And the dev
activity (§7) filtered by them, with the PRs the server reads itself beside the others."""

import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import respx
from fastapi import FastAPI
from pydantic import SecretStr
from test_hub_autonomy import _pair, assert_error

from lineup_agent import dev_providers, hub_dev, hub_repos
from lineup_agent.dev_provider_sync import ProviderSync
from lineup_agent.followed_repos import FollowedRepos
from lineup_agent.hub import install
from lineup_agent.hub_store import HubStore
from tests.test_hub_dev import Clock, Repo, make_hub, sample_files

BASE = "/hub/v1"
FIXTURES = Path(__file__).parent / "fixtures" / "dev_providers"
GH = json.loads((FIXTURES / "github.json").read_text())
GL = json.loads((FIXTURES / "gitlab.json").read_text())
SECRETS = ("ghp-typed-secret", "example-oauth-token-0001", "example-device-code-0001")


def settings(**changes):
    base = {
        "github_token": None,
        "github_oauth_client_id": None,
        "gitlab_oauth_client_id": None,
        "dev_oauth_clients": None,
        "hub_dev": True,
        "hub_github_actions": False,
    }
    return SimpleNamespace(**{**base, **changes})


class Client:
    def __init__(self, http: httpx.AsyncClient, token: str, app: FastAPI) -> None:
        self.http, self.token, self.app = http, token, app
        self.bodies: list[str] = []

    @property
    def store(self) -> FollowedRepos:
        return self.app.state.followed_repos

    async def call(self, method: str, path: str, body=None, **headers) -> httpx.Response:
        sent = {"Authorization": f"Bearer {self.token}", **headers}
        answer = await self.http.request(method, f"{BASE}{path}", json=body, headers=sent)
        self.bodies.append(answer.text)
        return answer


ADDRESSES = {"git.example.com": "192.168.1.60", "metadata.example.com": "169.254.169.254"}


@pytest.fixture(autouse=True)
def names(monkeypatch):
    """No real name is resolved: a public address, unless the table says otherwise."""

    async def resolve(host: str, port: int) -> list[str]:
        return [ADDRESSES.get(host, "93.184.215.14")]

    monkeypatch.setattr(dev_providers, "resolve", resolve)
    monkeypatch.setattr(dev_providers, "LOCAL_HOSTS", {})


@pytest.fixture
async def hub(tmp_path: Path):
    app = FastAPI()
    install(app)
    app.include_router(hub_repos.router)
    store = HubStore(tmp_path / "hub.sqlite")
    app.state.hub = store
    app.state.settings = settings(github_oauth_client_id="Iv1.example")
    app.state.hub_cache = None
    followed = FollowedRepos(tmp_path / "hub")
    followed.load()
    app.state.followed_repos = followed
    async with httpx.AsyncClient() as outside:
        app.state.http = outside
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://hub") as http:
            client = Client(http, _pair(store, "app", "ios", None), app)
            yield client
    for body in client.bodies:
        for secret in SECRETS:
            assert secret not in body, "a token reached an answer"


async def test_the_providers_and_no_account_yet(hub):
    answer = await hub.call("GET", "/dev/accounts")
    assert answer.status_code == 200, answer.text
    found = answer.json()
    kinds = {p["kind"]: p for p in found["providers"]}
    assert set(kinds) == {"github", "gitlab", "ado"}
    assert kinds["github"]["device_flow"] is True  # GITHUB_OAUTH_CLIENT_ID is set
    assert kinds["gitlab"]["device_flow"] is False
    assert kinds["ado"]["needs_org"] and kinds["ado"]["via_computers"]
    assert found["later"] == ["bitbucket", "gitea"] and found["accounts"] == []


@respx.mock
async def test_a_token_is_checked_kept_and_never_served(hub):
    me = respx.get("https://api.github.com/user").mock(
        return_value=httpx.Response(200, json=GH["user"])
    )
    answer = await hub.call(
        "POST",
        "/dev/accounts",
        {"provider": "github", "auth": "token", "token": "ghp-typed-secret"},
    )
    assert answer.status_code == 201, answer.text
    account = answer.json()["account"]
    assert account["login"] == "sam" and account["has_token"] and not account["write"]
    assert me.calls.last.request.headers["Authorization"] == "Bearer ghp-typed-secret"
    assert hub.store.token(account["id"]) == "ghp-typed-secret"
    listed = await hub.call("GET", "/dev/accounts")
    assert listed.json()["accounts"][0]["id"] == "github-github.com"
    assert_error(
        await hub.call(
            "POST", "/dev/accounts", {"provider": "github", "auth": "token", "token": "x"}
        ),
        409,
        "exists",
    )


@respx.mock
async def test_a_refused_token_is_not_kept(hub):
    respx.get("https://gitlab.example.com/api/v4/user").mock(return_value=httpx.Response(401))
    answer = await hub.call(
        "POST",
        "/dev/accounts",
        {"provider": "gitlab", "host": "gitlab.example.com", "auth": "token", "token": "bad"},
    )
    assert_error(answer, 422, "invalid", "token")
    assert hub.store.accounts == []


@respx.mock
async def test_the_device_flow_from_start_to_signed_in(hub, monkeypatch):
    start = respx.post("https://github.com/login/device/code").mock(
        return_value=httpx.Response(200, json=GH["device_code"])
    )
    token = respx.post("https://github.com/login/oauth/access_token")
    token.side_effect = [
        httpx.Response(200, json=GH["token_pending"]),
        httpx.Response(200, json=GH["token_granted"]),
    ]
    respx.get("https://api.github.com/user").mock(return_value=httpx.Response(200, json=GH["user"]))
    answer = await hub.call("POST", "/dev/accounts", {"provider": "github"})
    assert answer.status_code == 201, answer.text
    device = answer.json()["device"]
    assert device["user_code"] == "WDJB-MJHT" and device["interval"] == 5
    assert "scope=repo+read%3Aorg+read%3Auser" in start.calls.last.request.content.decode()
    account = answer.json()["account"]
    assert account["signing_in"] and not account["has_token"]
    ident = account["id"]

    # The host is asked at most once per interval.
    hub.store._devices[ident]["next"] = "2000-01-01T00:00:00+00:00"
    polled = await hub.call("POST", f"/dev/accounts/{ident}/device/poll")
    assert polled.json()["state"] == "pending"
    assert (await hub.call("POST", f"/dev/accounts/{ident}/device/poll")).json()[
        "state"
    ] == "pending"
    assert token.call_count == 1
    hub.store._devices[ident]["next"] = "2000-01-01T00:00:00+00:00"
    done = await hub.call("POST", f"/dev/accounts/{ident}/device/poll")
    assert done.json()["state"] == "done", done.text
    signed = done.json()["account"]
    assert signed["has_token"] and signed["login"] == "sam" and not signed["signing_in"]
    assert signed["scopes"] == ["repo", "read:org", "read:user"]
    assert hub.store.token(ident) == "example-oauth-token-0001"


async def test_no_oauth_app_means_a_token_instead(hub):
    answer = await hub.call("POST", "/dev/accounts", {"provider": "gitlab"})
    assert_error(answer, 409, "no_oauth_app")
    assert hub.store.accounts == []


async def test_a_host_on_a_refused_address_is_never_added(hub):
    answer = await hub.call(
        "POST",
        "/dev/accounts",
        {"provider": "gitlab", "host": "metadata.example.com", "auth": "token", "token": "t"},
    )
    assert_error(answer, 422, "host_not_allowed", "host")
    private = {"provider": "gitlab", "host": "git.example.com", "auth": "token", "token": "t"}
    assert_error(await hub.call("POST", "/dev/accounts", private), 422, "host_not_allowed", "host")
    assert hub.store.accounts == []
    for typed in ("192.168.1.60", "https://[::1]/"):
        answer = await hub.call("POST", "/dev/accounts", {**private, "host": typed})
        assert_error(answer, 422, "invalid", "host")


async def test_the_apps_local_network_flag_needs_the_owners_setting(hub):
    asked = {
        "provider": "gitlab",
        "host": "git.example.com",
        "local_network": True,
        "auth": "token",
        "token": "t",
    }
    answer = await hub.call("POST", "/dev/accounts", asked)
    assert_error(answer, 422, "host_not_allowed", "local_network")
    assert "DEV_LOCAL_HOSTS" in answer.json()["detail"]
    answer = await hub.call(
        "POST", "/dev/accounts", {**asked, "local_network": False, "port": 3443}
    )
    assert_error(answer, 422, "invalid", "port")
    assert "git.example.com:3443" in answer.json()["detail"]
    assert hub.store.accounts == []
    account = hub.store.add_account("gitlab", host="lab.example.com", auth="token")
    answer = await hub.call("PUT", f"/dev/accounts/{account['id']}", {"local_network": True})
    assert_error(answer, 422, "host_not_allowed", "local_network")
    assert hub.store.account(account["id"])["local_network"] is False
    for body in hub.bodies:
        assert "192.168.1.60" not in body


@respx.mock
async def test_a_local_server_only_when_the_user_says_so_and_on_its_port(hub):
    dev_providers.configure("git.example.com")
    me = respx.get("https://git.example.com:8443/api/v4/user").mock(
        return_value=httpx.Response(200, json=GL["user"])
    )
    answer = await hub.call(
        "POST",
        "/dev/accounts",
        {
            "provider": "gitlab",
            "host": "git.example.com",
            "port": 8443,
            "local_network": True,
            "auth": "token",
            "token": "glpat-typed-secret",
        },
    )
    assert answer.status_code == 201, answer.text
    account = answer.json()["account"]
    assert account["local_network"] is True and account["port"] == 8443
    assert me.called
    off = await hub.call("PUT", f"/dev/accounts/{account['id']}", {"local_network": False})
    assert off.json()["account"]["local_network"] is False
    assert_error(
        await hub.call("POST", "/dev/accounts", {"provider": "gitlab", "port": 0}),
        422,
        "invalid",
        "port",
    )


async def test_what_each_auth_allows(hub):
    assert_error(
        await hub.call("POST", "/dev/accounts", {"provider": "github", "auth": "server"}),
        422,
        "invalid",
        "auth",
    )
    assert_error(
        await hub.call("POST", "/dev/accounts", {"provider": "gitlab", "auth": "computers"}),
        422,
        "invalid",
        "auth",
    )
    assert_error(
        await hub.call("POST", "/dev/accounts", {"provider": "ado", "auth": "computers"}),
        422,
        "invalid",
        "org",
    )
    assert_error(
        await hub.call(
            "POST", "/dev/accounts", {"provider": "gitlab", "host": "http://x.example.com"}
        ),
        422,
        "invalid",
        "host",
    )
    ado = await hub.call(
        "POST", "/dev/accounts", {"provider": "ado", "org": "contoso", "auth": "computers"}
    )
    assert ado.status_code == 201, ado.text
    ident = ado.json()["account"]["id"]
    assert_error(await hub.call("GET", f"/dev/accounts/{ident}/repos"), 409, "host_unreachable")
    typed = await hub.call("PUT", "/dev/repos", {"account": ident, "path": "contoso/Shop/widgets"})
    assert typed.status_code == 201, typed.text
    assert typed.json()["repo"]["follow"] == {
        "prs": True,
        "ci": True,
        "issues": True,
        "security": False,
        "jobs": False,
    }
    assert_error(
        await hub.call("PUT", "/dev/repos", {"account": ident, "path": "fabrikam/X/y"}),
        422,
        "invalid",
        "path",
    )


@respx.mock
async def test_list_tick_pause_and_remove_repositories(hub):
    respx.get("https://api.github.com/user").mock(return_value=httpx.Response(200, json=GH["user"]))
    respx.get(url__startswith="https://api.github.com/user/repos").mock(
        return_value=httpx.Response(200, json=GH["user_repos"])
    )
    created = await hub.call(
        "POST",
        "/dev/accounts",
        {"provider": "github", "auth": "token", "token": "ghp-typed-secret"},
    )
    ident = created.json()["account"]["id"]
    listed = await hub.call("GET", f"/dev/accounts/{ident}/repos?q=widg")
    assert [r["path"] for r in listed.json()["repos"]] == ["acme/widgets"]
    assert listed.json()["repos"][0]["followed"] is None

    ticked = await hub.call(
        "PUT",
        "/dev/repos",
        {
            "account": ident,
            "path": "acme/widgets",
            "url": "https://github.com/acme/widgets",
            "follow": {"prs": True, "ci": False, "jobs": True},
        },
    )
    assert ticked.status_code == 201, ticked.text
    repo = ticked.json()["repo"]
    assert repo["follow"]["jobs"] and not repo["follow"]["ci"]
    again = await hub.call("PUT", "/dev/repos", {"account": ident, "path": "acme/widgets"})
    assert again.status_code == 200
    listed = await hub.call("GET", f"/dev/accounts/{ident}/repos")
    assert listed.json()["repos"][0]["followed"]["id"] == repo["id"]

    paused = await hub.call("PUT", f"/dev/repos/{repo['id']}", {"paused": True})
    assert paused.json()["repo"]["paused"] is True
    assert not hub.store.allows("https://github.com/acme/widgets/pull/1", "prs")
    assert_error(
        await hub.call("PUT", f"/dev/repos/{repo['id']}", {"follow": {"deploys": True}}),
        422,
        "invalid",
        "follow",
    )
    assert (await hub.call("DELETE", f"/dev/repos/{repo['id']}")).status_code == 204
    assert (await hub.call("GET", "/dev/repos")).json()["repos"] == []
    assert (await hub.call("DELETE", f"/dev/repos/{repo['id']}")).status_code == 404


@respx.mock
async def test_pause_a_provider_and_allow_actions_apart(hub):
    respx.get("https://api.github.com/user").mock(return_value=httpx.Response(200, json=GH["user"]))
    created = await hub.call(
        "POST",
        "/dev/accounts",
        {"provider": "github", "auth": "token", "token": "ghp-typed-secret"},
    )
    ident = created.json()["account"]["id"]
    changed = await hub.call("PUT", f"/dev/accounts/{ident}", {"paused": True, "write": True})
    account = changed.json()["account"]
    assert account["paused"] and account["write"]
    assert not account["write_needs_sign_in"]  # a token: the user chose its scopes
    assert_error(
        await hub.call("PUT", f"/dev/accounts/{ident}", {"paused": "yes"}), 422, "invalid", "paused"
    )
    assert (await hub.call("DELETE", f"/dev/accounts/{ident}")).status_code == 204
    assert hub.store.token(ident) == ""


async def test_a_device_account_asks_a_new_sign_in_for_actions(hub):
    account = hub.store.add_account("gitlab", auth="device")
    hub.store.set_token(account["id"], "glat-x")
    hub.store.update_account(account["id"], scopes=["read_api", "read_user"])
    changed = await hub.call("PUT", f"/dev/accounts/{account['id']}", {"write": True})
    assert changed.json()["account"]["write_needs_sign_in"] is True


# --- The dev activity, filtered and completed ----------------------------------------------------


@pytest.fixture
async def dev(tmp_path, monkeypatch):
    clock = Clock()
    monkeypatch.setattr(hub_dev, "utcnow", clock)
    notes = Repo(sample_files())
    async with httpx.AsyncClient(transport=httpx.MockTransport(notes.handle)) as client:
        hub = await make_hub(tmp_path, client, clock)
        followed = FollowedRepos(tmp_path / "followed")
        followed.load()
        hub.app.state.followed_repos = followed
        yield hub


async def test_an_older_setup_shows_what_it_showed(dev):
    before = await dev.dev()
    store: FollowedRepos = dev.app.state.followed_repos
    store.migrate(True, False, {"contoso"})
    after = await dev.dev()
    for key in ("prs", "reviews", "builds", "issues", "recent"):
        assert [i["id"] for i in after[key]] == [i["id"] for i in before[key]], key


async def test_only_followed_repositories_and_kinds_are_shown(dev):
    store: FollowedRepos = dev.app.state.followed_repos
    github = store.add_account("github", auth="server")
    found = await dev.dev()
    assert all(item["host"] != "github" for key in ("prs", "reviews") for item in found[key])
    store.follow(github["id"], "acme/widgets", "", follow=["prs"])
    found = await dev.dev()
    assert any(pr["host"] == "github" for pr in found["prs"])
    assert all(b["host"] != "github" for b in found["builds"])
    ado = store.add_account("ado", org="contoso", auth="computers")
    found = await dev.dev()
    assert all(pr["host"] != "ado" for pr in found["prs"])
    store.update_account(github["id"], paused=True)
    found = await dev.dev()
    assert found["prs"] == [] and found["recent"] == []
    assert ado["id"] == "ado-contoso"


async def test_gitlab_prs_the_server_reads_show_and_take_the_writes(dev, tmp_path):
    store: FollowedRepos = dev.app.state.followed_repos
    sync = ProviderSync(store, None, tmp_path / "sync.json")  # type: ignore[arg-type]
    url = "https://gitlab.com/acme/platform/widgets/-/merge_requests/7"
    seen = {
        "title": "Add the gear ratio",
        "description": "",
        "status": "open",
        "target": "main",
        "source": "feat/ratio",
        "updated": "2026-11-26T14:00Z",
        "votes": {},
        "comments": {},
        "checks": {"pipeline": {"name": "pipeline", "state": "failed", "link": ""}},
    }
    sync.records["widgets-7-abc"] = {
        "url": url,
        "note": "opened",
        "auto": "opened",
        "added": "2026-11-26T14:00Z",
        "checked": "2026-11-26T14:00Z",
        "seen": seen,
        "unread": ["pipeline pending -> failed"],
    }
    dev.app.state.dev_provider_sync = sync
    found = await dev.dev()
    mr = next(pr for pr in found["prs"] if pr["id"] == "widgets-7-abc")
    assert mr["host"] == "gitlab" and mr["repo"] == "widgets" and mr["number"] == 7

    parked = await dev.call("PUT", "/dev/prs/widgets-7-abc/park", json={"why": "later"})
    assert parked.status_code == 200, parked.text
    assert sync.records["widgets-7-abc"]["parkedWhy"] == "later"
    read = await dev.call("POST", "/dev/prs/widgets-7-abc/read")
    assert read.status_code == 200, read.text
    stopped = await dev.call("DELETE", "/dev/prs/widgets-7-abc")
    assert stopped.status_code == 204
    assert sync.records == {} and url.lower() in sync.dismissed


def test_open_followed_migrates_once_from_the_env(tmp_path):
    app = FastAPI()
    app.state.hub_cache = None
    env = settings(
        github_token=SecretStr("ghp-env"), hub_github_actions=True, hub_path=str(tmp_path)
    )
    store = hub_repos.open_followed(app, env, str(tmp_path))
    assert store is app.state.followed_repos
    github = store.account_for("github")
    assert github["auth"] == "server" and github["write"] and github["everything"]
    off = FastAPI()
    assert hub_repos.open_followed(off, settings(hub_dev=False), str(tmp_path / "off")) is None
    assert off.state.followed_repos is None
