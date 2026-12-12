"""The Hub API's base (docs/hub-api.md §1 and §2): device tokens and their kinds, pairing,
the device routes, the error envelope, conditional GETs, bounded (optionally gzipped)
JSON bodies and idempotent creation. The feature routes build on these helpers.
"""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import logging
import math
import re
import secrets
import time
import unicodedata
import zlib
from collections import deque
from collections.abc import AsyncIterator, Awaitable, Callable, Hashable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, Depends, FastAPI, Request, Response
from fastapi.exception_handlers import (
    http_exception_handler,
    request_validation_exception_handler,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import PlainTextResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from lineup_agent.hub_store import (
    CLIENTS,
    KINDS,
    PLATFORMS,
    TOKEN_PREFIX,
    Device,
    HubStore,
    iso,
)
from lineup_agent.i18n import LANGUAGES

log = logging.getLogger(__name__)

ROUTE = "/hub/v1"
# What an app may rely on, in GET /about (docs/compat.md): raised when a release adds what a
# client checks for before calling it; never lowered. A server that leaves it out is level 0
# (1.3.0 and before).
API_LEVEL = 7
# The machine name of an app device that has none (an iPhone): the ``from`` of the notes
# it writes, and who it is when a note says which machine it waits for.
APP_AUTHOR = "iphone"
# On every answer of the hub (docs/hub-api.md §1): nothing it serves is a page to frame,
# index or sniff.
HEADERS = {
    "Referrer-Policy": "no-referrer",
    "X-Robots-Tag": "noindex, nofollow, noarchive",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
}
DEFAULT_BODY_LIMIT = 32 * 1024
PAIR_ATTEMPTS = 5
# Wrong codes from every caller together, in the same window, past which the flood is
# logged (once a window). It changes no answer: what bounds a guesser spread over many
# addresses is each code's own lock (hub_store.CODE_FAILED_ATTEMPTS), and a valid code
# pairs until that lock.
PAIR_FLOOD_FAILURES = 20
PAIR_WINDOW_SECONDS = 60.0
_EVERYONE = "*"
# Who minted a pairing code with AGENT_API_TOKEN, where a device id goes otherwise.
AGENT = "agent"
NAME_LIMIT = 60
APP_VERSION_LIMIT = 40
# A fresh device's name until it is renamed (shown in the app's list of devices).
DEFAULT_NAMES = {"ios": "iPhone", "macos": "Mac", "windows": "Windows PC", "linux": "Linux"}
# Matched with fullmatch: `$` would also accept a trailing newline.
_TOKEN = re.compile(rf"{TOKEN_PREFIX}[A-Za-z0-9_-]{{43}}")
_DEVICE_ID = re.compile(r"d_[0-9a-f]{8}")
_MACHINE = re.compile(r"[a-z0-9][a-z0-9._-]{0,39}")
_IDEMPOTENCY_KEY = re.compile(r"[A-Za-z0-9._:-]{1,100}")
# The zero-width joiner builds emoji (families) and tag characters build subdivision flags
# (a black flag, tags, a cancel tag); every other control or format character (NUL, bidi
# overrides, zero-width spaces, tags outside a flag) is dropped.
_FLAG_TAGS = re.compile("\N{WAVING BLACK FLAG}[\U000e0020-\U000e007e]+\U000e007f")
_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "bad_request",
    413: "too_large",
    422: "invalid",
    429: "rate_limited",
    500: "internal",
    502: "upstream",
    503: "disabled",
}

router = APIRouter(prefix=ROUTE, include_in_schema=False)


# --- Responses and errors ----------------------------------------------------------------


def _headers(extra: dict[str, str] | None = None) -> dict[str, str]:
    return {**HEADERS, "Cache-Control": "no-store", **(extra or {})}


class HubError(Exception):
    """An error answered as ``{"detail", "code", "field"?}`` (API §1.1)."""

    def __init__(
        self,
        status: int,
        code: str,
        detail: str,
        *,
        field: str | None = None,
        headers: dict[str, str] | None = None,
        extra: dict[str, Any] | None = None,
        words: dict[str, str] | None = None,
    ) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail
        self.field = field
        self.headers = headers or {}
        self.extra = extra or {}
        # ``detail`` in each language, when the route has it; else hub_messages translates
        # the English one where it can.
        self.words = words


def invalid(field: str, detail: str) -> HubError:
    return HubError(422, "invalid", detail, field=field)


def bad_request(detail: str) -> HubError:
    return HubError(400, "bad_request", detail)


def not_found(detail: str = "Not found.") -> HubError:
    return HubError(404, "not_found", detail)


def unauthorized(detail: str = "Missing, unknown or revoked token.") -> HubError:
    return HubError(401, "unauthorized", detail, headers={"WWW-Authenticate": "Bearer"})


def too_large(limit: int) -> HubError:
    return HubError(413, "too_large", f"The body is over {limit} bytes.")


def _error(
    status: int,
    code: str,
    detail: str,
    field: str | None = None,
    headers: dict[str, str] | None = None,
    extra: dict[str, Any] | None = None,
) -> Response:
    content: dict[str, Any] = {"detail": detail, "code": code}
    if field is not None:
        content["field"] = field
    content.update(extra or {})
    return Response(
        json.dumps(content, ensure_ascii=False),
        status_code=status,
        media_type="application/json",
        headers=_headers(headers),
    )


def _in_hub(request: Request) -> bool:
    path = request.url.path
    return path == ROUTE or path.startswith(ROUTE + "/")


def request_language(request: Request, fallback: str | None = None) -> str:
    """``?lang=``, else the first of the caller's ``Accept-Language`` the server speaks,
    else ``fallback``, else the server's own."""
    asked = request.query_params.get("lang", "").strip().lower()
    if asked in LANGUAGES:
        return asked
    for part in request.headers.get("accept-language", "").split(","):
        tag = part.split(";")[0].strip().lower()[:2]
        if tag in LANGUAGES:
            return tag
    if fallback is not None:
        return fallback
    settings = getattr(request.app.state, "settings", None)
    return getattr(settings, "language", "en") or "en"


async def _on_hub_error(request: Request, exc: Exception) -> Response:
    """The error in the caller's language (API §1): the route's own words, else the English
    ``detail`` translated where hub_messages knows it."""
    assert isinstance(exc, HubError)
    from lineup_agent.hub_messages import localize

    # English unless the caller says otherwise: what older apps and scripts always got.
    language = request_language(request, fallback="en")
    if exc.words is not None:
        detail = exc.words.get(language) or exc.words.get("en") or exc.detail
    else:
        detail = localize(exc.detail, language)
    return _error(exc.status, exc.code, detail, exc.field, exc.headers, exc.extra)


async def _on_http_error(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, StarletteHTTPException)
    if not _in_hub(request):
        return await http_exception_handler(request, exc)
    status = exc.status_code
    code = _CODES.get(status, "bad_request" if status < 500 else "upstream")
    return _error(status, code, str(exc.detail), headers=dict(exc.headers or {}))


async def _on_validation_error(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, RequestValidationError)
    if not _in_hub(request):
        return await request_validation_exception_handler(request, exc)
    first = exc.errors()[0] if exc.errors() else {}
    location = [str(part) for part in first.get("loc", ()) if part not in ("body", "query")]
    return _error(422, "invalid", first.get("msg", "Invalid request."), location[-1:] or None)


async def _on_unexpected_error(request: Request, exc: Exception) -> Response:
    """Starlette's server error handler: it re-raises afterwards, so uvicorn still logs the
    traceback. Outside the Hub, the answer stays Starlette's own."""
    if not _in_hub(request):
        return PlainTextResponse("Internal Server Error", status_code=500)
    log.error("Hub %s %s failed: %s", request.method, request.url.path, type(exc).__name__)
    return _error(500, "internal", "The server failed to answer this request.")


def _etag(body: bytes) -> str:
    return f'W/"{hashlib.sha256(body).hexdigest()[:32]}"'


def _matches(if_none_match: str, etag: str) -> bool:
    tags = {tag.strip().removeprefix("W/") for tag in if_none_match.split(",")}
    return "*" in tags or etag.removeprefix("W/") in tags


def respond(
    request: Request,
    content: Any,
    status: int = 200,
    headers: dict[str, str] | None = None,
    etag: str | None = None,
) -> Response:
    """JSON with the Hub's headers; a GET also carries a weak ETag and may answer 304.
    The ETag is a hash of the body unless the route gives its own (``W/"…"``), for a body
    part of which may change without the resource changing (the knowledge map's
    freshness). A lone surrogate in ``content`` is sent as ``?``, never as a 500."""
    text = json.dumps(content, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    body = text.encode(errors="replace")
    extra = dict(headers or {})
    if request.method == "GET" and status == 200:
        etag = extra["ETag"] = etag or _etag(body)
        if _matches(request.headers.get("if-none-match", ""), etag):
            return Response(status_code=304, headers=_headers(extra))
    return Response(body, status, media_type="application/json", headers=_headers(extra))


def no_content() -> Response:
    return Response(status_code=204, headers=_headers())


def if_match(request: Request) -> str | None:
    """The rev the app showed (``If-Match: "<rev>"``); None when the write is made on
    whatever is there."""
    value = request.headers.get("if-match")
    if value is None:
        return None
    value = value.strip().removeprefix("W/").strip().strip('"').strip()
    if value == "*":
        return None
    if not value:
        raise bad_request('If-Match is the item\'s rev in quotes: If-Match: "<rev>".')
    return value


def changed_elsewhere(current: dict[str, Any]) -> HubError:
    """``412``: the item is no longer the version ``If-Match`` names; here it is now."""
    return HubError(
        412,
        "changed_elsewhere",
        "This item changed since it was read: here it is as it is now.",
        extra={"current": current},
    )


# --- Request bodies ----------------------------------------------------------------------


def _inflate(raw: bytes, limit: int) -> bytes:
    inflater = zlib.decompressobj(16 + zlib.MAX_WBITS)
    try:
        out = inflater.decompress(raw, limit + 1)
    except zlib.error as exc:
        raise bad_request("The gzip body is corrupt.") from exc
    if len(out) > limit or inflater.unconsumed_tail:
        raise too_large(limit)
    if not inflater.eof:
        raise bad_request("The gzip body is truncated.")
    return out


async def read_json(
    request: Request, limit: int = DEFAULT_BODY_LIMIT, raw_limit: int | None = None
) -> dict[str, Any]:
    """The body as an object, at most ``raw_limit`` bytes as sent (``limit`` by default)
    and ``limit`` bytes once inflated; empty is ``{}``."""
    raw_limit = limit if raw_limit is None else raw_limit
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > raw_limit:
        raise too_large(raw_limit)
    raw = bytearray()
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > raw_limit:
            raise too_large(raw_limit)
    data = bytes(raw)
    encoding = request.headers.get("content-encoding", "").strip().lower()
    if encoding == "gzip":
        data = _inflate(data, limit)
    elif encoding not in ("", "identity"):
        raise bad_request("Only gzip bodies are accepted.")
    elif len(data) > limit:
        raise too_large(limit)
    if not data.strip():
        return {}
    try:
        body = json.loads(data, parse_constant=_no_constant, parse_float=_finite_float)
    except (ValueError, RecursionError) as exc:
        raise bad_request("The body is not valid JSON.") from exc
    if not isinstance(body, dict):
        raise bad_request("The body must be a JSON object.")
    try:
        json.dumps(body, ensure_ascii=False).encode()
    except UnicodeEncodeError as exc:
        raise bad_request("The body holds a lone surrogate escape.") from exc
    return body


def _no_constant(name: str) -> float:
    raise ValueError(f"{name} is not JSON.")


def _finite_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError(f"{text} is out of range.")
    return value


def _shown(ch: str) -> bool:
    if ch.isspace():
        return True
    category = unicodedata.category(ch)
    if category in ("Cc", "Cs"):
        return False
    return category != "Cf" or ch == "\N{ZERO WIDTH JOINER}"


def visible(text: str) -> str:
    """``text`` without its invisible control and format characters (API §1); its line
    breaks are kept."""
    kept: list[str] = []
    start = 0
    for flag in _FLAG_TAGS.finditer(text):
        kept += [ch for ch in text[start : flag.start()] if _shown(ch)]
        kept.append(flag.group())
        start = flag.end()
    kept += [ch for ch in text[start:] if _shown(ch)]
    return "".join(kept)


def folded(value: str) -> str:
    """``value`` on one line: its whitespace folded, its invisible control characters
    dropped (API §1)."""
    return " ".join(visible(value).split())


def text_field(body: dict[str, Any], key: str, limit: int, *, required: bool = False) -> str | None:
    """A one-line text field, its whitespace folded and its invisible control characters
    dropped; None when absent, null or blank."""
    value = body.get(key)
    if value is not None and not isinstance(value, str):
        raise invalid(key, f"{key} must be a string.")
    text = folded(value or "")
    if not text:
        if required:
            raise invalid(key, f"{key} is required.")
        return None
    if len(text) > limit:
        raise invalid(key, f"{key} is too long (at most {limit} characters).")
    return text


def choice_field(body: dict[str, Any], key: str, allowed: tuple[str, ...]) -> str:
    value = body.get(key)
    if value not in allowed:
        raise invalid(key, f"{key} must be one of: {', '.join(allowed)}.")
    return value


def _machine(body: dict[str, Any]) -> str | None:
    machine = text_field(body, "machine", 40)
    if machine is None:
        return None
    machine = machine.lower()
    if not _MACHINE.fullmatch(machine):
        raise invalid("machine", "machine is the computer's sync name, such as mac or windows.")
    return machine


# --- Authentication ----------------------------------------------------------------------


def hub_store(request: Request) -> HubStore:
    """The hub's store; every hub route answers 404 while HUB_ENABLED is off, and a
    feature's routes while the user turned it off (hub_features.py)."""
    from lineup_agent.hub_features import gate

    store: HubStore | None = getattr(request.app.state, "hub", None)
    if store is None:
        raise not_found("The hub is off on this server (HUB_ENABLED).")
    if _in_hub(request):
        gate(request, request.url.path.removeprefix(ROUTE))
    return store


def _bearer(request: Request) -> str | None:
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    value = value.strip()
    return value if scheme.lower() == "bearer" and value else None


def _authenticated(request: Request) -> Device:
    store = hub_store(request)
    token = _bearer(request)
    device = store.authenticate(token) if token and _TOKEN.fullmatch(token) else None
    if device is None:
        raise unauthorized()
    return device


def require_device(*kinds: str) -> Callable[[Request], Device]:
    """A dependency: the calling device, when its token's kind may call the route."""

    def dependency(request: Request) -> Device:
        device = _authenticated(request)
        if device.kind not in kinds:
            raise HubError(403, "forbidden", f"An {device.kind} token may not call this route.")
        return device

    return dependency


AppDevice = Annotated[Device, Depends(require_device("app"))]
AnyDevice = Annotated[Device, Depends(require_device(*KINDS))]


def _minter(request: Request) -> tuple[str, bool]:
    """Who may mint a pairing code: the agent's own token, or a paired app; and whether
    the code is trusted. A browser's code never is, nor one of a device paired with an
    untrusted code: a stolen web session could otherwise pair a native app and read the
    positions without the passkey (hub_passkeys.py)."""
    token = _bearer(request)
    if token and token.startswith(TOKEN_PREFIX):
        device = require_device("app")(request)
        return device.id, device.client == "native" and device.trusted
    expected = request.app.state.settings.agent_api_token.get_secret_value()
    if token and secrets.compare_digest(token.encode(), expected.encode()):
        return AGENT, True
    raise unauthorized()


def from_browser(request: Request) -> bool:
    """A browser sends Origin on every request that is not a GET or a HEAD, and the Fetch
    metadata headers; a script on a page cannot leave them out. A native app sends neither."""
    headers = request.headers
    return any(headers.get(name) for name in ("origin", "sec-fetch-mode", "sec-fetch-site"))


# --- Idempotent creation and rate limits --------------------------------------------------


class KeyLocks:
    """One asyncio lock per key, dropped once nobody holds or waits for it. In-process: the
    agent runs a single uvicorn worker."""

    def __init__(self) -> None:
        self._locks: dict[Hashable, tuple[asyncio.Lock, int]] = {}

    @asynccontextmanager
    async def hold(self, key: Hashable) -> AsyncIterator[None]:
        lock, users = self._locks.get(key, (asyncio.Lock(), 0))
        self._locks[key] = (lock, users + 1)
        try:
            async with lock:
                yield
        finally:
            lock, users = self._locks[key]
            if users == 1:
                del self._locks[key]
            else:
                self._locks[key] = (lock, users - 1)


_IDEMPOTENCY_LOCKS = KeyLocks()


def _request_hash(body: dict[str, Any] | None) -> str | None:
    if body is None:
        return None
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


async def idempotent(
    request: Request,
    scope: str,
    create: Callable[[], Awaitable[tuple[int, Any]]],
    body: dict[str, Any] | None = None,
) -> Response:
    """Runs ``create`` once per ``Idempotency-Key`` and caller; a repeat within 24 hours
    replays the first answer (API §1.3), and a repeat sent while the first still runs waits
    for it. ``body`` is the parsed request: the same key with another body is refused.
    Only successes are kept, so a fixed retry runs."""
    key = request.headers.get("idempotency-key")
    if key is None:
        status, content = await create()
        return respond(request, content, status)
    if not _IDEMPOTENCY_KEY.fullmatch(key):
        raise bad_request("Idempotency-Key is 1 to 100 letters, digits or . _ : -")
    store = hub_store(request)
    path = request.url.path
    request_hash = _request_hash(body)
    async with _IDEMPOTENCY_LOCKS.hold((id(store), scope, key)):
        seen = store.remembered(scope, key)
        if seen is not None:
            if (seen.method, seen.path, seen.request_hash) != (
                request.method,
                path,
                request_hash,
            ):
                raise invalid("Idempotency-Key", "This key was already used for another request.")
            return respond(request, seen.body, seen.status, {"Idempotent-Replayed": "true"})
        status, content = await create()
        if 200 <= status < 300:
            store.remember(scope, key, request.method, path, status, content, request_hash)
    return respond(request, content, status)


class RateLimiter:
    """At most ``limit`` attempts per key in any ``window`` seconds."""

    def __init__(
        self, limit: int, window: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.limit = limit
        self.window = window
        self.clock = clock
        self._hits: dict[str, deque[float]] = {}

    def wait(self, key: str, *, spend: bool = True) -> int:
        """0 and the attempt counts (unless ``spend`` is false), or the seconds to wait
        before the next one."""
        now = self.clock()
        for known in list(self._hits):
            hits = self._hits[known]
            while hits and now - hits[0] >= self.window:
                hits.popleft()
            if not hits:
                del self._hits[known]
        hits = self._hits.get(key, deque())
        if len(hits) >= self.limit:
            return max(1, math.ceil(self.window - (now - hits[0])))
        if spend:
            self._hits[key] = hits
            hits.append(now)
        return 0


def _client(request: Request) -> str:
    """The caller's address. Behind a reverse proxy it comes from X-Forwarded-For, which
    uvicorn reads only from the addresses in FORWARDED_ALLOW_IPS (docs/hub.md)."""
    host = request.client.host if request.client else "unknown"
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded and not getattr(request.app.state, "hub_forwarded_warned", False):
        # uvicorn swaps the peer for a forwarded address only when it trusts the peer, so a
        # private peer that is none of them means the header was ignored.
        try:
            private = ipaddress.ip_address(host).is_private
        except ValueError:
            private = False
        if private and host not in {part.strip() for part in forwarded.split(",")}:
            request.app.state.hub_forwarded_warned = True
            log.warning(
                "Hub request from %s carries X-Forwarded-For that was not trusted: is the "
                "proxy's address in FORWARDED_ALLOW_IPS (docs/hub.md)? Every caller then "
                "shares one pairing budget.",
                host,
            )
    return host


def _budget_key(host: str) -> str:
    """Who the pairing limit counts: an IPv4 address, or an IPv6 caller's /64, the block a
    single client usually holds."""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return host
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return str(address.ipv4_mapped)
        return str(ipaddress.IPv6Network((address.packed, 64), strict=False))
    return host


def _public_host(request: Request) -> str:
    public_url = request.app.state.settings.public_url
    return urlsplit(public_url).netloc if public_url else request.url.netloc


def _plain_http(request: Request) -> bool:
    """A server its owner reaches in plain HTTP on the home network (docs/install.md)."""
    public_url = request.app.state.settings.public_url or ""
    return urlsplit(public_url).scheme == "http"


def pair_url(host: str, code: str, *, plain_http: bool = False) -> str:
    """The link the app opens to pair with ``host`` (docs/hub-api.md §2.2); ``scheme=http``
    when the server is reached without HTTPS, which the app takes for a home address only."""
    query = {"host": host, "code": code, **({"scheme": "http"} if plain_http else {})}
    return f"hub://pair?{urlencode(query)}"


# --- Pairing (API §2.2) ------------------------------------------------------------------


@router.post("/pairing-codes")
async def mint_pairing_code(request: Request) -> Response:
    """Not idempotent on purpose: a replay would have to keep the code in clear, and
    minting twice is harmless."""
    hub_store(request)
    minter, trusted = _minter(request)
    body = await read_json(request)
    kind = choice_field(body, "kind", KINDS)
    if kind == "runner" and not trusted:
        # A runner runs what the app sends on a computer (hub_sessions_remote.py): only the
        # agent's token or a trusted native app pairs one, never a browser.
        raise HubError(
            403,
            "untrusted_pairing",
            "A runner is paired from the iPhone or Mac app, or with the agent's token.",
        )
    name = text_field(body, "name", NAME_LIMIT)
    minted = hub_store(request).mint_code(kind, name, minter, trusted=trusted)
    log.info(
        "Hub pairing code for an %s minted by %s from %s%s",
        kind,
        minter,
        _client(request),
        "" if trusted else " (untrusted: no past positions)",
    )
    content = {
        "code": minted.code,
        "expires_at": iso(minted.expires_at),
        "pair_url": pair_url(_public_host(request), minted.code, plain_http=_plain_http(request)),
        "trusted": trusted,
    }
    return respond(request, content, 201)


def _rate_limited(wait: int) -> HubError:
    return HubError(
        429,
        "rate_limited",
        "Too many pairing attempts: try again in a minute.",
        headers={"Retry-After": str(wait)},
    )


def _check_caller_budget(request: Request, client: str, key: str) -> None:
    """Raises 429 when the caller's own budget is spent, logged at most once a window per
    address. Spends nothing."""
    state = request.app.state
    limiter = state.hub_pairing_limiter
    wait = limiter.wait(key, spend=False)
    if not wait:
        return
    now = limiter.clock()
    quiet: dict[str, float] = state.hub_pairing_quiet
    for known, until in list(quiet.items()):
        if until <= now:
            del quiet[known]
    if key not in quiet:
        quiet[key] = now + limiter.window
        log.warning("Hub pairing rate limited for %s (logged once a minute)", client)
    raise _rate_limited(wait)


def _note_failed_attempt(request: Request, client: str) -> None:
    """Counts a wrong code from every caller together, and warns (at most once a window)
    when they pass PAIR_FLOOD_FAILURES."""
    state = request.app.state
    flood = state.hub_pairing_flood
    if not flood.wait(_EVERYONE):
        return
    now = flood.clock()
    if now >= state.hub_pairing_flood_quiet_until:
        state.hub_pairing_flood_quiet_until = now + flood.window
        log.warning(
            "Hub pairing: over %d wrong codes this minute from every caller, %s included "
            "(logged once a minute; the callers are the 'pairing refused from' lines; each "
            "counts against every live code, which a long enough flood locks)",
            PAIR_FLOOD_FAILURES,
            client,
        )


@router.post("/devices/pair")
async def pair_device(request: Request) -> Response:
    hub_store(request)
    client = _client(request)
    state = request.app.state
    key = _budget_key(client)
    # Only a code really tried spends the caller's budget: a refused or malformed request
    # costs nothing, so every attempt counted leaves a 'refused from' or 'paired from' line.
    _check_caller_budget(request, client, key)
    body = await read_json(request)
    code = text_field(body, "code", 40, required=True)
    platform = choice_field(body, "platform", PLATFORMS)
    name = text_field(body, "name", NAME_LIMIT)
    machine = _machine(body)
    app_version = text_field(body, "app_version", APP_VERSION_LIMIT)
    said = choice_field(body, "client", CLIENTS) if "client" in body else "native"
    # A browser is a web device whatever it says: only that keeps its passkey check.
    web = said == "web" or from_browser(request)
    # Checked again: other requests may have spent the budget while this body was read.
    _check_caller_budget(request, client, key)
    state.hub_pairing_limiter.wait(key)
    paired = hub_store(request).pair(
        code or "",
        name,
        platform,
        machine,
        app_version,
        DEFAULT_NAMES[platform],
        client="web" if web else "native",
    )
    if paired is None:
        log.warning("Hub pairing refused from %s: unknown, used, expired or locked code", client)
        _note_failed_attempt(request, client)
        raise not_found("This pairing code is unknown, already used or expired.")
    device, token = paired
    log.info(
        "Hub device %s (%s, %s) paired from %s: %s%s",
        device.id,
        device.kind,
        platform,
        client,
        device.client,
        "" if device.trusted else ", untrusted code",
    )
    return respond(request, {"device": device.as_json(me=device.id), "token": token}, 201)


# --- About the hub (API §2.4) ------------------------------------------------------------


@router.get("/about")
async def about(request: Request) -> Response:
    """What the app shows before pairing and which of its screens to offer: no token, and
    nothing about the user but the assistant's name. A feature the user turned off is not
    listed (hub_features.py). The API level always; the release only to a paired app, so a
    stranger cannot read which one runs here (docs/compat.md)."""
    from lineup_agent import __version__
    from lineup_agent.hub_features import listed

    hub_store(request)
    settings = request.app.state.settings
    languages = [settings.language, *(lang for lang in LANGUAGES if lang != settings.language)]
    features = listed(request.app)
    content: dict[str, Any] = {
        "assistant_name": settings.assistant_name,
        "languages": languages,
        "features": sorted(features),
        "api_level": API_LEVEL,
    }
    paired_app = _app_token(request)
    if paired_app:
        content["version"] = __version__
    center = getattr(request.app.state, "hub_push", None)
    relay_hub = getattr(getattr(center, "transport", None), "hub_id", None)
    # Only to a paired app: the id decides which relayed pushes it shows, so it trusts only
    # an answer to its own token.
    if isinstance(relay_hub, str) and paired_app:
        content["relay_hub"] = relay_hub
    return respond(request, content)


def _app_token(request: Request) -> bool:
    token = _bearer(request)
    if not token or not _TOKEN.fullmatch(token):
        return False
    device = hub_store(request).authenticate(token)
    return device is not None and device.kind == "app"


# --- Devices (API §2.3) ------------------------------------------------------------------


@router.get("/devices")
async def list_devices(request: Request, me: AppDevice) -> Response:
    devices = hub_store(request).devices()
    return respond(request, {"devices": [device.as_json(me=me.id) for device in devices]})


@router.get("/devices/me")
async def get_me(request: Request, me: AnyDevice) -> Response:
    return respond(request, {"device": me.as_json(me=me.id)})


@router.patch("/devices/me")
async def update_me(request: Request, me: AppDevice) -> Response:
    body = await read_json(request)
    changes: dict[str, str | None] = {}
    if "name" in body:
        changes["name"] = text_field(body, "name", NAME_LIMIT, required=True)
    if "machine" in body:
        changes["machine"] = _machine(body)
    if "app_version" in body:
        changes["app_version"] = text_field(body, "app_version", APP_VERSION_LIMIT)
    device = hub_store(request).update(me.id, changes)
    if device is None:
        raise unauthorized()
    return respond(request, {"device": device.as_json(me=me.id)})


@router.delete("/devices/{device_id}")
async def revoke_device(device_id: str, request: Request, me: AppDevice) -> Response:
    """``?cascade=true`` also revokes the devices this one paired (API §2.3)."""
    cascade = request.query_params.get("cascade", "").lower() in ("true", "1")
    if not _DEVICE_ID.fullmatch(device_id) or not hub_store(request).revoke(
        device_id, cascade=cascade
    ):
        raise not_found("No such device.")
    log.info(
        "Hub device %s revoked by %s from %s%s",
        device_id,
        me.id,
        _client(request),
        " with the devices it paired" if cascade else "",
    )
    return no_content()


def install(app: FastAPI) -> None:
    """Mounts the Hub API and its error envelope; other routes keep FastAPI's errors."""
    app.include_router(router)
    app.add_exception_handler(HubError, _on_hub_error)
    app.add_exception_handler(StarletteHTTPException, _on_http_error)
    app.add_exception_handler(RequestValidationError, _on_validation_error)
    app.add_exception_handler(Exception, _on_unexpected_error)


def open_hub(app: FastAPI, hub_dir: str) -> HubStore:
    """Opens the store and the pairing limits for the app's lifetime."""
    store = HubStore(Path(hub_dir) / "hub.sqlite")
    app.state.hub = store
    app.state.hub_pairing_limiter = RateLimiter(PAIR_ATTEMPTS, PAIR_WINDOW_SECONDS)
    app.state.hub_pairing_flood = RateLimiter(PAIR_FLOOD_FAILURES, PAIR_WINDOW_SECONDS)
    app.state.hub_pairing_flood_quiet_until = -math.inf
    app.state.hub_pairing_quiet = {}
    app.state.hub_forwarded_warned = False
    # The passkeys' challenges and step-up tokens (hub_passkeys.py), made on first use.
    app.state.hub_passkeys = None
    return store
