"""A local port that reaches a device on the home network through an HTTP CONNECT proxy
(a VPN sidecar's): for the protocols that can't go through an HTTP proxy themselves (the
Android TV remote, ADB, a camera's RTSP stream)."""

from __future__ import annotations

import asyncio
import contextlib
from urllib.parse import urlparse


class Tunnel:
    """A port on 127.0.0.1 whose connections reach host:port through an HTTP CONNECT proxy."""

    def __init__(self, proxy: str, host: str, port: int, timeout: float) -> None:
        url = urlparse(proxy)
        self._proxy = (url.hostname or "", url.port or 80)
        self._target = f"{host}:{port}"
        self._timeout = timeout
        self._server: asyncio.Server | None = None

    async def __aenter__(self) -> int:
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        return self._server.sockets[0].getsockname()[1]

    async def __aexit__(self, *_: object) -> None:
        if self._server:
            self._server.close()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._server.wait_closed(), 2)

    async def _handle(self, client_r: asyncio.StreamReader, client_w: asyncio.StreamWriter) -> None:
        try:
            up_r, up_w = await asyncio.wait_for(
                asyncio.open_connection(*self._proxy), self._timeout
            )
            up_w.write(f"CONNECT {self._target} HTTP/1.1\r\nHost: {self._target}\r\n\r\n".encode())
            await up_w.drain()
            status = await asyncio.wait_for(up_r.readline(), self._timeout)
            while (await asyncio.wait_for(up_r.readline(), self._timeout)).strip():
                pass
        except (OSError, TimeoutError):
            client_w.close()
            return
        if b" 200 " not in status:
            up_w.close()
            client_w.close()
            return
        await asyncio.gather(_pipe(client_r, up_w), _pipe(up_r, client_w))


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except OSError:
        pass
    finally:
        writer.close()
