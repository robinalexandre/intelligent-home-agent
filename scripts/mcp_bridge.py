"""An MCP server that runs on your own computer, served to the agent over your tailnet.

Some services only let your own computer through (a shop whose bot protection blocks
servers, docs/groceries.md), and some MCP servers only speak over stdio. This bridge runs
such a server and serves it as MCP over HTTP (JSON answers, no session), on one address
only (your computer's tailnet address) and to a bearer token only, for the agent's tools.

    python3 scripts/mcp_bridge.py --host 100.64.0.2 --port 8931 --name grocery \
        -- npx -y mcp-leclerc-drive@0.3.0

The token is read from MCP_BRIDGE_TOKEN or the file
~/.config/intelligent-home-agent/<name>-token (24 characters or more). On a Mac,
scripts/mcp_bridge_mac.sh writes that file and keeps the bridge running.
Standard library only: it runs with the computer's own python3, no install.
"""

from __future__ import annotations

import argparse
import hmac
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

CONFIG_DIR = Path.home() / ".config" / "intelligent-home-agent"
# A first call may open a browser on the computer and wait for the user's login there.
ANSWER_SECONDS = 120
MAX_BODY = 1_000_000


class Server:
    """The stdio MCP server, started on the first call and again after it dies. One call
    at a time: its answers come back on one pipe."""

    def __init__(self, command: list[str]) -> None:
        self.command = command
        self.process: subprocess.Popen[str] | None = None
        self.lock = threading.Lock()
        self.initialized: dict[str, Any] | None = None

    def _running(self) -> subprocess.Popen[str]:
        if self.process is None or self.process.poll() is not None:
            self.process = subprocess.Popen(  # noqa: S603 - the command the user gave
                self.command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=sys.stderr,
                text=True,
                bufsize=1,
            )
            self.initialized = None
        return self.process

    def _send(self, process: subprocess.Popen[str], message: dict[str, Any]) -> None:
        assert process.stdin is not None
        process.stdin.write(json.dumps(message) + "\n")
        process.stdin.flush()

    def _answer(self, process: subprocess.Popen[str], request_id: Any) -> dict[str, Any]:
        assert process.stdout is not None
        result: dict[str, Any] = {}

        def read() -> None:
            for line in process.stdout:  # type: ignore[union-attr]
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if isinstance(message, dict) and message.get("id") == request_id:
                    result["message"] = message
                    return

        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        reader.join(ANSWER_SECONDS)
        if "message" not in result:
            process.kill()
            raise TimeoutError("The MCP server gave no answer in time.")
        return result["message"]

    def handle(self, message: dict[str, Any]) -> dict[str, Any] | None:
        """The answer to a request, None for a notification."""
        with self.lock:
            process = self._running()
            method = message.get("method")
            if "id" not in message:
                # The client's own "initialized": the server got it once already.
                if method != "notifications/initialized" or self.initialized is None:
                    self._send(process, message)
                return None
            if method == "initialize" and self.initialized is not None:
                # The agent opens a session again (a restart): the running server keeps its.
                return {"jsonrpc": "2.0", "id": message["id"], "result": self.initialized}
            self._send(process, message)
            answer = self._answer(process, message["id"])
            if method == "initialize" and "result" in answer:
                self.initialized = answer["result"]
                self._send(process, {"jsonrpc": "2.0", "method": "notifications/initialized"})
            return answer


def make_handler(server: Server, token: str) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def _reply(self, status: int, body: dict[str, Any] | None = None) -> None:
            data = json.dumps(body).encode() if body is not None else b""
            self.send_response(status)
            if body is not None:
                self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self) -> None:  # noqa: N802 - http.server's name
            given = self.headers.get("Authorization", "")
            if not hmac.compare_digest(given.encode(), f"Bearer {token}".encode()):
                self._reply(401, {"error": "unauthorized"})
                return
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > MAX_BODY:
                self._reply(400, {"error": "bad request"})
                return
            try:
                message = json.loads(self.rfile.read(length))
            except ValueError:
                self._reply(400, {"error": "bad request"})
                return
            if not isinstance(message, dict):
                self._reply(400, {"error": "one message at a time"})
                return
            try:
                answer = server.handle(message)
            except (OSError, TimeoutError) as exc:
                self._reply(502, {"error": str(exc)})
                return
            if answer is None:
                self._reply(202)
            else:
                self._reply(200, answer)

        def do_GET(self) -> None:  # noqa: N802 - no event stream here
            self._reply(405, {"error": "POST only"})

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            sys.stderr.write(f"mcp-bridge: {format % args}\n")

    return Handler


def token_file(name: str) -> Path:
    return CONFIG_DIR / f"{name}-token"


def read_token(name: str) -> str:
    token = os.environ.get("MCP_BRIDGE_TOKEN", "").strip()
    path = token_file(name)
    if not token and path.exists():
        token = path.read_text().strip()
    if len(token) < 24:
        raise SystemExit(f"No token: set MCP_BRIDGE_TOKEN or write one (24+ characters) to {path}.")
    return token


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", required=True, help="The computer's tailnet address.")
    parser.add_argument("--port", type=int, default=8931)
    parser.add_argument("--name", default="mcp", help="Names the token file.")
    parser.add_argument("command", nargs="+", help="The stdio MCP server, after --.")
    args = parser.parse_args(argv)
    if args.host in ("0.0.0.0", "::"):  # noqa: S104 - refused, not bound
        raise SystemExit("Give one address (the tailnet's), not every interface.")
    server = Server(args.command)
    try:
        handler = make_handler(server, read_token(args.name))
        httpd = ThreadingHTTPServer((args.host, args.port), handler)
    except OSError as exc:
        # The tailnet stopped or is not up yet: launchd starts the bridge again later.
        raise SystemExit(f"mcp-bridge: can't listen on {args.host}:{args.port} ({exc}).") from None
    sys.stderr.write(f"mcp-bridge: serving on http://{args.host}:{args.port}/mcp\n")
    httpd.serve_forever()


if __name__ == "__main__":
    main()
