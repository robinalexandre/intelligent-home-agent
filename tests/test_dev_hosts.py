"""Where the server may connect for a code host (dev_providers.py): a name only, https,
never a loopback, link-local (the cloud metadata address), multicast, unspecified or
reserved address, a private one only for an account the user put on their local network,
checked again at every connection and connected to as checked. No real name is resolved."""

import httpcore
import httpx
import pytest
import respx

from lineup_agent import dev_providers
from lineup_agent.dev_providers import (
    GitLab,
    GuardedBackend,
    HostNotAllowed,
    ProviderBlocked,
    address_refused,
    checked_addresses,
    clean_host,
    valid_port,
)

PUBLIC = "93.184.215.14"


class Resolver:
    """Answers from a table, and counts the lookups."""

    def __init__(self, answers: dict[str, list[list[str]]]) -> None:
        self.answers = answers
        self.asked: list[str] = []

    async def __call__(self, host: str, port: int) -> list[str]:
        self.asked.append(host)
        found = self.answers.get(host)
        if not found:
            raise OSError("no such name")
        return found.pop(0) if len(found) > 1 else found[0]


@pytest.fixture
def resolver(monkeypatch):
    def use(**answers: list[list[str]]) -> Resolver:
        table = {host.replace("_", "."): list(values) for host, values in answers.items()}
        found = Resolver(table)
        monkeypatch.setattr(dev_providers, "resolve", found)
        return found

    return use


@pytest.fixture
def listed(monkeypatch):
    """DEV_LOCAL_HOSTS as the server's owner set it, for one test."""
    monkeypatch.setattr(dev_providers, "LOCAL_HOSTS", {})

    def use(value: str) -> None:
        dev_providers.configure(value)

    return use


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "::1",
        "169.254.169.254",
        "fe80::1",
        "224.0.0.1",
        "ff02::1",
        "0.0.0.0",  # noqa: S104 - an address the server refuses, not one it binds
        "::",
        "240.0.0.1",
        "::ffff:127.0.0.1",
        "::ffff:169.254.169.254",
    ],
)
def test_never_these_addresses_even_on_the_local_network(address):
    assert address_refused(address, local_network=False)
    assert address_refused(address, local_network=True)


@pytest.mark.parametrize(
    "address", ["10.0.0.5", "192.168.1.50", "172.16.3.4", "fd00::1", "100.64.0.1"]
)
def test_private_addresses_only_on_the_users_say_so(address):
    assert address_refused(address, local_network=False) == "a private address"
    assert address_refused(address, local_network=True) is None


def test_public_addresses_are_fine():
    assert address_refused(PUBLIC, local_network=False) is None
    assert address_refused("2606:4700:4700::1111", local_network=False) is None


@pytest.mark.parametrize(
    "typed",
    ["10.0.0.1", "https://127.0.0.1:8443/x", "[::1]", "169.254.169.254", "http://git.example.com"],
)
def test_a_host_is_a_name_reached_over_https(typed):
    with pytest.raises(ValueError):
        clean_host(typed, "gitlab.com")


def test_a_typed_port_is_left_to_the_port_field():
    assert clean_host("https://Git.Example.com:8443/group", "gitlab.com") == "git.example.com"
    assert valid_port(None) == 443 and valid_port(8443) == 8443
    for bad in (0, 70000, "443", True):
        with pytest.raises(ValueError):
            valid_port(bad)


async def test_every_address_of_the_name_must_be_allowed(resolver, listed):
    listed("git.example.com")
    resolver(git_example_com=[[PUBLIC, "127.0.0.1"]])
    with pytest.raises(HostNotAllowed, match="never calls it") as refused:
        await checked_addresses("git.example.com", 443, local_network=True)
    assert "127.0.0.1" not in str(refused.value)
    resolver(git_example_com=[["192.168.1.50"]])
    with pytest.raises(HostNotAllowed, match="DEV_LOCAL_HOSTS") as refused:
        await checked_addresses("git.example.com", 443, local_network=False)
    assert "192.168" not in str(refused.value)
    assert await checked_addresses("git.example.com", 443, local_network=True) == ["192.168.1.50"]
    with pytest.raises(HostNotAllowed, match="resolved"):
        await checked_addresses("nowhere.example.com", 443, local_network=False)


async def test_a_private_address_needs_the_host_listed_on_the_server(resolver, listed):
    resolver(git_example_com=[["192.168.1.50"]])
    listed("")
    # The account's flag alone, as any paired app may send it, is not enough.
    with pytest.raises(HostNotAllowed, match="add git.example.com to DEV_LOCAL_HOSTS"):
        await checked_addresses("git.example.com", 443, local_network=True)
    listed("other.example.com, git.example.com")
    assert await checked_addresses("git.example.com", 443, local_network=True)


async def test_ports_443_and_8443_unless_the_setting_names_another(resolver, listed):
    resolver(git_example_com=[[PUBLIC]])
    listed("")
    for port in (443, 8443):
        assert await checked_addresses("git.example.com", port, local_network=False)
    with pytest.raises(HostNotAllowed, match="git.example.com:3443 to DEV_LOCAL_HOSTS"):
        await checked_addresses("git.example.com", 3443, local_network=False)
    with pytest.raises(HostNotAllowed):
        await checked_addresses("git.example.com", 22, local_network=False)
    listed("git.example.com:3443")
    assert await checked_addresses("git.example.com", 3443, local_network=False)
    assert dev_providers.port_refused("other.example.com", 3443)


def test_the_setting_is_read_leniently(listed):
    listed(" Git.Example.com:3443 ,, lab.example.com., bad:port:x ")
    assert dev_providers.LOCAL_HOSTS == {
        "git.example.com": {3443},
        "lab.example.com": set(),
        "bad": set(),
    }


class Stream(httpcore.AsyncNetworkStream):
    def __init__(self, record: dict) -> None:
        self.record = record
        self.answer = (
            b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 2\r\n\r\n{}"
        )

    async def read(self, max_bytes: int, timeout: float | None = None) -> bytes:  # noqa: ASYNC109
        answer, self.answer = self.answer, b""
        return answer

    async def write(self, buffer: bytes, timeout: float | None = None) -> None:  # noqa: ASYNC109
        self.record["sent"] = self.record.get("sent", b"") + buffer

    async def aclose(self) -> None:
        return None

    async def start_tls(self, ssl_context, server_hostname=None, timeout=None):  # noqa: ASYNC109
        self.record["sni"] = server_hostname
        return self


class Inner(httpcore.AsyncNetworkBackend):
    def __init__(self) -> None:
        self.record: dict = {}

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):  # noqa: ASYNC109
        self.record["connected"] = (host, port)
        return Stream(self.record)

    async def sleep(self, seconds: float) -> None:
        return None


async def test_the_checked_address_is_connected_to_with_the_hosts_own_name(resolver):
    resolver(git_example_com=[[PUBLIC]])
    inner = Inner()
    pool = httpcore.AsyncConnectionPool(network_backend=GuardedBackend(False, inner))
    answer = await pool.request("GET", "https://git.example.com:8443/api/v4/user")
    assert answer.status == 200
    assert inner.record["connected"] == (PUBLIC, 8443)
    assert inner.record["sni"] == "git.example.com"
    assert b"Host: git.example.com:8443" in inner.record["sent"]


async def test_a_name_that_changes_its_answer_is_checked_again(resolver):
    found = resolver(git_example_com=[[PUBLIC], ["127.0.0.1"]])
    backend = GuardedBackend(False, Inner())
    await backend.connect_tcp("git.example.com", 443)
    with pytest.raises(HostNotAllowed):
        await backend.connect_tcp("git.example.com", 443)
    assert found.asked == ["git.example.com", "git.example.com"]


async def test_no_unix_socket():
    with pytest.raises(HostNotAllowed):
        await GuardedBackend(True, Inner()).connect_unix_socket("/var/run/docker.sock")


async def test_a_provider_on_a_refused_host_is_blocked_before_any_connection(resolver):
    resolver(git_example_com=[["169.254.169.254"]])
    gitlab = GitLab(None, host="git.example.com", token="t", local_network=True)
    with pytest.raises(ProviderBlocked, match="never calls it") as refused:
        await gitlab.whoami()
    assert "169.254" not in str(refused.value)


def test_the_guarded_client_takes_no_proxy_from_the_environment(monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example.com:3128")
    monkeypatch.setattr(dev_providers, "_GUARDED", {})
    client = dev_providers.guarded_client(False)
    assert client._mounts == {} or all(v is None for v in client._mounts.values())
    assert isinstance(client._transport._pool._network_backend, GuardedBackend)


@respx.mock
async def test_a_self_managed_port_is_used_in_every_call():
    respx.get("https://git.example.com:8443/api/v4/user").mock(
        return_value=httpx.Response(200, json={"username": "sam"})
    )
    async with httpx.AsyncClient() as http:
        assert await GitLab(http, host="git.example.com", port=8443).whoami() == "sam"
        start, token = GitLab(http, host="git.example.com", port=8443).device_urls()
    assert start == "https://git.example.com:8443/oauth/authorize_device"
    assert token.startswith("https://git.example.com:8443/")
