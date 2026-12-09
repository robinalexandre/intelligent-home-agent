"""The Watches screen of the Lineup app (docs/hub-api.md §26, over watches.py): the
watches, each one's offers grouped across sites with their price history, and the writes
that make, change, pause and delete one. An app token is the user, as for every route.

Offers are web content written by others, served as data: the apps show a title as text and
a link as a link, never as markup. An app that finds no ``watches`` in ``GET /about`` (an
older server, or the feature off) shows no Watches screen; an older app never calls these.
"""

from __future__ import annotations

import logging
import re

from fastapi import APIRouter, Request, Response

from lineup_agent.hub import (
    ROUTE,
    AppDevice,
    HubError,
    idempotent,
    invalid,
    no_content,
    not_found,
    read_json,
    respond,
)
from lineup_agent.watches import (
    EVERY,
    MAX_SOURCES,
    MAX_WATCHES,
    SEARCH_EVERY_MIN,
    WatchRunner,
    detail_json,
    spec_from,
    spec_of,
    summary_json,
)

log = logging.getLogger(__name__)

router = APIRouter(prefix=ROUTE, include_in_schema=False)

_ID = re.compile(r"\Aw_[0-9a-f]{8}\Z")
BODY_LIMIT = 16 * 1024


def _runner(request: Request) -> WatchRunner:
    found: WatchRunner | None = getattr(request.app.state, "watches", None)
    if found is None:
        raise not_found("Watches are off (WATCHES_ENABLED).")
    return found


def _watch(runner: WatchRunner, watch_id: str) -> dict:
    watch = runner.store.get(watch_id) if _ID.fullmatch(watch_id) else None
    if watch is None:
        raise not_found("No such watch.")
    return watch


def _field_of(message: str) -> str:
    for name in ("query", "name", "kind", "criteria", "sites", "every", "at", "alerts"):
        if message.startswith(name) or f" {name} " in f" {message} ":
            return name
    for name in ("currency", "condition", "radius_km", "max_price", "date_from", "date_to"):
        if name in message:
            return f"criteria.{name}"
    for name in ("drop_percent", "below"):
        if name in message:
            return f"alerts.{name}"
    return "sites"


@router.get("/watches")
async def list_watches(request: Request, _me: AppDevice) -> Response:
    runner = _runner(request)
    return respond(
        request,
        {
            "watches": [summary_json(w) for w in runner.store.watches],
            "sites": runner.sources.catalog(),
            "limits": {
                "watches": MAX_WATCHES,
                "sites": MAX_SOURCES,
                "every": list(EVERY),
                "search_every_min": f"{SEARCH_EVERY_MIN} hours",
                "calls_per_run": runner.calls_per_run,
                "calls_per_month": runner.calls_per_month,
            },
        },
    )


@router.post("/watches")
async def create_watch(request: Request, me: AppDevice) -> Response:
    runner = _runner(request)
    body = await read_json(request, BODY_LIMIT)

    async def create() -> tuple[int, object]:
        try:
            watch = runner.store.add(spec_from(body))
        except ValueError as exc:
            if "at most" in str(exc) and "watches" in str(exc):
                raise HubError(409, "too_many", str(exc)) from exc
            raise invalid(_field_of(str(exc)), str(exc)) from exc
        log.info("Watch %s made from %s", watch["id"], me.id)
        return 201, {"watch": detail_json(watch, runner.sources)}

    return await idempotent(request, me.id, create, body)


@router.get("/watches/{watch_id}")
async def get_watch(watch_id: str, request: Request, _me: AppDevice) -> Response:
    runner = _runner(request)
    return respond(request, {"watch": detail_json(_watch(runner, watch_id), runner.sources)})


@router.patch("/watches/{watch_id}")
async def change_watch(watch_id: str, request: Request, me: AppDevice) -> Response:
    """Fields left out stay; ``paused`` alone pauses or resumes."""
    runner = _runner(request)
    watch = _watch(runner, watch_id)
    body = await read_json(request, BODY_LIMIT)
    paused = body.pop("paused", None)
    if paused is not None and not isinstance(paused, bool):
        raise invalid("paused", "paused must be true or false.")
    if body:
        try:
            runner.store.update(watch, spec_from(body, spec_of(watch)))
        except ValueError as exc:
            raise invalid(_field_of(str(exc)), str(exc)) from exc
    if paused is not None and paused != watch["paused"]:
        runner.store.pause(watch, paused)
    log.info("Watch %s changed by %s", watch_id, me.id)
    return respond(request, {"watch": detail_json(watch, runner.sources)})


@router.delete("/watches/{watch_id}")
async def delete_watch(watch_id: str, request: Request, me: AppDevice) -> Response:
    """Gone for good, with its offers; one gone already answers 204 too."""
    runner = _runner(request)
    if _ID.fullmatch(watch_id) and runner.store.delete(watch_id):
        log.info("Watch %s deleted by %s", watch_id, me.id)
    return no_content()


@router.post("/watches/{watch_id}/seen")
async def seen_watch(watch_id: str, request: Request, _me: AppDevice) -> Response:
    """The user looked at its offers: none is new any more."""
    runner = _runner(request)
    watch = _watch(runner, watch_id)
    runner.store.seen(watch)
    return respond(request, {"watch": summary_json(watch)})
