"""The remote browser's exits and the site rules, from the app (docs/hub-api.md §31): the
list of exits (direct, a VPN in a country, the home connection through a Tailscale exit
node), which site goes out which way, and the exit nodes the tailnet offers.

Over browser_exits.py. Only an ``app`` device reads or writes.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx
from fastapi import APIRouter, Request, Response

from lineup_agent.browser_exits import (
    Exits,
    ExitsError,
    home_node_of,
    validate,
)
from lineup_agent.hub import (
    ROUTE,
    AppDevice,
    HubError,
    invalid,
    not_found,
    read_json,
    respond,
)

log = logging.getLogger(__name__)

router = APIRouter(prefix=ROUTE, include_in_schema=False)


def _exits(request: Request) -> Exits:
    held: Exits | None = getattr(request.app.state, "browser_exits", None)
    if held is None:
        raise not_found("The remote browser is off on this server (BROWSER_CDP_HOST).")
    return held


async def _nodes(held: Exits) -> list[dict[str, Any]] | None:
    """The tailnet's exit nodes, or None when the home connection's control doesn't answer."""
    if held.home is None:
        return None
    try:
        return await held.home.nodes()
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("The home connection's control doesn't answer: %s", type(exc).__name__)
        return None


def _known(node: str, nodes: list[dict[str, Any]]) -> str | None:
    wanted = node.strip().lower().strip(".")
    for item in nodes:
        names = {str(item.get(key, "")).lower().strip(".") for key in ("id", "name", "dns")}
        if wanted in names:
            return str(item["id"])
    return None


async def _body(held: Exits) -> dict[str, Any]:
    config = held.store.get()
    return {
        **config,
        "available": sorted(held.available),
        "nodes": await _nodes(held),
    }


@router.get("/browser/exits")
async def read_exits(request: Request, me: AppDevice) -> Response:
    return respond(request, await _body(_exits(request)))


@router.put("/browser/exits")
async def write_exits(request: Request, me: AppDevice) -> Response:
    held = _exits(request)
    body = await read_json(request)
    try:
        config = validate(body, held.available)
    except ExitsError as exc:
        raise invalid(exc.field, str(exc)) from exc
    wanted = home_node_of(config)
    if wanted and wanted != home_node_of(held.store.get()):
        if held.home is None:
            raise invalid("exits", "The home connection's exit node can't be changed from here.")
        nodes = await _nodes(held)
        if nodes is None:
            raise HubError(
                503, "unavailable", "The home connection's control doesn't answer, try again."
            )
        address = _known(wanted, nodes)
        if address is None:
            raise invalid("exits", "That is not an exit node of your tailnet.")
        for entry in config["exits"]:
            if entry["kind"] == "home":
                entry["node"] = address
        try:
            await held.home.select(address)
        except httpx.HTTPError as exc:
            raise HubError(
                502, "unavailable", "The exit node could not be selected, try again."
            ) from exc
    held.store.save(config)
    return respond(request, await _body(held))
