"""The Hub's own records, in ``<HUB_DIR>/hub.sqlite``: paired devices and their push
registration, pairing codes, idempotency keys and the texts of the notifications sent
(docs/hub-api.md §1.3, §2 and §11).

Neither a device token nor a pairing code is ever stored: only their SHA-256.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import secrets
import sqlite3
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

Kind = Literal["app", "uploader", "runner"]
KINDS: tuple[Kind, ...] = ("app", "uploader", "runner")
PLATFORMS = ("ios", "macos", "windows", "linux")
TOKEN_PREFIX = "hub_"  # noqa: S105 - the visible prefix of a device token, not a secret
# No 0/O, 1/I/L or U/V lookalikes: a code may be typed from a screen.
CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTWXYZ"
CODE_LENGTH = 10
# What the chat shows in place of a pairing link or code when the model reads that message
# back (tools/hub_pairing.pairing_lines writes them).
HIDDEN = "(hidden)"
_HALF = CODE_LENGTH // 2
_CODE = "-?".join(f"[{CODE_ALPHABET}]{{{n}}}" for n in (_HALF, CODE_LENGTH - _HALF))
# A bare code is only ever written alone on its line, under a line that names it.
_SECRETS = re.compile(rf"hub://pair\?\S*|^{_CODE}[ \t]*$", re.MULTILINE)
CODE_LIFETIME = timedelta(minutes=10)
# A wrong code cannot say which code it aimed at, so each failed attempt counts against
# every live code: none can be guessed at more than this many times in its life (odds of
# about 2.4e-10 against 29^10 codes). Kept high, as a flood of wrong codes locks them all:
# at 5 codes a minute per address, that takes about 2000 addresses for a code's 10 minutes.
CODE_FAILED_ATTEMPTS = 100_000
# How long a browser just paired may enroll its passkey (hub_passkeys.py): the first
# minutes after pairing, never from a session later on.
ENROLLMENT_WINDOW = timedelta(minutes=10)
CLIENTS = ("native", "web")
IDEMPOTENCY_LIFETIME = timedelta(hours=24)
SEEN_EVERY = timedelta(minutes=1)
# Revoked devices stay in the list this long, so the user sees what was unpaired.
REVOKED_SHOWN = timedelta(days=30)

_SCHEMA = (
    """
    CREATE TABLE devices (
        id TEXT PRIMARY KEY,
        token_hash TEXT NOT NULL UNIQUE,
        kind TEXT NOT NULL,
        name TEXT NOT NULL,
        platform TEXT NOT NULL,
        machine TEXT,
        app_version TEXT,
        paired_by TEXT NOT NULL,
        created_at TEXT NOT NULL,
        last_seen_at TEXT,
        revoked_at TEXT,
        apns_token TEXT,
        apns_environment TEXT
    );
    CREATE TABLE pairing_codes (
        code_hash TEXT PRIMARY KEY,
        kind TEXT NOT NULL,
        name TEXT,
        created_by TEXT NOT NULL,
        created_at TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        used_at TEXT
    );
    CREATE TABLE idempotency_keys (
        scope TEXT NOT NULL,
        key TEXT NOT NULL,
        method TEXT NOT NULL,
        path TEXT NOT NULL,
        status INTEGER NOT NULL,
        body TEXT NOT NULL,
        request_hash TEXT,
        created_at TEXT NOT NULL,
        PRIMARY KEY (scope, key)
    );
    CREATE INDEX idempotency_created ON idempotency_keys (created_at);
    """,
    """
    ALTER TABLE devices ADD COLUMN push_prefs TEXT;
    CREATE TABLE notifications (
        id TEXT PRIMARY KEY,
        kind TEXT NOT NULL,
        family TEXT NOT NULL,
        item_id TEXT NOT NULL,
        space TEXT NOT NULL,
        title TEXT NOT NULL,
        subtitle TEXT NOT NULL,
        body TEXT NOT NULL,
        created_at TEXT NOT NULL,
        cleared_at TEXT
    );
    CREATE INDEX notifications_item ON notifications (family, item_id);
    CREATE INDEX notifications_created ON notifications (created_at);
    """,
    """
    ALTER TABLE notifications ADD COLUMN occurrence TEXT NOT NULL DEFAULT '';
    CREATE INDEX notifications_kind ON notifications (kind, item_id);
    CREATE TABLE server_state (
        name TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
    """,
    """
    ALTER TABLE pairing_codes ADD COLUMN failed_attempts INTEGER NOT NULL DEFAULT 0;
    """,
    # The web app's passkeys (hub_passkeys.py). A device paired before this step from the
    # web app said so in its app_version only; every device then was paired from a trusted
    # code, as nothing told the codes apart.
    """
    ALTER TABLE devices ADD COLUMN client TEXT NOT NULL DEFAULT 'native';
    ALTER TABLE devices ADD COLUMN trusted INTEGER NOT NULL DEFAULT 1;
    ALTER TABLE devices ADD COLUMN passkey_until TEXT;
    ALTER TABLE pairing_codes ADD COLUMN trusted INTEGER NOT NULL DEFAULT 1;
    UPDATE devices SET client = 'web' WHERE app_version LIKE 'web %';
    CREATE TABLE passkeys (
        id TEXT PRIMARY KEY,
        device_id TEXT NOT NULL,
        credential_id TEXT NOT NULL UNIQUE,
        public_key BLOB NOT NULL,
        sign_count INTEGER NOT NULL,
        rp_id TEXT NOT NULL,
        origin TEXT NOT NULL,
        backed_up INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        last_used_at TEXT
    );
    CREATE INDEX passkeys_device ON passkeys (device_id);
    """,
)
# A notification's real text, fetched by the app when the push itself carried none
# (relayed pushes, hidden titles: API §11.2).
NOTIFICATION_LIFETIME = timedelta(days=7)


def iso(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def grouped(code: str) -> str:
    """The code in two groups, easier to read and type; ``pair`` takes it with or without
    the dash."""
    return f"{code[:_HALF]}-{code[_HALF:]}" if len(code) == CODE_LENGTH else code


def hide_pairing_codes(text: str) -> str:
    """A message as the model may read it back (a reply or a reaction to it): any
    ``hub://pair`` link, or code written alone on its line, is masked."""
    return _SECRETS.sub(HIDDEN, text)


def normalized_code(code: str) -> str:
    """A code as typed or scanned: any case, spaces and dashes allowed."""
    return "".join(ch for ch in code.upper() if ch not in " -")


@dataclass(frozen=True, slots=True)
class Device:
    id: str
    name: str
    kind: Kind
    platform: str
    machine: str | None
    app_version: str | None
    created_at: datetime
    last_seen_at: datetime | None
    revoked_at: datetime | None
    push_environment: str | None
    # The device that minted the code this one paired with, or ``agent``.
    paired_by: str | None = None
    # ``web`` when it paired from a browser (the web app), ``native`` otherwise.
    client: str = "native"
    # Paired with a code from the agent or from a trusted native device: only such a
    # device reads past positions, a web one after a passkey check (hub_passkeys.py).
    trusted: bool = True
    # Until when a web device just paired may enroll its passkey; None once closed.
    passkey_until: datetime | None = None
    passkeys: int = 0

    def as_json(self, me: str | None = None) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "kind": self.kind,
            "platform": self.platform,
            "machine": self.machine,
            "app_version": self.app_version,
            "created_at": iso(self.created_at),
            "last_seen_at": iso(self.last_seen_at) if self.last_seen_at else None,
            "revoked_at": iso(self.revoked_at) if self.revoked_at else None,
            "paired_by": self.paired_by,
            "push": {
                "registered": self.push_environment is not None,
                "environment": self.push_environment,
            },
            "client": self.client,
            "trusted": self.trusted,
            "passkeys": self.passkeys,
            "is_me": self.id == me,
        }


@dataclass(frozen=True, slots=True)
class PairingCode:
    code: str
    kind: Kind
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class PushTarget:
    """A live app device that registered for push notifications."""

    device_id: str
    machine: str | None
    token: str
    environment: str
    prefs: dict[str, Any]


@dataclass(frozen=True, slots=True)
class Notification:
    id: str
    kind: str
    item_id: str
    space: str
    title: str
    subtitle: str
    body: str
    created_at: datetime


class KnownCredential(Exception):
    """A passkey whose credential id is kept already."""


@dataclass(frozen=True, slots=True)
class Passkey:
    """A web device's passkey: its public key only, bound to that device's pairing."""

    id: str
    device_id: str
    device_name: str
    credential_id: str
    public_key: bytes
    sign_count: int
    rp_id: str
    origin: str
    backed_up: bool
    created_at: datetime
    last_used_at: datetime | None

    def as_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "device": self.device_id,
            "device_name": self.device_name,
            "rp_id": self.rp_id,
            "backed_up": self.backed_up,
            "created_at": iso(self.created_at),
            "last_used_at": iso(self.last_used_at) if self.last_used_at else None,
        }


_PASSKEY_COLUMNS = (
    "p.id, p.device_id, d.name, p.credential_id, p.public_key, p.sign_count, p.rp_id, "
    "p.origin, p.backed_up, p.created_at, p.last_used_at"
)


def _passkey(row: tuple[Any, ...]) -> Passkey:
    return Passkey(
        id=row[0],
        device_id=row[1],
        device_name=row[2],
        credential_id=row[3],
        public_key=bytes(row[4]),
        sign_count=row[5],
        rp_id=row[6],
        origin=row[7],
        backed_up=bool(row[8]),
        created_at=datetime.fromisoformat(row[9]),
        last_used_at=_parse(row[10]),
    )


@dataclass(frozen=True, slots=True)
class Remembered:
    method: str
    path: str
    status: int
    body: Any
    request_hash: str | None = None


_DEVICE_COLUMNS = (
    "id, name, kind, platform, machine, app_version, created_at, last_seen_at, revoked_at, "
    "CASE WHEN apns_token IS NULL THEN NULL ELSE apns_environment END, paired_by, client, "
    "trusted, passkey_until, (SELECT COUNT(*) FROM passkeys WHERE device_id = devices.id)"
)


def _device(row: tuple[Any, ...]) -> Device:
    return Device(
        id=row[0],
        name=row[1],
        kind=row[2],
        platform=row[3],
        machine=row[4],
        app_version=row[5],
        created_at=datetime.fromisoformat(row[6]),
        last_seen_at=_parse(row[7]),
        revoked_at=_parse(row[8]),
        push_environment=row[9],
        paired_by=row[10],
        client=row[11],
        trusted=bool(row[12]),
        passkey_until=_parse(row[13]),
        passkeys=row[14],
    )


class HubStore:
    def __init__(self, db_file: Path, now: Callable[[], datetime] | None = None) -> None:
        self.now = now or (lambda: datetime.now(UTC))
        self._lock = threading.Lock()
        # Token hashes and the notifications' texts: readable by the agent's user only.
        db_file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(db_file.parent, 0o700)
        os.close(os.open(db_file, os.O_RDWR | os.O_CREAT, 0o600))
        self._db = sqlite3.connect(db_file, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._migrate()
        for suffix in ("", "-wal", "-shm"):
            with contextlib.suppress(FileNotFoundError):
                os.chmod(f"{db_file}{suffix}", 0o600)

    def _migrate(self) -> None:
        version = self._db.execute("PRAGMA user_version").fetchone()[0]
        for number, script in enumerate(_SCHEMA[version:], start=version + 1):
            # executescript commits on its own, statement by statement: one explicit
            # transaction keeps a step and its user_version bump all or nothing.
            try:
                self._db.executescript(
                    f"BEGIN;\n{script}\nPRAGMA user_version = {number};\nCOMMIT;"
                )
            except sqlite3.Error:
                if self._db.in_transaction:
                    self._db.rollback()
                raise

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _stamp(self) -> str:
        return iso(self.now())

    # --- Pairing ---------------------------------------------------------------------

    def mint_code(
        self, kind: Kind, name: str | None, created_by: str, *, trusted: bool = True
    ) -> PairingCode:
        """``trusted``: minted by the agent or a trusted native device, so the device it
        pairs may read past positions (hub_passkeys.py)."""
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
        now = self.now()
        expires = now + CODE_LIFETIME
        with self._lock, self._db:
            self._db.execute("DELETE FROM pairing_codes WHERE expires_at < ?", (iso(now),))
            self._db.execute(
                "INSERT INTO pairing_codes (code_hash, kind, name, created_by, created_at, "
                "expires_at, trusted) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (digest(code), kind, name, created_by, iso(now), iso(expires), int(trusted)),
            )
        return PairingCode(code, kind, expires.replace(microsecond=0))

    def pair(
        self,
        code: str,
        name: str | None,
        platform: str,
        machine: str | None,
        app_version: str | None,
        default_name: str,
        client: str = "native",
    ) -> tuple[Device, str] | None:
        """Spends the code and adds the device, or None for a wrong, used or expired code,
        one minted by a device revoked since, or one locked by ``CODE_FAILED_ATTEMPTS``
        failures (each None counts one against every live code). The device keeps who
        minted its code (``paired_by``: a device id or ``agent``) after the code is purged.

        Without a ``name`` of its own, the device takes the one given with the code, else
        ``default_name``. A web app paired with a trusted code may enroll a passkey for
        ``ENROLLMENT_WINDOW``."""
        stamp = self._stamp()
        token = TOKEN_PREFIX + secrets.token_urlsafe(32)
        code_hash = digest(normalized_code(code))
        with self._lock, self._db:
            spent = self._db.execute(
                "UPDATE pairing_codes SET used_at = ? "
                "WHERE code_hash = ? AND used_at IS NULL AND expires_at > ? "
                "AND failed_attempts < ? "
                "AND created_by NOT IN (SELECT id FROM devices WHERE revoked_at IS NOT NULL) "
                "RETURNING kind, name, created_by, trusted",
                (stamp, code_hash, stamp, CODE_FAILED_ATTEMPTS),
            ).fetchone()
            if spent is None:
                self._db.execute(
                    "UPDATE pairing_codes SET failed_attempts = failed_attempts + 1 "
                    "WHERE used_at IS NULL AND expires_at > ?",
                    (stamp,),
                )
                return None
            kind, code_name, minter, trusted = spent
            if kind == "runner" and not trusted:
                # Never minted so (hub.mint_pairing_code); a runner's code must be trusted.
                return None
            device_name = name or code_name or default_name
            enroll_until = (
                iso(self.now() + ENROLLMENT_WINDOW)
                if client == "web" and trusted and kind == "app"
                else None
            )
            while True:
                device_id = f"d_{secrets.token_hex(4)}"
                known = "SELECT 1 FROM devices WHERE id = ?"
                if self._db.execute(known, (device_id,)).fetchone() is None:
                    break
            self._db.execute(
                "INSERT INTO devices (id, token_hash, kind, name, platform, machine, "
                "app_version, paired_by, created_at, last_seen_at, client, trusted, "
                "passkey_until) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    device_id,
                    digest(token),
                    kind,
                    device_name,
                    platform,
                    machine,
                    app_version,
                    minter,
                    stamp,
                    stamp,
                    client,
                    trusted,
                    enroll_until,
                ),
            )
        device = self.device(device_id)
        assert device is not None
        return device, token

    # --- Devices ---------------------------------------------------------------------

    def device(self, device_id: str) -> Device | None:
        with self._lock:
            row = self._db.execute(
                f"SELECT {_DEVICE_COLUMNS} FROM devices WHERE id = ?",  # noqa: S608
                (device_id,),
            ).fetchone()
        return _device(row) if row else None

    def authenticate(self, token: str) -> Device | None:
        """The live device holding this token, its ``last_seen_at`` kept to the minute."""
        token_hash = digest(token)
        with self._lock:
            row = self._db.execute(
                f"SELECT {_DEVICE_COLUMNS}, token_hash FROM devices "  # noqa: S608
                "WHERE token_hash = ? AND revoked_at IS NULL",
                (token_hash,),
            ).fetchone()
        if row is None or not secrets.compare_digest(row[-1], token_hash):
            return None
        device = _device(row[:-1])
        now = self.now()
        if device.last_seen_at is None or now - device.last_seen_at >= SEEN_EVERY:
            with self._lock, self._db:
                self._db.execute(
                    "UPDATE devices SET last_seen_at = ? WHERE id = ?", (iso(now), device.id)
                )
            device = replace(device, last_seen_at=now.replace(microsecond=0))
        return device

    def devices(self) -> list[Device]:
        """Live devices, last seen first, then those unpaired lately."""
        shown_since = iso(self.now() - REVOKED_SHOWN)
        with self._lock:
            rows = self._db.execute(
                f"SELECT {_DEVICE_COLUMNS} FROM devices "  # noqa: S608
                "WHERE revoked_at IS NULL OR revoked_at >= ? "
                "ORDER BY revoked_at IS NOT NULL, last_seen_at DESC, created_at DESC",
                (shown_since,),
            ).fetchall()
        return [_device(row) for row in rows]

    def update(self, device_id: str, changes: dict[str, str | None]) -> Device | None:
        allowed = {"name", "machine", "app_version"}
        if not changes.keys() <= allowed:
            raise ValueError(f"Unknown device fields: {sorted(changes.keys() - allowed)}")
        if changes:
            assignments = ", ".join(f"{column} = ?" for column in changes)
            with self._lock, self._db:
                self._db.execute(
                    f"UPDATE devices SET {assignments} WHERE id = ?",  # noqa: S608
                    (*changes.values(), device_id),
                )
        return self.device(device_id)

    def revoke(self, device_id: str, *, cascade: bool = False) -> bool:
        """False for an unknown device; revoking twice keeps the first date. The pairing
        codes the device minted and that are not spent yet go with it. With ``cascade``,
        so do the devices it paired, and the ones those paired, all the way down."""
        stamp = self._stamp()
        with self._lock, self._db:
            known = self._db.execute(
                "UPDATE devices SET revoked_at = COALESCE(revoked_at, ?), apns_token = NULL "
                "WHERE id = ?",
                (stamp, device_id),
            ).rowcount
            pending = [device_id] if known else []
            done: set[str] = set()
            while pending:
                current = pending.pop()
                done.add(current)
                self._db.execute(
                    "DELETE FROM pairing_codes WHERE created_by = ? AND used_at IS NULL",
                    (current,),
                )
                # Its passkeys go with its pairing: paired again, it enrolls anew.
                self._db.execute("DELETE FROM passkeys WHERE device_id = ?", (current,))
                self._db.execute("UPDATE devices SET passkey_until = NULL WHERE id = ?", (current,))
                if not cascade:
                    continue
                children = [
                    row[0]
                    for row in self._db.execute(
                        "SELECT id FROM devices WHERE paired_by = ?", (current,)
                    ).fetchall()
                ]
                for child in children:
                    if child in done:
                        continue
                    self._db.execute(
                        "UPDATE devices SET revoked_at = COALESCE(revoked_at, ?), "
                        "apns_token = NULL WHERE id = ?",
                        (stamp, child),
                    )
                    pending.append(child)
        return known == 1

    # --- Passkeys of the web app (API §2.7) ------------------------------------------

    def enrollment_open(self, device_id: str) -> bool:
        """The device is a live web app still inside its enrollment window."""
        device = self.device(device_id)
        return (
            device is not None
            and device.revoked_at is None
            and device.passkey_until is not None
            and self.now() < device.passkey_until
        )

    def close_enrollment(self, device_id: str) -> None:
        with self._lock, self._db:
            self._db.execute("UPDATE devices SET passkey_until = NULL WHERE id = ?", (device_id,))

    def add_passkey(
        self,
        device_id: str,
        credential_id: str,
        public_key: bytes,
        sign_count: int,
        rp_id: str,
        origin: str,
        backed_up: bool,
    ) -> Passkey | None:
        """Keeps the passkey and closes the device's window, in one step: None when the
        window closed meanwhile or the credential is known already. One passkey per
        pairing."""
        stamp = self._stamp()
        passkey_id = f"pk_{secrets.token_hex(8)}"
        with self._lock, self._db:
            closed = self._db.execute(
                "UPDATE devices SET passkey_until = NULL WHERE id = ? AND revoked_at IS NULL "
                "AND client = 'web' AND passkey_until IS NOT NULL AND passkey_until > ?",
                (device_id, stamp),
            ).rowcount
            if not closed:
                return None
            try:
                self._db.execute(
                    "INSERT INTO passkeys (id, device_id, credential_id, public_key, "
                    "sign_count, rp_id, origin, backed_up, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        passkey_id,
                        device_id,
                        credential_id,
                        public_key,
                        sign_count,
                        rp_id,
                        origin,
                        int(backed_up),
                        stamp,
                    ),
                )
            except sqlite3.IntegrityError:
                # The whole transaction rolls back: the window stays as it was.
                raise KnownCredential from None
        return self.passkey(passkey_id)

    def passkey(self, passkey_id: str) -> Passkey | None:
        with self._lock:
            row = self._db.execute(
                f"SELECT {_PASSKEY_COLUMNS} FROM passkeys p "  # noqa: S608
                "JOIN devices d ON d.id = p.device_id WHERE p.id = ?",
                (passkey_id,),
            ).fetchone()
        return _passkey(row) if row else None

    def passkeys(self, device_id: str | None = None) -> list[Passkey]:
        """The passkeys of live devices (one device's with ``device_id``), newest first."""
        where = "d.revoked_at IS NULL" + (" AND p.device_id = ?" if device_id else "")
        with self._lock:
            rows = self._db.execute(
                f"SELECT {_PASSKEY_COLUMNS} FROM passkeys p "  # noqa: S608
                f"JOIN devices d ON d.id = p.device_id WHERE {where} "
                "ORDER BY p.created_at DESC, p.id",
                (device_id,) if device_id else (),
            ).fetchall()
        return [_passkey(row) for row in rows]

    def used_passkey(self, passkey_id: str, sign_count: int) -> None:
        with self._lock, self._db:
            self._db.execute(
                "UPDATE passkeys SET sign_count = ?, last_used_at = ? WHERE id = ?",
                (sign_count, self._stamp(), passkey_id),
            )

    def delete_passkey(self, passkey_id: str) -> bool:
        with self._lock, self._db:
            return (
                self._db.execute("DELETE FROM passkeys WHERE id = ?", (passkey_id,)).rowcount == 1
            )

    # --- Push registration (API §11.1) -----------------------------------------------

    def set_push(
        self, device_id: str, token: str, environment: str, prefs: dict[str, Any]
    ) -> Device | None:
        """Registers the device's APNs token. A token another device row still holds (the
        app reinstalled and paired again) is taken from it, so nothing is sent twice."""
        with self._lock, self._db:
            self._db.execute(
                "UPDATE devices SET apns_token = NULL WHERE apns_token = ? AND id != ?",
                (token, device_id),
            )
            self._db.execute(
                "UPDATE devices SET apns_token = ?, apns_environment = ?, push_prefs = ? "
                "WHERE id = ? AND revoked_at IS NULL",
                (token, environment, json.dumps(prefs, sort_keys=True), device_id),
            )
        return self.device(device_id)

    def clear_push(self, device_id: str) -> None:
        with self._lock, self._db:
            self._db.execute(
                "UPDATE devices SET apns_token = NULL, apns_environment = NULL, push_prefs = NULL "
                "WHERE id = ?",
                (device_id,),
            )

    def forget_apns_token(self, token: str) -> int:
        """Apple said the token is dead (410, ``BadDeviceToken``): the rows holding it stop
        being sent to."""
        with self._lock, self._db:
            return self._db.execute(
                "UPDATE devices SET apns_token = NULL WHERE apns_token = ?", (token,)
            ).rowcount

    def push_targets(self) -> list[PushTarget]:
        with self._lock:
            rows = self._db.execute(
                "SELECT id, machine, apns_token, apns_environment, push_prefs FROM devices "
                "WHERE kind = 'app' AND revoked_at IS NULL AND apns_token IS NOT NULL "
                "ORDER BY created_at"
            ).fetchall()
        targets = []
        for device_id, machine, token, environment, prefs in rows:
            try:
                loaded = json.loads(prefs) if prefs else {}
            except ValueError:
                loaded = {}
            targets.append(
                PushTarget(
                    device_id,
                    machine,
                    token,
                    environment,
                    loaded if isinstance(loaded, dict) else {},
                )
            )
        return targets

    # --- Notification texts (API §11.2) ----------------------------------------------

    def add_notification(
        self,
        kind: str,
        item_id: str,
        space: str,
        title: str,
        subtitle: str,
        body: str,
        occurrence: str = "",
    ) -> Notification:
        """``occurrence`` tells one sending of the item from another (a reminder's moment,
        a run's end), for ``notified``."""
        now = self.now()
        notification = Notification(
            f"n_{secrets.token_hex(12)}", kind, item_id, space, title, subtitle, body, now
        )
        with self._lock, self._db:
            self._db.execute(
                "DELETE FROM notifications WHERE created_at < ?",
                (iso(now - NOTIFICATION_LIFETIME),),
            )
            self._db.execute(
                "INSERT INTO notifications (id, kind, family, item_id, space, title, subtitle, "
                "body, created_at, occurrence) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    notification.id,
                    kind,
                    kind.partition(".")[0],
                    item_id,
                    space,
                    title,
                    subtitle,
                    body,
                    iso(now),
                    occurrence,
                ),
            )
        return notification

    def notified(self, kind: str, item_id: str, occurrence: str = "") -> bool:
        """A notification of this kind, item and occurrence was sent in the last 7 days."""
        since = iso(self.now() - NOTIFICATION_LIFETIME)
        with self._lock:
            row = self._db.execute(
                "SELECT 1 FROM notifications WHERE kind = ? AND item_id = ? AND occurrence = ? "
                "AND created_at >= ? LIMIT 1",
                (kind, item_id, occurrence, since),
            ).fetchone()
        return row is not None

    def notification(self, notification_id: str) -> Notification | None:
        since = iso(self.now() - NOTIFICATION_LIFETIME)
        with self._lock:
            row = self._db.execute(
                "SELECT id, kind, item_id, space, title, subtitle, body, created_at "
                "FROM notifications WHERE id = ? AND created_at >= ?",
                (notification_id, since),
            ).fetchone()
        if row is None:
            return None
        return Notification(*row[:7], datetime.fromisoformat(row[7]))

    def clear_notifications(self, items: Iterable[tuple[str, str]]) -> list[str]:
        """Marks the notifications of these ``(family, item id)`` pairs as handled and
        answers their ids, each once: a silent push removes them from the other devices."""
        since = iso(self.now() - NOTIFICATION_LIFETIME)
        cleared: list[str] = []
        with self._lock, self._db:
            for family, item_id in items:
                rows = self._db.execute(
                    "UPDATE notifications SET cleared_at = ? WHERE family = ? AND item_id = ? "
                    "AND cleared_at IS NULL AND created_at >= ? RETURNING id",
                    (self._stamp(), family, item_id, since),
                ).fetchall()
                cleared += sorted(row[0] for row in rows)
        return cleared

    # --- The server's own state ------------------------------------------------------

    def state(self, name: str) -> str | None:
        with self._lock:
            row = self._db.execute(
                "SELECT value FROM server_state WHERE name = ?", (name,)
            ).fetchone()
        return row[0] if row else None

    def set_state(self, name: str, value: str) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO server_state (name, value) VALUES (?, ?)", (name, value)
            )

    # --- Idempotency keys ------------------------------------------------------------

    def remembered(self, scope: str, key: str) -> Remembered | None:
        since = iso(self.now() - IDEMPOTENCY_LIFETIME)
        with self._lock:
            row = self._db.execute(
                "SELECT method, path, status, body, request_hash FROM idempotency_keys "
                "WHERE scope = ? AND key = ? AND created_at >= ?",
                (scope, key, since),
            ).fetchone()
        if row is None:
            return None
        return Remembered(row[0], row[1], row[2], json.loads(row[3]), row[4])

    def remember(
        self,
        scope: str,
        key: str,
        method: str,
        path: str,
        status: int,
        body: Any,
        request_hash: str | None = None,
    ) -> None:
        now = self.now()
        with self._lock, self._db:
            self._db.execute(
                "DELETE FROM idempotency_keys WHERE created_at < ?",
                (iso(now - IDEMPOTENCY_LIFETIME),),
            )
            self._db.execute(
                "INSERT OR REPLACE INTO idempotency_keys "
                "(scope, key, method, path, status, body, request_hash, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (scope, key, method, path, status, json.dumps(body), request_hash, iso(now)),
            )
