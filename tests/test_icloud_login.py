import logging
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from conftest import FakeLLM, text_response, tool_response
from fastapi.testclient import TestClient
from test_api import StubAgent, base_env

from intelligent_home_agent import main
from intelligent_home_agent.agent import Agent
from intelligent_home_agent.config import get_settings
from intelligent_home_agent.conversations import Conversation
from intelligent_home_agent.icloud_web import (
    RENEW,
    ICloudLogin,
    ICloudWeb,
    build_icloud_login_tools,
    find_my_renew,
    renew,
)
from intelligent_home_agent.prompts import PromptConfig
from intelligent_home_agent.tools import ToolContext, ToolError, ToolRegistry
from intelligent_home_agent.tools.reminders import ICloudReminders

pytest.importorskip("pyicloud", reason="needs the apple extra")

CODE = "123456"


class FakeApple:
    """pyicloud's service through a login: the password, then the code on the devices."""

    def __init__(self, password, *, two_fa=True, lists=("Shopping", "General")):
        self._password_raw = password
        self.data = {"ok": 1}
        self.requires_2sa = False
        self.requires_2fa = two_fa
        self.is_trusted_session = not two_fa
        self.codes_requested = 0
        self.codes_tried = []
        self.reminders = SimpleNamespace(lists=lambda: [SimpleNamespace(title=t) for t in lists])

    def request_2fa_code(self):
        self.codes_requested += 1
        return True

    def validate_2fa_code(self, code):
        self.codes_tried.append(code)
        if code != CODE:
            return False
        self.requires_2fa = False
        self.is_trusted_session = True
        return True

    def trust_session(self):
        self.is_trusted_session = True
        return True


class Opener:
    def __init__(self, **apple):
        self.apple = apple
        self.calls = []
        self.made = None

    def __call__(self, apple_id, session_dir, password=None):
        from pyicloud.exceptions import PyiCloudFailedLoginException

        self.calls.append((apple_id, session_dir, password is not None))
        if password is None:
            raise PyiCloudFailedLoginException("No password set")
        if password != "right":
            raise PyiCloudFailedLoginException("Invalid email/password combination.")
        self.made = FakeApple(password, **self.apple)
        return self.made


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def setup(**apple):
    opener = Opener(**apple)
    icloud = ICloudWeb("sam@example.com", "data/icloud-web", opener=opener)
    clock = Clock()
    login = ICloudLogin(icloud, "https://agent.example.com/", opener=opener, clock=clock)
    return icloud, login, opener, clock


def state_of(link):
    return parse_qs(urlsplit(link).query)["state"][0]


async def test_the_password_on_the_page_then_the_code_in_the_chat_bring_reminders_back():
    icloud, login, opener, _ = setup()
    reminders = ICloudReminders(icloud, [], None)
    with pytest.raises(ToolError) as expired:
        await reminders.list_names()
    # The expiry says the chat can redo the login, and still gives the server's command.
    assert "icloud_login" in str(expired.value)
    assert "python -m intelligent_home_agent.icloud_web" in str(expired.value)

    link = login.link()
    assert link.startswith("https://agent.example.com/v1/icloud/login?state=")
    state = state_of(link)
    assert login.link_valid(state)

    assert await login.submit_password(state, "right") == "code_needed"
    assert opener.calls[-1] == ("sam@example.com", "data/icloud-web", True)
    assert opener.made.codes_requested == 1
    # The agent never keeps the password, not even in pyicloud's service.
    assert opener.made._password_raw is None
    assert not login.link_valid(state)
    assert login.code_waiting

    done = await login.finish(" 123 456 ")
    assert done == {"status": "connected", "reminders_lists": 2}
    assert opener.made.codes_tried == [CODE]
    assert not login.code_waiting

    # The running clients serve from the new session, with no restart and no new login.
    calls = len(opener.calls)
    assert await icloud.run(lambda api: api is opener.made)
    assert len(opener.calls) == calls


async def test_a_trusted_login_needs_no_code():
    icloud, login, opener, _ = setup(two_fa=False)
    assert await login.submit_password(state_of(login.link()), "right") == "connected"
    assert not login.code_waiting
    assert await icloud.run(lambda api: api is opener.made)


async def test_a_link_works_once_and_not_after_ten_minutes():
    _, login, opener, clock = setup()
    state = state_of(login.link())
    with pytest.raises(ToolError, match="Apple refused the password"):
        await login.submit_password(state, "wrong")
    with pytest.raises(ToolError, match="unknown or expired"):
        await login.submit_password(state, "right")
    assert opener.made is None

    late = state_of(login.link())
    clock.now += ICloudLogin.VALID_SECONDS + 1
    assert not login.link_valid(late)
    with pytest.raises(ToolError, match="unknown or expired"):
        await login.submit_password(late, "right")
    with pytest.raises(ToolError, match="unknown or expired"):
        await login.submit_password("forged", "right")


async def test_a_wrong_code_can_be_retried_a_few_times_then_the_login_starts_again():
    icloud, login, _, _ = setup()
    await login.submit_password(state_of(login.link()), "right")
    for _ in range(ICloudLogin.CODE_TRIES - 1):
        with pytest.raises(ToolError, match="refused this code"):
            await login.finish("000000")
    with pytest.raises(ToolError, match="too many times"):
        await login.finish("000000")
    with pytest.raises(ToolError, match="No iCloud login is waiting"):
        await login.finish(CODE)
    with pytest.raises(ToolError):
        await icloud.run(lambda api: api)


async def test_a_code_after_ten_minutes_is_refused():
    _, login, _, clock = setup()
    await login.submit_password(state_of(login.link()), "right")
    clock.now += ICloudLogin.VALID_SECONDS + 1
    with pytest.raises(ToolError, match="No iCloud login is waiting"):
        await login.finish(CODE)


async def test_the_tool_gives_a_link_then_takes_the_code(ctx):
    _, login, _, _ = setup()
    (tool,) = build_icloud_login_tools(login)
    given = await tool.handler({}, ctx)
    assert "never in the chat" in given["note"]
    await login.submit_password(state_of(given["link"]), "right")
    assert (await tool.handler({"code": CODE}, ctx))["status"] == "connected"
    assert "password" not in tool.input_schema["properties"]


async def test_the_tool_waits_for_the_user_in_a_task():
    _, login, _, _ = setup()
    (tool,) = build_icloud_login_tools(login)
    task = ToolContext(conversation=Conversation(id="t", turn=1), scheduled=True)
    with pytest.raises(ToolError, match="not from a task"):
        await tool.handler({}, task)


def test_the_messages_name_the_chat_login_only_when_it_exists():
    assert "icloud_login" not in RENEW
    assert "icloud_login" in renew(chat=True)
    assert "icloud_login" in find_my_renew(chat=True)
    assert "Logged in" in renew(chat=True)


async def test_the_log_never_shows_the_code(caplog):
    _, login, _, _ = setup()
    await login.submit_password(state_of(login.link()), "right")
    fake = FakeLLM([tool_response(("t1", "icloud_login", {"code": CODE})), text_response("Done.")])
    agent = Agent(
        fake,
        ToolRegistry(build_icloud_login_tools(login)),
        PromptConfig(assistant_name="Assistant", language="en", timezone="Europe/Paris"),
        model="test-model",
        max_tokens=256,
        max_tool_iterations=4,
        max_history_messages=40,
    )
    with caplog.at_level(logging.INFO):
        await agent.ask(Conversation(id="c"), f"The code is {CODE[:3]} {CODE[3:]}")
    assert "icloud_login" in caplog.text
    assert CODE not in caplog.text


def test_the_tool_needs_an_https_public_address(monkeypatch, tmp_path):
    base_env(monkeypatch)
    monkeypatch.setenv("ICLOUD_APPLE_ID", "sam@example.com")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    for url, there in [("", False), ("http://192.0.2.10", False), ("https://a.example", True)]:
        monkeypatch.setenv("PUBLIC_URL", url)
        registry = main.build_registry(main.Settings(_env_file=None), None, None, None)
        assert ("icloud_login" in registry.names()) is there
        assert (registry.icloud_login is not None) is there


@pytest.fixture
def client(monkeypatch):
    base_env(monkeypatch)
    monkeypatch.setenv("ASSISTANT_NAME", "Nova")
    get_settings.cache_clear()
    _, login, opener, _ = setup()
    stub = StubAgent()
    stub.tools = SimpleNamespace(jobs=[], icloud_login=login)
    monkeypatch.setattr(main, "build_agent", lambda settings, ha, http, home=None: stub)
    with TestClient(main.app) as test_client:
        test_client.login = login
        yield test_client
    get_settings.cache_clear()


def test_the_page_takes_the_password_once(client):
    login = client.login
    state = state_of(login.link())

    page = client.get(f"/v1/icloud/login?state={state}")
    assert page.status_code == 200
    assert 'type="password"' in page.text and "<b>sam@example.com</b>" in page.text
    assert page.headers["cache-control"] == "no-store"
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]

    sent = client.post("/v1/icloud/login", data={"state": state, "password": "right"})
    assert sent.status_code == 200
    assert "give it to Nova" in sent.text
    assert "right" not in sent.text
    assert login.code_waiting

    again = client.post("/v1/icloud/login", data={"state": state, "password": "right"})
    assert again.status_code == 400
    assert client.get(f"/v1/icloud/login?state={state}").status_code == 400
    assert client.get("/v1/icloud/login?state=forged").status_code == 400


def test_the_page_refuses_a_wrong_password_and_a_huge_body(client):
    login = client.login
    state = state_of(login.link())
    refused = client.post("/v1/icloud/login", data={"state": state, "password": "wrong"})
    assert refused.status_code == 400
    assert not login.code_waiting
    huge = client.post("/v1/icloud/login", content=b"x" * 5000)
    assert huge.status_code == 413


def test_without_the_chat_login_there_is_no_page(monkeypatch):
    base_env(monkeypatch)
    get_settings.cache_clear()
    stub = StubAgent()
    stub.tools = SimpleNamespace(jobs=[])
    monkeypatch.setattr(main, "build_agent", lambda settings, ha, http, home=None: stub)
    with TestClient(main.app) as client:
        assert client.get("/v1/icloud/login?state=x").status_code == 404
    get_settings.cache_clear()


def test_the_access_log_never_shows_the_links_state():
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("192.0.2.7:5", "GET", "/v1/icloud/login?state=s7", "1.1", 200),
        None,
    )
    for f in logging.getLogger("uvicorn.access").filters:
        f.filter(record)
    assert record.getMessage() == '192.0.2.7:5 - "GET /v1/icloud/login HTTP/1.1" 200'
