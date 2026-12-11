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
  is ``https``: a login never goes into a page served in clear text (only the filler's own
  email step may lead to a password on another https host of the same site);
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
import time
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
# A login in two steps (the email, then the password on the next screen): how long the
# filler waits for the password field once it sent the email step, and how often it looks.
# After ENTER_SECONDS on the same screen, Enter is taken as ignored: the submit button is
# clicked once (the wait stays STEP_SECONDS in all).
STEP_SECONDS = 10.0
STEP_POLL_SECONDS = 0.25
ENTER_SECONDS = 1.5
# The final submit: how long after Enter the filler looks for a submit, before it clicks the
# form's button once.
SUBMIT_CHECK_SECONDS = 1.0
# Longest code accepted, and most single-character boxes a code is split into.
MAX_CODE = 32
MAX_BOXES = 8
# A page opened from the chat with no login form: how long the filler waits for a login
# field once it clicked the page's way in, inside the app's wait for its answer (10 s).
REACH_SECONDS = 6.0
# How long the agent's login tab stays the one a fill from the chat goes to.
ASKED_SECONDS = 30 * 60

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
  const CODE_NAMED = new RegExp('(?<![a-z])t?otp(?![a-z])|2fa|mfa|one-?time|'
    + '(verification|security|confirmation|authenticat\\\\w*)[ _-]?code|'
    + 'code[ _-]?(de[ _-]?)?(v[eé]rification|s[eé]curit[eé]|confirmation)|'
    + 'c[oó]digo[ _-]?(de[ _-]?)?(verificaci[oó]n|seguridad)|验证码', 'i');
  const NOT_CODE =
    /promo|coupon|voucher|discount|gift|referral|invit|post(al)?[ _-]?code|zip|country|dial|phone/i;
  const hintOf = (el) => [el.name, el.id, el.placeholder, el.getAttribute('aria-label')].join(' ');
  const isPassword = (el) => el instanceof HTMLInputElement && el.type === 'password';
  const scopeOf = (el) => (el && (el.form || el.closest('form'))) || document;
  const inputs = (scope) => Array.from(scope.querySelectorAll('input')).filter(shown);
  // The page's one-time code field (or the row of single-character boxes of one form), in the
  // top-level document and only where no password field shows.
  const codeFields = () => {
    const all = inputs(document);
    if (all.some(isPassword)) return [];
    const typed = all.filter((el) =>
      ['text', 'tel', 'number', ''].includes((el.getAttribute('type') || '').toLowerCase()));
    const rows = new Map();
    for (const el of typed.filter((e) => e.maxLength === 1 && !NOT_CODE.test(hintOf(e)))) {
      const scope = scopeOf(el);
      rows.set(scope, (rows.get(scope) || []).concat([el]));
    }
    const boxes = Array.from(rows.values()).find((row) => row.length >= 4 && row.length <= 8);
    if (boxes) return boxes;
    const single = typed.find((el) => {
      if (/one-time-code/i.test(el.autocomplete || '')) return true;
      const hint = hintOf(el);
      if (NOT_CODE.test(hint)) return false;
      if (CODE_NAMED.test(hint)) return true;
      const own = [el.name, el.id].map((s) => (s || '').toLowerCase());
      return own.includes('code') && (
        (el.getAttribute('inputmode') || '').toLowerCase() === 'numeric' ||
        (el.maxLength >= 4 && el.maxLength <= 10));
    });
    return single ? [single] : [];
  };
  const isCode = (el) => codeFields().includes(el);
  const userLike = (el) => textual(el) && !isCode(el) && (
    (el.getAttribute('type') || '').toLowerCase() === 'email' ||
    (el.getAttribute('inputmode') || '').toLowerCase() === 'email' ||
    /username|email/.test((el.autocomplete || '').toLowerCase()) ||
    NAMED.test(hintOf(el)));
  const kindOf = (el) => {
    if (isPassword(el)) return 'password';
    if (!textual(el)) return null;
    if (userLike(el)) return 'username';
    return inputs(scopeOf(el)).some(isPassword) ? 'username' : null;
  };
  // The page's own login form when the focus is on no login field: an email step alone
  // counts, as does a password field alone.
  const pageKind = () => {
    const fields = inputs(document);
    if (fields.some(userLike)) return 'username';
    return fields.some(isPassword) ? 'password' : null;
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
          field: el && !framed(el) ? kindOf(el) || pageKind() : null,
          code: !framed(el) && codeFields().length > 0};
}"""
)

# The field to fill, in the top-level document, checked against the origin the user was
# shown in the same run: a page that moved on answers null. A code is `index`-th box.
_TARGET_JS = (
    "({expect, want, index}) => {"
    + _FIELD_HELPERS_JS
    + """
  if (location.origin !== expect) return null;
  const el = deepFocus();
  if (el && framed(el)) return null;
  if (want === 'code') return codeFields()[index || 0] || null;
  // The focused login field and its form, else the page's own login form.
  const own = el && kindOf(el) ? el : null;
  const fields = inputs(own ? scopeOf(own) : document);
  const password = own && isPassword(own) ? own : fields.find(isPassword) || null;
  if (want === 'password') return password;
  if (own && kindOf(own) === 'username') return own;
  const before = password ? fields.slice(0, fields.indexOf(password)) : fields;
  return before.filter(userLike).pop() || (password && before.filter(textual).pop()) || null;
}"""
)

# A page with no login form, opened from the chat: its own way in ("Se connecter", "Log in",
# "Mon compte"...), a link or a button of the top-level document, by what it says first,
# then by where a link goes. Only the user's tap on the chat's fill link clicks it.
_LOGIN_WORDS = (
    "se connecter|me connecter|connexion|s'identifier|identifiez-vous|mon compte|"
    "log ?in|sign ?in|my account|account|iniciar sesi[oó]n|acceder|entrar|mi cuenta|"
    "登录|登入|我的账户"
)
_LOGIN_ENTRY_JS = (
    """() => {
  const SAYS = /^("""
    + _LOGIN_WORDS
    + """)$/i;
  const GOES = /log-?in|sign-?in|connexion|connect|account|compte|auth/i;
  const LEAVES = /log-?out|sign-?out|d[eé]conne|disconnect|register|inscri|sign-?up/i;
  const shown = (el) => {
    const r = el.getBoundingClientRect();
    const style = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && style.visibility !== 'hidden' && !el.disabled;
  };
  const words = (el) => [el.innerText, el.getAttribute('aria-label'), el.title]
    .map((t) => (t || '').replace(/\\s+/g, ' ').trim()).filter(Boolean);
  const all = Array.from(document.querySelectorAll(
    'a[href], button, [role="button"], [role="link"], input[type="submit"], input[type="button"]'
  )).filter(shown);
  const web = (el) => (el.tagName !== 'A' || /^https?:/.test(el.href))
    && !LEAVES.test([el.tagName === 'A' ? el.href : ''].concat(words(el)).join(' '));
  const says = (el) => words(el).concat([el.value || '']).some((t) => SAYS.test(t));
  const found = all.find((el) => web(el) && says(el))
    || all.find((el) => el.tagName === 'A' && web(el) && GOES.test(new URL(el.href).pathname));
  if (found) found.removeAttribute('target');
  return found || null;
}"""
)

# Kept in the scripts' own world, out of the page's reach, until a new document loads: the
# filled fields and every field that was a password then. A second layer only (the hold
# below refuses every read first): past it, the browser tools' sweep (tools/browser.py)
# still hides them from snapshots and captures.
_MARK_FILLED_JS = """(el) => {
  const filled = (window.__lineupFilled = window.__lineupFilled || new WeakSet());
  const secret = (window.__lineupSecret = window.__lineupSecret || new WeakSet());
  filled.add(el);
  secret.add(el);
  for (const input of document.querySelectorAll('input[type=password]')) secret.add(input);
}"""

# The email step's own submit button, by script click: a password manager's popup may cover
# it. Nothing when the field left the page, a password field already shows, or no button.
_SUBMIT_HEAD_JS = """(el) => {
  if (!el.isConnected) return;
  const shown = (e) => {
    const r = e.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && !e.disabled;
  };"""
_SUBMIT_CLICK_JS = """
  const form = el.form || el.closest('form');
  if (!form) return;
  const button = Array.from(form.querySelectorAll('button, input[type=submit]')).find(
    (b) => (b.getAttribute('type') || (b.tagName === 'BUTTON' ? 'submit' : '')).toLowerCase()
      === 'submit' && shown(b));
  if (button) button.click();
}"""
_SUBMIT_JS = (
    _SUBMIT_HEAD_JS
    + """
  if (Array.from(document.querySelectorAll('input[type=password]')).some(shown)) return;"""
    + _SUBMIT_CLICK_JS
)

# The final submit: before Enter, a one-shot capturing listener on the form flags that it
# was submitted (in the scripts' own world); a second look a moment later clicks the form's
# button once when Enter did nothing (a popup of an extension can swallow it).
_ARM_SUBMIT_JS = """(el) => {
  window.__lineupSubmitted = false;
  const form = el.form || el.closest('form');
  if (form) {
    form.addEventListener('submit', () => { window.__lineupSubmitted = true; },
      {capture: true, once: true});
  }
}"""
_SUBMIT_FALLBACK_JS = (
    _SUBMIT_HEAD_JS
    + """
  if (window.__lineupSubmitted) return;"""
    + _SUBMIT_CLICK_JS
)


# --- Which tabs hold a filled login ------------------------------------------------------
#
# While a tab holds one, the assistant reads nothing of it (tools/browser.py): redacting
# what it may read is an unbounded list of places a value can show, refusing every read is
# complete. The hold is kept here, keyed by the page object, never read from the page: set
# before the filler types, with the values' fingerprints, which stay here for the tab's
# lifetime (the second layer's sweep runs with them before every read of it). It ends only
# once the tab's main frame navigated (a new document, or a same-document URL change), the
# document finished loading, AND a sweep of the raw DOM finds the password nowhere: text
# nodes, every attribute, fields' values, open shadow roots, and the address split into its
# path, each query name and value and its fragment, each percent-decoded ('+' as a space),
# all case-folded. Not clean, or an address that won't decode, the tab stays held
# ("stuck") until the user moves on in the viewer; a check that can't be made holds on.

_PRIME = 2_147_483_647

# Each fingerprint variant is looked for with a rolling hash (Rabin-Karp, salted by a random
# base), a hit confirmed by its salted SHA-256; where the page has no WebCrypto (http), the
# rolling hash alone decides, erring towards a match.
FINGERPRINT_JS = """
  const P = 2147483647;
  const digest = async (text) => {
    if (!globalThis.crypto || !crypto.subtle) return null;
    const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
    return Array.from(new Uint8Array(bytes), (b) => b.toString(16).padStart(2, '0')).join('');
  };
  const confirmed = async (v, text) => {
    const hash = await digest(v.salt + text);
    return hash === null || hash === v.hash;
  };
  const rolled = (v, text) => {
    let h = 0;
    for (let i = 0; i < text.length; i++) h = (h * v.base + text.charCodeAt(i)) % P;
    return h;
  };
"""
# The page's own words never hold the password, wherever it may be.
CLEAN_JS = (
    """async (prints) => {
  if (document.readyState !== 'complete') return 'loading';"""
    + FINGERPRINT_JS
    + """
  const decode = (text) => decodeURIComponent(text.replace(/\\+/g, ' '));
  const holds = async (text, v) => {
    const n = v.length;
    if (!n || text.length < n) return false;
    let h = 0, pow = 1;
    for (let i = 0; i < n; i++) {
      h = (h * v.base + text.charCodeAt(i)) % P;
      if (i) pow = (pow * v.base) % P;
    }
    for (let i = 0; ; i++) {
      if (h === v.roll && (await confirmed(v, text.substr(i, n)))) return true;
      if (i + n >= text.length) return false;
      h = (h - ((text.charCodeAt(i) * pow) % P) + P) % P;
      h = (h * v.base + text.charCodeAt(i + n)) % P;
    }
  };
  const texts = [location.href, document.body ? document.body.innerText : ''];
  try {
    texts.push(decode(location.pathname), decode(location.hash.slice(1)));
    for (const pair of location.search.slice(1).split('&')) {
      const at = pair.indexOf('=');
      texts.push(decode(at < 0 ? pair : pair.slice(0, at)));
      if (at >= 0) texts.push(decode(pair.slice(at + 1)));
    }
  } catch {
    return 'undecodable';
  }
  const roots = [document];
  for (let r = 0; r < roots.length; r++) {
    const walker = document.createTreeWalker(roots[r], NodeFilter.SHOW_ALL);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      if (node.nodeType !== Node.ELEMENT_NODE) {
        if (typeof node.data === 'string') texts.push(node.data);
        continue;
      }
      if (node.shadowRoot) roots.push(node.shadowRoot);
      for (const attribute of node.attributes) texts.push(attribute.value);
      if (typeof node.value === 'string') texts.push(node.value);
    }
  }
  const variants = prints.flatMap((print) => print.variants);
  for (const text of texts) {
    const forms = [text];
    if (/[%+]/.test(text)) {
      try {
        forms.push(decode(text));
      } catch {}
    }
    for (const form of new Set(forms.flatMap((one) => [one, one.toLowerCase()]))) {
      for (const v of variants) if (await holds(form, v)) return 'shown';
    }
  }
  return 'clean';
}"""
)
_TABS: weakref.WeakKeyDictionary[Any, dict[str, Any]] = weakref.WeakKeyDictionary()


def hold_login(page: Any, print_: dict[str, Any] | None = None, *, password: bool = True) -> None:
    """Holds the tab from now on; `print_` is a value's fingerprint (Secret.fingerprint),
    and only a password's absence lets the hold go (a site may well show the login name)."""
    state = _TABS.get(page)
    if state is None:
        state = _TABS[page] = {"held": True, "moved": False, "stuck": False}
        state.update(prints=[], release=[])

        def navigated(frame: Any) -> None:
            if frame == getattr(page, "main_frame", None):
                state["moved"] = True

        on = getattr(page, "on", None)
        if on is not None:
            on("framenavigated", navigated)
            on("close", lambda *_: _TABS.pop(page, None))
    state.update(held=True, stuck=False)
    if print_ is not None:
        state["prints"].append(print_)
        if password:
            state["release"].append(print_)


async def login_held(page: Any) -> bool:
    """Whether the tab still holds a login the filler typed (see above)."""
    state = _TABS.get(page)
    if state is None or not state["held"]:
        return False
    if not state["moved"]:
        return True
    try:
        verdict = await _release_verdict(page, state["release"])
    except Exception:  # noqa: BLE001 - not checked: still held
        return True
    if verdict == "loading":
        return True
    state["moved"] = False
    if verdict != "clean":
        state["stuck"] = True
        return True
    state.update(held=False, stuck=False)
    return False


async def _release_verdict(page: Any, prints: list[dict[str, Any]]) -> str:
    """'clean' only when the main frame and every frame of the page were swept clean; a
    frame from another origin or a closed shadow root, which no sweep can read, is
    'unreadable'."""
    verdict = await page.evaluate(CLEAN_JS, prints)
    if verdict != "clean":
        return str(verdict)
    main = getattr(page, "main_frame", None)
    origin = origin_of(str(page.url))
    for frame in getattr(page, "frames", None) or ():
        if frame is main:
            continue
        url = str(frame.url or "")
        if not url.startswith("about:") and origin_of(url) != origin:
            return "unreadable"
        verdict = await frame.evaluate(CLEAN_JS, prints)
        if verdict != "clean":
            return str(verdict)
    return "unreadable" if await _closed_shadow_root(page) else "clean"


async def _closed_shadow_root(page: Any) -> bool:
    """Whether the page has a closed shadow root, which its own scripts can't read."""
    session = await page.context.new_cdp_session(page)
    try:
        tree = await session.send("DOM.getDocument", {"depth": -1, "pierce": True})
    finally:
        await session.detach()
    nodes = [tree["root"]]
    while nodes:
        node = nodes.pop()
        for root in node.get("shadowRoots", ()):
            if root.get("shadowRootType") == "closed":
                return True
            nodes.append(root)
        nodes.extend(node.get("children", ()))
        if node.get("contentDocument"):
            nodes.append(node["contentDocument"])
    return False


def login_stuck(page: Any) -> bool:
    """The page moved on but still shows the password: only the user can go on."""
    return bool((_TABS.get(page) or {}).get("stuck"))


def tab_filled(page: Any) -> bool:
    """The filler typed into this tab once: every read of it is swept, for its lifetime."""
    return page in _TABS


def login_prints(page: Any) -> list[dict[str, Any]]:
    """The fingerprints of what was filled on this tab, for the second layer's sweep."""
    return list((_TABS.get(page) or {}).get("prints") or ())


def _variant(form: str, salt: str) -> dict[str, Any]:
    units = form.encode("utf-16-le")
    base = secrets.randbelow(1 << 20) + 256
    roll = 0
    for i in range(0, len(units), 2):
        roll = (roll * base + int.from_bytes(units[i : i + 2], "little")) % _PRIME
    return {
        "salt": salt,
        "hash": hashlib.sha256((salt + form).encode()).hexdigest(),
        "length": len(units) // 2,
        "base": base,
        "roll": roll,
    }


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

    def fingerprint(self) -> dict[str, Any]:
        """Salted hashes of the value, never the value: the value as written (its SHA-256,
        its length in the page's UTF-16 units and a rolling hash), and the same for its
        lower-case form (`variants`), which CLEAN_JS looks for anywhere in the page, decoded
        where it is an address."""
        salt = secrets.token_hex(16)
        value = self._data.decode()
        variants = [_variant(form, salt) for form in dict.fromkeys([value, value.lower()])]
        return {**variants[0], "variants": variants}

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
        # The tab the assistant opened a login on (request_login), while it is open and
        # for ASKED_SECONDS: a fill started from the chat goes there, not to whichever tab
        # the user last looked at.
        self._asked: weakref.ref[Any] | None = None
        self._asked_at = 0.0

    def ask(self, page: Any) -> None:
        """The assistant needs the user's login on this tab (the chat's fill link)."""
        try:
            self._asked = weakref.ref(page)
        except TypeError:
            self._asked = lambda: page  # type: ignore[assignment]
        self._asked_at = time.monotonic()

    def asked(self) -> Any:
        """The tab the assistant asked a login on, if it is still open and recent."""
        page = self._asked() if self._asked is not None else None
        if page is None or time.monotonic() - self._asked_at > ASKED_SECONDS:
            return None
        closed = getattr(page, "is_closed", None)
        if closed is not None and closed():
            return None
        return page

    async def _page(self, chat: bool) -> Any:
        return (self.asked() if chat else None) or await self._visible_page()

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

    async def focused(
        self, page: Any = None, *, chat: bool = False, expect: str | None = None
    ) -> dict[str, Any]:
        """The login field of the page the user sees (``chat``: the tab the assistant asked
        a login on): the focused one, else the page's own login form; its kind
        (``username``, ``password`` or None), whether the page asks a one-time ``code``, the
        page's origin and site, and whether focus is in a frame. The page's way in is never
        clicked when it asks a code or the caller ``expect``s one."""
        lock = await self._locked()
        try:
            page = page or await self._page(chat)
            state = await self._state(page)
            if (
                chat
                and expect != "code"
                and state.get("origin")
                and not state.get("field")
                and not state.get("code")
                and not state.get("in_frame")
            ):
                # Opened from the chat on a page with no login form: the page's own way
                # in, clicked for the user, who never has to open the browser for it.
                if await self._reach_login(page):
                    state = await self._state(page)
            url = str(getattr(page, "url", "") or "")
            origin = origin_of(url)
            if not origin:
                return {
                    "field": None,
                    "code": False,
                    "origin": None,
                    "site": None,
                    "in_frame": False,
                }
        finally:
            lock.release()
        same = state.get("origin") == origin
        return {
            "field": state.get("field") if same else None,
            "code": bool(state.get("code")) and same,
            "origin": origin,
            "site": registrable(urlsplit(url).hostname or "") or (urlsplit(url).hostname or ""),
            "in_frame": bool(state.get("in_frame")) and same,
        }

    @staticmethod
    async def _state(page: Any) -> dict[str, Any]:
        """Where the page stands (``_FOCUS_JS``); empty while it loads or on no site."""
        if not origin_of(str(getattr(page, "url", "") or "")):
            return {}
        try:
            return await page.evaluate(_FOCUS_JS) or {}
        except Exception:  # noqa: BLE001 - a page loading: nothing focused yet
            return {}

    async def _reach_login(self, page: Any) -> bool:
        """Clicks the page's login link or button and waits for a login field (on the same
        page or the next one); whether one showed. Nothing is typed here."""
        try:
            handle = await page.evaluate_handle(_LOGIN_ENTRY_JS)
        except Exception:  # noqa: BLE001 - the page went away: nothing to click
            return False
        element = handle.as_element()
        if element is None:
            await handle.dispose()
            return False
        try:
            try:
                await element.click(timeout=2_000)
            except Exception:  # noqa: BLE001 - covered by a banner: the element's own click
                try:
                    await element.evaluate("(el) => el.click()")
                except Exception:  # noqa: BLE001 - the page moved on as it was clicked
                    log.info("Password fill: the login entry went away as it was clicked")
        finally:
            try:
                await handle.dispose()
            except Exception:  # noqa: BLE001, S110 - the page went away: nothing to free
                pass
        loop = asyncio.get_running_loop()
        deadline = loop.time() + REACH_SECONDS
        while loop.time() < deadline:
            await asyncio.sleep(STEP_POLL_SECONDS)
            if (await self._state(page)).get("field"):
                return True
        log.info("Password fill: no login field showed after the page's login entry")
        return False

    async def fill(
        self,
        origin: str,
        username: Secret | None,
        password: Secret | None,
        *,
        page: Any = None,
        chat: bool = False,
        submit: bool = False,
    ) -> list[str]:
        """Types the values into the page's login form, only on ``origin``; the fields
        filled. ``submit``: then sends the form, as Enter in its last field would. The
        values are wiped whatever happens."""
        try:
            lock = await self._locked()
            try:
                page = page or await self._page(chat)
                return await self._fill(page, origin, username, password, submit=submit)
            finally:
                lock.release()
        finally:
            for value in (username, password):
                if value is not None:
                    value.wipe()

    async def _fill(
        self,
        page: Any,
        origin: str,
        username: Secret | None,
        password: Secret | None,
        *,
        submit: bool = False,
    ) -> list[str]:
        await self._guard(page, origin)
        filled: list[str] = []
        last = None
        handles: list[Any] = []
        try:
            if username:
                found = await self._target(page, origin, "username")
                if found is not None:
                    handles.append(found[0])
                    last = await self._type(page, found[1], username, "username")
                    filled.append("username")
            if password:
                found = await self._target(page, origin, "password")
                if found is None and last is not None:
                    # A login in two steps: the email goes first, the password field shows
                    # on the next screen, of the same origin or the same site over https.
                    found = await self._next_step(page, origin, last)
                if found is not None:
                    handles.append(found[0])
                    last = await self._type(page, found[1], password, "password")
                    filled.append("password")
            if not filled:
                raise FillRefused(
                    "no_field", "No login field on the page: open the site's login page first."
                )
            if submit and last is not None:
                await self._send(page, last)
        finally:
            await self._dispose(handles)
        return filled

    async def _guard(self, page: Any, origin: str) -> None:
        """Nothing is typed unless the tab is on exactly ``origin``, over https, and the
        focus is not in a frame."""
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

    @staticmethod
    async def _dispose(handles: list[Any]) -> None:
        for handle in handles:
            try:
                await handle.dispose()
            except Exception:  # noqa: BLE001, S110 - the page went away: nothing to free
                pass

    async def fill_code(
        self,
        origin: str,
        code: Secret,
        *,
        page: Any = None,
        chat: bool = False,
        submit: bool = False,
    ) -> list[str]:
        """Types a one-time code into the page's code field (or one character into each of its
        split boxes), only on ``origin``, never relaxed to the same site; ``submit`` then sends
        the form. The code is wiped whatever happens."""
        try:
            lock = await self._locked()
            try:
                page = page or await self._page(chat)
                await self._guard(page, origin)
                handles: list[Any] = []
                elements: list[Any] = []
                try:
                    for index in range(MAX_BOXES):
                        found = await self._target(page, origin, "code", index)
                        if found is None:
                            break
                        handles.append(found[0])
                        elements.append(found[1])
                    if not elements:
                        raise FillRefused("no_field", "No code field on the page: nothing typed.")
                    text = code.reveal()
                    parts = [text] if len(elements) == 1 else list(text)
                    if len(parts) != len(elements):
                        raise FillRefused(
                            "no_field", "The code does not fit the page's boxes: nothing typed."
                        )
                    hold_login(page, code.fingerprint(), password=False)
                    for element, part in zip(elements, parts, strict=True):
                        await self._set(element, part, "code")
                    if submit:
                        await self._send(page, elements[-1])
                finally:
                    await self._dispose(handles)
                return ["code"]
            finally:
                lock.release()
        finally:
            code.wipe()

    async def _target(
        self, page: Any, origin: str, want: str, index: int = 0
    ) -> tuple[Any, Any] | None:
        """The page's field for ``want``, resolved in the script that checks the origin."""
        handle = await page.evaluate_handle(
            _TARGET_JS, {"expect": origin, "want": want, "index": index}
        )
        element = handle.as_element()
        if element is None:
            await handle.dispose()
            return None
        return handle, element

    async def _type(self, page: Any, element: Any, value: Secret, want: str) -> Any:
        hold_login(page, value.fingerprint(), password=want == "password")
        await self._set(element, value.reveal(), want)
        return element

    @staticmethod
    async def _set(element: Any, text: str, want: str) -> None:
        try:
            await element.fill(text, timeout=5_000)
            await element.evaluate(_MARK_FILLED_JS)
        except Exception:  # noqa: BLE001 - its message may quote what was typed
            log.warning("Password fill: the %s field refused the value", want)
            raise FillRefused(
                "origin_changed", "The page changed while typing: try again."
            ) from None

    async def _send(self, page: Any, element: Any) -> None:
        """Sends the form: Enter in its last field, then, when nothing was submitted a moment
        later (a popup swallowing the key) and the page did not move, its button once."""
        url = str(getattr(page, "url", "") or "")
        armed = True
        try:
            await element.evaluate(_ARM_SUBMIT_JS)
        except Exception as exc:  # noqa: BLE001 - the page moved on already
            armed = False
            log.info("Password fill: arming the submit gave %s", type(exc).__name__)
        await self._press_enter(element)
        if not armed:
            return
        await asyncio.sleep(SUBMIT_CHECK_SECONDS)
        if str(getattr(page, "url", "") or "") != url:
            return
        try:
            await element.evaluate(_SUBMIT_FALLBACK_JS)
        except Exception as exc:  # noqa: BLE001 - the page moved on as the form went
            log.info("Password fill: the submit check gave %s", type(exc).__name__)

    async def _press_enter(self, element: Any) -> None:
        try:
            await element.press("Enter", timeout=5_000)
        except Exception as exc:  # noqa: BLE001 - the page moved on as the form went
            log.info("Password fill: Enter on the form gave %s", type(exc).__name__)

    async def _click_submit(self, element: Any) -> None:
        try:
            await element.evaluate(_SUBMIT_JS)
        except Exception as exc:  # noqa: BLE001 - the page moved on as the form went
            log.info("Password fill: the form's submit button gave %s", type(exc).__name__)

    async def _next_step(self, page: Any, origin: str, element: Any) -> tuple[Any, Any] | None:
        """Sends the email step and waits for the password field of the next screen: on the
        same origin, or on another host of the same site over https, an
        identity provider's own subdomain say. Enter ignored (a popup swallowing the
        key), the form's submit button is clicked once. None when the field doesn't show in
        time, or the page left the site."""
        await self._press_enter(element)
        loop = asyncio.get_running_loop()
        started = loop.time()
        deadline = started + STEP_SECONDS
        clicked = False
        while loop.time() < deadline:
            await asyncio.sleep(STEP_POLL_SECONDS)
            url = str(getattr(page, "url", "") or "")
            current = origin_of(url)
            if current != origin and not (
                current.startswith("https://")
                and urlsplit(current).port is None
                and site_of(url)
                and site_of(url) == site_of(origin)
            ):
                log.info("Password fill: the email step left %s: no password typed", origin)
                return None
            try:
                found = await self._target(page, current, "password")
            except Exception:  # noqa: BLE001, S112 - the next screen is loading
                continue
            if found is not None:
                return found
            if not clicked and current == origin and loop.time() - started >= ENTER_SECONDS:
                clicked = True
                await self._click_submit(element)
        return None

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

    async def fill_from_vault(
        self, origin: str, *, page: Any = None, chat: bool = False, submit: bool = False
    ) -> tuple[str, list[str]]:
        """Looks the page's login up in the vaults, by its top-level address at fill time
        (the item's exact host unless the item's match rule says otherwise), and types it;
        the vault's name and the fields."""
        if not self.vaults:
            raise FillRefused("no_vault", "No password vault is set up on this server.")
        lock = await self._locked()
        found: list[tuple[str, VaultLogin]] = []
        try:
            page = page or await self._page(chat)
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
            return name, await self._fill(
                page, origin, login.username, login.password, submit=submit
            )
        finally:
            lock.release()
            for _, login in found:
                login.wipe()
