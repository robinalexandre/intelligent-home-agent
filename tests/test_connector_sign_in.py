"""A connector signed in from the Lineup app (docs/hub-api.md §2.10): the MCP authorization flow
the server drives, against a recorded service (tests/fixtures/connector_oauth): discovery,
registration, PKCE, the single-use state, the tokens kept bound to the connector's address,
their renewal and their revocation, and every address the server calls guarded."""

import base64
import hashlib
import json
import logging
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from lineup_agent import connector_sign_in, dev_providers, feature_settings, hub_connector_sign_in
from lineup_agent.config import get_settings
from lineup_agent.connector_sign_in import SignInError, SignIns
from lineup_agent.feature_settings import AppSettings, with_app_settings
from lineup_agent.tools.mcp_client import OAuthToken
from tests import test_hub_features
from tests.test_hub_features import BASE

env = pytest.fixture(test_hub_features.env.__wrapped__, name="env")
app = pytest.fixture(test_hub_features.app.__wrapped__, name="app")

SERVICE = json.loads(
    (Path(__file__).parent / "fixtures" / "connector_oauth" / "service.json").read_text()
)
MCP = "https://mcp.example.com/mcp"
APP_REDIRECT = "https://lineup-agent.tech/h/hub.example.org/connectors/callback"
WEB_REDIRECT = "https://agent.example.com/lineup/connectors/callback"
AUTH = "https://auth.example.com/tenant/oauth2"
ADDRESSES = {
    "mcp.example.com": ["93.184.216.35"],
    "auth.example.com": ["93.184.216.36"],
    "inside.example.com": ["10.0.0.5"],
    "metadata.example.com": ["169.254.169.254"],
}
SECRETS = ("at-first-0001", "rt-first-0001", "at-second-0002", "rt-rotated-0002", "the-code")


@pytest.fixture(autouse=True)
def dns(monkeypatch):
    async def resolve(host: str, port: int) -> list[str]:
        if host not in ADDRESSES:
            raise OSError("unknown")
        return ADDRESSES[host]

    monkeypatch.setattr(dev_providers, "resolve", resolve)
    for limiter in (hub_connector_sign_in.STARTS, hub_connector_sign_in.FINISHES):
        limiter._hits.clear()
    # The app object outlives each test: each starts with no sign-in under way.
    from lineup_agent import main

    main.app.state.connector_sign_ins = SignIns()


class Service:
    """The recorded service, behind a network that checks each address as the guarded
    client does before it connects."""

    def __init__(self, **changes) -> None:
        self.seen: list[httpx.Request] = []
        self.challenge: str | None = None
        self.metadata = {**SERVICE["authorization_server"], **changes.pop("metadata", {})}
        self.protected = {**SERVICE["protected_resource"], **changes.pop("protected", {})}
        self.www = changes.pop("www", SERVICE["challenge"]["headers"]["WWW-Authenticate"])
        self.token = changes.pop("token", SERVICE["token"])
        self.no_metadata = changes.pop("no_metadata", False)
        self.revoked: list[dict] = []

    def client(self, lan: bool = False) -> httpx.AsyncClient:
        async def handle(request: httpx.Request) -> httpx.Response:
            port = request.url.port or 443
            await feature_settings.allowed_addresses(request.url.host, port, lan)
            self.seen.append(request)
            return self.answer(request)

        return httpx.AsyncClient(transport=httpx.MockTransport(handle))

    async def aclose(self) -> None:
        pass

    def answer(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url).split("?")[0]
        if url == MCP and request.method == "POST":
            return httpx.Response(401, headers={"WWW-Authenticate": self.www} if self.www else {})
        if self.no_metadata and "/.well-known/" in url:
            return httpx.Response(404)
        if url == "https://mcp.example.com/.well-known/oauth-protected-resource/mcp":
            return httpx.Response(200, json=self.protected)
        if url == "https://auth.example.com/.well-known/oauth-authorization-server/tenant":
            return httpx.Response(200, json=self.metadata)
        form = parse_qs(request.content.decode()) if request.method == "POST" else {}
        if url.endswith("/register") and request.method == "POST":
            return httpx.Response(201, json=SERVICE["registration"])
        if url.endswith("/token"):
            grant = form["grant_type"][0]
            if grant == "authorization_code":
                verifier = form["code_verifier"][0]
                digest = hashlib.sha256(verifier.encode()).digest()
                challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
                if form["code"] != ["the-code"] or challenge != self.challenge:
                    return httpx.Response(400, json={"error": "invalid_grant"})
                return httpx.Response(200, json=self.token)
            if grant == "refresh_token":
                return httpx.Response(200, json=SERVICE["refresh"])
        if url.endswith("/revoke"):
            self.revoked.append({k: v[0] for k, v in form.items()})
            return httpx.Response(200)
        return httpx.Response(404)


def start(client, service: Service, **body):
    client.app.state.settings_network = service
    sent = {"name": "bank", "label": "Bank", "url": MCP, "redirect_uri": APP_REDIRECT, **body}
    answer = client.post(f"{BASE}/features/connectors/sign-in", json=sent)
    if answer.status_code == 201:
        query = parse_qs(urlsplit(answer.json()["sign_in"]["authorize_url"]).query)
        service.challenge = query["code_challenge"][0]
    return answer


def state_of(answer) -> str:
    return parse_qs(urlsplit(answer.json()["sign_in"]["authorize_url"]).query)["state"][0]


def complete(client, **body):
    return client.post(f"{BASE}/features/connectors/sign-in/complete", json=body)


def connectors(client) -> list[dict]:
    sheet = client.get(f"{BASE}/features/connectors/settings").json()["settings"]
    return next(f for f in sheet["fields"] if f["key"] == "MCP_SERVERS")["value"]


def signed_in(client, service: Service | None = None):
    service = service or Service()
    begun = start(client, service)
    assert begun.status_code == 201, begun.text
    done = complete(client, state=state_of(begun), code="the-code")
    assert done.status_code == 200, done.text
    return service, done


# --- Discovery and the login page ---------------------------------------------------------------


def test_the_server_finds_the_login_registers_and_hands_back_the_login_page(app):
    service = Service()
    answer = start(app, service)
    assert answer.status_code == 201, answer.text
    made = answer.json()["sign_in"]
    page = urlsplit(made["authorize_url"])
    assert f"{page.scheme}://{page.netloc}{page.path}" == f"{AUTH}/authorize"
    query = {k: v[0] for k, v in parse_qs(page.query).items()}
    assert query["response_type"] == "code"
    assert query["client_id"] == "dyn-client-7f3a"
    assert query["redirect_uri"] == APP_REDIRECT
    assert query["code_challenge_method"] == "S256" and len(query["code_challenge"]) == 43
    assert query["resource"] == MCP
    # The scopes the MCP server asked for, and the lasting access the service offers.
    assert query["scope"] == "accounts.read invoices.read offline_access"
    assert len(query["state"]) >= 40
    assert made["redirect_uri"] == APP_REDIRECT and made["id"].startswith("si_")
    asked = [f"{r.method} {r.url}" for r in service.seen]
    assert asked == [
        f"POST {MCP}",
        "GET https://mcp.example.com/.well-known/oauth-protected-resource/mcp",
        "GET https://auth.example.com/.well-known/oauth-authorization-server/tenant",
        f"POST {AUTH}/register",
    ]
    registration = json.loads(service.seen[-1].content)
    assert registration["redirect_uris"] == [APP_REDIRECT]
    assert registration["token_endpoint_auth_method"] == "none"
    assert registration["client_name"] == "Lineup"
    # The verifier never leaves the server: not in the page's address, not in the answer.
    pending = next(iter(app.app.state.connector_sign_ins._pending.values()))
    assert pending.verifier not in answer.text
    assert query["state"] not in json.dumps(list(app.app.state.connector_sign_ins._pending))


def test_a_client_id_given_skips_registration(app):
    service = Service()
    answer = start(app, service, client_id="given-client", scope="accounts.read")
    assert answer.status_code == 201, answer.text
    query = parse_qs(urlsplit(answer.json()["sign_in"]["authorize_url"]).query)
    assert query["client_id"] == ["given-client"] and query["scope"] == ["accounts.read"]
    assert not any(r.url.path.endswith("/register") for r in service.seen)


def test_a_service_without_registration_asks_for_a_client_id(app):
    service = Service(metadata={"registration_endpoint": None})
    answer = start(app, service)
    assert answer.status_code == 409, answer.text
    assert answer.json()["code"] == "no_registration" and answer.json()["field"] == "client_id"


def test_an_older_server_without_metadata_gets_the_default_paths(app):
    service = Service(www="", no_metadata=True)
    answer = start(app, service, client_id="c1")
    assert answer.status_code == 201, answer.text
    page = urlsplit(answer.json()["sign_in"]["authorize_url"])
    assert f"{page.scheme}://{page.netloc}{page.path}" == "https://mcp.example.com/authorize"


@pytest.mark.parametrize(
    ("changes", "words"),
    [
        ({"metadata": {"issuer": "https://evil.example.com"}}, "another service"),
        ({"protected": {"resource": "https://other.example.com/mcp"}}, "another service"),
        ({"metadata": {"code_challenge_methods_supported": ["plain"]}}, "PKCE"),
        ({"metadata": {"token_endpoint": "http://auth.example.com/token"}}, "not https"),
        ({"protected": {"authorization_servers": []}}, "does not say how to sign in"),
    ],
)
def test_metadata_that_does_not_hold_together_stops_the_sign_in(app, changes, words):
    answer = start(app, Service(**changes))
    assert answer.status_code == 502, answer.text
    assert answer.json()["code"] == "upstream" and words in answer.json()["detail"]
    assert app.app.state.connector_sign_ins._pending == {}


def test_every_address_the_server_calls_is_guarded(app):
    """No SSRF through the service's own metadata: an endpoint on a private network or the
    cloud's metadata address is never reached, whatever the metadata says."""
    for host in ("inside.example.com", "metadata.example.com"):
        service = Service(metadata={"registration_endpoint": f"https://{host}/register"})
        answer = start(app, service)
        assert answer.status_code == 422, answer.text
        assert answer.json()["field"] == "url"
        assert not any(r.url.host == host for r in service.seen)
    answer = start(app, Service(), url="https://inside.example.com/mcp")
    assert answer.status_code == 422 and answer.json()["field"] == "url"
    # In production the routes use the guarded client, which checks at each connection.
    del app.app.state.settings_network
    client = hub_connector_sign_in._client(app.app)
    assert isinstance(client._transport, feature_settings._GuardedTransport)


def test_a_server_that_needs_no_login_says_so(app):
    class Open(Service):
        def answer(self, request):
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": {}})

    answer = start(app, Open())
    assert answer.status_code == 409 and answer.json()["code"] == "no_sign_in_needed"


@pytest.mark.parametrize(
    "redirect",
    [
        "https://lineup-agent.tech/h/hub.example.org/connectors/callback",
        "https://agent.example.com/lineup/connectors/callback",
        "http://testserver/lineup/connectors/callback",
    ],
)
def test_the_two_callbacks_of_the_apps_are_accepted(app, redirect):
    if redirect.startswith("http://"):
        # Plain http only on this computer: testserver is not one.
        assert start(app, Service(), redirect_uri=redirect).status_code == 422
        return
    assert start(app, Service(), redirect_uri=redirect).status_code == 201


@pytest.mark.parametrize(
    "redirect",
    [
        "https://evil.example.com/lineup/connectors/callback",
        "https://lineup-agent.tech/h/evil/connectors/callback",
        "https://lineup-agent.tech/h/hub.example.org/pair",
        "https://lineup-agent.tech/h/hub.example.org/connectors/callback?x=1",
        "https://lineup-agent.tech/h/hub.example.org/connectors/callback#f",
        "https://user:pw@agent.example.com/lineup/connectors/callback",
        "https://agent.example.com/lineup/other",
        "lineup://connectors/callback",
        "http://agent.example.com/lineup/connectors/callback",
        None,
    ],
)
def test_any_other_callback_is_refused(app, redirect):
    answer = start(app, Service(), redirect_uri=redirect)
    assert answer.status_code == 422 and answer.json()["field"] == "redirect_uri"


def test_the_start_is_checked(app):
    for body, field in (
        ({"name": "Bank!"}, "name"),
        ({"scope": 'a "b"'}, "scope"),
        ({"client_id": "two words"}, "client_id"),
        ({"writes": "always"}, "writes"),
        ({"url": "http://mcp.example.com/mcp"}, "url"),
    ):
        answer = start(app, Service(), **body)
        assert answer.status_code == 422 and answer.json()["field"] == field, body


def test_only_a_paired_app_signs_in(app):
    bare = {"Authorization": ""}
    for method, path in (
        ("POST", "/features/connectors/sign-in"),
        ("POST", "/features/connectors/sign-in/complete"),
        ("DELETE", "/features/connectors/sign-in/bank"),
    ):
        assert app.request(method, f"{BASE}{path}", json={}, headers=bare).status_code == 401


# --- Finishing it -------------------------------------------------------------------------------


def test_the_code_is_exchanged_and_the_tokens_stay_on_the_server(app, env, caplog):
    caplog.set_level(logging.DEBUG)
    service, done = signed_in(app)
    body = done.json()
    assert body["sign_in"] == {"status": "connected", "name": "bank", "account": "alex@example.com"}
    exchange = next(r for r in service.seen if r.url.path.endswith("/token"))
    form = {k: v[0] for k, v in parse_qs(exchange.content.decode()).items()}
    assert form["redirect_uri"] == APP_REDIRECT and form["resource"] == MCP
    assert form["client_id"] == "dyn-client-7f3a" and "client_secret" not in form
    # The code went in a body, never in an address.
    assert all("the-code" not in str(r.url) for r in service.seen)
    row = connectors(app)[0]
    assert row["signed_in"] == {
        "account": "alex@example.com",
        "at": row["signed_in"]["at"],
        "revocable": True,
    }
    assert row["name"] == "bank" and row["url"] == MCP and row["token"] == {"set": False}
    # Kept with the secrets, never served, never logged.
    kept = AppSettings(env / "hub").secrets["mcp_servers"][0]
    assert kept["refresh_token"] == "rt-first-0001"
    assert kept["token_url"] == f"{AUTH}/token" and kept["revocation_url"] == f"{AUTH}/revoke"
    assert not (env / "hub" / feature_settings.VALUES_FILE).exists()
    for secret in SECRETS:
        assert secret not in done.text and secret not in caplog.text
        assert secret not in app.get(f"{BASE}/features/connectors/settings").text
    assert body["feature"]["restart_needed"] is True
    started = with_app_settings(get_settings()).mcp_servers[0]
    assert started.refresh_token.get_secret_value() == "rt-first-0001"
    assert started.client_id == "dyn-client-7f3a" and started.resource == MCP


def test_a_state_is_spent_once_and_only_by_its_device(app):
    service = Service()
    begun = start(app, service)
    state = state_of(begun)
    other = test_hub_features._pair(app)
    stranger = complete_as(app, other, state=state, code="the-code")
    assert stranger.status_code == 404 and stranger.json()["code"] == "no_sign_in"
    first = complete(app, state=state, code="the-code")
    assert first.status_code == 200, first.text
    again = complete(app, state=state, code="the-code")
    assert again.status_code == 404 and again.json()["code"] == "no_sign_in"
    assert sum(1 for r in service.seen if r.url.path.endswith("/token")) == 1
    assert complete(app, state="x" * 43, code="the-code").status_code == 404


def complete_as(client, token: str, **body):
    headers = {"Authorization": f"Bearer {token}"}
    return client.post(f"{BASE}/features/connectors/sign-in/complete", json=body, headers=headers)


def test_a_sign_in_expires(app, monkeypatch):
    clock = [1000.0]
    app.app.state.connector_sign_ins = SignIns(clock=lambda: clock[0])
    begun = start(app, Service())
    clock[0] += connector_sign_in.SIGN_IN_SECONDS + 1
    late = complete(app, state=state_of(begun), code="the-code")
    assert late.status_code == 404 and late.json()["code"] == "no_sign_in"


def test_a_refusal_on_the_services_page_keeps_nothing(app, env):
    service = Service()
    begun = start(app, service)
    answer = complete(app, state=state_of(begun), error="access_denied")
    assert answer.status_code == 200, answer.text
    assert answer.json()["sign_in"]["status"] == "declined"
    assert not any(r.url.path.endswith("/token") for r in service.seen)
    assert AppSettings(env / "hub").secrets == {}
    assert complete(app, state=state_of(begun), code="the-code").status_code == 404


def test_a_wrong_code_or_no_lasting_access_is_said(app, env):
    begun = start(app, Service())
    refused = complete(app, state=state_of(begun), code="not-the-code")
    assert refused.status_code == 502 and "refused to finish" in refused.json()["detail"]
    no_refresh = {k: v for k, v in SERVICE["token"].items() if k != "refresh_token"}
    service = Service(token=no_refresh)
    begun = start(app, service)
    answer = complete(app, state=state_of(begun), code="the-code")
    assert answer.status_code == 502 and answer.json()["code"] == "no_refresh_token"
    assert "offline_access" in answer.json()["detail"]
    assert AppSettings(env / "hub").secrets == {}


def test_errors_speak_the_apps_language(app):
    app.app.state.settings_network = Service()
    body = {"name": "bank", "url": MCP, "redirect_uri": "https://evil.example.com/x"}
    answer = app.post(
        f"{BASE}/features/connectors/sign-in", json=body, headers={"Accept-Language": "fr"}
    )
    assert answer.json()["detail"].startswith("L'adresse de retour")
    assert complete(app, state="y" * 43, code="c").json()["detail"].startswith("This sign-in")


def test_too_many_sign_ins_at_once_are_refused(app):
    for _ in range(connector_sign_in.PENDING_PER_DEVICE):
        assert start(app, Service()).status_code == 201
    answer = start(app, Service())
    assert answer.status_code == 429


# --- Bound to its address -----------------------------------------------------------------------


def test_the_sign_in_stays_with_the_connectors_address(app, env):
    signed_in(app)
    row = connectors(app)[0]
    renamed = [{**{k: row[k] for k in ("name", "url", "writes")}, "label": "My bank"}]
    put = app.put(f"{BASE}/features/connectors/settings", json={"values": {"MCP_SERVERS": renamed}})
    assert put.status_code == 200, put.text
    kept = AppSettings(env / "hub").secrets["mcp_servers"][0]
    assert kept["label"] == "My bank" and kept["refresh_token"] == "rt-first-0001"
    moved = [{**renamed[0], "url": "https://auth.example.com/mcp"}]
    put = app.put(f"{BASE}/features/connectors/settings", json={"values": {"MCP_SERVERS": moved}})
    assert put.status_code == 422 and put.json()["field"] == "MCP_SERVERS"
    assert "sign in again" in put.json()["detail"]
    # The app never writes a sign-in itself: what it sends besides the sheet's fields is
    # dropped, so a refresh token or a token address can't be planted for another service.
    planted = [
        {
            "name": "other",
            "url": "https://auth.example.com/mcp",
            "refresh_token": "planted",
            "token_url": "https://inside.example.com/token",
            "client_id": "x",
        }
    ]
    put = app.put(f"{BASE}/features/connectors/settings", json={"values": {"MCP_SERVERS": planted}})
    assert put.status_code == 200, put.text
    assert AppSettings(env / "hub").secrets["mcp_servers"] == [
        {"name": "other", "url": "https://auth.example.com/mcp"}
    ]


def test_another_connector_cannot_take_the_name_at_another_address(app):
    signed_in(app)
    answer = start(app, Service(), url="https://auth.example.com/mcp")
    assert answer.status_code == 409 and answer.json()["code"] == "exists"
    # The same one signs in again.
    assert start(app, Service()).status_code == 201


# --- Renewed, then revoked ----------------------------------------------------------------------


async def test_the_agent_renews_the_access_from_the_kept_sign_in(tmp_path):
    seen: list[dict] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append({k: v[0] for k, v in parse_qs(request.content.decode()).items()})
        return httpx.Response(200, json=SERVICE["refresh"])

    store = tmp_path / "mcp-bank.json"
    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        token = OAuthToken(
            http,
            "Bank",
            f"{AUTH}/token",
            "dyn-client-7f3a",
            refresh_token="rt-first-0001",
            resource=MCP,
            store=store,
        )
        assert await token.access_token() == "at-second-0002"
    assert seen == [
        {
            "client_id": "dyn-client-7f3a",
            "grant_type": "refresh_token",
            "refresh_token": "rt-first-0001",
            "resource": MCP,
        }
    ]
    saved = json.loads(store.read_text())
    assert saved["refresh_token"] == "rt-rotated-0002" and saved["issued_from"] == "rt-first-0001"
    assert oct(store.stat().st_mode & 0o777) == "0o600"


def test_disconnect_revokes_the_current_token_and_removes_the_connector(app, env):
    service, _ = signed_in(app)
    store = Path(get_settings().data_dir) / "mcp-bank.json"
    store.parent.mkdir(parents=True, exist_ok=True)
    rotated = {"client_id": "dyn-client-7f3a", "issued_from": "rt-first-0001"}
    store.write_text(json.dumps({**rotated, "refresh_token": "rt-rotated-0002"}))
    answer = app.delete(f"{BASE}/features/connectors/sign-in/bank")
    assert answer.status_code == 200, answer.text
    assert answer.json()["revoked"] is True
    assert [r["token"] for r in service.revoked] == ["rt-rotated-0002", "rt-first-0001"]
    assert all(r["token_type_hint"] == "refresh_token" for r in service.revoked)
    assert connectors(app) == [] and not store.exists()
    assert "rt-" not in answer.text
    again = app.delete(f"{BASE}/features/connectors/sign-in/bank")
    assert again.status_code == 404 and again.json()["code"] == "not_signed_in"


def test_without_a_revocation_endpoint_disconnect_says_so(app):
    service = Service(metadata={"revocation_endpoint": None})
    signed_in(app, service)
    assert connectors(app)[0]["signed_in"]["revocable"] is False
    answer = app.delete(f"{BASE}/features/connectors/sign-in/bank")
    assert answer.status_code == 200 and answer.json()["revoked"] is False
    assert connectors(app) == []


def test_the_connectors_test_does_not_spend_a_kept_sign_in(app):
    service, _ = signed_in(app)
    before = len(service.seen)
    answer = app.post(f"{BASE}/features/connectors/test", json={})
    assert answer.status_code == 200 and answer.json()["ok"] is True, answer.text
    assert not any(r.url.path.endswith("/token") for r in service.seen[before:])


# --- Pure parts -----------------------------------------------------------------------------------


def test_the_well_known_addresses_follow_the_rfcs():
    assert connector_sign_in.resource_metadata_urls("https://a.example.com/mcp") == [
        "https://a.example.com/.well-known/oauth-protected-resource/mcp",
        "https://a.example.com/.well-known/oauth-protected-resource",
    ]
    assert connector_sign_in.server_metadata_urls("https://a.example.com") == [
        "https://a.example.com/.well-known/oauth-authorization-server",
        "https://a.example.com/.well-known/openid-configuration",
    ]
    assert connector_sign_in.server_metadata_urls("https://a.example.com/t/1") == [
        "https://a.example.com/.well-known/oauth-authorization-server/t/1",
        "https://a.example.com/.well-known/openid-configuration/t/1",
        "https://a.example.com/t/1/.well-known/openid-configuration",
    ]


def test_a_sign_in_error_has_every_language():
    exc = SignInError(502, "upstream", "unreachable", host="x.example.com")
    assert set(exc.words) == {"en", "fr", "es", "zh"}
    for words in connector_sign_in._WORDS.values():
        assert set(words) == {"en", "fr", "es", "zh"}
