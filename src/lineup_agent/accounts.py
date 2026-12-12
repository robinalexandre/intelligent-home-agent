"""The user's personal accounts in one list (docs/accounts.md): mailboxes, calendars and
contacts, from ``.env`` and from the Lineup app's Accounts screen (hub_accounts.py).

One account is one login at one provider and offers up to three services: mail (IMAP,
with a password or OAuth's XOAUTH2), calendar (CalDAV, Google Calendar, Microsoft Graph)
and contacts (CardDAV birthdays). The list is kept in ``DATA_DIR/accounts.json`` (mode 600)
with each account's secret: an app password or an OAuth refresh token, never served.

``.env`` accounts are copied into the list at each start (``migrate_env``): their login
stays in ``.env`` and is read from there again; what the user changed in the app (paused,
the calendars shown, removed) is kept, unless ``.env`` itself changes for that account.
An older server reads ``.env`` alone and never sees this file.

``AccountsRuntime`` is what the rest of the server reads: the mail accounts as
``MailAccount`` (``mail_accounts``), the agenda as ``LiveCalendar``; every change made from
the app calls ``changed``, whose listeners (main.py) rebuild the tools and the mail watch at
once, with no restart.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import secrets
import tempfile
import threading
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx

from lineup_agent import dev_providers
from lineup_agent.config import MailAccount, Settings
from lineup_agent.mail_send import MailOutbox
from lineup_agent.oauth import (
    GOOGLE_AUTHORIZE_URL,
    GOOGLE_LEGACY_CALENDAR_READ,
    GOOGLE_SCOPES,
    MICROSOFT_SCOPES,
    OAuthClient,
    SignInError,
    TokenManager,
    Tokens,
    Unreachable,
    google_client,
    microsoft_client,
    pkce_pair,
    poll_device_code,
    revoke_google,
    scopes_for,
    start_device_code,
)
from lineup_agent.tools.base import ToolError
from lineup_agent.tools.calendar import (
    CalDavAccount,
    CalDavCalendar,
    CalendarEvent,
    event_fields,
)
from lineup_agent.tools.calendar_google import GoogleCalendar
from lineup_agent.tools.calendar_microsoft import GraphCalendar
from lineup_agent.tools.contacts import CardDavBirthdays
from lineup_agent.tools.mail import ImapMailbox, open_imap
from lineup_agent.typed_hosts import (
    DAV_PORTS,
    IMAP_PORTS,
    SMTP_PORTS,
    HostRefused,
    dav_target,
    guarded_http,
    shared_guarded_http,
)

log = logging.getLogger(__name__)

ACCOUNTS_FILE = "accounts.json"
SERVICES = ("mail", "calendar", "contacts")
GOOGLE_CALLBACK_PATH = "/v1/accounts/google/callback"
WEB_RETURN_PATH = "/lineup/settings/accounts"
FLOW_SECONDS = 600
# An ended flow stays readable this long, for the app to learn how it ended.
FLOW_KEPT_SECONDS = 600
MAX_ACCOUNTS = 30
# What is read from .env at each start and never written to the file.
ENV_ONLY = frozenset({"env_mail", "env_caldav_secret", "env_carddav_secret"})


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    # Services an account of it can offer, and those a password login gives when narrower.
    services: tuple[str, ...]
    password_services: tuple[str, ...] | None = None
    oauth: str | None = None
    password: bool = True
    help_url: str | None = None
    imap: tuple[str, int] | None = None
    smtp: tuple[str, int] | None = None
    caldav_url: str | None = None
    carddav_url: str | None = None
    # The form asks for these ("other").
    fields: tuple[str, ...] = ()
    # Hosts that say an account of .env is one of this provider's.
    hosts: tuple[str, ...] = ()


PROVIDERS: dict[str, Provider] = {
    p.id: p
    for p in (
        Provider(
            "icloud",
            "iCloud",
            ("mail", "calendar", "contacts"),
            help_url="https://account.apple.com",
            imap=("imap.mail.me.com", 993),
            smtp=("smtp.mail.me.com", 587),
            caldav_url="https://caldav.icloud.com",
            carddav_url="https://contacts.icloud.com",
            hosts=("imap.mail.me.com", "caldav.icloud.com", "contacts.icloud.com"),
        ),
        Provider(
            "google",
            "Google",
            ("mail", "calendar"),
            password_services=("mail",),
            oauth="google",
            help_url="https://myaccount.google.com/apppasswords",
            imap=("imap.gmail.com", 993),
            smtp=("smtp.gmail.com", 465),
            hosts=("imap.gmail.com",),
        ),
        Provider(
            "microsoft",
            "Outlook / Microsoft 365",
            ("mail", "calendar"),
            oauth="microsoft",
            password=False,
            imap=("outlook.office365.com", 993),
            smtp=("smtp.office365.com", 587),
            hosts=("outlook.office365.com", "imap-mail.outlook.com"),
        ),
        Provider(
            "fastmail",
            "Fastmail",
            ("mail", "calendar", "contacts"),
            help_url="https://app.fastmail.com/settings/security/apps",
            imap=("imap.fastmail.com", 993),
            smtp=("smtp.fastmail.com", 465),
            caldav_url="https://caldav.fastmail.com/dav/",
            carddav_url="https://carddav.fastmail.com/dav/",
            hosts=("imap.fastmail.com", "caldav.fastmail.com", "carddav.fastmail.com"),
        ),
        Provider(
            "hostinger",
            "Hostinger",
            ("mail",),
            imap=("imap.hostinger.com", 993),
            smtp=("smtp.hostinger.com", 465),
            hosts=("imap.hostinger.com",),
        ),
        Provider(
            "ovh",
            "OVHcloud",
            ("mail",),
            imap=("ssl0.ovh.net", 993),
            smtp=("ssl0.ovh.net", 465),
            hosts=("ssl0.ovh.net",),
        ),
        Provider(
            "other",
            "Other",
            ("mail", "calendar", "contacts"),
            fields=("imap", "smtp", "caldav_url", "carddav_url"),
        ),
    )
}


def provider_of_host(host: str) -> str:
    host = host.strip().lower().rstrip(".")
    for provider in PROVIDERS.values():
        if any(host == h or host.endswith("." + h) for h in provider.hosts):
            return provider.id
    return "other"


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _digest(*parts: str) -> str:
    return hashlib.sha256("\x00".join(parts).encode()).hexdigest()[:16]


class AccountError(Exception):
    """A change the hub answers with an error code (hub_accounts.py)."""

    def __init__(self, status: int, code: str, detail: str, field: str | None = None) -> None:
        super().__init__(detail)
        self.status, self.code, self.detail, self.field = status, code, detail, field


# --- Hosts typed in the app -------------------------------------------------------------------


async def check_host(host: str, port: int, ports: tuple[int, ...], field: str) -> None:
    """A host the user typed is called only on an allowed port and when every address it
    resolves to is public; the error never names an address."""
    if port not in ports:
        allowed = ", ".join(str(p) for p in ports)
        raise AccountError(422, "invalid", f"The port is one of {allowed}.", field)
    try:
        addresses = await dev_providers.resolve(host, port)
    except OSError:
        addresses = []
    if not addresses:
        raise AccountError(422, "invalid", f"{host} could not be resolved", field)
    for address in addresses:
        if (why := dev_providers.address_refused(address, False)) is not None:
            raise AccountError(
                422, "invalid", f"{host} resolves to {why}: the server never calls it", field
            )


async def check_typed_hosts(account: dict[str, Any], provider: Provider) -> None:
    """The hosts and addresses of a password account that differ from the provider's
    presets: a password account cannot point the server at its own network."""
    imap = account.get("imap")
    if imap and (imap["host"], imap["port"]) != provider.imap:
        await check_host(imap["host"], imap["port"], IMAP_PORTS, "imap")
    smtp = account.get("smtp")
    if smtp and (smtp["host"], smtp["port"]) != provider.smtp:
        await check_host(smtp["host"], smtp["port"], SMTP_PORTS, "smtp")
    for name in ("caldav_url", "carddav_url"):
        url = account.get(name)
        if url and url != getattr(provider, name):
            parsed = httpx.URL(url)
            await check_host(parsed.host, parsed.port or 443, DAV_PORTS, name)


def typed(account: dict[str, Any], part: str) -> bool:
    """Whether ``part`` (``imap``, ``smtp``, ``caldav_url``, ``carddav_url``) of an account
    is a server the user typed in the app rather than the provider's preset: each
    connection to it is then checked again (typed_hosts.py)."""
    if account.get("source") != "app" or account.get("auth") != "password":
        return False
    given = account.get(part)
    if not given:
        return False
    provider = PROVIDERS.get(str(account.get("provider") or ""))
    preset = getattr(provider, part, None) if provider is not None else None
    if part in ("imap", "smtp"):
        return (given.get("host"), given.get("port")) != preset
    return given != preset


# --- The file ---------------------------------------------------------------------------------


class AccountStore:
    """``accounts.json``: written whole through a temporary file, mode 600. ``path`` None
    keeps the list in memory only (no hub: the accounts of ``.env`` alone)."""

    def __init__(self, path: Path | None) -> None:
        self.path = path
        self._lock = threading.RLock()
        self.data: dict[str, Any] = self._read()

    def _read(self) -> dict[str, Any]:
        empty: dict[str, Any] = {"accounts": [], "env_removed": {}, "env_seen": {}}
        if self.path is None:
            return empty
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return empty
        except (OSError, ValueError) as exc:
            log.warning("Accounts file %s unreadable (%s): starting from .env", self.path, exc)
            return empty
        if not isinstance(data, dict) or not isinstance(data.get("accounts"), list):
            return empty
        return {**empty, **data}

    def save(self) -> None:
        if self.path is None:
            return
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            # The logins of .env stay in .env: read from there again at each start.
            kept = {
                **self.data,
                "accounts": [
                    {k: v for k, v in account.items() if k not in ENV_ONLY}
                    for account in self.accounts
                ],
            }
            handle, temporary = tempfile.mkstemp(dir=self.path.parent, prefix=".accounts-")
            try:
                with os.fdopen(handle, "w", encoding="utf-8") as file:
                    json.dump(kept, file, ensure_ascii=False, indent=1)
                    file.flush()
                    os.fsync(file.fileno())
                os.chmod(temporary, 0o600)
                os.replace(temporary, self.path)
            except BaseException:
                Path(temporary).unlink(missing_ok=True)
                raise

    @property
    def accounts(self) -> list[dict[str, Any]]:
        return self.data["accounts"]

    def get(self, account_id: str) -> dict[str, Any] | None:
        return next((a for a in self.accounts if a.get("id") == account_id), None)


def _new_id() -> str:
    return "acc_" + secrets.token_hex(4)


def _service(on: bool, access: str = "read", **extra: Any) -> dict[str, Any]:
    return {"on": on, "paused": False, "access": access, **extra}


def _unique_label(store: AccountStore, wanted: str, but: str | None = None) -> str:
    taken = {a["label"].casefold() for a in store.accounts if a.get("id") != but}
    label, n = wanted.strip() or "Mail", 2
    while label.casefold() in taken:
        label = f"{wanted} {n}"
        n += 1
    return label


# --- .env into the list ---------------------------------------------------------------------


def migrate_env(store: AccountStore, settings: Settings) -> None:
    """Copies the accounts of ``.env`` into the list: new ones are added, known ones get
    their login again, and a choice ``.env`` changed since the last start applies. One the
    user removed in the app stays out until its login changes in ``.env``."""
    removed: dict[str, str] = store.data.setdefault("env_removed", {})
    seen: dict[str, Any] = store.data.setdefault("env_seen", {})
    present: set[str] = set()

    def owner(key: str) -> dict[str, Any] | None:
        return next((a for a in store.accounts if key in a.get("env_keys", [])), None)

    def merge_into(username: str, provider: str) -> dict[str, Any] | None:
        return next(
            (
                a
                for a in store.accounts
                if a.get("source") == "server"
                and a.get("username", "").casefold() == username.casefold()
                and a.get("provider") == provider
            ),
            None,
        )

    def changed(key: str, snapshot: dict[str, Any]) -> dict[str, Any]:
        """The values of ``snapshot`` that differ from the last start's."""
        before = seen.get(key)
        seen[key] = snapshot
        if not isinstance(before, dict):
            return snapshot
        return {k: v for k, v in snapshot.items() if before.get(k) != v}

    def still_removed(key: str, secret: str) -> bool:
        if key not in removed:
            return False
        if removed[key] == _digest(secret):
            return True
        removed.pop(key)
        return False

    def new_account(provider: str, username: str, label: str) -> dict[str, Any]:
        account: dict[str, Any] = {
            "id": _new_id(),
            "provider": provider,
            "label": _unique_label(store, label),
            "address": username,
            "username": username,
            "auth": "password",
            "source": "server",
            "env_keys": [],
            "paused": False,
            "added_at": _now(),
            "mail": None,
            "calendar": None,
            "contacts": None,
        }
        store.accounts.append(account)
        return account

    for entry in settings.mail_accounts:
        if entry.oauth is not None:
            # Its login is a sign-in of the app's list: used from there (mail_accounts).
            continue
        key = f"mail:{entry.host.lower()}:{entry.username.casefold()}:{entry.name.casefold()}"
        secret = entry.password.get_secret_value() if entry.password else ""
        present.add(key)
        if still_removed(key, secret):
            continue
        account = owner(key)
        choices = changed(key, {"write": entry.write, "realtime": entry.realtime})
        if account is None:
            account = new_account(provider_of_host(entry.host), entry.username, entry.name)
            account["env_keys"].append(key)
            choices = {"write": entry.write, "realtime": entry.realtime}
            account["mail"] = _service(True)
        account["label"] = account.get("label") or entry.name
        account["address"] = entry.address or entry.username
        account["imap"] = {"host": entry.host, "port": entry.port}
        account["env_mail"] = {
            "secret": secret,
            "mailbox": entry.mailbox,
            "drafts": entry.drafts,
            "sent": entry.sent,
            "trash": entry.trash,
            "address": entry.address,
            "send": entry.send,
            "smtp_host": entry.smtp_host,
            "smtp_port": entry.smtp_port,
            "smtp_username": entry.smtp_username,
            "smtp_password": entry.smtp_password,
            "sent_copy": entry.sent_copy,
        }
        mail = account.get("mail") or _service(True)
        if "write" in choices:
            mail["access"] = "write" if entry.write else "read"
        if "realtime" in choices:
            mail["realtime"] = entry.realtime
        mail.setdefault("realtime", entry.realtime)
        account["mail"] = mail

    if settings.caldav_url and settings.caldav_username and settings.caldav_password:
        username = settings.caldav_username
        key = f"caldav:{settings.caldav_url.rstrip('/').lower()}:{username.casefold()}"
        secret = settings.caldav_password.get_secret_value()
        present.add(key)
        if not still_removed(key, secret):
            provider = provider_of_host(httpx.URL(settings.caldav_url).host or "")
            account = owner(key) or merge_into(username, provider)
            snapshot = {
                "write": settings.caldav_write,
                "names": list(settings.caldav_calendars),
                "default": settings.caldav_default_calendar,
            }
            choices = changed(key, snapshot)
            if account is None:
                account = new_account(provider, username, PROVIDERS[provider].name)
            if key not in account["env_keys"]:
                account["env_keys"].append(key)
                choices = snapshot
            calendar = account.get("calendar") or _service(True, calendars=[])
            if "write" in choices:
                calendar["access"] = "write" if settings.caldav_write else "read"
            if "names" in choices or "default" in choices:
                # The calendars are listed again from the server with these choices.
                calendar["calendars"] = []
            calendar["names"] = list(settings.caldav_calendars)
            calendar["default_name"] = settings.caldav_default_calendar
            account["calendar"] = calendar
            account["caldav_url"] = settings.caldav_url
            account["env_caldav_secret"] = secret

    dav_user = settings.carddav_username or settings.caldav_username
    dav_password = settings.carddav_password or settings.caldav_password
    if settings.carddav_url and dav_user and dav_password:
        key = f"carddav:{settings.carddav_url.rstrip('/').lower()}:{dav_user.casefold()}"
        secret = dav_password.get_secret_value()
        present.add(key)
        if not still_removed(key, secret):
            provider = provider_of_host(httpx.URL(settings.carddav_url).host or "")
            account = owner(key) or merge_into(dav_user, provider)
            if account is None:
                account = new_account(provider, dav_user, PROVIDERS[provider].name)
            if key not in account["env_keys"]:
                account["env_keys"].append(key)
                account["contacts"] = _service(True)
            account["contacts"] = account.get("contacts") or _service(True)
            account["carddav_url"] = settings.carddav_url
            account["env_carddav_secret"] = secret

    # An account whose entries left .env goes with them; what the app added stays.
    for account in list(store.accounts):
        if account.get("source") != "server":
            continue
        keys = [k for k in account.get("env_keys", []) if k in present]
        if not keys:
            store.accounts.remove(account)
            continue
        if not any(k.startswith("mail:") for k in keys):
            account["mail"] = None
            account.pop("env_mail", None)
        if not any(k.startswith("caldav:") for k in keys):
            account["calendar"] = None
        if not any(k.startswith("carddav:") for k in keys):
            account["contacts"] = None
        account["env_keys"] = keys
    for key in list(seen):
        if key not in present:
            seen.pop(key)


# --- The agenda across accounts ---------------------------------------------------------------


@dataclass
class _Source:
    """One calendar to read or write: an account's backend and the calendar's id there."""

    account: dict[str, Any]
    backend: Any
    calendar_id: str
    name: str
    write: bool
    default: bool


class LiveCalendar:
    """The agenda of every account with its calendar on, as the list stands at each call:
    ``events`` (the calendars shown and the birthdays), ``events_everywhere`` (every
    calendar of those accounts, for "already in the calendar?"), ``add_event``."""

    def __init__(self, runtime: AccountsRuntime) -> None:
        self._runtime = runtime

    async def _gathered(self, calls: list[Awaitable[list[CalendarEvent]]]) -> list[CalendarEvent]:
        if not calls:
            return []
        results = await asyncio.gather(*calls, return_exceptions=True)
        events: list[CalendarEvent] = []
        errors: list[ToolError] = []
        for result in results:
            if isinstance(result, ToolError):
                log.warning("Calendar source failed: %s", result)
                errors.append(result)
            elif isinstance(result, BaseException):
                raise result
            else:
                events.extend(result)
        if errors and len(errors) == len(results):
            raise errors[0]
        return events

    async def events(self, start: datetime, end: datetime) -> list[CalendarEvent]:
        runtime = self._runtime
        calls: list[Awaitable[list[CalendarEvent]]] = []
        for legacy in runtime.legacy_caldav():
            calls.append(legacy.events(start, end))
        for source in runtime.calendar_sources(shown=True):
            calls.append(source.backend.events(source.calendar_id, source.name, start, end))
        for birthdays in runtime.birthdays():
            calls.append(birthdays.events(start, end))
        return await self._gathered(calls)

    async def events_everywhere(self, start: datetime, end: datetime) -> list[CalendarEvent]:
        runtime = self._runtime
        calls: list[Awaitable[list[CalendarEvent]]] = []
        for legacy in runtime.legacy_caldav():
            calls.append(legacy.events_everywhere(start, end))
        for source in runtime.calendar_sources(shown=False):
            calls.append(source.backend.events(source.calendar_id, source.name, start, end))
        return await self._gathered(calls)

    def _writable(self) -> list[tuple[str, _Source]]:
        sources = [s for s in self._runtime.calendar_sources(shown=False) if s.write]
        names = [s.name for s in sources]
        return [
            (s.name if names.count(s.name) == 1 else f"{s.name} ({s.account['label']})", s)
            for s in sources
        ]

    def writable_names(self) -> list[str]:
        return [name for name, _ in self._writable()]

    def can_write(self) -> bool:
        return bool(self._writable()) or bool(self._runtime.legacy_caldav(writable=True))

    async def add_event(self, ical: bytes, calendar: str | None = None) -> str:
        writable = self._writable()
        if calendar:
            wanted = calendar.strip().casefold()
            found = next((s for name, s in writable if name.casefold() == wanted), None)
            if found is None:
                names = [name for name, _ in writable]
                raise ToolError(f"No calendar named {calendar} takes events. Calendars: {names}")
            return await self._add(found, ical)
        default = next((s for _, s in writable if s.default), None)
        if default is not None:
            return await self._add(default, ical)
        for legacy in self._runtime.legacy_caldav(writable=True):
            return await legacy.add_event(ical)
        if writable:
            return await self._add(writable[0][1], ical)
        raise ToolError("No calendar takes new events: the user allows it in Lineup's Accounts.")

    async def _add(self, source: _Source, ical: bytes) -> str:
        fields = event_fields(ical)
        await source.backend.add(source.calendar_id, **fields)
        return source.name

    async def default_name(self) -> str:
        writable = self._writable()
        default = next((name for name, s in writable if s.default), None)
        if default:
            return default
        for legacy in self._runtime.legacy_caldav(writable=True):
            return await legacy.default_name()
        if writable:
            return writable[0][0]
        raise ToolError("No calendar takes new events.")


# --- Sign-ins in progress ---------------------------------------------------------------------


@dataclass
class Flow:
    id: str
    provider: str
    services: dict[str, Any]
    expires_at: float
    status: str = "waiting"
    authorize_url: str | None = None
    user_code: str | None = None
    verification_uri: str | None = None
    interval: float = 5
    account_id: str | None = None
    error: str | None = None
    ended_at: float | None = None
    # Google, web: the browser comes back with this state; the verifier stays here.
    state: str | None = None
    verifier: str | None = None
    requested: str = ""
    task: asyncio.Task | None = field(default=None, repr=False)


# --- What the server reads ------------------------------------------------------------------------


def _iso(moment: float) -> str:
    return datetime.fromtimestamp(moment, UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


class AccountsRuntime:
    """The list as the server uses it. ``check`` verifies a password login before it is
    kept (``check_login``; replaced in tests)."""

    def __init__(
        self,
        settings: Settings,
        http: httpx.AsyncClient,
        store: AccountStore,
        *,
        check: Callable[[dict[str, Any], str, set[str]], Awaitable[None]] | None = None,
        sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.settings = settings
        self.http = http
        self.store = store
        self.check = check or check_login
        self.sleep = sleep
        self.clock = clock
        self.calendar = LiveCalendar(self)
        self.listeners: list[Callable[[], None]] = []
        self.flows: dict[str, Flow] = {}
        # Sending a draft on the user's tap (mail_send.py), set by main.build_registry when
        # MAIL_SEND is on: each mailbox's send switch is the outbox's, shown here too.
        self.outbox: MailOutbox | None = None
        self._tokens: dict[str, TokenManager] = {}
        self._backends: dict[str, Any] = {}
        self._birthdays: dict[str, CardDavBirthdays] = {}
        self._legacy: dict[str, CalDavCalendar] = {}

    # --- Reading ---------------------------------------------------------------------------

    @property
    def accounts(self) -> list[dict[str, Any]]:
        return self.store.accounts

    @property
    def send_available(self) -> bool:
        """Whether this server sends mail now (MAIL_SEND, and not turned off in the app)."""
        return self.outbox is not None and self.outbox.enabled

    def _send_mailbox(self, account: dict[str, Any]) -> ImapMailbox | None:
        """The outbox's mailbox of this account (the one its held sends are tied to), else
        one built from the account, for its switch and why it can't send."""
        if self.outbox is not None and (live := self.outbox.mailbox(account["label"])):
            return live
        built = self.mail_account(account)
        return ImapMailbox(built) if built is not None else None

    @staticmethod
    def running(account: dict[str, Any], service: str) -> bool:
        """Whether a service of an account is used now: both on, neither paused, and its
        sign-in still accepted."""
        part = account.get(service)
        return bool(
            part
            and part.get("on")
            and not part.get("paused")
            and not account.get("paused")
            and account.get("problem") != "needs_sign_in"
        )

    def _client(self, account: dict[str, Any]) -> OAuthClient | None:
        s = self.settings
        if account["provider"] == "microsoft" and s.microsoft_client_id:
            return microsoft_client(s.microsoft_client_id, s.microsoft_tenant)
        if account["provider"] == "google":
            if account.get("client") == "web" and s.google_web_client_id:
                secret = s.google_web_client_secret
                return google_client(
                    s.google_web_client_id, secret.get_secret_value() if secret else None
                )
            if account.get("client") != "web" and s.google_ios_client_id:
                return google_client(s.google_ios_client_id)
        return None

    def tokens(self, account: dict[str, Any]) -> TokenManager:
        found = self._tokens.get(account["id"])
        if found is not None and found.refresh_token == account.get("secret"):
            return found
        client = self._client(account)
        if client is None:
            raise ToolError(
                f"{account['label']}: this server has no {account['provider']} sign-in set up."
            )
        purposes: dict[str, str | None] = {}
        if account["provider"] == "microsoft":
            graph = (
                "Calendars.ReadWrite"
                if self._granted(account, "calendar_write")
                else "Calendars.Read"
            )
            # A renewal asks only what was granted: more would be refused as a lapsed sign-in.
            outlook = MICROSOFT_SCOPES["mail"]
            if self._granted(account, "mail_send"):
                outlook += f" {MICROSOFT_SCOPES['mail_send']}"
            purposes = {
                "calendar": f"https://graph.microsoft.com/{graph} offline_access",
                "mail": f"{outlook} offline_access",
            }
        account_id = account["id"]

        def rotated(refresh_token: str) -> None:
            if (kept := self.store.get(account_id)) is not None:
                kept["secret"] = refresh_token
                self.store.save()

        def expired() -> None:
            if (kept := self.store.get(account_id)) is not None:
                kept["problem"] = "needs_sign_in"
                kept["error"] = "The provider refused the sign-in: sign in again."
                self.store.save()
                log.warning("Account %s: the sign-in was refused, it needs a new one", account_id)
                self.changed()

        manager = TokenManager(
            client, account["secret"], purposes, rotated, expired, clock=self.clock
        )
        self._tokens[account_id] = manager
        return manager

    def _granted(self, account: dict[str, Any], what: str) -> bool:
        if account.get("auth") != "oauth":
            return True
        scope = set(str(account.get("scope") or "").split())
        table = GOOGLE_SCOPES if account["provider"] == "google" else MICROSOFT_SCOPES
        if what == "mail_send":
            # Google's mail scope covers SMTP; Microsoft's SMTP.Send is asked apart.
            return set(table.get("mail_send", table["mail"]).split()) <= scope
        if what == "calendar_read":
            if table is GOOGLE_SCOPES:
                return (
                    GOOGLE_LEGACY_CALENDAR_READ in scope
                    or set(table["calendar_read"].split()) <= scope
                )
            return bool(
                scope & set(table["calendar_read"].split())
                or set(table["calendar_write"].split()) <= scope
            )
        return set(table[what].split()) <= scope

    def mail_account(self, account: dict[str, Any]) -> MailAccount | None:
        """The mailbox of an account as the mail tools take it, running or not; None
        without IMAP or a usable sign-in."""
        mail = account.get("mail")
        if not mail or not account.get("imap") or "mail" not in self.offered(account):
            return None
        env = account.get("env_mail") or {}
        write = mail.get("access") == "write"
        smtp = account.get("smtp") or {}
        common: dict[str, Any] = {
            "name": account["label"],
            "host": account["imap"]["host"],
            "port": int(account["imap"].get("port") or 993),
            "username": account.get("username") or account["address"],
            "write": write,
            "realtime": bool(mail.get("realtime", True)),
            "address": env.get("address") or account.get("address"),
            "mailbox": env.get("mailbox") or "INBOX",
            "drafts": env.get("drafts"),
            "sent": env.get("sent"),
            "trash": env.get("trash"),
            # Sending (mail_send.py): the switch itself is the outbox's, set from the app.
            "send": bool(env.get("send")) and write,
            "smtp_host": env.get("smtp_host") or smtp.get("host"),
            "smtp_port": int(env.get("smtp_port") or smtp.get("port") or 587),
            "smtp_username": env.get("smtp_username"),
            "smtp_password": env.get("smtp_password"),
            "sent_copy": env.get("sent_copy"),
            "guarded": typed(account, "imap") or typed(account, "smtp"),
        }
        if account.get("auth") == "oauth":
            manager = self._safe_tokens(account)
            if manager is None:
                return None
            return MailAccount(**common, oauth=account["provider"]).use_token(
                lambda m=manager: m.access_token_sync("mail"),
                sends=self._granted(account, "mail_send"),
            )
        secret = env.get("secret") if account.get("source") == "server" else None
        return MailAccount(**common, password=secret or account.get("secret"))

    def mail_accounts(self) -> list[MailAccount]:
        """Every mailbox in use, as the mail tools and the mail watch take them."""
        found: list[MailAccount] = []
        for account in self.accounts:
            if not self.running(account, "mail"):
                continue
            if (built := self.mail_account(account)) is not None:
                found.append(built)
        # .env mailboxes with "oauth": the app's sign-in for that address.
        for entry in self.settings.mail_accounts:
            if entry.oauth is None:
                continue
            if entry.oauth == "google" and not self.settings.google_mail_oauth:
                log.warning(
                    "Mail account %s: Gmail over the Google sign-in needs GOOGLE_MAIL_OAUTH; "
                    "use an app password",
                    entry.name,
                )
                continue
            signed = next(
                (
                    a
                    for a in self.accounts
                    if a.get("provider") == entry.oauth
                    and a.get("auth") == "oauth"
                    and a.get("address", "").casefold() == entry.username.casefold()
                    and not a.get("paused")
                ),
                None,
            )
            manager = self._safe_tokens(signed) if signed else None
            if manager is None:
                log.warning(
                    "Mail account %s: no %s sign-in for it in Accounts", entry.name, entry.oauth
                )
                continue
            found.append(
                entry.model_copy().use_token(
                    lambda m=manager: m.access_token_sync("mail"),
                    sends=self._granted(signed, "mail_send"),
                )
            )
        return found

    def _safe_tokens(self, account: dict[str, Any]) -> TokenManager | None:
        try:
            return self.tokens(account)
        except ToolError as exc:
            log.warning("%s", exc)
            return None

    def _backend(self, account: dict[str, Any]) -> Any | None:
        key = (
            f"{account['id']}:{_digest(str(account.get('secret')), str(account.get('caldav_url')))}"
        )
        if (found := self._backends.get(key)) is not None:
            return found
        backend: Any = None
        if account.get("auth") == "oauth":
            manager = self._safe_tokens(account)
            if manager is None:
                return None

            async def token() -> str:
                try:
                    return await manager.access_token(self.http, "calendar")
                except SignInError as exc:
                    raise ToolError(
                        f"{account['label']}: sign in again in Lineup's Accounts."
                    ) from exc
                except Unreachable as exc:
                    raise ToolError(f"{account['label']}: the provider did not answer.") from exc

            if account["provider"] == "google":
                backend = GoogleCalendar(self.http, token)
            elif account["provider"] == "microsoft":
                backend = GraphCalendar(self.http, token, self.settings.timezone)
        elif account.get("caldav_url"):
            backend = CalDavAccount(
                account["caldav_url"],
                account.get("username") or account["address"],
                self._secret(account, "caldav"),
                guarded=typed(account, "caldav_url"),
            )
        if backend is not None:
            self._backends[key] = backend
        return backend

    def _secret(self, account: dict[str, Any], kind: str) -> str:
        if account.get("source") == "server":
            env = account.get(f"env_{kind}_secret")
            if env:
                return str(env)
        return str(account.get("secret") or "")

    def legacy_caldav(self, *, writable: bool = False) -> list[CalDavCalendar]:
        """A CalDAV account of ``.env`` whose calendars were never listed: read as before
        this list existed (CALDAV_CALENDARS, CALDAV_DEFAULT_CALENDAR)."""
        found = []
        for account in self.accounts:
            calendar = account.get("calendar") or {}
            if (
                not self.running(account, "calendar")
                or account.get("auth") == "oauth"
                or not account.get("caldav_url")
                or calendar.get("calendars")
            ):
                continue
            if writable and calendar.get("access") != "write":
                continue
            secret = self._secret(account, "caldav")
            names, default = str(calendar.get("names")), str(calendar.get("default_name"))
            key = f"{account['id']}:{_digest(secret, names, default)}"
            if key not in self._legacy:
                self._legacy[key] = CalDavCalendar(
                    account["caldav_url"],
                    account.get("username") or account["address"],
                    self._secret(account, "caldav"),
                    list(calendar.get("names") or []),
                    calendar.get("default_name"),
                    guarded=typed(account, "caldav_url"),
                )
            found.append(self._legacy[key])
        return found

    def calendar_sources(self, *, shown: bool) -> list[_Source]:
        found = []
        for account in self.accounts:
            if not self.running(account, "calendar"):
                continue
            calendar = account["calendar"]
            listed = calendar.get("calendars") or []
            if not listed:
                continue
            backend = self._backend(account)
            if backend is None:
                continue
            writes = calendar.get("access") == "write" and self._granted(account, "calendar_write")
            for item in listed:
                if shown and not item.get("show"):
                    continue
                found.append(
                    _Source(
                        account,
                        backend,
                        str(item["id"]),
                        str(item.get("name") or item["id"]),
                        writes and bool(item.get("write")) and bool(item.get("can_write")),
                        bool(item.get("default")),
                    )
                )
        return found

    def birthdays(self) -> list[CardDavBirthdays]:
        found = []
        for account in self.accounts:
            if not self.running(account, "contacts") or not account.get("carddav_url"):
                continue
            secret = self._secret(account, "carddav")
            key = f"{account['id']}:{_digest(secret, account['carddav_url'])}"
            if key not in self._birthdays:
                guarded = typed(account, "carddav_url")
                self._birthdays[key] = CardDavBirthdays(
                    shared_guarded_http() if guarded else self.http,
                    account["carddav_url"],
                    account.get("username") or account["address"],
                    secret,
                    self.settings.timezone,
                    guarded=guarded,
                )
            found.append(self._birthdays[key])
        return found

    def has_calendar(self) -> bool:
        return bool(self.legacy_caldav() or self.calendar_sources(shown=True) or self.birthdays())

    def effective(self, settings: Settings) -> Settings:
        """``settings`` with the mailboxes of this list: what the features that need a
        mailbox (follow-ups, the mail watch, folder suggestions) are set up from."""
        return settings.model_copy(update={"mail_accounts": self.mail_accounts()})

    def changed(self) -> None:
        """The list changed: saved, and every listener rebuilds what depends on it."""
        self.store.save()
        for listener in list(self.listeners):
            try:
                listener()
            except Exception:
                log.exception("Accounts: a listener failed after a change")

    # --- The app's view ---------------------------------------------------------------------

    def oauth_services(self, provider: Provider) -> tuple[str, ...]:
        """What a provider's sign-in gives. Gmail over OAuth needs Google's restricted mail
        scope, and a shared client its yearly security assessment: Gmail stays on an app
        password unless the server's own client opts in (GOOGLE_MAIL_OAUTH)."""
        if provider.oauth == "google" and not self.settings.google_mail_oauth:
            return tuple(s for s in provider.services if s != "mail")
        return provider.services

    def offered(self, account: dict[str, Any]) -> set[str]:
        provider = PROVIDERS.get(account["provider"], PROVIDERS["other"])
        if account.get("source") == "server":
            return {s for s in SERVICES if account.get(s) is not None}
        services = set(provider.services)
        if account.get("auth") == "password" and provider.password_services is not None:
            services &= set(provider.password_services)
        if account.get("auth") == "oauth":
            services &= set(self.oauth_services(provider))
        if not account.get("imap"):
            services.discard("mail")
        if account.get("auth") == "password" and not account.get("caldav_url"):
            services.discard("calendar")
        if not account.get("carddav_url"):
            services.discard("contacts")
        return services

    def providers_json(self) -> list[dict[str, Any]]:
        s = self.settings
        found = []
        for provider in PROVIDERS.values():
            auth = []
            oauth: dict[str, Any] | None = None
            if provider.oauth == "google" and (s.google_ios_client_id or s.google_web_client_id):
                auth.append("oauth")
                app = None
                if s.google_ios_client_id:
                    prefix = s.google_ios_client_id.removesuffix(".apps.googleusercontent.com")
                    app = {
                        "client_id": s.google_ios_client_id,
                        "authorize_url": GOOGLE_AUTHORIZE_URL,
                        "redirect_uri": f"com.googleusercontent.apps.{prefix}:/oauth2redirect",
                        "scopes": {
                            k: v
                            for k, v in GOOGLE_SCOPES.items()
                            if k != "mail" or s.google_mail_oauth
                        },
                    }
                oauth = {
                    "kind": "pkce",
                    "app": app,
                    "web": bool(s.google_web_client_id and s.public_url),
                }
            if provider.oauth == "microsoft" and s.microsoft_client_id:
                auth.append("oauth")
                oauth = {"kind": "device_code", "app": None, "web": True}
            if provider.password:
                auth.append("password")
            if not auth:
                continue
            found.append(
                {
                    "id": provider.id,
                    "name": provider.name,
                    "auth": auth,
                    "services": list(provider.services),
                    "password_services": list(provider.password_services or provider.services),
                    "oauth_services": list(self.oauth_services(provider)) if oauth else [],
                    "help_url": provider.help_url,
                    "fields": list(provider.fields),
                    "imap": {"host": provider.imap[0], "port": provider.imap[1]}
                    if provider.imap
                    else None,
                    "smtp": {"host": provider.smtp[0], "port": provider.smtp[1]}
                    if provider.smtp
                    else None,
                    "oauth": oauth,
                }
            )
        return found

    def account_json(self, account: dict[str, Any]) -> dict[str, Any]:
        """What the app is shown of an account: never a secret."""
        offered = self.offered(account)
        problem = account.get("problem")
        status = "paused" if account.get("paused") else (problem or "ok")
        services: dict[str, Any] = {}
        for name in SERVICES:
            part = account.get(name)
            if name not in offered:
                services[name] = None
                continue
            part = part or _service(False)
            shown: dict[str, Any] = {"on": bool(part.get("on")), "paused": bool(part.get("paused"))}
            if name == "mail":
                shown.update(
                    access=part.get("access", "read"),
                    realtime=bool(part.get("realtime", True)),
                    send=False,
                    send_available=self.send_available,
                    send_why=None,
                )
                if self.outbox is not None and self.send_available:
                    mailbox = self._send_mailbox(account)
                    if mailbox is not None:
                        shown["send"] = self.outbox.is_on(mailbox)
                        shown["send_why"] = self.outbox.why_not(mailbox)
            if name == "calendar":
                shown["access"] = part.get("access", "read")
                shown["calendars"] = [
                    {
                        "id": str(c["id"]),
                        "name": str(c.get("name") or c["id"]),
                        "color": c.get("color"),
                        "show": bool(c.get("show")),
                        "write": bool(c.get("write")),
                        "can_write": bool(c.get("can_write")),
                        "default": bool(c.get("default")),
                    }
                    for c in part.get("calendars") or []
                ]
            services[name] = shown
        return {
            "id": account["id"],
            "provider": account["provider"],
            "label": account["label"],
            "address": account.get("address") or "",
            "auth": account.get("auth", "password"),
            "source": account.get("source", "app"),
            "paused": bool(account.get("paused")),
            "status": status,
            "error": account.get("error") if problem else None,
            "added_at": account.get("added_at"),
            "services": services,
        }

    # --- Changes from the app -------------------------------------------------------------

    def _find_same(self, provider: str, username: str, auth: str) -> dict[str, Any] | None:
        """The account of this login, by the same way: a Gmail mailbox on an app password and
        the Google sign-in of its calendar are two accounts of the list."""
        return next(
            (
                a
                for a in self.accounts
                if a["provider"] == provider
                and a.get("auth", "password") == auth
                and (a.get("username") or a.get("address", "")).casefold() == username.casefold()
            ),
            None,
        )

    def _apply_choices(self, account: dict[str, Any], choices: dict[str, Any]) -> None:
        offered = self.offered(account)
        for name in SERVICES:
            wanted = choices.get(name) if isinstance(choices.get(name), dict) else None
            if name not in offered:
                account[name] = None
                continue
            on = bool(wanted and wanted.get("on"))
            access = "write" if wanted and wanted.get("access") == "write" else "read"
            part = account.get(name) or _service(on, access)
            part.update(on=on, access=access)
            if name == "mail":
                part.setdefault("realtime", True)
            if name == "calendar":
                part.setdefault("calendars", [])
            account[name] = part

    async def add_password(self, body: dict[str, Any], by: str) -> dict[str, Any]:
        provider = PROVIDERS.get(str(body.get("provider") or ""))
        if provider is None:
            raise AccountError(422, "invalid", "Unknown provider.", "provider")
        if not provider.password:
            raise AccountError(409, "not_available", f"{provider.name} takes no password here.")
        address = str(body.get("address") or "").strip()
        password = str(body.get("password") or "")
        if not address or "@" not in address and not body.get("username"):
            raise AccountError(422, "invalid", "An address is needed.", "address")
        if not password:
            raise AccountError(422, "invalid", "A password is needed.", "password")
        username = str(body.get("username") or "").strip() or address
        if self._find_same(provider.id, username, "password") is not None:
            raise AccountError(409, "exists", "This account is already in the list.")
        if len(self.accounts) >= MAX_ACCOUNTS:
            raise AccountError(409, "too_many", f"{MAX_ACCOUNTS} accounts at most.")

        def host(part: str, preset: tuple[str, int] | None, port: int) -> dict[str, Any] | None:
            given = body.get(part) if isinstance(body.get(part), dict) else None
            if given and str(given.get("host") or "").strip():
                chosen = int(given.get("port") or (preset[1] if preset else port))
                return {"host": str(given["host"]).strip(), "port": chosen}
            return {"host": preset[0], "port": preset[1]} if preset else None

        def url(name: str, preset: str | None) -> str | None:
            given = str(body.get(name) or "").strip()
            if given and not given.startswith("https://"):
                raise AccountError(422, "invalid", "Addresses start with https://.", name)
            return given or preset

        account: dict[str, Any] = {
            "id": _new_id(),
            "provider": provider.id,
            "label": _unique_label(self.store, str(body.get("label") or "") or provider.name),
            "address": address,
            "username": username,
            "auth": "password",
            "secret": password,
            "source": "app",
            "paused": False,
            "added_at": _now(),
            "added_by": by,
            "imap": host("imap", provider.imap, 993),
            "smtp": host("smtp", provider.smtp, 587),
            "caldav_url": url("caldav_url", provider.caldav_url),
            "carddav_url": url("carddav_url", provider.carddav_url),
            "mail": None,
            "calendar": None,
            "contacts": None,
        }
        if account["smtp"] and account["smtp"]["port"] not in SMTP_PORTS:
            raise AccountError(422, "invalid", "The SMTP port is 587, 465, 25 or 2525.", "smtp")
        choices = body.get("services") if isinstance(body.get("services"), dict) else {}
        self._apply_choices(account, choices)
        wanted = {s for s in SERVICES if (account.get(s) or {}).get("on")}
        if not wanted:
            raise AccountError(422, "invalid", "Tick at least one service.", "services")
        await check_typed_hosts(account, provider)
        await self.check(account, password, wanted)
        if "calendar" in wanted:
            await self._list_calendars(account)
        self.store.accounts.append(account)
        self.changed()
        log.info("Account %s (%s) added by %s", account["id"], provider.id, by)
        return account

    async def add_oauth(
        self,
        provider: str,
        tokens: Tokens,
        client: str,
        choices: dict[str, Any],
        by: str,
        requested: str,
    ) -> dict[str, Any]:
        claims = tokens.claims
        address = str(
            claims.get("email") or claims.get("preferred_username") or claims.get("upn") or ""
        ).strip()
        if not address:
            raise AccountError(422, "sign_in_failed", "The sign-in did not say which account.")
        scope = tokens.scope if provider == "google" else requested
        account = self._find_same(provider, address, "oauth")
        fresh = account is None
        if account is None:
            if len(self.accounts) >= MAX_ACCOUNTS:
                raise AccountError(409, "too_many", f"{MAX_ACCOUNTS} accounts at most.")
            preset = PROVIDERS[provider]
            account = {
                "id": _new_id(),
                "provider": provider,
                "label": _unique_label(self.store, preset.name),
                "address": address,
                "username": address,
                "source": "app",
                "paused": False,
                "added_at": _now(),
                "added_by": by,
                "imap": {"host": preset.imap[0], "port": preset.imap[1]} if preset.imap else None,
                "smtp": {"host": preset.smtp[0], "port": preset.smtp[1]} if preset.smtp else None,
                "mail": None,
                "calendar": None,
                "contacts": None,
            }
        # A new sign-in replaces the last one (a lapsed one, or one with fewer permissions).
        account.update(
            auth="oauth", secret=tokens.refresh_token, scope=scope, client=client, problem=None
        )
        account.pop("error", None)
        self._tokens.pop(account["id"], None)
        if fresh or choices:
            self._apply_choices(account, choices)
        manager = self.tokens(account)
        if tokens.access_token and provider == "google":
            manager.seed("calendar", tokens)
            manager.seed("mail", tokens)
        if tokens.access_token and provider == "microsoft":
            # The token answered is for the first resource asked: Graph when the calendar is.
            manager.seed("calendar" if "https://graph." in requested else "mail", tokens)
        if self.running(account, "calendar"):
            try:
                await self._list_calendars(account)
            except AccountError:
                log.warning("Account %s: its calendars could not be listed yet", account["id"])
        if fresh:
            self.store.accounts.append(account)
        self.changed()
        log.info("Account %s (%s) signed in by %s", account["id"], provider, by)
        return account

    async def _list_calendars(self, account: dict[str, Any]) -> None:
        backend = self._backend(account)
        if backend is None:
            raise AccountError(409, "not_available", "This account has no calendar here.")
        try:
            listed = await backend.calendars()
        except ToolError as exc:
            raise AccountError(502, "upstream", str(exc)) from exc
        calendar = account.get("calendar") or _service(False)
        before = {str(c["id"]): c for c in calendar.get("calendars") or []}
        names = {n.casefold() for n in calendar.get("names") or []}
        default_name = str(calendar.get("default_name") or "").casefold()
        writes = calendar.get("access") == "write" and self._granted(account, "calendar_write")
        any_default = any(
            c.get("default")
            for a in self.accounts
            if a is not account
            for c in ((a.get("calendar") or {}).get("calendars") or [])
        )
        merged = []
        for item in listed:
            known = before.get(item["id"])
            if known is not None:
                merged.append({**known, **item, "can_write": item["can_write"]})
                continue
            if account.get("auth") == "oauth":
                # The user's own calendars; the ones they only follow wait for a tick.
                show = item["primary"] or item["can_write"] and item["name"] != "Birthdays"
            else:
                show = not names or item["name"].casefold() in names
            default = bool(
                writes
                and item["can_write"]
                and not any_default
                and (item["name"].casefold() == default_name if default_name else item["primary"])
            )
            merged.append(
                {
                    **item,
                    "show": bool(show),
                    "write": bool(writes and item["can_write"] and (item["primary"] or default)),
                    "default": default,
                }
            )
        if writes and not any_default and not any(c["default"] for c in merged):
            first = next((c for c in merged if c["can_write"] and c["show"]), None)
            if first is not None:
                first.update(default=True, write=True)
        for item in merged:
            item.pop("primary", None)
        calendar["calendars"] = merged
        account["calendar"] = calendar

    async def refresh_calendars(self, account_id: str) -> dict[str, Any]:
        account = self._get(account_id)
        if "calendar" not in self.offered(account):
            raise AccountError(409, "not_available", "This account has no calendar.")
        await self._list_calendars(account)
        self.changed()
        return account

    def _get(self, account_id: str) -> dict[str, Any]:
        account = self.store.get(account_id)
        if account is None:
            raise AccountError(404, "not_found", "No such account.")
        return account

    async def update(self, account_id: str, body: dict[str, Any]) -> dict[str, Any]:
        account = self._get(account_id)
        if "label" in body:
            label = " ".join(str(body["label"] or "").split())[:40]
            if not label:
                raise AccountError(422, "invalid", "A name is needed.", "label")
            account["label"] = _unique_label(self.store, label, but=account_id)
        if "paused" in body:
            if not isinstance(body["paused"], bool):
                raise AccountError(422, "invalid", "paused must be true or false.", "paused")
            account["paused"] = body["paused"]
        services = body.get("services") or {}
        if not isinstance(services, dict):
            raise AccountError(422, "invalid", "services must be an object.", "services")
        offered = self.offered(account)
        list_again = False
        send_to: bool | None = None
        for name, change in services.items():
            if name not in SERVICES or not isinstance(change, dict):
                raise AccountError(422, "invalid", f"Unknown service {name}.", "services")
            if name not in offered:
                raise AccountError(409, "not_available", f"This account offers no {name}.")
            part = account.get(name) or _service(False)
            for flag in ("on", "paused", "realtime"):
                if flag in change:
                    if not isinstance(change[flag], bool):
                        raise AccountError(422, "invalid", f"{flag} must be true or false.", flag)
                    part[flag] = change[flag]
            if (
                change.get("on")
                and not self._granted(account, "mail" if name == "mail" else "calendar_read")
                and name != "contacts"
            ):
                raise AccountError(409, "reauthorize", f"Sign in again and allow {name}.")
            if "access" in change:
                if change["access"] not in ("read", "write"):
                    raise AccountError(422, "invalid", "access is read or write.", "access")
                if (
                    name == "calendar"
                    and change["access"] == "write"
                    and not self._granted(account, "calendar_write")
                ):
                    raise AccountError(409, "reauthorize", "Sign in again and allow writing.")
                part["access"] = change["access"]
            if "send" in change:
                if not isinstance(change["send"], bool) or name != "mail":
                    raise AccountError(422, "invalid", "send must be true or false.", "send")
                if change["send"] and not self.send_available:
                    raise AccountError(409, "not_available", "This server does not send mail.")
                send_to = change["send"]
            if name == "calendar":
                if "calendars" in change:
                    self._choose_calendars(account, part, change["calendars"])
                if part.get("on") and not part.get("calendars") and account.get("auth") == "oauth":
                    list_again = True
                if part.get("access") != "write":
                    for item in part.get("calendars") or []:
                        item.update(write=False, default=False)
            account[name] = part
        if send_to and self.outbox is not None:
            built = self.mail_account(account)
            why = self.outbox.why_not(ImapMailbox(built)) if built else "No mailbox to send from."
            if why is not None:
                raise AccountError(409, "cannot_send", why, "send")
        if list_again:
            try:
                await self._list_calendars(account)
            except AccountError:
                log.warning("Account %s: its calendars could not be listed", account_id)
        self.changed()
        if send_to is not None and self.outbox is not None:
            # After the change, so a mailbox just made writable is the outbox's own.
            if (mailbox := self._send_mailbox(account)) is not None:
                try:
                    self.outbox.switch(mailbox, send_to)
                except ValueError as exc:
                    raise AccountError(409, "cannot_send", str(exc), "send") from exc
        return account

    def _choose_calendars(
        self, account: dict[str, Any], part: dict[str, Any], changes: Any
    ) -> None:
        if not isinstance(changes, list):
            raise AccountError(422, "invalid", "calendars must be a list.", "calendars")
        by_id = {str(c["id"]): c for c in part.get("calendars") or []}
        for change in changes:
            if not isinstance(change, dict) or str(change.get("id")) not in by_id:
                raise AccountError(404, "not_found", "No such calendar in this account.")
            item = by_id[str(change["id"])]
            if "show" in change:
                item["show"] = bool(change["show"])
            if "write" in change:
                if change["write"] and (part.get("access") != "write" or not item.get("can_write")):
                    raise AccountError(
                        409, "not_available", "This calendar takes no new events here."
                    )
                item["write"] = bool(change["write"])
                if not item["write"]:
                    item["default"] = False
            if change.get("default") is True:
                if part.get("access") != "write" or not item.get("can_write"):
                    raise AccountError(
                        409, "not_available", "This calendar takes no new events here."
                    )
                for other in self.accounts:
                    for c in (other.get("calendar") or {}).get("calendars") or []:
                        c["default"] = False
                item.update(default=True, write=True)
            elif change.get("default") is False:
                item["default"] = False

    async def remove(self, account_id: str) -> None:
        account = self.store.get(account_id)
        if account is None:
            return
        self.store.accounts.remove(account)
        if account.get("source") == "server":
            removed = self.store.data.setdefault("env_removed", {})
            for key in account.get("env_keys", []):
                kind = key.split(":", 1)[0]
                if kind == "mail":
                    secret = (account.get("env_mail") or {}).get("secret") or ""
                else:
                    secret = account.get(f"env_{kind}_secret") or ""
                removed[key] = _digest(str(secret))
        self._tokens.pop(account_id, None)
        self.changed()
        if account.get("auth") == "oauth" and account["provider"] == "google":
            await revoke_google(self.http, str(account.get("secret") or ""))
        log.info("Account %s removed", account_id)

    # --- Sign-ins ---------------------------------------------------------------------------

    def _choices(
        self, body: dict[str, Any], provider: str
    ) -> tuple[dict[str, Any], dict[str, str]]:
        choices = body.get("services") if isinstance(body.get("services"), dict) else {}
        signed = self.oauth_services(PROVIDERS[provider])
        wanted: dict[str, str] = {}
        for name in ("mail", "calendar"):
            part = choices.get(name)
            if isinstance(part, dict) and part.get("on"):
                if name not in signed:
                    raise AccountError(
                        409,
                        "not_available",
                        "Mail from this provider takes an app password here.",
                        "services",
                    )
                wanted[name] = "write" if part.get("access") == "write" else "read"
        if not wanted:
            raise AccountError(422, "invalid", "Tick mail or the calendar.", "services")
        return choices, wanted

    async def google_app(self, body: dict[str, Any], by: str) -> dict[str, Any]:
        s = self.settings
        if not s.google_ios_client_id:
            raise AccountError(409, "not_available", "No Google sign-in on this server.")
        choices, _ = self._choices(body, "google")
        code = str(body.get("code") or "")
        verifier = str(body.get("code_verifier") or "")
        redirect = str(body.get("redirect_uri") or "")
        expected = next(
            p["oauth"]["app"]["redirect_uri"]
            for p in self.providers_json()
            if p["id"] == "google" and p["oauth"] and p["oauth"]["app"]
        )
        if not code or not verifier or redirect != expected:
            raise AccountError(
                422, "invalid", "code, code_verifier and redirect_uri are needed.", "code"
            )
        client = google_client(s.google_ios_client_id)
        try:
            tokens = await client.exchange(self.http, code, verifier, redirect)
        except SignInError as exc:
            raise AccountError(422, "sign_in_failed", str(exc), "code") from exc
        except Unreachable as exc:
            raise AccountError(502, "upstream", "Google did not answer.") from exc
        return await self.add_oauth("google", tokens, "ios", choices, by, tokens.scope)

    def _flow(self, provider: str, choices: dict[str, Any], seconds: float) -> Flow:
        self._sweep()
        flow = Flow(
            id="f_" + secrets.token_hex(6),
            provider=provider,
            services=choices,
            expires_at=self.clock() + seconds,
        )
        self.flows[flow.id] = flow
        return flow

    def _sweep(self) -> None:
        now = self.clock()
        for flow_id, flow in list(self.flows.items()):
            if flow.status == "waiting" and now >= flow.expires_at:
                self._end(flow, "expired")
            if flow.ended_at is not None and now - flow.ended_at > FLOW_KEPT_SECONDS:
                self.flows.pop(flow_id, None)

    def _end(self, flow: Flow, status: str, error: str | None = None) -> None:
        if flow.status != "waiting":
            return
        flow.status, flow.error, flow.ended_at = status, error, self.clock()
        flow.verifier = flow.state = None

    def google_web(self, body: dict[str, Any]) -> Flow:
        s = self.settings
        if not (s.google_web_client_id and s.public_url):
            raise AccountError(409, "not_available", "No Google sign-in for the web app here.")
        choices, wanted = self._choices(body, "google")
        flow = self._flow("google", choices, FLOW_SECONDS)
        flow.verifier, challenge = pkce_pair()
        flow.state = secrets.token_urlsafe(24)
        flow.requested = scopes_for(GOOGLE_SCOPES, wanted)
        query = {
            "client_id": s.google_web_client_id,
            "redirect_uri": self.google_redirect(),
            "response_type": "code",
            "scope": flow.requested,
            "access_type": "offline",
            "prompt": "consent",
            "include_granted_scopes": "true",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": flow.state,
        }
        flow.authorize_url = f"{GOOGLE_AUTHORIZE_URL}?{urlencode(query)}"
        return flow

    def google_redirect(self) -> str:
        return (self.settings.public_url or "").rstrip("/") + GOOGLE_CALLBACK_PATH

    async def google_callback(
        self, state: str, code: str, error: str, by: str = "web"
    ) -> Flow | None:
        """Where Google sends the browser back: only a waiting flow's state lets a code in."""
        self._sweep()
        flow = next(
            (f for f in self.flows.values() if f.state and secrets.compare_digest(f.state, state)),
            None,
        )
        if flow is None or flow.status != "waiting":
            return None
        verifier = flow.verifier or ""
        flow.state = None
        if error or not code:
            self._end(flow, "declined", "The sign-in was cancelled.")
            return flow
        s = self.settings
        secret = s.google_web_client_secret
        client = google_client(
            s.google_web_client_id or "", secret.get_secret_value() if secret else None
        )
        try:
            tokens = await client.exchange(self.http, code, verifier, self.google_redirect())
            account = await self.add_oauth("google", tokens, "web", flow.services, by, tokens.scope)
        except (SignInError, AccountError) as exc:
            self._end(flow, "failed", str(exc))
            return flow
        except Unreachable:
            self._end(flow, "failed", "Google did not answer.")
            return flow
        flow.account_id = account["id"]
        self._end(flow, "done")
        return flow

    async def microsoft(self, body: dict[str, Any], by: str) -> Flow:
        s = self.settings
        if not s.microsoft_client_id:
            raise AccountError(409, "not_available", "No Microsoft sign-in on this server.")
        choices, wanted = self._choices(body, "microsoft")
        requested = scopes_for(MICROSOFT_SCOPES, wanted)
        # The first resource's scopes come first: the token answered is for it.
        if "calendar" in wanted and "mail" in wanted:
            parts = requested.split()
            graph = [p for p in parts if p.startswith("https://graph.")]
            requested = " ".join([*graph, *(p for p in parts if p not in graph)])
        client = microsoft_client(s.microsoft_client_id, s.microsoft_tenant)
        try:
            code = await start_device_code(self.http, client, s.microsoft_tenant, requested)
        except SignInError as exc:
            raise AccountError(502, "upstream", str(exc)) from exc
        except Unreachable as exc:
            raise AccountError(502, "upstream", "Microsoft did not answer.") from exc
        flow = self._flow("microsoft", choices, code.expires_at - time.time())
        flow.user_code, flow.verification_uri, flow.interval = (
            code.user_code,
            code.verification_uri,
            code.interval,
        )
        code.expires_at = flow.expires_at

        async def wait() -> None:
            try:
                tokens = await poll_device_code(
                    self.http, client, code, sleep=self.sleep, clock=self.clock
                )
                account = await self.add_oauth(
                    "microsoft", tokens, "device", choices, by, requested
                )
            except SignInError as exc:
                status = {"expired_token": "expired", "authorization_declined": "declined"}
                self._end(flow, status.get(str(exc), "failed"), str(exc))
                return
            except AccountError as exc:
                self._end(flow, "failed", exc.detail)
                return
            except Unreachable:
                self._end(flow, "failed", "Microsoft did not answer.")
                return
            flow.account_id = account["id"]
            self._end(flow, "done")

        flow.task = asyncio.create_task(wait())
        return flow

    def flow(self, flow_id: str) -> Flow | None:
        self._sweep()
        return self.flows.get(flow_id)

    def cancel(self, flow_id: str) -> None:
        flow = self.flows.get(flow_id)
        if flow is None:
            return
        if flow.task is not None:
            flow.task.cancel()
        self._end(flow, "declined", "Given up.")

    def flow_json(self, flow: Flow) -> dict[str, Any]:
        account = self.store.get(flow.account_id) if flow.account_id else None
        return {
            "id": flow.id,
            "provider": flow.provider,
            "status": flow.status,
            "expires_at": _iso(flow.expires_at),
            "authorize_url": flow.authorize_url if flow.status == "waiting" else None,
            "user_code": flow.user_code if flow.status == "waiting" else None,
            "verification_uri": flow.verification_uri,
            "interval": int(flow.interval),
            "account": self.account_json(account) if account else None,
            "error": flow.error,
        }

    async def close(self) -> None:
        for flow in self.flows.values():
            if flow.task is not None:
                flow.task.cancel()


# --- Checking a password login -----------------------------------------------------------------


async def check_login(account: dict[str, Any], password: str, services: set[str]) -> None:
    """Logs in once for each service ticked, before the account is kept."""
    username = account.get("username") or account["address"]
    if "mail" in services and account.get("imap"):
        guarded = typed(account, "imap")
        await asyncio.to_thread(_check_imap, account["imap"], username, password, guarded)
    if "calendar" in services and account.get("caldav_url"):
        calendar = CalDavAccount(
            account["caldav_url"], username, password, guarded=typed(account, "caldav_url")
        )
        try:
            await calendar.calendars()
        except ToolError as exc:
            raise AccountError(
                422, "sign_in_failed", "The calendar server refused the login.", "password"
            ) from exc
    if "contacts" in services and account.get("carddav_url"):
        guarded = typed(account, "carddav_url")
        if guarded:
            try:
                dav_target(account["carddav_url"])
            except HostRefused as exc:
                raise AccountError(422, "invalid", str(exc), "carddav_url") from exc
        client = guarded_http() if guarded else httpx.AsyncClient(timeout=20)
        async with client as http:
            try:
                response = await http.request(
                    "PROPFIND",
                    account["carddav_url"],
                    headers={"Depth": "0"},
                    auth=httpx.BasicAuth(username, password),
                    follow_redirects=False,
                )
            except httpx.HTTPError as exc:
                raise AccountError(502, "upstream", "The contacts server did not answer.") from exc
        if response.status_code in (401, 403):
            raise AccountError(
                422, "sign_in_failed", "The contacts server refused the login.", "password"
            )


def _check_imap(imap: dict[str, Any], username: str, password: str, guarded: bool) -> None:
    import imaplib

    try:
        client = open_imap(imap["host"], int(imap.get("port") or 993), 15, guarded)
    except HostRefused as exc:
        raise AccountError(422, "invalid", str(exc), "imap") from exc
    except OSError as exc:
        raise AccountError(502, "upstream", "The mail server did not answer.") from exc
    try:
        client.login(username, password)
    except imaplib.IMAP4.error as exc:
        raise AccountError(
            422, "sign_in_failed", "The mail server refused the login.", "password"
        ) from exc
    finally:
        try:
            client.logout()
        except (OSError, imaplib.IMAP4.error):
            pass


def open_accounts(settings: Settings, http: httpx.AsyncClient, **kwargs: Any) -> AccountsRuntime:
    """The list, with ``.env`` copied in. Kept on disk with the hub (the app may change it)
    or when a file is there already; else in memory, as ``.env`` says."""
    path = Path(settings.data_dir) / ACCOUNTS_FILE
    keep = settings.hub_enabled or path.exists()
    store = AccountStore(path if keep else None)
    migrate_env(store, settings)
    store.save()
    return AccountsRuntime(settings, http, store, **kwargs)
