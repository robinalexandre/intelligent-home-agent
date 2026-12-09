"""A connector signed in from the Lineup app (docs/hub-api.md §2.10, over
connector_sign_in.py): start the service's browser sign-in, finish it with the code the
browser came back with, disconnect.

Only an ``app`` device, as for every Configure sheet. The code and the state come in a POST
body, never a URL; the tokens stay on the server with the connector (``MCP_SERVERS``, in the
app's secrets file) and no answer, log or error ever holds one.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, FastAPI, Request, Response
from pydantic import BaseModel, SecretStr

from lineup_agent import connector_sign_in, feature_settings
from lineup_agent.connector_sign_in import SignInError, SignIns
from lineup_agent.feature_settings import SIGN_IN_KEYS, SettingError, is_set
from lineup_agent.hub import ROUTE, AppDevice, HubError, RateLimiter, read_json, respond
from lineup_agent.hub_feature_settings import _held, _invalid, _limited, answer, keep
from lineup_agent.hub_features import FeatureSwitches

log = logging.getLogger(__name__)

router = APIRouter(prefix=ROUTE, include_in_schema=False)

NAME = "connectors"
KEY = "MCP_SERVERS"
STARTS = RateLimiter(10, 300.0)
FINISHES = RateLimiter(20, 300.0)


def sign_ins(app: FastAPI) -> SignIns:
    found: SignIns | None = getattr(app.state, "connector_sign_ins", None)
    if found is None:
        found = app.state.connector_sign_ins = SignIns()
    return found


def _client(app: FastAPI) -> httpx.AsyncClient:
    """The guarded client: https to public addresses only, checked at each connection."""
    network = getattr(app.state, "settings_network", None)
    if network is not None:
        return network.client()
    return feature_settings.guarded_client(lan=False)


def _error(exc: SignInError) -> HubError:
    return HubError(exc.status, exc.code, exc.words["en"], field=exc.field, words=exc.words)


def _servers(held: FeatureSwitches) -> list[dict[str, Any]]:
    found = []
    for server in getattr(held.env, "mcp_servers", None) or []:
        data = server.model_dump() if isinstance(server, BaseModel) else dict(server)
        found.append(
            {k: v.get_secret_value() if isinstance(v, SecretStr) else v for k, v in data.items()}
        )
    return found


def _kept(entry: dict[str, Any]) -> dict[str, Any]:
    """An entry as the app keeps it: what the sheet shows, the sign-in, and what ``.env``
    alone sets (``read_tools``, ``proxy``)."""
    shown = ("name", "label", "url", "token", "writes", "read_tools", "proxy")
    return {k: entry[k] for k in (*shown, *SIGN_IN_KEYS) if is_set(entry.get(k))}


def _origins(request: Request) -> set[str]:
    own = {request.url.netloc.lower()}
    public = getattr(request.app.state.settings, "public_url", None)
    if public:
        own.add(urlsplit(public).netloc.lower())
    return own


@router.post("/features/connectors/sign-in")
async def start(request: Request, me: AppDevice) -> Response:
    """Finds the service's login, registers the server where the service lets it, and
    answers the login page's address for the app to open."""
    held = _held(request)
    _limited(STARTS, me.id)
    body = await read_json(request)
    settings = request.app.state.settings
    try:
        name = connector_sign_in.checked_name(body.get("name"))
        scope = connector_sign_in.checked_scope(body.get("scope"))
        client_id = connector_sign_in.checked_client_id(body.get("client_id"))
        redirect = connector_sign_in.redirect_uri(
            body.get("redirect_uri"),
            own=_origins(request),
            link_hosts=connector_sign_in.link_hosts(settings.lineup_link_host),
        )
    except SignInError as exc:
        raise _error(exc) from None
    writes = body.get("writes") or "off"
    if writes not in ("off", "confirm"):
        raise _invalid(SettingError("writes", "choice"))
    try:
        url = await feature_settings._url(
            feature_settings.Field("url", "url", {}), body.get("url"), "url"
        )
        label = feature_settings._text(
            feature_settings.Field("label", "text", {}), body.get("label") or "", "label"
        )
    except SettingError as exc:
        raise _invalid(exc) from None
    if not url:
        raise _invalid(SettingError("url", "required"))
    for server in _servers(held):
        if server.get("name") == name and feature_settings._place(
            server.get("url")
        ) != feature_settings._place(url):
            raise _error(SignInError(409, "exists", "exists", "name"))
    client = _client(request.app)
    host = urlsplit(url).hostname or url
    try:
        endpoints = await connector_sign_in.discover(client, url)
        wanted = scope if scope is not None else endpoints.scopes
        secret = None
        if client_id is None:
            client_id, secret = await connector_sign_in.register(
                client, endpoints, redirect, wanted, host
            )
    except SignInError as exc:
        raise _error(exc) from None
    except SettingError as exc:
        raise _invalid(SettingError("url", exc.reason, **exc.values)) from None
    try:
        pending, address = sign_ins(request.app).start(
            me.id,
            name=name,
            label=label or name,
            url=url,
            writes=writes,
            endpoints=endpoints,
            client_id=client_id,
            client_secret=secret,
            redirect=redirect,
            scope=wanted,
        )
    except SignInError as exc:
        raise _error(exc) from None
    log.info("Sign-in of connector %s started by %s", name, me.id)
    expires = datetime.fromtimestamp(pending.expires_at, UTC)
    content = {
        "sign_in": {
            "id": pending.id,
            "authorize_url": address,
            "redirect_uri": redirect,
            "expires_at": expires.isoformat(timespec="seconds").replace("+00:00", "Z"),
        }
    }
    return respond(request, content, 201)


@router.post("/features/connectors/sign-in/complete")
async def complete(request: Request, me: AppDevice) -> Response:
    """The code (or the error) the browser came back with, for the sign-in its state
    opened: once, from the device that started it."""
    held = _held(request)
    _limited(FINISHES, me.id)
    body = await read_json(request)
    pending = sign_ins(request.app).take(body.get("state"), me.id)
    if pending is None:
        raise _error(SignInError(404, "no_sign_in", "over"))
    code, error = body.get("code"), body.get("error")
    if error or not isinstance(code, str) or not 1 <= len(code) <= 2048:
        log.info("Sign-in of connector %s declined", pending.name)
        content = {"sign_in": {"status": "declined", "name": pending.name, "account": None}}
        return respond(request, {**content, **answer(request, held, NAME)})
    client = _client(request.app)
    try:
        tokens = await connector_sign_in.exchange(client, pending, code)
        who = await connector_sign_in.account(client, pending, tokens)
    except SignInError as exc:
        log.info("Sign-in of connector %s failed: %s", pending.name, exc.code)
        raise _error(exc) from None
    except SettingError as exc:
        raise _invalid(SettingError("url", exc.reason, **exc.values)) from None
    made = connector_sign_in.entry(pending, tokens, who, datetime.now(UTC))
    servers = [_kept(s) for s in _servers(held) if s.get("name") != pending.name]
    keep(request, held, NAME, {"mcp_servers": [*servers, made]}, me.id)
    _forget_rotated(request.app, pending.name)
    log.info("Connector %s signed in by %s", pending.name, me.id)
    content = {"sign_in": {"status": "connected", "name": pending.name, "account": who or None}}
    return respond(request, {**content, **answer(request, held, NAME)})


def _store(app: FastAPI, name: str) -> Path:
    return Path(app.state.settings.data_dir) / f"mcp-{name}.json"


def _forget_rotated(app: FastAPI, name: str) -> None:
    """The refresh token an older sign-in rotated, left on the data volume (mcp_client.py)."""
    _store(app, name).unlink(missing_ok=True)


def _current_tokens(app: FastAPI, entry: dict[str, Any]) -> list[str]:
    found = [str(entry.get("refresh_token") or "")]
    try:
        saved = json.loads(_store(app, str(entry.get("name"))).read_text())
    except (OSError, ValueError):
        saved = {}
    if isinstance(saved, dict) and saved.get("issued_from") == found[0]:
        found.insert(0, str(saved.get("refresh_token") or ""))
    return [t for t in found if t]


@router.delete("/features/connectors/sign-in/{name}")
async def disconnect(name: str, request: Request, me: AppDevice) -> Response:
    """Revokes the connector's sign-in where the service allows it, and removes the
    connector."""
    held = _held(request)
    _limited(STARTS, me.id)
    servers = _servers(held)
    entry = next((s for s in servers if s.get("name") == name), None)
    if entry is None or not is_set(entry.get("refresh_token")):
        raise _error(SignInError(404, "not_signed_in", "not_signed_in"))
    revoked = await connector_sign_in.revoke(
        _client(request.app),
        entry.get("revocation_url"),
        entry.get("client_id"),
        entry.get("client_secret"),
        _current_tokens(request.app, entry),
    )
    rest = [_kept(s) for s in servers if s.get("name") != name]
    keep(request, held, NAME, {"mcp_servers": rest}, me.id)
    _forget_rotated(request.app, name)
    log.info("Connector %s disconnected by %s (revoked: %s)", name, me.id, revoked)
    return respond(request, {"revoked": revoked, **answer(request, held, NAME)})
