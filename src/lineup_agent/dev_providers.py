"""The code hosts the dev activity follows repositories on (docs/dev-activity.md): one adapter
per provider behind one interface, so the followed repositories (``followed_repos``), the
screen that picks them (``hub_repos``) and the server's own reads of GitLab and Azure DevOps
(``dev_provider_sync``) never branch on a host's API.

An adapter knows how to sign in (OAuth's device flow where the provider has one, else a
personal access token), who the token belongs to, which repositories it reaches, and how to
read a repository's pull requests, pipeline runs and issues as the rows pr-watch keeps
(``hub_prs``). GitHub's PRs and runs keep being read by ``hub_github_sync``: its adapter here
signs in and lists repositories.

A new provider (Bitbucket Cloud, Gitea or Forgejo) is one more subclass of ``Provider`` in
``PROVIDERS``: none of them is built yet.

What a host answers was written by others: titles, names and descriptions are kept to plain
text and cut (``hub_prs.plain``) before anything keeps them.
"""

from __future__ import annotations

import asyncio
import base64
import ipaddress
import re
import socket
import urllib.parse
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar

import httpcore
import httpx

from lineup_agent import hub_prs

TIMEOUT = 20.0
PAGE = 100
# Repositories listed for the picker, at most: the search narrows them.
REPOS_LISTED = 300
DESCRIPTION = 200
TITLE = 300
DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
# What a repository may be followed for (docs/hub-api.md §29).
FOLLOW = ("prs", "ci", "issues", "security", "jobs")
_HOST = re.compile(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+(:\d{1,5})?")
_ORG = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}")


class ProviderDown(Exception):
    """The host did not answer, or not in a way it should (5xx, 429, a network error)."""


class ProviderRefused(Exception):
    """The host said no (401, 403, 404, a bad request): ``status`` is its HTTP status."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


class ProviderBlocked(ProviderRefused):
    """The server refused to call the host itself (``HostNotAllowed``)."""


@dataclass(frozen=True)
class Repo:
    """One repository a provider lists: ``path`` is what the followed list keys it by
    (``owner/name``, ``group/sub/name``, ``org/project/name``)."""

    path: str
    url: str
    private: bool = False
    description: str = ""
    archived: bool = False
    pushed: str = ""
    # The provider's own id when its API needs one (Azure DevOps' repository id).
    ref: str = ""

    def as_json(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "name": self.path.rpartition("/")[2],
            "url": self.url,
            "private": self.private,
            "description": self.description,
            "archived": self.archived,
            "pushed_at": self.pushed or None,
        }


@dataclass(frozen=True)
class DeviceCode:
    """A device flow started: the code the user types at ``verification_uri``."""

    device_code: str
    user_code: str
    verification_uri: str
    interval: int
    expires_in: int
    verification_uri_complete: str = ""


@dataclass(frozen=True)
class Granted:
    """What a device flow or a refresh gave: the token and, for GitLab, how to renew it."""

    token: str
    scopes: tuple[str, ...] = ()
    refresh: str = ""
    expires_at: str = ""


@dataclass
class Activity:
    """What a provider read of the followed repositories, as pr-watch's rows: the user's own
    open PRs as ``seen`` states keyed by URL, review requests, pipeline runs and issues."""

    prs: dict[str, dict[str, Any]] = field(default_factory=dict)
    reviews: list[dict[str, Any]] = field(default_factory=list)
    builds: list[dict[str, Any]] = field(default_factory=list)
    issues: list[dict[str, Any]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _stamp(value: Any) -> str:
    """A host's ISO time as pr-watch writes it (``2026-11-26T14:28Z``); "" when missing."""
    found = hub_prs.moment(value) if isinstance(value, str) else None
    return hub_prs.minute_stamp(found) if found else ""


def _plain(value: Any, limit: int) -> str:
    return hub_prs.plain(value if isinstance(value, str) else "", limit)


def _dicts(value: Any) -> list[dict[str, Any]]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def clean_host(value: Any, default: str) -> str:
    """A host as the user typed it (``https://gitlab.example.com/``) or the provider's own;
    lower case, without scheme, path or port (``valid_port``). Raises ``ValueError`` for
    anything else, an address written as numbers included."""
    text = value.strip().lower() if isinstance(value, str) else ""
    if not text:
        return default
    if text.startswith("http://"):
        raise ValueError("host must be reached over https")
    text = text.removeprefix("https://").split("/")[0].split(":")[0].rstrip(".")
    if text.startswith("[") or _is_ip(text):
        raise ValueError("host must be a domain name, not an address")
    if not _HOST.fullmatch(text):
        raise ValueError("host must be a domain name, reached over https")
    return text


def valid_port(value: Any) -> int:
    if value is None:
        return HTTPS_PORT
    if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 65535:
        raise ValueError("port must be a number from 1 to 65535")
    return value


# --- Where a provider may connect ---------------------------------------------------------
#
# A self-managed host is a name the user typed: the server must not become a way to reach
# itself, its cloud's metadata service or the user's network. Every connection resolves the
# name, checks every address it gets, and connects to the one checked, the TLS name (SNI)
# and the Host header staying the host's: a DNS answer that changes in between is checked
# again, so there is no window to rebind it.

HTTPS_PORT = 443


class HostNotAllowed(Exception):
    """The host resolves to an address the server refuses to call."""


def _is_ip(text: str) -> bool:
    try:
        ipaddress.ip_address(text)
    except ValueError:
        return False
    return True


def address_refused(address: str, local_network: bool) -> str | None:
    """Why the server refuses to call this address, or None. Loopback, link-local (the cloud
    metadata address 169.254.169.254 included), multicast, unspecified and reserved
    addresses never; private ones (RFC 1918, unique local, shared) only for an account the
    user said is on their local network."""
    try:
        ip = ipaddress.ip_address(address.split("%")[0])
    except ValueError:
        return "not an address"
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified:
        return "a loopback, link-local, multicast or unspecified address"
    if ip.is_reserved:
        return "a reserved address"
    if ip.is_global:
        return None
    if local_network:
        return None
    return "a private address"


async def _getaddrinfo(host: str, port: int) -> list[str]:
    loop = asyncio.get_running_loop()
    found = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(str(info[4][0]) for info in found))


# DEV_LOCAL_HOSTS, set at startup (configure): the hosts that may resolve to a private address
# for an account on the local network, each with the ports allowed besides 443 and 8443.
LOCAL_HOSTS: dict[str, set[int]] = {}
PORTS = frozenset({HTTPS_PORT, 8443})


def configure(local_hosts: str | None) -> None:
    """``DEV_LOCAL_HOSTS``: ``host`` or ``host:port`` entries, comma-separated."""
    LOCAL_HOSTS.clear()
    for entry in (local_hosts or "").split(","):
        name, _, port = entry.strip().lower().partition(":")
        if not name:
            continue
        ports = LOCAL_HOSTS.setdefault(name.rstrip("."), set())
        if port.isdigit() and 1 <= int(port) <= 65535:
            ports.add(int(port))


def local_host(host: str) -> bool:
    return host.lower() in LOCAL_HOSTS


def local_refusal(host: str) -> str:
    return (
        f"{host} resolves to a private address. If it is your own server on your local "
        f"network, add {host} to DEV_LOCAL_HOSTS in the server's settings and tick 'On my "
        "local network' for this account."
    )


def port_refused(host: str, port: int) -> str | None:
    if port in PORTS or port in LOCAL_HOSTS.get(host.lower(), set()):
        return None
    return (
        f"Port {port} is not one the server calls: 443 and 8443, or add {host}:{port} to "
        "DEV_LOCAL_HOSTS in the server's settings."
    )


# Swapped in tests: no test resolves a real name.
resolve: Callable[[str, int], Awaitable[list[str]]] = _getaddrinfo


async def checked_addresses(host: str, port: int, local_network: bool) -> list[str]:
    """The host's addresses, every one allowed; raises ``HostNotAllowed`` otherwise. A
    private address needs both the account's ``local_network`` and the host in
    ``DEV_LOCAL_HOSTS``; the reason never names an address."""
    if _is_ip(host):
        raise HostNotAllowed(f"{host} is an address, not a name")
    if (why := port_refused(host, port)) is not None:
        raise HostNotAllowed(why)
    local_network = local_network and local_host(host)
    try:
        addresses = await resolve(host, port)
    except OSError as exc:
        raise HostNotAllowed(f"{host} could not be resolved") from exc
    if not addresses:
        raise HostNotAllowed(f"{host} could not be resolved")
    for address in addresses:
        if (why := address_refused(address, local_network)) is not None:
            if why == "a private address":
                raise HostNotAllowed(local_refusal(host))
            raise HostNotAllowed(f"{host} resolves to {why}: the server never calls it")
    return addresses


class GuardedBackend(httpcore.AsyncNetworkBackend):
    """httpcore's network backend, checking the host's addresses at every connection and
    connecting to a checked one; TLS then verifies the host's own name."""

    def __init__(
        self, local_network: bool, inner: httpcore.AsyncNetworkBackend | None = None
    ) -> None:
        self.local_network = local_network
        self.inner = inner or httpcore.AnyIOBackend()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,  # noqa: ASYNC109 - httpcore's own signature
        local_address: str | None = None,
        socket_options: Any = None,
    ) -> httpcore.AsyncNetworkStream:
        addresses = await checked_addresses(host, port, self.local_network)
        failed: Exception | None = None
        for address in addresses:
            try:
                return await self.inner.connect_tcp(
                    address, port, timeout, local_address, socket_options
                )
            except httpcore.ConnectError as exc:
                failed = exc
        raise failed or httpcore.ConnectError(f"{host} could not be reached")

    async def connect_unix_socket(self, *args: Any, **kwargs: Any) -> Any:
        raise HostNotAllowed("no local socket")

    async def sleep(self, seconds: float) -> None:
        await self.inner.sleep(seconds)


class GuardedTransport(httpx.AsyncHTTPTransport):
    def __init__(self, local_network: bool) -> None:
        # No proxy from the environment: a proxy would connect where nothing was checked.
        super().__init__(trust_env=False)
        ssl_context = self._pool._ssl_context  # type: ignore[union-attr]
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=ssl_context, network_backend=GuardedBackend(local_network)
        )


_GUARDED: dict[bool, httpx.AsyncClient] = {}


def guarded_client(local_network: bool = False) -> httpx.AsyncClient:
    """The client every call to a code host goes through (one per kind of account)."""
    client = _GUARDED.get(local_network)
    if client is None:
        client = httpx.AsyncClient(transport=GuardedTransport(local_network), trust_env=False)
        _GUARDED[local_network] = client
    return client


class Provider:
    """One code host. ``kind`` names it in the API; the class attributes say what it can do,
    so the apps show only what works there."""

    kind: ClassVar[str] = ""
    label: ClassVar[str] = ""
    default_host: ClassVar[str] = ""
    # OAuth's device flow: the user signs in on the host's own page with a short code.
    device_flow: ClassVar[bool] = False
    # Needs an organization name (Azure DevOps).
    needs_org: ClassVar[bool] = False
    # Can be followed through the user's computers (pr-watch) with nothing asked here.
    via_computers: ClassVar[bool] = False
    # What a repository there may be followed for.
    follows: ClassVar[tuple[str, ...]] = ("prs", "ci", "issues")
    # Asked at sign-in; the write ones only once the user allows actions for this provider.
    read_scopes: ClassVar[tuple[str, ...]] = ()
    write_scopes: ClassVar[tuple[str, ...]] = ()
    # Where to make a personal access token, and what to tick.
    pat_url: ClassVar[str] = ""
    pat_read: ClassVar[str] = ""
    pat_write: ClassVar[str] = ""

    def __init__(
        self,
        http: httpx.AsyncClient | None,
        host: str = "",
        token: str = "",
        org: str = "",
        port: int = HTTPS_PORT,
        local_network: bool = False,
    ) -> None:
        # None: the guarded client (only tests hand in their own).
        self.http = http if http is not None else guarded_client(local_network)
        self.host = host or self.default_host
        self.port = port
        self.token = token
        self.org = org

    @property
    def netloc(self) -> str:
        return self.host if self.port == HTTPS_PORT else f"{self.host}:{self.port}"

    # --- What every provider says about itself ---------------------------------------------

    @classmethod
    def describe(cls, client_id: bool) -> dict[str, Any]:
        """The provider as ``GET /dev/providers`` lists it; ``client_id``: whether the server
        has the OAuth application its device flow needs."""
        return {
            "kind": cls.kind,
            "label": cls.label,
            "default_host": cls.default_host,
            "device_flow": cls.device_flow and client_id,
            "needs_org": cls.needs_org,
            "via_computers": cls.via_computers,
            "follows": list(cls.follows),
            "read_scopes": list(cls.read_scopes),
            "write_scopes": list(cls.write_scopes),
            "token_url": cls.pat_url,
            "token_read": cls.pat_read,
            "token_write": cls.pat_write,
        }

    def scopes(self, write: bool) -> tuple[str, ...]:
        return self.read_scopes + (self.write_scopes if write else ())

    # --- HTTP ------------------------------------------------------------------------------

    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}

    async def request(
        self,
        method: str,
        url: str,
        *,
        data: dict[str, str] | None = None,
        auth: bool = True,
    ) -> Any:
        headers = {"Accept": "application/json", **(self.headers() if auth else {})}
        try:
            resp = await self.http.request(
                method, url, data=data, headers=headers, timeout=TIMEOUT, follow_redirects=False
            )
        except HostNotAllowed as exc:
            raise ProviderBlocked(403, f"{self.label}: {exc}") from exc
        except httpx.HTTPError as exc:
            raise ProviderDown(f"{self.label} unavailable: {type(exc).__name__}") from exc
        if resp.status_code >= 500 or resp.status_code == 429:
            raise ProviderDown(f"{self.label} HTTP {resp.status_code}")
        if 300 <= resp.status_code < 400 or resp.status_code == 203:
            # A sign-in page instead of the API (Azure DevOps with a bad token).
            raise ProviderRefused(401, f"{self.label} did not accept the token.")
        if resp.is_error and not (data is not None and resp.status_code in (400, 401)):
            raise ProviderRefused(resp.status_code, f"{self.label} HTTP {resp.status_code}")
        try:
            return resp.json() if resp.content.strip() else {}
        except ValueError as exc:
            if resp.is_error:
                raise ProviderRefused(
                    resp.status_code, f"{self.label} HTTP {resp.status_code}"
                ) from exc
            raise ProviderDown(f"{self.label} answered oddly.") from exc

    async def get(self, url: str) -> Any:
        return await self.request("GET", url)

    # --- Signing in ------------------------------------------------------------------------

    def device_urls(self) -> tuple[str, str]:
        """Where the device flow starts, and where its token is asked for."""
        raise NotImplementedError

    async def start_device(self, client_id: str, write: bool) -> DeviceCode:
        start, _ = self.device_urls()
        found = await self.request(
            "POST",
            start,
            data={"client_id": client_id, "scope": " ".join(self.scopes(write))},
            auth=False,
        )
        if not isinstance(found, dict) or not isinstance(found.get("device_code"), str):
            message = found.get("error_description") if isinstance(found, dict) else None
            raise ProviderRefused(400, _plain(message, 200) or f"{self.label} refused the sign-in.")
        return DeviceCode(
            device_code=found["device_code"],
            user_code=_plain(found.get("user_code"), 40),
            verification_uri=str(found.get("verification_uri") or ""),
            interval=max(5, int(found.get("interval") or 5)),
            expires_in=int(found.get("expires_in") or 900),
            verification_uri_complete=str(found.get("verification_uri_complete") or ""),
        )

    async def poll_device(self, client_id: str, device_code: str) -> Granted | str:
        """The token once the user said yes; else the OAuth error: ``authorization_pending``,
        ``slow_down``, ``expired_token`` or ``access_denied``."""
        _, grant_url = self.device_urls()
        found = await self.request(
            "POST",
            grant_url,
            data={"client_id": client_id, "device_code": device_code, "grant_type": DEVICE_GRANT},
            auth=False,
        )
        return _granted(found, datetime.now(UTC))

    async def refresh(self, client_id: str, refresh: str) -> Granted | None:
        """A new token from a refresh token, for hosts whose tokens expire (GitLab)."""
        return None

    async def whoami(self) -> str:
        """The token's user name; raises ``ProviderRefused`` for a token the host refuses."""
        raise NotImplementedError

    async def repos(self, query: str = "") -> list[Repo]:
        """The repositories the token reaches, those whose path holds ``query`` first."""
        raise NotImplementedError

    # --- Reading the followed repositories -------------------------------------------------

    def path_of(self, url: str, row: dict[str, Any] | None = None) -> str | None:
        """The followed-list path of a PR, run or issue link on this host; None when the link
        is not one of this provider's."""
        raise NotImplementedError

    async def activity(
        self, me: str, repos: dict[str, set[str]], runs_per_repo: int, now: datetime
    ) -> Activity:
        """What the followed ``repos`` (path to what each is followed for) hold for ``me``."""
        return Activity()

    async def pull(self, url: str) -> dict[str, Any] | None:
        """One PR's ``seen`` now, for one that left the open lists (merged, closed); None
        when the link is not one of this provider's."""
        return None


def _granted(found: Any, now: datetime) -> Granted | str:
    if not isinstance(found, dict):
        return "access_denied"
    token = found.get("access_token")
    if not isinstance(token, str) or not token:
        error = found.get("error")
        return error if isinstance(error, str) and error else "access_denied"
    scope = found.get("scope")
    scopes = tuple(re.split(r"[ ,]+", scope.strip())) if isinstance(scope, str) and scope else ()
    expires = found.get("expires_in")
    expires_at = (
        hub_prs.minute_stamp(now + timedelta(seconds=int(expires)))
        if isinstance(expires, int) and not isinstance(expires, bool) and expires > 0
        else ""
    )
    refresh = found.get("refresh_token")
    return Granted(token, scopes, refresh if isinstance(refresh, str) else "", expires_at)


# --- GitHub (github.com and GitHub Enterprise Server) ------------------------------------------


class GitHub(Provider):
    kind = "github"
    label = "GitHub"
    default_host = "github.com"
    device_flow = True
    follows = FOLLOW
    # GitHub's classic scopes have no read-only access to private repositories: a GitHub App
    # (whose permissions are set on the app, read-only) ignores them. The server never acts
    # on a host without the provider's write opt-in, whatever the token could do.
    read_scopes = ("repo", "read:org", "read:user")
    write_scopes = ("workflow",)
    pat_url = "https://github.com/settings/personal-access-tokens/new"
    pat_read = "Fine-grained, read-only: Metadata, Contents, Pull requests, Issues, Actions"
    pat_write = "Pull requests and Actions: read and write"

    def headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    @property
    def api(self) -> str:
        if self.host == "github.com":
            return "https://api.github.com"
        return f"https://{self.netloc}/api/v3"

    def device_urls(self) -> tuple[str, str]:
        return (
            f"https://{self.netloc}/login/device/code",
            f"https://{self.netloc}/login/oauth/access_token",
        )

    async def whoami(self) -> str:
        found = await self.get(f"{self.api}/user")
        login = found.get("login") if isinstance(found, dict) else None
        if not isinstance(login, str) or not login:
            raise ProviderRefused(401, "GitHub did not say whose token this is.")
        return login

    async def repos(self, query: str = "") -> list[Repo]:
        found: list[Repo] = []
        for page in range(1, REPOS_LISTED // PAGE + 1):
            rows = _dicts(
                await self.get(
                    f"{self.api}/user/repos?per_page={PAGE}&page={page}&sort=pushed"
                    "&affiliation=owner,collaborator,organization_member"
                )
            )
            for row in rows:
                path, url = row.get("full_name"), row.get("html_url")
                if isinstance(path, str) and isinstance(url, str) and url.startswith("https://"):
                    found.append(
                        Repo(
                            path=path,
                            url=url,
                            private=bool(row.get("private")),
                            description=_plain(row.get("description"), DESCRIPTION),
                            archived=bool(row.get("archived")),
                            pushed=_stamp(row.get("pushed_at")),
                        )
                    )
            if len(rows) < PAGE:
                break
        return _searched(found, query)

    def path_of(self, url: str, row: dict[str, Any] | None = None) -> str | None:
        parts = urllib.parse.urlsplit(url)
        if (hub_prs.link_host(url) or "") != self.host:
            return None
        bits = [b for b in parts.path.split("/") if b]
        return f"{bits[0]}/{bits[1]}" if len(bits) >= 2 else None


# --- GitLab (gitlab.com and self-managed) ------------------------------------------------------


class GitLab(Provider):
    kind = "gitlab"
    label = "GitLab"
    default_host = "gitlab.com"
    device_flow = True
    follows = ("prs", "ci", "issues")
    read_scopes = ("read_api", "read_user")
    write_scopes = ("api",)
    pat_url = "https://gitlab.com/-/user_settings/personal_access_tokens"
    pat_read = "Scopes read_api and read_user"
    pat_write = "Scope api"

    @property
    def api(self) -> str:
        return f"https://{self.netloc}/api/v4"

    def device_urls(self) -> tuple[str, str]:
        return (
            f"https://{self.netloc}/oauth/authorize_device",
            f"https://{self.netloc}/oauth/token",
        )

    async def refresh(self, client_id: str, refresh: str) -> Granted | None:
        found = await self.request(
            "POST",
            f"https://{self.netloc}/oauth/token",
            data={"client_id": client_id, "refresh_token": refresh, "grant_type": "refresh_token"},
            auth=False,
        )
        granted = _granted(found, datetime.now(UTC))
        return granted if isinstance(granted, Granted) else None

    async def whoami(self) -> str:
        found = await self.get(f"{self.api}/user")
        name = found.get("username") if isinstance(found, dict) else None
        if not isinstance(name, str) or not name:
            raise ProviderRefused(401, "GitLab did not say whose token this is.")
        return name

    async def repos(self, query: str = "") -> list[Repo]:
        search = f"&search={urllib.parse.quote(query)}" if query else ""
        found: list[Repo] = []
        for page in range(1, REPOS_LISTED // PAGE + 1):
            rows = _dicts(
                await self.get(
                    f"{self.api}/projects?membership=true&simple=true&per_page={PAGE}"
                    f"&page={page}&order_by=last_activity_at{search}"
                )
            )
            for row in rows:
                path, url = row.get("path_with_namespace"), row.get("web_url")
                if isinstance(path, str) and isinstance(url, str) and url.startswith("https://"):
                    found.append(
                        Repo(
                            path=path,
                            url=url,
                            private=row.get("visibility") != "public",
                            description=_plain(row.get("description"), DESCRIPTION),
                            archived=bool(row.get("archived")),
                            pushed=_stamp(row.get("last_activity_at")),
                            ref=str(row.get("id") or ""),
                        )
                    )
            if len(rows) < PAGE:
                break
        return _searched(found, query)

    def path_of(self, url: str, row: dict[str, Any] | None = None) -> str | None:
        if (hub_prs.link_host(url) or "") != self.host:
            return None
        path = urllib.parse.urlsplit(url).path.strip("/")
        path = path.split("/-/")[0] if "/-/" in path else path
        return urllib.parse.unquote(path) or None

    async def pull(self, url: str) -> dict[str, Any] | None:
        match = hub_prs.GITLAB_URL.match(url)
        path = self.path_of(url)
        if match is None or path is None:
            return None
        project = urllib.parse.quote(path, safe="")
        found = await self.get(f"{self.api}/projects/{project}/merge_requests/{match['id']}")
        return gitlab_seen(found) if isinstance(found, dict) else None

    async def activity(
        self, me: str, repos: dict[str, set[str]], runs_per_repo: int, now: datetime
    ) -> Activity:
        found = Activity()
        wanted = {path.lower(): kinds for path, kinds in repos.items()}

        def follows(url: str, kind: str) -> bool:
            path = (self.path_of(url) or "").lower()
            return kind in wanted.get(path, set())

        async def listed(what: str, query: str) -> list[dict[str, Any]]:
            try:
                return _dicts(await self.get(f"{self.api}/{what}?{query}&per_page={PAGE}"))
            except (ProviderDown, ProviderRefused) as exc:
                found.errors.append(f"{what}: {exc}")
                return []

        user = urllib.parse.quote(me)
        mine = await listed("merge_requests", "scope=created_by_me&state=opened")
        asked = await listed("merge_requests", f"scope=all&state=opened&reviewer_username={user}")
        for mr in mine:
            url = str(mr.get("web_url") or "")
            if follows(url, "prs"):
                found.prs[hub_prs.normalize(url)] = gitlab_seen(mr)
        for mr in asked:
            url = str(mr.get("web_url") or "")
            if follows(url, "prs") and not mr.get("draft"):
                found.reviews.append(
                    {
                        "url": url,
                        "repo": _last(self.path_of(url)),
                        "number": str(mr.get("iid") or ""),
                        "title": _plain(mr.get("title"), TITLE),
                        "author": _plain((mr.get("author") or {}).get("username"), 40),
                        "updated": _stamp(mr.get("updated_at")),
                    }
                )
        if any("issues" in kinds for kinds in wanted.values()):
            for issue in await listed("issues", "scope=assigned_to_me&state=opened"):
                url = str(issue.get("web_url") or "")
                if follows(url, "issues") and (row := gitlab_issue(issue, self.path_of(url))):
                    found.issues.append(row)
        for path, kinds in sorted(repos.items()):
            if "ci" not in kinds or runs_per_repo <= 0:
                continue
            project = urllib.parse.quote(path, safe="")
            for run in await listed(
                f"projects/{project}/pipelines", f"username={user}&order_by=id&sort=desc"
            ):
                if (row := gitlab_run(run, path)) is not None:
                    found.builds.append(row)
                    if sum(1 for b in found.builds if b["repo"] == row["repo"]) >= runs_per_repo:
                        break
        return found


GITLAB_RUN = {
    "created": "queued",
    "waiting_for_resource": "queued",
    "preparing": "queued",
    "pending": "queued",
    "scheduled": "queued",
    "running": "running",
    "success": "succeeded",
    "failed": "failed",
    "canceled": "canceled",
    "skipped": "canceled",
    "manual": "queued",
}
GITLAB_CHECK = {
    "success": "succeeded",
    "failed": "failed",
    "canceled": "canceled",
    "running": "pending",
    "pending": "pending",
    "created": "pending",
}


def _last(path: str | None) -> str:
    return (path or "").rpartition("/")[2]


def gitlab_seen(mr: dict[str, Any]) -> dict[str, Any]:
    """A merge request as pr-watch records a PR's ``seen``."""
    state = str(mr.get("state") or "opened")
    status = {"opened": "open", "merged": "merged", "closed": "closed", "locked": "open"}.get(
        state, "open"
    )
    pipeline = mr.get("head_pipeline") if isinstance(mr.get("head_pipeline"), dict) else None
    checks = {}
    if pipeline is not None:
        checks["pipeline"] = {
            "name": "pipeline",
            "state": GITLAB_CHECK.get(str(pipeline.get("status") or ""), "pending"),
            "link": str(pipeline.get("web_url") or ""),
        }
    seen: dict[str, Any] = {
        "title": _plain(mr.get("title"), TITLE),
        "description": _plain(mr.get("description"), 1500),
        "status": status,
        "target": _plain(mr.get("target_branch"), 200),
        "source": _plain(mr.get("source_branch"), 200),
        "updated": _stamp(mr.get("updated_at")),
        "votes": {},
        "comments": {},
        "checks": checks,
    }
    if mr.get("has_conflicts"):
        seen["conflicts"] = True
    return seen


def gitlab_issue(issue: dict[str, Any], path: str | None) -> dict[str, Any] | None:
    url = str(issue.get("web_url") or "")
    if not url.startswith("https://") or not path:
        return None
    owner, _, repo = path.rpartition("/")
    notes = issue.get("user_notes_count")
    return {
        "url": url,
        "repo": repo,
        "owner": owner,
        "number": str(issue.get("iid") or ""),
        "title": _plain(issue.get("title"), 200),
        "author": _plain((issue.get("author") or {}).get("username"), 40) or "ghost",
        "state": "open" if issue.get("state") == "opened" else "closed",
        "reason": "",
        "labels": sorted(_plain(label, 50) for label in issue.get("labels") or [] if label),
        "comments": notes if isinstance(notes, int) and not isinstance(notes, bool) else 0,
        "at": str(issue.get("updated_at") or ""),
        "updated": _stamp(issue.get("updated_at")),
        "closed": _stamp(issue.get("closed_at")),
    }


def gitlab_run(run: dict[str, Any], path: str) -> dict[str, Any] | None:
    url = run.get("web_url")
    if not isinstance(url, str) or not url.startswith("https://"):
        return None
    status = GITLAB_RUN.get(str(run.get("status") or ""), "failed")
    return {
        "url": url,
        "repo": _last(path),
        "pipeline": _plain(run.get("source") or "pipeline", 80) or "pipeline",
        "number": str(run.get("id") or ""),
        "branch": _plain(run.get("ref"), 200),
        "status": status,
        "requestedBy": _plain((run.get("user") or {}).get("username"), 40),
        "trigger": "manual" if run.get("source") in ("web", "api", "trigger") else "push",
        "commit": "",
        "queued": _stamp(run.get("created_at")),
        "started": _stamp(run.get("started_at")),
        "ended": _stamp(run.get("updated_at")) if status not in hub_prs.BUILD_RUNNING else "",
    }


# --- Azure DevOps --------------------------------------------------------------------------------


class AzureDevOps(Provider):
    kind = "ado"
    label = "Azure DevOps"
    default_host = "dev.azure.com"
    needs_org = True
    via_computers = True
    follows = ("prs", "ci")
    pat_url = "https://dev.azure.com/{org}/_usersSettings/tokens"
    pat_read = "Code (Read), Build (Read)"
    pat_write = "Code (Read & write), Build (Read & execute)"

    def headers(self) -> dict[str, str]:
        basic = base64.b64encode(f":{self.token}".encode()).decode()
        return {"Authorization": f"Basic {basic}"}

    @property
    def api(self) -> str:
        return f"https://dev.azure.com/{urllib.parse.quote(self.org)}"

    async def whoami(self) -> str:
        found = await self.get(f"{self.api}/_apis/connectionData")
        user = found.get("authenticatedUser") if isinstance(found, dict) else None
        ident = user.get("id") if isinstance(user, dict) else None
        if not isinstance(ident, str) or not ident or ident.strip("0-") == "":
            raise ProviderRefused(401, "Azure DevOps did not accept the token.")
        return ident

    async def repos(self, query: str = "") -> list[Repo]:
        found = await self.get(f"{self.api}/_apis/git/repositories?api-version=7.1")
        rows = _dicts(found.get("value") if isinstance(found, dict) else None)
        repos = []
        for row in rows:
            project = (row.get("project") or {}).get("name")
            name, url = row.get("name"), row.get("webUrl")
            if row.get("isDisabled") or not all(isinstance(v, str) for v in (project, name, url)):
                continue
            repos.append(
                Repo(
                    path=f"{self.org}/{project}/{name}",
                    url=str(url),
                    private=(row.get("project") or {}).get("visibility") != "public",
                    ref=str(row.get("id") or ""),
                )
            )
        return _searched(repos, query)[:REPOS_LISTED]

    def path_of(self, url: str, row: dict[str, Any] | None = None) -> str | None:
        return ado_path(url, row)

    async def pull(self, url: str) -> dict[str, Any] | None:
        match = hub_prs.ADO_URL.match(url)
        if match is None:
            return None
        quote = urllib.parse.quote
        found = await self.get(
            f"{self.api}/{quote(urllib.parse.unquote(match['project']))}/_apis/git/repositories/"
            f"{quote(urllib.parse.unquote(match['repo']))}/pullrequests/{match['id']}"
            "?api-version=7.1"
        )
        return ado_seen(found) if isinstance(found, dict) else None

    async def activity(
        self, me: str, repos: dict[str, set[str]], runs_per_repo: int, now: datetime
    ) -> Activity:
        found = Activity()
        wanted = {path.lower(): kinds for path, kinds in repos.items()}

        async def listed(url: str, what: str) -> list[dict[str, Any]]:
            try:
                answer = await self.get(url)
            except (ProviderDown, ProviderRefused) as exc:
                found.errors.append(f"{what}: {exc}")
                return []
            return _dicts(answer.get("value") if isinstance(answer, dict) else None)

        base = f"{self.api}/_apis/git/pullrequests?api-version=7.1&searchCriteria.status=active"
        mine = await listed(f"{base}&searchCriteria.creatorId={me}", "your pull requests")
        asked = await listed(f"{base}&searchCriteria.reviewerId={me}", "review requests")
        for pr in mine:
            url, path = ado_pr_url(self.org, pr)
            if url and "prs" in wanted.get(path.lower(), set()):
                found.prs[url] = ado_seen(pr)
        for pr in asked:
            url, path = ado_pr_url(self.org, pr)
            mine_too = (pr.get("createdBy") or {}).get("id") == me
            followed = wanted.get(path.lower(), set())
            if url and not mine_too and not pr.get("isDraft") and "prs" in followed:
                found.reviews.append(
                    {
                        "url": url,
                        "repo": _last(path),
                        "number": str(pr.get("pullRequestId") or ""),
                        "title": _plain(pr.get("title"), TITLE),
                        "author": _plain((pr.get("createdBy") or {}).get("displayName"), 40),
                        "updated": _stamp(pr.get("creationDate")),
                    }
                )
        if runs_per_repo > 0:
            for path, kinds in sorted(repos.items()):
                if "ci" not in kinds or path.count("/") != 2:
                    continue
                _, project, name = path.split("/")
                runs = await listed(
                    f"{self.api}/{urllib.parse.quote(project)}/_apis/build/builds?api-version=7.1"
                    f"&requestedFor={me}&$top={runs_per_repo * 3}&queryOrder=queueTimeDescending",
                    f"pipeline runs of {path}",
                )
                kept = [
                    row
                    for run in runs
                    if (run.get("repository") or {}).get("name") == name
                    and (row := ado_run(run, name)) is not None
                ]
                found.builds += kept[:runs_per_repo]
        return found


_ADO_PLACE = re.compile(
    r"https://(?:dev\.azure\.com/(?P<org>[^/]+)|(?P<org2>[^./]+)\.visualstudio\.com)"
    r"/(?P<project>[^/]+)/(?:_git/(?P<repo>[^/?#]+))?"
)
ADO_VOTES = {10: "approved", 5: "approved with suggestions", -5: "waiting", -10: "rejected"}
ADO_RUN = {"notStarted": "queued", "inProgress": "running", "postponed": "queued"}
ADO_RESULT = {
    "succeeded": "succeeded",
    "partiallySucceeded": "issues",
    "failed": "failed",
    "canceled": "canceled",
}


def ado_path(url: str, row: dict[str, Any] | None = None) -> str | None:
    """``org/project/repo`` of an Azure DevOps link; a run's link names no repository, its
    row does (``repo``)."""
    match = _ADO_PLACE.match(url)
    if match is None:
        return None
    org = urllib.parse.unquote(match["org"] or match["org2"])
    repo = match["repo"] or (str(row.get("repo") or "") if row else "")
    if not repo:
        return None
    project = urllib.parse.unquote(match["project"])
    return f"{org}/{project}/{urllib.parse.unquote(repo)}"


def ado_pr_url(org: str, pr: dict[str, Any]) -> tuple[str, str]:
    repo = pr.get("repository") if isinstance(pr.get("repository"), dict) else {}
    project = (repo.get("project") or {}).get("name")
    name, number = repo.get("name"), pr.get("pullRequestId")
    if not isinstance(project, str) or not isinstance(name, str) or not isinstance(number, int):
        return "", ""
    quote = urllib.parse.quote
    url = f"https://dev.azure.com/{quote(org)}/{quote(project)}/_git/{quote(name)}/pullrequest/{number}"
    return url, f"{org}/{project}/{name}"


def ado_seen(pr: dict[str, Any]) -> dict[str, Any]:
    votes = {}
    for reviewer in _dicts(pr.get("reviewers")):
        vote = reviewer.get("vote")
        name = _plain(reviewer.get("displayName"), 80)
        if name and isinstance(vote, int) and vote in ADO_VOTES:
            votes[name] = ADO_VOTES[vote]
    status = {"active": "active", "completed": "completed", "abandoned": "abandoned"}.get(
        str(pr.get("status") or ""), "active"
    )
    seen: dict[str, Any] = {
        "title": _plain(pr.get("title"), TITLE),
        "description": _plain(pr.get("description"), 1500),
        "status": status,
        "target": _plain(str(pr.get("targetRefName") or "").removeprefix("refs/heads/"), 200),
        "source": _plain(str(pr.get("sourceRefName") or "").removeprefix("refs/heads/"), 200),
        "updated": _stamp(pr.get("creationDate")),
        "votes": votes,
        "comments": {},
        "checks": {},
    }
    if pr.get("mergeStatus") == "conflicts":
        seen["conflicts"] = True
    return seen


def ado_run(run: dict[str, Any], repo: str) -> dict[str, Any] | None:
    url = ((run.get("_links") or {}).get("web") or {}).get("href")
    if not isinstance(url, str) or not url.startswith("https://"):
        return None
    status = ADO_RUN.get(str(run.get("status") or "")) or ADO_RESULT.get(
        str(run.get("result") or ""), "failed"
    )
    return {
        "url": url,
        "repo": repo,
        "pipeline": _plain((run.get("definition") or {}).get("name"), 80) or "pipeline",
        "number": _plain(run.get("buildNumber"), 40),
        "branch": _plain(str(run.get("sourceBranch") or "").removeprefix("refs/heads/"), 200),
        "status": status,
        "requestedBy": _plain((run.get("requestedFor") or {}).get("displayName"), 40),
        "trigger": "manual" if run.get("reason") == "manual" else "push",
        "commit": "",
        "queued": _stamp(run.get("queueTime")),
        "started": _stamp(run.get("startTime")),
        "ended": _stamp(run.get("finishTime")) if status not in hub_prs.BUILD_RUNNING else "",
    }


def _searched(repos: list[Repo], query: str) -> list[Repo]:
    """Those whose path holds every word of ``query``, live ones first, then most recent."""
    words = query.lower().split()
    kept = [repo for repo in repos if all(word in repo.path.lower() for word in words)]
    return sorted(kept, key=lambda repo: (repo.archived, _negated(repo.pushed), repo.path.lower()))


def _negated(stamp: str) -> float:
    return -hub_prs.epoch(stamp)


PROVIDERS: dict[str, type[Provider]] = {p.kind: p for p in (GitHub, GitLab, AzureDevOps)}
# Named in the docs and the API as the next ones; a subclass each, not built yet.
LATER = ("bitbucket", "gitea")


def provider(
    kind: str,
    http: httpx.AsyncClient | None,
    host: str = "",
    token: str = "",
    org: str = "",
    port: int = HTTPS_PORT,
    local_network: bool = False,
) -> Provider:
    try:
        cls = PROVIDERS[kind]
    except KeyError:
        raise ValueError(f"unknown provider {kind!r}") from None
    return cls(http, host, token, org, port, local_network)


def of_account(
    account: dict[str, Any], token: str = "", http: httpx.AsyncClient | None = None
) -> Provider:
    """The provider of a followed-list account, with its port and network choice."""
    return provider(
        account["provider"],
        http,
        account["host"],
        token,
        account.get("org") or "",
        int(account.get("port") or HTTPS_PORT),
        bool(account.get("local_network")),
    )


def valid_org(value: Any) -> str:
    text = value.strip() if isinstance(value, str) else ""
    if not _ORG.fullmatch(text):
        raise ValueError("org must be the organization's name as in dev.azure.com/<org>")
    return text
