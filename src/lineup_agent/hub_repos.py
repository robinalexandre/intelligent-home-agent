"""The followed repositories in the Lineup app (docs/hub-api.md §29): the provider accounts,
their sign-in (OAuth's device flow, or a personal access token typed in the app's form), the
repositories each reaches, and which of them the dev activity follows, for what.

A token reaches the server once, in a request body, and is kept in ``dev-tokens.json``
(``followed_repos``); no answer ever holds one. The routes live under ``/dev``: with the dev
activity turned off they answer ``404`` like the rest of it, and nothing is asked of a host.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, FastAPI, Request, Response

from lineup_agent import dev_providers, hub_prs
from lineup_agent.dev_providers import ProviderBlocked, ProviderDown, ProviderRefused
from lineup_agent.followed_repos import (
    AUTH,
    FOLLOW,
    FollowedRepos,
    ado_orgs,
    repo_id,
    repo_url,
)
from lineup_agent.hub import (
    ROUTE,
    AppDevice,
    HubError,
    idempotent,
    invalid,
    no_content,
    not_found,
    read_json,
    respond,
)
from lineup_agent.tools.assistant_notes import holds_secret

log = logging.getLogger(__name__)

router = APIRouter(prefix=ROUTE, include_in_schema=False)
TOKEN_LIMIT = 400
QUERY_LIMIT = 100
PATH_LIMIT = 300


def _store(request: Request) -> FollowedRepos:
    store = getattr(request.app.state, "followed_repos", None)
    if store is None:
        raise not_found("The followed repositories are not on this server.")
    return store


def oauth_clients(settings: Any) -> dict[str, str]:
    """The OAuth applications the device flow uses, by host (docs/settings.md)."""
    found: dict[str, str] = {}
    if settings is None:
        return found
    if getattr(settings, "github_oauth_client_id", None):
        found["github.com"] = settings.github_oauth_client_id
    if getattr(settings, "gitlab_oauth_client_id", None):
        found["gitlab.com"] = settings.gitlab_oauth_client_id
    for pair in (getattr(settings, "dev_oauth_clients", None) or "").split(","):
        host, _, client = pair.strip().partition("=")
        if host.strip() and client.strip():
            found[host.strip().lower()] = client.strip()
    return found


def client_ids(request: Request) -> dict[str, str]:
    return oauth_clients(getattr(request.app.state, "settings", None))


def _server_token(request: Request) -> str:
    settings = getattr(request.app.state, "settings", None)
    token = getattr(settings, "github_token", None)
    return token.get_secret_value() if token else ""


def _provider(request: Request, store: FollowedRepos, account: dict[str, Any]):
    token = _server_token(request) if account["auth"] == "server" else store.token(account["id"])
    return dev_providers.of_account(account, token)


def _listed_local(host: str) -> None:
    """'On my local network' only for a host the server's owner listed (DEV_LOCAL_HOSTS):
    a paired app alone may not open the user's network to the server's calls."""
    if not dev_providers.local_host(host):
        raise HubError(
            422,
            "host_not_allowed",
            f"{host} is not in DEV_LOCAL_HOSTS: add it to the server's settings first.",
            field="local_network",
        )


async def _allowed_host(host: str, port: int, local_network: bool) -> None:
    """The host resolves only to addresses the server may call (dev_providers)."""
    try:
        await dev_providers.checked_addresses(host, port, local_network)
    except dev_providers.HostNotAllowed as exc:
        raise HubError(422, "host_not_allowed", str(exc), field="host") from None


def _account(store: FollowedRepos, ident: str) -> dict[str, Any]:
    found = store.account(ident)
    if found is None:
        raise not_found("No such account.")
    return found


def _account_json(store: FollowedRepos, account: dict[str, Any]) -> dict[str, Any]:
    found = store.account_json(account)
    cls = dev_providers.PROVIDERS[account["provider"]]
    found["write_needs_sign_in"] = (
        found["write"]
        and account["auth"] == "device"
        and not set(cls.write_scopes) <= set(found["scopes"])
    )
    return found


def _bool(body: dict[str, Any], key: str) -> bool | None:
    value = body.get(key)
    if value is None:
        return None
    if not isinstance(value, bool):
        raise invalid(key, f"{key} must be true or false.")
    return value


def _token(body: dict[str, Any]) -> str:
    value = body.get("token")
    if not isinstance(value, str) or not value.strip():
        raise invalid("token", "token is required.")
    token = value.strip()
    if len(token) > TOKEN_LIMIT or any(c.isspace() for c in token):
        raise invalid("token", "That does not look like a token.")
    return token


def _follow(body: dict[str, Any]) -> list[str] | None:
    """``follow`` as ``{"prs": true, ...}`` or a list of names; None when not sent."""
    value = body.get("follow")
    if value is None:
        return None
    if isinstance(value, dict):
        if not all(isinstance(v, bool) for v in value.values()):
            raise invalid("follow", "follow's values must be true or false.")
        value = [kind for kind, on in value.items() if on]
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise invalid("follow", "follow is an object of true/false or a list of names.")
    unknown = sorted(set(value) - set(FOLLOW))
    if unknown:
        raise invalid("follow", f"Unknown: {', '.join(unknown)}.")
    return value


def _host_error(exc: Exception, what: str) -> HubError:
    if isinstance(exc, ProviderRefused):
        code = "token_refused" if exc.status in (401, 403) else "host_refused"
        return HubError(409, code, f"{what}: {exc}")
    return HubError(502, "upstream", f"{what}: {exc}")


def _now() -> datetime:
    return datetime.now(UTC)


# --- Accounts ----------------------------------------------------------------------------------


@router.get("/dev/accounts")
async def list_accounts(request: Request, _me: AppDevice) -> Response:
    store = _store(request)
    ids = client_ids(request)
    providers = []
    for cls in dev_providers.PROVIDERS.values():
        described = cls.describe(bool(ids.get(cls.default_host)))
        described["oauth_hosts"] = sorted(ids) if cls.device_flow else []
        described["server_token"] = cls.kind == "github" and bool(_server_token(request))
        providers.append(described)
    return respond(
        request,
        {
            "providers": providers,
            "later": list(dev_providers.LATER),
            "accounts": [_account_json(store, a) for a in store.accounts],
        },
    )


async def _start_device(
    request: Request, store: FollowedRepos, account: dict[str, Any], write: bool
) -> dict[str, Any]:
    client = client_ids(request).get(account["host"])
    if not client:
        raise HubError(
            409,
            "no_oauth_app",
            f"No OAuth application is set for {account['host']}: use a token instead.",
        )
    provider = _provider(request, store, account)
    try:
        code = await provider.start_device(client, write)
    except (ProviderDown, ProviderRefused) as exc:
        raise _host_error(exc, "The sign-in could not start") from exc
    now = _now()
    store.set_device(
        account["id"],
        {
            "device_code": code.device_code,
            "interval": code.interval,
            "expires": hub_prs.minute_stamp(now + timedelta(seconds=code.expires_in)),
            "next": now.isoformat(),
            "write": write,
        },
    )
    return {
        "user_code": code.user_code,
        "verification_uri": code.verification_uri,
        "verification_uri_complete": code.verification_uri_complete or None,
        "interval": code.interval,
        "expires_in": code.expires_in,
    }


@router.post("/dev/accounts")
async def add_account(request: Request, _me: AppDevice) -> Response:
    store = _store(request)
    body = await read_json(request)
    kind = body.get("provider")
    if kind not in dev_providers.PROVIDERS:
        raise invalid("provider", f"provider is one of {', '.join(dev_providers.PROVIDERS)}.")
    cls = dev_providers.PROVIDERS[kind]
    auth = body.get("auth", "device" if cls.device_flow else "token")
    if auth not in AUTH:
        raise invalid("auth", f"auth is one of {', '.join(AUTH)}.")
    try:
        host = dev_providers.clean_host(body.get("host"), cls.default_host)
    except ValueError as exc:
        raise invalid("host", str(exc)) from None
    org = ""
    if cls.needs_org:
        try:
            org = dev_providers.valid_org(body.get("org"))
        except ValueError as exc:
            raise invalid("org", str(exc)) from None
    if auth == "server" and not (kind == "github" and host == "github.com"):
        raise invalid("auth", "Only GitHub uses the server's own token.")
    if auth == "server" and not _server_token(request):
        raise invalid("auth", "The server has no GITHUB_TOKEN.")
    if auth == "computers" and not cls.via_computers:
        raise invalid("auth", f"{cls.label} is not followed through your computers.")
    if auth == "device" and not cls.device_flow:
        raise invalid("auth", f"{cls.label} has no device sign-in: use a token.")
    write = bool(_bool(body, "write"))
    everything = bool(_bool(body, "everything"))
    local_network = bool(_bool(body, "local_network"))
    try:
        port = dev_providers.valid_port(body.get("port"))
    except ValueError as exc:
        raise invalid("port", str(exc)) from None
    if (why := dev_providers.port_refused(host, port)) is not None:
        raise invalid("port", why)
    if local_network:
        _listed_local(host)
    token = _token(body) if auth == "token" else ""

    async def create() -> tuple[int, Any]:
        if auth != "computers":
            await _allowed_host(host, port, local_network)
        login = ""
        if token:
            provider = dev_providers.provider(
                kind, None, host, token, org, port=port, local_network=local_network
            )
            try:
                login = await provider.whoami()
            except ProviderBlocked as exc:
                raise HubError(422, "host_not_allowed", str(exc), field="host") from exc
            except ProviderRefused as exc:
                raise invalid("token", f"{cls.label} did not accept this token.") from exc
            except ProviderDown as exc:
                raise _host_error(exc, f"{cls.label} could not be asked") from exc
        try:
            account = store.add_account(
                kind,
                host=host,
                org=org,
                auth=auth,
                everything=everything,
                write=write,
                login=login,
                port=port,
                local_network=local_network,
            )
        except KeyError:
            raise HubError(409, "exists", "This account is already added.") from None
        except OverflowError as exc:
            raise HubError(409, "too_many", str(exc)) from None
        if token:
            store.set_token(account["id"], token)
        answer: dict[str, Any] = {"account": _account_json(store, account)}
        if auth == "device":
            try:
                answer["device"] = await _start_device(request, store, account, write)
            except HubError:
                store.remove_account(account["id"])
                raise
            answer["account"] = _account_json(store, account)
        return 201, answer

    return await idempotent(request, "dev-accounts", create, body)


@router.post("/dev/accounts/{ident}/device")
async def start_device(ident: str, request: Request, _me: AppDevice) -> Response:
    store = _store(request)
    account = _account(store, ident)
    if not dev_providers.PROVIDERS[account["provider"]].device_flow:
        raise HubError(409, "no_device_flow", "This provider has no device sign-in.")
    body = await read_json(request)
    write = _bool(body, "write")
    device = await _start_device(
        request, store, account, bool(account.get("write")) if write is None else write
    )
    return respond(request, {"device": device, "account": _account_json(store, account)})


@router.post("/dev/accounts/{ident}/device/poll")
async def poll_device(ident: str, request: Request, _me: AppDevice) -> Response:
    """One look at the sign-in: the host is asked at most once per its interval."""
    store = _store(request)
    account = _account(store, ident)
    flow = store.device(ident)
    if flow is None:
        state = "done" if store.has_token(ident) else "none"
        return respond(request, {"state": state, "account": _account_json(store, account)})
    now = _now()
    expires = hub_prs.moment(flow.get("expires"))
    if expires is not None and now >= expires:
        store.set_device(ident, None)
        return respond(request, {"state": "expired", "account": _account_json(store, account)})
    due = hub_prs.moment(flow.get("next"))
    if due is not None and now < due:
        return respond(request, {"state": "pending", "account": _account_json(store, account)})
    client = client_ids(request).get(account["host"], "")
    provider = _provider(request, store, account)
    try:
        found = await provider.poll_device(client, str(flow["device_code"]))
    except (ProviderDown, ProviderRefused) as exc:
        raise _host_error(exc, "The sign-in could not be checked") from exc
    interval = int(flow.get("interval") or 5)
    if isinstance(found, str):
        if found in ("authorization_pending", "slow_down"):
            interval += 5 if found == "slow_down" else 0
            due = (now + timedelta(seconds=interval)).isoformat()
            store.set_device(ident, {**flow, "interval": interval, "next": due})
            state = "pending"
        else:
            store.set_device(ident, None)
            state = "expired" if found == "expired_token" else "denied"
        return respond(request, {"state": state, "account": _account_json(store, account)})
    provider.token = found.token
    try:
        login = await provider.whoami()
    except (ProviderDown, ProviderRefused) as exc:
        raise _host_error(exc, "The new token could not be checked") from exc
    store.set_token(ident, found)
    store.set_device(ident, None)
    store.update_account(ident, login=login, write=bool(flow.get("write")), error="")
    return respond(request, {"state": "done", "account": _account_json(store, account)})


@router.put("/dev/accounts/{ident}")
async def update_account(ident: str, request: Request, _me: AppDevice) -> Response:
    store = _store(request)
    account = _account(store, ident)
    body = await read_json(request)
    keys = ("paused", "write", "everything", "local_network")
    changes = {key: _bool(body, key) for key in keys}
    if changes["local_network"]:
        _listed_local(account["host"])
    if "token" in body:
        if account["auth"] not in ("token", "device"):
            raise invalid("token", "This account does not sign in with a token.")
        token = _token(body)
        local = changes["local_network"]
        chosen = {**account, **({} if local is None else {"local_network": local})}
        provider = dev_providers.of_account(chosen, token)
        try:
            changes["login"] = await provider.whoami()  # type: ignore[assignment]
        except ProviderBlocked as exc:
            raise HubError(422, "host_not_allowed", str(exc), field="host") from exc
        except ProviderRefused as exc:
            raise invalid("token", "The host did not accept this token.") from exc
        except ProviderDown as exc:
            raise _host_error(exc, "The host could not be asked") from exc
        store.set_token(ident, token)
        changes["auth"] = "token"  # type: ignore[assignment]
        changes["error"] = ""  # type: ignore[assignment]
    store.update_account(ident, **changes)
    return respond(request, {"account": _account_json(store, account)})


@router.delete("/dev/accounts/{ident}")
async def remove_account(ident: str, request: Request, _me: AppDevice) -> Response:
    store = _store(request)
    _account(store, ident)
    store.remove_account(ident)
    return no_content()


@router.get("/dev/accounts/{ident}/repos")
async def account_repos(ident: str, request: Request, _me: AppDevice) -> Response:
    """The repositories the account reaches, asked of its host, each with whether and for
    what it is followed."""
    store = _store(request)
    account = _account(store, ident)
    query = request.query_params.get("q", "")[:QUERY_LIMIT]
    if account["auth"] == "computers":
        raise HubError(
            409,
            "host_unreachable",
            "This account is followed through your computers: type the repository instead.",
        )
    if account["auth"] != "server" and not store.has_token(ident):
        raise HubError(409, "signed_out", "Sign in to this account first.")
    provider = _provider(request, store, account)
    try:
        found = await provider.repos(query)
    except (ProviderDown, ProviderRefused) as exc:
        if isinstance(exc, ProviderRefused) and exc.status in (401, 403):
            store.update_account(ident, error="token_refused")
        raise _host_error(exc, "The repositories could not be listed") from exc
    rows = []
    for repo in found:
        listed = store.repo(repo_id(ident, repo.path))
        rows.append(
            {
                **repo.as_json(),
                "followed": store.repo_json(listed) if listed else None,
            }
        )
    return respond(request, {"repos": rows, "account": _account_json(store, account)})


# --- Followed repositories ---------------------------------------------------------------------


@router.get("/dev/repos")
async def list_repos(request: Request, _me: AppDevice) -> Response:
    store = _store(request)
    seed_from_watch(request)
    return respond(
        request,
        {
            "repos": [store.repo_json(r) for r in store.repos],
            "accounts": [_account_json(store, a) for a in store.accounts],
        },
    )


def _path(value: Any, account: dict[str, Any]) -> str:
    path = value.strip().strip("/") if isinstance(value, str) else ""
    parts = path.split("/")
    if not path or len(path) > PATH_LIMIT or any(not p or p in (".", "..") for p in parts):
        raise invalid("path", "path is the repository's path, as owner/name.")
    if len(parts) < 2 or (account["provider"] == "github" and len(parts) != 2):
        raise invalid("path", "path is the repository's path, as owner/name.")
    if account["provider"] == "ado":
        if len(parts) != 3 or parts[0].lower() != str(account.get("org") or "").lower():
            raise invalid("path", "path is org/project/repository, in this account's org.")
    if holds_secret(path):
        raise invalid("path", "path looks like a key or token.")
    return path


def _url(value: Any, account: dict[str, Any], path: str) -> str:
    if isinstance(value, str) and value.startswith(f"https://{account['host']}/"):
        return value[: PATH_LIMIT + 100]
    return repo_url(account, path)


@router.put("/dev/repos")
async def follow_repo(request: Request, _me: AppDevice) -> Response:
    store = _store(request)
    body = await read_json(request)
    ident = body.get("account")
    account = store.account(ident) if isinstance(ident, str) else None
    if account is None:
        raise invalid("account", "account is the id of one of GET /dev/accounts.")
    path = _path(body.get("path"), account)
    existed = store.repo(repo_id(account["id"], path)) is not None
    try:
        entry = store.follow(
            account["id"],
            path,
            _url(body.get("url"), account, path),
            _follow(body),
            _bool(body, "paused"),
        )
    except OverflowError as exc:
        raise HubError(409, "too_many", str(exc)) from None
    return respond(request, {"repo": store.repo_json(entry)}, 200 if existed else 201)


@router.put("/dev/repos/{ident}")
async def update_repo(ident: str, request: Request, _me: AppDevice) -> Response:
    store = _store(request)
    if store.repo(ident) is None:
        raise not_found("No such repository.")
    body = await read_json(request)
    entry = store.update_repo(ident, _follow(body), _bool(body, "paused"))
    return respond(request, {"repo": store.repo_json(entry)})


@router.delete("/dev/repos/{ident}")
async def unfollow_repo(ident: str, request: Request, _me: AppDevice) -> Response:
    store = _store(request)
    if store.repo(ident) is None:
        raise not_found("No such repository.")
    store.remove_repo(ident)
    return no_content()


# --- Startup -----------------------------------------------------------------------------------


def seed_from_watch(request: Request) -> None:
    """The repositories pr-watch already shows, listed once the notes repository is read."""
    store = getattr(request.app.state, "followed_repos", None)
    cache = getattr(request.app.state, "hub_cache", None)
    if store is None or store.seeded or cache is None or not getattr(cache, "ready", False):
        return
    rows: list[tuple[str, dict[str, Any] | None]] = []
    for folder in ("pr-watch", "pr-watch/done"):
        for cached in cache.folder(folder):
            data = cached.data
            if isinstance(data, dict) and isinstance(data.get("url"), str):
                rows.append((data["url"], None))
            for key in ("builds", "issues"):
                listed = data.get(key) if isinstance(data, dict) else None
                for row in listed if isinstance(listed, list) else []:
                    if isinstance(row, dict) and isinstance(row.get("url"), str):
                        rows.append((row["url"], row))
    store.seed(rows)


def open_followed(app: FastAPI, settings: Any, hub_dir: str) -> FollowedRepos | None:
    """The followed list for the app's lifetime, migrated from an older setup once."""
    app.state.followed_repos = None
    if not settings.hub_dev:
        return None
    store = FollowedRepos(hub_dir)
    store.load()
    cache = getattr(app.state, "hub_cache", None)
    urls: list[str] = []
    config: dict[str, Any] = {}
    if cache is not None and getattr(cache, "ready", False):
        urls = [
            c.data["url"]
            for c in cache.folder("pr-watch")
            if isinstance(c.data, dict) and isinstance(c.data.get("url"), str)
        ]
        found = cache.file("pr-watch/config.json")
        config = found.data if found is not None and isinstance(found.data, dict) else {}
    try:
        store.migrate(
            bool(settings.github_token),
            bool(settings.hub_github_actions),
            ado_orgs(urls, config),
        )
    except OSError as exc:
        log.warning("the followed repositories could not be saved: %s", exc)
    app.state.followed_repos = store
    return store
