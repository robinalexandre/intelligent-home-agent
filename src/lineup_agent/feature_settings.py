"""The settings of each feature, set from the Lineup app (docs/hub-api.md §2.8): what the
app's Configure sheet asks, how each answer is checked, where it is kept, and a cheap test
of the connection where there is one.

``CONFIGS`` describes, for a feature of ``hub_features.FEATURES``, the settings it takes:
each a ``Field`` of one kind (text, url, number, choice, toggle, secret, host, list,
objects, or a button to another screen of the app). The server is the source of truth: the
app draws the sheet from ``GET /features/{name}/settings`` and never knows a feature's
settings by itself.

What the app sets is kept in ``HUB_DIR``, readable by the agent's user only, and wins over
``.env`` at startup (``apply``): a Docker install reads ``.env`` as its environment and
cannot write it, and a ``.env`` kept elsewhere (a secret manager) stays the default.

- ``server-settings.json``: the values that are no secret; in the hub's backup.
- ``server-secrets.json``: the secrets (keys, tokens, passwords) and the lists that hold
  one (the connectors). Never served, never logged, left out of the backup like the code
  hosts' tokens: entering a key again is safer than an archive that holds it.

A setting removed in the app is kept as ``null``: blank at startup, whatever ``.env`` says.
"""

from __future__ import annotations

import asyncio
import importlib.util
import ipaddress
import json
import logging
import os
import re
import tempfile
import threading
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

import httpcore
import httpx
from pydantic import BaseModel, SecretStr, ValidationError

from lineup_agent import dev_providers
from lineup_agent.activities import CATALOG
from lineup_agent.config import Settings

log = logging.getLogger(__name__)

VALUES_FILE = "server-settings.json"
SECRETS_FILE = "server-secrets.json"
KINDS = (
    "text",
    "url",
    "number",
    "choice",
    "toggle",
    "secret",
    "host",
    "list",
    "objects",
    "sign_in",
)
TEXT_LIMIT = 500
SECRET_LIMIT = 4096
LIST_LIMIT = 50
OBJECTS_LIMIT = 20
TEST_TIMEOUT = 10.0


def _l(en: str, fr: str, es: str, zh: str) -> dict[str, str]:
    return {"en": en, "fr": fr, "es": es, "zh": zh}


def say(words: dict[str, str], language: str) -> str:
    return words.get(language) or words["en"]


# --- The schema -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Field:
    """One setting the Configure sheet asks for.

    - ``key``: its name in ``.env`` (``HA_URL``); ``Settings`` has it in lower case.
    - ``kind``: one of ``KINDS``. ``host`` is a name or an address with no scheme;
      ``list`` a list of ``item`` (text, number or choice); ``objects`` a list of small
      forms (``fields``), each named by ``key_field``; ``sign_in`` no value, a button to the
      app's screen ``target`` (``accounts``) where that sign-in is made.
    - ``lan``: an address on the home network (Home Assistant, a Hue bridge): private
      addresses are allowed, and only those or public ones. Every other address the server
      will call must be public.
    """

    key: str
    kind: str
    label: dict[str, str]
    help: dict[str, str] | None = None
    required: bool = False
    choices: tuple[str, ...] = ()
    choice_labels: dict[str, dict[str, str]] = field(default_factory=dict)
    minimum: int | None = None
    maximum: int | None = None
    placeholder: str = ""
    lan: bool = False
    pattern: str | None = None
    item: str = "text"
    fields: tuple[Field, ...] = ()
    key_field: str = "name"
    target: str | None = None
    # A secret: the fields that say where it is sent (_BOUND).
    bound: tuple[str, ...] = ()
    # A secret that lists camera streams (``Name=rtsp://…;…``, their logins inside): each
    # one an RTSP address whose host is checked as a ``url``'s is, on the home network.
    streams: bool = False
    # ``objects``: what an item keeps besides its fields, never served nor sent by the app (a
    # connector's sign-in, SIGN_IN_KEYS), bound to the item's ``url``.
    keeps: tuple[str, ...] = ()

    @property
    def attr(self) -> str:
        return self.key.lower()

    @property
    def secret(self) -> bool:
        return self.kind == "secret"

    @property
    def sensitive(self) -> bool:
        """Kept with the secrets: a secret, or a list whose items hold one."""
        return self.secret or bool(self.keeps) or any(sub.secret for sub in self.fields)

    @property
    def stored(self) -> bool:
        return self.kind != "sign_in"


Values = dict[str, Any]


@dataclass(frozen=True)
class TestResult:
    ok: bool
    message: dict[str, str]


Probe = Callable[[Values, "Network"], Awaitable[TestResult]]


@dataclass(frozen=True)
class Config:
    """What a feature takes. ``what``: what it needs, in one short line. ``one_of``: keys of
    which at least one must be set (two providers of pictures). ``extra``: the optional
    part of the image it needs (``voice``), else the app cannot turn it on here.
    ``applies``: ``live`` when a change applies at once (main.py registers how), else
    ``restart``."""

    fields: tuple[Field, ...]
    what: dict[str, str]
    test: Probe | None = None
    one_of: tuple[str, ...] = ()
    extra: str | None = None
    module: str | None = None
    applies: str = "restart"

    def field(self, key: str) -> Field | None:
        return next((f for f in self.fields if f.key == key), None)

    def available(self) -> bool:
        return self.module is None or importlib.util.find_spec(self.module) is not None


# --- What the server may call -------------------------------------------------------------


class Network:
    """The HTTP clients a test goes through: every address checked at each connection,
    private ones only for a setting on the home network (``lan``)."""

    def __init__(self, timeout: float = TEST_TIMEOUT) -> None:
        self.timeout = timeout
        self._clients: dict[bool, httpx.AsyncClient] = {}

    def client(self, lan: bool = False) -> httpx.AsyncClient:
        if lan not in self._clients:
            self._clients[lan] = httpx.AsyncClient(
                transport=_GuardedTransport(lan), trust_env=False, timeout=self.timeout
            )
        return self._clients[lan]

    async def aclose(self) -> None:
        for client in self._clients.values():
            await client.aclose()
        self._clients.clear()


def refused(address: str, lan: bool) -> bool:
    """Whether the server refuses to call this address: loopback, link-local (the cloud's
    metadata address), multicast and reserved ones always; private ones unless ``lan``,
    and then only RFC 1918, unique local and shared ones (dev_providers.address_refused)."""
    return dev_providers.address_refused(address, lan) is not None


async def allowed_addresses(host: str, port: int, lan: bool) -> list[str]:
    """The host's addresses, every one allowed; ``SettingError`` otherwise. An address
    typed as such is allowed on the home network only, where devices have no name."""
    host = host.strip("[]")
    try:
        ipaddress.ip_address(host)
        literal = True
    except ValueError:
        literal = False
    if literal:
        addresses = [host]
    else:
        try:
            addresses = await dev_providers.resolve(host, port)
        except OSError:
            addresses = []
        if not addresses:
            raise SettingError(None, "unresolved", host=host)
    for address in addresses:
        if refused(address, lan):
            raise SettingError(None, "private" if not lan else "refused", host=host)
    return addresses


class _GuardedBackend(httpcore.AsyncNetworkBackend):
    def __init__(self, lan: bool) -> None:
        self.lan = lan
        self.inner = httpcore.AnyIOBackend()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,  # noqa: ASYNC109 - httpcore's own signature
        local_address: str | None = None,
        socket_options: Any = None,
    ) -> httpcore.AsyncNetworkStream:
        addresses = await allowed_addresses(host, port, self.lan)
        failed: Exception | None = None
        for address in addresses:
            try:
                return await self.inner.connect_tcp(
                    address, port, timeout, local_address, socket_options
                )
            except httpcore.ConnectError as exc:
                failed = exc
        raise failed or httpcore.ConnectError("unreachable")

    async def connect_unix_socket(self, *args: Any, **kwargs: Any) -> Any:
        raise httpcore.ConnectError("no local socket")

    async def sleep(self, seconds: float) -> None:
        await self.inner.sleep(seconds)


class _GuardedTransport(httpx.AsyncHTTPTransport):
    def __init__(self, lan: bool) -> None:
        # No proxy from the environment: a proxy would connect where nothing was checked.
        super().__init__(trust_env=False)
        ssl_context = self._pool._ssl_context  # type: ignore[union-attr]
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=ssl_context, network_backend=_GuardedBackend(lan)
        )


def guarded_transport(lan: bool) -> httpx.AsyncHTTPTransport:
    """A transport that resolves, checks and connects to the checked address at every
    connection: what the server uses for an address set from the app, at runtime too, so a
    name rebound after it was saved still reaches nothing it refuses."""
    return _GuardedTransport(lan)


_RUNTIME: dict[bool, httpx.AsyncClient] = {}


def guarded_client(lan: bool = False) -> httpx.AsyncClient:
    """The shared client of the integrations whose address was set from the app."""
    if lan not in _RUNTIME:
        _RUNTIME[lan] = httpx.AsyncClient(transport=_GuardedTransport(lan), trust_env=False)
    return _RUNTIME[lan]


def set_in_app(settings: Settings, *keys: str) -> bool:
    """Whether one of these settings (``HA_URL``) was set from the app's Configure sheets."""
    if not settings.hub_enabled:
        return False
    return bool(AppSettings(settings.hub_path).keys() & set(keys))


def url_fields() -> dict[str, bool]:
    """Every address a sheet takes, by setting, and whether it is on the home network: the
    ``url`` fields, and the lists of small forms holding one (the connectors)."""
    found: dict[str, bool] = {}
    for config in CONFIGS.values():
        for f in config.fields:
            if f.kind == "url":
                found[f.key] = f.lan
            elif any(sub.kind == "url" for sub in f.fields):
                found[f.key] = all(sub.lan for sub in f.fields if sub.kind == "url")
    return found


def transport_for(
    settings: Settings, *keys: str, proxy: str | None = None
) -> httpx.AsyncHTTPTransport | None:
    """The transport of a client that calls these settings' addresses: checked at every
    connection once the app set one of them, private addresses only when all are on the home
    network; ``None`` (the client's own) otherwise. Through a proxy, the proxy connects and
    only the check made when the address was saved applies."""
    fields = url_fields()
    unknown = [key for key in keys if key not in fields]
    assert not unknown, f"not an address of a sheet: {unknown}"
    if proxy or not set_in_app(settings, *keys):
        return None
    return guarded_transport(all(fields[key] for key in keys))


def client_for(settings: Settings, key: str, http: httpx.AsyncClient) -> httpx.AsyncClient:
    """``http``, or the guarded shared client once the app set ``key``'s address."""
    fields = url_fields()
    assert key in fields, f"not an address of a sheet: {key}"
    return guarded_client(lan=fields[key]) if set_in_app(settings, key) else http


# --- Errors -----------------------------------------------------------------------------------

_ERRORS: dict[str, dict[str, str]] = {
    "required": _l(
        "This is needed.", "Ce champ est nécessaire.", "Este campo es necesario.", "此项必填。"
    ),
    "text": _l(
        "Write it as text, on one line.",
        "Écris-le en texte, sur une ligne.",
        "Escríbelo como texto, en una línea.",
        "请输入单行文字。",
    ),
    "too_long": _l("This is too long.", "C'est trop long.", "Es demasiado largo.", "内容太长。"),
    "format": _l(
        "This does not have the expected form.",
        "Ce n'est pas la forme attendue.",
        "No tiene la forma esperada.",
        "格式不正确。",
    ),
    "url": _l(
        "An address starting with https:// (or http:// on your home network).",
        "Une adresse qui commence par https:// (ou http:// sur ton réseau local).",
        "Una dirección que empiece por https:// (o http:// en tu red local).",
        "请输入以 https:// 开头的地址（家庭网络内可用 http://）。",
    ),
    "https": _l(
        "The server only calls this service over https://.",
        "Le serveur n'appelle ce service qu'en https://.",
        "El servidor solo llama a este servicio por https://.",
        "服务器只通过 https:// 调用此服务。",
    ),
    "unresolved": _l(
        "The server cannot find {host}.",
        "Le serveur ne trouve pas {host}.",
        "El servidor no encuentra {host}.",
        "服务器找不到 {host}。",
    ),
    "private": _l(
        "{host} is on a private network: the server only calls public addresses for this.",
        "{host} est sur un réseau privé : pour ceci, le serveur n'appelle que des adresses "
        "publiques.",
        "{host} está en una red privada: para esto, el servidor solo llama a direcciones públicas.",
        "{host} 位于私有网络：此项服务器只调用公网地址。",
    ),
    "refused": _l(
        "{host} is an address the server never calls (its own, or the cloud's).",
        "{host} est une adresse que le serveur n'appelle jamais (la sienne, ou celle du cloud).",
        "{host} es una dirección a la que el servidor nunca llama (la suya o la de la nube).",
        "服务器从不调用 {host}（它自己的或云服务的地址）。",
    ),
    "host": _l(
        "A name or an address, such as 192.168.1.20 or tv.local.",
        "Un nom ou une adresse, comme 192.168.1.20 ou tv.local.",
        "Un nombre o una dirección, como 192.168.1.20 o tv.local.",
        "请输入名称或地址，例如 192.168.1.20 或 tv.local。",
    ),
    "number": _l("A whole number.", "Un nombre entier.", "Un número entero.", "请输入整数。"),
    "range": _l(
        "A number from {minimum} to {maximum}.",
        "Un nombre de {minimum} à {maximum}.",
        "Un número de {minimum} a {maximum}.",
        "请输入 {minimum} 到 {maximum} 之间的数字。",
    ),
    "choice": _l(
        "Pick one of the choices.",
        "Choisis une des propositions.",
        "Elige una de las opciones.",
        "请从选项中选择一项。",
    ),
    "toggle": _l("On or off.", "Activé ou non.", "Activado o no.", "请选择开或关。"),
    "list": _l("A list.", "Une liste.", "Una lista.", "请输入列表。"),
    "list_long": _l(
        "{limit} at most.", "{limit} au plus.", "{limit} como máximo.", "最多 {limit} 项。"
    ),
    "duplicate": _l(
        "Two of them have the same name.",
        "Deux d'entre eux ont le même nom.",
        "Dos de ellos tienen el mismo nombre.",
        "有两项名称相同。",
    ),
    "one_of": _l(
        "Set at least one of them.",
        "Renseigne au moins l'un d'eux.",
        "Rellena al menos uno de ellos.",
        "请至少填写其中一项。",
    ),
    "rebind": _l(
        "The address changed: enter the key again for the new one.",
        "L'adresse a changé : saisis à nouveau la clé pour la nouvelle.",
        "La dirección ha cambiado: vuelve a introducir la clave para la nueva.",
        "地址已更改：请为新地址重新输入密钥。",
    ),
    "sign_in_again": _l(
        "The address changed: disconnect, then sign in again at the new one.",
        "L'adresse a changé : déconnecte, puis reconnecte-toi à la nouvelle.",
        "La dirección ha cambiado: desconecta y vuelve a iniciar sesión en la nueva.",
        "地址已更改：请先断开连接，再在新地址重新登录。",
    ),
    "stream": _l(
        "Each camera as Name=rtsp://… (or rtsps://), separated by ;.",
        "Chaque caméra en Nom=rtsp://… (ou rtsps://), séparées par ;.",
        "Cada cámara como Nombre=rtsp://… (o rtsps://), separadas por ;.",
        "每个摄像头写成 名称=rtsp://…（或 rtsps://），用 ; 分隔。",
    ),
    "invalid": _l(
        "The server cannot use this value.",
        "Le serveur ne peut pas utiliser cette valeur.",
        "El servidor no puede usar este valor.",
        "服务器无法使用此值。",
    ),
}


class SettingError(Exception):
    """A setting the server refuses, with the field it names and the reason in every
    language (``_ERRORS``)."""

    def __init__(self, key: str | None, reason: str, **values: Any) -> None:
        super().__init__(reason)
        self.key = key
        self.reason = reason
        self.values = values

    def text(self, language: str) -> str:
        return say(_ERRORS[self.reason], language).format(**self.values)


# --- The labels the sheets share ------------------------------------------------------------

_TOKEN_HELP = _l(
    "Kept on your server only; never shown again.",
    "Gardé sur ton serveur uniquement ; jamais réaffiché.",
    "Se guarda solo en tu servidor; no se vuelve a mostrar.",
    "仅保存在你的服务器上，不会再次显示。",
)


# A secret bound to where it is sent: the settings (or, in an ``objects`` item, the sub-field)
# that say where. Change one of them and the secret must come again in the same request, so
# a key kept on the server never leaves for an address it was not given for.
_BOUND: dict[str, tuple[str, ...]] = {
    "HA_TOKEN": ("HA_URL",),
    "NTFY_TOKEN": ("NTFY_URL",),
    "ROUTER_PASSWORD": ("ROUTER_URL",),
    "HUE_APP_KEY": ("HUE_BRIDGE_URL",),
    "HOSTING_API_TOKEN": ("HOSTING_PROVIDER",),
    "token": ("url",),
    "wake_token": ("host",),
    "BITWARDEN_CLIENT_SECRET": ("BITWARDEN_URL",),
    "BITWARDEN_PASSWORD": ("BITWARDEN_URL", "BITWARDEN_EMAIL"),
}

# What a connector signed in from the app keeps in MCP_SERVERS besides the sheet's fields
# (connector_sign_in.py), all bound to its ``url``: never served, never sent by the app, and
# an address changed without disconnecting first is refused.
SIGN_IN_KEYS = (
    "token_url",
    "client_id",
    "client_secret",
    "refresh_token",
    "resource",
    "scope",
    "account",
    "revocation_url",
    "signed_in_at",
)


def _secret(key: str, label: dict[str, str], *, required: bool = False, **kw: Any) -> Field:
    return Field(
        key,
        "secret",
        label,
        kw.pop("help", _TOKEN_HELP),
        required=required,
        bound=_BOUND.get(key, ()),
        **kw,
    )


_GITHUB = Config(
    (
        Field(
            "NOTES_REPO",
            "text",
            _l("Notes repository", "Dépôt de notes", "Repositorio de notas", "笔记仓库"),
            _l(
                "A private GitHub repository, as owner/name.",
                "Un dépôt GitHub privé, sous la forme propriétaire/nom.",
                "Un repositorio privado de GitHub, como propietario/nombre.",
                "一个私有 GitHub 仓库，格式为 所有者/名称。",
            ),
            required=True,
            placeholder="me/notes",
            pattern=r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}",
        ),
        _secret(
            "GITHUB_TOKEN",
            _l("GitHub token", "Jeton GitHub", "Token de GitHub", "GitHub 令牌"),
            required=True,
            help=_l(
                "A fine-grained token with read and write on that repository's contents.",
                "Un jeton à accès précis, en lecture et écriture sur le contenu de ce dépôt.",
                "Un token de acceso detallado, con lectura y escritura en el contenido de ese "
                "repositorio.",
                "一个细粒度令牌，对该仓库内容具有读写权限。",
            ),
        ),
    ),
    _l(
        "A private GitHub repository and a token for it.",
        "Un dépôt GitHub privé et un jeton pour y accéder.",
        "Un repositorio privado de GitHub y un token para él.",
        "一个私有 GitHub 仓库及其访问令牌。",
    ),
)

_ACCOUNTS = Config(
    (
        Field(
            "ACCOUNTS",
            "sign_in",
            _l("Add a mailbox", "Ajouter une boîte mail", "Añadir un buzón", "添加邮箱"),
            _l(
                "In Accounts, with its password or your Google or Microsoft sign-in.",
                "Dans Comptes, avec son mot de passe ou ta connexion Google ou Microsoft.",
                "En Cuentas, con su contraseña o tu inicio de sesión de Google o Microsoft.",
                "在“账户”中添加，使用其密码或 Google、Microsoft 登录。",
            ),
            target="accounts",
        ),
    ),
    _l(
        "A mailbox with write access, added in Accounts.",
        "Une boîte mail en écriture, ajoutée dans Comptes.",
        "Un buzón con permiso de escritura, añadido en Cuentas.",
        "在“账户”中添加一个可写入的邮箱。",
    ),
)


# --- The tests ---------------------------------------------------------------------------------

_OK = _l("It works.", "Ça marche.", "Funciona.", "连接正常。")


def _failed(service: str, status: int | None = None) -> TestResult:
    if status in (401, 403):
        return TestResult(
            False,
            _l(
                f"{service} refused the key or the token.",
                f"{service} a refusé la clé ou le jeton.",
                f"{service} rechazó la clave o el token.",
                f"{service} 拒绝了该密钥或令牌。",
            ),
        )
    if status == 404:
        return TestResult(
            False,
            _l(
                f"{service} does not know this address or this name.",
                f"{service} ne connaît pas cette adresse ou ce nom.",
                f"{service} no conoce esta dirección o este nombre.",
                f"{service} 不认识这个地址或名称。",
            ),
        )
    return TestResult(
        False,
        _l(
            f"{service} did not answer as expected.",
            f"{service} n'a pas répondu comme prévu.",
            f"{service} no respondió como se esperaba.",
            f"{service} 未按预期响应。",
        ),
    )


def _unreachable(service: str) -> TestResult:
    return TestResult(
        False,
        _l(
            f"The server could not reach {service}.",
            f"Le serveur n'a pas pu joindre {service}.",
            f"El servidor no pudo contactar con {service}.",
            f"服务器无法连接到 {service}。",
        ),
    )


async def _get(
    network: Network,
    service: str,
    url: str,
    *,
    lan: bool = False,
    headers: dict[str, str] | None = None,
    params: dict[str, str] | None = None,
) -> TestResult:
    try:
        resp = await network.client(lan).get(url, headers=headers, params=params)
    except SettingError as exc:
        return TestResult(False, {lang: exc.text(lang) for lang in ("en", "fr", "es", "zh")})
    except httpx.HTTPError:
        return _unreachable(service)
    return TestResult(True, _OK) if resp.is_success else _failed(service, resp.status_code)


def _plain(value: Any) -> str:
    return value.get_secret_value() if isinstance(value, SecretStr) else str(value or "")


async def _test_github(values: Values, network: Network) -> TestResult:
    token, repo = _plain(values.get("github_token")), _plain(values.get("notes_repo"))
    return await _get(
        network,
        "GitHub",
        f"https://api.github.com/repos/{quote(repo, safe='/')}",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
    )


async def _test_telegram(values: Values, network: Network) -> TestResult:
    token = _plain(values.get("telegram_bot_token"))
    if not re.fullmatch(r"[0-9]{3,20}:[A-Za-z0-9_-]{20,100}", token):
        return _failed("Telegram", 401)
    return await _get(network, "Telegram", f"https://api.telegram.org/bot{token}/getMe")


async def _test_ntfy(values: Values, network: Network) -> TestResult:
    url = _plain(values.get("ntfy_url"))
    headers = {"Title": "Lineup"}
    if token := _plain(values.get("ntfy_token")):
        headers["Authorization"] = f"Bearer {token}"
    try:
        resp = await network.client().post(url, content="Lineup ✓", headers=headers)
    except SettingError as exc:
        return TestResult(False, {lang: exc.text(lang) for lang in ("en", "fr", "es", "zh")})
    except httpx.HTTPError:
        return _unreachable("ntfy")
    if not resp.is_success:
        return _failed("ntfy", resp.status_code)
    return TestResult(
        True,
        _l(
            "A test notification is on its way.",
            "Une notification de test est en route.",
            "Una notificación de prueba va en camino.",
            "测试通知已发出。",
        ),
    )


async def _test_home_assistant(values: Values, network: Network) -> TestResult:
    url = _plain(values.get("ha_url")).rstrip("/")
    token = _plain(values.get("ha_token"))
    return await _get(
        network,
        "Home Assistant",
        f"{url}/api/",
        lan=True,
        headers={"Authorization": f"Bearer {token}"},
    )


async def _test_hosting(values: Values, network: Network) -> TestResult:
    provider, token = (
        _plain(values.get("hosting_provider")),
        _plain(values.get("hosting_api_token")),
    )
    url = {
        "hostinger": "https://developers.hostinger.com/api/vps/v1/virtual-machines",
        "hetzner": "https://api.hetzner.cloud/v1/servers",
    }.get(provider)
    if url is None:
        return TestResult(False, _ERRORS["choice"])
    name = "Hostinger" if provider == "hostinger" else "Hetzner Cloud"
    return await _get(network, name, url, headers={"Authorization": f"Bearer {token}"})


async def _test_pictures(values: Values, network: Network) -> TestResult:
    result = TestResult(False, _ERRORS["one_of"])
    if key := _plain(values.get("generation_gemini_api_key")):
        result = await _get(
            network,
            "Google AI Studio",
            "https://generativelanguage.googleapis.com/v1beta/models",
            headers={"x-goog-api-key": key},
        )
        if not result.ok:
            return result
    if key := _plain(values.get("generation_openai_api_key")):
        result = await _get(
            network,
            "OpenAI",
            "https://api.openai.com/v1/models",
            headers={"Authorization": f"Bearer {key}"},
        )
    return result


async def _test_elevenlabs(values: Values, network: Network) -> TestResult:
    key = _plain(values.get("elevenlabs_api_key"))
    return await _get(
        network, "ElevenLabs", "https://api.elevenlabs.io/v1/user", headers={"xi-api-key": key}
    )


async def _test_connectors(values: Values, network: Network) -> TestResult:
    servers = values.get("mcp_servers") or []
    if not servers:
        return TestResult(False, _ERRORS["required"])
    for server in servers:
        entry = server.model_dump() if isinstance(server, BaseModel) else dict(server)
        label = str(entry.get("label") or entry.get("name") or "MCP")
        if is_set(entry.get("refresh_token")):
            # Signed in: renewing its token here would spend a refresh token the running
            # agent holds. Reaching the server is the test; its 401 is expected.
            try:
                resp = await network.client().post(str(entry.get("url")), json={})
            except SettingError as exc:
                return TestResult(
                    False, {lang: exc.text(lang) for lang in ("en", "fr", "es", "zh")}
                )
            except httpx.HTTPError:
                return _unreachable(label)
            if resp.status_code >= 500:
                return _failed(label, resp.status_code)
            continue
        headers = {"Accept": "application/json, text/event-stream"}
        if token := _plain(entry.get("token")):
            headers["Authorization"] = f"Bearer {token}"
        body = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "lineup", "version": "1"},
            },
        }
        try:
            resp = await network.client().post(str(entry.get("url")), json=body, headers=headers)
        except SettingError as exc:
            return TestResult(False, {lang: exc.text(lang) for lang in ("en", "fr", "es", "zh")})
        except httpx.HTTPError:
            return _unreachable(label)
        if not resp.is_success:
            return _failed(label, resp.status_code)
    return TestResult(True, _OK)


async def _test_nuki(values: Values, network: Network) -> TestResult:
    if not (token := _plain(values.get("nuki_api_token"))):
        return TestResult(True, _OK)
    return await _get(
        network,
        "Nuki",
        "https://api.nuki.io/smartlock",
        headers={"Authorization": f"Bearer {token}"},
    )


def _vault_failed(service: str, reason: str) -> TestResult:
    if "401" in reason or "400" in reason or "check" in reason:
        return _failed(service, 401)
    if "unreachable" in reason:
        return _unreachable(service)
    return _failed(service)


async def _test_bitwarden(values: Values, network: Network) -> TestResult:
    """Signs in and decrypts the vault's keys, as a fill would; reads no login."""
    from lineup_agent.vaults import BitwardenVault, VaultError

    vault = BitwardenVault(
        _plain(values.get("bitwarden_url")),
        _plain(values.get("bitwarden_email")),
        _plain(values.get("bitwarden_client_id")),
        _plain(values.get("bitwarden_client_secret")),
        _plain(values.get("bitwarden_password")),
        http=network.client(lan=True),
    )
    try:
        await vault.logins("")
    except SettingError as exc:
        return TestResult(False, {lang: exc.text(lang) for lang in ("en", "fr", "es", "zh")})
    except (VaultError, ValueError, KeyError, TypeError) as exc:
        return _vault_failed("Bitwarden", str(exc))
    return TestResult(True, _OK)


async def _test_onepassword(values: Values, network: Network) -> TestResult:
    """Lists the vault's items with the token, as a fill would; reads no login."""
    from lineup_agent.vaults import OnePasswordVault

    vault = OnePasswordVault(
        _plain(values.get("onepassword_token")), _plain(values.get("onepassword_vault"))
    )
    try:
        await vault.logins("")
    except Exception as exc:  # noqa: BLE001 - the SDK raises its own errors, named in none
        log.info("1Password test failed: %s", type(exc).__name__)
        return _failed("1Password", 401)
    return TestResult(True, _OK)


# --- The features' settings --------------------------------------------------------------------

_ON_HOME_NETWORK = _l(
    "On your home network: a private address is fine.",
    "Sur ton réseau local : une adresse privée convient.",
    "En tu red local: una dirección privada sirve.",
    "位于你的家庭网络：可以使用私有地址。",
)

CONFIGS: dict[str, Config] = {
    "reminders": _GITHUB,
    "handoffs": _GITHUB,
    "tasks": _GITHUB,
    "dev": _GITHUB,
    "followups": _ACCOUNTS,
    "mail_folders": _ACCOUNTS,
    "mail_automations": _ACCOUNTS,
    "mail_send": _ACCOUNTS,
    "mail_realtime": _ACCOUNTS,
    "portrait": Config(
        (
            Field(
                "MEMORY_STORE",
                "choice",
                _l(
                    "Where it keeps its memory",
                    "Où il garde sa mémoire",
                    "Dónde guarda su memoria",
                    "记忆保存位置",
                ),
                required=True,
                choices=("local", "github", "off"),
                choice_labels={
                    "local": _l(
                        "On this server", "Sur ce serveur", "En este servidor", "在此服务器上"
                    ),
                    "github": _l(
                        "In a GitHub repository",
                        "Dans un dépôt GitHub",
                        "En un repositorio de GitHub",
                        "在 GitHub 仓库中",
                    ),
                    "off": _l("No memory", "Pas de mémoire", "Sin memoria", "不保存记忆"),
                },
            ),
        ),
        _l(
            "Its memory on, kept on this server.",
            "Sa mémoire activée, gardée sur ce serveur.",
            "Su memoria activada, guardada en este servidor.",
            "开启记忆，保存在此服务器上。",
        ),
    ),
    "workouts": Config(
        (
            Field(
                "WITHINGS_CLIENT_ID",
                "text",
                _l("Client ID", "Identifiant client", "ID de cliente", "客户端 ID"),
                _l(
                    "From your application at developer.withings.com.",
                    "De ton application sur developer.withings.com.",
                    "De tu aplicación en developer.withings.com.",
                    "来自你在 developer.withings.com 上的应用。",
                ),
                required=True,
                pattern=r"[A-Za-z0-9]{8,128}",
            ),
            _secret(
                "WITHINGS_CLIENT_SECRET",
                _l("Client secret", "Secret client", "Secreto de cliente", "客户端密钥"),
                required=True,
            ),
            Field(
                "WITHINGS_LOGIN_LINK",
                "toggle",
                _l(
                    "Sign in from a link",
                    "Connexion par un lien",
                    "Iniciar sesión con un enlace",
                    "通过链接登录",
                ),
                _l(
                    "After the restart, ask the assistant to connect Withings.",
                    "Après le redémarrage, demande à l'assistant de connecter Withings.",
                    "Tras el reinicio, pide al asistente que conecte Withings.",
                    "重启后，让助手连接 Withings。",
                ),
            ),
        ),
        _l(
            "A Withings developer app, then a sign-in from a link.",
            "Une application développeur Withings, puis une connexion par un lien.",
            "Una aplicación de desarrollador de Withings y luego un enlace para iniciar sesión.",
            "一个 Withings 开发者应用，然后通过链接登录。",
        ),
    ),
    "investments": Config(
        (
            _secret(
                "TRADE_REPUBLIC_PHONE",
                _l("Phone number", "Numéro de téléphone", "Número de teléfono", "电话号码"),
                required=True,
                placeholder="+33612345678",
            ),
            _secret("TRADE_REPUBLIC_PIN", _l("PIN", "Code PIN", "PIN", "PIN 码"), required=True),
        ),
        _l(
            "Your Trade Republic login; the assistant then asks the code from the app.",
            "Ta connexion Trade Republic ; l'assistant demande ensuite le code de l'app.",
            "Tu acceso a Trade Republic; luego el asistente pide el código de la app.",
            "你的 Trade Republic 登录信息；之后助手会询问 App 中的验证码。",
        ),
        module="pytr",
        extra="investments",
    ),
    "car": Config(
        (
            Field(
                "CAR_PROVIDER",
                "choice",
                _l("Brand", "Marque", "Marca", "品牌"),
                required=True,
                choices=("audi",),
                choice_labels={
                    "audi": _l("Audi (myAudi)", "Audi (myAudi)", "Audi (myAudi)", "Audi（myAudi）")
                },
            ),
            Field(
                "CAR_VIN",
                "text",
                _l("VIN", "VIN", "VIN", "车架号"),
                required=True,
                pattern=r"[A-HJ-NPR-Z0-9]{17}",
            ),
            _secret(
                "CAR_REFRESH_TOKEN",
                _l("Login token", "Jeton de connexion", "Token de acceso", "登录令牌"),
                required=True,
                help=_l(
                    "The line scripts/audi_login.py prints, run once on a computer.",
                    "La ligne qu'affiche scripts/audi_login.py, lancé une fois sur un ordinateur.",
                    "La línea que muestra scripts/audi_login.py, ejecutado una vez en un "
                    "ordenador.",
                    "在电脑上运行一次 scripts/audi_login.py 后输出的那一行。",
                ),
            ),
            _secret(
                "CAR_PIN",
                _l(
                    "Car PIN (optional)",
                    "PIN de la voiture (facultatif)",
                    "PIN del coche (opcional)",
                    "车辆 PIN（可选）",
                ),
            ),
        ),
        _l(
            "The car's VIN and a login token from scripts/audi_login.py.",
            "Le VIN de la voiture et un jeton de connexion de scripts/audi_login.py.",
            "El VIN del coche y un token de acceso de scripts/audi_login.py.",
            "车辆的车架号，以及 scripts/audi_login.py 生成的登录令牌。",
        ),
    ),
    "cameras": Config(
        (
            _secret(
                "CAMERAS_RTSP",
                _l("Cameras", "Caméras", "Cámaras", "摄像头"),
                required=True,
                placeholder="Lounge=rtsp://user:password@192.168.1.60:554/ch1",
                help=_l(
                    "Name=rtsp://… for each camera, separated by ; (its login is inside).",
                    "Nom=rtsp://… pour chaque caméra, séparées par ; (sa connexion est dedans).",
                    "Nombre=rtsp://… para cada cámara, separadas por ; (lleva su acceso).",
                    "每个摄像头写成 名称=rtsp://…，用 ; 分隔（包含其登录信息）。",
                ),
                streams=True,
            ),
        ),
        _l(
            "Each camera's RTSP stream on your home network.",
            "Le flux RTSP de chaque caméra sur ton réseau local.",
            "El flujo RTSP de cada cámara en tu red local.",
            "家庭网络中每个摄像头的 RTSP 流。",
        ),
        module="av",
        extra="video",
    ),
    "router": Config(
        (
            Field(
                "ROUTER_PROVIDER",
                "choice",
                _l("Router", "Box", "Router", "路由器"),
                required=True,
                choices=("livebox",),
                choice_labels={
                    "livebox": _l(
                        "Orange Livebox", "Livebox d'Orange", "Livebox de Orange", "Orange Livebox"
                    )
                },
            ),
            Field(
                "ROUTER_URL",
                "url",
                _l("Address", "Adresse", "Dirección", "地址"),
                _ON_HOME_NETWORK,
                placeholder="http://192.168.1.1",
                lan=True,
            ),
            _secret(
                "ROUTER_PASSWORD",
                _l(
                    "Admin password",
                    "Mot de passe admin",
                    "Contraseña de administrador",
                    "管理员密码",
                ),
                required=True,
            ),
        ),
        _l(
            "Your router's admin password, on your home network.",
            "Le mot de passe admin de ta box, sur ton réseau local.",
            "La contraseña de administrador de tu router, en tu red local.",
            "你家路由器的管理员密码（在家庭网络内）。",
        ),
    ),
    "leaving_home_wifi": Config(
        (
            Field(
                "DEPARTURE_WIFI_MINUTES",
                "number",
                _l(
                    "Minutes off the Wi-Fi",
                    "Minutes hors du Wi-Fi",
                    "Minutos fuera del Wi-Fi",
                    "离开 Wi-Fi 的分钟数",
                ),
                required=True,
                minimum=1,
                maximum=240,
            ),
            Field(
                "DEPARTURE_WIFI_DEVICE",
                "text",
                _l(
                    "Your phone on the router",
                    "Ton téléphone sur la box",
                    "Tu teléfono en el router",
                    "路由器上的你的手机",
                ),
                _l(
                    "Its name in the router's list of devices.",
                    "Son nom dans la liste des appareils de la box.",
                    "Su nombre en la lista de dispositivos del router.",
                    "它在路由器设备列表中的名称。",
                ),
                required=True,
            ),
        ),
        _l(
            "The router set up, and your phone's name on it.",
            "La box configurée, et le nom de ton téléphone dessus.",
            "El router configurado y el nombre de tu teléfono en él.",
            "已配置的路由器，以及你的手机在其中的名称。",
        ),
    ),
    "voice_replies": Config(
        (
            _secret(
                "ELEVENLABS_API_KEY",
                _l(
                    "ElevenLabs API key",
                    "Clé d'API ElevenLabs",
                    "Clave de API de ElevenLabs",
                    "ElevenLabs API 密钥",
                ),
                required=True,
            ),
        ),
        _l(
            "An ElevenLabs API key.",
            "Une clé d'API ElevenLabs.",
            "Una clave de API de ElevenLabs.",
            "一个 ElevenLabs API 密钥。",
        ),
        test=_test_elevenlabs,
    ),
    "telegram": Config(
        (
            _secret(
                "TELEGRAM_BOT_TOKEN",
                _l("Bot token", "Jeton du bot", "Token del bot", "机器人令牌"),
                required=True,
                help=_l(
                    "From @BotFather in Telegram, after /newbot.",
                    "Donné par @BotFather dans Telegram, après /newbot.",
                    "Te lo da @BotFather en Telegram, tras /newbot.",
                    "在 Telegram 中向 @BotFather 发送 /newbot 后获得。",
                ),
            ),
            Field(
                "TELEGRAM_CHAT_IDS",
                "list",
                _l(
                    "Your chat IDs",
                    "Tes identifiants de discussion",
                    "Tus ID de chat",
                    "你的聊天 ID",
                ),
                _l(
                    "The numbers @userinfobot gives you; only these chats are answered.",
                    "Les nombres que te donne @userinfobot ; seules ces discussions ont une "
                    "réponse.",
                    "Los números que te da @userinfobot; solo se responde a esos chats.",
                    "@userinfobot 给你的数字；只回复这些聊天。",
                ),
                required=True,
                item="number",
            ),
        ),
        _l(
            "A bot from @BotFather and your chat ID.",
            "Un bot créé avec @BotFather et ton identifiant de discussion.",
            "Un bot de @BotFather y tu ID de chat.",
            "一个由 @BotFather 创建的机器人和你的聊天 ID。",
        ),
        test=_test_telegram,
    ),
    "ntfy": Config(
        (
            Field(
                "NTFY_URL",
                "url",
                _l("Topic address", "Adresse du sujet", "Dirección del tema", "主题地址"),
                _l(
                    "Your topic's address; a long random name keeps it private.",
                    "L'adresse de ton sujet ; un nom long et aléatoire le garde privé.",
                    "La dirección de tu tema; un nombre largo y aleatorio lo mantiene privado.",
                    "你的主题地址；用较长的随机名称可保持私密。",
                ),
                required=True,
                placeholder="https://ntfy.sh/my-long-random-topic",
            ),
            _secret(
                "NTFY_TOKEN",
                _l(
                    "Access token (optional)",
                    "Jeton d'accès (facultatif)",
                    "Token de acceso (opcional)",
                    "访问令牌（可选）",
                ),
            ),
        ),
        _l(
            "An ntfy topic, at ntfy.sh or your own server.",
            "Un sujet ntfy, sur ntfy.sh ou ton propre serveur.",
            "Un tema de ntfy, en ntfy.sh o en tu propio servidor.",
            "一个 ntfy 主题，在 ntfy.sh 或你自己的服务器上。",
        ),
        test=_test_ntfy,
    ),
    "voice_messages": Config(
        (
            Field(
                "WHISPER_MODEL",
                "choice",
                _l(
                    "Speech model",
                    "Modèle de transcription",
                    "Modelo de transcripción",
                    "语音识别模型",
                ),
                _l(
                    "Bigger understands better and is slower.",
                    "Plus grand comprend mieux et va moins vite.",
                    "Más grande entiende mejor y es más lento.",
                    "越大识别越准，但速度越慢。",
                ),
                required=True,
                choices=("tiny", "base", "small", "medium"),
            ),
        ),
        _l(
            "A speech model that runs on your server.",
            "Un modèle de transcription qui tourne sur ton serveur.",
            "Un modelo de transcripción que funciona en tu servidor.",
            "一个在你的服务器上运行的语音识别模型。",
        ),
        module="faster_whisper",
        extra="voice",
    ),
    "icloud": Config(
        (
            Field(
                "ICLOUD_APPLE_ID",
                "text",
                _l("Apple ID", "Identifiant Apple", "ID de Apple", "Apple 账户"),
                _l(
                    "After the restart, ask the assistant to log in to iCloud: it sends a link.",
                    "Après le redémarrage, demande à l'assistant de se connecter à iCloud : il "
                    "envoie un lien.",
                    "Tras el reinicio, pide al asistente que inicie sesión en iCloud: te envía "
                    "un enlace.",
                    "重启后，让助手登录 iCloud：它会发送一个链接。",
                ),
                required=True,
                placeholder="me@icloud.com",
                pattern=r"[^@\s]{1,100}@[^@\s]{1,100}",
            ),
            Field("ICLOUD_NOTES", "toggle", _l("Notes", "Notes", "Notas", "备忘录")),
            Field("ICLOUD_FIND_MY", "toggle", _l("Find My", "Localiser", "Buscar", "查找")),
        ),
        _l(
            "Your Apple ID, then a login with the code your devices show.",
            "Ton identifiant Apple, puis une connexion avec le code de tes appareils.",
            "Tu ID de Apple y luego un inicio de sesión con el código de tus dispositivos.",
            "你的 Apple 账户，然后用设备上显示的验证码登录。",
        ),
        module="pyicloud",
        extra="icloud",
    ),
    "drives": Config(
        (
            Field(
                "DRIVES",
                "objects",
                _l("Drives", "Espaces", "Espacios", "存储空间"),
                _l(
                    "Each one a remote of the drive container's rclone, by its name there.",
                    "Chacun est un espace du rclone du conteneur, sous son nom là-bas.",
                    "Cada uno es un remoto del rclone del contenedor, con su nombre allí.",
                    "每一项对应存储容器中 rclone 的一个远程，用它在那里的名称。",
                ),
                required=True,
                fields=(
                    Field(
                        "name",
                        "text",
                        _l("Short name", "Nom court", "Nombre corto", "简称"),
                        required=True,
                        placeholder="gdrive",
                        pattern=r"[a-z][a-z0-9_]{0,19}",
                    ),
                    Field(
                        "label",
                        "text",
                        _l("Shown as", "Affiché comme", "Se muestra como", "显示名称"),
                        placeholder="Google Drive",
                    ),
                    Field(
                        "remote",
                        "text",
                        _l("rclone remote", "Espace rclone", "Remoto de rclone", "rclone 远程"),
                        required=True,
                        placeholder="gdrive:",
                        pattern=r"[\w][\w .+@-]*:[^\x00-\x1f]*",
                    ),
                    Field(
                        "read_only",
                        "toggle",
                        _l("Read only", "Lecture seule", "Solo lectura", "只读"),
                    ),
                ),
            ),
        ),
        _l(
            "The drive container, and each drive logged in there with rclone.",
            "Le conteneur des espaces, et chaque espace connecté là avec rclone.",
            "El contenedor de almacenamiento y cada espacio conectado allí con rclone.",
            "存储容器，以及在其中用 rclone 登录的每个存储空间。",
        ),
    ),
    "pictures": Config(
        (
            _secret(
                "GENERATION_GEMINI_API_KEY",
                _l(
                    "Google AI Studio key",
                    "Clé Google AI Studio",
                    "Clave de Google AI Studio",
                    "Google AI Studio 密钥",
                ),
            ),
            _secret(
                "GENERATION_OPENAI_API_KEY",
                _l("OpenAI key", "Clé OpenAI", "Clave de OpenAI", "OpenAI 密钥"),
            ),
            Field(
                "GENERATION_DEFAULT_PROVIDER",
                "choice",
                _l("Used first", "Utilisé en premier", "Se usa primero", "优先使用"),
                choices=("", "gemini", "openai"),
                choice_labels={
                    "": _l("Either", "Peu importe", "Cualquiera", "任意"),
                    "gemini": _l("Google", "Google", "Google", "Google"),
                    "openai": _l("OpenAI", "OpenAI", "OpenAI", "OpenAI"),
                },
            ),
        ),
        _l(
            "A Google AI Studio or an OpenAI API key.",
            "Une clé d'API Google AI Studio ou OpenAI.",
            "Una clave de API de Google AI Studio o de OpenAI.",
            "一个 Google AI Studio 或 OpenAI 的 API 密钥。",
        ),
        test=_test_pictures,
        one_of=("GENERATION_GEMINI_API_KEY", "GENERATION_OPENAI_API_KEY"),
        applies="live",
    ),
    "home_devices": Config(
        (
            Field(
                "HUE_BRIDGE_URL",
                "url",
                _l("Hue bridge", "Pont Hue", "Puente Hue", "Hue 桥接器"),
                _ON_HOME_NETWORK,
                placeholder="https://192.168.1.30",
                lan=True,
            ),
            _secret(
                "HUE_APP_KEY",
                _l("Hue app key", "Clé d'app Hue", "Clave de app de Hue", "Hue 应用密钥"),
            ),
            _secret(
                "NUKI_API_TOKEN",
                _l(
                    "Nuki Web API token",
                    "Jeton Nuki Web API",
                    "Token de Nuki Web API",
                    "Nuki Web API 令牌",
                ),
            ),
            Field(
                "PETKIT_USERNAME",
                "text",
                _l("PetKit account", "Compte PetKit", "Cuenta de PetKit", "PetKit 账户"),
            ),
            _secret(
                "PETKIT_PASSWORD",
                _l("PetKit password", "Mot de passe PetKit", "Contraseña de PetKit", "PetKit 密码"),
            ),
            Field(
                "DEVIALET_URL",
                "url",
                _l("Devialet speaker", "Enceinte Devialet", "Altavoz Devialet", "Devialet 音箱"),
                _ON_HOME_NETWORK,
                placeholder="http://192.168.1.40",
                lan=True,
            ),
            Field(
                "ANDROID_TV_HOST",
                "host",
                _l("Android TV", "Android TV", "Android TV", "Android TV"),
                _ON_HOME_NETWORK,
                placeholder="192.168.1.50",
                lan=True,
            ),
        ),
        _l(
            "At least one device: Hue, Nuki, PetKit, Devialet or a TV.",
            "Au moins un appareil : Hue, Nuki, PetKit, Devialet ou une télé.",
            "Al menos un dispositivo: Hue, Nuki, PetKit, Devialet o una tele.",
            "至少一台设备：Hue、Nuki、PetKit、Devialet 或电视。",
        ),
        test=_test_nuki,
        one_of=(
            "HUE_BRIDGE_URL",
            "NUKI_API_TOKEN",
            "PETKIT_USERNAME",
            "DEVIALET_URL",
            "ANDROID_TV_HOST",
        ),
    ),
    "home_assistant": Config(
        (
            Field(
                "HA_URL",
                "url",
                _l("Address", "Adresse", "Dirección", "地址"),
                _ON_HOME_NETWORK,
                required=True,
                placeholder="http://homeassistant.local:8123",
                lan=True,
            ),
            _secret(
                "HA_TOKEN",
                _l(
                    "Long-lived access token",
                    "Jeton d'accès longue durée",
                    "Token de acceso de larga duración",
                    "长期访问令牌",
                ),
                required=True,
                help=_l(
                    "Home Assistant > your profile > Security > Long-lived access tokens.",
                    "Home Assistant > ton profil > Sécurité > Jetons d'accès longue durée.",
                    "Home Assistant > tu perfil > Seguridad > Tokens de acceso de larga duración.",
                    "Home Assistant > 个人资料 > 安全 > 长期访问令牌。",
                ),
            ),
        ),
        _l(
            "Its address and a long-lived access token.",
            "Son adresse et un jeton d'accès longue durée.",
            "Su dirección y un token de acceso de larga duración.",
            "它的地址和一个长期访问令牌。",
        ),
        test=_test_home_assistant,
    ),
    "dreams": Config(
        (
            Field(
                "DREAMS_LEAVE_OUT",
                "list",
                _l(
                    "Topics never raised on its own",
                    "Sujets jamais abordés de lui-même",
                    "Temas que nunca saca por su cuenta",
                    "绝不主动提起的话题",
                ),
                _l(
                    "Not in the dreams, the ideas, the meals' advice or any reply, unless you ask.",
                    "Ni dans les rêves, les idées, les conseils des repas ou une réponse, sauf "
                    "si tu le demandes.",
                    "Ni en los sueños, las ideas, los consejos de las comidas ni en una "
                    "respuesta, salvo que lo pidas.",
                    "不会出现在梦境、想法、饮食建议或任何回复中，除非你主动问起。",
                ),
                placeholder="money",
            ),
        ),
        _l(
            "Optional: the topics it never raises on its own.",
            "En option : les sujets qu'il n'aborde jamais de lui-même.",
            "Opcional: los temas que nunca saca por su cuenta.",
            "可选：它绝不主动提起的话题。",
        ),
    ),
    "outdoor": Config(
        (
            Field(
                "OUTDOOR_ACTIVITIES",
                "list",
                _l("Your activities", "Tes activités", "Tus actividades", "你的活动"),
                required=True,
                item="choice",
                choices=tuple(CATALOG),
            ),
        ),
        _l(
            "The activities you do outdoors.",
            "Les activités que tu fais dehors.",
            "Las actividades que haces al aire libre.",
            "你在户外进行的活动。",
        ),
    ),
    "hosting": Config(
        (
            Field(
                "HOSTING_PROVIDER",
                "choice",
                _l("Provider", "Hébergeur", "Proveedor", "服务商"),
                required=True,
                choices=("hostinger", "hetzner"),
                choice_labels={
                    "hostinger": _l("Hostinger", "Hostinger", "Hostinger", "Hostinger"),
                    "hetzner": _l(
                        "Hetzner Cloud", "Hetzner Cloud", "Hetzner Cloud", "Hetzner Cloud"
                    ),
                },
            ),
            _secret(
                "HOSTING_API_TOKEN",
                _l("API token", "Jeton d'API", "Token de API", "API 令牌"),
                required=True,
            ),
        ),
        _l(
            "An API token from your hosting provider.",
            "Un jeton d'API de ton hébergeur.",
            "Un token de API de tu proveedor de alojamiento.",
            "来自你的托管服务商的 API 令牌。",
        ),
        test=_test_hosting,
        applies="live",
    ),
    "startup_reviews": Config(
        (
            Field(
                "STARTUP_REVIEW_PLATFORM",
                "text",
                _l(
                    "Where you invest",
                    "Où tu investis",
                    "Dónde inviertes",
                    "你的投资平台",
                ),
                _l(
                    "The club or platform you invest through, as you call it (optional).",
                    "Le club ou la plateforme par lequel tu investis, comme tu l'appelles "
                    "(facultatif).",
                    "El club o la plataforma con la que inviertes, como la llamas (opcional).",
                    "你投资时使用的俱乐部或平台，按你的叫法填写（可选）。",
                ),
                placeholder="Example Club",
            ),
            Field(
                "STARTUP_REVIEW_SITES",
                "list",
                _l("Its sites", "Ses sites", "Sus sitios", "它的网站"),
                _l(
                    "Only their pages and downloads go with a review, besides the files you send.",
                    "Seuls leurs pages et téléchargements vont dans une analyse, en plus des "
                    "fichiers que tu envoies.",
                    "Solo sus páginas y descargas entran en un análisis, además de los "
                    "archivos que envíes.",
                    "除你发送的文件外，只有这些网站的页面和下载内容会用于分析。",
                ),
                placeholder="club.example.com",
                pattern=r"[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?",
            ),
        ),
        _l(
            "Optionally, the platform you invest through and its sites.",
            "Si tu veux, la plateforme par laquelle tu investis et ses sites.",
            "Si quieres, la plataforma con la que inviertes y sus sitios.",
            "可选：你投资时使用的平台及其网站。",
        ),
    ),
    "connectors": Config(
        (
            Field(
                "MCP_SERVERS",
                "objects",
                _l("Connectors", "Connecteurs", "Conectores", "连接器"),
                _l(
                    "A service with a browser login (Qonto): use Sign in to a service.",
                    "Un service à connexion par navigateur (Qonto) : utilise Se connecter à "
                    "un service.",
                    "Un servicio con inicio de sesión en el navegador (Qonto): usa Iniciar "
                    "sesión en un servicio.",
                    "需要浏览器登录的服务（如 Qonto）：请使用“登录服务”。",
                ),
                required=True,
                keeps=SIGN_IN_KEYS,
                fields=(
                    Field(
                        "name",
                        "text",
                        _l("Short name", "Nom court", "Nombre corto", "简称"),
                        required=True,
                        placeholder="bank",
                        pattern=r"[a-z][a-z0-9_]{0,19}",
                    ),
                    Field(
                        "label",
                        "text",
                        _l("Shown as", "Affiché comme", "Se muestra como", "显示名称"),
                        placeholder="Qonto",
                    ),
                    Field(
                        "url",
                        "url",
                        _l(
                            "MCP server address",
                            "Adresse du serveur MCP",
                            "Dirección del servidor MCP",
                            "MCP 服务器地址",
                        ),
                        required=True,
                        placeholder="https://mcp.example.com/mcp",
                    ),
                    _secret("token", _l("API token", "Jeton d'API", "Token de API", "API 令牌")),
                    Field(
                        "writes",
                        "choice",
                        _l("Changes", "Modifications", "Cambios", "修改"),
                        choices=("off", "confirm"),
                        choice_labels={
                            "off": _l("Read only", "Lecture seule", "Solo lectura", "只读"),
                            "confirm": _l(
                                "On my yes",
                                "Sur mon accord",
                                "Con mi visto bueno",
                                "经我同意",
                            ),
                        },
                    ),
                ),
            ),
        ),
        _l(
            "The service's MCP server address, and its API token or a sign-in.",
            "L'adresse du serveur MCP du service, et son jeton d'API ou une connexion.",
            "La dirección del servidor MCP del servicio, y su token de API o un inicio de sesión.",
            "该服务的 MCP 服务器地址，以及其 API 令牌或登录。",
        ),
        test=_test_connectors,
    ),
    "wake": Config(
        (
            Field(
                "WAKE_DEVICES",
                "objects",
                _l("Computers", "Ordinateurs", "Ordenadores", "电脑"),
                _l(
                    "Wake-on-LAN from this server needs it on your home network; from "
                    "elsewhere, use Home Assistant or a sleep proxy.",
                    "Le Wake-on-LAN depuis ce serveur exige qu'il soit sur ton réseau local ; "
                    "d'ailleurs, passe par Home Assistant ou un proxy de veille.",
                    "El Wake-on-LAN desde este servidor necesita que esté en tu red local; "
                    "desde fuera, usa Home Assistant o un proxy de reposo.",
                    "从本服务器发送网络唤醒需要它在你的家庭网络中；在其他地方请使用 "
                    "Home Assistant 或睡眠代理。",
                ),
                required=True,
                fields=(
                    Field(
                        "name",
                        "text",
                        _l("Short name", "Nom court", "Nombre corto", "简称"),
                        required=True,
                        placeholder="desktop",
                        pattern=r"[a-z][a-z0-9_-]{0,19}",
                    ),
                    Field(
                        "label",
                        "text",
                        _l("Shown as", "Affiché comme", "Se muestra como", "显示名称"),
                    ),
                    Field(
                        "machine",
                        "text",
                        _l(
                            "Its name in the handoff notes",
                            "Son nom dans les notes de passation",
                            "Su nombre en las notas de handoff",
                            "它在交接笔记中的名称",
                        ),
                        placeholder="desktop",
                        pattern=r"[a-z0-9][a-z0-9._-]{0,39}",
                    ),
                    Field(
                        "method",
                        "choice",
                        _l("How", "Comment", "Cómo", "方式"),
                        required=True,
                        choices=("wol", "home_assistant", "sleep_proxy"),
                        choice_labels={
                            "wol": _l(
                                "Wake-on-LAN from this server",
                                "Wake-on-LAN depuis ce serveur",
                                "Wake-on-LAN desde este servidor",
                                "从本服务器网络唤醒",
                            ),
                            "home_assistant": _l(
                                "Wake-on-LAN through Home Assistant",
                                "Wake-on-LAN par Home Assistant",
                                "Wake-on-LAN a través de Home Assistant",
                                "通过 Home Assistant 网络唤醒",
                            ),
                            "sleep_proxy": _l(
                                "A Mac, through a sleep proxy",
                                "Un Mac, par un proxy de veille",
                                "Un Mac, a través de un proxy de reposo",
                                "Mac，通过睡眠代理",
                            ),
                        },
                    ),
                    Field(
                        "mac",
                        "text",
                        _l("MAC address", "Adresse MAC", "Dirección MAC", "MAC 地址"),
                        placeholder="00:00:5e:00:53:01",
                        pattern=r"[0-9A-Fa-f]{2}([:-]?)(?:[0-9A-Fa-f]{2}\1){4}[0-9A-Fa-f]{2}",
                    ),
                    Field(
                        "broadcast",
                        "text",
                        _l(
                            "Broadcast address (optional)",
                            "Adresse de diffusion (facultatif)",
                            "Dirección de difusión (opcional)",
                            "广播地址（可选）",
                        ),
                        placeholder="192.168.1.255",
                        pattern=r"\d{1,3}(\.\d{1,3}){3}",
                    ),
                    Field(
                        "host",
                        "host",
                        _l(
                            "Its fixed address at home",
                            "Son adresse fixe à la maison",
                            "Su dirección fija en casa",
                            "它在家中的固定地址",
                        ),
                        _l(
                            "How the server tells it woke; needed for a sleep proxy.",
                            "Ce qui dit au serveur qu'il s'est réveillé ; nécessaire pour un "
                            "proxy de veille.",
                            "Cómo sabe el servidor que se despertó; necesaria con un proxy de "
                            "reposo.",
                            "服务器借此判断它已唤醒；使用睡眠代理时必填。",
                        ),
                        lan=True,
                        placeholder="192.168.1.50",
                    ),
                    Field(
                        "port",
                        "number",
                        _l(
                            "A port it answers on",
                            "Un port où il répond",
                            "Un puerto en el que responde",
                            "它响应的端口",
                        ),
                        minimum=1,
                        maximum=65535,
                        placeholder="22",
                    ),
                    Field(
                        "wake_port",
                        "number",
                        _l(
                            "Wake service port (optional)",
                            "Port du service de réveil (facultatif)",
                            "Puerto del servicio de despertar (opcional)",
                            "唤醒服务端口（可选）",
                        ),
                        minimum=1,
                        maximum=65535,
                        placeholder="8932",
                    ),
                    _secret(
                        "wake_token",
                        _l(
                            "Wake service token",
                            "Jeton du service de réveil",
                            "Token del servicio de despertar",
                            "唤醒服务令牌",
                        ),
                        help=_l(
                            "The token scripts/wake_service_setup.sh wrote on the computer.",
                            "Le jeton que scripts/wake_service_setup.sh a écrit sur l'ordinateur.",
                            "El token que scripts/wake_service_setup.sh escribió en el ordenador.",
                            "scripts/wake_service_setup.sh 在电脑上写入的令牌。",
                        ),
                    ),
                    Field(
                        "connector",
                        "text",
                        _l(
                            "Connector that runs on it (optional)",
                            "Connecteur qui tourne dessus (facultatif)",
                            "Conector que se ejecuta en él (opcional)",
                            "在其上运行的连接器（可选）",
                        ),
                        placeholder="bridge",
                        pattern=r"[a-z][a-z0-9_]{0,19}",
                    ),
                ),
            ),
        ),
        _l(
            "Each computer to wake: its MAC address or its address at home.",
            "Chaque ordinateur à réveiller : son adresse MAC ou son adresse à la maison.",
            "Cada ordenador que despertar: su dirección MAC o su dirección en casa.",
            "每台要唤醒的电脑：它的 MAC 地址或在家中的地址。",
        ),
    ),
    "vault_bitwarden": Config(
        (
            Field(
                "BITWARDEN_URL",
                "url",
                _l("Server", "Serveur", "Servidor", "服务器"),
                _l(
                    "https://vault.bitwarden.com, https://vault.bitwarden.eu or your "
                    "Vaultwarden's address.",
                    "https://vault.bitwarden.com, https://vault.bitwarden.eu ou l'adresse de ton "
                    "Vaultwarden.",
                    "https://vault.bitwarden.com, https://vault.bitwarden.eu o la dirección de tu "
                    "Vaultwarden.",
                    "https://vault.bitwarden.com、https://vault.bitwarden.eu "
                    "或你的 Vaultwarden 地址。",
                ),
                required=True,
                lan=True,
                placeholder="https://vault.bitwarden.com",
            ),
            Field(
                "BITWARDEN_EMAIL",
                "text",
                _l("Account email", "E-mail du compte", "Correo de la cuenta", "账户邮箱"),
                _l(
                    "A dedicated account that holds only the logins the assistant may use.",
                    "Un compte dédié qui ne contient que les connexions que l'assistant peut "
                    "utiliser.",
                    "Una cuenta dedicada que solo guarda los inicios de sesión que el asistente "
                    "puede usar.",
                    "一个专用账户，只存放助手可以使用的登录信息。",
                ),
                required=True,
                placeholder="lineup@example.com",
                pattern=r"[^@\s]{1,64}@[^@\s]{1,190}",
            ),
            Field(
                "BITWARDEN_CLIENT_ID",
                "text",
                _l(
                    "API key: client_id",
                    "Clé d'API : client_id",
                    "Clave de API: client_id",
                    "API 密钥：client_id",
                ),
                _l(
                    "Account settings > Security > Keys > View API key.",
                    "Paramètres du compte > Sécurité > Clés > Voir la clé d'API.",
                    "Configuración de la cuenta > Seguridad > Claves > Ver clave de API.",
                    "账户设置 > 安全 > 密钥 > 查看 API 密钥。",
                ),
                required=True,
                placeholder="user.00000000-0000-0000-0000-000000000000",
                pattern=r"user\.[0-9A-Fa-f-]{36}",
            ),
            _secret(
                "BITWARDEN_CLIENT_SECRET",
                _l(
                    "API key: client_secret",
                    "Clé d'API : client_secret",
                    "Clave de API: client_secret",
                    "API 密钥：client_secret",
                ),
                required=True,
            ),
            _secret(
                "BITWARDEN_PASSWORD",
                _l(
                    "Account master password",
                    "Mot de passe principal du compte",
                    "Contraseña maestra de la cuenta",
                    "账户主密码",
                ),
                required=True,
                help=_l(
                    "Decrypts the vault on your server, only when a login is filled; never shown "
                    "again.",
                    "Déchiffre le coffre sur ton serveur, seulement quand une connexion est "
                    "remplie ; jamais réaffiché.",
                    "Descifra la bóveda en tu servidor, solo al rellenar un inicio de sesión; no "
                    "se vuelve a mostrar.",
                    "仅在填写登录信息时在你的服务器上解密密码库；不会再次显示。",
                ),
            ),
            Field(
                "BITWARDEN_COLLECTION",
                "text",
                _l(
                    "Collection ID (optional)",
                    "ID de la collection (facultatif)",
                    "ID de la colección (opcional)",
                    "集合 ID（可选）",
                ),
                _l(
                    "Only the logins of this collection.",
                    "Seulement les connexions de cette collection.",
                    "Solo los inicios de sesión de esta colección.",
                    "只使用此集合中的登录信息。",
                ),
                pattern=r"[0-9A-Fa-f-]{36}",
            ),
        ),
        _l(
            "A dedicated Bitwarden or Vaultwarden account, its API key and password.",
            "Un compte Bitwarden ou Vaultwarden dédié, sa clé d'API et son mot de passe.",
            "Una cuenta dedicada de Bitwarden o Vaultwarden, su clave de API y su contraseña.",
            "一个专用的 Bitwarden 或 Vaultwarden 账户、其 API 密钥和密码。",
        ),
        test=_test_bitwarden,
        module="argon2",
        extra="bitwarden",
    ),
    "vault_onepassword": Config(
        (
            _secret(
                "ONEPASSWORD_TOKEN",
                _l(
                    "Service account token",
                    "Jeton du compte de service",
                    "Token de la cuenta de servicio",
                    "服务账户令牌",
                ),
                required=True,
                help=_l(
                    "A service account that may read one vault only, the one below.",
                    "Un compte de service qui ne peut lire qu'un seul coffre, celui ci-dessous.",
                    "Una cuenta de servicio que solo puede leer una bóveda, la de abajo.",
                    "一个只能读取一个密码库（即下面这个）的服务账户。",
                ),
            ),
            Field(
                "ONEPASSWORD_VAULT",
                "text",
                _l("Vault ID", "ID du coffre", "ID de la bóveda", "密码库 ID"),
                _l(
                    "A dedicated vault holding only the logins the assistant may use.",
                    "Un coffre dédié qui ne contient que les connexions que l'assistant peut "
                    "utiliser.",
                    "Una bóveda dedicada que solo guarda los inicios de sesión que el asistente "
                    "puede usar.",
                    "一个专用密码库，只存放助手可以使用的登录信息。",
                ),
                required=True,
                pattern=r"[a-z0-9]{26}",
            ),
        ),
        _l(
            "A 1Password service account that reads one dedicated vault.",
            "Un compte de service 1Password qui lit un coffre dédié.",
            "Una cuenta de servicio de 1Password que lee una bóveda dedicada.",
            "一个读取专用密码库的 1Password 服务账户。",
        ),
        test=_test_onepassword,
        module="onepassword",
        extra="onepassword",
    ),
}

for _name, _config in CONFIGS.items():
    for _field in _config.fields:
        assert _field.kind in KINDS, (_name, _field.key)
        assert not _field.stored or _field.attr in Settings.model_fields, (_name, _field.key)


def config_of(name: str) -> Config | None:
    return CONFIGS.get(name)


# --- Reading the settings as they stand -------------------------------------------------------


def is_set(value: Any) -> bool:
    if isinstance(value, SecretStr):
        return bool(value.get_secret_value())
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, dict)):
        return bool(value)
    if isinstance(value, bool):
        return value
    return value is not None


def configured(
    config: Config, settings: Settings, requires: Callable[[Settings], bool] | None
) -> bool:
    """Whether what the sheet needs is there (``.env`` or the app's): every required
    setting, one of ``one_of``, and a sign-in made elsewhere (``requires``)."""
    for f in config.fields:
        if f.kind == "sign_in":
            if requires is not None and not requires(settings):
                return False
            continue
        if f.required and not is_set(getattr(settings, f.attr)):
            return False
    if config.one_of and not any(is_set(getattr(settings, k.lower())) for k in config.one_of):
        return False
    return True


def _public(value: Any, f: Field) -> Any:
    """A setting as the app may read it: never a secret."""
    if isinstance(value, SecretStr) or f.secret:
        return None
    if f.kind == "objects":
        items = []
        for entry in value or []:
            data = entry.model_dump() if isinstance(entry, BaseModel) else dict(entry)
            item = {
                sub.key: (
                    {"set": is_set(data.get(sub.key))}
                    if sub.secret
                    else _plain_json(data.get(sub.key))
                )
                for sub in f.fields
            }
            if f.keeps:
                item["signed_in"] = signed_in(data)
            items.append(item)
        return items
    return _plain_json(value)


def signed_in(data: dict[str, Any]) -> dict[str, Any] | None:
    """A connector's sign-in as the app shows it: who, and since when; never a token."""
    if not is_set(data.get("refresh_token")):
        return None
    who, at = data.get("account"), data.get("signed_in_at")
    return {
        "account": who if isinstance(who, str) and who else None,
        "at": at if isinstance(at, str) and at else None,
        "revocable": bool(data.get("revocation_url")),
    }


def _plain_json(value: Any) -> Any:
    if isinstance(value, SecretStr):
        return None
    if isinstance(value, (list, tuple)):
        return [_plain_json(v) for v in value]
    if isinstance(value, BaseModel):
        return _plain_json(value.model_dump())
    if isinstance(value, dict):
        return {k: _plain_json(v) for k, v in value.items()}
    return value


def describe(
    name: str,
    config: Config,
    settings: Settings,
    from_app: set[str],
    language: str,
    requires: Callable[[Settings], bool] | None = None,
) -> dict[str, Any]:
    """The Configure sheet of one feature, as ``GET /features/{name}/settings`` serves it."""
    fields = []
    for f in config.fields:
        value = getattr(settings, f.attr) if f.stored else None
        item: dict[str, Any] = {
            "key": f.key,
            "kind": f.kind,
            "label": say(f.label, language),
            "help": say(f.help, language) if f.help else None,
            "required": f.required,
            "from": ("app" if f.key in from_app else "server" if is_set(value) else None)
            if f.stored
            else None,
        }
        if f.secret:
            item["set"] = is_set(value)
        elif f.kind == "sign_in":
            item["target"] = f.target
            item["set"] = requires(settings) if requires is not None else False
        else:
            item["value"] = _public(value, f)
        if f.placeholder:
            item["placeholder"] = f.placeholder
        if f.choices:
            item["choices"] = [
                {
                    "value": c,
                    "label": say(f.choice_labels[c], language) if c in f.choice_labels else c,
                }
                for c in f.choices
            ]
        if f.kind in ("number",) or f.item == "number":
            item["minimum"], item["maximum"] = f.minimum, f.maximum
        if f.kind in ("url", "host"):
            item["lan"] = f.lan
        if f.kind == "list":
            item["item"] = f.item
        if f.kind == "objects":
            item["key_field"] = f.key_field
            if f.keeps:
                item["sign_in"] = True
            item["fields"] = [
                {
                    "key": sub.key,
                    "kind": sub.kind,
                    "label": say(sub.label, language),
                    "required": sub.required,
                    **({"placeholder": sub.placeholder} if sub.placeholder else {}),
                    **(
                        {
                            "choices": [
                                {
                                    "value": c,
                                    "label": say(sub.choice_labels.get(c, {"en": c}), language),
                                }
                                for c in sub.choices
                            ]
                        }
                        if sub.choices
                        else {}
                    ),
                }
                for sub in f.fields
            ]
        fields.append(item)
    return {
        "name": name,
        "what": say(config.what, language),
        "fields": fields,
        "one_of": list(config.one_of),
        "configured": configured(config, settings, requires),
        "test": config.test is not None,
        "applies": config.applies,
    }


# --- Checking what the app sends -------------------------------------------------------------


def _folded(text: str) -> str:
    return " ".join("".join(ch for ch in text if ch.isprintable() or ch.isspace()).split())


def _text(f: Field, value: Any, key: str) -> str:
    if not isinstance(value, str):
        raise SettingError(key, "text")
    text = _folded(value)
    if len(text) > TEXT_LIMIT:
        raise SettingError(key, "too_long")
    if text and f.pattern and not re.fullmatch(f.pattern, text):
        raise SettingError(key, "format")
    return text


async def _url(f: Field, value: Any, key: str) -> str:
    text = _text(f, value, key)
    if not text:
        return text
    parts = urlsplit(text)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise SettingError(key, "url")
    if parts.username or parts.password:
        raise SettingError(key, "url")
    if parts.scheme == "http" and not f.lan:
        raise SettingError(key, "https")
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        raise SettingError(key, "url") from None
    await _reachable_host(parts.hostname, port, f.lan, key)
    return text


async def _streams(text: str, key: str) -> None:
    """Camera streams: each an RTSP address on the home network, never the server itself
    or the cloud's metadata. Their logins are the secret, so a new host comes with them."""
    from lineup_agent.tools.cameras import RTSP_PORT, STREAM_SCHEMES, parse_rtsp_cameras

    try:
        cameras = parse_rtsp_cameras(text)
    except ValueError:
        raise SettingError(key, "stream") from None
    if not cameras:
        raise SettingError(key, "stream")
    for camera in cameras:
        parts = urlsplit(camera.url)
        if parts.scheme.lower() not in STREAM_SCHEMES or not parts.hostname:
            raise SettingError(key, "stream")
        try:
            port = parts.port or RTSP_PORT
        except ValueError:
            raise SettingError(key, "stream") from None
        await _reachable_host(parts.hostname, port, True, key)


async def _reachable_host(host: str, port: int, lan: bool, key: str) -> None:
    try:
        await allowed_addresses(host, port, lan)
    except SettingError as exc:
        raise SettingError(key, exc.reason, **exc.values) from None


_HOST = re.compile(r"(?=.{1,253}\Z)[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?")


async def _host(f: Field, value: Any, key: str) -> str:
    text = _text(f, value, key)
    if not text:
        return text
    try:
        ipaddress.ip_address(text)
    except ValueError:
        if not _HOST.fullmatch(text):
            raise SettingError(key, "host") from None
    await _reachable_host(text, 443, f.lan, key)
    return text


def _number(f: Field, value: Any, key: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise SettingError(key, "number")
    try:
        number = int(value)
    except ValueError:
        raise SettingError(key, "number") from None
    low = f.minimum if f.minimum is not None else -(2**31)
    high = f.maximum if f.maximum is not None else 2**31
    if not low <= number <= high:
        raise SettingError(key, "range", minimum=low, maximum=high)
    return number


async def _one(f: Field, value: Any, key: str) -> Any:
    """One value of ``f``'s kind, checked; ``None`` for one left empty."""
    if f.kind == "toggle":
        if not isinstance(value, bool):
            raise SettingError(key, "toggle")
        return value
    if f.kind == "number":
        return None if value in ("", None) else _number(f, value, key)
    if f.kind == "choice":
        if value not in f.choices:
            raise SettingError(key, "choice")
        return value
    if f.kind == "secret":
        if not isinstance(value, str):
            raise SettingError(key, "text")
        secret = value.strip()
        if len(secret) > SECRET_LIMIT:
            raise SettingError(key, "too_long")
        if any(not ch.isprintable() for ch in secret):
            raise SettingError(key, "format")
        if secret and f.streams:
            await _streams(secret, key)
        return secret or None
    if f.kind == "url":
        return await _url(f, value, key) or None
    if f.kind == "host":
        return await _host(f, value, key) or None
    return _text(f, value, key) or None


async def _list(f: Field, value: Any, key: str) -> list[Any]:
    if not isinstance(value, list):
        raise SettingError(key, "list")
    if len(value) > LIST_LIMIT:
        raise SettingError(key, "list_long", limit=LIST_LIMIT)
    item = Field(
        f.key,
        f.item,
        f.label,
        choices=f.choices,
        pattern=f.pattern,
        minimum=f.minimum,
        maximum=f.maximum,
    )
    out = []
    for entry in value:
        checked = await _one(item, entry, key)
        if checked is not None and checked not in out:
            out.append(checked)
    return out


def _place(value: Any) -> str:
    """Where a destination setting points, compared without a trailing slash or case."""
    return _plain(value).strip().rstrip("/").lower()


async def _objects(f: Field, value: Any, key: str, before: list[Any]) -> list[dict[str, Any]]:
    """A list of small forms. A secret left out of an item keeps the one its namesake had."""
    if not isinstance(value, list):
        raise SettingError(key, "list")
    if len(value) > OBJECTS_LIMIT:
        raise SettingError(key, "list_long", limit=OBJECTS_LIMIT)
    kept = {}
    for entry in before or []:
        data = entry.model_dump() if isinstance(entry, BaseModel) else dict(entry)
        kept[data.get(f.key_field)] = data
    out: list[dict[str, Any]] = []
    for entry in value:
        if not isinstance(entry, dict):
            raise SettingError(key, "list")
        item: dict[str, Any] = {}
        left_out: list[Field] = []
        for sub in f.fields:
            raw = entry.get(sub.key)
            if raw is None or (sub.secret and raw == ""):
                left_out.append(sub)
                continue
            checked = await _one(sub, raw, key)
            if checked is None and sub.required:
                raise SettingError(key, "required")
            if checked is not None:
                item[sub.key] = checked
        old = kept.get(item.get(f.key_field))
        for sub in left_out:
            # A secret left out keeps its namesake's, only while it goes to the same place.
            if sub.secret and isinstance(old, dict) and is_set(old.get(sub.key)):
                if any(_place(item.get(b)) != _place(old.get(b)) for b in sub.bound):
                    raise SettingError(key, "rebind")
                item[sub.key] = _plain(old.get(sub.key))
            elif sub.required:
                raise SettingError(key, "required")
        if f.keeps and isinstance(old, dict) and any(is_set(old.get(k)) for k in f.keeps):
            # A sign-in stays with the address it was made for, as a secret does.
            if _place(item.get("url")) != _place(old.get("url")):
                raise SettingError(key, "sign_in_again")
            for kept in f.keeps:
                if is_set(old.get(kept)):
                    item[kept] = _plain(old.get(kept))
        out.append(item)
    names = [item.get(f.key_field) for item in out]
    if len(set(names)) != len(names):
        raise SettingError(key, "duplicate")
    return out


async def check(
    config: Config, settings: Settings, values: dict[str, Any], remove: Iterable[str]
) -> dict[str, Any]:
    """What the app sent, checked: ``{attr: value}``, ``None`` for a setting removed. A key
    of no field of the sheet, a value of the wrong kind or an address the server must not
    call raises ``SettingError`` naming the field."""
    changes: dict[str, Any] = {}
    known = {f.key: f for f in config.fields if f.stored}
    for key in values:
        if key not in known:
            raise SettingError(key, "invalid")
    for key in remove:
        if key not in known:
            raise SettingError(key, "invalid")
        changes[known[key].attr] = None
    for key, raw in values.items():
        f = known[key]
        if raw is None:
            changes[f.attr] = None
        elif f.kind == "list":
            changes[f.attr] = await _list(f, raw, key)
        elif f.kind == "objects":
            changes[f.attr] = await _objects(f, raw, key, getattr(settings, f.attr))
        else:
            changes[f.attr] = await _one(f, raw, key)
    after = {f.attr: changes.get(f.attr, getattr(settings, f.attr)) for f in known.values()}
    for f in known.values():
        if f.required and f.attr in changes and not is_set(after[f.attr]):
            raise SettingError(f.key, "required")
        # A secret kept on the server stays bound to where it was given for: send it again
        # with a new address, or it never leaves for that address (a save or a test).
        if f.secret and f.bound and f.attr not in changes and is_set(getattr(settings, f.attr)):
            for bound in f.bound:
                place = known[bound].attr
                if place in changes and _place(changes[place]) != _place(getattr(settings, place)):
                    raise SettingError(f.key, "rebind")
    if config.one_of and any(k.lower() in changes for k in config.one_of):
        if not any(is_set(after[k.lower()]) for k in config.one_of):
            raise SettingError(config.one_of[0], "one_of")
    return changes


def merged(settings: Settings, changes: dict[str, Any]) -> Values:
    """The values a test runs with: the settings as they stand, and what the app sent."""
    out: Values = {}
    for name in Settings.model_fields:
        out[name] = getattr(settings, name)
    out.update({k: v for k, v in changes.items()})
    return out


# --- Where they are kept ------------------------------------------------------------------------


def _sensitive_attrs() -> set[str]:
    return {f.attr for config in CONFIGS.values() for f in config.fields if f.sensitive}


def _read(path: Path, key: str) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        log.warning("App settings %s unreadable (%s): using .env", path.name, type(exc).__name__)
        return {}
    found = data.get(key) if isinstance(data, dict) else None
    if not isinstance(found, dict):
        return {}
    return {k: v for k, v in found.items() if k in Settings.model_fields}


def _write(path: Path, content: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".server-settings-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            json.dump(content, file, ensure_ascii=False, indent=1, sort_keys=True)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


class AppSettings:
    """The settings set in the app, in ``folder`` (``HUB_DIR``): two files, mode 600."""

    def __init__(self, folder: Path | str, now: Callable[[], datetime] | None = None) -> None:
        self.folder = Path(folder)
        self.now = now or (lambda: datetime.now(UTC))
        self._lock = threading.Lock()
        self.values = _read(self.folder / VALUES_FILE, "values")
        self.secrets = _read(self.folder / SECRETS_FILE, "secrets")

    def overrides(self) -> dict[str, Any]:
        """``{attr: value}``, ``None`` for a setting removed in the app."""
        with self._lock:
            return {**self.values, **self.secrets}

    def keys(self) -> set[str]:
        return {attr.upper() for attr in self.overrides()}

    def update(self, changes: dict[str, Any], by: str) -> None:
        sensitive = _sensitive_attrs()
        with self._lock:
            values, secrets = dict(self.values), dict(self.secrets)
            for attr, value in changes.items():
                (secrets if attr in sensitive else values)[attr] = value
            stamp = {
                "updated_at": self.now().isoformat(timespec="seconds").replace("+00:00", "Z"),
                "updated_by": by,
            }
            if values != self.values:
                _write(self.folder / VALUES_FILE, {"values": values, **stamp})
            if secrets != self.secrets:
                _write(self.folder / SECRETS_FILE, {"secrets": secrets, **stamp})
            self.values, self.secrets = values, secrets

    def secret_texts(self) -> list[str]:
        """Every secret kept, to take out of any text the server might show."""
        found: list[str] = []
        for value in self.overrides().values():
            found += list(_strings(value))
        return [text for text in found if len(text) >= 6]


def _strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def _defaulted(attr: str, value: Any) -> Any:
    if value is not None:
        return value
    return Settings.model_fields[attr].get_default(call_default_factory=True)


def apply(settings: Settings, overrides: dict[str, Any]) -> Settings:
    """``settings`` with what the app set winning over ``.env``. A value the settings refuse
    (``.env`` changed since) is left out, by name only in the log."""
    if not overrides:
        return settings
    kept = {attr: _defaulted(attr, value) for attr, value in overrides.items()}
    for _ in range(len(kept) + 1):
        try:
            return type(settings)(**kept)
        except ValidationError as exc:
            bad = {str(e["loc"][0]) for e in exc.errors(include_input=False) if e.get("loc")}
            bad &= set(kept)
            if not bad:
                log.warning("The settings set in the app are not used: they do not fit .env")
                return settings
            log.warning("Settings set in the app left out: %s", ", ".join(sorted(bad)).upper())
            for attr in bad:
                kept.pop(attr)
    return settings


def with_app_settings(settings: Settings) -> Settings:
    """What the server starts with: ``.env``, then what the app set (in ``HUB_DIR``)."""
    if not settings.hub_enabled:
        return settings
    return apply(settings, AppSettings(settings.hub_path).overrides())


def validated(settings: Settings, overrides: dict[str, Any]) -> tuple[Settings, str | None]:
    """The settings these overrides make, or the key of the first one they refuse."""
    kept = {attr: _defaulted(attr, value) for attr, value in overrides.items()}
    try:
        return type(settings)(**kept), None
    except ValidationError as exc:
        for error in exc.errors(include_input=False):
            loc = error.get("loc") or ()
            if loc and str(loc[0]) in kept:
                return settings, str(loc[0]).upper()
        return settings, next(iter(kept), "").upper() or None


def redact(text: str, secrets: Iterable[str]) -> str:
    for secret in sorted(set(secrets), key=len, reverse=True):
        if secret:
            text = text.replace(secret, "••••")
    return text


async def run_test(config: Config, values: Values, network: Network | None = None) -> TestResult:
    if config.test is None:
        return TestResult(False, _ERRORS["invalid"])
    own = network is None
    network = network or Network()
    try:
        return await asyncio.wait_for(config.test(values, network), TEST_TIMEOUT + 2)
    except TimeoutError:
        return TestResult(
            False,
            _l(
                "The service did not answer in time.",
                "Le service n'a pas répondu à temps.",
                "El servicio no respondió a tiempo.",
                "服务未及时响应。",
            ),
        )
    finally:
        if own:
            await network.aclose()
