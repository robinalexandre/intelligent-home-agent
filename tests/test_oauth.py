"""OAuth for the accounts (oauth.py): PKCE, Microsoft's device code flow, tokens renewed.
Recorded answers only, no live call."""

import base64
import json
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest
import respx

from lineup_agent.oauth import (
    GOOGLE_SCOPES,
    GOOGLE_TOKEN_URL,
    MICROSOFT_SCOPES,
    SignInError,
    TokenManager,
    google_client,
    id_claims,
    microsoft_client,
    pkce_challenge,
    pkce_pair,
    poll_device_code,
    scopes_for,
    start_device_code,
)

FIXTURES = Path(__file__).parent / "fixtures" / "accounts"
MS_TOKEN = "https://login.microsoftonline.com/common/oauth2/v2.0/token"
MS_DEVICE = "https://login.microsoftonline.com/common/oauth2/v2.0/devicecode"


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def id_token(**claims) -> str:
    def part(data: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()

    return f"{part({'alg': 'RS256'})}.{part(claims)}.c2ln"


def form(request: httpx.Request) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(request.content.decode()).items()}


class Clock:
    def __init__(self, now: float = 1_000_000.0) -> None:
        self.now = now
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def test_pkce_matches_rfc_7636_and_makes_valid_verifiers():
    # Computed apart: printf %s <verifier> | openssl dgst -sha256 -binary | base64url.
    verifier = "dBjftJeZ4CVP-mJ92K9F7O-fqBCzS3a6XsA8lDCWG0Q"
    assert pkce_challenge(verifier) == "wueB-rBC7Molal2J5JoVWjZplXmAUez902KnRLaQ0tU"
    made, challenge = pkce_pair()
    assert 43 <= len(made) <= 128 and set(made) <= set(
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~"
    )
    assert challenge == pkce_challenge(made)


def test_scopes_follow_the_services_ticked():
    wanted = (
        "openid email https://www.googleapis.com/auth/calendar.events "
        "https://www.googleapis.com/auth/calendar.calendarlist.readonly"
    )
    assert scopes_for(GOOGLE_SCOPES, {"calendar": "read"}) == wanted
    assert scopes_for(GOOGLE_SCOPES, {"calendar": "write"}) == wanted
    assert "calendar.readonly" not in " ".join(GOOGLE_SCOPES.values())
    both = scopes_for(MICROSOFT_SCOPES, {"mail": "write", "calendar": "write"}).split()
    assert "https://outlook.office.com/IMAP.AccessAsUser.All" in both
    assert "https://graph.microsoft.com/Calendars.ReadWrite" in both
    assert "offline_access" in both
    assert "https://outlook.office.com/SMTP.Send" in both


def test_sending_is_asked_only_with_mail_in_read_and_write():
    read = scopes_for(MICROSOFT_SCOPES, {"mail": "read"}).split()
    assert read == [
        "openid",
        "profile",
        "email",
        "offline_access",
        "https://outlook.office.com/IMAP.AccessAsUser.All",
    ]
    calendar = scopes_for(MICROSOFT_SCOPES, {"calendar": "write"})
    assert "outlook.office.com" not in calendar
    # Google's mail scope covers SMTP itself: nothing is added.
    google = scopes_for(GOOGLE_SCOPES, {"mail": "write"}).split()
    assert google == ["openid", "email", "https://mail.google.com/"]


def test_id_claims_reads_the_payload_and_survives_garbage():
    assert id_claims(id_token(email="sam@example.com"))["email"] == "sam@example.com"
    assert id_claims("not-a-token") == {} and id_claims(None) == {}


@respx.mock
async def test_the_device_code_flow_waits_slows_down_and_gets_the_tokens():
    respx.post(MS_DEVICE).respond(200, json=fixture("microsoft-devicecode.json"))
    answers = iter(
        [
            httpx.Response(400, json={"error": "authorization_pending"}),
            httpx.Response(400, json={"error": "slow_down"}),
            httpx.Response(400, json={"error": "authorization_pending"}),
            httpx.Response(
                200,
                json={
                    "token_type": "Bearer",
                    "scope": "https://graph.microsoft.com/Calendars.Read",
                    "expires_in": 3600,
                    "access_token": "graph-access",
                    "refresh_token": "ms-refresh-1",
                    "id_token": id_token(preferred_username="jo@example.com"),
                },
            ),
        ]
    )
    token_route = respx.post(MS_TOKEN).mock(side_effect=lambda _: next(answers))
    client = microsoft_client("client-id")
    clock = Clock()
    async with httpx.AsyncClient() as http:
        code = await start_device_code(http, client, "common", "openid offline_access")
        assert code.user_code == "FX7KQ2HPL" and code.interval == 5
        tokens = await poll_device_code(http, client, code, sleep=clock.sleep, clock=clock)
    assert tokens.refresh_token == "ms-refresh-1"
    assert tokens.claims["preferred_username"] == "jo@example.com"
    # 5, 5, then 10 after slow_down, 10.
    assert clock.slept == [5, 5, 10, 10]
    sent = form(token_route.calls[0].request)
    assert sent["grant_type"] == "urn:ietf:params:oauth:grant-type:device_code"
    assert sent["client_id"] == "client-id" and "client_secret" not in sent


@pytest.mark.parametrize(
    ("answer", "outcome"),
    [
        ({"error": "authorization_declined"}, "authorization_declined"),
        ({"error": "expired_token"}, "expired_token"),
    ],
)
@respx.mock
async def test_the_device_code_flow_ends_when_declined_or_expired(answer, outcome):
    respx.post(MS_DEVICE).respond(200, json=fixture("microsoft-devicecode.json"))
    respx.post(MS_TOKEN).respond(400, json=answer)
    client = microsoft_client("client-id")
    clock = Clock()
    async with httpx.AsyncClient() as http:
        code = await start_device_code(http, client, "common", "openid")
        with pytest.raises(SignInError, match=outcome):
            await poll_device_code(http, client, code, sleep=clock.sleep, clock=clock)


@respx.mock
async def test_the_device_code_expires_by_the_clock_too():
    respx.post(MS_DEVICE).respond(
        200, json={**fixture("microsoft-devicecode.json"), "expires_in": 12}
    )
    respx.post(MS_TOKEN).respond(400, json={"error": "authorization_pending"})
    client = microsoft_client("client-id")
    clock = Clock()
    async with httpx.AsyncClient() as http:
        code = await start_device_code(http, client, "common", "openid")
        code.expires_at = clock() + 12
        with pytest.raises(SignInError, match="expired_token"):
            await poll_device_code(http, client, code, sleep=clock.sleep, clock=clock)
    assert len(clock.slept) == 3


@respx.mock
async def test_a_pkce_code_is_exchanged_without_a_secret_for_an_ios_client():
    route = respx.post(GOOGLE_TOKEN_URL).respond(
        200,
        json={
            "access_token": "ya29.access",
            "expires_in": 3599,
            "refresh_token": "1//google-refresh",
            "scope": "openid https://www.googleapis.com/auth/calendar.readonly",
            "token_type": "Bearer",
            "id_token": id_token(email="sam@example.com"),
        },
    )
    async with httpx.AsyncClient() as http:
        tokens = await google_client("ios-id.apps.googleusercontent.com").exchange(
            http, "4/0Acode", "verifier-123", "com.googleusercontent.apps.ios-id:/oauth2redirect"
        )
    sent = form(route.calls[0].request)
    assert sent == {
        "client_id": "ios-id.apps.googleusercontent.com",
        "grant_type": "authorization_code",
        "code": "4/0Acode",
        "code_verifier": "verifier-123",
        "redirect_uri": "com.googleusercontent.apps.ios-id:/oauth2redirect",
    }
    assert tokens.refresh_token == "1//google-refresh"
    assert tokens.claims["email"] == "sam@example.com"


@respx.mock
async def test_a_refused_code_says_so():
    respx.post(GOOGLE_TOKEN_URL).respond(400, json={"error": "invalid_grant"})
    async with httpx.AsyncClient() as http:
        with pytest.raises(SignInError) as caught:
            await google_client("id").exchange(http, "bad", "v", "x:/y")
    assert caught.value.expired


@respx.mock
async def test_tokens_are_renewed_cached_and_a_rotated_refresh_token_is_kept():
    route = respx.post(MS_TOKEN).respond(
        200,
        json={"access_token": "imap-access", "expires_in": 3600, "refresh_token": "rotated"},
    )
    kept: list[str] = []
    clock = Clock()
    manager = TokenManager(
        microsoft_client("client-id"),
        "first",
        {"mail": "https://outlook.office.com/IMAP.AccessAsUser.All offline_access"},
        kept.append,
        clock=clock,
    )
    async with httpx.AsyncClient() as http:
        assert await manager.access_token(http, "mail") == "imap-access"
        assert await manager.access_token(http, "mail") == "imap-access"
        assert route.call_count == 1
        clock.now += 3600
        await manager.access_token(http, "mail")
    assert route.call_count == 2
    assert kept == ["rotated"] and manager.refresh_token == "rotated"
    assert form(route.calls[0].request)["scope"].startswith("https://outlook.office.com/")


@respx.mock
def test_a_refused_refresh_token_asks_for_a_new_sign_in_from_a_thread_too():
    respx.post(GOOGLE_TOKEN_URL).respond(400, json={"error": "invalid_grant"})
    expired: list[bool] = []
    manager = TokenManager(google_client("id"), "old", on_expired=lambda: expired.append(True))
    with pytest.raises(SignInError):
        manager.access_token_sync("mail")
    assert expired == [True]
