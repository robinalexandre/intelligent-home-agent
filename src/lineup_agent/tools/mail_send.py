"""send_email_draft: the one tool that sends an email, and only a draft, on the user's own
tap on that exact email (mail_send.py, docs/mail-calendar.md#sending-an-email)."""

from __future__ import annotations

import re
import time
from typing import TYPE_CHECKING, Any

# The module, not its names: it imports the tools package, which imports this one.
from lineup_agent import mail_send
from lineup_agent.i18n import strings
from lineup_agent.tools.base import PINNED_DIGEST, Tool, ToolContext, ToolError
from lineup_agent.tools.mail import ImapMailbox, draft_id

if TYPE_CHECKING:
    from lineup_agent.mail_send import MailOutbox

# A card read when the call was parked serves its one line too, for that long.
_CARD_SECONDS = 60


def _plain(value: Any, length: int) -> str:
    # Written by others: it can't pass for the end of the line the user approves.
    return re.sub(r"[«»‹›\"“”]", "", " ".join(str(value or "").split()))[:length]


def build_mail_send_tools(outbox: MailOutbox | None, language: str = "en") -> list[Tool]:
    """Nothing without an account that may send (write access and an SMTP server)."""
    if outbox is None:
        return []
    sending = [m for m in outbox.mailboxes if outbox.why_not(m) is None]
    if not sending:
        return []
    s = strings(language)
    cards: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}

    def account(value: Any) -> ImapMailbox:
        mailbox = outbox.mailbox(str(value or ""))
        if mailbox is None or mailbox not in sending:
            raise ToolError(
                f"Unknown account {value}. Accounts that may send: {[m.name for m in sending]}"
            )
        return mailbox

    def vet(args: dict[str, Any], _ctx: ToolContext) -> None:
        mailbox = account(args.get("account"))
        draft_id(args.get("id"))
        outbox.check(mailbox)

    async def card(args: dict[str, Any]) -> dict[str, Any]:
        mailbox = account(args.get("account"))
        uid = draft_id(args.get("id"))
        found = mail_send.email_card(mailbox.name, await mailbox.draft(uid))
        cards[(mailbox.name, uid)] = (time.monotonic(), found)
        return found

    async def describe(args: dict[str, Any]) -> str:
        mailbox = account(args.get("account"))
        uid = draft_id(args.get("id"))
        kept = cards.get((mailbox.name, uid))
        found = kept[1] if kept and time.monotonic() - kept[0] < _CARD_SECONDS else None
        if found is None:
            found = await card(args)
        what = [s.draft_to.format(to=_plain(", ".join(found["to"]), 300) or "—")]
        if found["cc"]:
            what.append(s.draft_cc.format(cc=_plain(", ".join(found["cc"]), 300)))
        if found["bcc"]:
            what.append(s.mail_send_bcc.format(bcc=_plain(", ".join(found["bcc"]), 300)))
        what.append(s.draft_subject.format(subject=_plain(found["subject"], 120)))
        text = _plain(found["preview"], 400)
        what.append(s.draft_text.format(text=f"{text[:150]}{'…' if len(text) > 150 else ''}"))
        if files := [_plain(a["name"], 100) for a in found["attachments"]]:
            what.append(s.draft_attach.format(files=", ".join(files)))
        return s.mail_send_summary.format(
            account=mailbox.name, sender=_plain(found["from"], 160), what="; ".join(what)
        )

    async def send_email_draft(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        if not (ctx.approving and ctx.tapped):
            raise ToolError("An email is sent only on the user's own tap on its card.")
        mailbox = account(args.get("account"))
        uid = draft_id(args.get("id"))
        raw = await mailbox.draft(uid)
        if mail_send.digest_of(raw) != args.get(PINNED_DIGEST):
            raise ToolError(s.mail_send_changed)
        proposal = ctx.proposal
        hold = await outbox.hold(
            mailbox,
            uid,
            mail_send.email_card(mailbox.name, raw),
            conversation=ctx.conversation.id,
            card_ref=str(getattr(proposal, "poll_id", "") or ""),
            number=int(getattr(proposal, "number", 0) or 0),
        )
        return {"status": "sending", "hold": hold.id, "note": outbox.note(hold)}

    names = ", ".join(m.name for m in sending)
    return [
        Tool(
            name="send_email_draft",
            description=(
                "Send one of the user's drafts (account and id from list_email_drafts) exactly "
                "as it is in their drafts folder, only when the user asked to send that "
                "email. It never runs by itself: the user sees the whole email (from, to, cc, "
                "bcc, subject, text, files) and sends it with their own tap; a change to the "
                "draft afterwards stops it. Save or update the draft first, then call this. "
                f"Accounts that may send: {names}."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "account": {"type": "string"},
                    "id": {
                        "type": "string",
                        "description": "The draft's id from list_email_drafts.",
                    },
                },
                "required": ["account", "id"],
            },
            handler=send_email_draft,
            needs_clean_turn=True,
            needs_user_request=True,
            proposable=True,
            always_propose=True,
            own_tap=True,
            card=card,
            vet=vet,
            describe=describe,
        )
    ]
