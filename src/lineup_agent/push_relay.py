"""The push relay server (docs/relay.md, docs/hub-api.md §11.4): hubs that run without an
APNs key of their own (``HUB_PUSH=relay``) send their pushes here, and the relay signs
them with the published app's APNs key, the only one Apple accepts for that app. Only
whoever publishes the app runs one; it is a service of its own (``relay/compose.yml``),
independent of any agent:

    uvicorn --factory lineup_agent.push_relay:create_app --port 8010

A hub registers itself (no account) and gets a secret, of which only the SHA-256 is kept.
The relay accepts a small fixed payload, so it carries short alert text at most and never
a hub's data; it keeps nothing about a push, and logs device tokens only as hash prefixes.
"""

from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import logging
import math
import re
import secrets
import sqlite3
import sys
import threading
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import APIRouter, FastAPI, Request, Response
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from lineup_agent.hub import (
    HubError,
    RateLimiter,
    _bearer,
    _client,
    _on_hub_error,
    choice_field,
    invalid,
    no_content,
    not_found,
    read_json,
    respond,
    text_field,
    unauthorized,
)
from lineup_agent.hub_apns import MAX_PAYLOAD_BYTES, ApnsClient, ApnsResult, Push, build_apns
from lineup_agent.hub_store import digest, iso

log = logging.getLogger(__name__)

RELAY_ROUTE = "/relay/v1"
SECRET_PREFIX = "relay_"  # noqa: S105 - the visible prefix of a hub's secret, not a secret
_SECRET = re.compile(rf"{SECRET_PREFIX}[A-Za-z0-9_-]{{43}}")
_DEVICE_TOKEN = re.compile(r"(?:[0-9a-f]{2}){16,100}")
NAME_LIMIT = 60
TEXT_LIMIT = 200
REF_LIMIT = 200
BADGE_LIMIT = 99_999
BODY_LIMIT = 8 * 1024
DAY_SECONDS = 24 * 3600.0
MINUTE_SECONDS = 60.0
# The categories Lineup registers for remote pushes (NotificationCatalog.swift), the keys of
# hub_push.LEVELS, and its ENVIRONMENTS: copied, as the relay runs without the agent's
# modules (a test keeps them the same).
CATEGORIES = frozenset(
    {
        "pr.attention",
        "pr.comment",
        "pr.ready",
        "pr.final",
        "review.requested",
        "run.failed",
        "deploy.waiting",
        "issue.updated",
        "handoff.new",
        "handoff.needs_you",
        "handoff.done",
        "reminder.due",
        "meal.estimated",
        "chat.reply",
        "chat.proposal",
        "session.prompt",
    }
)
ENVIRONMENTS = ("sandbox", "production")
APS_KEYS = frozenset(
    {"alert", "content-available", "badge", "sound", "category", "mutable-content"}
)
ALERT_KEYS = frozenset({"title", "body"})
PAYLOAD_KEYS = frozenset({"aps", "ref"})
BODY_KEYS = frozenset({"device_token", "environment", "payload"})

_SCHEMA = """
CREATE TABLE IF NOT EXISTS hubs (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    secret_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    last_push_on TEXT
);
CREATE TABLE IF NOT EXISTS devices (
    token_hash TEXT PRIMARY KEY,
    hub_id TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS devices_hub ON devices (hub_id);
"""
# A hub serves one household: this many device tokens at most.
DEVICES_PER_HUB = 100
# A hub that holds no device is deleted once it has not pushed this long after registering,
# and once its last push that Apple took is this old: registrations no phone uses (a test
# run, a demo) do not fill the cap. A hub that holds a device is never deleted by itself.
UNUSED_HUB_LIFETIME = timedelta(days=7)
IDLE_HUB_LIFETIME = timedelta(days=30)
EXPIRE_EVERY_SECONDS = 60.0
# A hub's device-token claims lapse when it has pushed nothing this long.
CLAIM_LIFETIME = timedelta(days=30)
_EVERYONE = "*"


def token_ref(token: str) -> str:
    """A device token as the log shows it: enough to tell two apart, never the token."""
    return hashlib.sha256(token.encode()).hexdigest()[:12]


@dataclass(frozen=True, slots=True)
class RelayHub:
    id: str
    name: str
    created_at: str
    last_push_on: str | None = None

    def as_json(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "created_at": self.created_at}


class RelayStore:
    """The registered hubs, in ``<RELAY_DIR>/relay.sqlite``."""

    def __init__(self, db_file: Path, now: Callable[[], datetime] | None = None) -> None:
        self.now = now or (lambda: datetime.now(UTC))
        self._lock = threading.Lock()
        db_file.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(db_file, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(_SCHEMA)
        self._expired_at = -EXPIRE_EVERY_SECONDS

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _expire(self) -> None:
        """Deletes the hubs that hold no device and either never pushed within
        ``UNUSED_HUB_LIFETIME`` or last pushed more than ``IDLE_HUB_LIFETIME`` ago. Called
        with the lock held, inside a transaction."""
        now = self.now()
        unused = iso(now - UNUSED_HUB_LIFETIME)
        idle_day = (now - IDLE_HUB_LIFETIME).date().isoformat()
        idle = iso(now - IDLE_HUB_LIFETIME)
        gone = self._db.execute(
            "DELETE FROM hubs WHERE NOT EXISTS (SELECT 1 FROM devices WHERE hub_id = hubs.id) "
            "AND ((last_push_on IS NULL AND created_at < ?) "
            "OR (last_push_on IS NOT NULL AND last_push_on < ? AND created_at < ?))",
            (unused, idle_day, idle),
        ).rowcount
        if gone:
            log.info("Push relay: %d hubs with no device and no recent push deleted", gone)
        self._expired_at = time.monotonic()

    def expire(self) -> None:
        with self._lock, self._db:
            self._expire()

    def register(self, name: str, cap: int) -> tuple[RelayHub, str] | None:
        """A new hub and its secret, or None when ``cap`` hubs are registered already."""
        secret = SECRET_PREFIX + secrets.token_urlsafe(32)
        hub = RelayHub("h_" + secrets.token_hex(8), name, iso(self.now()))
        with self._lock, self._db:
            self._expire()
            if self._db.execute("SELECT COUNT(*) FROM hubs").fetchone()[0] >= cap:
                return None
            self._db.execute(
                "INSERT INTO hubs (id, name, secret_hash, created_at) VALUES (?, ?, ?, ?)",
                (hub.id, hub.name, digest(secret), hub.created_at),
            )
        return hub, secret

    def authenticate(self, secret: str) -> RelayHub | None:
        if time.monotonic() - self._expired_at >= EXPIRE_EVERY_SECONDS:
            self.expire()
        with self._lock:
            row = self._db.execute(
                "SELECT id, name, created_at, last_push_on FROM hubs WHERE secret_hash = ?",
                (digest(secret),),
            ).fetchone()
        return RelayHub(*row) if row else None

    def touch(self, hub_id: str) -> None:
        """Notes the day of the hub's last push, so a hub long silent can be told apart."""
        day = self.now().date().isoformat()
        with self._lock, self._db:
            self._db.execute(
                "UPDATE hubs SET last_push_on = ? WHERE id = ? AND last_push_on IS NOT ?",
                (day, hub_id, day),
            )

    def delete(self, hub_id: str) -> bool:
        with self._lock, self._db:
            self._db.execute("DELETE FROM devices WHERE hub_id = ?", (hub_id,))
            return self._db.execute("DELETE FROM hubs WHERE id = ?", (hub_id,)).rowcount > 0

    # --- Device tokens: each belongs to the first hub that claimed it -----------------

    def claim(self, hub_id: str, token: str) -> str:
        """``created``, ``owned`` (by this hub already), ``taken`` (by another) or
        ``full`` (the hub holds ``DEVICES_PER_HUB``). Only the token's hash is kept.

        Another hub's claim lapses once that hub has pushed nothing at all for
        ``CLAIM_LIFETIME``: a hub that took a token first cannot hold it from its real hub
        for good, while a live hub keeps all its claims."""
        token_hash = digest(token)
        now = self.now()
        with self._lock, self._db:
            row = self._db.execute(
                "SELECT devices.hub_id, "
                "COALESCE(hubs.last_push_on, substr(hubs.created_at, 1, 10)) "
                "FROM devices LEFT JOIN hubs ON hubs.id = devices.hub_id "
                "WHERE devices.token_hash = ?",
                (token_hash,),
            ).fetchone()
            if row is not None:
                if row[0] == hub_id:
                    return "owned"
                active_on = row[1] or ""
                if active_on >= (now - CLAIM_LIFETIME).date().isoformat():
                    return "taken"
            held = self._db.execute(
                "SELECT COUNT(*) FROM devices WHERE hub_id = ?", (hub_id,)
            ).fetchone()[0]
            if held >= DEVICES_PER_HUB:
                return "full"
            self._db.execute(
                "INSERT OR REPLACE INTO devices (token_hash, hub_id, created_at) VALUES (?, ?, ?)",
                (token_hash, hub_id, iso(now)),
            )
        return "created"

    def owns(self, hub_id: str, token: str) -> bool:
        with self._lock:
            row = self._db.execute(
                "SELECT 1 FROM devices WHERE token_hash = ? AND hub_id = ?",
                (digest(token), hub_id),
            ).fetchone()
        return row is not None

    def release(self, hub_id: str, token: str) -> bool:
        with self._lock, self._db:
            return (
                self._db.execute(
                    "DELETE FROM devices WHERE token_hash = ? AND hub_id = ?",
                    (digest(token), hub_id),
                ).rowcount
                > 0
            )

    def hubs(self) -> list[RelayHub]:
        with self._lock:
            rows = self._db.execute(
                "SELECT id, name, created_at, last_push_on FROM hubs ORDER BY created_at"
            ).fetchall()
        return [RelayHub(*row) for row in rows]


@dataclass(frozen=True, slots=True)
class Limits:
    max_hubs: int = 1000
    registrations_per_day: int = 5
    registrations_per_day_network: int = 10
    registrations_per_day_total: int = 100
    pushes_per_minute: int = 60
    pushes_per_day: int = 2000


class PushRelay:
    def __init__(
        self,
        store: RelayStore,
        apns: ApnsClient | None,
        limits: Limits | None = None,
        clock: Callable[[], float] = time.monotonic,
        own_token: Callable[[str], bool] = lambda token: False,
    ) -> None:
        self.store = store
        self.apns = apns
        # Whether a device token belongs to a device paired with this server's own hub:
        # no relayed hub may push to it.
        self.own_token = own_token
        self.limits = limits or Limits()
        self.registrations = RateLimiter(self.limits.registrations_per_day, DAY_SECONDS, clock)
        self.network_registrations = RateLimiter(
            self.limits.registrations_per_day_network, DAY_SECONDS, clock
        )
        # Every address together: what bounds a caller spread over many networks.
        self.all_registrations = RateLimiter(
            self.limits.registrations_per_day_total, DAY_SECONDS, clock
        )
        self._all_spent_quiet_until = -math.inf
        self.minute = RateLimiter(self.limits.pushes_per_minute, MINUTE_SECONDS, clock)
        self.day = RateLimiter(self.limits.pushes_per_day, DAY_SECONDS, clock)

    def registration_budget(self, host: str, *, spend: bool) -> None:
        """Raises 429 when the day of the address, of its network or of every address is
        full; else spends one registration in each when ``spend``."""
        key, network = budget_key(host), network_key(host)
        if wait := self.registrations.wait(key, spend=False):
            raise _rate_limited(wait, TOO_MANY_REGISTRATIONS)
        if wait := self.network_registrations.wait(network, spend=False):
            raise _rate_limited(wait, "Too many hubs registered from this network today.")
        if wait := self.all_registrations.wait(_EVERYONE, spend=False):
            now = self.all_registrations.clock()
            if now >= self._all_spent_quiet_until:
                self._all_spent_quiet_until = now + wait
                log.warning(
                    "Push relay: the day's %d registrations are spent (logged once until "
                    "the window frees one)",
                    self.limits.registrations_per_day_total,
                )
            raise _rate_limited(wait, "This relay takes no more hubs today.")
        if spend:
            self.registrations.wait(key)
            self.network_registrations.wait(network)
            self.all_registrations.wait(_EVERYONE)

    def push_budget(self, hub_id: str, *, spend: bool) -> None:
        """Raises 429 when either of the hub's windows is full; else spends one push in both
        when ``spend``."""
        wait = max(
            self.minute.wait(hub_id, spend=False),
            self.day.wait(hub_id, spend=False),
        )
        if wait:
            raise _rate_limited(wait, "Too many pushes from this hub: try again later.")
        if spend:
            self.minute.wait(hub_id)
            self.day.wait(hub_id)


TOO_MANY_REGISTRATIONS = "Too many hubs registered from this address today."


def budget_key(host: str, v4_prefix: int = 32, v6_prefix: int = 48) -> str:
    """Who a registration limit counts. By default an IPv4 address, or an IPv6 caller's
    /48, the block a single site is usually given (a /64 is cheap to multiply)."""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return host
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    if isinstance(address, ipaddress.IPv6Address):
        return str(ipaddress.IPv6Network((address.packed, v6_prefix), strict=False))
    if v4_prefix == 32:
        return str(address)
    return str(ipaddress.IPv4Network((address.packed, v4_prefix), strict=False))


def network_key(host: str) -> str:
    """The wider network a caller sits in (an IPv4 /24, an IPv6 /32): many addresses of
    one provider or host share one registration budget."""
    return budget_key(host, 24, 32)


def _rate_limited(wait: int, detail: str) -> HubError:
    return HubError(429, "rate_limited", detail, headers={"Retry-After": str(wait)})


# --- The payload a hub may send --------------------------------------------------------------


def _is_one(value: Any) -> bool:
    return type(value) is int and value == 1


def _text(value: Any, field: str, limit: int) -> str:
    if not isinstance(value, str):
        raise invalid(field, f"{field} must be a string.")
    if len(value) > limit:
        raise invalid(field, f"{field} is too long (at most {limit} characters).")
    return value


def _alert(value: Any) -> dict[str, str]:
    field = "payload.aps.alert"
    if not isinstance(value, dict):
        raise invalid(field, "alert is an object with title and body.")
    if set(value) - ALERT_KEYS:
        raise invalid(field, "alert may hold only title and body.")
    alert = {key: _text(text, f"{field}.{key}", TEXT_LIMIT) for key, text in value.items()}
    if not any(text.strip() for text in alert.values()):
        raise invalid(field, "alert needs a title or a body.")
    return alert


def relay_payload(value: Any) -> dict[str, Any]:
    """The payload as Apple will get it, or 422 for anything beyond the relay's small set."""
    if not isinstance(value, dict):
        raise invalid("payload", "payload is an object with aps and, optionally, ref.")
    if set(value) - PAYLOAD_KEYS:
        raise invalid("payload", "payload may hold only aps and ref.")
    aps = value.get("aps")
    if not isinstance(aps, dict):
        raise invalid("payload.aps", "payload.aps is required and is an object.")
    if set(aps) - APS_KEYS:
        raise invalid(
            "payload.aps",
            "aps may hold only alert, content-available, badge, sound, category and "
            "mutable-content.",
        )
    out: dict[str, Any] = {}
    if "alert" in aps:
        out["alert"] = _alert(aps["alert"])
    if "content-available" in aps:
        if not _is_one(aps["content-available"]):
            raise invalid("payload.aps.content-available", "content-available is 1.")
        out["content-available"] = 1
    if not out:
        raise invalid("payload.aps", "aps needs alert or content-available.")
    if "badge" in aps:
        badge = aps["badge"]
        if type(badge) is not int or not 0 <= badge <= BADGE_LIMIT:
            raise invalid("payload.aps.badge", f"badge is a whole number, 0 to {BADGE_LIMIT}.")
        out["badge"] = badge
    if "sound" in aps:
        if aps["sound"] != "default":
            raise invalid("payload.aps.sound", "sound is default.")
        if "alert" not in out:
            raise invalid("payload.aps.sound", "sound needs an alert.")
        out["sound"] = "default"
    if "category" in aps:
        if aps["category"] not in CATEGORIES:
            raise invalid("payload.aps.category", "category is not one Lineup knows.")
        out["category"] = aps["category"]
    if "mutable-content" in aps:
        if not _is_one(aps["mutable-content"]):
            raise invalid("payload.aps.mutable-content", "mutable-content is 1.")
        out["mutable-content"] = 1
    # Set by the relay on every alert, whatever the hub sent: Lineup's Notification Service
    # Extension, which drops another hub's push, runs only for a mutable alert.
    if "alert" in out:
        out["mutable-content"] = 1
    payload: dict[str, Any] = {"aps": out}
    if "ref" in value:
        ref = _text(value["ref"], "payload.ref", REF_LIMIT)
        if not ref.strip():
            raise invalid("payload.ref", "ref is not blank.")
        payload["ref"] = ref
    return payload


def device_token(body: dict[str, Any]) -> str:
    token = body.get("device_token")
    if not isinstance(token, str) or not _DEVICE_TOKEN.fullmatch(token.strip().lower()):
        raise invalid("device_token", "device_token is the device token in hexadecimal.")
    return token.strip().lower()


def relay_push(body: dict[str, Any], now: float) -> Push:
    """An alert is kept by Apple for a day while the device is offline; a silent or
    badge-only push for an hour, at the low priority Apple wants for them."""
    if set(body) - BODY_KEYS:
        raise invalid("body", "The body holds only device_token, environment and payload.")
    token = device_token(body)
    environment = choice_field(body, "environment", ENVIRONMENTS)
    payload = relay_payload(body.get("payload"))
    size = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode())
    if size > MAX_PAYLOAD_BYTES:
        raise invalid("payload", f"payload is over Apple's {MAX_PAYLOAD_BYTES} bytes.")
    aps = payload["aps"]
    if "alert" in aps:
        push_type, priority, keep = "alert", 10, DAY_SECONDS
    elif "badge" in aps:
        push_type, priority, keep = "alert", 5, 3600.0
    else:
        push_type, priority, keep = "background", 5, 3600.0
    return Push(
        token=token,
        environment=environment,
        payload=payload,
        push_type=push_type,
        priority=priority,
        expiration=int(now + keep),
    )


def _answer(request: Request, result: ApnsResult) -> Response:
    """Apple's answer, for the hub: a device gone is 410 so it drops the token; a refusal
    of the push itself is 422; the relay's own trouble with Apple is 502."""
    extra = {"reason": result.reason}
    if result.ok:
        return respond(request, {"apns_id": result.apns_id})
    if result.gone:
        raise HubError(
            410, "device_gone", "Apple will not deliver to this device token again.", extra=extra
        )
    if result.status == 429:
        raise HubError(
            429,
            "rate_limited",
            "Apple throttles pushes to this device.",
            headers={"Retry-After": "60"},
            extra=extra,
        )
    if result.status in (400, 413):
        raise HubError(422, "apns_refused", "Apple refused this push.", extra=extra)
    raise HubError(502, "upstream", "Apple did not take this push.", extra=extra)


# --- Routes ------------------------------------------------------------------------------

router = APIRouter(prefix=RELAY_ROUTE, include_in_schema=False)


def _relay(request: Request) -> PushRelay:
    relay: PushRelay | None = getattr(request.app.state, "push_relay", None)
    if relay is None:
        raise not_found()
    return relay


def _hub(request: Request, relay: PushRelay) -> RelayHub:
    secret = _bearer(request)
    hub = relay.store.authenticate(secret) if secret and _SECRET.fullmatch(secret) else None
    if hub is None:
        raise unauthorized("Missing or unknown hub secret.")
    return hub


@router.post("/hubs")
async def register_hub(request: Request) -> Response:
    """Not idempotent on purpose, like a pairing code: a replay would need the secret kept
    in clear."""
    relay = _relay(request)
    client = _client(request)
    relay.registration_budget(client, spend=False)
    body = await read_json(request)
    name = text_field(body, "name", NAME_LIMIT, required=True) or ""
    # Spent only now, so a malformed request costs nothing; checked again, as other
    # requests may have spent the budget while this body was read.
    relay.registration_budget(client, spend=True)
    registered = relay.store.register(name, relay.limits.max_hubs)
    if registered is None:
        log.warning("Push relay: registration refused, %d hubs already", relay.limits.max_hubs)
        raise HubError(409, "too_many", "This relay takes no more hubs.")
    hub, secret = registered
    log.info("Push relay: hub %s registered from %s", hub.id, client)
    return respond(request, {"hub": hub.as_json(), "secret": secret}, 201)


@router.delete("/hubs/me")
async def delete_hub(request: Request) -> Response:
    relay = _relay(request)
    hub = _hub(request, relay)
    relay.store.delete(hub.id)
    log.info("Push relay: hub %s deleted itself", hub.id)
    return no_content()


TAKEN = "This device token is registered by another hub."


@router.post("/devices")
async def claim_device(request: Request) -> Response:
    """A token belongs to the first hub that claims it, until that hub releases it or
    pushes nothing for 30 days: no other hub can push to it meanwhile. The token is
    the one secret here, so it travels in bodies, never in a path an access log would
    keep."""
    relay = _relay(request)
    hub = _hub(request, relay)
    token = device_token(await read_json(request))
    device = token_ref(token)
    if relay.own_token(token):
        log.warning("Push relay: hub %s claimed %s, a device of this server", hub.id, device)
        raise HubError(409, "taken", TAKEN)
    claimed = relay.store.claim(hub.id, token)
    if claimed == "taken":
        log.warning("Push relay: hub %s claimed %s, another hub's device", hub.id, device)
        raise HubError(409, "taken", TAKEN)
    if claimed == "full":
        raise HubError(409, "too_many", f"A hub registers {DEVICES_PER_HUB} devices at most.")
    if claimed == "created":
        log.info("Push relay: hub %s registered device %s", hub.id, device)
    return respond(request, {"device": device}, 201 if claimed == "created" else 200)


@router.delete("/devices")
async def release_device(request: Request) -> Response:
    relay = _relay(request)
    hub = _hub(request, relay)
    token = device_token(await read_json(request))
    if not relay.store.release(hub.id, token):
        raise not_found("This hub has not registered this device token.")
    log.info("Push relay: hub %s removed device %s", hub.id, token_ref(token))
    return no_content()


@router.post("/push")
async def send_push(request: Request) -> Response:
    relay = _relay(request)
    if relay.apns is None:
        raise HubError(503, "disabled", "This relay has no APNs key set up.")
    hub = _hub(request, relay)
    relay.push_budget(hub.id, spend=False)
    push = relay_push(await read_json(request, BODY_LIMIT), time.time())
    device = token_ref(push.token)
    if relay.own_token(push.token) or not relay.store.owns(hub.id, push.token):
        raise HubError(
            403, "forbidden", "Register this device token first (POST /relay/v1/devices)."
        )
    # Checked again: other requests may have spent the budget while this body was read.
    relay.push_budget(hub.id, spend=True)
    # Set by the relay, never by the hub: the app ignores a push from a hub it is not
    # paired with.
    push = replace(push, payload={**push.payload, "relay_hub": hub.id})
    try:
        result = await relay.apns.send(push)
    except Exception as exc:
        log.warning("Push relay: hub %s to %s failed: %s", hub.id, device, type(exc).__name__)
        raise HubError(502, "upstream", "Apple did not take this push.") from None
    if result.ok:
        # Only a push Apple took keeps the hub and its claims alive.
        relay.store.touch(hub.id)
    if result.gone:
        relay.store.release(hub.id, push.token)
    if result.ok:
        log.debug("Push relay: hub %s to %s (%s) sent", hub.id, device, push.environment)
    else:
        log.info(
            "Push relay: hub %s to %s (%s) refused: %s %s",
            hub.id,
            device,
            push.environment,
            result.status,
            result.reason or "",
        )
    return _answer(request, result)


def open_relay(
    app: FastAPI,
    enabled: bool,
    folder: str,
    apns: ApnsClient | None,
    limits: Limits,
    own_token: Callable[[str], bool] = lambda token: False,
) -> PushRelay | None:
    """The relay for the app's lifetime, or None (every route then answers 404)."""
    relay = None
    if enabled:
        store = RelayStore(Path(folder) / "relay.sqlite")
        relay = PushRelay(store, apns, limits, own_token=own_token)
    app.state.push_relay = relay
    if relay is not None:
        log.info(
            "Push relay: on%s", "" if apns is not None else ", but no APNs key: pushes answer 503"
        )
    return relay


# --- The service (relay/compose.yml, docs/relay.md) -----------------------------------------


class RelaySettings(BaseSettings):
    """The relay's own settings, all ``RELAY_*``: nothing of an agent's."""

    model_config = SettingsConfigDict(env_prefix="RELAY_", extra="ignore")

    # Where relay.sqlite is kept; a volume in Docker.
    dir: str = "data"
    # The published app's APNs key (its .p8, as PEM text or base64 on one line), its id,
    # the team's id and the app's bundle id. Without all four, pushes answer 503.
    apns_key: SecretStr | None = None
    apns_key_id: str | None = None
    apns_team_id: str | None = None
    apns_bundle_id: str | None = None
    max_hubs: int = Field(1000, ge=1)
    registrations_per_day: int = Field(5, ge=1)
    registrations_per_day_network: int = Field(10, ge=1)
    registrations_per_day_total: int = Field(100, ge=1)
    pushes_per_minute: int = Field(60, ge=1)
    pushes_per_day: int = Field(2000, ge=1)

    def limits(self) -> Limits:
        return Limits(
            max_hubs=self.max_hubs,
            registrations_per_day=self.registrations_per_day,
            registrations_per_day_network=self.registrations_per_day_network,
            registrations_per_day_total=self.registrations_per_day_total,
            pushes_per_minute=self.pushes_per_minute,
            pushes_per_day=self.pushes_per_day,
        )


def create_app(settings: RelaySettings | None = None) -> FastAPI:
    """The relay as an app of its own: its routes, ``/health``, and the Hub's error
    envelope. ``uvicorn --factory lineup_agent.push_relay:create_app``."""
    settings = settings or RelaySettings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        key = settings.apns_key.get_secret_value() if settings.apns_key else None
        apns = build_apns(key, settings.apns_key_id, settings.apns_team_id, settings.apns_bundle_id)
        relay = open_relay(app, True, settings.dir, apns, settings.limits())
        try:
            yield
        finally:
            if relay is not None:
                relay.store.close()
            if apns is not None:
                await apns.aclose()

    app = FastAPI(
        title="Lineup push relay",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_exception_handler(HubError, _on_hub_error)
    app.include_router(router)

    @app.get("/health", include_in_schema=False)
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


# --- The operator's command line (docs/relay.md) ---------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m lineup_agent.push_relay")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="the registered hubs")
    revoke = commands.add_parser("revoke", help="delete a hub: its secret stops working")
    revoke.add_argument("hub_id")
    args = parser.parse_args(argv)
    store = RelayStore(Path(RelaySettings().dir) / "relay.sqlite")
    try:
        if args.command == "list":
            for hub in store.hubs():
                print(f"{hub.id}\t{hub.created_at}\t{hub.last_push_on or '-'}\t{hub.name}")
            return 0
        if store.delete(args.hub_id):
            print(f"{args.hub_id} revoked")
            return 0
        print(f"No hub {args.hub_id}", file=sys.stderr)
        return 1
    finally:
        store.close()


if __name__ == "__main__":
    sys.exit(main())
