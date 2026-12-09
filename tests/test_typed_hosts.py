"""Servers typed in the app, checked at every connection (typed_hosts.py): IMAP, SMTP, the
mail watch, CalDAV and CardDAV. No test opens a socket or resolves a real name."""

import asyncio
from pathlib import Path

import httpx
import pytest
import respx

from lineup_agent import dev_providers, typed_hosts
from lineup_agent.accounts import AccountsRuntime, AccountStore
from lineup_agent.config import Settings
from lineup_agent.tools.base import ToolError
from lineup_agent.tools.contacts import CardDavBirthdays
from lineup_agent.typed_hosts import (
    GuardedIMAP4_SSL,
    GuardedSMTP,
    GuardedSMTP_SSL,
    HostRefused,
    checked,
    dav_target,
    guarded_dav_client,
    guarded_http,
    open_tls_stream,
)

PUBLIC = "93.184.215.14"


@pytest.fixture
def dns(monkeypatch):
    """Every name resolves to what ``answers`` says, public by default."""
    answers: dict[str, list[str]] = {}

    def resolve(host: str, port: int) -> list[str]:
        return answers.get(host, [PUBLIC])

    async def resolve_async(host: str, port: int) -> list[str]:
        return answers.get(host, [PUBLIC])

    monkeypatch.setattr(typed_hosts, "resolve", resolve)
    monkeypatch.setattr(dev_providers, "resolve", resolve_async)
    return answers


@pytest.fixture
def sockets(monkeypatch):
    """socket.create_connection recorded; it hands back a stand-in socket."""
    opened: list[tuple[str, int]] = []

    def create_connection(address, timeout=None, *args):
        opened.append(address)
        return object()

    monkeypatch.setattr(typed_hosts.socket, "create_connection", create_connection)
    return opened


class Context:
    def __init__(self) -> None:
        self.names: list[str] = []

    def wrap_socket(self, sock, server_hostname=None):
        self.names.append(server_hostname)
        return sock


# --- The check ----------------------------------------------------------------------------


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.5", "169.254.169.254", "::1"])
def test_a_name_rebound_to_the_servers_network_is_refused_at_connect(dns, sockets, address):
    dns["imap.example.com"] = [PUBLIC, address]
    with pytest.raises(HostRefused) as refused:
        typed_hosts.connect("imap.example.com", 993, typed_hosts.IMAP_PORTS, 5)
    assert address not in str(refused.value) and sockets == []


def test_a_port_outside_the_services_is_refused(dns):
    with pytest.raises(HostRefused):
        checked("imap.example.com", 22, typed_hosts.IMAP_PORTS)


def test_a_name_that_does_not_resolve_is_refused(monkeypatch):
    def nowhere(host, port):
        raise OSError("no such name")

    monkeypatch.setattr(typed_hosts, "resolve", nowhere)
    with pytest.raises(HostRefused):
        checked("imap.example.com", 993, typed_hosts.IMAP_PORTS)


# --- IMAP and SMTP ------------------------------------------------------------------------


def test_imap_connects_to_the_checked_address_and_tls_checks_the_typed_name(dns, sockets):
    imap = GuardedIMAP4_SSL.__new__(GuardedIMAP4_SSL)
    imap.host, imap.port, imap.ssl_context = "imap.example.com", 993, Context()
    imap._create_socket(5)
    assert sockets == [(PUBLIC, 993)]
    assert imap.ssl_context.names == ["imap.example.com"]


def test_smtp_connects_to_the_checked_address_and_tls_checks_the_typed_name(dns, sockets):
    plain = GuardedSMTP.__new__(GuardedSMTP)
    plain._get_socket("smtp.example.com", 587, 5)
    secure = GuardedSMTP_SSL.__new__(GuardedSMTP_SSL)
    secure.context, secure._host = Context(), "smtp.example.com"
    secure._get_socket("smtp.example.com", 465, 5)
    assert sockets == [(PUBLIC, 587), (PUBLIC, 465)]
    assert secure.context.names == ["smtp.example.com"]
    dns["smtp.example.com"] = ["192.168.1.50"]
    with pytest.raises(HostRefused):
        plain._get_socket("smtp.example.com", 587, 5)


async def test_the_mail_watch_opens_the_checked_address(dns, monkeypatch):
    opened: list = []

    async def open_connection(host, port, **kwargs):
        opened.append((host, port, kwargs["server_hostname"]))
        return "reader", "writer"

    monkeypatch.setattr(asyncio, "open_connection", open_connection)
    assert await open_tls_stream("imap.example.com", 993, None, 1024) == ("reader", "writer")
    assert opened == [(PUBLIC, 993, "imap.example.com")]
    dns["imap.example.com"] = ["127.0.0.1"]
    with pytest.raises(HostRefused):
        await open_tls_stream("imap.example.com", 993, None, 1024)


def runtime(tmp_path: Path, *accounts: dict) -> AccountsRuntime:
    settings = Settings(
        _env_file=None, data_dir=str(tmp_path), llm_api_key="k", agent_api_token="t" * 40
    )
    store = AccountStore(tmp_path / "accounts.json")
    store.accounts.extend(accounts)
    return AccountsRuntime(settings, httpx.AsyncClient(), store)


def password_account(**values) -> dict:
    return {
        "id": "acc_00000001",
        "provider": "other",
        "label": "Mail",
        "address": "jo@example.com",
        "username": "jo@example.com",
        "auth": "password",
        "secret": "pw",
        "source": "app",
        "paused": False,
        "imap": {"host": "imap.example.com", "port": 993},
        "smtp": {"host": "smtp.example.com", "port": 587},
        "caldav_url": None,
        "carddav_url": None,
        "mail": {"on": True, "access": "read"},
        "calendar": None,
        "contacts": None,
        **values,
    }


def test_only_a_server_typed_in_the_app_is_guarded(tmp_path):
    typed = password_account()
    preset = password_account(
        id="acc_00000002",
        provider="fastmail",
        label="Fastmail",
        imap={"host": "imap.fastmail.com", "port": 993},
        smtp={"host": "smtp.fastmail.com", "port": 465},
    )
    from_env = password_account(id="acc_00000003", label="Env", source="server")
    accounts = runtime(tmp_path, typed, preset, from_env)
    assert accounts.mail_account(typed).guarded is True
    assert accounts.mail_account(preset).guarded is False
    assert accounts.mail_account(from_env).guarded is False


# --- CalDAV and CardDAV -------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    ["http://dav.example.com/", "https://dav.example.com:2375/", "ftp://dav.example.com/", "x"],
)
def test_a_dav_address_off_https_or_its_ports_is_refused(url):
    with pytest.raises(HostRefused):
        dav_target(url)
    assert dav_target("https://dav.example.com:8443/cal/") == ("dav.example.com", 8443)


def test_caldav_checks_every_request_and_redirect_and_pins_the_address(dns, monkeypatch):
    import caldav

    sent: list[str] = []

    def parent(self, url, *args, **kwargs):
        sent.append(str(url))
        if str(url).endswith("/moved/"):
            # The library follows a redirect by asking again: the same check applies.
            return self._sync_request("https://inside.example.com/cal/")
        return "answer"

    pinned: list[tuple[str, str]] = []

    def pinned_session(host, address):
        pinned.append((host, address))
        return "session"

    monkeypatch.setattr(caldav.DAVClient, "_sync_request", parent)
    monkeypatch.setattr(typed_hosts, "_pinned_session", pinned_session)
    client = guarded_dav_client("https://dav.example.com/", "jo", "pw")
    assert client._follows_redirects("GET") is False
    assert client._sync_request("https://dav.example.com/cal/") == "answer"
    assert pinned == [("dav.example.com", PUBLIC)] and client.session == "session"
    with pytest.raises(HostRefused):
        client._sync_request("http://dav.example.com/cal/")
    dns["inside.example.com"] = ["10.0.0.5"]
    with pytest.raises(HostRefused):
        client._sync_request("https://dav.example.com/moved/")
    assert sent == ["https://dav.example.com/cal/", "https://dav.example.com/moved/"]
    with pytest.raises(HostRefused):
        guarded_dav_client("http://dav.example.com/", "jo", "pw")


async def test_a_dav_connection_to_a_rebound_name_is_refused(dns):
    dns["dav.example.com"] = ["127.0.0.1"]
    async with guarded_http() as http:
        with pytest.raises(httpx.ConnectError):
            await http.request("PROPFIND", "https://dav.example.com/")


def multistatus(prop: str, href: str) -> str:
    return (
        '<d:multistatus xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:carddav">'
        f"<d:response><d:href>/</d:href><d:propstat><d:prop><{prop}><d:href>{href}</d:href>"
        f"</{prop}></d:prop></d:propstat></d:response></d:multistatus>"
    )


@pytest.mark.parametrize(
    "href", ["http://dav.example.com/principal/", "https://dav.example.com:2375/principal/"]
)
@respx.mock
async def test_a_carddav_href_off_https_or_its_ports_is_refused(href):
    respx.route(method="PROPFIND", url="https://dav.example.com/").mock(
        return_value=httpx.Response(207, text=multistatus("d:current-user-principal", href))
    )
    async with httpx.AsyncClient() as http:
        book = CardDavBirthdays(http, "https://dav.example.com/", "jo", "pw", "UTC", guarded=True)
        with pytest.raises(ToolError) as refused:
            await book.birthdays()
    assert "Contacts unavailable" in str(refused.value)
    assert len(respx.calls) == 1


@respx.mock
async def test_a_carddav_redirect_is_not_followed():
    respx.route(method="PROPFIND", url="https://dav.example.com/").mock(
        return_value=httpx.Response(301, headers={"Location": "https://10.0.0.5/"})
    )
    async with httpx.AsyncClient(follow_redirects=True) as http:
        book = CardDavBirthdays(http, "https://dav.example.com/", "jo", "pw", "UTC", guarded=True)
        with pytest.raises(ToolError):
            await book.birthdays()
    assert [str(c.request.url) for c in respx.calls] == ["https://dav.example.com/"]


def test_the_pinned_session_resolves_only_the_checked_name():
    session = typed_hosts._pinned_session("dav.example.com", PUBLIC)
    assert session.resolver is not None
