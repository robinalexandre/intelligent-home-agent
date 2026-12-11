"""server_version and install_server_update: the server's updates from the chat (docs/updates.md).

The same updater as the proposal in the main chats and the app's Install button
(self_update.py): the agent reads the version it really runs and the newest release, and on
the user's word leaves the request the server's root side takes. Installing always waits for
the user's go, and restarts the agent.
"""

from __future__ import annotations

from typing import Any

from lineup_agent import release_notes
from lineup_agent.i18n import strings
from lineup_agent.self_update import DOCS_URL, DOCS_URL_FR, Refused, SelfUpdate, parse_version
from lineup_agent.tools.base import Tool, ToolContext, ToolError

_REFUSALS = {
    "not_latest": "{version} is not the newest release found for this server: call "
    "server_version and offer the version it gives.",
    "not_set_up": "This server is updated by hand (no root-side updater set up): give the "
    "user the steps of docs/updates.md instead.",
    "busy": "An update is already under way: the agent will say how it went after its restart.",
    "refused": "The request for the update could not be written: nothing was done.",
}


def build_server_update_tools(updates: SelfUpdate | None, language: str = "en") -> list[Tool]:
    if updates is None:
        return []
    s = strings(language)
    docs = DOCS_URL_FR if language == "fr" else DOCS_URL

    def version_of(args: dict[str, Any]) -> str:
        version = str(args.get("version") or "").strip().removeprefix("v")
        if parse_version(version) is None:
            raise ToolError("version is MAJOR.MINOR.PATCH, as server_version gives it.")
        return version

    async def vet(args: dict[str, Any], _: ToolContext) -> None:
        version = version_of(args)
        latest = updates.latest
        if latest is None or latest.version != version:
            await updates.check(force=True)
            latest = updates.latest
        if latest is None or latest.version != version:
            raise ToolError(_REFUSALS["not_latest"].format(version=version))
        if updates.busy():
            raise ToolError(_REFUSALS["busy"])

    async def describe(args: dict[str, Any]) -> str:
        return s.update_tool_summary.format(
            version=str(args.get("version") or "?").removeprefix("v"), current=updates.current
        )

    async def server_version(args: dict[str, Any], _: ToolContext) -> dict[str, Any]:
        await updates.check(force=True)
        latest = updates.latest
        status = updates.root.status()
        return {
            "running": updates.current,
            "latest_release": {
                "version": latest.version,
                "published_at": latest.published_at or None,
                "notes": release_notes.lines(latest.notes, language) if latest.notes else [],
            }
            if latest
            else None,
            "up_to_date": latest is None,
            "installable_from_the_chat": updates.root.installable,
            "installing": updates.busy(),
            "last_update": status,
            "mode": updates.mode,
            "how_to_update_by_hand": None if updates.root.installable else docs,
        }

    async def install(args: dict[str, Any], _: ToolContext) -> dict[str, Any]:
        version = version_of(args)
        try:
            said = updates.install(version)
        except Refused as exc:
            raise ToolError(_REFUSALS.get(exc.code, str(exc)).format(version=version)) from exc
        return {
            "status": "installing",
            "version": version,
            "from": updates.current,
            "say": said,
            "note": "The agent restarts in a moment and is away a few minutes; it says by "
            "itself how the update went once it is back.",
        }

    tools = [
        Tool(
            name="server_version",
            description=(
                "The version of Lineup this server really runs (the code answering now) and "
                "the newest published release of its major version, looked for now on "
                "GitHub, with what is new, whether the server can install it from the chat, "
                "and how the last update went."
            ),
            input_schema={"type": "object", "properties": {}},
            handler=server_version,
        )
    ]
    if updates.root.installable:
        tools.append(
            Tool(
                name="install_server_update",
                description=(
                    "Install the newest release on this server through its own updater: it "
                    "checks the release, installs it, and goes back to the version before "
                    "when the agent does not answer. The agent restarts and is away a few "
                    "minutes. Always waits for the user's go. Only the version server_version "
                    "gave as latest_release."
                ),
                input_schema={
                    "type": "object",
                    "properties": {"version": {"type": "string", "description": "e.g. 1.5.6"}},
                    "required": ["version"],
                },
                handler=install,
                always_propose=True,
                describe=describe,
                vet=vet,
            )
        )
    return tools
