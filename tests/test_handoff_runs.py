"""Handoffs that run by themselves, from the chat: create_handoff with run_now and
change_handoff_scope (HUB_SIGNING, docs/hub.md "Handoffs that run by themselves")."""

import base64
import json
import shutil
import subprocess

import httpx
import pytest
import respx
from conftest import NOW, pin_clock

from lineup_agent import main
from lineup_agent.conversations import Conversation
from lineup_agent.hub_notes import finished_review
from lineup_agent.hub_signing import (
    NAMESPACE,
    SIGNER,
    AmbiguousNote,
    HandoffKey,
    canonical,
    field,
    note_signer,
    signed_note,
)
from lineup_agent.tools import (
    NotesRepo,
    ToolContext,
    ToolError,
    ToolRegistry,
    assistant_notes,
    build_assistant_note_tools,
    build_handoff_run_tools,
    handoff_runs,
)
from lineup_agent.tools.assistant_notes import with_field
from lineup_agent.tools.assistant_reminders import parse
from lineup_agent.tools.github import API_URL

CONTENTS = f"{API_URL}/repos/me/config/contents"
TODAY = NOW.strftime("%Y-%m-%d")


@pytest.fixture(autouse=True)
def _one_day(monkeypatch):
    pin_clock(monkeypatch, assistant_notes, handoff_runs)


MACHINES = [
    {"type": "file", "path": "machines/mac.json", "sha": "a"},
    {"type": "file", "path": "machines/windows.json", "sha": "b"},
    {"type": "file", "path": "machines/lineup.pub", "sha": "c"},
]
MAC_HANDOFF = {
    "title": "Add the mail settings",
    "repo": "me/shop",
    "goal": "The shop sends from its own address.",
    "next_steps": "- Add the settings\n- Open the pull request",
    "machine": "Mac",
    "run_now": True,
    "scope": "push",
}


def written(route, n=0):
    body = json.loads(route.calls[n].request.content)
    return body["message"], base64.b64decode(body["content"]).decode()


def served(text):
    content = base64.b64encode(text.encode()).decode()
    return httpx.Response(200, json={"sha": "abc", "content": content})


def registry_for(http, key, language="en", reachable=None) -> ToolRegistry:
    repo = NotesRepo(http, "ghp_test", "me/config", author="nova")
    sign = note_signer(lambda: key, repo, "handoffs", reachable) if key else None
    tools = build_assistant_note_tools(repo, "UTC", language, sign=sign)
    tools += build_handoff_run_tools(
        repo, (lambda: key) if key else None, "UTC", language, reachable=reachable
    )
    return ToolRegistry(tools)


def ssh_keygen_verifies(key, text, tmp_path):
    """Whether ssh-keygen accepts the note's signature, as the runner checks it."""
    signature = field(text, "signature")
    armored = tmp_path / "note.sig"
    folded = "\n".join(signature[i : i + 70] for i in range(0, len(signature), 70))
    armored.write_text(f"-----BEGIN SSH SIGNATURE-----\n{folded}\n-----END SSH SIGNATURE-----\n")
    trusted = tmp_path / "trusted"
    kind, blob = key.public_line.split()[:2]
    trusted.write_text(f'{SIGNER} namespaces="{NAMESPACE}" {kind} {blob}\n')
    verify = [
        "ssh-keygen", "-Y", "verify", "-f", str(trusted), "-I", SIGNER, "-n", NAMESPACE,
        "-s", str(armored),
    ]  # fmt: skip
    return subprocess.run(verify, input=canonical(text), capture_output=True).returncode == 0


# --- create_handoff with run_now ---------------------------------------------------------


@respx.mock
async def test_a_review_run_now_is_marked_so_its_note_closes_by_itself(ctx, tmp_path):
    key = HandoffKey(tmp_path / "handoff-key")
    respx.get(f"{CONTENTS}/machines").mock(return_value=httpx.Response(200, json=MACHINES))
    respx.get(f"{CONTENTS}/machines/lineup.pub").mock(return_value=served(key.public_line))
    route = respx.put(f"{CONTENTS}/handoffs/{TODAY}-add-the-mail-settings.md").mock(
        return_value=httpx.Response(201, json={})
    )
    review = {**MAC_HANDOFF, "scope": "read", "review": True}
    async with httpx.AsyncClient() as http:
        await registry_for(http, key).run("create_handoff", review, ctx)
    _, text = written(route)
    meta, _ = parse(text)
    assert (meta["review"], meta["scope"]) == ("yes", "read") and key.signs(text)
    assert finished_review({**meta, "status": "done"})


@respx.mock
async def test_a_handoff_run_now_is_signed_for_its_machine_as_the_hub_signs(ctx, tmp_path):
    key = HandoffKey(tmp_path / "handoff-key")
    respx.get(f"{CONTENTS}/machines").mock(return_value=httpx.Response(200, json=MACHINES))
    respx.get(f"{CONTENTS}/machines/lineup.pub").mock(return_value=httpx.Response(404))
    published = respx.put(f"{CONTENTS}/machines/lineup.pub").mock(
        return_value=httpx.Response(201, json={})
    )
    route = respx.put(f"{CONTENTS}/handoffs/{TODAY}-add-the-mail-settings.md").mock(
        return_value=httpx.Response(201, json={})
    )
    async with httpx.AsyncClient() as http:
        result = await registry_for(http, key).run("create_handoff", MAC_HANDOFF, ctx)

    assert result == {"created": f"handoffs/{TODAY}-add-the-mail-settings.md", "runs_on": "mac"}
    assert written(published)[1] == key.public_line
    _, text = written(route)
    meta, _ = parse(text)
    assert (meta["from"], meta["for"], meta["scope"], meta["run"], meta["signed_by"]) == (
        "nova",
        "mac",
        "push",
        "now",
        "lineup",
    )
    assert key.signs(text)
    assert (
        canonical(text)
        .decode()
        .startswith("for: mac\nfrom: nova\nrun: now\nscope: push\nrepo: me/shop\nbranch: none\n")
    )
    assert not key.signs(text.replace("Open the pull request", "Delete the repository"))
    assert not key.signs(text.replace("for: mac", "for: windows"))
    assert not HandoffKey(tmp_path / "other").signs(text)
    if shutil.which("ssh-keygen"):
        assert ssh_keygen_verifies(key, text, tmp_path)


@respx.mock
async def test_a_handoff_for_a_machine_without_run_now_is_not_signed(ctx, tmp_path):
    respx.get(f"{CONTENTS}/machines").mock(return_value=httpx.Response(200, json=MACHINES))
    route = respx.put(url__startswith=f"{CONTENTS}/handoffs/").mock(
        return_value=httpx.Response(201, json={})
    )
    args = {**MAC_HANDOFF, "run_now": False, "scope": None}
    async with httpx.AsyncClient() as http:
        result = await registry_for(http, HandoffKey(tmp_path / "k")).run(
            "create_handoff", args, ctx
        )

    assert "runs_on" not in result
    _, text = written(route)
    assert "\nfor: mac\n" in text
    assert "run:" not in text and "signed_by:" not in text and "scope:" not in text


@respx.mock
async def test_run_now_needs_a_computer_of_the_machines_folder_and_a_key(ctx, tmp_path):
    respx.get(f"{CONTENTS}/machines").mock(return_value=httpx.Response(200, json=MACHINES))
    put = respx.put(url__startswith=CONTENTS)
    async with httpx.AsyncClient() as http:
        registry = registry_for(http, HandoffKey(tmp_path / "k"))
        with pytest.raises(ToolError, match=r"not a computer .* \(mac, windows\)"):
            await registry.run("create_handoff", {**MAC_HANDOFF, "machine": "lineup"}, ctx)
        with pytest.raises(ToolError, match="run_now needs machine"):
            await registry.run("create_handoff", {**MAC_HANDOFF, "machine": ""}, ctx)
        with pytest.raises(ToolError, match="scope is one of read, edit, push"):
            await registry.run("create_handoff", {**MAC_HANDOFF, "scope": "admin"}, ctx)
        unsigned = registry_for(http, None)
        with pytest.raises(ToolError, match="signs no handoff"):
            await unsigned.run("create_handoff", MAC_HANDOFF, ctx)
    assert not put.called


@respx.mock
async def test_run_now_works_only_in_one_of_the_users_repos(ctx, tmp_path):
    key = HandoffKey(tmp_path / "k")
    respx.get(f"{CONTENTS}/machines").mock(return_value=httpx.Response(200, json=MACHINES))
    respx.get(f"{CONTENTS}/machines/lineup.pub").mock(return_value=served(key.public_line))
    route = respx.put(url__startswith=f"{CONTENTS}/handoffs/").mock(
        return_value=httpx.Response(201, json={})
    )

    async def reachable():
        return [{"repo": "Me/Shop"}]

    async with httpx.AsyncClient() as http:
        registry = registry_for(http, key, reachable=reachable)
        for repo in ("evil/repo", "https://evil.example.com/x.git", "git@evil.example.com:x"):
            with pytest.raises(ToolError, match="repo|GitHub"):
                await registry.run("create_handoff", {**MAC_HANDOFF, "repo": repo}, ctx)
        with pytest.raises(ToolError, match="branch"):
            await registry.run("create_handoff", {**MAC_HANDOFF, "branch": "--upload-pack=x"}, ctx)
        assert not route.called
        await registry.run("create_handoff", MAC_HANDOFF, ctx)
    _, text = written(route)
    assert "\nrepo: Me/Shop\n" in text and key.signs(text)


@pytest.mark.parametrize(
    "head",
    [
        "for: mac\nfor: windows",
        "scope : ops\nscope: read",
        "---x\nrun: now",
        " ---\nrepo: evil/x",
        "title: t\t",
        "repo: me/a\x0b",
    ],
)
def test_the_hub_never_signs_a_note_read_two_ways(tmp_path, head):
    key = HandoffKey(tmp_path / "k")
    note = f"---\n{head}\nfrom: iphone\n---\n\n## Goal\n\ng\n"
    with pytest.raises(AmbiguousNote, match="won't sign"):
        signed_note(key, note)
    unclosed = "---\ntitle: t\nfor: mac\n\n## Goal\n\ng\n"
    with pytest.raises(AmbiguousNote, match="never ends"):
        signed_note(key, unclosed)
    plain = "---\ntitle: t\r\nfor: mac\r\nscope: read\r\n---\r\n\r\ng\r\n"
    assert key.signs(signed_note(key, plain))


def test_without_a_key_there_is_no_run_now_nor_change_handoff_scope():
    unsigned = registry_for(None, None)
    assert "change_handoff_scope" not in unsigned.names()
    create = unsigned.get("create_handoff")
    assert "run_now" not in create.input_schema["properties"]
    assert "run_now" not in create.description


async def test_run_now_is_refused_after_a_read_or_in_a_task_never_parked(tmp_path):
    registry = registry_for(None, HandoffKey(tmp_path / "k"))
    after_email = ToolContext(Conversation(id="t"), tainted=True)
    after_page = ToolContext(Conversation(id="t"))
    after_page.read_page("example.com")
    for other in (
        after_email,
        after_page,
        ToolContext(Conversation(id="t"), scheduled=True),
        ToolContext(Conversation(id="t"), quoted="other"),
    ):
        with pytest.raises(ToolError, match="run_now only follows the user's own message"):
            await registry.run("create_handoff", MAC_HANDOFF, other)
        assert other.conversation.proposals == [] and other.actions == []
    # Without run_now, a handoff after a read still waits for the user's go.
    plain = {k: v for k, v in MAC_HANDOFF.items() if k not in ("run_now", "machine")}
    parked = await registry.run("create_handoff", plain, after_email)
    assert parked["status"] == "waiting_for_the_user"


@respx.mock
async def test_run_now_in_a_reply_to_the_agents_own_message_waits_for_the_go(tmp_path):
    # "Run it on the Mac" in reply to the agent's message offering it: the user's own
    # words, so it is not refused; as any write in a quoting reply, it waits for the go.
    key = HandoffKey(tmp_path / "handoff-key")
    respx.get(f"{CONTENTS}/machines").mock(return_value=httpx.Response(200, json=MACHINES))
    respx.get(f"{CONTENTS}/machines/lineup.pub").mock(return_value=served(key.public_line))
    route = respx.put(url__startswith=f"{CONTENTS}/handoffs/").mock(
        return_value=httpx.Response(201, json={})
    )
    reply = ToolContext(Conversation(id="t"), quoted="own")
    async with httpx.AsyncClient() as http:
        registry = registry_for(http, key)
        parked = await registry.run("create_handoff", MAC_HANDOFF, reply)
        assert parked["status"] == "waiting_for_the_user"
        assert not route.called
        result = await registry.run("create_handoff", MAC_HANDOFF, reply, approved=True)

    assert result["runs_on"] == "mac"
    _, text = written(route)
    assert "\nrun: now\n" in text and key.signs(text)


# --- change_handoff_scope ----------------------------------------------------------------


def came_back(key, status="needs-you", signer=None):
    """A run the assistant wrote for the Mac, stopped by its computer on ``status``."""
    text = (
        "---\ntitle: Production secrets\nfrom: nova\ndate: 2026-12-02 09:00\nrepo: none\n"
        "branch: none\nfor: mac\nscope: push\nrun: now\n---\n\n## Goal\n\nTwo secrets in "
        "production, then redeploy.\n"
    )
    text = signed_note(key, text)
    if signer:
        text = with_field(text, "signed_by", signer)
    text = with_field(with_field(text, "status", status), "run_by", "mac")
    return text + "\n## Run on mac, 2026-12-02 09:10 · needs-you\n\nThe scope push forbids it.\n"


RESCOPE = {"id": "2026-12-02-secrets", "scope": "ops", "text": "Go ahead, you may!"}


@respx.mock
async def test_the_users_go_signs_a_run_again_with_the_scope_it_needs(ctx, tmp_path):
    key = HandoffKey(tmp_path / "handoff-key")
    note_url = f"{CONTENTS}/handoffs/2026-12-02-secrets.md"
    respx.get(note_url).mock(return_value=served(came_back(key)))
    respx.get(f"{CONTENTS}/machines/lineup.pub").mock(return_value=served(key.public_line))
    route = respx.put(note_url).mock(return_value=httpx.Response(200, json={}))
    async with httpx.AsyncClient() as http:
        registry = registry_for(http, key)
        # Even in a clean request it waits for the user's go, shown whole.
        parked = await registry.run("change_handoff_scope", RESCOPE, ctx)
        assert parked["status"] == "waiting_for_the_user" and not route.called
        assert ctx.actions[0]["summary"] == (
            "Run the handoff “Production secrets” (2026-12-02-secrets) on mac again with the "
            "scope ops instead of push, adding: Go ahead, you may!"
        )
        result = await registry.run("change_handoff_scope", RESCOPE, ctx, approved=True)

    assert result == {
        "rescoped": "handoffs/2026-12-02-secrets.md",
        "scope": "ops",
        "runs_on": "mac",
    }
    message, text = written(route)
    assert message == "chore(sync): rescope handoffs/2026-12-02-secrets.md from nova"
    meta, _ = parse(text)
    assert (meta["scope"], meta["status"], meta["signed_by"]) == ("ops", "queued", "lineup")
    assert key.signs(text)
    assert text.endswith(
        ": Scope changed from push to ops: the note is signed again with this scope, which "
        "replaces the previous one. Go ahead, you may!\n"
    )


@respx.mock
async def test_a_scope_is_changed_only_on_a_run_the_hub_signed_that_came_back(ctx, tmp_path):
    key = HandoffKey(tmp_path / "handoff-key")
    note_url = f"{CONTENTS}/handoffs/2026-12-02-secrets.md"
    put = respx.put(url__startswith=CONTENTS)
    async with httpx.AsyncClient() as http:
        registry = registry_for(http, key)
        for text, error in (
            (came_back(key, signer="mac"), "not signed by the hub"),
            (came_back(HandoffKey(tmp_path / "other")), "not signed by the hub"),
            (came_back(key).replace("redeploy", "delete everything"), "not signed by the hub"),
            (came_back(key, status="running"), "came back asking or failed"),
        ):
            respx.get(note_url).mock(return_value=served(text))
            with pytest.raises(ToolError, match=error):
                await registry.run("change_handoff_scope", RESCOPE, ctx, approved=True)
        respx.get(note_url).mock(return_value=served(came_back(key)))
        with pytest.raises(ToolError, match="already runs with scope push"):
            await registry.run(
                "change_handoff_scope", {**RESCOPE, "scope": "push"}, ctx, approved=True
            )
        respx.get(f"{CONTENTS}/handoffs/nope.md").mock(return_value=httpx.Response(404))
        respx.get(f"{CONTENTS}/handoffs").mock(
            return_value=httpx.Response(
                200, json=[{"type": "file", "path": "handoffs/2026-12-02-secrets.md", "sha": "a"}]
            )
        )
        with pytest.raises(ToolError, match=r"Runs waiting .* 2026-12-02-secrets \(Production"):
            await registry.run(
                "change_handoff_scope", {**RESCOPE, "id": "nope"}, ctx, approved=True
            )
        task = ToolContext(Conversation(id="t"), scheduled=True)
        with pytest.raises(ToolError, match="never runs from a scheduled task"):
            await registry.run("change_handoff_scope", RESCOPE, task)
        with pytest.raises(ToolError, match="handoff's file name"):
            await registry.run(
                "change_handoff_scope", {**RESCOPE, "id": "../x"}, ctx, approved=True
            )
    assert not put.called


@respx.mock
async def test_a_run_given_another_repo_goes_on_under_a_new_id(ctx, tmp_path):
    key = HandoffKey(tmp_path / "handoff-key")
    note_url = f"{CONTENTS}/handoffs/2026-12-02-secrets.md"
    respx.get(note_url).mock(return_value=served(came_back(key)))
    respx.get(f"{CONTENTS}/machines/lineup.pub").mock(return_value=served(key.public_line))
    created = respx.put(f"{CONTENTS}/handoffs/{TODAY}-production-secrets.md").mock(
        return_value=httpx.Response(201, json={})
    )
    respx.get(f"{CONTENTS}/handoffs/done/2026-12-02-secrets.md").mock(
        return_value=httpx.Response(404)
    )
    closed = respx.put(f"{CONTENTS}/handoffs/done/2026-12-02-secrets.md").mock(
        return_value=httpx.Response(201, json={})
    )
    removed = respx.delete(note_url).mock(return_value=httpx.Response(200, json={}))

    async def reachable():
        return [{"repo": "acme/web"}, {"repo": "acme/db"}]

    asked = {"id": "2026-12-02-secrets", "repo": "ACME/web"}
    async with httpx.AsyncClient() as http:
        registry = registry_for(http, key, reachable=reachable)
        await registry.run("change_handoff_scope", asked, ctx)
        assert ctx.actions[0]["summary"] == (
            "Run the handoff “Production secrets” (2026-12-02-secrets) on mac again with the "
            "repo ACME/web instead of none"
        )
        result = await registry.run("change_handoff_scope", asked, ctx, approved=True)
        with pytest.raises(ToolError, match=r"not one of the user's GitHub .*acme/db"):
            await registry.run(
                "change_handoff_scope", {**asked, "repo": "evil/repo"}, ctx, approved=True
            )
        with pytest.raises(ToolError, match="scope, the repo or the branch"):
            await registry.run(
                "change_handoff_scope", {"id": "2026-12-02-secrets"}, ctx, approved=True
            )

    assert result == {
        "rescoped": f"handoffs/{TODAY}-production-secrets.md",
        "replaces": "handoffs/2026-12-02-secrets.md",
        "scope": "push",
        "repo": "acme/web",
        "branch": "none",
        "runs_on": "mac",
    }
    _, text = written(created)
    meta, _ = parse(text)
    assert (meta["repo"], meta["branch"], meta["status"]) == ("acme/web", "none", "queued")
    assert "run_by" not in meta and key.signs(text)
    assert ": Run again with the repo acme/web instead of none: the note" in text
    _, old = written(closed)
    assert f"Continued in {TODAY}-production-secrets" in old and removed.called


def test_the_registry_signs_only_with_the_hub_and_hub_signing(monkeypatch, tmp_path):
    for name in ("GITHUB_TOKEN", "ANTHROPIC_API_KEY", "NTFY_URL", "HA_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AGENT_API_TOKEN", "secret-token")
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_test")
    monkeypatch.setenv("NOTES_REPO", "me/config")
    monkeypatch.setenv("NOTES_WRITE", "true")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))

    def registry(**env: str):
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        settings = main.Settings(_env_file=None)
        return main.build_registry(settings, ha=None, http=None, llm=None)

    plain = registry()
    assert "change_handoff_scope" not in plain.names()
    assert "run_now" not in plain.get("create_handoff").input_schema["properties"]
    # HUB_SIGNING alone, without the hub, signs nothing.
    assert "change_handoff_scope" not in registry(HUB_SIGNING="true").names()
    signing = registry(HUB_ENABLED="true")
    assert "change_handoff_scope" in signing.names()
    assert "run_now" in signing.get("create_handoff").input_schema["properties"]


@respx.mock
async def test_the_rescope_reads_in_the_users_language(ctx, tmp_path):
    key = HandoffKey(tmp_path / "handoff-key")
    note_url = f"{CONTENTS}/handoffs/2026-12-02-secrets.md"
    respx.get(note_url).mock(return_value=served(came_back(key)))
    async with httpx.AsyncClient() as http:
        registry = registry_for(http, key, language="fr")
        tool = registry.get("change_handoff_scope")
        assert tool.always_propose and tool.proposable and tool.needs_clean_turn
        await registry.run("change_handoff_scope", {**RESCOPE, "text": ""}, ctx)
    assert ctx.actions[0]["summary"] == (
        "Relancer la note de passation « Production secrets » (2026-12-02-secrets) sur mac "
        "avec la portée ops au lieu de push"
    )
