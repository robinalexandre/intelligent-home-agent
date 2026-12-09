"""A connector's browser sign-in, made from the Lineup app (docs/connectors.md, hub-api.md §2.10):
the MCP authorization flow, OAuth 2.1 with PKCE, driven by the server.

1. The app asks the server to start (``SignIns.start``). The server finds the service's login
   endpoints (``discover``: the MCP server's ``WWW-Authenticate`` or its protected resource
   metadata, RFC 9728, then its authorization server's metadata, RFC 8414), registers itself
   as a client where the service allows it (RFC 7591), and answers the address of the login
   page, with a ``state`` and a PKCE challenge whose verifier never leaves the server.
2. The app opens that page (``ASWebAuthenticationSession`` on Apple, a tab on the web). The
   service sends the browser back to a callback of the app's own, never one of the server's:
   the shared link host's ``/h/<hub>/connectors/callback`` (Apple, caught by the session
   before anything loads) or the web app's ``/lineup/connectors/callback``. A self-hosted
   server needs no address reachable from the internet.
3. The app hands ``code`` and ``state`` to the server in a POST body (``SignIns.take``): the
   state is single-use, short-lived and bound to the device that started; the server
   exchanges the code with its verifier and keeps the tokens with the connector, write-only,
   like any secret of the app (feature_settings.py), bound to the connector's address.

Every address the server calls here goes through the guarded client: https only, public
addresses only, checked again at each connection. Nothing here logs a code, a state or a
token, and no token ever travels in a URL.
"""

from __future__ import annotations

import hashlib
import logging
import re
import secrets
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode, urlsplit

import httpx

from lineup_agent.feature_settings import SettingError
from lineup_agent.link_host import SHARED_LINK_HOST, SHARED_PREFIX, hub_host
from lineup_agent.oauth import id_claims, pkce_pair

log = logging.getLogger(__name__)

SIGN_IN_SECONDS = 600
PENDING_PER_DEVICE = 3
TIMEOUT = 15.0
WEB_CALLBACK = "/lineup/connectors/callback"
APP_CALLBACK = "/connectors/callback"
CLIENT_NAME = "Lineup"
PROTOCOL_VERSION = "2025-06-18"
_NAME = re.compile(r"\A[a-z][a-z0-9_]{0,19}\Z")
_SCOPE = re.compile(
    r"\A[\x21\x23-\x5B\x5D-\x7E]{1,200}(?: [\x21\x23-\x5B\x5D-\x7E]{1,200}){0,40}\Z"
)
_CLIENT_ID = re.compile(r"\A[\x21-\x7E]{1,200}\Z")
_LOOPBACK = {"localhost", "127.0.0.1", "[::1]", "::1"}


def _l(en: str, fr: str, es: str, zh: str) -> dict[str, str]:
    return {"en": en, "fr": fr, "es": es, "zh": zh}


_WORDS: dict[str, dict[str, str]] = {
    "unreachable": _l(
        "The server could not reach {host}.",
        "Le serveur n'a pas pu joindre {host}.",
        "El servidor no pudo contactar con {host}.",
        "服务器无法连接到 {host}。",
    ),
    "no_login": _l(
        "{host} does not say how to sign in: add it with an API token instead.",
        "{host} n'indique pas comment se connecter : ajoute-le plutôt avec un jeton d'API.",
        "{host} no indica cómo iniciar sesión: añádelo con un token de API.",
        "{host} 未说明登录方式：请改用 API 令牌添加。",
    ),
    "no_sign_in_needed": _l(
        "{host} answers without a sign-in: add it to the list as it is.",
        "{host} répond sans connexion : ajoute-le à la liste tel quel.",
        "{host} responde sin iniciar sesión: añádelo a la lista tal cual.",
        "{host} 无需登录即可响应：直接将其添加到列表中。",
    ),
    "not_https": _l(
        "{host} gives a login address that is not https: the server won't use it.",
        "{host} donne une adresse de connexion qui n'est pas en https : le serveur ne "
        "l'utilise pas.",
        "{host} da una dirección de inicio de sesión que no es https: el servidor no la usa.",
        "{host} 提供的登录地址不是 https：服务器不会使用。",
    ),
    "mismatch": _l(
        "{host} describes another service than the one asked: the server stops there.",
        "{host} décrit un autre service que celui demandé : le serveur s'arrête là.",
        "{host} describe otro servicio que el pedido: el servidor se detiene ahí.",
        "{host} 描述的服务与请求的不符：服务器已停止。",
    ),
    "no_pkce": _l(
        "{host} does not offer the secure sign-in (PKCE) the server needs.",
        "{host} ne propose pas la connexion sécurisée (PKCE) dont le serveur a besoin.",
        "{host} no ofrece el inicio de sesión seguro (PKCE) que el servidor necesita.",
        "{host} 不支持服务器所需的安全登录（PKCE）。",
    ),
    "no_registration": _l(
        "{host} does not let the server register: enter the client ID it gave you.",
        "{host} ne laisse pas le serveur s'enregistrer : saisis l'identifiant client qu'il "
        "t'a donné.",
        "{host} no deja que el servidor se registre: introduce el ID de cliente que te dio.",
        "{host} 不允许服务器注册：请输入它提供给你的客户端 ID。",
    ),
    "registration_refused": _l(
        "{host} refused to register the server.",
        "{host} a refusé d'enregistrer le serveur.",
        "{host} rechazó registrar el servidor.",
        "{host} 拒绝注册服务器。",
    ),
    "over": _l(
        "This sign-in is over: start it again.",
        "Cette connexion est terminée : recommence.",
        "Este inicio de sesión ha terminado: vuelve a empezar.",
        "此次登录已结束：请重新开始。",
    ),
    "too_many": _l(
        "Too many sign-ins under way: finish one first.",
        "Trop de connexions en cours : termines-en une d'abord.",
        "Demasiados inicios de sesión en curso: termina uno primero.",
        "进行中的登录过多：请先完成一个。",
    ),
    "code_refused": _l(
        "{host} refused to finish the sign-in: start it again.",
        "{host} a refusé de terminer la connexion : recommence.",
        "{host} rechazó terminar el inicio de sesión: vuelve a empezar.",
        "{host} 拒绝完成登录：请重新开始。",
    ),
    "no_refresh": _l(
        "{host} gave no lasting access, so the assistant could not stay connected: add "
        "offline_access to the scopes.",
        "{host} n'a pas donné d'accès durable, l'assistant ne resterait pas connecté : "
        "ajoute offline_access aux scopes.",
        "{host} no dio un acceso duradero, así que el asistente no seguiría conectado: "
        "añade offline_access a los scopes.",
        "{host} 未提供持久访问，助手无法保持连接：请在 scope 中添加 offline_access。",
    ),
    "redirect": _l(
        "The app's callback address is not one the server accepts.",
        "L'adresse de retour de l'app n'est pas une de celles que le serveur accepte.",
        "La dirección de retorno de la app no es una que el servidor acepte.",
        "应用的回调地址不是服务器接受的地址。",
    ),
    "name": _l(
        "A short name in lowercase letters, digits and _, starting with a letter.",
        "Un nom court en minuscules, chiffres et _, qui commence par une lettre.",
        "Un nombre corto en minúsculas, cifras y _, que empiece por una letra.",
        "简称只能使用小写字母、数字和 _，并以字母开头。",
    ),
    "exists": _l(
        "Another connector already has this name.",
        "Un autre connecteur porte déjà ce nom.",
        "Otro conector ya tiene este nombre.",
        "已有其他连接器使用此名称。",
    ),
    "scope": _l(
        "Scopes are words separated by spaces.",
        "Les scopes sont des mots séparés par des espaces.",
        "Los scopes son palabras separadas por espacios.",
        "scope 是以空格分隔的词。",
    ),
    "client_id": _l(
        "A client ID is one word of plain characters.",
        "Un identifiant client est un mot de caractères simples.",
        "Un ID de cliente es una palabra de caracteres simples.",
        "客户端 ID 应为一个由普通字符组成的词。",
    ),
    "not_signed_in": _l(
        "This connector has no sign-in.",
        "Ce connecteur n'a pas de connexion.",
        "Este conector no tiene inicio de sesión.",
        "此连接器没有登录。",
    ),
}


class SignInError(Exception):
    """A sign-in the server stops, with its reason in every language."""

    def __init__(
        self, status: int, code: str, reason: str, field: str | None = None, **values: Any
    ):
        self.status, self.code, self.field = status, code, field
        self.words = {lang: text.format(**values) for lang, text in _WORDS[reason].items()}
        super().__init__(self.words["en"])


def _host(url: str) -> str:
    return urlsplit(url).hostname or url


def _https(url: Any, where: str) -> str:
    """An https address with a host and no login in it, else ``SignInError``."""
    text = str(url or "")
    parts = urlsplit(text)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise SignInError(502, "upstream", "not_https", host=where)
    return text


# --- Discovery --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Endpoints:
    issuer: str
    authorize: str
    token: str
    register: str | None
    revocation: str | None
    userinfo: str | None
    resource: str
    scopes: str


_RESOURCE_METADATA = re.compile(r'resource_metadata="([^"]+)"')
_SCOPE_HINT = re.compile(r'scope="([^"]+)"')


async def _json(client: httpx.AsyncClient, url: str, host: str) -> dict[str, Any] | None:
    """A JSON document, None when there is none there (404, not JSON)."""
    try:
        resp = await client.get(url, headers={"Accept": "application/json"}, timeout=TIMEOUT)
    except SettingError:
        raise
    except httpx.HTTPError as exc:
        raise SignInError(502, "upstream", "unreachable", host=host) from exc
    if not resp.is_success:
        return None
    try:
        data = resp.json()
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _split(base: str) -> tuple[str, str]:
    parts = urlsplit(base.rstrip("/"))
    return f"{parts.scheme}://{parts.netloc}", parts.path.rstrip("/")


def resource_metadata_urls(mcp_url: str) -> list[str]:
    """RFC 9728 §3.1: the well-known name between the host and the path, then at the root."""
    origin, path = _split(mcp_url)
    root = f"{origin}/.well-known/oauth-protected-resource"
    return [f"{root}{path}", root] if path else [root]


def server_metadata_urls(issuer: str) -> list[str]:
    """RFC 8414 §3.1 and OpenID Connect Discovery, in the order the MCP spec tries them."""
    origin, path = _split(issuer)
    if not path:
        return [
            f"{origin}/.well-known/oauth-authorization-server",
            f"{origin}/.well-known/openid-configuration",
        ]
    return [
        f"{origin}/.well-known/oauth-authorization-server{path}",
        f"{origin}/.well-known/openid-configuration{path}",
        f"{origin}{path}/.well-known/openid-configuration",
    ]


def _same(a: str, b: str) -> bool:
    return a.rstrip("/") == b.rstrip("/")


async def discover(client: httpx.AsyncClient, mcp_url: str) -> Endpoints:
    """The service's login endpoints, as the MCP authorization spec finds them."""
    host = _host(mcp_url)
    parts = urlsplit(mcp_url)
    origin = f"{parts.scheme}://{parts.netloc}"
    metadata_url, scope_hint = None, ""
    try:
        probe = await client.post(
            mcp_url,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": "lineup", "version": "1"},
                },
            },
            headers={
                "Accept": "application/json, text/event-stream",
                "MCP-Protocol-Version": PROTOCOL_VERSION,
            },
            timeout=TIMEOUT,
        )
    except SettingError:
        raise
    except httpx.HTTPError as exc:
        raise SignInError(502, "upstream", "unreachable", host=host) from exc
    if probe.is_success:
        raise SignInError(409, "no_sign_in_needed", "no_sign_in_needed", "url", host=host)
    challenge = probe.headers.get("www-authenticate", "")
    if found := _RESOURCE_METADATA.search(challenge):
        metadata_url = _https(found.group(1), host)
    if found := _SCOPE_HINT.search(challenge):
        scope_hint = found.group(1)

    protected = None
    for url in [metadata_url] if metadata_url else resource_metadata_urls(mcp_url):
        protected = await _json(client, url, host)
        if protected is not None:
            break
    issuer, resource, resource_scopes = origin, mcp_url, []
    if protected is not None:
        claimed = str(protected.get("resource") or "")
        # RFC 9728 §3.3: metadata for another resource than the one asked is never used.
        claimed_parts = urlsplit(claimed)
        if claimed and f"{claimed_parts.scheme}://{claimed_parts.netloc}" != origin:
            raise SignInError(502, "upstream", "mismatch", host=host)
        resource = claimed or mcp_url
        servers = protected.get("authorization_servers") or []
        if not isinstance(servers, list) or not servers:
            raise SignInError(502, "upstream", "no_login", host=host)
        issuer = _https(servers[0], host).rstrip("/")
        resource_scopes = [s for s in protected.get("scopes_supported") or [] if isinstance(s, str)]

    meta: dict[str, Any] | None = None
    for url in server_metadata_urls(issuer):
        meta = await _json(client, url, host)
        if meta is not None:
            break
    if meta is None:
        if protected is not None:
            raise SignInError(502, "upstream", "no_login", host=host)
        # An older MCP server (2025-03-26) with no metadata: the default paths on its origin.
        meta = {
            "issuer": issuer,
            "authorization_endpoint": f"{issuer}/authorize",
            "token_endpoint": f"{issuer}/token",
            "registration_endpoint": f"{issuer}/register",
        }
    elif not _same(str(meta.get("issuer") or ""), issuer):
        # RFC 8414 §3.3: the metadata of another issuer is never used.
        raise SignInError(502, "upstream", "mismatch", host=host)
    methods = meta.get("code_challenge_methods_supported")
    if isinstance(methods, list) and "S256" not in methods:
        raise SignInError(502, "upstream", "no_pkce", host=host)
    as_scopes = [s for s in meta.get("scopes_supported") or [] if isinstance(s, str)]
    scopes = scope_hint.split() or resource_scopes or as_scopes
    if "offline_access" in as_scopes and "offline_access" not in scopes:
        scopes = [*scopes, "offline_access"]
    register = meta.get("registration_endpoint")
    revocation = meta.get("revocation_endpoint")
    userinfo = meta.get("userinfo_endpoint")
    return Endpoints(
        issuer=issuer,
        authorize=_https(meta.get("authorization_endpoint"), host),
        token=_https(meta.get("token_endpoint"), host),
        register=_https(register, host) if register else None,
        revocation=_https(revocation, host) if revocation else None,
        userinfo=_https(userinfo, host) if userinfo else None,
        resource=resource,
        scopes=" ".join(dict.fromkeys(scopes)),
    )


async def register(
    client: httpx.AsyncClient, endpoints: Endpoints, redirect_uri: str, scope: str, host: str
) -> tuple[str, str | None]:
    """A client of the service's own for this server (RFC 7591): its id, and its secret when
    the service gives one."""
    if endpoints.register is None:
        raise SignInError(409, "no_registration", "no_registration", "client_id", host=host)
    body: dict[str, Any] = {
        "client_name": CLIENT_NAME,
        "redirect_uris": [redirect_uri],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
    }
    if scope:
        body["scope"] = scope
    try:
        resp = await client.post(endpoints.register, json=body, timeout=TIMEOUT)
    except SettingError:
        raise
    except httpx.HTTPError as exc:
        raise SignInError(502, "upstream", "unreachable", host=host) from exc
    if resp.status_code in (404, 405):
        raise SignInError(409, "no_registration", "no_registration", "client_id", host=host)
    try:
        data = resp.json() if resp.is_success else {}
    except ValueError:
        data = {}
    client_id = data.get("client_id") if isinstance(data, dict) else None
    if not isinstance(client_id, str) or not client_id:
        raise SignInError(502, "upstream", "registration_refused", host=host)
    secret = data.get("client_secret")
    return client_id, secret if isinstance(secret, str) and secret else None


# --- Where the browser comes back --------------------------------------------------------------


def redirect_uri(value: Any, *, own: set[str], link_hosts: set[str]) -> str:
    """The app's callback, one of two forms only: the shared link host's
    ``https://<link host>/h/<hub host>/connectors/callback`` (the Apple apps), or the web
    app's ``<origin>/lineup/connectors/callback`` on this server (``own``: the hosts it is
    reached by), https, or http on this computer only."""
    text = value if isinstance(value, str) else ""
    parts = urlsplit(text)
    if parts.query or parts.fragment or parts.username or parts.password or not parts.hostname:
        raise SignInError(422, "invalid", "redirect", "redirect_uri")
    netloc = parts.netloc.lower()
    if parts.scheme == "https" and netloc in link_hosts:
        prefix = f"{SHARED_PREFIX}/"
        hub, _, rest = parts.path.removeprefix(prefix).partition("/")
        if parts.path.startswith(prefix) and hub_host(hub, netloc) and f"/{rest}" == APP_CALLBACK:
            return text
        raise SignInError(422, "invalid", "redirect", "redirect_uri")
    plain_ok = parts.scheme == "http" and parts.hostname in _LOOPBACK
    if (parts.scheme == "https" or plain_ok) and netloc in own and parts.path == WEB_CALLBACK:
        return text
    raise SignInError(422, "invalid", "redirect", "redirect_uri")


def link_hosts(configured: str | None) -> set[str]:
    return {h.lower() for h in (SHARED_LINK_HOST, configured or "") if h}


# --- Sign-ins under way -----------------------------------------------------------------------


@dataclass
class Pending:
    id: str
    device: str
    name: str
    label: str
    url: str
    writes: str
    endpoints: Endpoints
    client_id: str
    client_secret: str | None
    verifier: str = field(repr=False)
    redirect_uri: str
    scope: str
    expires_at: float


def _digest(state: str) -> str:
    return hashlib.sha256(state.encode()).hexdigest()


class SignIns:
    """The sign-ins started and not finished, in memory: a restart forgets them, and each
    lasts ``SIGN_IN_SECONDS``. Kept by the digest of their state, never the state itself."""

    def __init__(self, clock: Any = time.time) -> None:
        self.clock = clock
        self._pending: dict[str, Pending] = {}

    def _sweep(self) -> None:
        now = self.clock()
        for key in [k for k, p in self._pending.items() if p.expires_at <= now]:
            del self._pending[key]

    def start(
        self,
        device: str,
        *,
        name: str,
        label: str,
        url: str,
        writes: str,
        endpoints: Endpoints,
        client_id: str,
        client_secret: str | None,
        redirect: str,
        scope: str,
    ) -> tuple[Pending, str]:
        """A new sign-in and the address of the service's login page."""
        self._sweep()
        if sum(1 for p in self._pending.values() if p.device == device) >= PENDING_PER_DEVICE:
            raise SignInError(429, "rate_limited", "too_many")
        verifier, challenge = pkce_pair()
        state = secrets.token_urlsafe(32)
        pending = Pending(
            id="si_" + secrets.token_hex(8),
            device=device,
            name=name,
            label=label,
            url=url,
            writes=writes,
            endpoints=endpoints,
            client_id=client_id,
            client_secret=client_secret,
            verifier=verifier,
            redirect_uri=redirect,
            scope=scope,
            expires_at=self.clock() + SIGN_IN_SECONDS,
        )
        self._pending[_digest(state)] = pending
        query = {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": state,
            "resource": endpoints.resource,
        }
        if scope:
            query["scope"] = scope
        joiner = "&" if urlsplit(endpoints.authorize).query else "?"
        return pending, endpoints.authorize + joiner + urlencode(query)

    def take(self, state: Any, device: str) -> Pending | None:
        """The sign-in this state opened, once: whatever comes next, the state is spent. None
        for a state unknown, expired, or opened by another device (which spends nothing)."""
        if not isinstance(state, str) or not 20 <= len(state) <= 200:
            return None
        self._sweep()
        key = _digest(state)
        pending = self._pending.get(key)
        if pending is None or not secrets.compare_digest(pending.device, device):
            return None
        del self._pending[key]
        return pending

    def cancel(self, sign_in_id: str, device: str) -> None:
        for key, pending in list(self._pending.items()):
            if pending.id == sign_in_id and pending.device == device:
                del self._pending[key]


# --- Tokens -----------------------------------------------------------------------------------


async def exchange(client: httpx.AsyncClient, pending: Pending, code: str) -> dict[str, Any]:
    """The code for tokens (RFC 6749 §4.1.3, with the PKCE verifier and RFC 8707's
    resource). Needs a refresh token: the assistant stays connected with it."""
    host = _host(pending.url)
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "code_verifier": pending.verifier,
        "redirect_uri": pending.redirect_uri,
        "client_id": pending.client_id,
        "resource": pending.endpoints.resource,
    }
    if pending.client_secret:
        form["client_secret"] = pending.client_secret
    try:
        resp = await client.post(
            pending.endpoints.token,
            data=form,
            headers={"Accept": "application/json"},
            timeout=TIMEOUT,
        )
    except SettingError:
        raise
    except httpx.HTTPError as exc:
        raise SignInError(502, "upstream", "unreachable", host=host) from exc
    try:
        data = resp.json() if resp.is_success else None
    except ValueError:
        data = None
    if not isinstance(data, dict) or not isinstance(data.get("access_token"), str):
        raise SignInError(502, "upstream", "code_refused", host=host)
    if not isinstance(data.get("refresh_token"), str) or not data["refresh_token"]:
        raise SignInError(502, "no_refresh_token", "no_refresh", host=host)
    return data


def _account_of(claims: dict[str, Any]) -> str:
    for key in ("email", "preferred_username", "name"):
        value = claims.get(key)
        if isinstance(value, str) and value.strip():
            return " ".join(value.split())[:120]
    return ""


async def account(client: httpx.AsyncClient, pending: Pending, tokens: dict[str, Any]) -> str:
    """Who the user signed in as, for the row: the ID token's claims, else the userinfo
    endpoint when the service has one; empty when the service says nothing."""
    found = _account_of(id_claims(tokens.get("id_token")))
    if found or pending.endpoints.userinfo is None:
        return found
    try:
        resp = await client.get(
            pending.endpoints.userinfo,
            headers={"Authorization": f"Bearer {tokens['access_token']}"},
            timeout=TIMEOUT,
        )
        data = resp.json() if resp.is_success else {}
    except (SettingError, httpx.HTTPError, ValueError):
        return ""
    return _account_of(data) if isinstance(data, dict) else ""


def entry(pending: Pending, tokens: dict[str, Any], who: str, now: datetime) -> dict[str, Any]:
    """The connector as MCP_SERVERS keeps it, with what keeps it connected."""
    made: dict[str, Any] = {
        "name": pending.name,
        "label": pending.label,
        "url": pending.url,
        "writes": pending.writes,
        "token_url": pending.endpoints.token,
        "client_id": pending.client_id,
        "refresh_token": tokens["refresh_token"],
        "resource": pending.endpoints.resource,
        "signed_in_at": now.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
    }
    granted = tokens.get("scope") if isinstance(tokens.get("scope"), str) else pending.scope
    if granted:
        made["scope"] = granted
    if pending.client_secret:
        made["client_secret"] = pending.client_secret
    if pending.endpoints.revocation:
        made["revocation_url"] = pending.endpoints.revocation
    if who:
        made["account"] = who
    return made


async def revoke(
    client: httpx.AsyncClient,
    revocation_url: str | None,
    client_id: str | None,
    client_secret: str | None,
    tokens: list[str],
) -> bool:
    """RFC 7009, best effort: true when the service said yes to each token, false when it
    has no revocation endpoint or did not answer (the user can remove the access on the
    service's own page)."""
    if not revocation_url or not client_id or not tokens:
        return False
    done = True
    for token in dict.fromkeys(tokens):
        form = {"token": token, "token_type_hint": "refresh_token", "client_id": client_id}
        if client_secret:
            form["client_secret"] = client_secret
        try:
            resp = await client.post(revocation_url, data=form, timeout=TIMEOUT)
        except (SettingError, httpx.HTTPError) as exc:
            log.warning("Connector sign-in not revoked (%s)", type(exc).__name__)
            return False
        done = done and resp.is_success
    return done


def checked_name(value: Any) -> str:
    if not isinstance(value, str) or not _NAME.fullmatch(value.strip()):
        raise SignInError(422, "invalid", "name", "name")
    return value.strip()


def checked_scope(value: Any) -> str | None:
    if value is None or value == "":
        return None
    text = " ".join(value.split()) if isinstance(value, str) else ""
    if not _SCOPE.fullmatch(text):
        raise SignInError(422, "invalid", "scope", "scope")
    return text


def checked_client_id(value: Any) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str) or not _CLIENT_ID.fullmatch(value.strip()):
        raise SignInError(422, "invalid", "client_id", "client_id")
    return value.strip()
