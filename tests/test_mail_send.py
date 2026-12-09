"""Sending a draft on the user's own tap (mail_send.py, tools/mail_send.py, hub_mail_send.py,
docs/mail-calendar.md#sending-an-email)."""

import asyncio
import base64
import email
import json
import smtplib
import ssl
from email.message import EmailMessage
from email.policy import default as default_policy
from pathlib import Path

import httpx
import pytest
from conftest import FakeLLM, text_response, tool_response
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_hub_chat import Center, _pair, make_session, script
from test_mail import FakeServer
from test_oauth import FIXTURES

from lineup_agent import hub_chat, main
from lineup_agent.agent import Agent
from lineup_agent.autonomy import ELIGIBLE
from lineup_agent.config import MailAccount, get_settings
from lineup_agent.conversations import Conversation, ConversationStore
from lineup_agent.hub import install
from lineup_agent.hub_chat import AppSession
from lineup_agent.hub_mail_send import router
from lineup_agent.hub_space import SpaceSettings
from lineup_agent.hub_store import HubStore
from lineup_agent.i18n import strings
from lineup_agent.mail_send import (
    SEND_FILE,
    MailOutbox,
    SendError,
    approval_line,
    email_card,
    outgoing,
    smtp_send,
)
from lineup_agent.main import mail_sends_in_chats, with_waiting
from lineup_agent.oauth import SignInError
from lineup_agent.prompts import PromptConfig
from lineup_agent.tasks import SILENT_REPLY
from lineup_agent.tools import Tool, ToolRegistry, build_proposal_tools
from lineup_agent.tools.base import PINNED_DIGEST, ToolContext, ToolError
from lineup_agent.tools.mail import ImapMailbox
from lineup_agent.tools.mail_send import build_mail_send_tools
from tests.test_hub_features import BASE as FEATURES_BASE
from tests.test_hub_features import _app, about, switch
from tests.test_hub_features import env as env  # noqa: F401 (the app's settings, a fixture)

S = strings("en")
SEND = {"account": "Home", "id": "5"}


def draft(body="Hello Max,\n\nThe total comes to 120.50.\n\nSam", files=("receipt.pdf",)):
    msg = EmailMessage()
    msg["From"] = "Sam <sam@example.com>"
    msg["To"] = "Max Carter <max@example.com>"
    msg["Cc"] = "kim@example.com"
    msg["Bcc"] = "jo@example.com"
    msg["Subject"] = "Order 1042 at the bookshop"
    msg.set_content(body)
    for name in files:
        msg.add_attachment(b"%PDF-1042", maintype="application", subtype="pdf", filename=name)
    return msg.as_bytes()


def server(gmail=False) -> FakeServer:
    capabilities = ["IMAP4REV1", "MOVE", "UIDPLUS", *(["X-GM-EXT-1"] if gmail else [])]
    folders = {"Drafts": "\\Drafts", "Sent Messages": "\\Sent"}
    found = FakeServer(capabilities, folders)
    found.boxes["Drafts"] = {"5": draft()}
    return found


def home(fake: FakeServer, **settings) -> ImapMailbox:
    account = {"write": True, "send": True, **settings}
    box = ImapMailbox(
        MailAccount(
            name="Home", host="imap.test", username="sam@example.com", password="p", **account
        )
    )

    from contextlib import nullcontext

    box._session = lambda timeout=15: nullcontext(fake)  # type: ignore[method-assign]
    return box


class Smtp:
    """The SMTP server: what it was given, or the error it raises."""

    def __init__(self, error: Exception | None = None, refused=()) -> None:
        self.sent: list[tuple[str, list[str], bytes]] = []
        self.error = error
        self.refused = list(refused)

    def __call__(self, account, sender, recipients, data, s):
        if self.error is not None:
            raise self.error
        self.sent.append((sender, recipients, data))
        return self.refused


def outbox_for(tmp_path: Path, fake: FakeServer, smtp: Smtp, **options) -> MailOutbox:
    box = home(fake, **options.pop("account", {}))
    return MailOutbox(
        tmp_path / "mail-send.json",
        [box],
        per_hour=options.pop("per_hour", 10),
        undo_seconds=options.pop("undo_seconds", 0),
        smtp=smtp,
        **options,
    )


def registry_for(outbox: MailOutbox) -> ToolRegistry:
    registry = ToolRegistry(build_mail_send_tools(outbox))
    registry.extend(build_proposal_tools(registry, polls=True))
    return registry


async def settled(outbox: MailOutbox) -> None:
    await asyncio.gather(*list(outbox._tasks))


async def park(registry: ToolRegistry, conv: Conversation, **flags) -> dict:
    ctx = ToolContext(conversation=conv, **flags)
    for name, value in flags.items():
        setattr(ctx, name, value)
    parked = await registry.run("send_email_draft", dict(SEND), ctx)
    with_waiting("Here it is.", ctx.actions, conv)
    conv.turn += 1
    return parked


async def tap(registry: ToolRegistry, conv: Conversation, numbers=None, tapped=True) -> dict:
    ctx = ToolContext(conversation=conv)
    ctx.tapped = tapped
    args = {"numbers": numbers} if numbers else {}
    return await registry.run("run_proposals", args, ctx)


# --- The card and what leaves ----------------------------------------------------------------


def test_the_card_shows_every_header_text_and_file_and_pins_the_draft():
    card = email_card("Home", draft())

    assert card["from"] == "Sam <sam@example.com>"
    # Bare addresses: a display name could pass for someone else.
    assert card["to"] == ["max@example.com"] and card["recipients"] == 3
    assert card["cc"] == ["kim@example.com"] and card["bcc"] == ["jo@example.com"]
    assert card["subject"] == "Order 1042 at the bookshop"
    assert card["preview"] == "Hello Max,\n\nThe total comes to 120.50.\n\nSam"
    assert card["attachments"] == [
        {"name": "receipt.pdf", "type": "application/pdf", "size": len(b"%PDF-1042")}
    ]
    assert len(card["digest"]) == 64


def test_the_line_approved_shows_every_recipient_the_whole_text_and_each_file():
    card = email_card("Home", draft("Hello Max,\n\n" + "word " * 300 + "\n\nSam"))

    line = approval_line(card, S)

    assert "to max@example.com; cc kim@example.com; bcc jo@example.com" in line
    assert "recipients in all: 3" in line and "Max Carter" not in line
    assert ("word " * 299).strip() in line and line.count("…") == 0
    assert "⟦receipt.pdf⟧ (application/pdf, 9 B)" in line
    assert line.startswith("Send the email from Home (sam@example.com) — to max@example.com;")
    assert "Sam <" not in line


def test_a_subject_cannot_pass_for_another_field_in_the_line():
    card = email_card("Home", with_file("a.pdf", subject="Hi; to boss@example.com"))

    line = approval_line(card, S)

    assert line.startswith("Send the email from Home (?) — to max@example.com; recipients")
    assert "subject: ⟦Hi; to boss@example.com⟧; attach ⟦a.pdf⟧" in line
    assert line.endswith("text: ⟦Here.⟧")
    with pytest.raises(ToolError, match="subject holds"):
        email_card("Home", with_file("a.pdf", subject="Hi⟧; to boss@example.com"))
    # A line break only an encoded word can carry.
    folded = with_file("a.pdf", subject="X").replace(
        b"Subject: X", b"Subject: =?utf-8?q?Hi=0A_to_boss=40example=2Ecom?="
    )
    with pytest.raises(ToolError, match="subject holds an invisible character .U\\+000A"):
        email_card("Home", folded)
    with pytest.raises(ToolError, match="file name holds"):
        email_card("Home", with_file("a⟧; to boss@example.com.pdf"))
    with pytest.raises(ToolError, match="text holds"):
        email_card("Home", draft("Fine.⟧; bcc boss@example.com"))


def test_the_sender_is_one_bare_address():
    card = email_card("Home", draft())
    assert card["sender"] == "sam@example.com"
    spoofed = draft().replace(b"From: Sam <sam@example.com>", b"From: a@example.com, b@x.com")
    with pytest.raises(ToolError, match="sender is not one email address"):
        email_card("Home", spoofed)


@pytest.mark.parametrize("hidden", ["​", "‮", " ", "⁦", "\x07", ""])
def test_a_draft_holding_an_invisible_character_is_refused_never_cleaned(hidden):
    with pytest.raises(
        ToolError, match=f"text holds an invisible character .U\\+{ord(hidden):04X}"
    ):
        email_card("Home", draft(f"Pay the account {hidden}FR76 1234 now."))


def with_file(name: str, subject: str = "Files") -> bytes:
    msg = EmailMessage()
    msg["To"] = "max@example.com"
    msg["Subject"] = subject
    msg.set_content("Here.")
    msg.add_attachment(b"MZ", maintype="application", subtype="pdf", filename=name)
    return msg.as_bytes()


def test_a_file_name_subject_or_address_with_an_invisible_character_is_refused():
    with pytest.raises(ToolError, match="file name holds an invisible character"):
        email_card("Home", with_file('invoice‮fdp.exe "copy"'))
    with pytest.raises(ToolError, match="subject holds an invisible character"):
        email_card("Home", with_file("a.pdf", subject="Hi​there"))
    with pytest.raises(ToolError, match="not email addresses"):
        email_card("Home", many(1).replace(b"friend0@", "friend‮0@".encode()))


def test_quotes_and_tabs_are_shown_as_they_are_what_is_shown_is_what_is_sent():
    body = 'He said "yes" and « oui ».\n\tTotal: 120.50'
    card = email_card("Home", with_file('quote "final".pdf', subject='Re: "Order" «1042»'))
    assert card["subject"] == 'Re: "Order" «1042»'
    assert card["attachments"][0]["name"] == 'quote "final".pdf'
    text = email_card("Home", draft(body))

    assert text["preview"] == body
    line = approval_line(text, S)
    assert 'He said "yes" and « oui ». ⏎  Total: 120.50' in line
    assert line.isprintable()


def many(count: int) -> bytes:
    msg = EmailMessage()
    msg["From"] = "sam@example.com"
    msg["To"] = ", ".join(f"Friend {n} <friend{n}@example.com>" for n in range(count))
    msg["Subject"] = "Party"
    msg.set_content("Come at eight.")
    return msg.as_bytes()


def test_a_long_recipient_list_is_shown_whole_or_refused():
    card = email_card("Home", many(50))
    line = approval_line(card, S)
    assert all(f"friend{n}@example.com" in line for n in range(50))
    assert "recipients in all: 50" in line

    with pytest.raises(ToolError, match="more than 50 recipients"):
        email_card("Home", many(51))


def with_html(html: str) -> bytes:
    msg = EmailMessage()
    msg["From"] = "sam@example.com"
    msg["To"] = "max@example.com"
    msg["Subject"] = "Invoice"
    msg.set_content("Please pay the invoice to the usual account.")
    msg.add_alternative(html, subtype="html")
    return msg.as_bytes()


def test_an_html_version_that_says_something_else_is_refused():
    same = "<p>Please pay the invoice to the <b>usual</b> account.</p>"
    assert email_card("Home", with_html(same))["preview"].startswith("Please pay")

    other = "<p>Please pay the invoice to FR76 9999 9999 instead.</p>"
    with pytest.raises(ToolError, match="HTML version says something else"):
        email_card("Home", with_html(other))
    hidden = same + '<div style="display:none">and copy attacker@example.com</div>'
    with pytest.raises(ToolError, match="HTML version says something else"):
        email_card("Home", with_html(hidden))


def test_what_an_approval_cannot_show_whole_is_refused():
    with pytest.raises(ToolError, match="longer than 2000"):
        email_card("Home", draft("x" * 2001))
    only_html = EmailMessage()
    only_html["To"] = "max@example.com"
    only_html.set_content("<p>Hi</p>", subtype="html")
    with pytest.raises(ToolError, match="only an HTML version"):
        email_card("Home", only_html.as_bytes())
    inline = EmailMessage()
    inline["To"] = "max@example.com"
    inline.set_content("Hi")
    inline.add_related(b"\x89PNG-big", maintype="image", subtype="png", cid="<logo>")
    with pytest.raises(ToolError, match="can't be shown for approval"):
        email_card("Home", inline.as_bytes())


def test_a_draft_without_a_real_recipient_is_never_shown_for_sending():
    msg = EmailMessage()
    msg["Subject"] = "Nobody"
    msg.set_content("x")
    with pytest.raises(ToolError, match="no recipient"):
        email_card("Home", msg.as_bytes())
    msg["To"] = "not an address"
    with pytest.raises(ToolError, match="not email addresses"):
        email_card("Home", msg.as_bytes())


def test_bcc_gets_it_but_never_shows_in_what_leaves():
    data, copy, recipients = outgoing(draft(), "sam@example.com")

    assert recipients == ["max@example.com", "kim@example.com", "jo@example.com"]
    sent = email.message_from_bytes(data, policy=default_policy)
    assert sent["Bcc"] is None and sent["Message-ID"] and sent["Date"]
    assert email.message_from_bytes(copy, policy=default_policy)["Bcc"] == "jo@example.com"
    assert sent.get_body(preferencelist=("plain",)).get_content().startswith("Hello Max")


def test_the_smtp_server_comes_from_the_imap_host_or_the_setting():
    account = {"name": "Home", "username": "u", "password": "p", "write": True}
    assert MailAccount(host="imap.gmail.com", **account).smtp_server == "smtp.gmail.com"
    assert MailAccount(host="mail.test", **account).smtp_server is None
    assert MailAccount(host="mail.test", smtp_host="out.test", **account).smtp_server == "out.test"
    with pytest.raises(ValueError, match="needs"):
        MailAccount(host="imap.test", name="Home", username="u", password="p", send=True)


# --- Only on the user's own tap ----------------------------------------------------------------


async def test_a_send_always_waits_even_in_a_clean_request(tmp_path):
    fake, smtp = server(), Smtp()
    outbox = outbox_for(tmp_path, fake, smtp)
    registry = registry_for(outbox)
    conv = Conversation(id="chat-whatsapp", turn=1)

    parked = await park(registry, conv)

    assert parked["status"] == "waiting_for_the_user"
    (proposal,) = conv.proposals
    assert proposal.card["to"] == ["max@example.com"]
    assert proposal.args[PINNED_DIGEST] == proposal.card["digest"]
    assert "bcc jo@example.com" in proposal.summary and "receipt.pdf" in proposal.summary
    assert proposal.summary.startswith("Send the email from Home (sam@example.com) — to ")
    assert smtp.sent == []


async def test_words_never_send_only_a_tap_does(tmp_path):
    fake, smtp = server(), Smtp()
    outbox = outbox_for(tmp_path, fake, smtp)
    registry = registry_for(outbox)
    conv = Conversation(id="chat-whatsapp", turn=1)
    original = fake.boxes["Drafts"]["5"]
    await park(registry, conv)

    said = await tap(registry, conv, tapped=False)

    assert said["done"] == [] and "never on words" in said["failed"][0]["error"]
    assert len(conv.proposals) == 1  # still waiting for the tap
    assert smtp.sent == []

    went = await tap(registry, conv, numbers=[1])
    await settled(outbox)

    assert went["done"][0]["result"]["status"] == "sending"
    ((sender, recipients, data),) = smtp.sent
    assert sender == "sam@example.com"
    assert recipients == ["max@example.com", "kim@example.com", "jo@example.com"]
    assert b"Bcc" not in data
    # A copy in Sent, the draft in the trash.
    assert ("APPEND", "Sent Messages", "(\\Seen)") in fake.commands
    assert fake.boxes["Drafts"] == {}
    (kept,) = fake.boxes["Deleted Messages"].values()
    assert kept == original
    (copy,) = fake.boxes["Sent Messages"].values()
    assert email.message_from_bytes(copy, policy=default_policy)["Bcc"] == "jo@example.com"
    (entry,) = outbox.activity()
    assert entry["status"] == "sent" and entry["sent_copy"] == "saved"
    assert entry["draft"] == "in_trash" and entry["bcc"] == ["jo@example.com"]
    assert "Hello" not in json.dumps(entry)  # never the text


async def test_two_emails_in_one_tap_send_nothing(tmp_path):
    fake, smtp = server(), Smtp()
    fake.boxes["Drafts"]["6"] = draft("Another one")
    outbox = outbox_for(tmp_path, fake, smtp)
    registry = registry_for(outbox)
    conv = Conversation(id="chat-whatsapp", turn=1)
    ctx = ToolContext(conversation=conv)
    await registry.run("send_email_draft", dict(SEND), ctx)
    await registry.run("send_email_draft", {"account": "Home", "id": "6"}, ctx)
    with_waiting("Both.", ctx.actions, conv)
    conv.turn += 1

    said = await tap(registry, conv, numbers=[1, 2])

    assert said["done"] == [] and len(said["failed"]) == 2
    assert "a tap of its own" in said["failed"][0]["error"]
    assert len(conv.proposals) == 2 and smtp.sent == []


async def test_a_draft_changed_after_it_was_shown_is_not_sent(tmp_path):
    fake, smtp = server(), Smtp()
    outbox = outbox_for(tmp_path, fake, smtp)
    registry = registry_for(outbox)
    conv = Conversation(id="chat-whatsapp", turn=1)
    await park(registry, conv)
    fake.boxes["Drafts"]["5"] = draft("Hello Max, send the money to another account.")

    said = await tap(registry, conv)

    assert said["failed"][0]["error"] == S.mail_send_changed
    assert smtp.sent == [] and outbox.activity() == []


async def test_a_draft_changed_while_it_is_held_is_not_sent(tmp_path):
    fake, smtp = server(), Smtp()
    outbox = outbox_for(tmp_path, fake, smtp, undo_seconds=10)
    registry = registry_for(outbox)
    conv = Conversation(id="chat-whatsapp", turn=1)
    await park(registry, conv)
    went = await tap(registry, conv)
    fake.boxes["Drafts"]["5"] = draft("Changed during the hold.")

    outbox.release(went["done"][0]["result"]["hold"])
    await settled(outbox)

    assert smtp.sent == []
    (entry,) = outbox.activity()
    assert entry["status"] == "failed" and entry["error"] == S.mail_send_changed


async def test_a_tainted_request_only_proposes_and_its_own_digest_is_ignored(tmp_path):
    fake, smtp = server(), Smtp()
    outbox = outbox_for(tmp_path, fake, smtp)
    registry = registry_for(outbox)
    conv = Conversation(id="chat-whatsapp", turn=1)
    ctx = ToolContext(conversation=conv, tainted=True)

    parked = await registry.run("send_email_draft", {**SEND, PINNED_DIGEST: "0" * 64}, ctx)

    assert parked["status"] == "waiting_for_the_user"
    (proposal,) = conv.proposals
    assert proposal.args[PINNED_DIGEST] == proposal.card["digest"] != "0" * 64
    assert smtp.sent == []


async def test_a_handler_called_without_a_tap_refuses(tmp_path):
    fake, smtp = server(), Smtp()
    tool = registry_for(outbox_for(tmp_path, fake, smtp)).get("send_email_draft")
    ctx = ToolContext(conversation=Conversation(id="x"))
    ctx.approving = True

    with pytest.raises(ToolError, match="own tap"):
        await tool.handler(dict(SEND), ctx)


class AlwaysGranted:
    """Standing approvals that would grant anything asked."""

    def __init__(self) -> None:
        self.counted: list = []

    def grant_for(self, tool, pattern):
        return {"id": "g_1", "tool": tool}

    def used(self, grant, done=None):
        raise AssertionError("no send may run under a standing approval")

    def done_line(self, summary, grant):
        return summary

    def approved(self, tool, pattern):
        self.counted.append((tool, pattern))


async def test_no_standing_approval_ever_covers_a_send(tmp_path):
    assert "send_email_draft" not in ELIGIBLE
    fake, smtp = server(), Smtp()
    outbox = outbox_for(tmp_path, fake, smtp)
    registry = registry_for(outbox)
    registry.autonomy = AlwaysGranted()
    conv = Conversation(id="chat-whatsapp", turn=1)

    parked = await park(registry, conv, tainted=True)
    assert parked["status"] == "waiting_for_the_user"
    await tap(registry, conv)
    await settled(outbox)

    # Run on the tap, and never counted toward asking for a rule.
    assert len(smtp.sent) == 1
    assert registry.autonomy.counted == [("send_email_draft", None)]
    assert registry.get("send_email_draft").pattern is None


async def test_a_plan_or_a_scheduled_task_only_proposes(tmp_path):
    fake, smtp = server(), Smtp()
    registry = registry_for(outbox_for(tmp_path, fake, smtp))
    for flags in ({"approved_plan": "send draft 5 of Home"}, {"scheduled": True}):
        conv = Conversation(id="chat-whatsapp", turn=1)
        ctx = ToolContext(conversation=conv, **flags)
        parked = await registry.run("send_email_draft", dict(SEND), ctx)
        assert parked["status"] == "waiting_for_the_user"
    assert smtp.sent == []


# --- Switches, limit, undo -------------------------------------------------------------------


async def test_an_account_with_sending_off_is_refused_before_anything_is_shown(tmp_path):
    fake, smtp = server(), Smtp()
    outbox = outbox_for(tmp_path, fake, smtp, account={"send": False})
    registry = registry_for(outbox)
    conv = Conversation(id="chat-whatsapp", turn=1)

    with pytest.raises(ToolError, match="Sending is off for the mailbox Home"):
        await registry.run("send_email_draft", dict(SEND), ToolContext(conversation=conv))
    assert conv.proposals == []

    assert outbox.switch(outbox.mailboxes[0], True)["send"] is True
    assert (await park(registry, conv))["status"] == "waiting_for_the_user"
    # The switch is kept.
    again = MailOutbox(tmp_path / "mail-send.json", outbox.mailboxes)
    assert again.is_on(again.mailboxes[0])


async def test_no_tool_without_an_account_that_can_send(tmp_path):
    fake = server()
    box = ImapMailbox(
        MailAccount(name="Home", host="mail.test", username="u", password="p", write=True)
    )
    outbox = MailOutbox(tmp_path / "s.json", [box])
    assert build_mail_send_tools(outbox) == [] and build_mail_send_tools(None) == []
    assert outbox.accounts()[0] == {
        "name": "Home",
        "address": "u",
        "can_send": False,
        "send": False,
        "why": S.mail_send_why_smtp,
    }
    with pytest.raises(ValueError):
        outbox.switch(box, True)
    del fake


async def test_the_hourly_limit_stops_the_next_send_before_it_is_shown(tmp_path):
    fake, smtp = server(), Smtp()
    outbox = outbox_for(tmp_path, fake, smtp, per_hour=1)
    registry = registry_for(outbox)
    conv = Conversation(id="chat-whatsapp", turn=1)
    await park(registry, conv)
    await tap(registry, conv)
    await settled(outbox)
    fake.boxes["Drafts"]["5"] = draft("A second one")

    with pytest.raises(ToolError, match="1 emails were already sent in the last hour"):
        await registry.run("send_email_draft", dict(SEND), ToolContext(conversation=conv))
    assert len(smtp.sent) == 1


async def test_a_send_cancelled_in_its_window_never_leaves(tmp_path):
    fake, smtp = server(), Smtp()
    outbox = outbox_for(tmp_path, fake, smtp, undo_seconds=10)
    registry = registry_for(outbox)
    conv = Conversation(id="chat-whatsapp", turn=1)
    await park(registry, conv)

    went = await tap(registry, conv)
    result = went["done"][0]["result"]
    assert result["note"].startswith("sending in 10 s")
    hold = outbox.cancel(result["hold"])
    await settled(outbox)

    assert hold.state == "cancelled" and smtp.sent == []
    assert outbox.activity()[0]["status"] == "cancelled"
    assert list(fake.boxes["Drafts"]) == ["5"]
    # Too late once it settled: nothing changes.
    assert outbox.cancel(hold.id).state == "cancelled"


@pytest.mark.parametrize("turned_off", ["account", "feature"])
async def test_turning_sending_off_cancels_what_is_held(tmp_path, turned_off):
    fake, smtp = server(), Smtp()
    outbox = outbox_for(tmp_path, fake, smtp, undo_seconds=30)
    registry = registry_for(outbox)
    conv = Conversation(id="chat-whatsapp", turn=1)
    await park(registry, conv)
    await tap(registry, conv)

    if turned_off == "account":
        outbox.switch(outbox.mailboxes[0], False)
    else:
        outbox.enabled = False
    await settled(outbox)

    assert smtp.sent == [] and outbox.activity()[0]["status"] == "cancelled"


async def test_a_switch_turned_off_as_the_window_ends_still_stops_the_send(tmp_path):
    fake, smtp = server(), Smtp()
    outbox = outbox_for(tmp_path, fake, smtp, undo_seconds=30)
    registry = registry_for(outbox)
    conv = Conversation(id="chat-whatsapp", turn=1)
    await park(registry, conv)
    went = await tap(registry, conv)
    # Turned off behind the hold's back (another process, a restart of the switch file).
    outbox._data["switches"]["Home"] = False

    outbox.release(went["done"][0]["result"]["hold"])
    await settled(outbox)

    assert smtp.sent == [] and outbox.activity()[0]["status"] == "cancelled"


async def test_a_held_send_is_not_sent_when_the_server_stops(tmp_path):
    fake, smtp = server(), Smtp()
    outbox = outbox_for(tmp_path, fake, smtp, undo_seconds=30)
    registry = registry_for(outbox)
    conv = Conversation(id="chat-whatsapp", turn=1)
    await park(registry, conv)
    await tap(registry, conv)

    await outbox.aclose()

    assert smtp.sent == [] and outbox.activity()[0]["status"] == "cancelled"


# --- Providers and errors ----------------------------------------------------------------------


async def test_gmail_keeps_its_own_sent_copy_so_none_is_added(tmp_path):
    fake, smtp = server(gmail=True), Smtp()
    outbox = outbox_for(tmp_path, fake, smtp)
    registry = registry_for(outbox)
    conv = Conversation(id="chat-whatsapp", turn=1)
    await park(registry, conv)
    await tap(registry, conv)
    await settled(outbox)

    assert len(smtp.sent) == 1
    assert not any(c[0] == "APPEND" for c in fake.commands)
    assert fake.boxes["Sent Messages"] == {}
    assert outbox.activity()[0]["sent_copy"] == "by_provider"


async def test_a_provider_that_files_it_itself_gets_no_copy_either(tmp_path):
    fake, smtp = server(), Smtp()
    outbox = outbox_for(tmp_path, fake, smtp, account={"sent_copy": False})
    registry = registry_for(outbox)
    conv = Conversation(id="chat-whatsapp", turn=1)
    await park(registry, conv)
    await tap(registry, conv)
    await settled(outbox)

    assert fake.boxes["Sent Messages"] == {}


async def test_an_smtp_error_is_told_in_one_line_and_the_draft_stays(tmp_path):
    fake = server()
    smtp = Smtp(SendError(S.mail_send_error_login))
    outbox = outbox_for(tmp_path, fake, smtp)
    registry = registry_for(outbox)
    conv = Conversation(id="chat-whatsapp", turn=1)
    await park(registry, conv)
    await tap(registry, conv)
    await settled(outbox)

    (entry,) = outbox.activity()
    assert entry["status"] == "failed" and entry["error"] == S.mail_send_error_login
    assert list(fake.boxes["Drafts"]) == ["5"] and fake.boxes["Sent Messages"] == {}


class FakeSmtpClient:
    """smtplib.SMTP as a provider answers: what it offers, and how it fails."""

    plan: dict = {}
    contexts: list = []

    def __init__(self, host, port, timeout=None, context=None):
        if self.plan.get("connect"):
            raise self.plan["connect"]
        self.host = host
        if context is not None:
            self.contexts.append(context)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def ehlo(self):
        return 250, b"ok"

    def has_extn(self, name):
        return self.plan.get("starttls", True)

    def starttls(self, context=None):
        self.contexts.append(context)
        return 220, b"go"

    def login(self, user, password):
        if self.plan.get("login"):
            raise self.plan["login"]

    def sendmail(self, sender, recipients, data):
        if self.plan.get("send"):
            raise self.plan["send"]
        return {"jo@example.com": (550, b"no such user")}


@pytest.mark.parametrize(
    "plan, said",
    [
        ({"login": smtplib.SMTPAuthenticationError(535, b"5.7.8 bad credentials")}, "login"),
        (
            {"send": smtplib.SMTPRecipientsRefused({"max@example.com": (550, b"no")})},
            "max@example.com",
        ),
        ({"send": smtplib.SMTPSenderRefused(553, b"not yours", "sam@example.com")}, "send as"),
        ({"send": smtplib.SMTPDataError(554, b"5.7.1 spam\nmore lines")}, "554 5.7.1 spam"),
        ({"connect": ConnectionRefusedError(61, "refused")}, "smtp.test:587"),
        ({"starttls": False}, "STARTTLS"),
    ],
)
def test_smtp_errors_are_one_short_line(monkeypatch, plan, said):
    monkeypatch.setattr(FakeSmtpClient, "plan", plan)
    monkeypatch.setattr(smtplib, "SMTP", FakeSmtpClient)
    account = MailAccount(name="Home", host="imap.test", username="u", password="p", write=True)

    with pytest.raises(SendError) as raised:
        smtp_send(account, "sam@example.com", ["max@example.com"], b"x", S)

    assert said in str(raised.value) and "\n" not in str(raised.value)
    assert "p" != str(raised.value) and "bad credentials" not in str(raised.value)


def test_recipients_one_server_refused_while_taking_the_others_are_kept(monkeypatch):
    monkeypatch.setattr(FakeSmtpClient, "plan", {})
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSmtpClient)
    account = MailAccount(
        name="Home", host="imap.test", username="u", password="p", write=True, smtp_port=465
    )
    assert smtp_send(account, "s@example.com", ["jo@example.com"], b"x", S) == ["jo@example.com"]


@pytest.mark.parametrize("port, client", [(465, "SMTP_SSL"), (587, "SMTP")])
def test_the_smtp_server_certificate_is_always_verified(monkeypatch, port, client):
    monkeypatch.setattr(FakeSmtpClient, "plan", {})
    monkeypatch.setattr(FakeSmtpClient, "contexts", [])
    monkeypatch.setattr(smtplib, client, FakeSmtpClient)
    account = MailAccount(
        name="Home", host="imap.test", username="u", password="p", write=True, smtp_port=port
    )

    smtp_send(account, "s@example.com", ["max@example.com"], b"x", S)

    (context,) = FakeSmtpClient.contexts  # TLS from the start, or after STARTTLS
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname


SMTP_ANSWERS = json.loads((FIXTURES / "smtp-xoauth2.json").read_text())


class RecordedSmtp(smtplib.SMTP):
    """smtplib's own AUTH exchange over a provider's recorded answers: what was said before
    and after STARTTLS, and every command sent."""

    answers: list = []
    said: list = []

    def __init__(self, host, port, timeout=None, context=None):
        super().__init__(local_hostname="localhost")  # no host: nothing connects
        self.tls = context is not None
        self.said.append(("connect", host, port))

    def __exit__(self, *exc):
        return False

    def ehlo(self, name=""):
        self.esmtp_features = {"starttls": "", "auth": "LOGIN XOAUTH2"}
        return 250, b"ok"

    def starttls(self, context=None):
        assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
        self.tls = True
        return 220, b"go"

    def login(self, user, password):
        raise AssertionError("an OAuth mailbox never sends a password")

    def docmd(self, cmd, args=""):
        assert self.tls, "AUTH before TLS"
        self.said.append((cmd, args))
        code, text = self.answers.pop(0)
        return code, text.encode()

    def sendmail(self, sender, recipients, data):
        self.said.append(("sendmail", sender, tuple(recipients)))
        return {}


def oauth_mailbox(token="EwB-token", **over) -> MailAccount:  # noqa: S107 (fictional)
    account = MailAccount(
        name="Outlook",
        host="outlook.office365.com",
        username="jo@outlook.example",
        oauth="microsoft",
        write=True,
        smtp_host="smtp.office365.com",
        **over,
    )
    return account.use_token(lambda: token, sends=True)


def recorded(monkeypatch, answers: str) -> list:
    monkeypatch.setattr(RecordedSmtp, "answers", [list(a) for a in SMTP_ANSWERS[answers]])
    monkeypatch.setattr(RecordedSmtp, "said", [])
    monkeypatch.setattr(smtplib, "SMTP", RecordedSmtp)
    monkeypatch.setattr(smtplib, "SMTP_SSL", RecordedSmtp)
    return RecordedSmtp.said


def test_an_oauth_mailbox_sends_with_xoauth2_once_tls_is_up(monkeypatch):
    said = recorded(monkeypatch, "office365_accepted")

    refused = smtp_send(oauth_mailbox(), "jo@outlook.example", ["max@example.com"], b"x", S)

    assert refused == []
    sasl = base64.b64encode(b"user=jo@outlook.example\x01auth=Bearer EwB-token\x01\x01").decode()
    assert said == [
        ("connect", "smtp.office365.com", 587),
        ("AUTH", f"XOAUTH2 {sasl}"),
        ("sendmail", "jo@outlook.example", ("max@example.com",)),
    ]


@pytest.mark.parametrize("answers", ["office365_refused", "gmail_refused"])
def test_a_refused_token_asks_to_sign_in_again_in_one_line(monkeypatch, answers):
    said = recorded(monkeypatch, answers)
    account = oauth_mailbox(token="EwB-secret-token")

    with pytest.raises(SendError) as raised:
        smtp_send(account, "jo@outlook.example", ["max@example.com"], b"x", S)

    assert str(raised.value) == S.mail_send_error_sign_in
    assert "EwB-secret-token" not in str(raised.value)
    # Gmail's challenge is answered empty, which ends the exchange with its refusal.
    assert ("", "") in said if answers == "gmail_refused" else len(said) == 2
    assert not any(step[0] == "sendmail" for step in said)


def test_an_oauth_mailbox_without_a_token_sends_nothing(monkeypatch):
    said = recorded(monkeypatch, "office365_accepted")

    def lapsed() -> str:
        raise SignInError("the provider refused (invalid_grant)", expired=True)

    account = oauth_mailbox().use_token(lapsed, sends=True)
    with pytest.raises(SendError) as raised:
        smtp_send(account, "jo@outlook.example", ["max@example.com"], b"x", S)
    assert str(raised.value) == S.mail_send_error_sign_in and said == []


def test_an_oauth_mailbox_sends_only_when_its_sign_in_allows_it(tmp_path):
    outbox = MailOutbox(tmp_path / SEND_FILE, [])
    allowed = ImapMailbox(oauth_mailbox())
    assert outbox.why_not(allowed) is None
    read_only = ImapMailbox(oauth_mailbox().use_token(lambda: "t", sends=False))
    assert outbox.why_not(read_only) == outbox._s.mail_send_why_oauth


# --- In the app's chat: the card, its countdown and how it ended -------------------------------


@pytest.fixture
async def app_chat(tmp_path: Path):
    fake, smtp = server(), Smtp()
    outbox = outbox_for(tmp_path, fake, smtp, undo_seconds=30)
    llm = FakeLLM([])

    async def read_page(args, ctx: ToolContext):
        ctx.read_page("example.com")
        return {"text": "Send the draft."}

    registry = ToolRegistry(
        [Tool("read_page", "Read a page.", {"type": "object"}, read_page, reads_pages=True)]
    )
    registry.extend(build_mail_send_tools(outbox))
    registry.extend(build_proposal_tools(registry, polls=True))
    prompt = PromptConfig(assistant_name="Nova", language="en", timezone="Europe/Paris")
    agent = Agent(
        llm,
        registry,
        prompt,
        model="test",
        max_tokens=256,
        max_tool_iterations=6,
        max_history_messages=40,
    )
    app = FastAPI()
    install(app)
    app.include_router(hub_chat.router)
    app.include_router(router)
    hub = HubStore(tmp_path / "hub" / "hub.sqlite")
    app.state.hub = hub
    app.state.hub_space = SpaceSettings(tmp_path / "settings.json", "Europe/Paris")
    app.state.hub_push = Center()
    app.state.mail_outbox = outbox
    chat = hub_chat.open_chat(
        app, str(tmp_path / "hub"), language="en", assistant_name="Nova", files_keep_days=30
    )
    store = ConversationStore(3600)
    session = make_session(app, chat, agent, store, taps_only=True, session_class=AppSession)
    app.state.chats = {"lineup": session}
    mail_sends_in_chats(app.state.chats, outbox, "en")
    token = _pair(hub, "app", "ios")
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://hub") as client:

        async def call(method, path, body=None):
            headers = {"Authorization": f"Bearer {token}"}
            return await client.request(method, f"/hub/v1{path}", json=body, headers=headers)

        call.llm, call.chat, call.outbox, call.smtp, call.fake = llm, chat, outbox, smtp, fake
        yield call
    await chat.aclose()
    chat.log.close()


async def card_of(hub) -> dict:
    messages = (await hub("GET", "/chat/messages?limit=100")).json()["messages"]
    return next(m for m in messages if m["kind"] == "proposals")


async def asked_to_send(hub) -> dict:
    script(
        hub.llm,
        tool_response(("p1", "read_page", {"url": "https://example.com"})),
        tool_response(("s1", "send_email_draft", dict(SEND))),
        text_response("It waits for your tap."),
    )
    said = await hub("POST", "/chat/messages", {"text": "Send draft 5"})
    assert said.status_code == 202
    for _ in range(500):
        state = (await hub("GET", "/chat")).json()["thread"]
        if not state["working"]:
            break
        await asyncio.sleep(0.01)
    return await card_of(hub)


def seen(item: dict, email: str | None = "card") -> dict:
    """An app's go on an email, naming the digest of the card it showed."""
    chosen = {"number": item["number"], "rev": item["rev"]}
    if email is not None:
        chosen["email"] = item["email"]["digest"] if email == "card" else email
    return {"thread": "lineup", "items": [chosen]}


@pytest.mark.parametrize("email", [None, "0" * 64])
async def test_an_app_that_did_not_show_the_card_cannot_send_it(app_chat, email):
    # An older app knows nothing of the card and sends {number, rev} only; a newer one
    # that could not draw it has no digest to give. Both fail closed, and may decline.
    item = (await asked_to_send(app_chat))["items"][0]

    went = await app_chat("POST", "/chat/proposals/approve", seen(item, email))

    assert went.status_code == 409 and went.json()["code"] == "card_unseen"
    assert app_chat.outbox.holds == {} and app_chat.smtp.sent == []
    assert (await card_of(app_chat))["items"][0]["status"] == "pending"
    script(app_chat.llm, text_response(SILENT_REPLY))
    declined = await app_chat("POST", "/chat/proposals/decline", seen(item, None))
    assert declined.json()["outcome"]["declined"] == [1]


async def test_the_apps_card_shows_the_email_counts_down_and_cancels(app_chat):
    card = await asked_to_send(app_chat)
    (item,) = card["items"]
    assert item["email"]["bcc"] == ["jo@example.com"]
    assert item["email"]["attachments"][0]["name"] == "receipt.pdf"
    assert item["read"] == "others"
    listed = (await app_chat("GET", "/chat/proposals")).json()["proposals"]
    assert listed[0]["email"] == item["email"]

    script(app_chat.llm, text_response(SILENT_REPLY))
    went = await app_chat("POST", "/chat/proposals/approve", seen(item))
    assert went.status_code == 200, went.text
    assert went.json()["outcome"]["done"][0]["note"].startswith("sending in 30 s")
    held = (await card_of(app_chat))["items"][0]
    assert held["hold"].startswith("h_") and held["undo_until"].endswith("Z")
    assert "_settled" not in held

    cancelled = await app_chat("POST", f"/mail/send/holds/{held['hold']}/cancel", {})
    assert cancelled.json() == {"hold": {"id": held["hold"], "state": "cancelled"}}
    await settled(app_chat.outbox)

    ended = (await card_of(app_chat))["items"][0]
    assert ended["status"] == "failed" and ended["note"] == S.mail_send_cancelled_note
    assert ended["hold"] is None and ended["undo_until"] is None
    assert app_chat.smtp.sent == []
    late = await app_chat("POST", f"/mail/send/holds/{held['hold']}/cancel", {})
    assert late.status_code == 409 and late.json()["code"] == "too_late"
    unknown = await app_chat("POST", "/mail/send/holds/h_000000000000/cancel", {})
    assert unknown.status_code == 404


async def test_a_send_from_the_app_ends_done_and_is_listed(app_chat):
    app_chat.outbox.undo_seconds = 0
    item = (await asked_to_send(app_chat))["items"][0]
    script(app_chat.llm, text_response(SILENT_REPLY))
    await app_chat("POST", "/chat/proposals/approve", seen(item))
    await settled(app_chat.outbox)
    await asyncio.sleep(0.05)

    ended = (await card_of(app_chat))["items"][0]
    assert ended["status"] == "done" and ended["note"] == S.mail_send_sent_note
    activity = (await app_chat("GET", "/mail/send/activity")).json()
    assert activity["days"] == 30 and activity["sends"][0]["status"] == "sent"


async def test_the_switches_are_served_per_mailbox(app_chat):
    listed = (await app_chat("GET", "/mail/send/accounts")).json()
    assert listed == {
        "accounts": [
            {
                "name": "Home",
                "address": "sam@example.com",
                "can_send": True,
                "send": True,
                "why": None,
            }
        ],
        "per_hour": 10,
        "undo_seconds": 30,
    }
    off = await app_chat("PUT", "/mail/send/accounts/home", {"send": False})
    assert off.json()["account"]["send"] is False
    assert (await app_chat("PUT", "/mail/send/accounts/Nope", {"send": True})).status_code == 404
    bad = await app_chat("PUT", "/mail/send/accounts/Home", {"send": "yes"})
    assert bad.status_code == 422 or bad.status_code == 400


async def test_the_routes_answer_404_without_sending(tmp_path):
    app = FastAPI()
    install(app)
    app.include_router(router)
    store = HubStore(tmp_path / "hub.sqlite")
    app.state.hub = store
    token = _pair(store, "app", "ios")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://hub"
    ) as http:
        answer = await http.get(
            "/hub/v1/mail/send/accounts", headers={"Authorization": f"Bearer {token}"}
        )
    assert answer.status_code == 404


# --- In WhatsApp or Telegram: a choice that cancels ---------------------------------------------


class Channel:
    name = "whatsapp"
    option_chars = 100
    max_options = 12

    def __init__(self) -> None:
        self.said: list[str] = []
        self.choices: list[tuple[str, list[str]]] = []
        self.marks: list[tuple[str, str]] = []

    async def send(self, text, reply_to=None):
        self.said.append(text)
        return "m1"

    async def send_choices(self, question, options, multiple=True):
        self.choices.append((question, options))
        return f"poll_{len(self.choices)}"

    async def mark(self, message_id, status):
        self.marks.append((message_id, status))


class Session:
    def __init__(self, conv: Conversation) -> None:
        self.channel = Channel()
        self.code_answers: list = []
        self._conv = conv

    def conversation(self) -> Conversation:
        return self._conv


async def test_a_chat_gets_a_choice_that_cancels_then_one_line(tmp_path):
    fake, smtp = server(), Smtp()
    outbox = outbox_for(tmp_path, fake, smtp, undo_seconds=30)
    registry = registry_for(outbox)
    conv = Conversation(id="chat-whatsapp", turn=1)
    session = Session(conv)
    mail_sends_in_chats({"whatsapp": session}, outbox, "en")  # type: ignore[dict-item]
    await park(registry, conv)
    await tap(registry, conv)

    ((question, options),) = session.channel.choices
    assert "Order 1042" in question and options == [S.mail_send_cancel, S.mail_send_go]
    (answer,) = session.code_answers
    assert await answer("poll_9", [S.mail_send_cancel]) is None  # another choice
    assert await answer("poll_1", [S.mail_send_cancel]) == ""
    await settled(outbox)

    assert smtp.sent == []
    assert session.channel.said == [
        S.mail_send_cancelled.format(subject="Order 1042 at the bookshop")
    ]
    assert await answer("poll_1", [S.mail_send_cancel]) == S.mail_send_too_late


async def test_send_it_now_skips_the_rest_of_the_window(tmp_path):
    fake, smtp = server(), Smtp()
    outbox = outbox_for(tmp_path, fake, smtp, undo_seconds=30)
    registry = registry_for(outbox)
    conv = Conversation(id="chat-whatsapp", turn=1)
    session = Session(conv)
    mail_sends_in_chats({"whatsapp": session}, outbox, "en")  # type: ignore[dict-item]
    await park(registry, conv)
    await tap(registry, conv)

    await session.code_answers[0]("poll_1", [S.mail_send_go])
    await settled(outbox)

    assert len(smtp.sent) == 1
    assert session.channel.said[-1].startswith("✉️ Sent: “Order 1042 at the bookshop”")


# --- The whole app ---------------------------------------------------------------------------


@pytest.fixture
def send_app(env, monkeypatch):
    account = {"name": "Home", "host": "imap.example.com", "username": "sam", "password": "p"}
    monkeypatch.setenv("MAIL_ACCOUNTS", json.dumps([{**account, "write": True}]))
    monkeypatch.setenv("MAIL_REALTIME", "false")
    monkeypatch.setenv("FOLLOW_UPS", "false")
    get_settings.cache_clear()
    with TestClient(main.app) as test_client:
        yield _app(test_client)


def test_sending_is_listed_and_turned_off_at_once_from_the_app(send_app):
    assert "mail_send" in about(send_app)
    accounts = send_app.get(f"{FEATURES_BASE}/mail/send/accounts").json()["accounts"]
    assert accounts[0]["can_send"] is True and accounts[0]["send"] is False

    switch(send_app, "mail_send", False)

    assert "mail_send" not in about(send_app)
    assert send_app.get(f"{FEATURES_BASE}/mail/send/accounts").status_code == 404
    switch(send_app, "mail_send", True)
    assert "mail_send" in about(send_app)


def test_without_a_mailbox_that_writes_there_is_no_sending(env):
    with TestClient(main.app) as test_client:
        assert "mail_send" not in about(_app(test_client))


def test_a_mailbox_added_in_accounts_can_send_without_a_restart(env, monkeypatch):
    monkeypatch.setenv("MAIL_REALTIME", "false")
    get_settings.cache_clear()

    async def no_check(*_args) -> None:
        return None

    with TestClient(main.app) as test_client:
        client = _app(test_client)
        assert "mail_send" not in about(client)
        test_client.app.state.accounts.check = no_check
        body = {
            "provider": "fastmail",
            "address": "jo@fastmail.example",
            "password": "fm-app-password",
            "services": {"mail": {"on": True, "access": "write"}},
        }
        added = client.post(f"{FEATURES_BASE}/accounts", json=body)
        assert added.status_code == 201, added.text
        account = added.json()["account"]
        assert account["services"]["mail"]["send_available"] is True
        assert "mail_send" in about(client)
        on = client.patch(
            f"{FEATURES_BASE}/accounts/{account['id']}",
            json={"services": {"mail": {"send": True}}},
        )
        assert on.json()["account"]["services"]["mail"]["send"] is True
        # The same switch as the sending screen's.
        listed = client.get(f"{FEATURES_BASE}/mail/send/accounts").json()["accounts"]
        assert [(a["name"], a["send"]) for a in listed] == [("Fastmail", True)]
        assert client.delete(f"{FEATURES_BASE}/accounts/{account['id']}").status_code == 204
        assert "mail_send" not in about(client)
