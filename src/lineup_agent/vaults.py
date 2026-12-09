"""Password vaults the remote browser's filler reads (password_fill.py), off by default.

Each vault answers one question: the logins whose address matches the page's (``matches``):
the exact host the item holds, unless the item's own rule says otherwise (Bitwarden's base
domain, host, starts with, exact; a regular expression never matches here). Only the filler
asks it, with the address of the https page open in the browser; the model never calls a
vault and never sees what it holds (tools/vault_fill.py returns "filled" or "no login for
this site"). The user is told to keep a dedicated vault, holding only the logins the
assistant may use.

- **Bitwarden and Vaultwarden** (``BitwardenVault``): a dedicated account signs in with its
  personal API key, and the vault is decrypted here with that account's password, as
  Bitwarden's own apps do (its KDF, the user key, the organization keys); only logins, of
  one collection when ``BITWARDEN_COLLECTION`` says so. Needs the ``bitwarden`` extra.
- **1Password** (``OnePasswordVault``): a service account token that reads one vault,
  through 1Password's official SDK, read-only calls only. Needs the ``onepassword`` extra.

Another provider is a class with ``name``, ``label`` and ``async logins(url)``, built in
``build_vaults``. Apple Passwords has no server API: the phone's AutoFill covers it.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

from lineup_agent.config import Settings
from lineup_agent.password_fill import Secret, Vault, VaultLogin, registrable

log = logging.getLogger(__name__)

TIMEOUT = 20.0
# Bitwarden's device type for a command-line client on Linux, which this is closest to.
DEVICE_TYPE = "25"
# Bitwarden's cipher type of a login, and its URI match rules (UriMatchType).
LOGIN = 1
BASE_DOMAIN, HOST, STARTS_WITH, EXACT, REGEX, NEVER = range(6)


class VaultError(Exception):
    """A vault could not be read; the message names no secret."""


DEFAULT_PORTS = {"http": 80, "https": 443}


@dataclass(frozen=True)
class _Address:
    scheme: str
    host: str
    # As written, and with the scheme's default filled in.
    port: int | None
    effective_port: int | None
    path: str
    query: str
    userinfo: bool


def _ascii_host(host: str, *, page: bool) -> str:
    """The host as the browser speaks it. A page's host is taken as Chrome reports it (already
    ASCII, punycode for an international name): a non-ASCII one matches nothing. A vault
    item's international name is encoded the way browsers do (UTS #46, non-transitional,
    with the idna package httpx brings), never folded: ``faß.de`` stays apart from
    ``fass.de``. Without the package, such an item matches nothing."""
    if host.isascii():
        return host.lower()
    if page:
        return ""
    try:
        import idna
    except ImportError:
        return ""
    try:
        return idna.encode(host, uts46=True, transitional=False).decode("ascii").lower()
    except (UnicodeError, idna.IDNAError):
        return ""


def _address(text: str, *, page: bool = False) -> _Address | None:
    """An address parsed for comparison: lower-case ASCII host without its final dot, ports
    resolved; None when it can't be read. A bare name is taken as https."""
    text = text.strip()
    if "://" not in text:
        text = "https://" + text
    try:
        parts = urlsplit(text)
        port = parts.port
        host = _ascii_host((parts.hostname or "").rstrip("."), page=page)
    except ValueError:
        return None
    if not host:
        return None
    scheme = parts.scheme.lower()
    return _Address(
        scheme,
        host,
        port,
        port or DEFAULT_PORTS.get(scheme),
        parts.path or "/",
        parts.query,
        "@" in parts.netloc,
    )


def _path_starts(path: str, prefix: str) -> bool:
    """``path`` is ``prefix`` or under it, on a ``/`` boundary (``/account`` covers
    ``/account/x`` but never ``/accountevil``)."""
    if path == prefix or prefix == "/":
        return True
    return path.startswith(prefix if prefix.endswith("/") else prefix + "/")


def match(uri: str, url: str, rule: int | None = None) -> bool:
    """Whether a login's address fits the page's ``url``.

    Without a rule of its own, the item's exact host (and port when it names one): a login
    for ``www.shop.example`` is not given to ``user-content.shop.example``. With Bitwarden's
    rules: ``BASE_DOMAIN`` the same registrable domain, ``HOST`` the same host and port,
    ``STARTS_WITH`` the same scheme, host and port, then a path under the item's on a ``/``
    boundary, ``EXACT`` the same scheme, host, port, path and query; ``REGEX`` and ``NEVER``
    never match. Both addresses are parsed, never compared as text, and a page address
    carrying a user name (``https://shop.example@evil.example/``) matches nothing.
    """
    if not uri or not url or rule in (REGEX, NEVER):
        return False
    page, item = _address(url, page=True), _address(uri)
    if page is None or item is None or page.userinfo or item.userinfo:
        return False
    if rule == BASE_DOMAIN:
        site = registrable(item.host)
        return bool(site) and site == registrable(page.host)
    if rule in (STARTS_WITH, EXACT):
        if (item.scheme, item.host, item.effective_port) != (
            page.scheme,
            page.host,
            page.effective_port,
        ):
            return False
        if rule == EXACT or item.query:
            return (item.path, item.query) == (page.path, page.query)
        return _path_starts(page.path, item.path)
    if item.host != page.host:
        return False
    # An item that names no port fills only the scheme's own port, never another service
    # on the same host.
    return item.port == page.effective_port if item.port else page.port is None


def matches(uris: list[str], url: str) -> bool:
    """Whether one of a login's addresses fits the page, by exact host."""
    return any(match(u, url) for u in uris)


# --- Bitwarden and Vaultwarden ----------------------------------------------------------


def _endpoints(url: str) -> tuple[str, str]:
    """The API and identity addresses for the server the user named."""
    url = url.rstrip("/")
    host = (urlsplit(url).hostname or "").lower()
    for cloud in ("bitwarden.com", "bitwarden.eu"):
        if host in (cloud, f"vault.{cloud}"):
            return f"https://api.{cloud}", f"https://identity.{cloud}"
    return f"{url}/api", f"{url}/identity"


def _field(data: dict[str, Any], name: str) -> Any:
    """A field of Bitwarden's answers, PascalCase (older servers) or camelCase."""
    if name in data:
        return data[name]
    for key, value in data.items():
        if key.lower() == name.lower():
            return value
    return None


def _master_key(password: str, email: str, kdf: dict[str, Any]) -> bytes:
    kind = int(_field(kdf, "kdf") or 0)
    iterations = int(_field(kdf, "kdfIterations") or 600_000)
    salt = email.strip().lower().encode()
    if kind == 0:
        return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations, 32)
    if kind == 1:
        from argon2.low_level import Type, hash_secret_raw

        return hash_secret_raw(
            password.encode(),
            hashlib.sha256(salt).digest(),
            time_cost=iterations,
            memory_cost=int(_field(kdf, "kdfMemory") or 64) * 1024,
            parallelism=int(_field(kdf, "kdfParallelism") or 4),
            hash_len=32,
            type=Type.ID,
        )
    raise VaultError(f"Unknown Bitwarden KDF {kind}.")


def _expand(key: bytes, info: bytes) -> bytes:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDFExpand

    return HKDFExpand(hashes.SHA256(), 32, info).derive(key)


def stretch(master_key: bytes) -> bytes:
    """The 64-byte key (encryption, then MAC) the master key opens the user key with."""
    return _expand(master_key, b"enc") + _expand(master_key, b"mac")


def decrypt(enc: str, key: bytes) -> bytes:
    """A Bitwarden EncString of type 2 (AES-256-CBC with HMAC-SHA256), checked first."""
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    kind, _, rest = enc.partition(".")
    if kind != "2" or len(key) != 64:
        raise VaultError("Unsupported Bitwarden encryption.")
    try:
        iv, data, mac = (base64.b64decode(part) for part in rest.split("|"))
    except ValueError as exc:
        raise VaultError("Malformed Bitwarden value.") from exc
    expected = hmac.new(key[32:], iv + data, hashlib.sha256).digest()
    if not hmac.compare_digest(expected, mac):
        raise VaultError("A Bitwarden value failed its check (wrong password?).")
    decryptor = Cipher(algorithms.AES(key[:32]), modes.CBC(iv)).decryptor()
    padded = decryptor.update(data) + decryptor.finalize()
    unpadder = padding.PKCS7(128).unpadder()
    return unpadder.update(padded) + unpadder.finalize()


def decrypt_rsa(enc: str, private_der: bytes) -> bytes:
    """An organization key, sealed for the account (EncString type 4: RSA-OAEP, SHA-1)."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa

    kind, _, data = enc.partition(".")
    if kind not in ("3", "4"):
        raise VaultError("Unsupported Bitwarden key sealing.")
    private = serialization.load_der_private_key(private_der, password=None)
    if not isinstance(private, rsa.RSAPrivateKey):
        raise VaultError("The account's key is not RSA.")
    digest = hashes.SHA256() if kind == "3" else hashes.SHA1()  # noqa: S303 - Bitwarden's type 4
    return private.decrypt(
        base64.b64decode(data.split("|")[0]),
        padding.OAEP(mgf=padding.MGF1(digest), algorithm=digest, label=None),
    )


class BitwardenVault:
    name = "bitwarden"
    label = "Bitwarden"

    def __init__(
        self,
        url: str,
        email: str,
        client_id: str,
        client_secret: str,
        password: str,
        *,
        collection: str | None = None,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        self.api, self.identity = _endpoints(url)
        self.email = email
        self.client_id = client_id
        self._client_secret = Secret(client_secret)
        self._password = Secret(password)
        self.collection = collection or None
        self.http = http
        # One stable device per API key: Bitwarden lists the devices an account signed in from.
        self.device = str(uuid.uuid5(uuid.NAMESPACE_URL, f"lineup:{client_id}"))

    def __repr__(self) -> str:
        return f"BitwardenVault({self.api})"

    async def _client(self) -> httpx.AsyncClient:
        if self.http is None:
            from lineup_agent.feature_settings import guarded_client

            # A Vaultwarden at home is on the home network: private addresses are allowed,
            # never loopback nor the metadata address (feature_settings.guarded_transport).
            self.http = guarded_client(lan=True)
        return self.http

    async def _post(self, url: str, **kwargs: Any) -> dict[str, Any]:
        client = await self._client()
        try:
            resp = await client.post(url, timeout=TIMEOUT, **kwargs)
        except httpx.HTTPError as exc:
            raise VaultError(f"Bitwarden unreachable ({type(exc).__name__}).") from None
        if not resp.is_success:
            raise VaultError(f"Bitwarden answered {resp.status_code}.")
        return resp.json()

    async def _session(self) -> tuple[str, dict[str, Any]]:
        """Signs in with the API key; the token and the sign-in's answer (its keys, KDF)."""
        token = await self._post(
            f"{self.identity}/connect/token",
            data={
                "grant_type": "client_credentials",
                "scope": "api",
                "client_id": self.client_id,
                "client_secret": self._client_secret.reveal(),
                "deviceType": DEVICE_TYPE,
                "deviceIdentifier": self.device,
                "deviceName": "lineup",
            },
        )
        access = _field(token, "access_token")
        if not access:
            raise VaultError("Bitwarden gave no token.")
        return str(access), token

    async def _kdf(self, token: dict[str, Any]) -> dict[str, Any]:
        if _field(token, "Kdf") is not None and _field(token, "KdfIterations") is not None:
            return token
        return await self._post(f"{self.identity}/accounts/prelogin", json={"email": self.email})

    async def _sync(self, access: str) -> dict[str, Any]:
        client = await self._client()
        try:
            resp = await client.get(
                f"{self.api}/sync",
                params={"excludeDomains": "true"},
                headers={"Authorization": f"Bearer {access}"},
                timeout=TIMEOUT,
            )
        except httpx.HTTPError as exc:
            raise VaultError(f"Bitwarden unreachable ({type(exc).__name__}).") from None
        if not resp.is_success:
            raise VaultError(f"Bitwarden answered {resp.status_code}.")
        return resp.json()

    async def logins(self, url: str) -> list[VaultLogin]:
        access, token = await self._session()
        kdf = await self._kdf(token)
        stretched = stretch(_master_key(self._password.reveal(), self.email, kdf))
        protected = _field(token, "Key")
        sync = await self._sync(access)
        profile = _field(sync, "profile") or {}
        protected = protected or _field(profile, "key")
        if not protected:
            raise VaultError("Bitwarden gave no account key.")
        user_key = decrypt(str(protected), stretched)
        org_keys: dict[str, bytes] = {}
        organizations = _field(profile, "organizations") or []
        if organizations:
            private_enc = _field(token, "PrivateKey") or _field(profile, "privateKey")
            if private_enc:
                private = decrypt(str(private_enc), user_key)
                for org in organizations:
                    sealed = _field(org, "key")
                    if sealed:
                        org_keys[str(_field(org, "id"))] = decrypt_rsa(str(sealed), private)
        found: list[VaultLogin] = []
        for cipher in _field(sync, "ciphers") or []:
            login = self._login(cipher, url, user_key, org_keys)
            if login is not None:
                found.append(login)
        return found

    def _login(
        self, cipher: dict[str, Any], url: str, user_key: bytes, org_keys: dict[str, bytes]
    ) -> VaultLogin | None:
        if _field(cipher, "type") != LOGIN or _field(cipher, "deletedDate"):
            return None
        if self.collection and self.collection not in (_field(cipher, "collectionIds") or []):
            return None
        org = _field(cipher, "organizationId")
        key = org_keys.get(str(org)) if org else user_key
        if key is None:
            return None
        try:
            if item_key := _field(cipher, "key"):
                key = decrypt(str(item_key), key)
            login = _field(cipher, "login") or {}
            # Each address with its own rule; none: the exact host (match()).
            if not any(
                match(decrypt(str(_field(u, "uri")), key).decode(), url, _field(u, "match"))
                for u in (_field(login, "uris") or [])
                if _field(u, "uri") and _field(u, "match") not in (REGEX, NEVER)
            ):
                return None
            username = _field(login, "username")
            password = _field(login, "password")
            name = _field(cipher, "name")
            return VaultLogin(
                decrypt(str(name), key).decode() if name else "",
                Secret(decrypt(str(username), key).decode() if username else ""),
                Secret(decrypt(str(password), key).decode() if password else ""),
            )
        except (VaultError, ValueError) as exc:
            log.warning("Bitwarden: a login could not be read (%s)", type(exc).__name__)
            return None


# --- 1Password ------------------------------------------------------------------------------


class OnePasswordVault:
    """1Password through its official SDK, with a service account token that reads one vault.
    ``client`` builds the SDK's client (a stand-in in tests)."""

    name = "onepassword"
    label = "1Password"

    def __init__(
        self,
        token: str,
        vault: str,
        *,
        client: Callable[[str], Awaitable[Any]] | None = None,
    ) -> None:
        self._token = Secret(token)
        self.vault = vault
        self._make = client or _sdk_client
        self._sdk: Any = None

    def __repr__(self) -> str:
        return f"OnePasswordVault({self.vault})"

    async def _client(self) -> Any:
        if self._sdk is None:
            self._sdk = await self._make(self._token.reveal())
        return self._sdk

    async def _overviews(self) -> list[Any]:
        items = (await self._client()).items
        if hasattr(items, "list"):
            return list(await items.list(self.vault))
        # SDK releases before 0.2 listed through an async iterator.
        return [item async for item in await items.list_all(self.vault)]

    async def logins(self, url: str) -> list[VaultLogin]:
        found: list[VaultLogin] = []
        client = await self._client()
        for overview in await self._overviews():
            if _plain_enum(getattr(overview, "category", "")) != "login":
                continue
            if _plain_enum(getattr(overview, "state", "")) == "archived":
                continue
            websites = getattr(overview, "websites", None)
            item = None
            if websites is None:
                item = await client.items.get(self.vault, overview.id)
                websites = getattr(item, "websites", None) or []
            # The website's exact host; one 1Password says never to fill is left out.
            if not matches(
                [
                    str(getattr(w, "url", "") or "")
                    for w in websites
                    if _plain_enum(getattr(w, "autofill_behavior", "")) != "never"
                ],
                url,
            ):
                continue
            item = item or await client.items.get(self.vault, overview.id)
            username, password = "", ""
            for field in getattr(item, "fields", None) or []:
                kind = _plain_enum(getattr(field, "field_type", ""))
                ident = str(getattr(field, "id", "")).lower()
                value = str(getattr(field, "value", "") or "")
                if ident == "username" or (not username and kind.endswith("text") and value):
                    username = username or value
                if ident == "password" or (not password and kind.endswith("concealed")):
                    password = password or value
            found.append(
                VaultLogin(
                    str(getattr(item, "title", "") or ""), Secret(username), Secret(password)
                )
            )
        return found


def _plain_enum(value: Any) -> str:
    """The SDK's enums (ItemCategory.LOGIN, ItemFieldType.CONCEALED) as their lower-case value."""
    return str(getattr(value, "value", value) or "").lower()


async def _sdk_client(token: str) -> Any:
    from onepassword.client import Client

    return await Client.authenticate(
        auth=token, integration_name="Lineup", integration_version="1.0"
    )


# --- Built from the settings ------------------------------------------------------------------


def _plain(value: Any) -> str:
    return value.get_secret_value() if hasattr(value, "get_secret_value") else str(value or "")


def bitwarden_ready(settings: Settings) -> bool:
    return bool(
        settings.bitwarden_url
        and settings.bitwarden_email
        and settings.bitwarden_client_id
        and settings.bitwarden_client_secret
        and settings.bitwarden_password
    )


def onepassword_ready(settings: Settings) -> bool:
    return bool(settings.onepassword_token and settings.onepassword_vault)


def build_vaults(settings: Settings, http: httpx.AsyncClient | None = None) -> list[Vault]:
    """The vaults the user turned on and set up, in that order: Bitwarden, then 1Password."""
    vaults: list[Vault] = []
    if settings.bitwarden_enabled and bitwarden_ready(settings):
        vaults.append(
            BitwardenVault(
                settings.bitwarden_url,
                settings.bitwarden_email or "",
                settings.bitwarden_client_id or "",
                _plain(settings.bitwarden_client_secret),
                _plain(settings.bitwarden_password),
                collection=settings.bitwarden_collection,
                http=http,
            )
        )
    if settings.onepassword_enabled and onepassword_ready(settings):
        vaults.append(
            OnePasswordVault(_plain(settings.onepassword_token), settings.onepassword_vault or "")
        )
    return vaults
