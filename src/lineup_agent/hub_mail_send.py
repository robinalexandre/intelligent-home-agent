"""Sending emails, in the Lineup app (docs/hub-api.md §27, over mail_send.py): each
mailbox's switch, the sends of the last 30 days, and the cancel of a send still held after
the user's tap. The tap itself is the chat's approval of the email's card (§20).

An app that finds no ``mail_send`` in ``GET /about`` (an older server, no mailbox that can
send, or the user turned it off) shows none of it; an older app never calls these routes.
"""

from __future__ import annotations

import logging
import re

from fastapi import APIRouter, Request, Response

from lineup_agent.hub import ROUTE, AppDevice, HubError, invalid, not_found, read_json, respond
from lineup_agent.mail_send import MailOutbox

log = logging.getLogger(__name__)

router = APIRouter(prefix=ROUTE, include_in_schema=False)

_HOLD_ID = re.compile(r"\Ah_[0-9a-f]{12}\Z")


def _outbox(request: Request, *, even_off: bool = False) -> MailOutbox:
    found: MailOutbox | None = getattr(request.app.state, "mail_outbox", None)
    if found is None or not (found.enabled or even_off):
        raise not_found("Sending emails needs a mailbox with write access and an SMTP server.")
    return found


@router.get("/mail/send/accounts")
async def send_accounts(request: Request, _me: AppDevice) -> Response:
    outbox = _outbox(request)
    return respond(
        request,
        {
            "accounts": outbox.accounts(),
            "per_hour": outbox.per_hour,
            "undo_seconds": outbox.undo_seconds,
        },
    )


@router.put("/mail/send/accounts/{name}")
async def switch_send(name: str, request: Request, me: AppDevice) -> Response:
    outbox = _outbox(request)
    body = await read_json(request)
    if set(body) - {"send"}:
        raise invalid(sorted(set(body) - {"send"})[0], "The body holds send only.")
    on = body.get("send")
    if not isinstance(on, bool):
        raise invalid("send", "send must be true or false.")
    mailbox = outbox.mailbox(name)
    if mailbox is None:
        raise not_found("No such mailbox.")
    try:
        account = outbox.switch(mailbox, on)
    except ValueError as exc:
        raise HubError(409, "cannot_send", str(exc)) from exc
    log.info("Sending %s for %s by %s", "on" if on else "off", mailbox.name, me.id)
    return respond(request, {"account": account})


@router.get("/mail/send/activity")
async def send_activity(request: Request, _me: AppDevice) -> Response:
    return respond(request, {"days": 30, "sends": _outbox(request).activity()})


@router.post("/mail/send/holds/{hold_id}/cancel")
async def cancel_send(hold_id: str, request: Request, me: AppDevice) -> Response:
    # A cancel always answers: turning sending off must never keep one from stopping.
    outbox = _outbox(request, even_off=True)
    hold = outbox.cancel(hold_id) if _HOLD_ID.fullmatch(hold_id) else None
    if hold is None:
        raise not_found("No such send (or one from before a restart).")
    if hold.state != "held":
        raise HubError(409, "too_late", f"This email is {hold.state} already.")
    log.info("Mail send %s cancelled by %s", hold.entry["id"], me.id)
    return respond(request, {"hold": {"id": hold.id, "state": "cancelled"}})
