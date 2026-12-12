"""Every personal account in one list (accounts.py): .env copied in and kept in step,
pause, removal, the live agenda and mailboxes, and the tools rebuilt without a restart."""

import base64
import imaplib
import json
import ssl
from datetime import date, datetime
from pathlib import Path
from urllib.parse import parse_qs
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx
from test_mail_send import recorded
from test_oauth import FIXTURES, id_token

from lineup_agent import dev_providers, main
from lineup_agent.accounts import (
    ACCOUNTS_FILE,
    AccountError,
    AccountsRuntime,
    AccountStore,
    open_accounts,
)
from lineup_agent.config import LINEUP_MICROSOFT_CLIENT_ID, MailAccount, Settings
from lineup_agent.i18n import strings
from lineup_agent.mail_send import SEND_FILE, MailOutbox, smtp_send
from lineup_agent.mail_watch import IdleClient, LoginRefused
from lineup_agent.oauth import GOOGLE_TOKEN_URL, Tokens
from lineup_agent.tools.calendar import event_ical
from lineup_agent.tools.calendar_google import API as GOOGLE_API
from lineup_agent.tools.mail import login_imap

PARIS = ZoneInfo("Europe/Paris")
PUBLIC_IP = "93.184.215.14"


@pytest.fixture(autouse=True)
def public_names(monkeypatch):
    """No test resolves a real name: every host typed in a test is public."""

    async def resolve(host: str, port: int) -> list[str]:
        return [PUBLIC_IP]

    monkeypatch.setattr(dev_providers, "resolve", resolve)


ICLOUD_MAIL = {
    "name": "Home",
    "host": "imap.mail.me.com",
    "username": "sam@example.com",
    "password": "mail-app-password",
    "write": True,
}


def env(tmp_path: Path, **values) -> Settings:
    values = {"hub_enabled": True, "agent_api_token": "t" * 40, "llm_api_key": "k", **values}
    return Settings(_env_file=None, data_dir=str(tmp_path), **values)


def icloud(tmp_path: Path, **extra) -> Settings:
    return env(
        tmp_path,
        mail_accounts=[{**ICLOUD_MAIL, **extra.pop("mail", {})}],
        caldav_url="https://caldav.icloud.com",
        caldav_username="sam@example.com",
        caldav_password="dav-app-password",
        carddav_url="https://contacts.icloud.com",
        **extra,
    )


def saved(tmp_path: Path) -> dict:
    return json.loads((tmp_path / ACCOUNTS_FILE).read_text())


async def no_check(account, password, services) -> None:
    return None


# --- .env into the list ------------------------------------------------------------------------


def test_env_accounts_become_one_account_per_login(tmp_path):
    runtime = open_accounts(icloud(tmp_path), None)
    (account,) = runtime.accounts
    assert account["provider"] == "icloud" and account["source"] == "server"
    shown = runtime.account_json(account)
    assert shown["services"]["mail"]["access"] == "write"
    assert shown["services"]["calendar"]["on"] and shown["services"]["contacts"]["on"]
    [mailbox] = runtime.mail_accounts()
    assert mailbox.name == "Home" and mailbox.password.get_secret_value() == "mail-app-password"
    # A second start finds the same account, nothing added twice.
    again = open_accounts(icloud(tmp_path), None)
    assert [a["id"] for a in again.accounts] == [account["id"]]


def test_the_logins_of_env_never_go_into_the_file(tmp_path):
    open_accounts(icloud(tmp_path), None)
    text = (tmp_path / ACCOUNTS_FILE).read_text()
    assert "mail-app-password" not in text and "dav-app-password" not in text
    assert oct((tmp_path / ACCOUNTS_FILE).stat().st_mode)[-3:] == "600"


def test_without_the_hub_the_list_stays_in_memory(tmp_path):
    settings = icloud(tmp_path, hub_enabled=False)
    runtime = open_accounts(settings, None)
    assert runtime.mail_accounts() and not (tmp_path / ACCOUNTS_FILE).exists()


def test_a_pause_made_in_the_app_survives_a_restart_and_env_changes_still_apply(tmp_path):
    runtime = open_accounts(icloud(tmp_path), None)
    account = runtime.accounts[0]
    account["mail"]["paused"] = True
    runtime.changed()
    again = open_accounts(icloud(tmp_path, mail={"write": False}), None)
    mail = again.accounts[0]["mail"]
    assert mail["paused"] is True
    # write went from true to false in .env since the last start: .env wins for it.
    assert mail["access"] == "read"
    # Unchanged in .env, the app's own choice stays.
    again.accounts[0]["mail"]["access"] = "write"
    again.changed()
    third = open_accounts(icloud(tmp_path, mail={"write": False}), None)
    assert third.accounts[0]["mail"]["access"] == "write"


async def test_an_env_account_removed_in_the_app_stays_out_until_its_login_changes(tmp_path):
    runtime = open_accounts(icloud(tmp_path), None)
    await runtime.remove(runtime.accounts[0]["id"])
    assert open_accounts(icloud(tmp_path), None).accounts == []
    removed = saved(tmp_path)["env_removed"]
    assert all("password" not in value for value in removed.values())
    back = open_accounts(icloud(tmp_path, mail={"password": "a-new-one"}), None)
    assert [a.name for a in back.mail_accounts()] == ["Home"]


def test_an_entry_gone_from_env_leaves_the_list_and_app_accounts_stay(tmp_path):
    runtime = open_accounts(icloud(tmp_path), None)
    runtime.store.accounts.append(
        {
            "id": "acc_00000001",
            "provider": "fastmail",
            "label": "Fastmail",
            "address": "jo@example.com",
            "auth": "password",
            "secret": "fm-password",
            "source": "app",
            "imap": {"host": "imap.fastmail.com", "port": 993},
            "mail": {"on": True, "paused": False, "access": "read"},
        }
    )
    runtime.changed()
    later = open_accounts(env(tmp_path), None)
    assert [a["id"] for a in later.accounts] == ["acc_00000001"]


# --- Pause and remove: nothing is called -----------------------------------------------------


def google_account(**over) -> dict:
    return {
        "id": "acc_0000000a",
        "provider": "google",
        "label": "Google",
        "address": "sam@example.com",
        "username": "sam@example.com",
        "auth": "oauth",
        "client": "ios",
        "secret": "1//refresh",
        "scope": "openid email https://mail.google.com/ "
        "https://www.googleapis.com/auth/calendar.events "
        "https://www.googleapis.com/auth/calendar.calendarlist.readonly",
        "source": "app",
        "paused": False,
        "imap": {"host": "imap.gmail.com", "port": 993},
        "mail": {"on": True, "paused": False, "access": "write", "realtime": True},
        "calendar": {
            "on": True,
            "paused": False,
            "access": "write",
            "calendars": [
                {
                    "id": "primary",
                    "name": "Sam",
                    "show": True,
                    "write": True,
                    "can_write": True,
                    "default": True,
                },
                {
                    "id": "family",
                    "name": "Family",
                    "show": False,
                    "write": True,
                    "can_write": True,
                    "default": False,
                },
            ],
        },
        "contacts": None,
        **over,
    }


def runtime_with(tmp_path: Path, *accounts: dict, **settings) -> AccountsRuntime:
    store = AccountStore(tmp_path / ACCOUNTS_FILE)
    store.accounts.extend(accounts)
    values = {"google_ios_client_id": "ios.apps.googleusercontent.com", **settings}
    return AccountsRuntime(env(tmp_path, **values), httpx.AsyncClient(), store, check=no_check)


def google_token_route():
    return respx.post(GOOGLE_TOKEN_URL).respond(
        200, json={"access_token": "ya29.fresh", "expires_in": 3600}
    )


@respx.mock
async def test_a_paused_account_or_service_calls_nothing(tmp_path):
    token = google_token_route()
    events = respx.get(f"{GOOGLE_API}/calendars/primary/events").respond(200, json={"items": []})
    for paused in (google_account(paused=True), google_account()):
        if not paused["paused"]:
            paused["calendar"]["paused"] = True
            paused["mail"]["paused"] = True
        runtime = runtime_with(tmp_path, paused)
        start = datetime(2026, 12, 10, tzinfo=PARIS)
        assert await runtime.calendar.events(start, start.replace(day=11)) == []
        assert runtime.mail_accounts() == [] and not runtime.has_calendar()
    assert token.call_count == 0 and events.call_count == 0


@respx.mock
async def test_the_agenda_reads_the_calendars_shown_and_writes_where_asked(tmp_path):
    google_token_route()
    shown = respx.get(f"{GOOGLE_API}/calendars/primary/events").respond(
        200,
        json={
            "items": [
                {
                    "summary": "Dentist",
                    "start": {"date": "2026-12-10"},
                    "end": {"date": "2026-12-11"},
                }
            ]
        },
    )
    hidden = respx.get(f"{GOOGLE_API}/calendars/family/events").respond(200, json={"items": []})
    added = respx.post(f"{GOOGLE_API}/calendars/family/events").respond(200, json={})
    default = respx.post(f"{GOOGLE_API}/calendars/primary/events").respond(200, json={})
    runtime = runtime_with(tmp_path, google_account())
    start = datetime(2026, 12, 10, tzinfo=PARIS)
    (event,) = await runtime.calendar.events(start, start.replace(day=11))
    assert event.title == "Dentist" and event.start == date(2026, 12, 10)
    assert hidden.call_count == 0 and shown.call_count == 1
    # "Already in the calendar?" looks in the hidden ones too.
    await runtime.calendar.events_everywhere(start, start.replace(day=11))
    assert hidden.call_count == 1
    assert runtime.calendar.writable_names() == ["Sam", "Family"]
    ical = event_ical("Trip", date(2026, 12, 20), date(2026, 12, 21), None, None)
    assert await runtime.calendar.add_event(ical, "family") == "Family"
    assert await runtime.calendar.add_event(ical) == "Sam"
    assert added.call_count == 1 and default.call_count == 1
    with pytest.raises(Exception, match="No calendar named Work"):
        await runtime.calendar.add_event(ical, "Work")


@respx.mock
async def test_an_oauth_mailbox_logs_in_with_xoauth2(tmp_path):
    google_token_route()
    runtime = runtime_with(tmp_path, google_account(), google_mail_oauth=True)
    (mailbox,) = runtime.mail_accounts()
    assert mailbox.oauth == "google" and mailbox.password is None
    sasl = mailbox.xoauth2()
    assert sasl == "user=sam@example.com\x01auth=Bearer ya29.fresh\x01\x01"

    class FakeImap:
        def __init__(self) -> None:
            self.sent: list[tuple[str, bytes]] = []

        def authenticate(self, mechanism, answer):
            self.sent.append((mechanism, answer(b"")))

        def login(self, *_):
            raise AssertionError("no password login for an OAuth account")

    imap = FakeImap()
    login_imap(imap, mailbox)  # type: ignore[arg-type]
    assert imap.sent == [("XOAUTH2", sasl.encode())]


def test_a_mailbox_with_neither_password_nor_oauth_is_refused():
    with pytest.raises(ValueError, match="a password or oauth"):
        MailAccount(name="x", host="h", username="u")


@respx.mock
def test_a_lapsed_sign_in_is_marked_and_its_mailbox_stops(tmp_path):
    respx.post(GOOGLE_TOKEN_URL).respond(400, json={"error": "invalid_grant"})
    runtime = runtime_with(tmp_path, google_account(), google_mail_oauth=True)
    (mailbox,) = runtime.mail_accounts()

    class FakeImap:
        def authenticate(self, *_):
            raise AssertionError("never reached")

    with pytest.raises(imaplib.IMAP4.error):
        login_imap(FakeImap(), mailbox)  # type: ignore[arg-type]
    account = runtime.accounts[0]
    assert account["problem"] == "needs_sign_in"
    assert runtime.account_json(account)["status"] == "needs_sign_in"
    assert runtime.mail_accounts() == []


async def test_the_mail_watch_signs_in_with_xoauth2():
    reader = __import__("asyncio").StreamReader()
    sent: list[bytes] = []

    class Writer:
        def write(self, data: bytes) -> None:
            sent.append(data)

        async def drain(self) -> None:
            return None

    client = IdleClient(reader, Writer())  # type: ignore[arg-type]
    reader.feed_data(b"A1 OK AUTHENTICATE completed\r\n")
    await client.authenticate_xoauth2("user=sam@example.com\x01auth=Bearer t\x01\x01")
    encoded = base64.b64encode(b"user=sam@example.com\x01auth=Bearer t\x01\x01").decode()
    assert sent == [f"A1 AUTHENTICATE XOAUTH2 {encoded}\r\n".encode()]
    # Refused: the server's error comes as a continuation, then NO.
    reader.feed_data(b"+ eyJzdGF0dXMiOiI0MDAifQ==\r\nA2 NO SASL authentication failed\r\n")
    with pytest.raises(LoginRefused):
        await client.authenticate_xoauth2("user=x\x01auth=Bearer bad\x01\x01")
    assert sent[-1] == b"\r\n"


def test_the_password_check_logs_in_over_verified_tls_only(monkeypatch):
    from lineup_agent import accounts as accounts_module

    opened: list = []

    class Imap:
        def __init__(self, host, port, timeout=None, ssl_context=None):
            opened.append(ssl_context)

        def login(self, user, password):
            return "OK", [b""]

        def logout(self):
            return None

    monkeypatch.setattr("lineup_agent.tools.mail.imaplib.IMAP4_SSL", Imap)
    accounts_module._check_imap({"host": "imap.example.com", "port": 993}, "jo", "pw", False)
    (context,) = opened
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname is True


# --- Secrets ----------------------------------------------------------------------------------


def test_what_the_app_is_shown_never_holds_a_secret(tmp_path):
    runtime = runtime_with(tmp_path, google_account())
    runtime.store.accounts.append(
        {
            **google_account(
                id="acc_0000000b",
                provider="fastmail",
                auth="password",
                secret="fm-app-password",
                label="Fastmail",
            )
        }
    )
    shown = json.dumps([runtime.account_json(a) for a in runtime.accounts])
    assert "1//refresh" not in shown and "fm-app-password" not in shown
    assert "secret" not in shown and "scope" not in shown


# --- Adding, choosing, without a restart -----------------------------------------------------


async def test_a_password_account_is_checked_then_kept(tmp_path):
    checked: list[set[str]] = []

    async def check(account, password, services):
        checked.append(services)
        if password != "right":
            raise AccountError(422, "sign_in_failed", "refused", "password")

    runtime = runtime_with(tmp_path)
    runtime.check = check
    body = {
        "provider": "hostinger",
        "address": "jo@example.com",
        "password": "wrong",
        "services": {"mail": {"on": True, "access": "write"}, "calendar": {"on": True}},
    }
    with pytest.raises(AccountError) as refused:
        await runtime.add_password(body, "d_1")
    assert refused.value.code == "sign_in_failed" and runtime.accounts == []
    account = await runtime.add_password({**body, "password": "right"}, "d_1")
    # Hostinger offers mail only: the calendar tick is dropped.
    assert checked[-1] == {"mail"} and account["calendar"] is None
    assert account["imap"] == {"host": "imap.hostinger.com", "port": 993}
    with pytest.raises(AccountError) as twice:
        await runtime.add_password({**body, "password": "right"}, "d_1")
    assert twice.value.code == "exists"


def fastmail_account(**over) -> dict:
    return {
        "id": "acc_0000000f",
        "provider": "fastmail",
        "label": "Fastmail",
        "address": "jo@fastmail.example",
        "username": "jo@fastmail.example",
        "auth": "password",
        "secret": "fm-app-password",
        "source": "app",
        "paused": False,
        "imap": {"host": "imap.fastmail.com", "port": 993},
        "smtp": {"host": "smtp.fastmail.com", "port": 465},
        "mail": {"on": True, "paused": False, "access": "write", "realtime": True},
        "calendar": None,
        "contacts": None,
        **over,
    }


async def test_the_send_switch_is_the_outbox_one_and_waits_for_a_server_that_sends(tmp_path):
    read_only = fastmail_account(
        id="acc_0000000e",
        label="Read",
        address="ro@fastmail.example",
        username="ro@fastmail.example",
        mail={"on": True, "paused": False, "access": "read", "realtime": True},
    )
    runtime = runtime_with(tmp_path, fastmail_account(), read_only)
    shown = runtime.account_json(runtime.accounts[0])["services"]["mail"]
    assert shown["send"] is False and shown["send_available"] is False
    with pytest.raises(AccountError) as refused:
        await runtime.update("acc_0000000f", {"services": {"mail": {"send": True}}})
    assert refused.value.code == "not_available"

    outbox = MailOutbox(tmp_path / SEND_FILE, [])
    runtime.outbox = outbox
    account = await runtime.update("acc_0000000f", {"services": {"mail": {"send": True}}})
    shown = runtime.account_json(account)["services"]["mail"]
    assert shown == {**shown, "send": True, "send_available": True, "send_why": None}
    # The same switch as Settings > Sending emails, kept in mail-send.json.
    assert json.loads((tmp_path / SEND_FILE).read_text())["switches"] == {"Fastmail": True}
    built = runtime.mail_account(account)
    assert built is not None and built.smtp_server == "smtp.fastmail.com"
    assert built.smtp_port == 465 and built.password is not None

    with pytest.raises(AccountError) as cannot:
        await runtime.update("acc_0000000e", {"services": {"mail": {"send": True}}})
    assert cannot.value.code == "cannot_send"
    assert runtime.account_json(runtime.accounts[1])["services"]["mail"]["send_why"]
    # Writing and sending in one change: the mailbox is writable by the time it switches.
    both = await runtime.update(
        "acc_0000000e", {"services": {"mail": {"access": "write", "send": True}}}
    )
    assert runtime.account_json(both)["services"]["mail"]["send"] is True
    outbox.enabled = False
    assert runtime.account_json(both)["services"]["mail"]["send_available"] is False


def test_the_shared_clients_are_the_default_and_empty_turns_a_sign_in_off(tmp_path, monkeypatch):
    for name in ("GOOGLE_IOS_CLIENT_ID", "MICROSOFT_CLIENT_ID", "HOME_LATITUDE"):
        monkeypatch.delenv(name, raising=False)
    shared = env(tmp_path)
    assert shared.microsoft_client_id == LINEUP_MICROSOFT_CLIENT_ID
    assert shared.microsoft_tenant == "common" and shared.google_ios_client_id

    dotenv = tmp_path / ".env"
    dotenv.write_text("MICROSOFT_CLIENT_ID=\nGOOGLE_IOS_CLIENT_ID=own.apps\nHOME_LATITUDE=\n")
    values = {"agent_api_token": "t" * 40, "llm_api_key": "k"}
    from_file = Settings(_env_file=str(dotenv), **values)
    assert from_file.microsoft_client_id == "" and from_file.google_ios_client_id == "own.apps"
    # Every other empty value still means "not set".
    assert from_file.home_latitude is None
    # The environment wins over the file, set empty or not.
    monkeypatch.setenv("GOOGLE_IOS_CLIENT_ID", "")
    monkeypatch.setenv("MICROSOFT_CLIENT_ID", "own-entra-app")
    from_env = Settings(_env_file=str(dotenv), **values)
    assert from_env.google_ios_client_id == "" and from_env.microsoft_client_id == "own-entra-app"


OUTLOOK_IMAP = "https://outlook.office.com/IMAP.AccessAsUser.All"
OUTLOOK_SMTP = "https://outlook.office.com/SMTP.Send"
MS_TOKEN_URL = "https://login.microsoftonline.com/common/oauth2/v2.0/token"


def microsoft_account(scope: str) -> dict:
    return fastmail_account(
        provider="microsoft",
        label="Outlook",
        address="jo@outlook.example",
        username="jo@outlook.example",
        auth="oauth",
        secret="M.refresh",
        scope=scope,
        imap={"host": "outlook.office365.com", "port": 993},
        smtp={"host": "smtp.office365.com", "port": 587},
    )


async def test_a_microsoft_mailbox_signed_in_read_only_must_sign_in_again_to_send(tmp_path):
    microsoft = microsoft_account(f"openid {OUTLOOK_IMAP} offline_access")
    runtime = runtime_with(tmp_path, microsoft)
    runtime.outbox = MailOutbox(tmp_path / SEND_FILE, [])
    with pytest.raises(AccountError) as refused:
        await runtime.update("acc_0000000f", {"services": {"mail": {"send": True}}})
    assert refused.value.code == "cannot_send" and "sign in to it again" in refused.value.detail
    # Its renewals never ask for more than was granted.
    assert runtime.tokens(microsoft).purposes["mail"] == f"{OUTLOOK_IMAP} offline_access"


@respx.mock
async def test_a_microsoft_mailbox_signed_in_to_write_sends_over_smtp_with_its_token(
    tmp_path, monkeypatch
):
    renewed = respx.post(MS_TOKEN_URL).respond(
        200, json=json.loads((FIXTURES / "microsoft-token-outlook.json").read_text())
    )
    microsoft = microsoft_account(f"openid {OUTLOOK_IMAP} {OUTLOOK_SMTP} offline_access")
    runtime = runtime_with(tmp_path, microsoft)
    assert runtime.settings.microsoft_client_id == LINEUP_MICROSOFT_CLIENT_ID
    runtime.outbox = MailOutbox(tmp_path / SEND_FILE, [])
    account = await runtime.update("acc_0000000f", {"services": {"mail": {"send": True}}})
    assert runtime.account_json(account)["services"]["mail"]["send"] is True

    built = runtime.mail_account(account)
    assert built is not None and built.oauth_sends
    said = recorded(monkeypatch, "office365_accepted")
    assert smtp_send(built, built.address, ["max@example.com"], b"x", strings("en")) == []

    form = parse_qs(renewed.calls.last.request.content.decode())
    assert form["scope"] == [f"{OUTLOOK_IMAP} {OUTLOOK_SMTP} offline_access"]
    assert form["client_id"] == [LINEUP_MICROSOFT_CLIENT_ID]
    sasl = base64.b64decode(said[1][1].removeprefix("XOAUTH2 ")).decode()
    assert sasl == (
        "user=jo@outlook.example\x01auth=Bearer EwBwA8l6BAAU_fictional_outlook_access_token\x01\x01"
    )
    # Microsoft rotated the refresh token: the new one is kept.
    assert runtime.accounts[0]["secret"] == "M.C507_fictional_rotated_refresh_token"


async def test_a_mail_only_microsoft_sign_in_keeps_its_first_token_for_mail(tmp_path):
    runtime = runtime_with(tmp_path)
    tokens = Tokens(
        refresh_token="M.refresh",
        scope="",
        access_token="outlook-token",
        expires_at=0,
        id_token=id_token(preferred_username="jo@outlook.example"),
    )
    requested = f"openid profile email offline_access {OUTLOOK_IMAP}"
    choices = {"mail": {"on": True}}
    account = await runtime.add_oauth("microsoft", tokens, "device", choices, "d_1", requested)
    manager = runtime.tokens(account)
    # No token endpoint is mocked: the seeded token is the one used, for mail only.
    assert manager.access_token_sync("mail") == "outlook-token"
    assert "calendar" not in manager._cache


async def test_env_send_settings_reach_the_mailbox(tmp_path):
    settings = icloud(
        tmp_path,
        mail={"send": True, "smtp_username": "sam@icloud.example", "smtp_password": "smtp-pw"},
    )
    runtime = open_accounts(settings, None, check=no_check)
    (mailbox,) = runtime.mail_accounts()
    assert mailbox.send is True and mailbox.smtp_server == "smtp.mail.me.com"
    assert mailbox.smtp_username == "sam@icloud.example"
    assert mailbox.smtp_password is not None
    assert mailbox.smtp_password.get_secret_value() == "smtp-pw"
    assert "smtp-pw" not in (tmp_path / ACCOUNTS_FILE).read_text()


async def test_an_smtp_port_mailaccount_refuses_is_refused_when_added(tmp_path):
    runtime = runtime_with(tmp_path)
    body = {
        "provider": "other",
        "address": "jo@example.com",
        "password": "pw",
        "imap": {"host": "imap.example.com"},
        "smtp": {"host": "smtp.example.com", "port": 993},
        "services": {"mail": {"on": True}},
    }
    with pytest.raises(AccountError) as refused:
        await runtime.add_password(body, "d_1")
    assert refused.value.field == "smtp"
    account = await runtime.add_password({**body, "smtp": {"host": "smtp.example.com"}}, "d_1")
    assert account["smtp"] == {"host": "smtp.example.com", "port": 587}


# --- Gmail stays on an app password ----------------------------------------------------------


async def test_the_google_sign_in_gives_the_calendar_and_gmail_takes_an_app_password(tmp_path):
    runtime = runtime_with(
        tmp_path, google_account(), google_web_client_id="web", public_url="https://hub.example"
    )
    (google,) = [p for p in runtime.providers_json() if p["id"] == "google"]
    assert google["oauth_services"] == ["calendar"] and google["password_services"] == ["mail"]
    assert "mail" not in google["oauth"]["app"]["scopes"]
    # A sign-in made with the mail scope before still reads no mail.
    assert runtime.mail_accounts() == []
    assert runtime.account_json(runtime.accounts[0])["services"]["mail"] is None
    for start in (runtime.google_web, lambda body: runtime.google_app(body, "d_1")):
        with pytest.raises(AccountError) as refused:
            result = start({"services": {"mail": {"on": True}, "calendar": {"on": True}}})
            if hasattr(result, "__await__"):
                await result
        assert refused.value.code == "not_available"
    flow = runtime.google_web({"services": {"calendar": {"on": True}}})
    assert "mail.google.com" not in (flow.authorize_url or "")

    opted = runtime_with(tmp_path, google_account(), google_mail_oauth=True)
    (google,) = [p for p in opted.providers_json() if p["id"] == "google"]
    assert google["oauth_services"] == ["mail", "calendar"]
    assert google["oauth"]["app"]["scopes"]["mail"] == "https://mail.google.com/"


async def test_gmail_on_a_password_and_its_calendar_signed_in_are_two_accounts(tmp_path):
    runtime = runtime_with(tmp_path)
    gmail = await runtime.add_password(
        {
            "provider": "google",
            "address": "sam@example.com",
            "password": "gmail-app-password",
            "services": {"mail": {"on": True}},
        },
        "d_1",
    )
    tokens = Tokens(
        refresh_token="1//cal",
        scope="openid email https://www.googleapis.com/auth/calendar.readonly",
        access_token=None,
        expires_at=0,
        id_token=id_token(email="sam@example.com"),
    )
    calendar = await runtime.add_oauth("google", tokens, "ios", {}, "d_1", tokens.scope)
    assert calendar["id"] != gmail["id"] and len(runtime.accounts) == 2
    assert gmail["auth"] == "password" and gmail["secret"] == "gmail-app-password"
    (mailbox,) = runtime.mail_accounts()
    assert mailbox.password is not None and mailbox.oauth is None


def test_an_env_gmail_on_oauth_needs_the_opt_in(tmp_path):
    entry = {
        "name": "Gmail",
        "host": "imap.gmail.com",
        "username": "sam@example.com",
        "oauth": "google",
    }
    runtime = runtime_with(tmp_path, google_account(), mail_accounts=[entry])
    assert runtime.mail_accounts() == []
    opted = runtime_with(tmp_path, google_account(), mail_accounts=[entry], google_mail_oauth=True)
    assert [m.name for m in opted.mail_accounts()] == ["Google", "Gmail"]


async def test_writing_needs_the_permission_signed_in_for(tmp_path):
    read_only = google_account(
        scope="openid email https://www.googleapis.com/auth/calendar.readonly"
    )
    read_only["calendar"]["access"] = "read"
    runtime = runtime_with(tmp_path, read_only)
    with pytest.raises(AccountError) as refused:
        await runtime.update("acc_0000000a", {"services": {"calendar": {"access": "write"}}})
    assert refused.value.code == "reauthorize"
    # A read-only sign-in writes to no calendar, whatever the list says.
    assert runtime.calendar.writable_names() == []


def test_a_token_signed_in_with_the_old_read_scope_still_reads(tmp_path):
    old = google_account(scope="openid email https://www.googleapis.com/auth/calendar.readonly")
    runtime = runtime_with(tmp_path, old)
    assert runtime._granted(old, "calendar_read")
    assert not runtime._granted(old, "calendar_write")
    only_list = google_account(
        scope="openid email https://www.googleapis.com/auth/calendar.calendarlist.readonly"
    )
    assert not runtime._granted(only_list, "calendar_read")
    assert runtime._granted(google_account(), "calendar_read")


async def test_one_default_calendar_across_the_accounts(tmp_path):
    other = google_account(id="acc_0000000c", label="Work", address="sam@work.example")
    other["calendar"]["calendars"][0]["default"] = False
    runtime = runtime_with(tmp_path, google_account(), other)
    await runtime.update(
        "acc_0000000c",
        {"services": {"calendar": {"calendars": [{"id": "primary", "default": True}]}}},
    )
    defaults = [
        (a["id"], c["id"])
        for a in runtime.accounts
        for c in a["calendar"]["calendars"]
        if c["default"]
    ]
    assert defaults == [("acc_0000000c", "primary")]


@respx.mock
async def test_oauth_sign_in_lists_the_calendars_and_a_second_one_replaces_the_token(tmp_path):
    google_token_route()
    respx.get(f"{GOOGLE_API}/users/me/calendarList").respond(
        200,
        json={
            "items": [
                {"id": "sam@example.com", "summary": "Sam", "accessRole": "owner", "primary": True},
                {"id": "team", "summary": "Team", "accessRole": "reader"},
            ]
        },
    )
    runtime = runtime_with(tmp_path)
    tokens = Tokens(
        refresh_token="1//first",
        scope="openid email https://www.googleapis.com/auth/calendar.events "
        "https://www.googleapis.com/auth/calendar.calendarlist.readonly",
        access_token="ya29.a",
        expires_at=9e12,
        id_token=id_token(email="sam@example.com"),
    )
    choices = {"calendar": {"on": True, "access": "write"}}
    account = await runtime.add_oauth("google", tokens, "ios", choices, "d_1", tokens.scope)
    calendars = runtime.account_json(account)["services"]["calendar"]["calendars"]
    assert [(c["name"], c["show"], c["write"], c["default"]) for c in calendars] == [
        ("Sam", True, True, True),
        ("Team", False, False, False),
    ]
    assert runtime.account_json(account)["services"]["mail"] is None
    tokens.refresh_token = "1//second"
    again = await runtime.add_oauth("google", tokens, "ios", {}, "d_1", tokens.scope)
    assert again["id"] == account["id"] and len(runtime.accounts) == 1
    assert again["secret"] == "1//second"


async def test_the_tools_follow_the_accounts_without_a_restart(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    settings = env(tmp_path)
    runtime = open_accounts(settings, None, check=no_check)
    registry = main.build_registry(settings, None, None, None, accounts=runtime)
    assert "get_recent_emails" not in registry.names()
    assert "get_calendar_events" not in registry.names()
    account = await runtime.add_password(
        {
            "provider": "other",
            "address": "jo@example.com",
            "password": "pw",
            "imap": {"host": "imap.example.com"},
            "caldav_url": "https://dav.example.com/",
            "services": {"mail": {"on": True, "access": "write"}},
        },
        "d_1",
    )
    assert {"get_recent_emails", "save_email_draft"} <= registry.names()
    # Sending: the outbox was there from the start, and now has a mailbox that may send.
    assert runtime.outbox is registry.mail_outbox and runtime.send_available
    assert "send_email_draft" in registry.names()
    assert [m.name for m in registry.mail_outbox.mailboxes] == [account["label"]]
    await runtime.update(account["id"], {"paused": True})
    assert "send_email_draft" not in registry.names()
    assert "get_recent_emails" not in registry.names()
    await runtime.update(account["id"], {"paused": False})
    assert "get_recent_emails" in registry.names()
    await runtime.remove(account["id"])
    assert "get_recent_emails" not in registry.names()


def test_env_accounts_still_give_the_same_tools(tmp_path):
    settings = icloud(tmp_path, caldav_write=True)
    registry = main.build_registry(settings, None, None, None)
    assert {"get_calendar_events", "create_calendar_event", "get_recent_emails"} <= registry.names()


# --- Hosts typed in the app never reach the server's own network -------------------------------


def other(**typed) -> dict:
    return {
        "provider": "other",
        "address": "jo@example.com",
        "password": "pw",
        "services": {"mail": {"on": True}, "calendar": {"on": True}},
        **typed,
    }


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "169.254.169.254",
        "10.0.0.5",
        "192.168.1.50",
        "::1",
        "::ffff:127.0.0.1",
        "0.0.0.0",  # noqa: S104
    ],
)
async def test_a_typed_host_resolving_to_the_servers_network_is_refused(
    tmp_path, monkeypatch, address
):
    async def resolve(host: str, port: int) -> list[str]:
        return [PUBLIC_IP, address] if host == "imap.inside.example" else [PUBLIC_IP]

    monkeypatch.setattr(dev_providers, "resolve", resolve)
    checked: list[str] = []

    async def check(account, password, services) -> None:
        checked.append(account["id"])

    runtime = open_accounts(env(tmp_path), None, check=check)
    with pytest.raises(AccountError) as refused:
        await runtime.add_password(other(imap={"host": "imap.inside.example"}), "d_1")
    assert refused.value.field == "imap" and address not in refused.value.detail
    assert checked == [] and runtime.accounts == []


@pytest.mark.parametrize(
    ("typed", "field"),
    [
        ({"imap": {"host": "imap.example.com", "port": 22}}, "imap"),
        (
            {
                "imap": {"host": "imap.example.com"},
                "smtp": {"host": "smtp.example.com", "port": 6379},
            },
            "smtp",
        ),
        (
            {"imap": {"host": "imap.example.com"}, "caldav_url": "https://dav.example.com:2375/"},
            "caldav_url",
        ),
    ],
)
async def test_a_typed_host_on_another_port_is_refused(tmp_path, typed, field):
    runtime = open_accounts(env(tmp_path), None, check=no_check)
    with pytest.raises(AccountError) as refused:
        await runtime.add_password(other(**typed), "d_1")
    assert refused.value.field == field and runtime.accounts == []


async def test_a_name_that_does_not_resolve_is_refused(tmp_path, monkeypatch):
    async def resolve(host: str, port: int) -> list[str]:
        raise OSError("no such name")

    monkeypatch.setattr(dev_providers, "resolve", resolve)
    runtime = open_accounts(env(tmp_path), None, check=no_check)
    with pytest.raises(AccountError) as refused:
        await runtime.add_password(other(imap={"host": "imap.nowhere.example"}), "d_1")
    assert refused.value.code == "invalid" and refused.value.field == "imap"


async def test_the_providers_own_hosts_are_not_resolved(tmp_path, monkeypatch):
    async def resolve(host: str, port: int) -> list[str]:
        raise AssertionError(f"resolved {host}")

    monkeypatch.setattr(dev_providers, "resolve", resolve)
    runtime = open_accounts(env(tmp_path), None, check=no_check)
    body = {
        "provider": "fastmail",
        "address": "jo@example.com",
        "password": "pw",
        "services": {"mail": {"on": True}},
    }
    account = await runtime.add_password(body, "d_1")
    assert account["imap"]["host"] == "imap.fastmail.com"
