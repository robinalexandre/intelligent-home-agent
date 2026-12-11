"""server_version and install_server_update (tools/server_update.py): the version running and
the newest release read from the chat, the install parked for the user's go and run through
the same request as the app's Install button. GitHub through respx, the chats as fakes."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
import respx

from lineup_agent.conversations import Conversation
from lineup_agent.i18n import strings
from lineup_agent.prompts import PromptConfig, _daily_help
from lineup_agent.self_update import (
    NOTES_URL,
    RELEASES_URL,
    REPOSITORY,
    ReleaseFeed,
    RootSide,
    SelfUpdate,
)
from lineup_agent.tools import ToolContext, ToolError, ToolRegistry, build_server_update_tools
from lineup_agent.tools.proposals import build_proposal_tools

RELEASES = RELEASES_URL.format(repository=REPOSITORY)
NOTES = {
    "version": "1.4.0",
    "notes": {
        "en": ["Your server updates itself.", "Clearer settings.", "Faster answers."],
        "fr": [
            "Ton serveur se met à jour.",
            "Des réglages plus clairs.",
            "Des réponses plus rapides.",
        ],
        "es": ["Tu servidor se actualiza.", "Ajustes más claros.", "Respuestas más rápidas."],
        "zh-Hans": ["服务器会自动更新。", "设置更清晰。", "回答更快。"],
    },
}


def github(router: respx.Router, *tags: str) -> respx.Route:
    listed = [
        {"tag_name": t, "draft": False, "prerelease": False, "published_at": "2026-12-07T08:00Z"}
        for t in tags
    ]
    router.get(NOTES_URL.format(repository=REPOSITORY, tag="v1.4.0", version="1.4.0")).respond(
        json=NOTES
    )
    return router.get(RELEASES).respond(json=listed)


async def nothing(*_: object) -> None:
    return None


def updates(
    tmp_path: Path, http: httpx.AsyncClient, *, installable: bool = True, mode: str = "ask"
) -> SelfUpdate:
    requests = tmp_path / "request"
    requests.mkdir(exist_ok=True)
    return SelfUpdate(
        current="1.3.0",
        default_mode=mode,
        feed=ReleaseFeed(http),
        root=RootSide(requests if installable else None, tmp_path / "status" / "update.json"),
        state_file=tmp_path / "data" / "self-update.json",
        timezone="Europe/Paris",
        language="fr",
        ask=nothing,
        tell=nothing,
    )


def registry_for(update: SelfUpdate) -> ToolRegistry:
    registry = ToolRegistry(build_server_update_tools(update, "fr"))
    registry.extend(build_proposal_tools(registry))
    return registry


@respx.mock
async def test_server_version_says_what_runs_and_the_newest_release_now(tmp_path):
    route = github(respx.mock, "v1.3.0", "v1.4.0")
    async with httpx.AsyncClient() as http:
        update = updates(tmp_path, http, mode="never")
        got = await registry_for(update).run(
            "server_version", {}, ToolContext(conversation=Conversation(id="c"))
        )
    # Looked for at once, even with the daily look turned off.
    assert route.call_count == 1
    assert got["running"] == "1.3.0" and got["up_to_date"] is False
    assert got["latest_release"]["version"] == "1.4.0"
    assert got["latest_release"]["notes"][0] == "Ton serveur se met à jour."
    assert got["installable_from_the_chat"] is True and got["installing"] is False
    assert got["how_to_update_by_hand"] is None


@respx.mock
async def test_up_to_date(tmp_path):
    github(respx.mock, "v1.3.0")
    async with httpx.AsyncClient() as http:
        got = await registry_for(updates(tmp_path, http)).run(
            "server_version", {}, ToolContext(conversation=Conversation(id="c"))
        )
    assert got["up_to_date"] is True and got["latest_release"] is None


@respx.mock
async def test_the_install_waits_for_the_users_go_then_asks_the_root_side(tmp_path):
    github(respx.mock, "v1.4.0")
    async with httpx.AsyncClient() as http:
        update = updates(tmp_path, http)
        registry = registry_for(update)
        conv = Conversation(id="chat", turn=1)
        # Even in a clean request, without a look first: parked, shown as the code wrote it.
        parked = await registry.run(
            "install_server_update", {"version": "v1.4.0"}, ToolContext(conversation=conv)
        )
        assert parked["status"] == "waiting_for_the_user"
        assert not (tmp_path / "request" / "update").exists()
        assert conv.proposals[0].summary == strings("fr").update_tool_summary.format(
            version="1.4.0", current="1.3.0"
        )
        assert "redémarre" in conv.proposals[0].summary

        conv.mark_shown([conv.proposals[0].number])
        conv.turn += 1
        done = await registry.run("run_proposals", {}, ToolContext(conversation=conv))
    result = done["done"][0]["result"]
    assert result["status"] == "installing" and result["version"] == "1.4.0"
    assert "restarts" in result["note"]
    assert (tmp_path / "request" / "update").read_text() == "v1.4.0\n"
    assert update.busy()


@respx.mock
async def test_only_the_newest_release_and_one_at_a_time(tmp_path):
    github(respx.mock, "v1.4.0")
    async with httpx.AsyncClient() as http:
        update = updates(tmp_path, http)
        registry = registry_for(update)
        ctx = ToolContext(conversation=Conversation(id="c"))
        with pytest.raises(ToolError, match="not the newest release"):
            await registry.run("install_server_update", {"version": "1.3.5"}, ctx)
        with pytest.raises(ToolError, match="MAJOR.MINOR.PATCH"):
            await registry.run("install_server_update", {"version": "latest"}, ctx)
        update.install("1.4.0")
        with pytest.raises(ToolError, match="already under way"):
            await registry.run("install_server_update", {"version": "1.4.0"}, ctx)


@respx.mock
async def test_a_server_updated_by_hand_only_reads_its_version(tmp_path):
    github(respx.mock, "v1.4.0")
    async with httpx.AsyncClient() as http:
        update = updates(tmp_path, http, installable=False)
        registry = registry_for(update)
        assert "install_server_update" not in registry.names()
        got = await registry.run(
            "server_version", {}, ToolContext(conversation=Conversation(id="c"))
        )
    assert got["installable_from_the_chat"] is False
    assert got["how_to_update_by_hand"].startswith("https://lineup-agent.tech/fr/docs/updates")
    assert build_server_update_tools(None) == []


def help_with(*tools: str) -> str:
    return _daily_help(PromptConfig("Sam", "en", "UTC", tools=set(tools)))


def test_the_prompt_sends_updates_to_the_tool_not_to_a_coding_job():
    both = help_with("server_version", "install_server_update", "start_job")
    assert "server_version" in both and "never a coding job" in both
    assert "install_server_update" in both and "restart" in both
    by_hand = help_with("server_version")
    assert "updated by hand" in by_hand
    assert "server_version" not in help_with("start_job")
