"""Sending a draft on the user's own tap (docs/mail-calendar.md#sending-an-email).

The agent never writes an email that leaves by itself. It may only propose to send a draft
already in the drafts folder of an account where the user turned sending on: the code reads
that draft, shows it whole on a card (From, To, Cc, Bcc, subject, text, files) and pins its
SHA-256 in the parked call. Only the user's tap on that card or poll option runs it, one
email per tap (``Tool.own_tap``): never a "yes" in words, never a standing approval, never a
plan. The draft is read again at the tap and once more when the send leaves: a single byte
changed and nothing is sent.

After the tap the send is held ``MAIL_SEND_UNDO_SECONDS`` so it can be cancelled (the card,
a chat's choice, ``hub_mail_send.py``). It then goes out over SMTP submission (587 with
STARTTLS or 465 with TLS), a copy goes to Sent unless the provider files one itself
(Gmail), and the draft goes to the trash. At most ``MAIL_SEND_PER_HOUR`` emails an hour;
each one is kept in ``DATA_DIR/mail-send.json`` for 30 days, with the accounts' switches.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import os
import re
import secrets
import smtplib
import time
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email import message_from_bytes
from email.message import EmailMessage
from email.policy import SMTP as SMTP_POLICY
from email.policy import default as default_policy
from email.utils import formatdate, getaddresses, make_msgid
from pathlib import Path
from typing import Any

from lineup_agent.config import MailAccount
from lineup_agent.i18n import Strings, strings
from lineup_agent.oauth import SignInError, Unreachable
from lineup_agent.tools.base import ToolError
from lineup_agent.tools.mail import ImapMailbox, _html_to_text, verified_tls
from lineup_agent.typed_hosts import GuardedSMTP, GuardedSMTP_SSL

log = logging.getLogger(__name__)

SEND_FILE = "mail-send.json"
ACTIVITY_DAYS = 30
HOUR = 3600
# What an approval shows whole: more is refused rather than cut.
MAX_BODY_CHARS = 2000
MAX_RECIPIENTS = 50
SMTP_TIMEOUT = 30
# The holds kept once settled, so a late cancel is told it came too late.
KEPT_HOLDS = 50
_ADDRESS = re.compile(r"[^@\s<>\"(),;:]+@[^@\s<>\"(),;:]+\.[^@\s<>\"(),;:]+")


class SendError(Exception):
    """Why an email could not leave, in one short line for the user."""


def digest_of(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _people(value: Any) -> list[tuple[str, str]]:
    return [(name, addr) for name, addr in getaddresses([str(value or "")]) if addr]


# Characters nobody sees: control and format characters (zero-width ones, bidi overrides
# that reorder a text), private and unassigned ones, line and paragraph separators.
_HIDDEN = frozenset({"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"})


def hidden_in(value: str, *, lines: bool = False) -> str | None:
    """The first character of value a reader would not see as it is, or None. A text of
    several lines (``lines``) may hold line breaks and tabs, nothing else of the kind."""
    allowed = "\n\t" if lines else ""
    return next((c for c in value if unicodedata.category(c) in _HIDDEN and c not in allowed), None)


def _refuse_hidden(what: str, value: str, *, lines: bool = False) -> str:
    """value as it is, or a refusal: what is shown is what is sent, nothing taken out."""
    if (found := hidden_in(value, lines=lines)) is not None:
        raise ToolError(
            f"This draft's {what} holds an invisible character (U+{ord(found):04X}), so what "
            "the user would approve is not what would be read: it can't be sent from here. "
            "Write it again without it, or the user sends it from their mail app."
        )
    return value


# Around each free text of an approval line (subject, file names, the text), so none of
# them can pass for another field ("Hi; to boss@example.com"). Rare in an email, unlike
# quotes or « », and refused in what they wrap.
OPEN, CLOSE = "⟦", "⟧"


def _refuse_delimiters(what: str, value: str) -> str:
    if OPEN in value or CLOSE in value:
        raise ToolError(
            f"This draft's {what} holds {OPEN} or {CLOSE}, which the approval uses to mark "
            "where it starts and ends: it can't be sent from here. Write it without them, "
            "or the user sends it from their mail app."
        )
    return value


def _quoted(value: str) -> str:
    return f"{OPEN}{value}{CLOSE}"


def _words(text: str) -> str:
    return " ".join(text.split())


def _files(message: EmailMessage) -> list[Any]:
    # A file shown as one: an inline part (a picture in an HTML body) is not.
    return [p for p in message.iter_attachments() if p.get_content_disposition() == "attachment"]


def _body(message: EmailMessage) -> str:
    """The text the user approves, refused when the draft holds anything it can't show
    whole: a part that is neither its text nor a file, an HTML version that says something
    else than the text, or a text longer than an approval shows."""
    plain = message.get_body(preferencelist=("plain",))
    html = message.get_body(preferencelist=("html",))
    shown = [p for p in (plain, html, *_files(message)) if p is not None]
    if any(
        not part.is_multipart() and all(part is not s for s in shown) for part in message.walk()
    ):
        raise ToolError(
            "This draft holds a part that can't be shown for approval (an inline picture, "
            "an event...): it can't be sent from here. The user sends it from their mail app."
        )
    if plain is None:
        raise ToolError(
            "This draft has only an HTML version, which can't be shown as it would look: it "
            "can't be sent from here. Save it as plain text, or the user sends it themselves."
        )
    # Only the line endings made one and the last line break dropped: the rest as it is.
    text = str(plain.get_content()).replace("\r\n", "\n").rstrip("\n")
    _refuse_hidden("text", text, lines=True)
    _refuse_delimiters("text", text)
    if html is not None and _words(_html_to_text(str(html.get_content()))) != _words(text):
        raise ToolError(
            "This draft's HTML version says something else than its text, so what would be "
            "approved is not what would be read: it can't be sent from here."
        )
    if len(text) > MAX_BODY_CHARS:
        raise ToolError(
            f"This draft's text is longer than {MAX_BODY_CHARS} characters, more than an "
            "approval shows whole: it can't be sent from here. The user sends it themselves."
        )
    return text


def _size(size: int) -> str:
    return f"{size} B" if size < 1024 else f"{size / 1024:.0f} KB"


def email_card(account: str, raw: bytes) -> dict[str, Any]:
    """What the user sees and approves of a draft about to be sent, and its digest: every
    recipient's bare address (a display name could pass for someone else), the whole text,
    and each file's name, type and size."""
    message = message_from_bytes(raw, policy=default_policy)
    assert isinstance(message, EmailMessage)
    to, cc, bcc = ([a for _, a in _people(message[h])] for h in ("to", "cc", "bcc"))
    recipients = [*to, *cc, *bcc]
    if not recipients:
        raise ToolError("This draft has no recipient: it can't be sent. Add one first.")
    if len(recipients) > MAX_RECIPIENTS:
        raise ToolError(
            f"This draft has more than {MAX_RECIPIENTS} recipients, more than an approval "
            "shows whole: it can't be sent from here. The user sends it from their mail app."
        )
    if bad := [a for a in recipients if not _ADDRESS.fullmatch(a) or hidden_in(a)]:
        raise ToolError(f"These recipients are not email addresses: {bad}. Fix the draft first.")
    senders = [a for _, a in _people(message["from"])]
    if len(senders) > 1 or any(not _ADDRESS.fullmatch(a) or hidden_in(a) for a in senders):
        raise ToolError(
            f"This draft's sender is not one email address: {senders}. Fix the draft first."
        )
    text = _body(message)
    files = []
    for part in _files(message):
        name = _refuse_hidden("file name", str(part.get_filename() or ""))
        data = part.get_payload(decode=True) or b""
        files.append(
            {
                "name": _refuse_delimiters("file name", name),
                "type": part.get_content_type(),
                "size": len(data),
            }
        )
    subject = _refuse_hidden("subject", str(message["subject"] or ""))
    return {
        "account": account,
        "from": _refuse_hidden("sender", str(message["from"] or "")),
        "sender": senders[0] if senders else "",
        "to": to,
        "cc": cc,
        "bcc": bcc,
        "recipients": len(set(a.casefold() for a in recipients)),
        "subject": _refuse_delimiters("subject", subject),
        "preview": text,
        "attachments": files,
        "digest": digest_of(raw),
    }


def approval_line(card: dict[str, Any], s: Strings) -> str:
    """The line a chat shows for the user's go. The account, the sender's and every
    recipient's bare address and their count come first; then the subject, each file
    (name, type, size) and the whole text (its line breaks shown as ⏎, a tab as a space),
    each between ⟦ ⟧ so none can pass for another field. Nothing cut, nothing taken out:
    the card was refused if any of it held a character nobody would see or a ⟦ ⟧."""
    what = [s.draft_to.format(to=", ".join(card["to"]))]
    if card["cc"]:
        what.append(s.draft_cc.format(cc=", ".join(card["cc"])))
    if card["bcc"]:
        what.append(s.mail_send_bcc.format(bcc=", ".join(card["bcc"])))
    what.append(s.mail_send_count.format(count=card["recipients"]))
    what.append(s.draft_subject.format(subject=_quoted(card["subject"])))
    if files := [
        f"{_quoted(a['name'])} ({a['type']}, {_size(int(a['size']))})" for a in card["attachments"]
    ]:
        what.append(s.draft_attach.format(files=", ".join(files)))
    text = str(card["preview"]).replace("\t", " ").replace("\n", " ⏎ ")
    what.append(s.draft_text.format(text=_quoted(text)))
    return s.mail_send_summary.format(
        account=card["account"], sender=card.get("sender") or "?", what="; ".join(what)
    )


def outgoing(raw: bytes, sender: str) -> tuple[bytes, bytes, list[str]]:
    """What leaves for the approved draft: its bytes without the Bcc line (its addresses
    still get it), the copy kept in Sent (with it), and every recipient. Only the date
    becomes now's, and a Message-ID is added when the draft has none."""
    message = message_from_bytes(raw, policy=default_policy)
    recipients = [addr for h in ("to", "cc", "bcc") for _, addr in _people(message[h])]
    del message["Date"]
    message["Date"] = formatdate(localtime=True)
    if not message["Message-ID"]:
        domain = sender.rpartition("@")[2] or None
        message["Message-ID"] = make_msgid(domain=domain)
    copy = message.as_bytes(policy=SMTP_POLICY)
    del message["Bcc"]
    return message.as_bytes(policy=SMTP_POLICY), copy, list(dict.fromkeys(recipients))


def _brief(value: Any) -> str:
    text = value.decode(errors="replace") if isinstance(value, bytes) else str(value)
    return " ".join(text.split())[:120]


def smtp_send(
    account: MailAccount, sender: str, recipients: list[str], data: bytes, s: Strings
) -> list[str]:
    """Submit one email; the recipients the server refused while taking the others. An
    OAuth mailbox logs in with XOAUTH2 (its access token), only once TLS is up."""
    host, port = account.smtp_server or "", account.smtp_port
    sasl: str | None = None
    if account.oauth is not None:
        try:
            sasl = account.xoauth2()
        except Unreachable as exc:
            log.info("%s: the sign-in's provider did not answer", account.name)
            raise SendError(s.mail_send_error_unreachable.format(host=f"{host}:{port}")) from exc
        except (SignInError, ValueError) as exc:
            log.info("%s: no access token to send (%s)", account.name, type(exc).__name__)
            raise SendError(s.mail_send_error_sign_in) from exc
    else:
        login = account.smtp_username or account.username
        secret = account.smtp_password or account.password
        password = secret.get_secret_value() if secret is not None else ""
    context = verified_tls()
    # A server typed in the app: checked again at this connection (typed_hosts.py).
    plain, wrapped = (
        (GuardedSMTP, GuardedSMTP_SSL) if account.guarded else (smtplib.SMTP, smtplib.SMTP_SSL)
    )
    try:
        if port == 465:
            client: smtplib.SMTP = wrapped(host, port, timeout=SMTP_TIMEOUT, context=context)
        else:
            client = plain(host, port, timeout=SMTP_TIMEOUT)
        with client:
            if port != 465:
                client.ehlo()
                if not client.has_extn("starttls"):
                    raise SendError(s.mail_send_error_no_tls.format(host=host))
                client.starttls(context=context)
                client.ehlo()
            if sasl is not None:
                # On a refused token the server sends a 334 challenge: an empty answer ends
                # the exchange with its 535.
                client.auth("XOAUTH2", lambda challenge=None: sasl if challenge is None else "")
            else:
                client.login(login, password)
            refused = client.sendmail(sender, recipients, data)
    except SendError:
        raise
    except smtplib.SMTPAuthenticationError as exc:
        login_refused = s.mail_send_error_sign_in if sasl is not None else s.mail_send_error_login
        raise SendError(login_refused) from exc
    except smtplib.SMTPRecipientsRefused as exc:
        who = ", ".join(sorted(exc.recipients))
        raise SendError(s.mail_send_error_recipients.format(who=who)) from exc
    except smtplib.SMTPSenderRefused as exc:
        raise SendError(s.mail_send_error_sender.format(sender=sender)) from exc
    except smtplib.SMTPDataError as exc:
        reason = f"{exc.smtp_code} {_brief(exc.smtp_error)}"
        raise SendError(s.mail_send_error_refused.format(reason=reason)) from exc
    except (smtplib.SMTPException, OSError) as exc:
        log.info("%s: SMTP %s:%d failed: %s", account.name, host, port, _brief(exc))
        raise SendError(s.mail_send_error_unreachable.format(host=f"{host}:{port}")) from exc
    return sorted(refused)


@dataclass
class Hold:
    """One send between the user's tap and its end: held, sending, then sent, failed or
    cancelled. ``card_ref`` and ``number`` find its card in the chat it was approved in."""

    id: str
    entry: dict[str, Any]
    mailbox: ImapMailbox
    uid: str
    digest: str
    until: float
    conversation: str
    card_ref: str = ""
    number: int = 0
    state: str = "held"
    error: str = ""
    # The chat's choice that can still cancel it (WhatsApp, Telegram).
    choice: str = ""
    cancelled: asyncio.Event = field(default_factory=asyncio.Event)
    released: asyncio.Event = field(default_factory=asyncio.Event)

    @property
    def subject(self) -> str:
        return str(self.entry.get("subject") or "")

    @property
    def to(self) -> str:
        return ", ".join(self.entry.get("to") or []) or "?"

    @property
    def settled(self) -> bool:
        return self.state in ("sent", "failed", "cancelled")


Listener = Callable[[Hold], Awaitable[None]]
Smtp = Callable[[MailAccount, str, list[str], bytes, Strings], list[str]]


def _iso(moment: float) -> str:
    when = datetime.fromtimestamp(moment, UTC).replace(microsecond=0)
    return when.isoformat().replace("+00:00", "Z")


class MailOutbox:
    """The sends: the accounts' switches, the hourly limit, the holds and their activity."""

    def __init__(
        self,
        path: Path,
        mailboxes: list[ImapMailbox],
        *,
        per_hour: int = 10,
        undo_seconds: int = 10,
        enabled: bool = True,
        language: str = "en",
        clock: Callable[[], float] = time.time,
        smtp: Smtp = smtp_send,
    ) -> None:
        self._path = path
        self.mailboxes = list(mailboxes)
        self.per_hour = per_hour
        self.undo_seconds = undo_seconds
        self._enabled = enabled
        self._s = strings(language)
        self._clock = clock
        self._smtp = smtp
        self.holds: dict[str, Hold] = {}
        self.listeners: list[Listener] = []
        self._tasks: set[asyncio.Task[None]] = set()
        self._data = self._load()

    @property
    def enabled(self) -> bool:
        """The app's switch of the whole feature (hub_features.py, main.live_switches)."""
        return self._enabled

    @enabled.setter
    def enabled(self, on: bool) -> None:
        self._enabled = on
        if not on:
            self._cancel_held(lambda hold: True)

    def _cancel_held(self, which: Callable[[Hold], bool]) -> None:
        for hold in self.holds.values():
            if hold.state == "held" and which(hold):
                hold.cancelled.set()

    def may_leave(self, mailbox: ImapMailbox) -> bool:
        """Whether a send of this account may still go out now: the feature and the
        account's switch on, the account still set up."""
        return self._enabled and mailbox in self.mailboxes and self.is_on(mailbox)

    # --- What is kept ------------------------------------------------------------------

    def _load(self) -> dict[str, Any]:
        try:
            data = json.loads(self._path.read_text())
        except (OSError, ValueError):
            data = {}
        switches = data.get("switches") if isinstance(data, dict) else None
        sends = data.get("sends") if isinstance(data, dict) else None
        kept = [e for e in (sends or []) if isinstance(e, dict) and "ts" in e]
        # Left unsettled by a stop: a held email never left; one leaving may have.
        for entry in kept:
            if entry.get("status") == "held":
                entry["status"] = "cancelled"
            elif entry.get("status") == "sending":
                entry.update(status="failed", error=self._s.mail_send_error_unknown)
        return {
            "switches": {k: v for k, v in (switches or {}).items() if isinstance(v, bool)},
            "sends": kept,
        }

    def _save(self) -> None:
        cutoff = self._clock() - ACTIVITY_DAYS * 86400
        self._data["sends"] = [e for e in self._data["sends"] if e["ts"] >= cutoff]
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, ensure_ascii=False))
        os.chmod(tmp, 0o600)
        tmp.replace(self._path)

    # --- The accounts ------------------------------------------------------------------

    def mailbox(self, name: str) -> ImapMailbox | None:
        return next((m for m in self.mailboxes if m.name.casefold() == name.casefold()), None)

    def why_not(self, mailbox: ImapMailbox) -> str | None:
        """Why this account can't send whatever its switch says, or None."""
        if not mailbox.writable:
            return self._s.mail_send_why_write
        if mailbox.account.oauth is not None and not mailbox.account.oauth_sends:
            return self._s.mail_send_why_oauth
        if mailbox.account.smtp_server is None:
            return self._s.mail_send_why_smtp
        return None

    def is_on(self, mailbox: ImapMailbox) -> bool:
        switched = self._data["switches"].get(mailbox.name, mailbox.account.send)
        return bool(switched) and self.why_not(mailbox) is None

    def account_json(self, mailbox: ImapMailbox) -> dict[str, Any]:
        why = self.why_not(mailbox)
        return {
            "name": mailbox.name,
            "address": mailbox.address,
            "can_send": why is None,
            "send": self.is_on(mailbox),
            "why": why,
        }

    def accounts(self) -> list[dict[str, Any]]:
        return [self.account_json(m) for m in self.mailboxes]

    def switch(self, mailbox: ImapMailbox, on: bool) -> dict[str, Any]:
        """Turn sending on or off for one account; ValueError when it can't send."""
        if on and (why := self.why_not(mailbox)) is not None:
            raise ValueError(why)
        self._data["switches"][mailbox.name] = on
        self._save()
        if not on:
            self._cancel_held(lambda hold: hold.mailbox is mailbox)
        log.info("Sending %s for the mailbox %s", "on" if on else "off", mailbox.name)
        return self.account_json(mailbox)

    def sent_last_hour(self) -> int:
        since = self._clock() - HOUR
        return sum(
            1
            for e in self._data["sends"]
            if e["ts"] >= since and e.get("status") in ("held", "sending", "sent")
        )

    def check(self, mailbox: ImapMailbox) -> None:
        """What refuses a send before it is shown or held: the feature or the account off,
        or the hour's sends all used."""
        if not self.enabled:
            raise ToolError("Sending emails is turned off in the Lineup app: save a draft.")
        if not self.is_on(mailbox):
            raise ToolError(
                f"Sending is off for the mailbox {mailbox.name}: save a draft instead. The "
                "user may turn it on in the Lineup app (Settings, Sending emails)."
            )
        if self.sent_last_hour() >= self.per_hour:
            raise ToolError(
                f"{self.per_hour} emails were already sent in the last hour, the most allowed: "
                "keep it as a draft and tell the user."
            )

    # --- Holds and sends ---------------------------------------------------------------

    async def hold(
        self,
        mailbox: ImapMailbox,
        uid: str,
        card: dict[str, Any],
        *,
        conversation: str,
        card_ref: str = "",
        number: int = 0,
    ) -> Hold:
        """Start a send the user just tapped: held for the undo window, then sent."""
        self.check(mailbox)
        now = self._clock()
        entry = {
            "id": "s_" + secrets.token_hex(5),
            "ts": now,
            "account": mailbox.name,
            "from": card.get("from", ""),
            "to": list(card.get("to") or []),
            "cc": list(card.get("cc") or []),
            "bcc": list(card.get("bcc") or []),
            "subject": card.get("subject", ""),
            "attachments": [a.get("name", "") for a in card.get("attachments") or []],
            "status": "held",
            "error": None,
            "sent_copy": None,
            "draft": None,
        }
        self._data["sends"].append(entry)
        self._save()
        hold = Hold(
            id="h_" + secrets.token_hex(6),
            entry=entry,
            mailbox=mailbox,
            uid=uid,
            digest=card["digest"],
            until=now + self.undo_seconds,
            conversation=conversation,
            card_ref=card_ref,
            number=number,
        )
        self.holds[hold.id] = hold
        log.info("Mail send %s held for %d s (%s)", entry["id"], self.undo_seconds, mailbox.name)
        await self._tell(hold)
        task = asyncio.create_task(self._run(hold))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return hold

    def cancel(self, hold_id: str) -> Hold | None:
        """Cancel a held send; the hold as it stands (too late once it is sending)."""
        hold = self.holds.get(hold_id)
        if hold is not None and hold.state == "held":
            hold.cancelled.set()
        return hold

    def release(self, hold_id: str) -> Hold | None:
        """Send a held email now rather than at the end of its window."""
        hold = self.holds.get(hold_id)
        if hold is not None and hold.state == "held":
            hold.released.set()
        return hold

    def by_choice(self, matches: Callable[[str], bool]) -> Hold | None:
        return next((h for h in self.holds.values() if h.choice and matches(h.choice)), None)

    async def _wait(self, hold: Hold) -> None:
        left = hold.until - self._clock()
        if left <= 0:
            return
        waits = [asyncio.create_task(e.wait()) for e in (hold.cancelled, hold.released)]
        try:
            await asyncio.wait(waits, timeout=left, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for waiting in waits:
                waiting.cancel()

    async def _run(self, hold: Hold) -> None:
        s = self._s
        try:
            await self._wait(hold)
            mailbox = hold.mailbox
            if hold.cancelled.is_set() or not self.may_leave(mailbox):
                await self._settle(hold, "cancelled")
                return
            raw = await mailbox.draft(hold.uid)
            if digest_of(raw) != hold.digest:
                await self._settle(hold, "failed", s.mail_send_changed)
                return
            data, copy, recipients = outgoing(raw, mailbox.address)
            # Checked again with nothing awaited before the send starts: a cancel or a
            # switch turned off while the draft was read still stops it.
            if hold.cancelled.is_set() or not self.may_leave(mailbox):
                await self._settle(hold, "cancelled")
                return
            hold.state = "sending"
            hold.entry["status"] = "sending"
            refused = await asyncio.to_thread(
                self._smtp, mailbox.account, mailbox.address, recipients, data, s
            )
            after = await mailbox.after_send(hold.uid, copy, hold.digest)
            hold.entry.update(after, refused=refused)
            await self._settle(hold, "sent")
        except (SendError, ToolError) as exc:
            await self._settle(hold, "failed", str(exc))
        except asyncio.CancelledError:
            # The server stops: a held email is not sent; one already leaving may have.
            stopped = "cancelled" if hold.state == "held" else "failed"
            await self._settle(
                hold, stopped, "" if stopped == "cancelled" else s.mail_send_error_unknown
            )
            raise
        except Exception:
            log.exception("Mail send %s failed", hold.entry["id"])
            await self._settle(hold, "failed", s.mail_send_error_unknown)

    async def _settle(self, hold: Hold, state: str, error: str = "") -> None:
        hold.state, hold.error = state, error
        hold.entry.update(status=state, error=error or None)
        try:
            self._save()
        except OSError:
            log.warning("Could not keep the mail send %s", hold.entry["id"], exc_info=True)
        log.info("Mail send %s %s%s", hold.entry["id"], state, f": {error}" if error else "")
        settled = [h for h in self.holds.values() if h.settled]
        for old in settled[: max(0, len(settled) - KEPT_HOLDS)]:
            self.holds.pop(old.id, None)
        await self._tell(hold)

    async def _tell(self, hold: Hold) -> None:
        for listener in list(self.listeners):
            try:
                await listener(hold)
            except Exception:
                log.warning("Could not tell of the mail send %s", hold.entry["id"], exc_info=True)

    def note(self, hold: Hold) -> str:
        """The line a card shows for where the send stands."""
        s = self._s
        if hold.state == "sent":
            return s.mail_send_sent_note
        if hold.state == "cancelled":
            return s.mail_send_cancelled_note
        if hold.state == "failed":
            return hold.error
        if hold.until > self._clock():
            return s.mail_send_held.format(seconds=round(hold.until - self._clock()))
        return s.mail_send_now

    def line(self, hold: Hold) -> str:
        """What a chat is told once the send settled."""
        s = self._s
        if hold.state == "sent":
            return s.mail_send_sent.format(subject=hold.subject, to=hold.to)
        if hold.state == "cancelled":
            return s.mail_send_cancelled.format(subject=hold.subject)
        return s.mail_send_failed.format(subject=hold.subject, error=hold.error)

    def activity(self) -> list[dict[str, Any]]:
        keys = ("id", "account", "from", "to", "cc", "bcc", "subject", "attachments")
        found = [
            {
                **{k: e.get(k) for k in keys},
                "at": _iso(e["ts"]),
                "status": e.get("status"),
                "error": e.get("error"),
                "sent_copy": e.get("sent_copy"),
                "draft": e.get("draft"),
            }
            for e in self._data["sends"]
        ]
        return sorted(found, key=lambda e: e["at"], reverse=True)

    async def aclose(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        with contextlib.suppress(Exception):
            await asyncio.gather(*self._tasks, return_exceptions=True)
        # A send whose task never started is settled here.
        for hold in [h for h in self.holds.values() if not h.settled]:
            failed = hold.state == "sending"
            error = self._s.mail_send_error_unknown if failed else ""
            await self._settle(hold, "failed" if failed else "cancelled", error)
