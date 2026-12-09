"""New mail as it arrives (docs/mail-calendar.md, "New mail as it arrives").

One IMAP IDLE connection (RFC 2177) per mailbox whose ``realtime`` is on: the server says
when a message lands in the inbox, instead of the agent looking at set times. The new
messages go, as their account and id only, to the run a repeating task gets
(main.run_task): it starts tainted, so whatever an email suggests waits for the user's go,
and it says nothing when nothing matters. The repeating tasks keep running as before;
``MailTold`` keeps the two from telling the same email twice.

Each connection opens the inbox read-only (EXAMINE), IDLEs again every IDLE_SECONDS
(servers may drop a client idle for 30 minutes), reconnects with a growing wait after a
drop, and keeps the last message seen in ``mail-watch.json``, so a restart picks up where
it was: what arrived while it was down for less than CATCH_UP_HOURS is handled then, older
mail is left to the tasks. A server without IDLE, or one that refuses it or the login,
leaves that mailbox to the tasks alone until it is tried again.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import random
import re
import ssl
import threading
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from lineup_agent.config import MailAccount
from lineup_agent.tasks import SILENT_REPLY
from lineup_agent.tools.mail import email_id, encode_folder
from lineup_agent.typed_hosts import open_tls_stream

log = logging.getLogger(__name__)

# Below the 29 minutes after which RFC 2177 lets a server drop an idle client.
IDLE_SECONDS = 24 * 60
REPLY_SECONDS = 30.0
CONNECT_SECONDS = 20.0
FIRST_WAIT = 5.0
MAX_WAIT = 30 * 60.0
LOGIN_REFUSED_WAIT = 60 * 60.0
NO_IDLE_WAIT = 24 * 3600.0
# Messages arriving this close together are told in one run.
GATHER_SECONDS = 20.0
MAX_PER_RUN = 20
CATCH_UP_HOURS = 12
TOLD_DAYS = 14
MAX_LINE = 1 << 20

_EXISTS = re.compile(rb"^\* \d+ EXISTS\b", re.IGNORECASE)
_CODE = re.compile(rb"\[(UIDVALIDITY|UIDNEXT) (\d+)\]", re.IGNORECASE)
_LITERAL = re.compile(rb"\{(\d+)\}\r?\n$")
_FETCH_UID = re.compile(rb"\bUID (\d+)", re.IGNORECASE)
_MESSAGE_ID = re.compile(rb"message-id:\s*(<[^>\r\n]*>)", re.IGNORECASE)


class ImapError(Exception):
    """The server answered NO or BAD, or something the watch can't use."""


class LoginRefused(ImapError):
    pass


class NoIdle(ImapError):
    pass


Opener = Callable[[str, int], Awaitable[tuple[asyncio.StreamReader, asyncio.StreamWriter]]]


async def open_tls(host: str, port: int) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    return await asyncio.open_connection(
        host, port, ssl=ssl.create_default_context(), limit=MAX_LINE
    )


async def open_guarded_tls(
    host: str, port: int
) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    """A server typed in the app: its addresses checked again, one of them connected to."""
    return await open_tls_stream(host, port, ssl.create_default_context(), MAX_LINE)


def _quoted(value: str) -> str:
    if not value.isascii() or any(c in value for c in "\r\n\0"):
        raise LoginRefused("the login holds characters an IMAP LOGIN can't carry")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


class IdleClient:
    """The few IMAP commands the watch needs, over one connection."""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._reader = reader
        self._writer = writer
        self._tag = 0
        # An EXISTS the server sent while a command ran: new mail to look at before idling.
        self.exists_seen = False

    async def _read(self, coro: Awaitable[bytes], within: float) -> bytes:
        return await asyncio.wait_for(coro, within)

    async def _line(self, within: float) -> bytes:
        """One response line, its literals ({n} then n bytes) put inline."""
        parts: list[bytes] = []
        line = await self._read(self._reader.readline(), within)
        while True:
            if not line:
                raise ConnectionError("the server closed the connection")
            literal = _LITERAL.search(line)
            if literal is None:
                parts.append(line)
                break
            size = int(literal[1])
            if size > MAX_LINE:
                raise ImapError("a response too large for the watch")
            parts += [
                line[: literal.start()],
                await self._read(self._reader.readexactly(size), within),
            ]
            line = await self._read(self._reader.readline(), within)
        return b"".join(parts).rstrip(b"\r\n")

    async def _send(self, text: str) -> str:
        self._tag += 1
        tag = f"A{self._tag}"
        self._writer.write(f"{tag} {text}\r\n".encode())
        await self._writer.drain()
        return tag

    async def _finish(self, tag: str, within: float = REPLY_SECONDS) -> list[bytes]:
        untagged: list[bytes] = []
        prefix = tag.encode() + b" "
        while True:
            line = await self._line(within)
            if line.startswith(prefix):
                status, _, text = line[len(prefix) :].partition(b" ")
                if status.upper() != b"OK":
                    raise ImapError(text.decode(errors="replace")[:200] or "refused")
                return untagged
            if line[:5].upper() == b"* BYE":
                raise ConnectionError("the server ended the session")
            if _EXISTS.match(line):
                self.exists_seen = True
            untagged.append(line)

    async def command(self, text: str, within: float = REPLY_SECONDS) -> list[bytes]:
        return await self._finish(await self._send(text), within)

    async def greeting(self) -> None:
        line = await self._line(CONNECT_SECONDS)
        if not line[:4].upper() == b"* OK":
            raise ImapError("the server did not greet")

    async def capabilities(self) -> set[str]:
        found: set[str] = set()
        for line in await self.command("CAPABILITY"):
            words = line.split()
            if len(words) > 1 and words[1].upper() == b"CAPABILITY":
                found |= {w.decode(errors="replace").upper() for w in words[2:]}
        return found

    async def login(self, username: str, password: str) -> None:
        command = f"LOGIN {_quoted(username)} {_quoted(password)}"
        try:
            await self.command(command)
        except ImapError:
            # The server's words are left out: some repeat what was sent.
            raise LoginRefused("the server refused the login") from None

    async def authenticate_xoauth2(self, sasl: str) -> None:
        """SASL XOAUTH2 with the initial response (RFC 4959): one line. A refusal comes as
        a continuation holding the error, answered with an empty line, then NO."""
        encoded = base64.b64encode(sasl.encode()).decode()
        tag = await self._send(f"AUTHENTICATE XOAUTH2 {encoded}")
        line = await self._line(REPLY_SECONDS)
        if line.startswith(b"+"):
            self._writer.write(b"\r\n")
            await self._writer.drain()
            line = b""
        try:
            if line.startswith(tag.encode() + b" "):
                if line[len(tag) + 1 :].split(b" ")[0].upper() != b"OK":
                    raise ImapError("refused")
                return
            await self._finish(tag)
        except ImapError:
            raise LoginRefused("the server refused the sign-in") from None

    async def examine(self, mailbox: str) -> tuple[int, int | None]:
        """The folder's UIDVALIDITY and UIDNEXT (None when the server gives none)."""
        name = encode_folder(mailbox).replace("\\", "\\\\").replace('"', '\\"')
        codes = {
            code[1].upper(): int(code[2])
            for line in await self.command(f'EXAMINE "{name}"')
            for code in _CODE.finditer(line)
        }
        if b"UIDVALIDITY" not in codes:
            raise ImapError("the inbox has no UIDVALIDITY")
        # EXAMINE's own EXISTS is the inbox's size, not a message that just arrived.
        self.exists_seen = False
        return codes[b"UIDVALIDITY"], codes.get(b"UIDNEXT")

    async def _search(self, criteria: str) -> list[int]:
        uids: list[int] = []
        for line in await self.command(f"UID SEARCH {criteria}"):
            words = line.split()
            if len(words) > 1 and words[1].upper() == b"SEARCH":
                uids += [int(w) for w in words[2:] if w.isdigit()]
        return sorted(uids)

    async def newest_uid(self) -> int:
        return max(await self._search("ALL"), default=0)

    async def arrived(self, after: int, limit: int) -> tuple[list[tuple[int, str]], int]:
        """The newest ``limit`` messages after UID ``after`` with their Message-ID, and the
        highest UID now."""
        # "n:*" also matches the last message when none is above n: filtered out.
        uids = [uid for uid in await self._search(f"UID {after + 1}:*") if uid > after]
        if not uids:
            return [], after
        newest = uids[-limit:]
        found: dict[int, str] = {}
        listed = ",".join(map(str, newest))
        for line in await self.command(
            f"UID FETCH {listed} (UID BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])"
        ):
            if (uid := _FETCH_UID.search(line)) is not None:
                message_id = _MESSAGE_ID.search(line)
                found[int(uid[1])] = message_id[1].decode(errors="replace") if message_id else ""
        return [(uid, found.get(uid, "")) for uid in newest], uids[-1]

    async def idle(self, seconds: float) -> bool:
        """IDLE until the server says a message arrived (True) or ``seconds`` pass."""
        if self.exists_seen:
            self.exists_seen = False
            return True
        tag = await self._send("IDLE")
        while True:
            line = await self._line(REPLY_SECONDS)
            if line.startswith(b"+"):
                break
            if line.startswith(tag.encode() + b" "):
                raise NoIdle("the server refused IDLE")
            if _EXISTS.match(line):
                self.exists_seen = True
        loop = asyncio.get_running_loop()
        end = loop.time() + seconds
        while (left := end - loop.time()) > 0:
            try:
                line = await self._line(left)
            except TimeoutError:
                break
            if line[:5].upper() == b"* BYE":
                raise ConnectionError("the server ended the session")
            if _EXISTS.match(line):
                self.exists_seen = True
                break
        self._writer.write(b"DONE\r\n")
        await self._writer.drain()
        await self._finish(tag)
        arrived, self.exists_seen = self.exists_seen, False
        return arrived

    def abort(self) -> None:
        self._writer.close()

    async def close(self) -> None:
        try:
            await self.command("LOGOUT", within=5)
        except (OSError, ConnectionError, TimeoutError, ImapError, ValueError, EOFError):
            pass
        self._writer.close()
        try:
            await asyncio.wait_for(self._writer.wait_closed(), 5)
        except (OSError, TimeoutError):
            pass


def _save(file: Path, data: object) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    tmp = file.with_name(file.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(file)


def _load(file: Path) -> dict[str, Any]:
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


class MailTold:
    """The emails already handled, by account and Message-ID (the inbox id when there is
    none): ``watch`` for the ones the watch handed to a run as they arrived, ``task`` for
    the ones a scheduled run listed first. Kept TOLD_DAYS in ``mail-told.json``."""

    def __init__(self, file: Path, now: Callable[[], datetime] | None = None) -> None:
        self._file = file
        self._now = now or (lambda: datetime.now(UTC))
        self._lock = threading.Lock()
        self._data: dict[str, dict[str, list[str]]] | None = None

    @staticmethod
    def key(message_id: str, uid: str) -> str:
        return message_id.strip() or f"uid:{uid}"

    def _all(self) -> dict[str, dict[str, list[str]]]:
        if self._data is None:
            self._data = {
                account: entries
                for account, entries in _load(self._file).items()
                if isinstance(entries, dict)
            }
        return self._data

    def by(self, account: str, key: str) -> str | None:
        with self._lock:
            entry = self._all().get(account.casefold(), {}).get(key)
        return entry[0] if isinstance(entry, list) and entry else None

    def mark(self, account: str, keys: list[str], by: str) -> None:
        if not keys:
            return
        now = self._now()
        cutoff = (now - timedelta(days=TOLD_DAYS)).isoformat()
        with self._lock:
            data = self._all()
            entries = data.setdefault(account.casefold(), {})
            for key in keys:
                if key not in entries:
                    entries[key] = [by, now.isoformat()]
            for name, kept in data.items():
                data[name] = {k: v for k, v in kept.items() if len(v) > 1 and v[1] >= cutoff}
            _save(self._file, data)


@dataclass(frozen=True)
class Arrival:
    account: str
    # The id read_email takes.
    id: str


def new_mail_request(request: str, arrivals: list[Arrival]) -> str:
    """The run's request: the user's words, then the new emails as data the code wrote
    (account names from the settings, ids from the server), never their text."""
    listed = ", ".join(f"{a.account} {a.id}" for a in arrivals)
    return (
        f"{request}\n\n[New emails just arrived in the inbox, as account and id for "
        f"read_email: {listed}. Read each with read_email and say what matters in a line or "
        "two each; anything to do with one (a draft, filing, an event) is proposed, never "
        f"done. When none matters, answer {SILENT_REPLY}.]"
    )


def in_hours(hour: int, start: int, end: int) -> bool:
    if start == end or (start == 0 and end == 24):
        return True
    return start <= hour < end if start < end else hour >= start or hour < end


def _same_login(one: MailAccount, other: MailAccount) -> bool:
    """The same mailbox with the same password: its watch may go on. An OAuth one starts
    again at each change of the accounts, with the sign-in as it stands."""
    return one.oauth is None and one.model_dump() == other.model_dump()


class MailWatch:
    """Watches the inbox of each account and hands what arrives to ``tell``."""

    def __init__(
        self,
        accounts: list[MailAccount],
        told: MailTold,
        state_file: Path,
        tell: Callable[[list[Arrival]], Awaitable[Any]],
        timezone: str,
        hours: tuple[int, int] = (0, 24),
        *,
        opener: Opener = open_tls,
        idle_seconds: float = IDLE_SECONDS,
        gather_seconds: float = GATHER_SECONDS,
        now: Callable[[], datetime] | None = None,
        sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
    ) -> None:
        self._accounts = accounts
        self._sleep = sleep
        self._told = told
        self._state_file = state_file
        self._tell = tell
        self._tz = ZoneInfo(timezone)
        self._hours = hours
        self._opener = opener
        # A typed server's connection is checked again; a test's own opener stands for both.
        self._guarded_opener: Opener = open_guarded_tls if opener is open_tls else opener
        self._idle_seconds = idle_seconds
        self._gather_seconds = gather_seconds
        self._now = now or (lambda: datetime.now(UTC))
        # Per account: "idle" while the server pushes, "periodic" while its mail is left to
        # the tasks (no IDLE, the login refused, the server unreachable).
        self.modes: dict[str, str] = {a.name: "starting" for a in accounts}
        self._queue: list[Arrival] = []
        self._waiting = asyncio.Event()
        self._waits = {a.name: FIRST_WAIT for a in accounts}

    async def run(self) -> None:
        self._watches: dict[str, tuple[MailAccount, asyncio.Task]] = {}
        self.update(self._accounts)
        try:
            await self._tell_loop()
        finally:
            for _, task in self._watches.values():
                task.cancel()

    def update(self, accounts: list[MailAccount]) -> None:
        """The mailboxes to watch now (the user changed their accounts): a new one starts,
        one gone or changed stops; the others keep their connection."""
        self._accounts = accounts
        watches: dict[str, tuple[MailAccount, asyncio.Task]] | None = getattr(
            self, "_watches", None
        )
        if watches is None:
            # Not running yet: run() starts them.
            return
        wanted = {a.name: a for a in accounts}
        for name, (account, task) in list(watches.items()):
            if name in wanted and _same_login(wanted[name], account):
                continue
            task.cancel()
            watches.pop(name)
            self.modes.pop(name, None)
        for name, account in wanted.items():
            if name not in watches:
                self.modes.setdefault(name, "starting")
                self._waits.setdefault(name, FIRST_WAIT)
                watches[name] = (account, asyncio.create_task(self.watch(account)))

    def _mode(self, account: MailAccount, mode: str) -> None:
        if self.modes.get(account.name) != mode:
            log.info("Mail watch: %s is now %s", account.name, mode)
        self.modes[account.name] = mode

    async def watch(self, account: MailAccount) -> None:
        while True:
            try:
                await self._session(account)
            except NoIdle:
                self._mode(account, "periodic")
                log.info(
                    "Mail watch: %s has no IDLE; its mail is left to the tasks, tried again "
                    "tomorrow",
                    account.name,
                )
                await self._sleep(NO_IDLE_WAIT)
            except LoginRefused as exc:
                self._mode(account, "periodic")
                log.warning("Mail watch: %s: %s; tried again in an hour", account.name, exc)
                await self._sleep(LOGIN_REFUSED_WAIT)
            except (
                OSError,
                ConnectionError,
                TimeoutError,
                ImapError,
                ValueError,
                asyncio.IncompleteReadError,
            ) as exc:
                self._mode(account, "periodic")
                wait = self._waits[account.name]
                self._waits[account.name] = min(wait * 2, MAX_WAIT)
                log.warning(
                    "Mail watch: %s unreachable (%s), again in %.0f s",
                    account.name,
                    type(exc).__name__,
                    wait,
                )
                await self._sleep(wait * random.uniform(0.8, 1.2))  # noqa: S311

    async def _session(self, account: MailAccount) -> None:
        opener = self._guarded_opener if account.guarded else self._opener
        reader, writer = await asyncio.wait_for(opener(account.host, account.port), CONNECT_SECONDS)
        client = IdleClient(reader, writer)
        try:
            await client.greeting()
            if account.oauth is not None:
                try:
                    sasl = await asyncio.to_thread(account.xoauth2)
                except Exception:
                    raise LoginRefused("no access token for the sign-in") from None
                await client.authenticate_xoauth2(sasl or "")
            else:
                assert account.password is not None
                await client.login(account.username, account.password.get_secret_value())
            if "IDLE" not in await client.capabilities():
                raise NoIdle("no IDLE")
            validity, uidnext = await client.examine(account.mailbox)
            await self._start_from(client, account, validity, uidnext)
            self._mode(account, "idle")
            self._waits[account.name] = FIRST_WAIT
            while True:
                await client.idle(self._idle_seconds)
                # After a push, and at each renewal too: a message whose EXISTS was missed
                # is never left waiting longer than one round.
                await self._take(client, account, validity)
        except asyncio.CancelledError:
            client.abort()
            raise
        except BaseException:
            await client.close()
            raise

    def _state(self, account: MailAccount) -> dict[str, Any] | None:
        state = _load(self._state_file).get(account.name)
        return state if isinstance(state, dict) else None

    def _keep(self, account: MailAccount, validity: int, last: int) -> None:
        states = _load(self._state_file)
        states[account.name] = {
            "uidvalidity": validity,
            "last_uid": last,
            "at": self._now().isoformat(),
        }
        _save(self._state_file, states)

    async def _start_from(
        self, client: IdleClient, account: MailAccount, validity: int, uidnext: int | None
    ) -> None:
        """Picks up after the last message seen, unless there is none, the inbox was
        renumbered, or the watch was away too long: then from now on."""
        state = self._state(account)
        try:
            away = self._now() - datetime.fromisoformat(state["at"]) if state else None
        except (KeyError, TypeError, ValueError):
            away = None
        if (
            state is None
            or away is None
            or state.get("uidvalidity") != validity
            or away > timedelta(hours=CATCH_UP_HOURS)
        ):
            last = uidnext - 1 if uidnext else await client.newest_uid()
            self._keep(account, validity, last)
            return
        await self._take(client, account, validity)

    async def _take(self, client: IdleClient, account: MailAccount, validity: int) -> None:
        state = self._state(account) or {}
        last = int(state.get("last_uid", 0))
        newest, highest = await client.arrived(last, MAX_PER_RUN)
        self._keep(account, validity, max(highest, last))
        if not newest:
            return
        local = self._now().astimezone(self._tz)
        if not in_hours(local.hour, *self._hours):
            log.info("Mail watch: new mail in %s at night, left to the tasks", account.name)
            return
        fresh: list[Arrival] = []
        keys: list[str] = []
        for uid, message_id in newest:
            key = self._told.key(message_id, str(uid))
            if self._told.by(account.name, key) is not None:
                continue
            keys.append(key)
            fresh.append(
                Arrival(account.name, email_id(str(uid), account.mailbox, account.mailbox))
            )
        self._told.mark(account.name, keys, "watch")
        if fresh:
            self._queue += fresh
            self._waiting.set()

    async def _tell_loop(self) -> None:
        while True:
            await self._waiting.wait()
            await asyncio.sleep(self._gather_seconds)
            self._waiting.clear()
            batch, self._queue = self._queue[:MAX_PER_RUN], self._queue[MAX_PER_RUN:]
            if self._queue:
                self._waiting.set()
            if not batch:
                continue
            log.info("Mail watch: %d new email(s) handed to a run", len(batch))
            try:
                await self._tell(batch)
            except Exception:
                log.exception("Mail watch: the run for new mail failed")
