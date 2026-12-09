#!/usr/bin/env python3
"""Root's side of the server's updates on a server installed by deploy/install.sh
(docs/updates.md). deploy/lineup runs it:

    self_update.py take --requests DIR --status DIR --dir /opt/lineup   (lineup-update.path)
    self_update.py latest --status DIR --dir /opt/lineup                (sudo lineup update)

take: the agent (uid 10001) asked for a release by leaving ``update`` in its requests folder.
The file is read as hostile (setup_drop.read_dropped: a regular file of the agent's uid, no
link, small) and removed; it may hold ``v<MAJOR.MINOR.PATCH>`` and nothing else. Root then
checks that version itself against the project's releases on GitHub (published, not a draft
or a pre-release), newer than the one running and of the same major version, at most three
tries a day. The agent chooses nothing else: not the repository, not a command, not a path.

The update: the release's tag fetched from the clone's own origin and checked out, then
started by that release's own ``lineup start``, which pulls the release's images (or builds
them, as the server chose: LINEUP_BUILD), and the agent must answer and say it is that
release within ``--minutes``. Otherwise the commit that ran before is checked out and
started again the same way (rolled back). Each step is written to status/update.json, which
the agent reads (root's folder, the agent's group may read it).

Standard library only: it runs on the host. Loaded whole before the checkout changes this
file, so the run that started finishes with the code it started with.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from setup_drop import (  # noqa: E402
    RELEASE_TAG,
    Refused,
    Tries,
    check_release,
    code_version,
    published,
    read_dropped,
    version_of,
    write_root_file,
)

AGENT_UID = 10001
STATUS_FILE = "update.json"
TRIES_FILE = "tries.json"
HEALTH = "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=5)"
VERSION = "import lineup_agent; print(lineup_agent.__version__)"

Run = Callable[[list[str]], subprocess.CompletedProcess]


class Updater:
    def __init__(
        self,
        folder: Path,
        status: Path,
        *,
        run: Run | None = None,
        opener=urllib.request.urlopen,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
        minutes: float = 5,
        agent_gid: int = AGENT_UID,
        lock: Path | None = None,
    ) -> None:
        self.folder, self.status = folder, status
        self.lock = lock
        self.run = run or self._run
        self.opener, self.clock, self.sleep = opener, clock, sleep
        self.minutes = minutes
        self.agent_gid = agent_gid
        self.tries = Tries(status / TRIES_FILE, clock)

    def _run(self, command: list[str]) -> subprocess.CompletedProcess:
        # Commands of this file only: git and scripts/dc, with a checked tag at most.
        return subprocess.run(  # noqa: S603
            command, cwd=self.folder, capture_output=True, text=True, check=False, timeout=3600
        )

    def ok(self, *command: str) -> bool:
        return self.run(list(command)).returncode == 0

    def say(self, state: str, version: str, previous: str, reason: str | None = None) -> None:
        status = {
            "state": state,
            "version": version,
            "from": previous,
            "reason": reason,
            "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.clock())),
        }
        write_root_file(
            self.status / STATUS_FILE, json.dumps(status) + "\n", 0o640, group=self.agent_gid
        )
        print(f"self_update: {state} {version}{' (' + reason + ')' if reason else ''}")

    def checked(self, version: str, *, by_hand: bool = False) -> str:
        """The running version, once ``version`` may be installed; Refused otherwise."""
        current = code_version(self.folder)
        if not by_hand and not self.tries.allowed():
            raise Refused("three updates tried in a day already")
        check_release(version, current, self.opener)
        return current

    def healthy(self, version: str) -> bool:
        """The agent answers, and is ``version``, within the minutes given."""
        deadline = self.clock() + self.minutes * 60
        while self.clock() < deadline:
            if self.ok("scripts/dc", "exec", "-T", "agent", "python", "-c", HEALTH):
                said = self.run(["scripts/dc", "exec", "-T", "agent", "python", "-c", VERSION])
                if said.returncode == 0 and said.stdout.strip() == version:
                    return True
            self.sleep(10)
        return False

    def start(self) -> bool:
        return self.ok("deploy/lineup", "start")

    def install(self, version: str, *, by_hand: bool = False) -> str:
        """Installs ``version`` and says how it went: done, rolled_back, failed or broken.
        Under the stack's lock, once a part the supervisor is adding is in or rolled back."""
        if self.lock is None:
            return self._install(version, by_hand=by_hand)
        fd = os.open(self.lock, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            return self._install(version, by_hand=by_hand)
        finally:
            os.close(fd)

    def _install(self, version: str, *, by_hand: bool = False) -> str:
        try:
            current = self.checked(version, by_hand=by_hand)
        except Refused as error:
            print(f"self_update: refused: {error}", file=sys.stderr)
            self.say("failed", version, code_version(self.folder), "refused")
            return "failed"
        if not by_hand:
            self.tries.add()
        tag = f"v{version}"
        before = self.run(["git", "rev-parse", "--verify", "HEAD^{commit}"]).stdout.strip()
        self.say("fetching", version, current)
        if not re.fullmatch(r"[0-9a-f]{40,64}", before) or not self.ok(
            "git", "fetch", "--quiet", "--no-tags", "origin", f"+refs/tags/{tag}:refs/tags/{tag}"
        ):
            self.say("failed", version, current, "download")
            return "failed"
        if not self.ok("git", "-c", "advice.detachedHead=false", "checkout", "--quiet", tag):
            self.ok("git", "checkout", "--quiet", "--force", before)
            self.say("failed", version, current, "download")
            return "failed"
        self.say("restarting", version, current)
        if self.start():
            self.say("checking", version, current)
            if self.healthy(version):
                self.say("done", version, current)
                return "done"
        # Back to what ran before.
        self.ok("git", "-c", "advice.detachedHead=false", "checkout", "--quiet", "--force", before)
        if self.start() and self.healthy(current):
            self.say("rolled_back", version, current, "unhealthy")
            return "rolled_back"
        self.say("broken", version, current, "unhealthy")
        return "broken"

    def take(self, requests: Path) -> str | None:
        """The agent's request, if there is one: read once, removed, installed if it may be."""
        path = requests / "update"
        if not os.path.lexists(path):
            return None
        try:
            text = read_dropped(path, AGENT_UID).strip()
            if not RELEASE_TAG.fullmatch(text):
                raise Refused("update: not v<MAJOR.MINOR.PATCH>")
        except Refused as error:
            # Nothing the agent's own code would write: logged here, never told in a chat.
            print(f"self_update: refused the agent's request: {error}", file=sys.stderr)
            return "failed"
        finally:
            path.unlink(missing_ok=True)
        return self.install(text[1:])

    def latest(self) -> str | None:
        """The newest published release of this major version, installed: by hand."""
        current = version_of(code_version(self.folder))
        if current is None:
            raise Refused("the running code names no version")
        candidates = [
            v
            for v in published(self.opener)
            if (found := version_of(v)) and found[0] == current[0] and found > current
        ]
        if not candidates:
            print("self_update: this is the newest release already")
            return None
        return self.install(max(candidates, key=version_of), by_hand=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("what", choices=["take", "latest"])
    parser.add_argument("--requests", type=Path, help="take: the agent's requests folder")
    parser.add_argument("--status", type=Path, required=True, help="root's status folder")
    parser.add_argument("--dir", type=Path, required=True, help="the clone (LINEUP_DIR)")
    parser.add_argument("--minutes", type=float, default=5, help="to answer once started")
    parser.add_argument("--lock", type=Path, help="the stack's lock, shared with the supervisor")
    args = parser.parse_args(argv)
    updater = Updater(args.dir, args.status, minutes=args.minutes, lock=args.lock)
    try:
        if args.what == "take":
            if args.requests is None:
                parser.error("take needs --requests")
            outcome = updater.take(args.requests)
        else:
            outcome = updater.latest()
    except Refused as error:
        print(f"self_update: refused: {error}", file=sys.stderr)
        return 1
    return 0 if outcome in (None, "done") else 1


if __name__ == "__main__":
    sys.exit(main())
