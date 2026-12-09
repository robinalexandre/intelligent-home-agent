"""Connectors: the remote MCP servers the user plugs in (a bank, a hosting provider, an
accounting or rental tool...), each listed in ``MCP_SERVERS`` (docs/connectors.md).

A server may have a hundred tools with long schemas, which would weigh on every request,
so the model gets a few per connector: ``<name>_help`` (what the server offers),
``<name>_read``, and, when the connector allows writes, ``<name>_write``.

What each server tool is comes from its own annotations: one not flagged read-only is a
write. The rules are enforced here, not left to the prompt:

- a read taints the request, as an account holds text other people wrote (a payment's
  label, a customer's message): nothing acts on the home or leaves it for its rest
  without the user's go;
- a write never runs when asked: it is parked like every write that waits for the user
  (``always_propose``, tools/proposals.py), the code lists the exact call under the
  reply, and it only runs through run_proposals, when the user says yes in a later
  message, in a request that read nothing else;
- with ``"writes": "off"`` (the default) the write tools don't exist at all.

A few services are known by their server's address (``SERVICES``). Qonto gets typed tools
of its own instead (tools/qonto.py). Rentila's server flags its tools well, so what
deletes gets a tool of its own, ``<name>_delete``, which a scheduled task never runs by
itself, like every deletion.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from lineup_agent.i18n import strings
from lineup_agent.tools.base import Tool, ToolContext, ToolError
from lineup_agent.tools.mcp_client import MCPClient

MAX_RESULT_CHARS = 12_000
MAX_HELP_CHARS = 8_000
MAX_SHOWN_CHARS = 600
_TOOL_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,63}$")


@dataclass(frozen=True)
class Service:
    """A service known by its MCP server's address."""

    key: str
    host: str
    # Server tools that only read, though the server doesn't flag them read-only.
    also_read: frozenset[str] = frozenset()
    # What the server flags destructive gets <name>_delete, apart from <name>_write.
    deletes_apart: bool = False


SERVICES = (
    Service("qonto", "mcp.qonto.com"),
    Service(
        "rentila",
        "api2.rentila.com",
        also_read=frozenset(
            {"get_payment_settlements", "get_building_lots", "get_payment_items", "payment_stats"}
        ),
        deletes_apart=True,
    ),
)


def service_of(url: str) -> Service | None:
    """The known service an MCP server's address belongs to, if any."""
    host = (urlsplit(url).hostname or "").lower()
    return next((s for s in SERVICES if host == s.host), None)


def is_read(spec: dict[str, Any], also_read: frozenset[str] = frozenset()) -> bool:
    hints = spec.get("annotations") or {}
    return hints.get("readOnlyHint") is True or spec.get("name") in also_read


def is_destructive(spec: dict[str, Any]) -> bool:
    # MCP's default for a tool that writes is destructive: only an explicit False is harmless.
    return (spec.get("annotations") or {}).get("destructiveHint") is not False


def _summary(description: str) -> str:
    return " ".join(description.split()).split(". ", 1)[0][:160]


def _cut(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n[cut at {limit} characters: ask for less, e.g. a filter or a page]"


class Connector:
    def __init__(
        self,
        name: str,
        client: MCPClient,
        *,
        writes: bool = False,
        also_read: frozenset[str] = frozenset(),
        language: str = "en",
        deletes_apart: bool = False,
        service: str = "",
    ) -> None:
        self.name, self.label, self.writes = name, client.label, writes
        self.deletes_apart, self.service = deletes_apart, service
        self._language = language
        self._client, self._also_read = client, also_read
        self._specs: dict[str, dict[str, Any]] | None = None

    @property
    def client(self) -> MCPClient:
        return self._client

    @property
    def language(self) -> str:
        return self._language

    async def browse(self, url: str) -> str:
        """A page opened in the connector's browser, as the text it answers: the code's
        own read for a watch (watches.py), on the private bridge (Playwright's MCP)."""
        return await self._client.call("browser_navigate", {"url": url})

    async def specs(self) -> dict[str, dict[str, Any]]:
        """The server's tools, asked once, at the first use rather than at startup."""
        if self._specs is None:
            listed = await self._client.list_tools()
            self._specs = {
                str(s["name"]): s for s in listed if _TOOL_NAME.match(str(s.get("name") or ""))
            }
        return self._specs

    def _kind(self, spec: dict[str, Any]) -> str:
        if is_read(spec, self._also_read):
            return "read"
        return "delete" if self.deletes_apart and is_destructive(spec) else "write"

    async def checked(self, args: dict[str, Any], kind: str) -> tuple[str, dict[str, Any]]:
        specs = await self.specs()
        name = str(args.get("tool") or "")
        if name not in specs:
            raise ToolError(f"{self.label} has no tool {name!r}: see {self.name}_help.")
        actual = self._kind(specs[name])
        if actual != kind:
            if actual != "read" and not self.writes:
                raise ToolError(f"{name} changes something, and {self.label} is read-only here.")
            raise ToolError(f"{name} is a {actual}: use {self.name}_{actual}.")
        arguments = args.get("arguments") or {}
        if not isinstance(arguments, dict):
            raise ToolError("arguments are the tool's own arguments, as an object.")
        return name, arguments

    async def help(self, args: dict[str, Any], _: ToolContext) -> str:
        specs = await self.specs()
        wanted = [str(n) for n in args.get("tools") or []]
        if not wanted:
            return "\n".join(
                f"{name} ({self._kind(spec)}): {_summary(str(spec.get('description') or ''))}"
                for name, spec in sorted(specs.items())
                if self.writes or self._kind(spec) == "read"
            )
        parts = []
        for name in wanted:
            spec = specs.get(name)
            if spec is None:
                parts.append(f"## {name}\nNo such tool.")
                continue
            schema = json.dumps(spec.get("inputSchema") or {}, ensure_ascii=False)
            parts.append(
                f"## {name} ({self._kind(spec)})\n{spec.get('description') or ''}\n"
                f"Arguments (JSON schema): {schema}"
            )
        return _cut("\n\n".join(parts), MAX_HELP_CHARS * len(wanted))

    async def read(self, args: dict[str, Any], _: ToolContext) -> str:
        name, arguments = await self.checked(args, "read")
        return _cut(await self._client.call(name, arguments), MAX_RESULT_CHARS)

    async def vet_write(self, args: dict[str, Any], _: ToolContext, kind: str = "write") -> None:
        """Refused before it is parked: the user is never asked about a call that is no
        write of this server, or that can't be shown to them whole."""
        _, arguments = await self.checked(args, kind)
        shown = _shown(arguments)
        if len(shown) > MAX_SHOWN_CHARS or not shown.isprintable():
            raise ToolError(
                "The arguments are too long, or hold hidden characters, to be shown to the "
                "user for confirmation."
            )

    async def describe_write(self, args: dict[str, Any]) -> str:
        """The exact call, as the user approves it."""
        s = strings(self._language)
        name = str(args.get("tool") or "")
        spec = (await self.specs()).get(name) or {}
        return s.connector_write_summary.format(
            label=self.label,
            warning=s.may_destroy if is_destructive(spec) else "",
            tool=name,
            arguments=_shown(args.get("arguments") or {}),
        )

    async def write(self, args: dict[str, Any], _: ToolContext) -> str:
        # Only reached on the user's go: the registry parks every call first.
        name, arguments = await self.checked(args, "write")
        return _cut(await self._client.call(name, arguments), MAX_RESULT_CHARS)

    async def vet_delete(self, args: dict[str, Any], ctx: ToolContext) -> None:
        await self.vet_write(args, ctx, "delete")

    async def delete(self, args: dict[str, Any], _: ToolContext) -> str:
        name, arguments = await self.checked(args, "delete")
        return _cut(await self._client.call(name, arguments), MAX_RESULT_CHARS)


def _shown(arguments: Any) -> str:
    return json.dumps(arguments, ensure_ascii=False, separators=(", ", ": "))


def _call_schema(what: str) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "tool": {"type": "string", "description": f"The server tool to {what}."},
            "arguments": {"type": "object", "description": "Its arguments, as its help says."},
        },
        "required": ["tool"],
    }


def build_connector_tools(connectors: list[Connector]) -> list[Tool]:
    tools: list[Tool] = []
    for c in connectors:
        tools.append(
            Tool(
                name=f"{c.name}_help",
                description=(
                    f"What {c.label} offers: without arguments, its tools in one line each; "
                    "with `tools`, their full description and arguments. Call it before "
                    f"{c.name}_read"
                    + (f" or {c.name}_write" if c.writes else "")
                    + " when unsure of a tool or its arguments."
                ),
                input_schema={
                    "type": "object",
                    "properties": {"tools": {"type": "array", "items": {"type": "string"}}},
                },
                handler=c.help,
                # The descriptions are the server's own words, like what a read returns.
                taints=True,
            )
        )
        tools.append(
            Tool(
                name=f"{c.name}_read",
                description=f"Read from {c.label} with one of its read tools ({c.name}_help).",
                input_schema=_call_schema("read with"),
                handler=c.read,
                taints=True,
            )
        )
        if c.writes:
            tools.append(
                Tool(
                    name=f"{c.name}_write",
                    description=(
                        f"Change something in {c.label} with one of its write tools. It "
                        "never runs at once: it waits for the user's go, and they see the "
                        "exact call under your reply. run_proposals does it once they agree."
                    ),
                    input_schema=_call_schema("write with"),
                    handler=c.write,
                    needs_clean_turn=True,
                    proposable=True,
                    always_propose=True,
                    describe=c.describe_write,
                    vet=c.vet_write,
                )
            )
        if c.writes and c.deletes_apart:
            tools.append(
                Tool(
                    name=f"{c.name}_delete",
                    description=(
                        f"Delete, end or undo something in {c.label} with one of its "
                        "deletion tools. Like a write, it waits for the user's go, shown "
                        "whole under your reply; a scheduled task never runs one by itself."
                    ),
                    input_schema=_call_schema("delete with"),
                    handler=c.delete,
                    needs_clean_turn=True,
                    needs_user_request=True,
                    proposable=True,
                    always_propose=True,
                    describe=c.describe_write,
                    vet=c.vet_delete,
                )
            )
    return tools
