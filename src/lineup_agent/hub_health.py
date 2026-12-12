"""What the Lineup app sends from Apple Health (docs/hub-api.md §29, docs/apple-health.md): the
samples the user allowed type by type, kept in ``HealthStore``, under device auth.

Sending a sample again overwrites it, so a retried upload, or one sent from two of the user's
devices, changes nothing. Nothing here logs a value, and the data never leaves this server.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from fastapi import APIRouter, Query, Request, Response

from lineup_agent.apple_health import (
    MAX_BATCH,
    QUANTITIES,
    STAGES,
    TYPES,
    HealthError,
    HealthStore,
    validate_batch,
    validate_ids,
)
from lineup_agent.hub import (
    ROUTE,
    AppDevice,
    HubError,
    invalid,
    no_content,
    not_found,
    read_json,
    respond,
)

# 500 samples of a few hundred bytes each, sent gzipped by the app.
BODY_LIMIT = 1_000_000

router = APIRouter(prefix=ROUTE, include_in_schema=False)


def _health(request: Request) -> HealthStore:
    store: HealthStore | None = getattr(request.app.state, "health", None)
    if store is None:
        raise not_found("Apple Health is off on this server (APPLE_HEALTH_ENABLED).")
    return store


def _invalid(exc: HealthError) -> HubError:
    return invalid(exc.field, str(exc))


def _instant(stamp: int | None) -> str | None:
    if stamp is None:
        return None
    return datetime.fromtimestamp(stamp, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@router.get("/health")
async def health_status(request: Request, me: AppDevice) -> Response:
    """The types this server takes and, for each, what it holds: how many samples and when
    the newest one ends, so the app resumes where the server stopped."""
    store = _health(request)
    held = await asyncio.to_thread(store.status)
    return respond(
        request,
        {
            "types": list(TYPES),
            "units": {kind: unit for kind, (unit, _, _) in QUANTITIES.items()},
            "sleep_stages": list(STAGES),
            "max_batch": MAX_BATCH,
            "held": {
                kind: {
                    "samples": info["samples"],
                    "latest_end": _instant(info["latest_end"]),
                    "received_at": _instant(info["received_at"]),
                }
                for kind, info in held.items()
            },
        },
    )


@router.post("/health/samples")
async def add_samples(request: Request, me: AppDevice) -> Response:
    """Keeps the samples under their ids. ``200`` whether they were new or sent before."""
    store = _health(request)
    body = await read_json(request, BODY_LIMIT)
    try:
        samples = validate_batch(body)
    except HealthError as exc:
        raise _invalid(exc) from exc
    stored = await asyncio.to_thread(store.upsert, samples)
    return respond(request, {"stored": stored})


@router.post("/health/deleted")
async def drop_samples(request: Request, me: AppDevice) -> Response:
    """Drops samples the user deleted in Apple Health; an id never sent is ignored."""
    store = _health(request)
    body = await read_json(request)
    try:
        ids = validate_ids(body)
    except HealthError as exc:
        raise _invalid(exc) from exc
    return respond(request, {"deleted": await asyncio.to_thread(store.delete, ids)})


@router.delete("/health")
async def forget(
    request: Request, me: AppDevice, types: str = Query("", description="comma separated")
) -> Response:
    """Forgets what Apple Health sent: every type, or those named (the user turned them off
    in the app). The data is gone for good."""
    store = _health(request)
    kinds: list[str] | None = None
    if types:
        kinds = [kind.strip() for kind in types.split(",")]
        unknown = [kind for kind in kinds if kind not in TYPES]
        if unknown:
            raise invalid("types", f"types must be among {', '.join(TYPES)}.")
    await asyncio.to_thread(store.clear, kinds)
    return no_content()
