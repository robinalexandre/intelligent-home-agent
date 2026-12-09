"""send_email_draft: the one tool that sends an email, and only a draft, on the user's own
tap on that exact email (mail_send.py, docs/mail-calendar.md#sending-an-email)."""

from __future__ import annotations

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
        cards[found["digest"]] = (time.monotonic(), found)
        for old in [d for d, (at, _) in cards.items() if time.monotonic() - at > _CARD_SECONDS]:
            cards.pop(old, None)
        return found

    async def describe(args: dict[str, Any]) -> str:
        # The line of the very card pinned in the arguments, never of a later version.
        pinned = str(args.get(PINNED_DIGEST) or "")
        kept = cards.get(pinned)
        found = kept[1] if kept else await card(args)
        if pinned and found["digest"] != pinned:
            raise ToolError(s.mail_send_changed)
        return mail_send.approval_line(found, s)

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
