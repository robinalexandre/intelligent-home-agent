"""OAuth sign-ins for the accounts of the Lineup app (accounts.py, docs/accounts.md):
Google (authorization code with PKCE) and Microsoft (the device code flow), and the access
tokens their refresh tokens give.

Public clients only: no client secret except a Google web client's, which Google asks for
even with PKCE. The refresh token stays on the server; nothing here logs a token or the
provider's answer to a refused one.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import secrets
import threading
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import httpx

log = logging.getLogger(__name__)

GOOGLE_AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105
GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
MICROSOFT_LOGIN = "https://login.microsoftonline.com"

GOOGLE_CALENDAR = (
    "https://www.googleapis.com/auth/calendar.events "
    "https://www.googleapis.com/auth/calendar.calendarlist.readonly"
)
# Google checks the requested scopes against the Cloud project's list as exact strings, so
# every calendar sign-in asks for these two; reading only is Lineup's own choice (it never
# writes).
GOOGLE_SCOPES = {
    "base": "openid email",
    "mail": "https://mail.google.com/",
    "calendar_read": GOOGLE_CALENDAR,
    "calendar_write": GOOGLE_CALENDAR,
}
# What accounts signed in before that held for reading: still counts as read access.
GOOGLE_LEGACY_CALENDAR_READ = "https://www.googleapis.com/auth/calendar.readonly"
MICROSOFT_SCOPES = {
    "base": "openid profile email offline_access",
    "mail": "https://outlook.office.com/IMAP.AccessAsUser.All",
    # Asked with mail's "write" access only: sending is never asked of a mailbox read-only.
    "mail_send": "https://outlook.office.com/SMTP.Send",
    "calendar_read": "https://graph.microsoft.com/Calendars.Read",
    "calendar_write": "https://graph.microsoft.com/Calendars.ReadWrite",
}
# A Microsoft access token is for one resource: Graph for the calendar, Outlook for IMAP
# and SMTP (one token serves both).
MICROSOFT_RESOURCES = {
    "calendar": ("https://graph.microsoft.com/",),
    "mail": ("https://outlook.office.com/",),
}
# Taken from an access token's life, so it is renewed before it lapses.
EARLY_SECONDS = 120
TIMEOUT = 20.0


class SignInError(Exception):
    """The provider refused: a code, a refresh token (``expired``: sign in again)."""

    def __init__(self, message: str, *, expired: bool = False) -> None:
        super().__init__(message)
        self.expired = expired


class Unreachable(Exception):
    """The provider did not answer."""


def pkce_pair() -> tuple[str, str]:
    """A code verifier (RFC 7636: 43 to 128 unreserved characters) and its S256 challenge."""
    verifier = secrets.token_urlsafe(48)
    return verifier, pkce_challenge(verifier)


def pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def id_claims(id_token: str | None) -> dict[str, Any]:
    """The claims of an ID token, read without checking its signature: it came straight from
    the provider's token endpoint over TLS, and only names the account for the user."""
    if not id_token or id_token.count(".") != 2:
        return {}
    payload = id_token.split(".")[1]
    try:
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (ValueError, UnicodeDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def scopes_for(table: dict[str, str], services: dict[str, str]) -> str:
    """The scopes of the services chosen: ``{"mail": "read"|"write", "calendar": ...}``."""
    words = table["base"].split()
    if "mail" in services:
        words += table["mail"].split()
        if services["mail"] == "write":
            words += table.get("mail_send", "").split()
    if (access := services.get("calendar")) is not None:
        words += table["calendar_write" if access == "write" else "calendar_read"].split()
    return " ".join(dict.fromkeys(words))


@dataclass
class Tokens:
    refresh_token: str
    scope: str
    access_token: str | None = None
    expires_at: float = 0.0
    id_token: str | None = None
    expires_in: float = 3600.0

    @property
    def claims(self) -> dict[str, Any]:
        return id_claims(self.id_token)


def _tokens(data: dict[str, Any], refresh: str | None = None, now: float | None = None) -> Tokens:
    if "access_token" not in data:
        raise SignInError("no access token in the answer")
    moment = time.time() if now is None else now
    return Tokens(
        refresh_token=str(data.get("refresh_token") or refresh or ""),
        scope=str(data.get("scope") or ""),
        access_token=str(data["access_token"]),
        expires_at=moment + float(data.get("expires_in") or 3600),
        expires_in=float(data.get("expires_in") or 3600),
        id_token=data.get("id_token"),
    )


def _refused(response: httpx.Response) -> SignInError:
    try:
        error = str(response.json().get("error") or "")
    except ValueError:
        error = ""
    expired = error in {"invalid_grant", "interaction_required", "consent_required"}
    return SignInError(f"the provider refused ({error or response.status_code})", expired=expired)


@dataclass(frozen=True)
class OAuthClient:
    """One provider's token endpoint and the client id that talks to it."""

    provider: str
    token_url: str
    client_id: str
    client_secret: str | None = None

    def _form(self, extra: dict[str, str]) -> dict[str, str]:
        form = {"client_id": self.client_id, **extra}
        if self.client_secret:
            form["client_secret"] = self.client_secret
        return form

    async def _post(self, http: httpx.AsyncClient, form: dict[str, str]) -> httpx.Response:
        try:
            return await http.post(self.token_url, data=self._form(form), timeout=TIMEOUT)
        except httpx.HTTPError as exc:
            raise Unreachable(type(exc).__name__) from exc

    async def exchange(
        self, http: httpx.AsyncClient, code: str, verifier: str, redirect_uri: str
    ) -> Tokens:
        """An authorization code for tokens (RFC 6749 §4.1.3, with PKCE)."""
        response = await self._post(
            http,
            {
                "grant_type": "authorization_code",
                "code": code,
                "code_verifier": verifier,
                "redirect_uri": redirect_uri,
            },
        )
        if response.status_code != 200:
            raise _refused(response)
        tokens = _tokens(response.json())
        if not tokens.refresh_token:
            raise SignInError("no refresh token: the sign-in must ask for offline access")
        return tokens

    def _refresh_form(self, refresh_token: str, scope: str | None) -> dict[str, str]:
        form = {"grant_type": "refresh_token", "refresh_token": refresh_token}
        if scope:
            form["scope"] = scope
        return form

    async def refresh(
        self, http: httpx.AsyncClient, refresh_token: str, scope: str | None = None
    ) -> Tokens:
        response = await self._post(http, self._refresh_form(refresh_token, scope))
        if response.status_code != 200:
            raise _refused(response)
        return _tokens(response.json(), refresh_token)

    def refresh_sync(self, refresh_token: str, scope: str | None = None) -> Tokens:
        try:
            with httpx.Client(timeout=TIMEOUT) as http:
                response = http.post(
                    self.token_url, data=self._form(self._refresh_form(refresh_token, scope))
                )
        except httpx.HTTPError as exc:
            raise Unreachable(type(exc).__name__) from exc
        if response.status_code != 200:
            raise _refused(response)
        return _tokens(response.json(), refresh_token)


def google_client(client_id: str, secret: str | None = None) -> OAuthClient:
    return OAuthClient("google", GOOGLE_TOKEN_URL, client_id, secret)


def microsoft_client(client_id: str, tenant: str = "common") -> OAuthClient:
    return OAuthClient("microsoft", f"{MICROSOFT_LOGIN}/{tenant}/oauth2/v2.0/token", client_id)


async def revoke_google(http: httpx.AsyncClient, token: str) -> None:
    """Best effort: the user can also remove the access at myaccount.google.com."""
    try:
        await http.post(GOOGLE_REVOKE_URL, data={"token": token}, timeout=TIMEOUT)
    except httpx.HTTPError as exc:
        log.warning("Google sign-in not revoked (%s)", type(exc).__name__)


# --- Microsoft's device code flow (RFC 8628) ------------------------------------------------


@dataclass
class DeviceCode:
    device_code: str
    user_code: str
    verification_uri: str
    expires_at: float
    interval: float


async def start_device_code(
    http: httpx.AsyncClient, client: OAuthClient, tenant: str, scope: str
) -> DeviceCode:
    try:
        response = await http.post(
            f"{MICROSOFT_LOGIN}/{tenant}/oauth2/v2.0/devicecode",
            data={"client_id": client.client_id, "scope": scope},
            timeout=TIMEOUT,
        )
    except httpx.HTTPError as exc:
        raise Unreachable(type(exc).__name__) from exc
    if response.status_code != 200:
        raise _refused(response)
    data = response.json()
    return DeviceCode(
        device_code=str(data["device_code"]),
        user_code=str(data["user_code"]),
        verification_uri=str(data.get("verification_uri") or "https://microsoft.com/devicelogin"),
        expires_at=time.time() + float(data.get("expires_in") or 900),
        interval=float(data.get("interval") or 5),
    )


async def poll_device_code(
    http: httpx.AsyncClient,
    client: OAuthClient,
    code: DeviceCode,
    *,
    sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
    clock: Callable[[], float] = time.time,
) -> Tokens:
    """Asks for the tokens every ``interval`` until the user signed in (RFC 8628 §3.4):
    ``authorization_pending`` waits, ``slow_down`` waits 5 s more each time; the code
    expired or the user declined raise ``SignInError``."""
    interval = code.interval
    while True:
        await sleep(interval)
        if clock() >= code.expires_at:
            raise SignInError("expired_token")
        response = await client._post(
            http,
            {
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                "device_code": code.device_code,
            },
        )
        if response.status_code == 200:
            return _tokens(response.json())
        try:
            error = str(response.json().get("error") or "")
        except ValueError:
            error = ""
        if error == "authorization_pending":
            continue
        if error == "slow_down":
            interval += 5
            continue
        if error in {"authorization_declined", "access_denied"}:
            raise SignInError("authorization_declined")
        if error in {"expired_token", "code_expired"}:
            raise SignInError("expired_token")
        raise SignInError(f"the provider refused ({error or response.status_code})")


# --- Access tokens from a refresh token --------------------------------------------------------


@dataclass
class _Cached:
    token: str
    expires_at: float


@dataclass
class TokenManager:
    """The access tokens of one sign-in, renewed from its refresh token when they lapse.

    ``purposes`` maps what a token is for ("mail", "calendar") to the scope asked when
    renewing it: Microsoft gives a token for one resource at a time, Google one for all.
    ``on_refresh_token`` is told when the provider rotates the refresh token, to keep it;
    ``on_expired`` when it refuses it (the user must sign in again)."""

    client: OAuthClient
    refresh_token: str
    purposes: dict[str, str | None] = field(default_factory=dict)
    on_refresh_token: Callable[[str], None] | None = None
    on_expired: Callable[[], None] | None = None
    clock: Callable[[], float] = time.time
    _cache: dict[str, _Cached] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def seed(self, purpose: str, tokens: Tokens) -> None:
        if tokens.access_token:
            self._cache[purpose] = _Cached(tokens.access_token, self.clock() + tokens.expires_in)

    def _fresh(self, purpose: str) -> str | None:
        cached = self._cache.get(purpose)
        if cached and cached.expires_at - EARLY_SECONDS > self.clock():
            return cached.token
        return None

    def _keep(self, purpose: str, tokens: Tokens) -> str:
        assert tokens.access_token is not None
        self._cache[purpose] = _Cached(tokens.access_token, self.clock() + tokens.expires_in)
        if tokens.refresh_token and tokens.refresh_token != self.refresh_token:
            self.refresh_token = tokens.refresh_token
            if self.on_refresh_token is not None:
                self.on_refresh_token(tokens.refresh_token)
        return tokens.access_token

    def _expired(self, exc: SignInError) -> None:
        if exc.expired and self.on_expired is not None:
            self.on_expired()

    async def access_token(self, http: httpx.AsyncClient, purpose: str) -> str:
        if (token := self._fresh(purpose)) is not None:
            return token
        try:
            tokens = await self.client.refresh(http, self.refresh_token, self.purposes.get(purpose))
        except SignInError as exc:
            self._expired(exc)
            raise
        with self._lock:
            return self._keep(purpose, tokens)

    def access_token_sync(self, purpose: str) -> str:
        """The same from a worker thread (the IMAP login of tools/mail.py)."""
        with self._lock:
            if (token := self._fresh(purpose)) is not None:
                return token
            try:
                tokens = self.client.refresh_sync(self.refresh_token, self.purposes.get(purpose))
            except SignInError as exc:
                self._expired(exc)
                raise
            return self._keep(purpose, tokens)
