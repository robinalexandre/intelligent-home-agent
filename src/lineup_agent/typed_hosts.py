"""Connections to a mail, CalDAV or CardDAV server the user typed in the app (accounts.py),
checked each time one is made, not only when the account was added: every address the
name resolves to must be public and the port one of the service's, and the connection goes
to the address that was checked while TLS still checks the typed name. A name that later
resolves to the server's own network (loopback, private, link-local, the cloud's metadata
address) is refused there.

The servers of ``.env`` and the providers' presets are not guarded here: a server on the
home network named in ``.env`` is the owner's own choice.
"""

from __future__ import annotations

import imaplib
import smtplib
import socket
import ssl
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

import httpcore
import httpx

from lineup_agent import dev_providers

IMAP_PORTS = (993, 143)
SMTP_PORTS = (465, 587, 25, 2525)
DAV_PORTS = (443, 8443)


class HostRefused(OSError):
    """A typed server the server will not call; the message never names an address."""


def _getaddrinfo(host: str, port: int) -> list[str]:
    found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(str(info[4][0]) for info in found))


# Swapped in tests: no test resolves a real name.
resolve: Callable[[str, int], list[str]] = _getaddrinfo


def checked(host: str, port: int, ports: tuple[int, ...]) -> list[str]:
    """The host's addresses, every one public, on an allowed port; ``HostRefused``
    otherwise."""
    if port not in ports:
        raise HostRefused(f"Port {port} of {host} is not one the server calls.")
    try:
        addresses = resolve(host, port)
    except OSError:
        addresses = []
    if not addresses:
        raise HostRefused(f"{host} could not be resolved")
    for address in addresses:
        if (why := dev_providers.address_refused(address, False)) is not None:
            raise HostRefused(f"{host} resolves to {why}: the server never calls it")
    return addresses


def connect(host: str, port: int, ports: tuple[int, ...], timeout: float | None) -> socket.socket:
    """A TCP connection to one of the checked addresses of ``host``."""
    failed: OSError | None = None
    for address in checked(host, port, ports):
        try:
            return socket.create_connection((address, port), timeout)
        except OSError as exc:
            failed = exc
    raise failed or OSError(f"{host} could not be reached")


class GuardedIMAP4_SSL(imaplib.IMAP4_SSL):  # noqa: N801 - imaplib's own spelling
    def _create_socket(self, timeout: float | None) -> socket.socket:
        sock = connect(self.host, self.port, IMAP_PORTS, timeout)
        return self.ssl_context.wrap_socket(sock, server_hostname=self.host)


class GuardedSMTP(smtplib.SMTP):
    """STARTTLS still checks the typed name (``smtplib`` keeps it in ``_host``)."""

    def _get_socket(self, host: str, port: int, timeout: float) -> socket.socket:
        return connect(host, port, SMTP_PORTS, timeout)


class GuardedSMTP_SSL(smtplib.SMTP_SSL):  # noqa: N801 - smtplib's own spelling
    def _get_socket(self, host: str, port: int, timeout: float) -> socket.socket:
        sock = connect(host, port, SMTP_PORTS, timeout)
        return self.context.wrap_socket(sock, server_hostname=self._host)


def dav_target(url: str) -> tuple[str, int]:
    """The host and port of a DAV address the server may call for a typed account: https
    only, on 443 or 8443; ``HostRefused`` otherwise. Its addresses are checked when the
    connection is made."""
    try:
        parts = urlsplit(url)
        port = parts.port or 443
    except ValueError as exc:
        raise HostRefused("The address is not one the server calls.") from exc
    host = parts.hostname or ""
    if parts.scheme != "https" or not host:
        raise HostRefused("The address is not one the server calls: https only.")
    if port not in DAV_PORTS:
        raise HostRefused(f"Port {port} of {host} is not one the server calls.")
    return host, port


class _DavBackend(dev_providers.GuardedBackend):
    """``dev_providers``' check at every connection (https ports 443 and 8443, public
    addresses only, the checked one connected to), its refusal as a connection error."""

    async def connect_tcp(self, host: str, port: int, *args: Any, **kwargs: Any) -> Any:
        try:
            return await super().connect_tcp(host, port, *args, **kwargs)
        except dev_providers.HostNotAllowed as exc:
            raise httpcore.ConnectError(str(exc)) from exc


class _DavTransport(httpx.AsyncHTTPTransport):
    def __init__(self) -> None:
        # No proxy from the environment: a proxy would connect where nothing was checked.
        super().__init__(trust_env=False)
        ssl_context = self._pool._ssl_context  # type: ignore[union-attr]
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=ssl_context, network_backend=_DavBackend(False)
        )


def guarded_http(timeout: float = 20) -> httpx.AsyncClient:
    """An httpx client for a typed DAV server: each connection checked, no redirect."""
    return httpx.AsyncClient(
        transport=_DavTransport(), trust_env=False, follow_redirects=False, timeout=timeout
    )


_SHARED: list[httpx.AsyncClient] = []


def shared_guarded_http() -> httpx.AsyncClient:
    """The one ``guarded_http`` client the accounts' address books go through."""
    if not _SHARED or _SHARED[0].is_closed:
        _SHARED[:] = [guarded_http()]
    return _SHARED[0]


def _pinned_session(host: str, address: str) -> Any:
    """A niquests session that resolves ``host`` to the checked ``address`` only: any
    other name is never resolved."""
    import niquests

    ip = f"[{address}]" if ":" in address else address
    return niquests.Session(resolver=f"in-memory://default/?hosts={host}:{ip}")


def guarded_dav_client(url: str, username: str, password: str, timeout: int = 15) -> Any:
    """``caldav.DAVClient`` for a typed server: no DNS service discovery, no redirect
    followed by the HTTP library, and each request (each redirect and each href the server
    answers with) checked and sent to the address that was checked."""
    import caldav

    class GuardedDAVClient(caldav.DAVClient):
        def _follows_redirects(self, method: str) -> bool:
            return False

        def _sync_request(self, url: Any, *args: Any, **kwargs: Any) -> Any:
            host, port = dav_target(str(url))
            address = checked(host, port, DAV_PORTS)[0]
            self.session = _pinned_session(host, address)
            return super()._sync_request(url, *args, **kwargs)

    dav_target(url)
    return GuardedDAVClient(
        url=url,
        username=username,
        password=password,
        timeout=timeout,
        enable_rfc6764=False,
    )


async def open_tls_stream(host: str, port: int, context: ssl.SSLContext, limit: int) -> Any:
    """``asyncio.open_connection`` to a checked address of a typed IMAP server, TLS still
    checking the typed name (the mail watch's IDLE connection)."""
    import asyncio

    addresses = await asyncio.to_thread(checked, host, port, IMAP_PORTS)
    failed: OSError | None = None
    for address in addresses:
        try:
            return await asyncio.open_connection(
                address, port, ssl=context, server_hostname=host, limit=limit
            )
        except OSError as exc:
            failed = exc
    raise failed or OSError(f"{host} could not be reached")
