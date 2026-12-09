"""The wake service of a computer the agent wakes at home (docs/wake.md).

The system starts it for each connection on the wake port (launchd on macOS, a systemd
socket on Linux), the connection on stdin and stdout. It sends a fresh nonce, ``challenge
<64 hex>``; one line comes back, ``<proof> <minutes>``, the proof being HMAC-SHA256 of the
nonce then the minutes (in decimal), keyed by the token. A good one keeps the computer awake
that long and runs the command the setup was given (the notes' sync, which starts the
handoff runs due here). The token never crosses the network, and an answer recorded once
is worth nothing against the next nonce.

Python's standard library only, 3.9 or later. scripts/wake_service_setup.sh copies it to
~/.config/intelligent-home-agent.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import select
import shutil
import subprocess
import sys
import time
from pathlib import Path

CONFIG = Path.home() / ".config" / "intelligent-home-agent"
TOKEN_FILE = CONFIG / "wake-token"
THEN_FILE = CONFIG / "wake-then"
LOG = Path(os.environ.get("WAKE_LOG") or CONFIG / "wake.log")
READ_SECONDS = 5.0
MAX_MINUTES = 240
_ANSWER = re.compile(r"([0-9a-f]{64}) ([0-9]{1,6})")


def note(text: str) -> None:
    try:
        with LOG.open("a") as log:
            log.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")
    except OSError:
        pass


def proof(token: str, nonce: str, minutes: int) -> str:
    message = f"{nonce}{minutes}".encode()
    return hmac.new(token.encode(), message, hashlib.sha256).hexdigest()


def read_line(stream, seconds: float) -> str:
    """One line from the connection, or what came before the time ran out."""
    deadline = time.monotonic() + seconds
    data = b""
    fd = stream.fileno()
    while b"\n" not in data and len(data) < 512:
        left = deadline - time.monotonic()
        if left <= 0 or not select.select([fd], [], [], left)[0]:
            break
        chunk = os.read(fd, 512)
        if not chunk:
            break
        data += chunk
    return data.split(b"\n", 1)[0].decode(errors="replace").strip()


def keep_awake(minutes: int) -> None:
    """Taken before answering: a Mac woken by the network may be in a dark wake that ends a
    few seconds in."""
    seconds = str(minutes * 60)
    if caffeinate := shutil.which("caffeinate"):
        command = [caffeinate, "-ims", "-t", seconds]
    elif inhibit := shutil.which("systemd-inhibit"):
        command = [inhibit, "--what=sleep:idle", "--why=woken by the agent", "sleep", seconds]
    else:
        return
    subprocess.Popen(  # noqa: S603 - fixed programs, found on the PATH
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def run_then() -> None:
    try:
        command = THEN_FILE.read_text().strip()
    except OSError:
        return
    if not command:
        return
    with LOG.open("a") as log:
        subprocess.Popen(  # noqa: S603 - the user's own command, set at setup
            [shutil.which("bash") or "/bin/bash", "-c", command],
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            start_new_session=True,
        )


def main() -> int:
    out = sys.stdout
    try:
        token = TOKEN_FILE.read_text().strip()
    except OSError:
        token = ""
    nonce = secrets.token_hex(32)
    out.write(f"challenge {nonce}\n")
    out.flush()
    answer = _ANSWER.fullmatch(read_line(sys.stdin, READ_SECONDS))
    good = bool(token) and answer is not None
    if good:
        expected = proof(token, nonce, int(answer.group(2)))
        good = hmac.compare_digest(expected, answer.group(1))
    if not good:
        out.write("denied\n")
        out.flush()
        note("refused a wake (wrong proof)")
        return 0
    minutes = max(1, min(MAX_MINUTES, int(answer.group(2))))
    keep_awake(minutes)
    out.write(f"awake {minutes}\n")
    out.flush()
    note(f"awake for {minutes} min")
    run_then()
    return 0


if __name__ == "__main__":
    sys.exit(main())
