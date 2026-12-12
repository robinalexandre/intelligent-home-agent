"""Pairing a device with the Lineup app from the chat (docs/hub.md, API §2.2).

The agent mints a pairing code as AGENT_API_TOKEN would, and the code itself writes the
``hub://pair`` link under the reply (``main.with_waiting``), so it is never mistyped. The
model never gets the pairing code: not in the tool's result, not in the conversation it
reads back, and not when the user later replies or reacts to the message that carries it
(the chat channels hide it from what they quote, ``hub_store.hide_pairing_codes``). A code
is valid 10 minutes, once.
"""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from lineup_agent.hub import AGENT, NAME_LIMIT, folded, pair_url
from lineup_agent.hub_store import HubStore, grouped
from lineup_agent.i18n import strings
from lineup_agent.tools.base import Tool, ToolContext, ToolError

log = logging.getLogger(__name__)

# A runner (hub_sessions_remote.py) runs what the app sends on a computer: its code is
# minted from the app or with AGENT_API_TOKEN only, never by the assistant.
KINDS = ("app", "uploader")

TOOL_NAME = "send_hub_pairing_link"
# The action the code lists under the reply (main.with_waiting).
PAIR_ACTION = "hub_pair"


def pairing_lines(actions: list[dict[str, Any]], language: str = "en") -> list[str]:
    """The pairing links minted in a turn, written by the code under the reply. The app
    takes the link (opened, scanned or pasted), which carries the host; the uploader on a
    computer takes the bare code, alone on its line."""
    s = strings(language)
    lines: list[str] = []
    for link in (a for a in actions if a.get("type") == PAIR_ACTION):
        if link.get("kind") == "uploader":
            lines += [s.hub_pair_uploader.format(until=link["until"]), grouped(str(link["code"]))]
        else:
            lines += [s.hub_pair_app.format(until=link["until"]), str(link["url"])]
    return lines


def _arguments(args: dict[str, Any]) -> tuple[str, str | None]:
    kind = args.get("kind") or "app"
    if kind not in KINDS:
        raise ToolError(f"kind is one of: {', '.join(KINDS)}.")
    raw = args.get("name")
    if raw is not None and not isinstance(raw, str):
        raise ToolError("name is a short text, such as « Sam's iPhone ».")
    name = folded(raw or "") or None
    if name is not None and len(name) > NAME_LIMIT:
        raise ToolError(f"name is at most {NAME_LIMIT} characters.")
    return kind, name


def build_hub_pairing_tools(
    store: HubStore, public_url: str, timezone: str, language: str = "en"
) -> list[Tool]:
    host = urlsplit(public_url).netloc
    plain_http = urlsplit(public_url).scheme == "http"
    if not host:
        log.warning("PUBLIC_URL %r has no host: no hub pairing link from the chat", public_url)
        return []
    zone = ZoneInfo(timezone)
    s = strings(language)

    def vet(args: dict[str, Any], ctx: ToolContext) -> None:
        # A task that asks to send one would only park it for a go the user did not ask
        # for: only their own message mints a code.
        if ctx.scheduled and not ctx.approving:
            raise ToolError(
                f"{TOOL_NAME} is disabled in a scheduled task, even for the user's go: only "
                "the user's own message can ask for a pairing link. Don't propose it."
            )
        # Before the user's go is asked: an action that can only fail is never offered.
        _arguments(args)

    async def describe(args: dict[str, Any]) -> str:
        kind, name = _arguments(args)
        what = s.hub_pair_kinds[kind]
        return s.hub_pair_summary.format(what=what, name=f" “{name}”" if name else "")

    async def send_link(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        kind, name = _arguments(args)
        if any(a.get("type") == PAIR_ACTION and a.get("kind") == kind for a in ctx.actions):
            raise ToolError(
                f"A pairing link for the {kind} is already in this message: one is enough "
                "(the next devices pair from a device already paired)."
            )
        minted = store.mint_code(kind, name, AGENT)
        until = minted.expires_at.astimezone(zone).strftime("%H:%M")
        ctx.actions.append(
            {
                "type": PAIR_ACTION,
                "kind": kind,
                "code": minted.code,
                "url": pair_url(host, minted.code, plain_http=plain_http),
                "until": until,
            }
        )
        log.info("Hub pairing code for an %s minted from the chat", kind)
        result: dict[str, Any] = {"kind": kind, "name": name, "valid_until": until}
        if ctx.approving:
            # On the user's go: in the report of their go, or under the reply to their
            # typed yes. Either way the code writes it, and the model says nothing more.
            return result | {
                "status": "sent_by_the_code",
                "say": "The code sends the link itself, with the report of the user's go or "
                f"under your reply, valid until {until} and once: write no link or code, "
                "and say nothing more about it.",
            }
        return result | {
            "status": "listed_under_your_reply",
            "say": (
                "The code writes it under your reply: don't write any link or code "
                "yourself, you don't have them. Say in one line that it is below, valid "
                f"until {until} and once; "
                + (
                    "the uploader on the computer takes the code."
                    if kind == "uploader"
                    else "the link opened on the phone or the computer, or pasted into the "
                    "app's pairing screen, pairs that device."
                )
            ),
        }

    return [
        Tool(
            name=TOOL_NAME,
            description=(
                "Pair a new device with the user's Lineup app (their reminders, handoffs "
                "and the rest of the hub on a phone or a computer): mints a pairing code, "
                "valid 10 minutes and once, and lists its hub://pair link (or, for an "
                "uploader, the code) under your reply (you never see them). kind app "
                "(default) for the app on a phone or a computer; uploader for a computer's "
                "session upload hook. name: what the device will be called, if the user "
                "said. Only when the user asks for it, once per request; a device already "
                "paired adds the next ones itself, from its list of devices."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": list(KINDS)},
                    "name": {"type": "string", "maxLength": NAME_LIMIT},
                },
            },
            handler=send_link,
            describe=describe,
            vet=vet,
            # A key to the user's notes and activity: only their own clean request mints
            # one, never a task nor a request that read others' words.
            needs_clean_turn=True,
            needs_user_request=True,
            never_park=True,
        )
    ]
