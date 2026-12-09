"""A feature's settings from the Lineup app (docs/hub-api.md §2.8): its Configure sheet,
what the user changes there, a test of the connection, and the server's restart when a
change waits for it. Over feature_settings.py (the schema, the checks, the files) and
hub_features.py (the switches).

Only an ``app`` device writes, as for the switches and the Accounts screen. A secret comes in
once and is never served, logged or echoed back: the sheet only says whether it is set, and
an error names the field, never its value.
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, FastAPI, Request, Response

from lineup_agent import feature_settings
from lineup_agent.feature_settings import Config, SettingError
from lineup_agent.hub import (
    ROUTE,
    AppDevice,
    HubError,
    RateLimiter,
    bad_request,
    not_found,
    read_json,
    request_language,
    respond,
)
from lineup_agent.hub_features import (
    BY_NAME,
    Feature,
    FeatureSwitches,
    _as_json,
    apply_settings,
    current_env,
    restart_available,
    switches,
)

log = logging.getLogger(__name__)

router = APIRouter(prefix=ROUTE, include_in_schema=False)

# Per device: a sheet saved a few times in a row is fine, a script trying keys is not.
WRITES = RateLimiter(30, 60.0)
TESTS = RateLimiter(10, 60.0)
RESTARTS = RateLimiter(2, 300.0)
RESTART_DELAY = 1.0


def _held(request: Request) -> FeatureSwitches:
    held = switches(request.app)
    if held is None:
        raise not_found("The hub is off on this server (HUB_ENABLED).")
    return held


def _feature(name: str) -> tuple[Feature, Config]:
    feature = BY_NAME.get(name)
    config = feature_settings.config_of(name)
    if feature is None or config is None:
        raise not_found("This feature has no settings to set here.")
    return feature, config


def _limited(limiter: RateLimiter, key: str) -> None:
    if wait := limiter.wait(key):
        raise HubError(
            429,
            "rate_limited",
            "Too many attempts: wait a little.",
            headers={"Retry-After": str(wait)},
        )


def _invalid(exc: SettingError) -> HubError:
    words = {lang: exc.text(lang) for lang in ("en", "fr", "es", "zh")}
    return HubError(422, "invalid", words["en"], field=exc.key, words=words)


def _not_available(feature: Feature, config: Config) -> HubError:
    from lineup_agent.hub_features import _NEEDS_EXTRA

    words = {lang: text.format(extra=config.extra) for lang, text in _NEEDS_EXTRA.items()}
    return HubError(409, "not_available", words["en"], words=words)


def _sheet(request: Request, held: FeatureSwitches, name: str, config: Config) -> dict[str, Any]:
    feature = BY_NAME[name]
    sheet = feature_settings.describe(
        name,
        config,
        current_env(request.app) or held.env,
        held.settings.keys(),
        request_language(request),
        feature.requires,
    )
    sheet["available"] = config.available()
    return sheet


def _values(body: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    values = body.get("values", {})
    remove = body.get("remove", [])
    if not isinstance(values, dict):
        raise bad_request("values must be an object of setting names.")
    if not isinstance(remove, list) or not all(isinstance(k, str) for k in remove):
        raise bad_request("remove must be a list of setting names.")
    return values, remove


@router.get("/features/{name}/settings")
async def read_settings(name: str, request: Request, me: AppDevice) -> Response:
    held = _held(request)
    _, config = _feature(name)
    return respond(request, {"settings": _sheet(request, held, name, config)})


@router.put("/features/{name}/settings")
async def change_settings(name: str, request: Request, me: AppDevice) -> Response:
    """Sets what the sheet sent, checked whole before anything is kept. A change that
    applies at once does so (``applies: live``); the others wait for the next start
    (``restart_needed``)."""
    held = _held(request)
    feature, config = _feature(name)
    _limited(WRITES, me.id)
    body = await read_json(request)
    values, remove = _values(body)
    if not config.available():
        raise _not_available(feature, config)
    try:
        changes = await feature_settings.check(config, held.env, values, remove)
    except SettingError as exc:
        raise _invalid(exc) from None
    if changes:
        keep(request, held, name, changes, me.id)
    return respond(request, answer(request, held, name))


def answer(request: Request, held: FeatureSwitches, name: str) -> dict[str, Any]:
    """The feature's state and its sheet, as a change answers them."""
    config = feature_settings.config_of(name)
    assert config is not None
    return {
        "feature": _as_json(request.app, BY_NAME[name], request_language(request)),
        "settings": _sheet(request, held, name, config),
    }


def keep(
    request: Request, held: FeatureSwitches, name: str, changes: dict[str, Any], by: str
) -> None:
    """Keeps checked ``changes`` of one feature's settings, applies them where the server
    knows how (else at the next start), and tells the other devices."""
    config = feature_settings.config_of(name)
    assert config is not None
    overrides = {**held.settings.overrides(), **changes}
    env, refused = feature_settings.validated(held.base, overrides)
    if refused is not None:
        raise _invalid(SettingError(refused, "invalid"))
    held.settings.update(changes, by)
    held.env = env
    applied = _apply(request.app, name, config, held, changes)
    if not applied:
        held.pending.add(name)
    log.info(
        "Settings of %s changed by %s: %s%s",
        name,
        by,
        ", ".join(sorted(attr.upper() for attr in changes)),
        "" if applied else " (at the next start)",
    )
    if (push := getattr(request.app.state, "hub_push", None)) is not None:
        push.refresh_devices({"features"}, [])


def _apply(
    app: FastAPI, name: str, config: Config, held: FeatureSwitches, changes: dict[str, Any]
) -> bool:
    """Applies the change at once where the server knows how; false when it waits for the
    next start."""
    if config.applies != "live":
        return False
    return apply_settings(app, name, changes)


@router.post("/features/{name}/test")
async def test_settings(name: str, request: Request, me: AppDevice) -> Response:
    """Tries the connection with the settings as they stand and what the sheet holds, not
    saved yet: ``{"ok", "message"}`` in the caller's language."""
    held = _held(request)
    feature, config = _feature(name)
    if config.test is None:
        raise not_found("This feature has no test.")
    _limited(TESTS, me.id)
    body = await read_json(request)
    values, _ = _values(body)
    if not config.available():
        raise _not_available(feature, config)
    try:
        changes = await feature_settings.check(config, held.env, values, [])
    except SettingError as exc:
        raise _invalid(exc) from None
    merged = feature_settings.merged(held.env, changes)
    network = getattr(request.app.state, "settings_network", None)
    result = await feature_settings.run_test(config, merged, network)
    secrets = held.settings.secret_texts() + [
        str(v) for v in changes.values() if isinstance(v, str) and len(v) >= 6
    ]
    message = feature_settings.redact(
        feature_settings.say(result.message, request_language(request)), secrets
    )
    log.info("Settings of %s tested by %s: %s", name, me.id, "ok" if result.ok else "failed")
    return respond(request, {"ok": result.ok, "message": message})


def _stop() -> None:
    os.kill(os.getpid(), signal.SIGTERM)


@router.post("/restart")
async def restart(request: Request, me: AppDevice) -> Response:
    """Stops the agent gracefully, as ``docker stop`` would, for Docker to start it again
    with every setting set in the app."""
    _held(request)
    if not restart_available(request.app):
        raise HubError(
            409,
            "not_available",
            "Nothing starts this server again by itself: restart it on the server.",
        )
    _limited(RESTARTS, me.id)
    log.warning("Restart asked from the app by %s", me.id)
    stop: Callable[[], None] = getattr(request.app.state, "restart", None) or _stop
    asyncio.get_running_loop().call_later(RESTART_DELAY, stop)
    return respond(request, {"restarting": True}, 202)
