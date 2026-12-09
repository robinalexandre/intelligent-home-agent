"""The standing approvals in the Lineup app (docs/hub-api.md §17, autonomy.py).

The app shows the grants, the kinds of writes being counted toward the code's question and
those the user said no to; it takes a grant back, gives one (an app token is the user, as
for every other route), and sets whether grants apply at all and after how many approvals
the code asks. Only the writes of ``autonomy.ELIGIBLE`` can be granted, each with a pattern
of exactly its keys.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Request, Response

from lineup_agent.autonomy import (
    MAX_THRESHOLD,
    MIN_THRESHOLD,
    VALUE_LIMIT,
    Autonomy,
    eligible,
)
from lineup_agent.autonomy import normalized as normalized_pattern
from lineup_agent.hub import (
    ROUTE,
    AppDevice,
    HubError,
    folded,
    idempotent,
    invalid,
    no_content,
    not_found,
    read_json,
    respond,
)

log = logging.getLogger(__name__)

router = APIRouter(prefix=ROUTE, include_in_schema=False)


def _autonomy(request: Request) -> Autonomy:
    autonomy: Autonomy | None = getattr(request.app.state, "autonomy", None)
    if autonomy is None:
        raise not_found("Standing approvals are off on this server (STANDING_APPROVALS).")
    return autonomy


def _available(request: Request) -> Callable[[str], bool]:
    """Whether a write is set up here (its tool registered), for the app's list."""
    tools = getattr(getattr(request.app.state, "agent", None), "tools", None)
    if tools is None or not hasattr(tools, "get"):
        return lambda _tool: True
    return lambda tool: tools.get(tool) is not None


def grant_form(body: dict[str, Any]) -> tuple[str, dict[str, str]]:
    tool = body.get("tool")
    if not isinstance(tool, str) or tool not in eligible():
        raise invalid("tool", f"tool must be one of: {', '.join(eligible())}.")
    raw = body.get("pattern", {})
    if not isinstance(raw, dict):
        raise invalid("pattern", "pattern must be an object.")
    pattern = {k: folded(v) if isinstance(v, str) else v for k, v in raw.items()}
    if tool == "move_email" and "to_account" not in pattern:
        pattern["to_account"] = pattern.get("account")
    kept = normalized_pattern(tool, pattern)
    if kept is None:
        keys = ", ".join(eligible()[tool].keys) or "no key"
        raise invalid(
            "pattern",
            f"pattern of {tool} holds exactly: {keys}, each a string of 1 to {VALUE_LIMIT} "
            "characters.",
        )
    return tool, kept


@router.get("/autonomy")
async def read_autonomy(request: Request, _me: AppDevice) -> Response:
    return respond(request, _autonomy(request).as_json(_available(request)))


@router.post("/autonomy/grants")
async def add_grant(request: Request, me: AppDevice) -> Response:
    autonomy = _autonomy(request)
    body = await read_json(request)

    async def create() -> tuple[int, Any]:
        tool, pattern = grant_form(body)
        existed = autonomy.granted(tool, pattern) is not None
        try:
            grant = autonomy.grant(tool, pattern, "app")
        except ValueError as exc:
            raise HubError(409, "too_many", str(exc)) from exc
        if not existed:
            log.info("Standing approval %s granted from %s", grant["id"], me.id)
        return (200 if existed else 201), {"grant": autonomy.grant_json(grant)}

    return await idempotent(request, me.id, create, body)


@router.delete("/autonomy/grants/{grant_id}")
async def delete_grant(grant_id: str, request: Request, me: AppDevice) -> Response:
    """Taken back; one gone already answers 204 too."""
    if _autonomy(request).revoke(grant_id) is not None:
        log.info("Standing approval %s revoked from %s", grant_id, me.id)
    return no_content()


@router.get("/autonomy/settings")
async def read_autonomy_settings(request: Request, _me: AppDevice) -> Response:
    return respond(request, _autonomy(request).settings())


@router.put("/autonomy/settings")
async def write_autonomy_settings(request: Request, me: AppDevice) -> Response:
    """The fields sent change; the others stay."""
    autonomy = _autonomy(request)
    body = await read_json(request)
    enabled = body.get("enabled")
    if enabled is not None and not isinstance(enabled, bool):
        raise invalid("enabled", "enabled must be true or false.")
    threshold = body.get("threshold")
    if threshold is not None and (
        isinstance(threshold, bool)
        or not isinstance(threshold, int)
        or not MIN_THRESHOLD <= threshold <= MAX_THRESHOLD
    ):
        raise invalid(
            "threshold",
            f"threshold must be a whole number from {MIN_THRESHOLD} to {MAX_THRESHOLD}.",
        )
    autonomy.set_settings(enabled, threshold)
    log.info("Standing approvals settings changed by %s: %s", me.id, autonomy.settings())
    return respond(request, autonomy.settings())
