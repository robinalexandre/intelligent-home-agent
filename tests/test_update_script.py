"""scripts/update.sh: it pulls, rebuilds the stack, and rebuilds the coder only when what
it is made of changed; with the remote browser, it then checks Chrome answers the agent
(scripts/browser-check.sh). Docker is a stand-in script; git is real, on repositories in
tmp."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
# A stand-in for `docker compose`: logs each call, answers config like compose does, and
# runs the browser's probe in the agent's container with the exit codes browser.status
# holds, one per call (empty: Chrome answers).
COMPOSE = """#!/bin/sh
here="$(dirname "$0")"
echo "$*" >> "$here/compose.log"
case "$*" in
  "config --services") cat "$here/services" ;;
  "config --hash coder") echo "coder $(cat "$here/coder.hash")" ;;
  "exec -T agent python -c "*)
    status=$(cut -c1 "$here/browser.status")
    cut -c2- "$here/browser.status" > "$here/browser.next"
    mv "$here/browser.next" "$here/browser.status"
    exit "${status:-0}" ;;
  "exec -T agent python -") exit "$(cat "$here/home.status" 2>/dev/null || echo 0)" ;;
esac
"""
IDENTITY = ("-c", "user.name=t", "-c", "user.email=t@example.com")

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="needs git")


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *IDENTITY, *args], cwd=repo, check=True, capture_output=True)


class Stack:
    """A server's checkout of the repository, the place it pulls from, and a fake docker."""

    def __init__(self, tmp: Path) -> None:
        self.upstream = tmp / "upstream"
        self.server = tmp / "server"
        self.tools = tmp / "tools"
        self.tools.mkdir()
        (self.tools / "compose").write_text(COMPOSE)
        os.chmod(self.tools / "compose", 0o700)
        (self.tools / "services").write_text("agent\ncoder\nwaha\n")
        (self.tools / "coder.hash").write_text("h1")
        (self.tools / "browser.status").write_text("")
        (self.upstream / "scripts").mkdir(parents=True)
        for script in ("update.sh", "browser-check.sh"):
            shutil.copy(ROOT / "scripts" / script, self.upstream / "scripts" / script)
        for path in ("coder/app.py", "agents/coder.md", "src/agent.py"):
            (self.upstream / path).parent.mkdir(exist_ok=True)
            (self.upstream / path).write_text("v1")
        (self.upstream / ".gitignore").write_text(".coder-deployed\n")
        git(self.upstream, "init", "-q", "-b", "main")
        git(self.upstream, "add", ".")
        git(self.upstream, "commit", "-qm", "one")
        subprocess.run(
            ["git", "clone", "-q", str(self.upstream), str(self.server)],
            check=True,
            capture_output=True,
        )

    def publish(self, path: str, text: str) -> None:
        """A change lands upstream: the server has it only once it pulled."""
        (self.upstream / path).write_text(text)
        git(self.upstream, "commit", "-qam", path)

    def run(self, script: str = "scripts/update.sh", **env: str) -> subprocess.CompletedProcess:
        (self.tools / "compose.log").unlink(missing_ok=True)
        return subprocess.run(
            ["sh", script],
            cwd=self.server,
            env={
                **os.environ,
                "UPDATE_COMPOSE": str(self.tools / "compose"),
                "BROWSER_CHECK_SECONDS": "0",
                **env,
            },
            capture_output=True,
            text=True,
        )

    def calls(self, verb: str) -> list[str]:
        log = self.tools / "compose.log"
        calls = log.read_text().splitlines() if log.exists() else []
        return [line for line in calls if line.startswith(verb)]

    def update(self, **env: str) -> list[str]:
        self.run(**env).check_returncode()
        return self.calls("up")


@pytest.fixture
def stack(tmp_path):
    return Stack(tmp_path)


def test_the_coder_is_rebuilt_first_then_only_when_it_changed(stack):
    assert stack.update() == ["up -d --build"]  # nothing recorded yet
    stack.publish("src/agent.py", "v2")
    assert stack.update() == ["up -d --build agent waha"]
    assert (stack.server / "src" / "agent.py").read_text() == "v2"  # it pulled
    stack.publish("coder/app.py", "v2")
    assert stack.update() == ["up -d --build"]
    assert stack.update() == ["up -d --build agent waha"]
    # Its house rules are part of its image too.
    stack.publish("agents/coder.md", "v2")
    assert stack.update() == ["up -d --build"]


def test_a_change_of_its_compose_settings_or_a_forced_update_rebuilds_it(stack):
    stack.update()
    (stack.tools / "coder.hash").write_text("h2")
    assert stack.update() == ["up -d --build"]
    assert stack.update() == ["up -d --build agent waha"]
    assert stack.update(UPDATE_CODER="always") == ["up -d --build"]


def test_without_a_coder_it_is_a_plain_update(stack):
    (stack.tools / "services").write_text("agent\ncaddy\n")
    assert stack.update() == ["up -d --build"]
    assert stack.update() == ["up -d --build"]
    assert not (stack.server / ".coder-deployed").exists()


def test_it_can_rebuild_what_is_checked_out_without_pulling(stack):
    stack.update()
    stack.publish("coder/app.py", "v2")
    assert stack.update(UPDATE_PULL="no") == ["up -d --build agent waha"]
    assert (stack.server / "coder" / "app.py").read_text() == "v1"


def test_the_script_the_pull_brought_is_the_one_that_runs(stack):
    stack.update()
    stack.publish("scripts/update.sh", "#!/bin/sh\necho new > ran-new\n")
    assert stack.update() == []
    assert (stack.server / "ran-new").exists()


PROBE = "exec -T agent python -c "


def test_the_browser_is_checked_once_the_stack_is_up_when_it_is_there(stack):
    assert stack.update() == ["up -d --build"]
    assert stack.calls("exec") == []  # no browser service: nothing to ask

    (stack.tools / "services").write_text("agent\ncoder\nwaha\nbrowser\nbrowser-cdp\n")
    assert stack.update() == ["up -d --build agent waha browser browser-cdp"]
    assert len(stack.calls(PROBE)) == 1

    (stack.tools / "services").write_text("agent\nbrowser\nbrowser-cdp\n")
    assert stack.update() == ["up -d --build"]
    assert len(stack.calls(PROBE)) == 1


def test_a_browser_that_does_not_answer_fails_the_update_with_the_stacks_state(stack):
    (stack.tools / "services").write_text("agent\nbrowser\nbrowser-cdp\n")
    (stack.tools / "browser.status").write_text("1")

    result = stack.run()

    assert result.returncode == 1
    assert stack.calls("up") == ["up -d --build"]  # the stack was updated all the same
    assert "Chrome's control port does not answer the agent" in result.stderr
    assert "ps browser browser-cdp browser-proxy" in stack.calls("ps")
    assert stack.calls("logs") == [
        "logs --tail=30 browser browser-cdp browser-proxy",
        "logs --no-log-prefix --since 48h browser",  # the browser's restarts, for later
    ]


def test_the_check_waits_for_chrome_to_come_up(stack):
    (stack.tools / "browser.status").write_text("1")  # not yet, then yes

    result = stack.run("scripts/browser-check.sh", BROWSER_CHECK_SECONDS="20")

    assert result.returncode == 0, result.stderr
    assert len(stack.calls(PROBE)) == 2
    # Chrome answers: only the report's look at its restarts, nothing of a failure.
    assert stack.calls("logs") == ["logs --no-log-prefix --since 48h browser"]


def test_the_report_says_which_exit_node_the_home_sites_use_without_failing(stack):
    (stack.tools / "services").write_text("agent\nbrowser\nbrowser-cdp\nbrowser-home\n")
    (stack.tools / "home.status").write_text("1")  # the home connection's probe fails

    result = stack.run()

    assert result.returncode == 0, result.stderr
    assert stack.calls("exec -T browser-home tailscale") == [
        "exec -T browser-home tailscale --socket=/tmp/tailscaled.sock exit-node list"
    ]
    assert "exec -T agent python -" in stack.calls("exec -T agent python -")
