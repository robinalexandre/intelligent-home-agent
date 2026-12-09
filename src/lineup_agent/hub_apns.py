"""Apple Push Notification service, token-based (docs/hub-api.md §11): an ES256 provider
token signed with the team's ``.p8`` key, and HTTP/2 requests to Apple's gateway.

Apple wants the provider token reused: it is signed again every 50 minutes (Apple refuses
one older than an hour and throttles one renewed more than every 20 minutes), and at once
when Apple answers that it expired. A token Apple calls invalid (a wrong key or team) is
not signed again: that would only get it throttled.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import httpx

if TYPE_CHECKING:
    from cryptography.hazmat.primitives.asymmetric import ec

log = logging.getLogger(__name__)

HOSTS = {
    "production": "https://api.push.apple.com",
    "sandbox": "https://api.sandbox.push.apple.com",
}
TOKEN_LIFETIME_SECONDS = 50 * 60
TIMEOUT_SECONDS = 10.0
# Apple's own limit on a notification's payload.
MAX_PAYLOAD_BYTES = 4096
# The answers that say the device token will never work again: it is forgotten.
GONE_REASONS = frozenset({"BadDeviceToken", "Unregistered", "DeviceTokenNotForTopic"})
_EXPIRED = "ExpiredProviderToken"
# A transient failure is tried once more after this many seconds.
RETRY_DELAY_SECONDS = 1.0
_DEVICE_PATH = re.compile(r"/3/device/[^\s\"'?#]+")


def _without_device_token(value: Any) -> Any:
    text = str(value)
    return _DEVICE_PATH.sub("/3/device/<token>", text) if "/3/device/" in text else value


class _HideDeviceTokens(logging.Filter):
    """httpx logs each request's URL at INFO, and an APNs URL ends with the device token:
    it is masked, whatever level httpx's logger is set to."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = _without_device_token(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(_without_device_token(arg) for arg in record.args)
        return True


logging.getLogger("httpx").addFilter(_HideDeviceTokens())


class ApnsKeyError(ValueError):
    """The ``HUB_APNS_KEY`` setting holds no usable P-256 private key."""


def load_key(value: str) -> ec.EllipticCurvePrivateKey:
    """The ``.p8`` key: its PEM text as base64 on one line (``HUB_APNS_KEY``), or the PEM
    text itself."""
    # Imported here: only HUB_PUSH=direct needs it (the "hub" extra).
    from cryptography.exceptions import UnsupportedAlgorithm
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    text = value.strip()
    if not text.startswith("-----BEGIN"):
        try:
            text = base64.b64decode(text, validate=True).decode()
        except (binascii.Error, UnicodeDecodeError) as exc:
            raise ApnsKeyError("HUB_APNS_KEY is neither a PEM key nor its base64.") from exc
    try:
        key = serialization.load_pem_private_key(text.encode(), password=None)
    except (ValueError, TypeError, UnsupportedAlgorithm) as exc:
        raise ApnsKeyError("HUB_APNS_KEY is not a readable private key.") from exc
    if not isinstance(key, ec.EllipticCurvePrivateKey) or key.curve.name != "secp256r1":
        raise ApnsKeyError("HUB_APNS_KEY is not an APNs key (P-256).")
    return key


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def provider_token(key: ec.EllipticCurvePrivateKey, key_id: str, team_id: str, at: int) -> str:
    """A JWT signed with ES256: JOSE wants the raw ``r || s`` pair, not the DER signature
    the library returns."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

    header = _b64url(json.dumps({"alg": "ES256", "kid": key_id}, separators=(",", ":")).encode())
    claims = _b64url(json.dumps({"iss": team_id, "iat": at}, separators=(",", ":")).encode())
    signing_input = f"{header}.{claims}".encode()
    r, s = decode_dss_signature(key.sign(signing_input, ec.ECDSA(hashes.SHA256())))
    signature = r.to_bytes(32, "big") + s.to_bytes(32, "big")
    return f"{header}.{claims}.{_b64url(signature)}"


@dataclass(frozen=True, slots=True)
class ApnsConfig:
    key: ec.EllipticCurvePrivateKey
    key_id: str
    team_id: str
    bundle_id: str


@dataclass(frozen=True, slots=True)
class Push:
    """One notification for one device."""

    token: str
    environment: str
    payload: dict[str, Any]
    push_type: str = "alert"
    priority: int = 10
    collapse_id: str | None = None
    expiration: int = 0


@dataclass(frozen=True, slots=True)
class ApnsResult:
    status: int
    reason: str | None = None
    apns_id: str | None = None

    @property
    def ok(self) -> bool:
        return self.status == 200

    @property
    def gone(self) -> bool:
        """The device token is dead: Apple will never deliver to it again."""
        return self.status == 410 or (self.status == 400 and self.reason in GONE_REASONS)

    @property
    def transient(self) -> bool:
        """No answer, throttled or Apple's own failure: worth one more try."""
        return self.status in (0, 429) or self.status >= 500


class ApnsClient:
    def __init__(
        self,
        config: ApnsConfig,
        http: httpx.AsyncClient,
        clock: Callable[[], float] = time.time,
        retry_delay: float = RETRY_DELAY_SECONDS,
    ) -> None:
        self.config = config
        self._http = http
        self._clock = clock
        self.retry_delay = retry_delay
        self._token: str | None = None
        self._token_at = 0.0

    @property
    def topic(self) -> str:
        return self.config.bundle_id

    def _bearer(self, renew: bool = False) -> str:
        now = self._clock()
        if renew or self._token is None or now - self._token_at >= TOKEN_LIFETIME_SECONDS:
            config = self.config
            self._token = provider_token(config.key, config.key_id, config.team_id, int(now))
            self._token_at = now
        return self._token

    async def send(self, push: Push) -> ApnsResult:
        """Sends one notification. A provider token Apple says expired is signed again
        once; no answer, a 429 or a 5xx is tried once more after ``retry_delay``. A
        transport error is an ``ApnsResult`` with status 0, never an exception."""
        host = HOSTS.get(push.environment)
        if host is None:
            return ApnsResult(0, "UnknownEnvironment")
        result = await self._post(host, push, renew=False)
        if result.status == 403 and result.reason == _EXPIRED:
            result = await self._post(host, push, renew=True)
        if result.transient:
            await asyncio.sleep(self.retry_delay)
            result = await self._post(host, push, renew=False)
        return result

    async def _post(self, host: str, push: Push, renew: bool) -> ApnsResult:
        headers = {
            "authorization": f"bearer {self._bearer(renew)}",
            "apns-topic": self.topic,
            "apns-push-type": push.push_type,
            "apns-priority": str(push.priority),
            "apns-expiration": str(push.expiration),
        }
        if push.collapse_id:
            headers["apns-collapse-id"] = push.collapse_id
        body = json.dumps(push.payload, ensure_ascii=False, separators=(",", ":")).encode()
        try:
            answer = await self._http.post(
                f"{host}/3/device/{push.token}", content=body, headers=headers
            )
        except httpx.HTTPError as exc:
            log.warning("APNs did not answer: %s", type(exc).__name__)
            return ApnsResult(0, type(exc).__name__)
        reason = None
        if answer.status_code != 200:
            try:
                reason = answer.json().get("reason")
            except (ValueError, AttributeError):
                reason = None
        return ApnsResult(answer.status_code, reason, answer.headers.get("apns-id"))

    async def aclose(self) -> None:
        await self._http.aclose()


def build_apns(
    key: str | None, key_id: str | None, team_id: str | None, bundle_id: str | None
) -> ApnsClient | None:
    """The client when all four settings are there and the key loads; None otherwise, so
    the push routes answer 503 and nothing is sent. A broken key is logged, never fatal."""
    settings = {
        "HUB_APNS_KEY": key,
        "HUB_APNS_KEY_ID": key_id,
        "HUB_APNS_TEAM_ID": team_id,
        "HUB_APNS_BUNDLE_ID": bundle_id,
    }
    missing = [name for name, value in settings.items() if not (value and value.strip())]
    if missing:
        # None set is a choice; only some set is a setup left half done.
        if len(missing) < len(settings):
            log.error("Hub push notifications off: %s missing", ", ".join(missing))
        return None
    try:
        loaded = load_key(key)
    except ImportError:
        log.error("Hub push notifications off: HUB_PUSH=direct needs the hub extra.")
        return None
    except ApnsKeyError as exc:
        log.error("Hub push notifications off: %s", exc)
        return None
    try:
        http = httpx.AsyncClient(http2=True, timeout=TIMEOUT_SECONDS)
    except ImportError:
        log.error("Hub push notifications off: HTTP/2 needs the h2 package (httpx[http2]).")
        return None
    return ApnsClient(ApnsConfig(loaded, key_id.strip(), team_id.strip(), bundle_id.strip()), http)
