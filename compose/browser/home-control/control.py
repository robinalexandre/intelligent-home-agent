"""The control server beside browser-home (compose/browser-home.yml, docs/browser.md).

Two calls, nothing else, from the agent's address only and with a shared key:
  GET  /nodes      the exit nodes of the tailnet, each with its address, name, system, whether
                   it is online and selected, and its type: "kernel" for a Linux node that
                   forwards packets, "userspace" for the others (an Apple TV, a Mac, a phone),
                   which open the connections again and can trip a bot check.
  POST /exit-node  {"node": "<address or name>"}: the node must be in that list; it becomes
                   the exit of the home connection, now and at every restart.
It never runs anything it was sent: the name is looked up in Tailscale's own list first and
the command gets that list's address.
"""

import hmac
import json
import os
import subprocess
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SOCKET = os.environ.get("TS_SOCKET", "/var/run/tailscale/tailscaled.sock")
KEY = os.environ.get("CONTROL_KEY", "")
ALLOW = {a.strip() for a in os.environ.get("CONTROL_ALLOW", "").split(",") if a.strip()}
LISTEN = os.environ.get("CONTROL_LISTEN", "")
PORT = int(os.environ.get("CONTROL_PORT", "1056"))
CHOSEN = os.environ.get("EXIT_NODE_FILE", "/var/lib/tailscale/exit-node")
MAX_BODY = 1024


def tailscale(*args):
    done = subprocess.run(
        ["tailscale", f"--socket={SOCKET}", *args],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    if done.returncode != 0:
        raise RuntimeError(done.stderr.strip()[:200] or "tailscale failed")
    return done.stdout


def nodes():
    status = json.loads(tailscale("status", "--json"))
    out = []
    for peer in (status.get("Peer") or {}).values():
        if not peer.get("ExitNodeOption"):
            continue
        addresses = peer.get("TailscaleIPs") or []
        address = next((a for a in addresses if ":" not in a), addresses[0] if addresses else "")
        system = peer.get("OS") or ""
        out.append(
            {
                "id": address,
                "name": peer.get("HostName") or "",
                "dns": (peer.get("DNSName") or "").rstrip("."),
                "os": system,
                "online": bool(peer.get("Online")),
                "selected": bool(peer.get("ExitNode")),
                "type": "kernel" if system.lower() == "linux" else "userspace",
            }
        )
    return sorted(out, key=lambda n: n["name"].lower())


def select(wanted):
    wanted = wanted.strip().lower().strip(".")
    for node in nodes():
        if wanted in (node["id"].lower(), node["name"].lower(), node["dns"].lower()):
            tailscale("set", f"--exit-node={node['id']}", "--exit-node-allow-lan-access")
            with open(CHOSEN, "w") as handle:
                handle.write(node["id"] + "\n")
            return node
    return None


class Handler(BaseHTTPRequestHandler):
    server_version = "home-control"

    def log_message(self, *_args):
        pass

    def reply(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        if ALLOW and self.client_address[0] not in ALLOW:
            self.reply(403, {"error": "not your address"})
            return False
        given = self.headers.get("X-Control-Key", "")
        if not KEY or not hmac.compare_digest(given.encode(), KEY.encode()):
            self.reply(401, {"error": "wrong key"})
            return False
        return True

    def do_GET(self):
        if not self.allowed():
            return
        if self.path != "/nodes":
            return self.reply(404, {"error": "not found"})
        try:
            self.reply(200, {"nodes": nodes()})
        except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as exc:
            self.reply(502, {"error": str(exc)[:200]})

    def do_POST(self):
        if not self.allowed():
            return
        if self.path != "/exit-node":
            return self.reply(404, {"error": "not found"})
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > MAX_BODY:
            return self.reply(400, {"error": "bad body"})
        try:
            wanted = json.loads(self.rfile.read(length)).get("node")
        except (ValueError, AttributeError):
            return self.reply(400, {"error": "bad body"})
        if not isinstance(wanted, str) or not wanted.strip():
            return self.reply(400, {"error": "node is required"})
        try:
            node = select(wanted)
        except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as exc:
            return self.reply(502, {"error": str(exc)[:200]})
        if node is None:
            return self.reply(404, {"error": "not an exit node of the tailnet"})
        self.reply(200, {"node": node})


def main():
    if not KEY or not LISTEN:
        print("home-control: BROWSER_HOME_CONTROL_KEY is not set; staying off.", flush=True)
        while True:
            time.sleep(3600)
    ThreadingHTTPServer((LISTEN, PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
