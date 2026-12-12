"""The Accounts screen's routes (docs/hub-api.md §28): no answer ever holds a secret, the
sign-ins of Google (app and web) and Microsoft (device code), pause and removal."""

import asyncio
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import respx
from fastapi import FastAPI
from test_accounts import env, google_account, no_check
from test_hub_autonomy import _pair, assert_error
from test_oauth import FIXTURES, id_token

from lineup_agent import main
from lineup_agent.accounts import (
    ACCOUNTS_FILE,
    GOOGLE_CALLBACK_PATH,
    AccountsRuntime,
    AccountStore,
)
from lineup_agent.config import LINEUP_GOOGLE_IOS_CLIENT_ID, LINEUP_MICROSOFT_CLIENT_ID
from lineup_agent.hub import install
from lineup_agent.hub_accounts import router
from lineup_agent.hub_store import HubStore
from lineup_agent.oauth import GOOGLE_REVOKE_URL, GOOGLE_TOKEN_URL
from lineup_agent.tools.calendar_google import API as GOOGLE_API

BASE = "/hub/v1"
MS = "https://login.microsoftonline.com/common/oauth2/v2.0"
SECRETS = (
    "1//refresh",
    "app-password-1",
    "1//from-the-app",
    "ms-refresh",
    "4/0Acode",
    "verifier-0123456789",
)


class Client:
    def __init__(self, http: httpx.AsyncClient, token: str, app: FastAPI) -> None:
        self.http, self.token, self.app = http, token, app
        self.answers: list[str] = []

    @property
    def accounts(self) -> AccountsRuntime:
        return self.app.state.accounts

    async def call(self, method: str, path: str, body=None, **headers):
        sent = {"Authorization": f"Bearer {self.token}", **headers}
        answer = await self.http.request(method, f"{BASE}{path}", json=body, headers=sent)
        self.answers.append(answer.text)
        return answer


class Sleeper:
    """The device code polling, run by the test one round at a time."""

    def __init__(self) -> None:
        self.rounds = asyncio.Queue()

    async def __call__(self, _seconds: float) -> None:
        await self.rounds.get()


@pytest.fixture
async def hub(tmp_path: Path):
    app = FastAPI()
    install(app)
    app.include_router(router)
    app.add_api_route(GOOGLE_CALLBACK_PATH, main.google_account_callback)
    store = HubStore(tmp_path / "hub" / "hub.sqlite")
    app.state.hub = store
    settings = env(
        tmp_path,
        google_ios_client_id="ios-id.apps.googleusercontent.com",
        google_web_client_id="web-id.apps.googleusercontent.com",
        google_web_client_secret="web-secret",
        microsoft_client_id="ms-client",
        public_url="https://agent.example.com",
    )
    app.state.settings = settings
    async with httpx.AsyncClient() as outside:
        app.state.accounts = AccountsRuntime(
            settings,
            outside,
            AccountStore(tmp_path / ACCOUNTS_FILE),
            check=no_check,
            sleep=Sleeper(),
        )
        token = _pair(store, "app", "ios", None)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://hub") as http:
            client = Client(http, token, app)
            yield client
        await app.state.accounts.close()
    # Whatever happened, no answer carried a secret.
    for text in client.answers:
        for secret in SECRETS:
            assert secret not in text


async def test_the_providers_say_what_this_server_can_do(hub):
    answer = await hub.call("GET", "/accounts")
    assert answer.status_code == 200, answer.text
    providers = {p["id"]: p for p in answer.json()["providers"]}
    assert set(providers) == {
        "icloud",
        "google",
        "microsoft",
        "fastmail",
        "hostinger",
        "ovh",
        "other",
    }
    google = providers["google"]
    assert google["auth"] == ["oauth", "password"] and google["password_services"] == ["mail"]
    assert google["oauth"]["app"]["redirect_uri"] == (
        "com.googleusercontent.apps.ios-id:/oauth2redirect"
    )
    assert google["oauth"]["web"] is True
    assert providers["microsoft"]["oauth"]["kind"] == "device_code"
    assert answer.json()["accounts"] == []


@respx.mock
async def test_by_default_google_and_microsoft_sign_in_with_lineups_shared_clients(hub):
    hub.accounts.settings = env(Path(hub.accounts.store.path).parent)
    providers = {p["id"]: p for p in (await hub.call("GET", "/accounts")).json()["providers"]}
    assert providers["microsoft"]["auth"] == ["oauth"]
    assert providers["microsoft"]["oauth"]["kind"] == "device_code"
    devicecode = respx.post(f"{MS}/devicecode").respond(
        200, json=json.loads((FIXTURES / "microsoft-devicecode.json").read_text())
    )
    started = await hub.call(
        "POST", "/accounts/oauth/microsoft", {"services": {"mail": {"on": True}}}
    )
    assert started.status_code == 201, started.text
    asked = parse_qs(devicecode.calls.last.request.content.decode())
    assert asked["client_id"] == [LINEUP_MICROSOFT_CLIENT_ID]
    await hub.call("DELETE", f"/accounts/flows/{started.json()['flow']['id']}")
    google = providers["google"]
    assert google["auth"] == ["oauth", "password"] and google["oauth"]["web"] is False
    assert google["oauth"]["app"]["client_id"] == LINEUP_GOOGLE_IOS_CLIENT_ID
    assert google["oauth"]["app"]["redirect_uri"] == (
        "com.googleusercontent.apps.814447775749-d7k68jif2mbhdg60u50nn4e2v303j8qp:/oauth2redirect"
    )
    # Empty turns either sign-in off: Gmail on its app password only, no Microsoft.
    hub.accounts.settings = env(
        Path(hub.accounts.store.path).parent, google_ios_client_id="", microsoft_client_id=""
    )
    providers = {p["id"]: p for p in (await hub.call("GET", "/accounts")).json()["providers"]}
    assert providers["google"]["auth"] == ["password"] and "microsoft" not in providers
    answer = await hub.call(
        "POST", "/accounts/oauth/microsoft", {"services": {"mail": {"on": True}}}
    )
    assert_error(answer, 409, "not_available")


async def test_a_password_account_is_added_and_its_password_never_comes_back(hub):
    body = {
        "provider": "fastmail",
        "address": "jo@example.com",
        "password": "app-password-1",
        "services": {"mail": {"on": True, "access": "write"}, "contacts": {"on": True}},
    }
    added = await hub.call("POST", "/accounts", body, **{"Idempotency-Key": "add-1"})
    assert added.status_code == 201, added.text
    account = added.json()["account"]
    assert account["source"] == "app" and account["status"] == "ok"
    assert account["services"]["mail"] == {
        "on": True,
        "paused": False,
        "access": "write",
        "realtime": True,
        "send": False,
        "send_available": False,
        "send_why": None,
    }
    assert account["services"]["contacts"]["on"] is True
    assert account["services"]["calendar"]["on"] is False
    replay = await hub.call("POST", "/accounts", body, **{"Idempotency-Key": "add-1"})
    assert replay.headers.get("Idempotent-Replayed") == "true"
    assert_error(await hub.call("POST", "/accounts", body), 409, "exists")
    # Kept on the server only, in a file only it reads.
    kept = hub.accounts.store.path
    assert "app-password-1" in kept.read_text() and oct(kept.stat().st_mode)[-3:] == "600"


async def test_a_refused_password_says_which_field(hub):
    async def refuse(account, password, services):
        from lineup_agent.accounts import AccountError

        raise AccountError(422, "sign_in_failed", "The mail server refused the login.", "password")

    hub.accounts.check = refuse
    body = {
        "provider": "icloud",
        "address": "sam@example.com",
        "password": "nope",
        "services": {"mail": {"on": True}},
    }
    assert_error(await hub.call("POST", "/accounts", body), 422, "sign_in_failed", "password")
    assert hub.accounts.accounts == []


async def test_pause_choose_and_remove(hub):
    hub.accounts.store.accounts.append(google_account())
    paused = await hub.call("PATCH", "/accounts/acc_0000000a", {"paused": True})
    assert paused.json()["account"]["status"] == "paused"
    assert hub.accounts.mail_accounts() == []
    changed = await hub.call(
        "PATCH",
        "/accounts/acc_0000000a",
        {
            "paused": False,
            "services": {"calendar": {"calendars": [{"id": "family", "show": True}]}},
        },
    )
    calendars = changed.json()["account"]["services"]["calendar"]["calendars"]
    assert [c["show"] for c in calendars] == [True, True]
    assert_error(
        await hub.call("PATCH", "/accounts/acc_0000000a", {"services": {"contacts": {"on": True}}}),
        409,
        "not_available",
    )
    assert_error(
        await hub.call("PATCH", "/accounts/acc_99999999", {"paused": True}), 404, "not_found"
    )
    with respx.mock:
        revoke = respx.post(GOOGLE_REVOKE_URL).respond(200)
        assert (await hub.call("DELETE", "/accounts/acc_0000000a")).status_code == 204
    assert revoke.called and hub.accounts.accounts == []
    assert (await hub.call("DELETE", "/accounts/acc_0000000a")).status_code == 204


@respx.mock
async def test_google_from_the_apple_app_exchanges_the_code_on_the_server(hub):
    exchange = respx.post(GOOGLE_TOKEN_URL).respond(
        200,
        json={
            "access_token": "ya29.a",
            "expires_in": 3600,
            "refresh_token": "1//from-the-app",
            "scope": "openid email https://www.googleapis.com/auth/calendar.events "
            "https://www.googleapis.com/auth/calendar.calendarlist.readonly",
            "id_token": id_token(email="sam@example.com"),
        },
    )
    respx.get(f"{GOOGLE_API}/users/me/calendarList").respond(
        200, json=json.loads((FIXTURES / "google-calendar-list.json").read_text())
    )
    body = {
        "code": "4/0Acode",
        "code_verifier": "verifier-0123456789-0123456789-0123456789",
        "redirect_uri": "com.googleusercontent.apps.ios-id:/oauth2redirect",
        "services": {"calendar": {"on": True, "access": "read"}},
    }
    added = await hub.call("POST", "/accounts/oauth/google/app", body)
    assert added.status_code == 201, added.text
    account = added.json()["account"]
    assert account["address"] == "sam@example.com" and account["auth"] == "oauth"
    assert [c["show"] for c in account["services"]["calendar"]["calendars"]] == [True, True, False]
    sent = parse_qs(exchange.calls[0].request.content.decode())
    assert (
        sent["client_id"] == ["ios-id.apps.googleusercontent.com"] and "client_secret" not in sent
    )
    wrong = {**body, "redirect_uri": "https://evil.example/cb"}
    assert_error(
        await hub.call("POST", "/accounts/oauth/google/app", wrong), 422, "invalid", "code"
    )
    # A read-only sign-in already holds the write scopes: no new sign-in to ask to write.
    write = {"services": {"calendar": {"access": "write"}}}
    switched = await hub.call("PATCH", f"/accounts/{account['id']}", write)
    assert switched.status_code == 200, switched.text


@respx.mock
async def test_google_from_the_web_app_comes_back_through_the_server(hub):
    exchange = respx.post(GOOGLE_TOKEN_URL).respond(
        200,
        json={
            "access_token": "ya29.a",
            "expires_in": 3600,
            "refresh_token": "1//refresh",
            "scope": "openid email https://www.googleapis.com/auth/calendar.events "
            "https://www.googleapis.com/auth/calendar.calendarlist.readonly",
            "id_token": id_token(email="sam@example.com"),
        },
    )
    respx.get(f"{GOOGLE_API}/users/me/calendarList").respond(
        200, json=json.loads((FIXTURES / "google-calendar-list.json").read_text())
    )
    # Gmail takes an app password: the sign-in is for the calendar.
    assert_error(
        await hub.call("POST", "/accounts/oauth/google/web", {"services": {"mail": {"on": True}}}),
        409,
        "not_available",
        "services",
    )
    started = await hub.call(
        "POST",
        "/accounts/oauth/google/web",
        {"services": {"calendar": {"on": True, "access": "write"}}},
    )
    assert started.status_code == 201, started.text
    flow = started.json()["flow"]
    query = parse_qs(urlsplit(flow["authorize_url"]).query)
    assert query["redirect_uri"] == ["https://agent.example.com/v1/accounts/google/callback"]
    assert query["code_challenge_method"] == ["S256"] and query["access_type"] == ["offline"]
    assert "calendar.events" in query["scope"][0] and "mail.google.com" not in query["scope"][0]
    state = query["state"][0]
    # A made-up state lets nothing in.
    stranger = await hub.http.get(f"{GOOGLE_CALLBACK_PATH}?state=forged&code=4/0Acode")
    assert stranger.status_code == 404 and not exchange.called
    back = await hub.http.get(f"{GOOGLE_CALLBACK_PATH}?state={state}&code=4/0Acode")
    assert back.status_code == 303
    assert back.headers["location"] == f"/lineup/settings/accounts?flow={flow['id']}"
    sent = parse_qs(exchange.calls[0].request.content.decode())
    assert sent["client_secret"] == ["web-secret"] and len(sent["code_verifier"][0]) >= 43
    done = (await hub.call("GET", f"/accounts/flows/{flow['id']}")).json()["flow"]
    assert done["status"] == "done" and done["authorize_url"] is None
    assert done["account"]["services"]["calendar"]["on"] is True
    assert done["account"]["services"]["mail"] is None
    # The state works once.
    again = await hub.http.get(f"{GOOGLE_CALLBACK_PATH}?state={state}&code=4/0Acode")
    assert again.status_code == 404


async def test_a_google_web_sign_in_cancelled_by_the_user(hub):
    started = await hub.call(
        "POST", "/accounts/oauth/google/web", {"services": {"calendar": {"on": True}}}
    )
    flow = started.json()["flow"]
    state = parse_qs(urlsplit(flow["authorize_url"]).query)["state"][0]
    back = await hub.http.get(f"{GOOGLE_CALLBACK_PATH}?state={state}&error=access_denied")
    assert back.status_code == 303
    ended = (await hub.call("GET", f"/accounts/flows/{flow['id']}")).json()["flow"]
    assert ended["status"] == "declined" and hub.accounts.accounts == []


@respx.mock
async def test_microsoft_signs_in_with_a_code_typed_elsewhere(hub):
    devicecode = respx.post(f"{MS}/devicecode").respond(
        200, json=json.loads((FIXTURES / "microsoft-devicecode.json").read_text())
    )
    answers = [
        httpx.Response(400, json={"error": "authorization_pending"}),
        httpx.Response(
            200,
            json={
                "access_token": "graph",
                "expires_in": 3600,
                "refresh_token": "ms-refresh",
                "scope": "https://graph.microsoft.com/Calendars.ReadWrite",
                "id_token": id_token(preferred_username="jo@example.com"),
            },
        ),
    ]
    respx.post(f"{MS}/token").mock(side_effect=answers)
    respx.get("https://graph.microsoft.com/v1.0/me/calendars").respond(
        200, json=json.loads((FIXTURES / "graph-calendars.json").read_text())
    )
    started = await hub.call(
        "POST",
        "/accounts/oauth/microsoft",
        {
            "services": {
                "mail": {"on": True, "access": "write"},
                "calendar": {"on": True, "access": "write"},
            }
        },
    )
    assert started.status_code == 201, started.text
    flow = started.json()["flow"]
    assert flow["user_code"] == "FX7KQ2HPL" and flow["status"] == "waiting"
    assert flow["verification_uri"] == "https://microsoft.com/devicelogin"
    sleeper: Sleeper = hub.accounts.sleep
    await sleeper.rounds.put(None)
    await asyncio.sleep(0.05)
    assert (await hub.call("GET", f"/accounts/flows/{flow['id']}")).json()["flow"][
        "status"
    ] == "waiting"
    await sleeper.rounds.put(None)
    for _ in range(50):
        await asyncio.sleep(0.01)
        done = (await hub.call("GET", f"/accounts/flows/{flow['id']}")).json()["flow"]
        if done["status"] != "waiting":
            break
    assert done["status"] == "done", done
    account = done["account"]
    assert account["provider"] == "microsoft" and account["address"] == "jo@example.com"
    assert account["services"]["mail"]["access"] == "write"
    assert [c["default"] for c in account["services"]["calendar"]["calendars"]] == [True, False]
    (mailbox,) = hub.accounts.mail_accounts()
    assert mailbox.oauth == "microsoft" and mailbox.host == "outlook.office365.com"
    # Graph first (the token answered is for it), then Outlook's IMAP and, with mail in
    # read and write, SMTP for sending.
    scope = parse_qs(devicecode.calls.last.request.content.decode())["scope"][0].split()
    assert scope[0].startswith("https://graph.microsoft.com/")
    assert "https://outlook.office.com/IMAP.AccessAsUser.All" in scope
    assert "https://outlook.office.com/SMTP.Send" in scope
    assert mailbox.oauth_sends and mailbox.smtp_server == "smtp.office365.com"


@respx.mock
async def test_a_microsoft_sign_in_can_be_given_up(hub):
    respx.post(f"{MS}/devicecode").respond(
        200, json=json.loads((FIXTURES / "microsoft-devicecode.json").read_text())
    )
    started = await hub.call(
        "POST", "/accounts/oauth/microsoft", {"services": {"mail": {"on": True}}}
    )
    flow_id = started.json()["flow"]["id"]
    assert (await hub.call("DELETE", f"/accounts/flows/{flow_id}")).status_code == 204
    ended = (await hub.call("GET", f"/accounts/flows/{flow_id}")).json()["flow"]
    assert ended["status"] == "declined" and ended["user_code"] is None
    assert_error(await hub.call("GET", "/accounts/flows/f_000000000000"), 404, "not_found")


async def test_turned_off_the_routes_say_so(hub):
    hub.app.state.settings = env(Path(hub.accounts.store.path).parent, accounts_in_app=False)
    assert_error(await hub.call("GET", "/accounts"), 404, "not_found")
