"""wake_device: wakes one of the user's computers at home on their word (docs/wake.md).

The model names a computer the user set up (WAKE_DEVICES), never an address: the code
holds the addresses. Waking acts on the home, so after a read it waits for the user's go.
"""

from __future__ import annotations

from typing import Any

from lineup_agent.device_wake import (
    DEFAULT_MINUTES,
    MAX_MINUTES,
    DeviceWaker,
    WakeError,
    WakeRefused,
    Wakers,
)
from lineup_agent.i18n import strings
from lineup_agent.tools.base import Tool, ToolContext, ToolError


def _minutes(args: dict[str, Any]) -> int:
    try:
        minutes = int(args.get("minutes") or DEFAULT_MINUTES)
    except (TypeError, ValueError):
        raise ToolError(f"minutes is a whole number from 1 to {MAX_MINUTES}.") from None
    return max(1, min(MAX_MINUTES, minutes))


def build_wake_tools(wakers: Wakers, language: str = "en") -> list[Tool]:
    if not wakers:
        return []
    s = strings(language)

    def waker_of(args: dict[str, Any]) -> DeviceWaker:
        name = str(args.get("device") or "").strip().lower()
        if len(wakers.all) == 1 and not name:
            return next(iter(wakers.all.values()))
        waker = wakers.all.get(name)
        if waker is None:
            raise ToolError(f"No computer {name!r} to wake: one of {', '.join(wakers.all)}.")
        return waker

    def vet(args: dict[str, Any], _: ToolContext) -> None:
        waker_of(args)
        _minutes(args)

    async def describe(args: dict[str, Any]) -> str:
        try:
            shown = waker_of(args).device.shown
        except ToolError:
            shown = str(args.get("device") or "")
        return s.wake_device_summary.format(device=shown, minutes=_minutes(args))

    async def wake(args: dict[str, Any], _: ToolContext) -> str:
        waker = waker_of(args)
        minutes = _minutes(args)
        shown = waker.device.shown
        try:
            outcome = await waker.wake(minutes)
        except WakeRefused as exc:
            raise ToolError(f"{shown}'s wake service refused the agent's token ({exc}).") from exc
        except WakeError as exc:
            raise ToolError(f"{shown} could not be woken: {exc}") from exc
        if outcome == "silent":
            raise ToolError(
                f"{shown} didn't answer: it is away from home, off, or asleep on battery (a "
                "Mac on battery ignores the network)."
            )
        if outcome == "sent":
            return (
                f"The wake packet went to {shown}; with no address set for it, there is no "
                "telling whether it woke."
            )
        if waker.device.wake_port is not None:
            return (
                f"{shown} is awake for {minutes} minutes and ran what it runs on waking (the "
                "notes' sync): the handoffs waiting for it start now."
            )
        return f"{shown} is awake: it answers on the network."

    names = sorted(wakers.all)
    listed = ", ".join(f"{n} ({wakers.all[n].device.shown})" for n in names)
    return [
        Tool(
            name="wake_device",
            description=(
                "Wake one of the user's computers at home and keep it awake some minutes "
                f"when it can: {listed}. A handoff run due on one of them wakes it by itself; "
                "call this when the user asks, or right after create_handoff with run_now "
                "for one of them to say whether it answered. Only works at home, on mains "
                "power."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "device": {"type": "string", "enum": names},
                    "minutes": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": MAX_MINUTES,
                        "description": f"How long to stay awake; {DEFAULT_MINUTES} by default.",
                    },
                },
                "required": ["device"],
            },
            handler=wake,
            needs_clean_turn=True,
            describe=describe,
            vet=vet,
        )
    ]
