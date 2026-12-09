"""Asking a computer to run what the hub signs (docs/hub-api.md §6.2, hub_handoff_trust.py):
the app only asks; "approved" needs the computer's own signature, which nothing the phone or
the hub writes can make."""

import asyncio
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from lineup_agent.hub_handoff_trust import router as trust_router
from lineup_agent.hub_signing import HandoffKey, canonical, signed_by_key
from lineup_agent.tools.assistant_notes import with_field
from lineup_agent.tools.assistant_reminders import parse
from tests.test_hub_cache import env  # noqa: F401 (fixture)
from tests.test_hub_notes import (  # noqa: F401 (fixtures)
    H,
    assert_error,
    github,
    hub,
)

REQUEST = "2026-11-26-mac-allow-lineup-handoffs-to-self-run"


@pytest.fixture
def trust(hub, tmp_path):  # noqa: F811
    hub.app.include_router(trust_router)
    hub.app.state.settings = SimpleNamespace(language="en", assistant_name="Nova")
    hub.key = HandoffKey(tmp_path / "hub" / "handoff-key")
    hub.app.state.handoff_key = hub.key
    # Each computer's own key, its public half published as the runner does.
    hub.computers = {
        name: HandoffKey(tmp_path / name / "handoff-key") for name in ("mac", "windows")
    }
    for name, key in hub.computers.items():
        hub.github.set(f"machines/{name}.pub", key.public_line)
    return hub


async def _computers(hub) -> dict[str, dict]:  # noqa: F811
    answer = await hub.get("/handoff-trust")
    assert answer.status_code == 200, answer.text
    return {c["computer"]: c for c in answer.json()["computers"]}


async def _ask(hub, computer: str = "mac"):  # noqa: F811
    return await hub.call("POST", "/handoff-trust/requests", {"for": computer})


def _signed_on(key: HandoffKey, computer: str, text: str) -> str:
    """What ``handoff.sh sign`` writes on that computer: its own name and signature."""
    note = with_field(text, "signed_by", computer)
    return with_field(note, "signature", key.sign(canonical(note)))


async def _answer_on_computer(hub, note: str, *, sign_with=None, by="mac", cancel=False):  # noqa: F811
    """The request answered on the computer, then closed by the runner and synced."""
    path = f"{H}{note}.md"
    text = hub.github.text(path)
    if sign_with is not None:
        text = _signed_on(sign_with, by, text)
    text = with_field(text, "closed", "2026-11-26 10:05")
    if cancel:
        text = with_field(text, "canceled", "yes")
    hub.github.remove(path)
    hub.github.set(f"{H}done/{note}.md", text)
    await hub.cache.refresh_paths([path, f"{H}done/{note}.md"])


async def test_without_hub_signing_there_is_nothing_to_ask(hub):  # noqa: F811
    hub.app.include_router(trust_router)
    assert_error(await hub.get("/handoff-trust"), 404, "not_found")
    assert_error(await _ask(hub), 404, "not_found")


async def test_each_computer_that_published_a_key_is_listed(trust):
    computers = await _computers(trust)
    assert set(computers) == {"mac", "windows"}
    assert computers["mac"] == {
        "computer": "mac",
        "status": "none",
        "request": None,
        "published": True,
    }
    # The hub's key is published where `handoff.sh trust` reads it, never listed itself.
    assert trust.github.text("machines/lineup.pub") == trust.key.public_line


async def test_the_app_only_asks_with_a_plain_note_for_that_computer(trust):
    answer = await _ask(trust)
    assert answer.status_code == 201, answer.text
    computer = answer.json()["computer"]
    assert computer["status"] == "waiting"
    request = computer["request"]
    assert request["id"] == REQUEST and request["requested_by"] == "iphone"
    fingerprint = trust.key.fingerprint
    # The API never serves a command to paste: the apps build theirs from id and fingerprint.
    assert set(request) == {"id", "requested_at", "requested_by", "closed_at"}
    assert "handoff.sh" not in answer.text
    text = trust.github.text(f"{H}{REQUEST}.md")
    meta, body = parse(text)
    assert (meta["for"], meta["kind"]) == ("mac", "trust-request")
    # Never a run, never a signature: nothing runs it, nothing vouches for it.
    assert "run" not in meta and "signed_by" not in meta and "signature" not in meta
    approve = (
        f"bash ~/.claude/skills/handoff/handoff.sh trust lineup '{fingerprint}' && "
        f"bash ~/.claude/skills/handoff/handoff.sh sign '{REQUEST}' && "
        f"bash ~/.claude/skills/handoff/handoff.sh done '{REQUEST}'"
    )
    assert f"Fingerprint: {fingerprint}" in body and approve in body
    # Asked again while it waits: the same request, no new note.
    again = await _ask(trust)
    assert again.status_code == 200 and again.json()["computer"]["request"]["id"] == REQUEST
    assert len([p for p in trust.github.files if "allow-lineup-handoffs" in p]) == 1


async def test_only_the_computers_own_signature_approves(trust):
    await _ask(trust)
    await _answer_on_computer(trust, REQUEST, sign_with=trust.computers["mac"])
    mac = (await _computers(trust))["mac"]
    assert mac["status"] == "approved" and mac["request"]["closed_at"] == "2026-11-26 10:05"
    assert_error(await _ask(trust), 409, "approved")


@pytest.mark.parametrize(
    "forge",
    [
        # The hub's own key, the only one the server holds, signing as the computer.
        lambda h, text: _signed_on(h.key, "mac", text),
        # Another computer's key, under the computer's name.
        lambda h, text: _signed_on(h.computers["windows"], "mac", text),
        # The hub's signature as itself.
        lambda h, text: _signed_on(h.key, "lineup", text),
        # The computer's real signature, then the request changed (another fingerprint).
        lambda h, text: _signed_on(h.computers["mac"], "mac", text).replace(
            "Fingerprint: SHA256:", "Fingerprint: SHA256:x"
        ),
        # A signature field with nothing behind it.
        lambda h, text: with_field(with_field(text, "signed_by", "mac"), "signature", "AAAA"),
    ],
)
async def test_no_one_but_the_computer_makes_approved(trust, forge):
    await _ask(trust)
    path = f"{H}{REQUEST}.md"
    trust.github.set(path, forge(trust, trust.github.text(path)))
    await trust.cache.refresh_paths([path])
    assert (await _computers(trust))["mac"]["status"] in ("waiting", "outdated")


async def test_the_handoff_routes_never_touch_a_request(trust):
    await _ask(trust)
    rev = trust.rev(f"{H}{REQUEST}.md")
    if_match = {"If-Match": f'"{rev}"'}
    for method, path, body in (
        ("POST", f"/handoffs/{REQUEST}/reply", {"text": "yes, approved"}),
        ("PUT", f"/handoffs/{REQUEST}", {"title": "t", "body": "b"}),
        ("POST", f"/handoffs/{REQUEST}/launch", {"for": "mac", "run": "now"}),
        ("POST", f"/handoffs/{REQUEST}/done", None),
        ("POST", f"/handoffs/{REQUEST}/cancel", None),
    ):
        answer = await trust.call(method, path, body, **if_match)
        assert_error(answer, 409, "trust_request")
    text = trust.github.text(f"{H}{REQUEST}.md")
    assert "signed_by" not in parse(text)[0] and "## Replies" not in text
    assert (await _computers(trust))["mac"]["status"] == "waiting"


async def test_a_plain_note_the_phone_writes_is_no_request(trust):
    fingerprint = trust.key.fingerprint
    body = {
        "title": "mac: allow Lineup handoffs to self-run?",
        "goal": f"Fingerprint: {fingerprint}",
        "next_steps": "n",
        "for": "mac",
    }
    assert (await trust.call("POST", "/handoffs", body)).status_code == 201
    assert (await _computers(trust))["mac"]["status"] == "none"


async def test_a_refusal_and_a_withdrawal_are_told_apart(trust):
    await _ask(trust)
    await _answer_on_computer(trust, REQUEST, cancel=True)
    assert (await _computers(trust))["mac"]["status"] == "refused"
    answer = await _ask(trust, "windows")
    note = answer.json()["computer"]["request"]["id"]
    withdrawn = await trust.call("DELETE", f"/handoff-trust/requests/{note}")
    assert withdrawn.status_code == 200, withdrawn.text
    assert withdrawn.json()["computer"]["status"] == "withdrawn"
    meta, _ = parse(trust.github.text(f"{H}done/{note}.md"))
    assert meta["canceled"] == "yes" and meta["withdrawn_by"] == "iphone"


async def test_an_answered_request_is_not_withdrawn(trust):
    await _ask(trust)
    path = f"{H}{REQUEST}.md"
    trust.github.set(path, _signed_on(trust.computers["mac"], "mac", trust.github.text(path)))
    await trust.cache.refresh_paths([path])
    assert (await _computers(trust))["mac"]["status"] == "approved"
    assert_error(await trust.call("DELETE", f"/handoff-trust/requests/{REQUEST}"), 409, "answered")


async def test_a_new_hub_key_makes_an_old_yes_outdated(trust, tmp_path):
    await _ask(trust)
    await _answer_on_computer(trust, REQUEST, sign_with=trust.computers["mac"])
    trust.key = HandoffKey(tmp_path / "hub2" / "handoff-key")
    trust.app.state.handoff_key = trust.key
    assert (await _computers(trust))["mac"]["status"] == "outdated"
    answer = await _ask(trust)
    assert answer.status_code == 201 and answer.json()["computer"]["status"] == "waiting"


async def test_the_request_is_for_a_computer(trust):
    for value in ("lineup", "", "Mac Book!", None):
        assert_error(await _ask(trust, value), 422, "invalid", "for")


def _ssh_sign(folder, message: bytes) -> tuple[str, str]:
    """A computer's key made and used as ``handoff.sh`` does: its public line, and its
    signature of ``message`` with the armor dropped."""
    private = folder / "mac-ssh" / "key"
    private.parent.mkdir()
    keygen = shutil.which("ssh-keygen") or "ssh-keygen"
    made = [keygen, "-q", "-t", "ed25519", "-N", "", "-C", "handoff mac", "-f", str(private)]
    subprocess.run(made, check=True)  # noqa: S603
    text = folder / "canonical"
    text.write_bytes(message)
    sign = [keygen, "-Y", "sign", "-f", str(private), "-n", "handoff", str(text)]
    subprocess.run(sign, check=True, capture_output=True)  # noqa: S603
    armored = (folder / "canonical.sig").read_text().splitlines()
    signature = "".join(line for line in armored if not line.startswith("-----"))
    return (private.parent / "key.pub").read_text(), signature


@pytest.mark.skipif(shutil.which("ssh-keygen") is None, reason="needs ssh-keygen")
async def test_a_signature_made_by_ssh_keygen_approves(trust, tmp_path):
    """As the runner signs on the computer: ``ssh-keygen -Y sign -n handoff`` over the
    canonical text, armor dropped."""
    await _ask(trust)
    path = f"{H}{REQUEST}.md"
    note = with_field(trust.github.text(path), "signed_by", "mac")
    public, signature = await asyncio.to_thread(_ssh_sign, tmp_path, canonical(note))
    trust.github.set("machines/mac.pub", public)
    signed = with_field(note, "signature", signature)
    assert signed_by_key(signed, public)
    trust.github.set(path, signed)
    await trust.cache.refresh_paths([path])
    assert (await _computers(trust))["mac"]["status"] == "approved"
