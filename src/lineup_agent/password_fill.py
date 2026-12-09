"""Logins typed into the remote browser from the user's own passwords, never by the model.

Two sources, one filler:

- **The phone** (``BROWSER_PASSWORD_FILL``, on by default): the Lineup app shows a sheet
  with native login and password fields, which the phone's AutoFill fills from Apple
  Passwords, 1Password, Bitwarden or any provider, behind Face ID. The app sends the two
  values once over the hub (hub_password_fill.py) with the origin the sheet showed.
- **A server-side vault** (vaults.py, off by default): the filler looks a login up by the
  page's address, matched to the exact host the vault item holds unless the item's own
  match rule says otherwise, on the user's tap in the app, or in a plan the user approved
  for that exact host (tools/vault_fill.py).

Either way the filler, at fill time and not when the sheet opened:

- takes the tab the user sees in the remote browser (or the agent's own, for a plan);
- refuses unless that tab's top-level origin is exactly the origin the user was shown, and
  is ``https``: a login never goes into a page served in clear text;
- refuses when the focused field sits in a frame: values go into fields of the top-level
  document only, resolved in the same script that checks ``location.origin``, and are set
  on those elements themselves (never as keystrokes a page could steer into a frame);
- keeps the values in a ``Secret`` it wipes once typed, and never logs, returns or stores
  them. The model never sees them: no tool returns them, and the page snapshot hides the
  value of a password field and of a field filled here.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import secrets
import weakref
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Protocol
from urllib.parse import urlsplit

log = logging.getLogger(__name__)

# Longest value accepted for a login or a password.
MAX_VALUE = 1024
# How long a fill waits for the agent's own browser action to end.
LOCK_SECONDS = 20.0

# The fields of the top-level document (the shadow roots it focuses included). A login field
# is a text, email or phone field that says it is one, or the one just before a password
# field in its form.
_FIELD_HELPERS_JS = """
  const deepFocus = () => {
    let el = document.activeElement;
    while (el && el.shadowRoot && el.shadowRoot.activeElement) el = el.shadowRoot.activeElement;
    return el;
  };
  const framed = (el) => !!el && /^(IFRAME|FRAME|OBJECT|EMBED)$/.test(el.tagName);
  const shown = (el) => {
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && !el.disabled && !el.readOnly;
  };
  const NAMED = /user|login|e-?mail|mail|account|compte|identifi|usuario|correo|cuenta|帐|账|用户/i;
  const textual = (el) => el instanceof HTMLInputElement &&
    ['text', 'email', 'tel', ''].includes((el.getAttribute('type') || '').toLowerCase());
  const userLike = (el) => textual(el) && (
    /username|email/.test((el.autocomplete || '').toLowerCase()) ||
    NAMED.test([el.name, el.id, el.placeholder, el.getAttribute('aria-label')].join(' ')));
  const isPassword = (el) => el instanceof HTMLInputElement && el.type === 'password';
  const scopeOf = (el) => (el && (el.form || el.closest('form'))) || document;
  const inputs = (scope) => Array.from(scope.querySelectorAll('input')).filter(shown);
  const kindOf = (el) => {
    if (isPassword(el)) return 'password';
    if (!textual(el)) return null;
    if (userLike(el)) return 'username';
    return inputs(scopeOf(el)).some(isPassword) ? 'username' : null;
  };
"""

# Where the user stands: the top-level origin and the kind of the focused field.
_FOCUS_JS = (
    "() => {"
    + _FIELD_HELPERS_JS
    + """
  const el = deepFocus();
  return {origin: location.origin, visible: document.visibilityState === 'visible',
          focused: document.hasFocus(), in_frame: framed(el),
          field: el && !framed(el) ? kindOf(el) : null};
}"""
)

# The field to fill, in the top-level document, checked against the origin the user was
# shown in the same run: a page that moved on answers null.
_TARGET_JS = (
    "({expect, want}) => {"
    + _FIELD_HELPERS_JS
    + """
  if (location.origin !== expect) return null;
  const el = deepFocus();
  if (!el || framed(el)) return null;
  const fields = inputs(scopeOf(el));
  const password = isPassword(el) ? el : fields.find(isPassword) || null;
  if (want === 'password') return password;
  if (kindOf(el) === 'username') return el;
  const before = password ? fields.slice(0, fields.indexOf(password)) : fields;
  return before.filter(userLike).pop() || before.filter(textual).pop() || null;
}"""
)

# Kept in the scripts' own world, out of the page's reach, until a new document loads: the
# filled fields, every field that was a password then, and a salted fingerprint of each value.
# The browser tools (tools/browser.py, holds_login) hide all of them from snapshots and mask
# them in captures, whatever a "show password" toggle did to them since.
_MARK_FILLED_JS = """(el, print) => {
  const filled = (window.__lineupFilled = window.__lineupFilled || new WeakSet());
  const secret = (window.__lineupSecret = window.__lineupSecret || new WeakSet());
  filled.add(el);
  secret.add(el);
  for (const input of document.querySelectorAll('input[type=password]')) secret.add(input);
  (window.__lineupPrints = window.__lineupPrints || []).push(print);
  window.__lineupFilledCount = (window.__lineupFilledCount || 0) + 1;
}"""


# --- Which tabs hold a filled login ------------------------------------------------------
#
# Kept here, keyed by the page object, never read from the page: set before the filler
# types, and let go only once the tab's main frame navigated AND the scripts' own world of
# the document it shows no longer carries the fill's count (a new document; a same-document
# navigation keeps it). The page's own scripts can't reach that world. A check that can't
# be made holds on.

FILLED_JS = "() => window.__lineupFilledCount > 0"
_HELD: weakref.WeakKeyDictionary[Any, dict[str, bool]] = weakref.WeakKeyDictionary()


def hold_login(page: Any) -> None:
    if page in _HELD:
        return
    state = {"moved": False}
    _HELD[page] = state

    def navigated(frame: Any) -> None:
        if frame == getattr(page, "main_frame", None):
            state["moved"] = True

    def closed(*_: Any) -> None:
        _HELD.pop(page, None)

    on = getattr(page, "on", None)
    if on is not None:
        on("framenavigated", navigated)
        on("close", closed)


async def login_held(page: Any) -> bool:
    """Whether the tab shows a document where the filler typed a login."""
    state = _HELD.get(page)
    if state is None:
        return False
    if not state["moved"]:
        return True
    try:
        same = await page.evaluate(FILLED_JS)
    except Exception:  # noqa: BLE001 - unsure which document it is: still held
        return True
    if same is True:
        state["moved"] = False
        return True
    _HELD.pop(page, None)
    return False


class Secret:
    """A login or a password, held as bytes the filler overwrites once typed. Python keeps
    its own copies of the request's text until they are freed; this one at least goes at
    once, and it never prints."""

    __slots__ = ("_data",)

    def __init__(self, value: str) -> None:
        self._data = bytearray(value.encode())

    def reveal(self) -> str:
        return self._data.decode()

    def __bool__(self) -> bool:
        return bool(self._data)

    def fingerprint(self) -> dict[str, str | int]:
        """A salted SHA-256 of the value, so the page's scripts' own world can recognise a
        field or a text holding it after a "show password", without the value; its length in
        the page's own units (UTF-16) spares hashing every word of the page."""
        salt = secrets.token_hex(16)
        digest = hashlib.sha256(salt.encode())
        digest.update(self._data)
        length = len(self._data.decode("utf-8").encode("utf-16-le")) // 2
        return {"salt": salt, "hash": digest.hexdigest(), "length": length}

    def wipe(self) -> None:
        for i in range(len(self._data)):
            self._data[i] = 0
        self._data = bytearray()

    def __repr__(self) -> str:
        return "Secret(****)"

    __str__ = __repr__


@dataclass
class VaultLogin:
    """A login a vault holds for the site: its name in the vault, the two values."""

    title: str
    username: Secret
    password: Secret

    def wipe(self) -> None:
        self.username.wipe()
        self.password.wipe()


class Vault(Protocol):
    """A password manager the server reads (vaults.py): ``logins`` answers the logins whose
    address matches the page's ``url`` (vaults.matches: the item's exact host unless its
    own match rule says otherwise)."""

    name: str
    label: str

    async def logins(self, url: str) -> list[VaultLogin]: ...


class FillRefused(Exception):  # noqa: N818 - a refusal, said to the app with its code
    """Nothing was typed: ``code`` is the hub's error code."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


@lru_cache(maxsize=1)
def _extractor() -> Any:
    import tldextract

    # The public suffix list bundled with the package: no download, private suffixes
    # (github.io, myshopify.com) count, so two shops there are two sites.
    return tldextract.TLDExtract(
        suffix_list_urls=(), cache_dir=None, include_psl_private_domains=True
    )


def registrable(host: str) -> str:
    """The registrable domain of a host (``www.shop.co.uk`` -> ``shop.co.uk``); empty for an
    address, a bare name or a public suffix."""
    host = (host or "").strip().lower().rstrip(".")
    if not host:
        return ""
    found = _extractor()(host)
    return getattr(found, "top_domain_under_public_suffix", None) or ""


def origin_of(url: str) -> str:
    """``scheme://host[:port]`` of an http(s) address, as ``location.origin`` says it."""
    parts = urlsplit(url or "")
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return ""
    host = parts.hostname
    if ":" in host:
        host = f"[{host}]"
    default = {"http": 80, "https": 443}[parts.scheme]
    port = f":{parts.port}" if parts.port and parts.port != default else ""
    return f"{parts.scheme}://{host}{port}"


def site_of(url: str) -> str:
    return registrable(urlsplit(url or "").hostname or "")


def _check_secure(origin: str) -> None:
    """A login is only ever typed into a page served over https: on http, anyone on the way
    reads it, or swaps the page for one that sends it elsewhere."""
    if not origin.startswith("https://"):
        raise FillRefused(
            "insecure",
            f"{origin} is not served over https: logins are never filled there.",
        )


def check_value(value: Any, name: str) -> Secret | None:
    """A value the app sent, as a Secret; ``None`` when absent. ``ValueError`` names the
    field, never the value."""
    if value is None or value == "":
        return None
    if not isinstance(value, str) or len(value) > MAX_VALUE or any(c in value for c in "\r\n"):
        raise ValueError(name)
    return Secret(value)


class Filler:
    """Types a login into the remote browser (tools/browser.RemoteBrowser)."""

    def __init__(self, browser: Any, vaults: Sequence[Vault] = (), *, phone: bool = True) -> None:
        self.browser = browser
        self.vaults = list(vaults)
        self.phone = phone

    async def _visible_page(self) -> Any:
        """The tab the user sees in the browser's page: visible and focused, else visible,
        else the agent's own."""
        pages = [p for p in await self.browser.open_pages() if not p.is_closed()]
        best, fallback = None, None
        for page in pages:
            if not str(getattr(page, "url", "") or "").startswith("http"):
                continue
            try:
                state = await page.evaluate(_FOCUS_JS)
            except Exception:  # noqa: BLE001, S112 - a tab loading or gone: not the one
                continue
            if state.get("visible") and state.get("focused"):
                best = page
            elif state.get("visible") and fallback is None:
                fallback = page
        return best or fallback or await self.browser.page()

    async def _locked(self) -> Any:
        try:
            await asyncio.wait_for(self.browser.lock.acquire(), LOCK_SECONDS)
        except TimeoutError as exc:
            raise FillRefused(
                "busy", "The assistant is using the browser: try again in a moment."
            ) from exc
        return self.browser.lock

    async def focused(self, page: Any = None) -> dict[str, Any]:
        """The focused field of the page the user sees: its kind (``username``,
        ``password`` or None), the page's origin and site, and whether focus is in a frame."""
        lock = await self._locked()
        try:
            page = page or await self._visible_page()
            url = str(getattr(page, "url", "") or "")
            origin = origin_of(url)
            if not origin:
                return {"field": None, "origin": None, "site": None, "in_frame": False}
            try:
                state = await page.evaluate(_FOCUS_JS)
            except Exception:  # noqa: BLE001 - a page loading: nothing focused yet
                state = {}
        finally:
            lock.release()
        same = state.get("origin") == origin
        return {
            "field": state.get("field") if same else None,
            "origin": origin,
            "site": registrable(urlsplit(url).hostname or "") or (urlsplit(url).hostname or ""),
            "in_frame": bool(state.get("in_frame")) and same,
        }

    async def fill(
        self,
        origin: str,
        username: Secret | None,
        password: Secret | None,
        *,
        page: Any = None,
    ) -> list[str]:
        """Types the values into the page's login form, only on ``origin``; the fields
        filled. The values are wiped whatever happens."""
        try:
            lock = await self._locked()
            try:
                page = page or await self._visible_page()
                return await self._fill(page, origin, username, password)
            finally:
                lock.release()
        finally:
            for value in (username, password):
                if value is not None:
                    value.wipe()

    async def _fill(
        self, page: Any, origin: str, username: Secret | None, password: Secret | None
    ) -> list[str]:
        current = origin_of(str(getattr(page, "url", "") or ""))
        if not origin or current != origin:
            raise FillRefused(
                "origin_changed",
                f"The page is now on {current or 'no site'}, not {origin}: nothing was typed.",
            )
        _check_secure(origin)
        try:
            state = await page.evaluate(_FOCUS_JS)
        except Exception as exc:  # noqa: BLE001 - the page went away under us
            raise FillRefused("origin_changed", "The page changed: nothing was typed.") from exc
        if state.get("origin") != origin:
            raise FillRefused("origin_changed", "The page changed: nothing was typed.")
        if state.get("in_frame"):
            raise FillRefused(
                "in_frame",
                "The focused field is inside a frame of the page: logins are only typed into "
                "the page itself.",
            )
        filled: list[str] = []
        for want, value in (("username", username), ("password", password)):
            if not value:
                continue
            handle = await page.evaluate_handle(_TARGET_JS, {"expect": origin, "want": want})
            element = handle.as_element()
            if element is None:
                await handle.dispose()
                continue
            hold_login(page)
            try:
                await element.fill(value.reveal(), timeout=5_000)
                await element.evaluate(_MARK_FILLED_JS, value.fingerprint())
            except Exception as exc:  # noqa: BLE001 - its message may quote what was typed
                log.warning(
                    "Password fill: the %s field refused the value (%s)", want, type(exc).__name__
                )
                raise FillRefused(
                    "origin_changed", "The page changed while typing: try again."
                ) from None
            finally:
                await handle.dispose()
            filled.append(want)
        if not filled:
            raise FillRefused(
                "no_field", "No login field is focused: tap the site's login field first."
            )
        return filled

    async def vault_logins(self, url: str) -> list[tuple[str, VaultLogin]]:
        found: list[tuple[str, VaultLogin]] = []
        for vault in self.vaults:
            try:
                logins = await vault.logins(url)
            except Exception as exc:  # noqa: BLE001 - one vault down leaves the others
                log.warning("Password vault %s failed: %s", vault.name, type(exc).__name__)
                continue
            found.extend((vault.name, login) for login in logins)
        return found

    async def fill_from_vault(self, origin: str, *, page: Any = None) -> tuple[str, list[str]]:
        """Looks the page's login up in the vaults, by its top-level address at fill time
        (the item's exact host unless the item's match rule says otherwise), and types it;
        the vault's name and the fields."""
        if not self.vaults:
            raise FillRefused("no_vault", "No password vault is set up on this server.")
        lock = await self._locked()
        found: list[tuple[str, VaultLogin]] = []
        try:
            page = page or await self._visible_page()
            url = str(getattr(page, "url", "") or "")
            if not origin or origin_of(url) != origin:
                raise FillRefused(
                    "origin_changed",
                    f"The page is now on {origin_of(url) or 'no site'}, not {origin}: nothing "
                    "was typed.",
                )
            _check_secure(origin)
            site = urlsplit(url).hostname or ""
            found = await self.vault_logins(url)
            if not found:
                raise FillRefused("no_login", f"No login for {site} in the vault.")
            if len(found) > 1:
                raise FillRefused(
                    "several_logins",
                    f"The vault holds {len(found)} logins for {site}: keep one, or fill this one "
                    "from your phone.",
                )
            name, login = found[0]
            return name, await self._fill(page, origin, login.username, login.password)
        finally:
            lock.release()
            for _, login in found:
                login.wipe()
