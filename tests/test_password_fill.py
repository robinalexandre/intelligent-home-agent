"""Logins filled in the remote browser (password_fill.py, vaults.py, hub_password_fill.py,
tools/vault_fill.py, docs/browser.md): only on the origin the user was shown, checked when
typing; never into a frame; the values never in a log, an answer, a tool result or the
transcript; the vaults off by default, matched by exact registrable domain, read through
recorded answers only."""

import asyncio
import json
import logging
import os
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from lineup_agent import main, password_fill
from lineup_agent.config import Settings, get_settings
from lineup_agent.conversations import Conversation
from lineup_agent.password_fill import (
    Filler,
    FillRefused,
    Secret,
    VaultLogin,
    origin_of,
    registrable,
)
from lineup_agent.tools.base import ToolContext, ToolError, ToolRegistry
from lineup_agent.tools.browser import _SNAPSHOT_JS
from lineup_agent.tools.vault_fill import build_vault_fill_tools
from lineup_agent.vaults import BitwardenVault, OnePasswordVault, build_vaults
from tests import test_hub_features
from tests.test_hub_guides import BASE

USER = "sam@example.com"
PASSWORD = "Tr0ub4dor&3-not-real"
FIXTURES = Path(__file__).parent / "fixtures" / "vaults"
HOST = "www.shop.example.com"
SHOP = f"https://{HOST}"

env = pytest.fixture(test_hub_features.env.__wrapped__, name="env")


# --- A stand-in for a page of the remote browser ------------------------------------------------


class FakeElement:
    def __init__(self, page: "FakePage", kind: str) -> None:
        self.page, self.kind = page, kind

    async def fill(self, value: str, **_: object) -> None:
        if self.page.navigate_while_typing:
            self.page.url = "https://evil.example.net/"
            raise RuntimeError(f"Element is not attached to the DOM: fill({value!r})")
        self.page.values[self.kind] = value

    async def evaluate(self, script: str, arg=None) -> None:
        if script == password_fill._ARM_SUBMIT_JS:
            self.page.armed += 1
            return
        if script == password_fill._SUBMIT_FALLBACK_JS:
            if not self.page.enter_submits:
                self.page.fallback_clicks += 1
            return
        if script == password_fill._SUBMIT_JS:
            self.page.clicks += 1
            if self.kind == "username" and self.page.click_next:
                self.page.fields.add("password")
            return
        self.page.marked.add(self.kind)

    async def press(self, key: str, **_: object) -> None:
        self.page.pressed.append((self.kind, key))
        if self.kind == "username" and self.page.password_next:
            # The email step went: the next screen asks for the password.
            self.page.fields.add("password")


class FakeHandle:
    def __init__(self, element: FakeElement | None) -> None:
        self.element = element

    def as_element(self) -> FakeElement | None:
        return self.element

    async def dispose(self) -> None:
        pass


class FakePage:
    """A page whose focused field and fields the test sets; the scripts are told apart by
    what they are, and answer as the real ones do."""

    def __init__(self, url: str = f"{SHOP}/login", focus: str | None = "username") -> None:
        self.url = url
        self.focus = focus
        self.in_frame = False
        self.fields = {"username", "password"}
        self.values: dict[str, str] = {}
        self.marked: set[str] = set()
        self.visible = True
        self.navigate_while_typing = False
        self.pressed: list[tuple[str, str]] = []
        self.password_next = False
        self.click_next = False
        self.clicks = 0
        self.closed = False
        self.code_boxes = 0
        self.entry_asked = False
        self.armed = 0
        self.enter_submits = True
        self.fallback_clicks = 0

    def is_closed(self) -> bool:
        return self.closed

    async def evaluate(self, script: str, arg=None):
        assert script == password_fill._FOCUS_JS
        return {
            "origin": origin_of(self.url),
            "visible": self.visible,
            "focused": self.visible,
            "in_frame": self.in_frame,
            "field": None if self.in_frame else self.focus,
            "code": self.code_boxes > 0 and not self.in_frame,
        }

    async def evaluate_handle(self, script: str, arg=None) -> FakeHandle:
        if script == password_fill._LOGIN_ENTRY_JS:
            self.entry_asked = True
            return FakeHandle(None)
        assert script == password_fill._TARGET_JS
        if origin_of(self.url) != arg["expect"] or self.in_frame:
            return FakeHandle(None)
        want = arg["want"]
        if want == "code":
            if arg["index"] >= self.code_boxes:
                return FakeHandle(None)
            return FakeHandle(
                FakeElement(self, "code" if self.code_boxes == 1 else f"code{arg['index']}")
            )
        return FakeHandle(FakeElement(self, want) if want in self.fields else None)


class FakeBrowser:
    def __init__(self, *pages: FakePage) -> None:
        self.pages = list(pages)
        self.lock = asyncio.Lock()
        self.checked: list[str] = []

    async def open_pages(self):
        return self.pages

    async def page(self):
        return self.pages[0]

    def check_action(self, ctx: ToolContext, url: str) -> None:
        from lineup_agent.tools.browser import RemoteBrowser

        self.checked.append(url)
        RemoteBrowser.check_action(SimpleNamespace(site_of=lambda h: registrable(h) or h), ctx, url)


class FakeVault:
    name = "bitwarden"
    label = "Bitwarden"

    """Logins by exact host, as an item without a match rule of its own."""

    def __init__(self, logins: dict[str, list[tuple[str, str]]]) -> None:
        self.logins_by_site = logins
        self.asked: list[str] = []

    async def logins(self, url: str) -> list[VaultLogin]:
        self.asked.append(url)
        host = origin_of(url).split("://", 1)[-1]
        return [
            VaultLogin(host, Secret(user), Secret(password))
            for user, password in self.logins_by_site.get(host, [])
        ]


# --- The filler ---------------------------------------------------------------------------------


def test_the_site_is_the_registrable_domain_from_the_public_suffix_list():
    assert registrable("www.leclerc.fr") == "leclerc.fr"
    assert registrable("a.b.bank.co.uk") == "bank.co.uk"
    assert registrable("x.github.io") == "x.github.io"
    assert registrable("leclerc.fr.example.com") == "example.com"
    assert registrable("192.0.2.10") == "" and registrable("localhost") == ""
    assert origin_of("https://www.shop.example.com:443/login?next=/") == SHOP
    assert origin_of("http://shop.example.com:8080/") == "http://shop.example.com:8080"
    assert origin_of("about:blank") == "" and origin_of("chrome-error://x") == ""


async def test_the_focused_field_of_the_page_the_user_sees():
    hidden, shown = FakePage("https://other.example.org/"), FakePage()
    hidden.visible = False
    filler = Filler(FakeBrowser(hidden, shown))

    found = await filler.focused()

    assert found == {
        "field": "username",
        "code": False,
        "origin": SHOP,
        "site": "example.com",
        "in_frame": False,
    }


async def test_a_login_is_typed_on_the_origin_shown_and_wiped():
    page = FakePage()
    user, secret = Secret(USER), Secret(PASSWORD)

    filled = await Filler(FakeBrowser(page)).fill(SHOP, user, secret)

    assert filled == ["username", "password"]
    assert page.values == {"username": USER, "password": PASSWORD}
    # The snapshot hides what was filled (tools/browser.py reads the same mark).
    assert page.marked == {"username", "password"}
    assert user.reveal() == "" and secret.reveal() == "" and "Tr0ub" not in repr(secret)


async def test_a_page_that_moved_between_the_sheet_and_the_fill_gets_nothing():
    page = FakePage()
    filler = Filler(FakeBrowser(page))
    shown = await filler.focused()
    # The user tapped Fill after the page went to another site.
    page.url = "https://evil.example.net/login"
    secret = Secret(PASSWORD)

    with pytest.raises(FillRefused) as refused:
        await filler.fill(shown["origin"], None, secret)

    assert refused.value.code == "origin_changed"
    assert page.values == {} and secret.reveal() == ""


async def test_the_same_site_on_another_origin_is_another_origin():
    page = FakePage("https://login.example.com/")
    with pytest.raises(FillRefused) as refused:
        await Filler(FakeBrowser(page)).fill(SHOP, Secret(USER), None)
    assert refused.value.code == "origin_changed" and page.values == {}


async def test_a_field_inside_a_frame_is_refused():
    page = FakePage()
    page.in_frame = True
    filler = Filler(FakeBrowser(page))

    assert (await filler.focused())["in_frame"] is True
    with pytest.raises(FillRefused) as refused:
        await filler.fill(SHOP, Secret(USER), Secret(PASSWORD))

    assert refused.value.code == "in_frame" and page.values == {}


async def test_a_page_leaving_while_typing_is_refused_without_saying_the_value(caplog):
    page = FakePage()
    page.navigate_while_typing = True
    caplog.set_level(logging.DEBUG)

    with pytest.raises(FillRefused) as refused:
        await Filler(FakeBrowser(page)).fill(SHOP, Secret(USER), Secret(PASSWORD))

    assert refused.value.code == "origin_changed"
    assert USER not in caplog.text and PASSWORD not in caplog.text
    assert USER not in str(refused.value) and refused.value.__cause__ is None


async def test_no_login_field_is_said():
    page = FakePage(focus=None)
    page.fields = set()
    with pytest.raises(FillRefused) as refused:
        await Filler(FakeBrowser(page)).fill(SHOP, Secret(USER), Secret(PASSWORD))
    assert refused.value.code == "no_field"


@pytest.fixture(autouse=True)
def quick_submit_check(monkeypatch):
    monkeypatch.setattr(password_fill, "SUBMIT_CHECK_SECONDS", 0)


@pytest.fixture
def quick_steps(monkeypatch):
    monkeypatch.setattr(password_fill, "STEP_SECONDS", 0.2)
    monkeypatch.setattr(password_fill, "STEP_POLL_SECONDS", 0.01)
    monkeypatch.setattr(password_fill, "ENTER_SECONDS", 0.05)


async def test_a_two_step_login_fills_what_the_page_shows(quick_steps):
    page = FakePage()
    page.fields = {"username"}
    assert await Filler(FakeBrowser(page)).fill(SHOP, Secret(USER), Secret(PASSWORD)) == [
        "username"
    ]
    # The email step was sent, the password field never came: nothing more typed.
    assert page.pressed == [("username", "Enter")] and page.values == {"username": USER}


async def test_the_email_then_the_password_of_the_next_screen(quick_steps):
    page = FakePage()
    page.fields = {"username"}
    page.password_next = True

    filled = await Filler(FakeBrowser(page)).fill(SHOP, Secret(USER), Secret(PASSWORD))

    assert filled == ["username", "password"]
    assert page.values == {"username": USER, "password": PASSWORD}
    assert page.pressed == [("username", "Enter")]


async def test_a_next_screen_on_another_origin_gets_no_password(quick_steps, monkeypatch):
    page = FakePage()
    page.fields = {"username"}
    real_press = FakeElement.press

    async def leaves(self, key, **kw):
        await real_press(self, key, **kw)
        self.page.url = "https://sso.example.net/password"
        self.page.fields.add("password")

    monkeypatch.setattr(FakeElement, "press", leaves)

    filled = await Filler(FakeBrowser(page)).fill(SHOP, Secret(USER), Secret(PASSWORD))

    assert filled == ["username"] and "password" not in page.values


async def test_enter_ignored_the_submit_button_is_clicked_once(quick_steps):
    page = FakePage()
    page.fields = {"username"}
    page.click_next = True

    filled = await Filler(FakeBrowser(page)).fill(SHOP, Secret(USER), Secret(PASSWORD))

    assert filled == ["username", "password"] and page.clicks == 1
    assert page.values == {"username": USER, "password": PASSWORD}


async def test_a_page_that_never_moves_gets_one_click_only(quick_steps):
    page = FakePage()
    page.fields = {"username"}

    await Filler(FakeBrowser(page)).fill(SHOP, Secret(USER), Secret(PASSWORD))

    assert page.clicks == 1


async def test_enter_working_means_no_click(quick_steps):
    page = FakePage()
    page.fields = {"username"}
    page.password_next = True

    await Filler(FakeBrowser(page)).fill(SHOP, Secret(USER), Secret(PASSWORD))

    assert page.clicks == 0


def _hop_on_enter(monkeypatch, url: str) -> None:
    real_press = FakeElement.press

    async def hops(self, key, **kw):
        await real_press(self, key, **kw)
        self.page.url = url
        self.page.fields.add("password")

    monkeypatch.setattr(FakeElement, "press", hops)


async def test_the_password_screen_on_a_sibling_subdomain_over_https_gets_the_password(
    quick_steps, monkeypatch
):
    page = FakePage()
    page.fields = {"username"}
    _hop_on_enter(monkeypatch, "https://auth.example.com/u/login/password")

    filled = await Filler(FakeBrowser(page)).fill(SHOP, Secret(USER), Secret(PASSWORD))

    assert filled == ["username", "password"] and page.values["password"] == PASSWORD
    assert page.clicks == 0


@pytest.mark.parametrize(
    "url", ["http://auth.example.com/password", "https://auth.example.com:8443/password"]
)
async def test_a_sibling_subdomain_not_on_plain_https_gets_no_password(
    quick_steps, monkeypatch, url
):
    page = FakePage()
    page.fields = {"username"}
    _hop_on_enter(monkeypatch, url)

    filled = await Filler(FakeBrowser(page)).fill(SHOP, Secret(USER), Secret(PASSWORD))

    assert filled == ["username"] and "password" not in page.values


async def test_a_vault_s_password_follows_to_a_sibling_subdomain_too(quick_steps, monkeypatch):
    page = FakePage()
    page.fields = {"username"}
    _hop_on_enter(monkeypatch, "https://auth.example.com/password")
    vault = FakeVault({HOST: [(USER, PASSWORD)]})

    _, filled = await Filler(FakeBrowser(page), [vault]).fill_from_vault(SHOP)

    assert filled == ["username", "password"] and page.values["password"] == PASSWORD


async def test_two_hosts_under_a_private_suffix_are_two_sites(quick_steps, monkeypatch):
    page = FakePage("https://a.github.io/login")
    page.fields = {"username"}
    _hop_on_enter(monkeypatch, "https://b.github.io/password")

    filled = await Filler(FakeBrowser(page)).fill(
        "https://a.github.io", Secret(USER), Secret(PASSWORD)
    )

    assert filled == ["username"] and "password" not in page.values


async def test_submit_sends_the_form_once_filled():
    page = FakePage()
    filled = await Filler(FakeBrowser(page)).fill(SHOP, Secret(USER), Secret(PASSWORD), submit=True)
    assert filled == ["username", "password"]
    assert page.pressed == [("password", "Enter")]


async def test_a_fill_from_the_chat_goes_to_the_tab_the_assistant_asked_on():
    looked_at = FakePage("https://news.example.org/")
    asked = FakePage()
    asked.visible = False
    filler = Filler(FakeBrowser(looked_at, asked))
    filler.ask(asked)

    assert (await filler.focused(chat=True))["origin"] == SHOP
    assert (await filler.focused())["origin"] == "https://news.example.org"
    assert await filler.fill(SHOP, Secret(USER), None, chat=True) == ["username"]
    assert asked.values == {"username": USER} and looked_at.values == {}
    # A closed tab is forgotten: the chat's fill goes to the tab the user sees.
    asked.closed = True
    assert filler.asked() is None
    assert (await filler.focused(chat=True))["origin"] == "https://news.example.org"


async def test_the_vault_is_asked_for_the_page_s_exact_site_and_fills_it():
    page = FakePage()
    vault = FakeVault({HOST: [(USER, PASSWORD)]})

    name, filled = await Filler(FakeBrowser(page), [vault]).fill_from_vault(SHOP)

    assert (name, filled) == ("bitwarden", ["username", "password"])
    assert vault.asked == [f"{SHOP}/login"]
    assert page.values == {"username": USER, "password": PASSWORD}


async def test_a_page_served_in_clear_text_is_never_filled():
    page = FakePage("http://www.shop.example.com/login")
    vault = FakeVault({HOST: [(USER, PASSWORD)]})
    filler = Filler(FakeBrowser(page), [vault])

    with pytest.raises(FillRefused) as phone:
        await filler.fill("http://www.shop.example.com", Secret(USER), Secret(PASSWORD))
    with pytest.raises(FillRefused) as from_vault:
        await filler.fill_from_vault("http://www.shop.example.com")

    assert phone.value.code == from_vault.value.code == "insecure"
    assert page.values == {} and vault.asked == []


async def test_the_vault_answers_no_login_and_several_logins_without_filling():
    page = FakePage()
    filler = Filler(FakeBrowser(page), [FakeVault({})])
    with pytest.raises(FillRefused) as none:
        await filler.fill_from_vault(SHOP)
    two = Filler(FakeBrowser(page), [FakeVault({HOST: [(USER, "a"), ("jo", "b")]})])
    with pytest.raises(FillRefused) as several:
        await two.fill_from_vault(SHOP)
    assert (none.value.code, several.value.code) == ("no_login", "several_logins")
    assert page.values == {}


async def test_the_vault_is_not_asked_once_the_page_moved():
    page = FakePage("https://evil.example.net/")
    vault = FakeVault({HOST: [(USER, PASSWORD)]})
    with pytest.raises(FillRefused) as refused:
        await Filler(FakeBrowser(page), [vault]).fill_from_vault(SHOP)
    assert refused.value.code == "origin_changed" and vault.asked == []


async def test_a_busy_browser_is_said(monkeypatch):
    monkeypatch.setattr(password_fill, "LOCK_SECONDS", 0.01)
    browser = FakeBrowser(FakePage())
    await browser.lock.acquire()
    with pytest.raises(FillRefused) as refused:
        await Filler(browser).fill(SHOP, Secret(USER), None)
    assert refused.value.code == "busy"


# --- The scripts, in a real Chromium when one is installed --------------------------------------

LOGIN_PAGE = """<html><body>
<form><input id="u" name="email" type="email"><input id="p" type="password">
<button type="button" id="show-in">Show</button>
<button id="go">Sign in</button></form>
<button type="button" id="show-out" aria-controls="p">👁</button>
<button type="button" id="eye" aria-label="Show password">·</button>
<a id="help" href="/help">Help</a>
<iframe src="https://frame.example.org/form"></iframe>
</body></html>"""
FRAME = '<html><body><input id="fu" name="login"><input type="password"></body></html>'
# No form, and an eye of the page's own making that swaps the password field for a new
# text field holding the value: no word, no aria-controls for the click guard to see.
FORMLESS_PAGE = """<html><body>
<div><input id="u" name="email"><span id="box"><input id="p" type="password"></span>
<div class="x1" id="peek">◉</div><div class="x2" id="go">→</div></div>
<script>
document.getElementById('peek').onclick = () => {
  const old = document.querySelector('#box input');
  const shown = document.createElement('input');
  shown.id = 'shown';
  shown.type = 'text';
  shown.value = old.value;
  old.replaceWith(shown);
  for (const name of Object.keys(window)) if (name.startsWith('__lineup')) delete window[name];
  document.querySelectorAll('[data-lineup-mask]').forEach((e) => e.remove());
};
</script>
</body></html>"""
ACCOUNT_PAGE = "<html><body><h1>Your account</h1></body></html>"
# A ticket page with no login form: its "Se connecter" goes to the login page (in a new tab,
# as some sites do), its "Déconnexion" and "Créer un compte" must never be clicked.
EVENT_PAGE = """<html><body>
<a id="out" href="/deconnexion">Déconnexion</a>
<a id="new" href="/inscription">Créer un compte</a>
<a id="in" href="/login" target="_blank">  Se connecter </a>
<h1>Concert</h1></body></html>"""
# Only a way out: nothing to click.
LEAVING_PAGE = """<html><body><a href="/logout">Log out</a><h1>Bye</h1></body></html>"""
# An email step with nothing but type="email" to say so, then the password on the next
# screen of the same page, as single-page logins do.
EMAIL_STEP_PAGE = """<html><body>
<form id="f"><input id="search" name="q" type="search"></form>
<form id="login"><input id="e" type="email"><button>Next</button></form>
<script>
document.getElementById('login').onsubmit = (event) => {
  event.preventDefault();
  setTimeout(() => {
    document.getElementById('login').innerHTML =
      '<input id="p" type="password"><button id="go">Sign in</button>';
  }, 150);
};
</script>
</body></html>"""
# A "show" button that copies the password into a span of the page, and into a field of an
# open shadow root.
SHOWN_PAGE = """<html><body>
<form><input id="u" name="email"><input id="p" type="password"></form>
<p>Your password: <span id="plain"></span></p>
<div id="host"></div>
<button type="button" id="reveal">·</button>
<script>
const root = document.getElementById('host').attachShadow({mode: 'open'});
root.innerHTML = '<input id="deep">';
document.getElementById('reveal').onclick = () => {
  const value = document.getElementById('p').value;
  document.getElementById('plain').textContent = value;
  root.getElementById('deep').value = value;
};
</script>
</body></html>"""


@pytest.fixture
async def real():
    async_api = pytest.importorskip("patchright.async_api")
    async with async_api.async_playwright() as playwright:
        try:
            # A Chromium of the machine's own, when patchright's isn't installed.
            path = os.environ.get("LINEUP_TEST_CHROMIUM") or None
            chromium = await playwright.chromium.launch(executable_path=path)
        except Exception as exc:
            pytest.skip(f"no Chromium to run the page scripts: {exc}")
        page = await chromium.new_page()

        async def serve(route):
            url = route.request.url
            body = (
                FRAME
                if "frame.example.org" in url
                else FORMLESS_PAGE
                if url.endswith("/formless")
                else SHOWN_PAGE
                if "/shown" in url
                else ACCOUNT_PAGE
                if url.endswith("/account")
                else EMAIL_STEP_PAGE
                if url.endswith("/email-step")
                else EVENT_PAGE
                if url.endswith("/event")
                else LEAVING_PAGE
                if url.endswith("/leaving")
                else LOGIN_PAGE
            )
            await route.fulfill(status=200, content_type="text/html", body=body)

        await page.route("**/*", serve)
        await page.goto(f"{SHOP}/login")
        yield page
        await chromium.close()


async def test_real_page_fills_the_form_and_the_snapshot_never_shows_it(real):
    await real.focus("#u")
    filler = Filler(FakeBrowser(real))
    found = await filler.focused()
    assert found["field"] == "username" and found["origin"] == SHOP

    filled = await filler.fill(found["origin"], Secret(USER), Secret(PASSWORD))

    assert filled == ["username", "password"]
    assert await real.input_value("#u") == USER and await real.input_value("#p") == PASSWORD
    snap = json.dumps(await real.evaluate(_SNAPSHOT_JS, {"max": 50, "mark": "data-agent-x"}))
    assert USER not in snap and PASSWORD not in snap


async def test_real_page_focus_in_a_frame_is_refused(real):
    frame = real.frames[1]
    await frame.focus("#fu")
    filler = Filler(FakeBrowser(real))
    found = await filler.focused()
    assert found["in_frame"] is True and found["field"] is None

    with pytest.raises(FillRefused) as refused:
        await filler.fill(SHOP, Secret(USER), Secret(PASSWORD))

    assert refused.value.code == "in_frame"
    assert await frame.input_value("#fu") == "" and await real.input_value("#u") == ""


async def test_real_page_holding_a_login_refuses_what_looks_like_a_show_password(real):
    from lineup_agent.password_fill import login_held
    from lineup_agent.tools.browser import _CLICK_GUARD_JS

    assert await login_held(real) is False
    await real.focus("#u")
    await Filler(FakeBrowser(real)).fill(SHOP, Secret(USER), Secret(PASSWORD))

    assert await login_held(real) is True
    verdicts = {
        name: await real.locator(f"#{name}").evaluate(_CLICK_GUARD_JS)
        for name in ("go", "show-in", "p", "show-out", "eye", "help")
    }
    assert verdicts == {
        "go": "ok",
        "show-in": "toggle",
        "p": "ok",
        "show-out": "toggle",
        "eye": "toggle",
        "help": "ok",
    }
    await real.goto(f"{SHOP}/account")
    assert await login_held(real) is False


async def test_real_held_login_gives_nothing_until_the_raw_page_is_clean(real):
    """While held, no read at all, whatever the page did (a form-less eye the click guard
    can't tell, a span, a shadow root). A same-document address change lets go only once
    the password is nowhere in the raw page, as written, case-folded or URL-encoded."""
    from lineup_agent.password_fill import login_held, login_stuck
    from lineup_agent.tools.browser import ToolError, capture, readable

    await real.goto(f"{SHOP}/shown")
    await real.focus("#u")
    await Filler(FakeBrowser(real)).fill(SHOP, Secret(USER), Secret(PASSWORD))
    await real.click("#reveal")
    for read in (readable(real), capture(real, type="png")):
        with pytest.raises(ToolError, match="Login in progress"):
            await read

    async def moved(script):
        await real.evaluate(script)
        await real.evaluate("history.pushState({}, '', '/step-' + Math.random())")
        return await login_held(real)

    assert await moved("0") is True and login_stuck(real)  # a span and a shadow root show it
    await real.evaluate(
        "document.getElementById('plain').textContent = '';"
        "document.getElementById('host').shadowRoot.getElementById('deep').value = '';"
    )
    value = "document.getElementById('p').value"
    for leak in (
        f"document.title = encodeURIComponent({value}).toLowerCase()",
        f"document.body.dataset.x = {value}.toUpperCase()",
        f"history.replaceState({{}}, '', '/?p=' + encodeURIComponent({value}))",
    ):
        assert await moved(leak) is True, leak
        await real.evaluate("document.title = ''; delete document.body.dataset.x")
    with pytest.raises(ToolError, match="Ask the user to continue"):
        await readable(real)
    assert await moved("document.getElementById('p').value = ''") is False
    await readable(real)  # read again, the second layer's sweep first


async def test_real_form_encoded_or_undecodable_address_keeps_the_hold(real):
    """The address is decoded, not matched against a list of encodings: a password sent in
    a query, form-encoded with '+' for its spaces, is found; one that won't decode holds."""
    from lineup_agent.password_fill import login_held, login_stuck

    password = "open sesame&42"
    await real.goto(f"{SHOP}/shown")
    await real.focus("#u")
    await Filler(FakeBrowser(real)).fill(SHOP, Secret(USER), Secret(password))
    form = "new URLSearchParams({p: document.getElementById('p').value}).toString()"
    assert "+" in await real.evaluate(form)  # open+sesame%2642

    for address in (f"'/next?' + {form}", "'/next#' + " + form, "'/next?x=%E0%A4%A'"):
        await real.evaluate(f"history.pushState({{}}, '', {address})")
        assert await login_held(real) is True and login_stuck(real), address
    await real.evaluate("document.getElementById('p').value = ''")
    await real.evaluate("history.pushState({}, '', '/next?x=1+2')")
    assert await login_held(real) is False


async def test_real_second_layer_hides_a_login_copied_into_a_span_or_a_shadow_root(real):
    """Past a hold, the sweep still blanks a filled login in snapshots and marks it for the
    capture's mask, wherever a page copied it."""
    from lineup_agent.password_fill import login_prints
    from lineup_agent.tools.browser import _SWEEP_JS, _TAG_MASKED_JS, MASK

    await real.goto(f"{SHOP}/shown")
    await real.focus("#u")
    await Filler(FakeBrowser(real)).fill(SHOP, Secret(USER), Secret(PASSWORD))
    await real.click("#reveal")
    assert await real.inner_text("#plain") == PASSWORD
    assert await real.input_value("#host >> #deep") == PASSWORD

    snap = json.dumps(await _snapshot(real), ensure_ascii=False)

    assert PASSWORD not in snap and "Your password: ••••" in snap
    assert await real.evaluate(_SWEEP_JS, login_prints(real)) is True
    await real.evaluate(_TAG_MASKED_JS, MASK)
    assert await real.locator(f"#plain[{MASK}]").count() == 1
    assert await real.locator(f"#host >> #deep[{MASK}]").count() == 1
    assert await real.locator(f"#p[{MASK}]").count() == 1


async def test_real_frames_and_closed_shadow_roots_keep_the_hold(real):
    """Every frame of the page is swept too; one from another origin, or a closed shadow
    root, can't be, so the user goes on in the viewer."""
    from lineup_agent.password_fill import login_held, login_stuck

    async def moved():
        await real.evaluate("history.pushState({}, '', '/step-' + Math.random())")
        return await login_held(real) is True and login_stuck(real)

    await real.focus("#u")  # the login page, with a frame from another origin
    await Filler(FakeBrowser(real)).fill(SHOP, Secret(USER), Secret(PASSWORD))
    await real.evaluate("document.getElementById('p').value = ''")
    assert await moved()

    await real.goto(f"{SHOP}/shown")
    await real.focus("#u")
    await Filler(FakeBrowser(real)).fill(SHOP, Secret(USER), Secret(PASSWORD))
    await real.evaluate(
        "const f = document.createElement('iframe');"
        "f.srcdoc = '<p>' + document.getElementById('p').value + '</p>';"
        "document.getElementById('p').value = '';"
        "document.body.appendChild(f);"
    )
    await real.wait_for_timeout(200)
    assert await moved()  # a frame of the page's own shows it
    await real.evaluate(
        "document.querySelector('iframe').remove();"
        "document.body.appendChild(document.createElement('div')).attachShadow({mode: 'closed'})"
    )
    assert await moved()
    await real.evaluate("document.body.lastElementChild.remove()")
    assert await login_held(real) is True  # no navigation since: still held
    await real.evaluate("history.pushState({}, '', '/done')")
    assert await login_held(real) is False


async def _snapshot(page):
    """The second layer on its own, the hold bypassed."""
    from lineup_agent.password_fill import login_prints
    from lineup_agent.tools.browser import _SWEEP_JS

    await page.evaluate(_SWEEP_JS, login_prints(page))
    return await page.evaluate(_SNAPSHOT_JS, {"max": 50, "mark": "data-agent-x"})


async def test_real_page_with_nothing_focused_fills_its_login_form(real):
    await real.evaluate("document.activeElement && document.activeElement.blur()")
    filler = Filler(FakeBrowser(real))
    found = await filler.focused()
    assert found["field"] == "username"

    assert await filler.fill(SHOP, Secret(USER), Secret(PASSWORD)) == ["username", "password"]
    assert await real.input_value("#u") == USER and await real.input_value("#p") == PASSWORD


async def test_real_email_step_then_password_screen(real, monkeypatch):
    monkeypatch.setattr(password_fill, "STEP_POLL_SECONDS", 0.05)
    await real.goto(f"{SHOP}/email-step")
    # The search box has the focus: the page's login form is still the one filled.
    await real.focus("#search")
    filler = Filler(FakeBrowser(real))
    assert (await filler.focused())["field"] == "username"

    filled = await filler.fill(SHOP, Secret(USER), Secret(PASSWORD))

    assert filled == ["username", "password"]
    assert await real.input_value("#p") == PASSWORD
    assert await real.input_value("#search") == ""


async def test_real_chat_fill_clicks_the_page_s_own_login_link_first(real, monkeypatch):
    monkeypatch.setattr(password_fill, "STEP_POLL_SECONDS", 0.05)
    await real.goto(f"{SHOP}/event")
    filler = Filler(FakeBrowser(real))
    # From the browser's own page, nothing is clicked for the user.
    assert (await filler.focused())["field"] is None
    assert real.url == f"{SHOP}/event"

    found = await filler.focused(chat=True)

    assert found["field"] == "username" and found["origin"] == SHOP
    assert real.url == f"{SHOP}/login"
    assert await filler.fill(SHOP, Secret(USER), Secret(PASSWORD)) == ["username", "password"]


async def test_real_chat_fill_never_clicks_a_way_out(real, monkeypatch):
    monkeypatch.setattr(password_fill, "STEP_POLL_SECONDS", 0.05)
    monkeypatch.setattr(password_fill, "REACH_SECONDS", 0.3)
    await real.goto(f"{SHOP}/leaving")

    found = await Filler(FakeBrowser(real)).focused(chat=True)

    assert found["field"] is None and real.url == f"{SHOP}/leaving"


async def test_real_page_that_moved_on_gets_nothing(real):
    await real.focus("#p")
    shown = await Filler(FakeBrowser(real)).focused()
    assert shown["field"] == "password"
    await real.goto("https://evil.example.net/login")
    await real.focus("#p")

    with pytest.raises(FillRefused) as refused:
        await Filler(FakeBrowser(real)).fill(shown["origin"], None, Secret(PASSWORD))

    assert refused.value.code == "origin_changed" and await real.input_value("#p") == ""


# --- The hub's routes ---------------------------------------------------------------------------


@pytest.fixture
def hub(env):
    with TestClient(main.app) as client:
        test_hub_features._app(client)
        page = FakePage()
        vault = FakeVault({HOST: [(USER, PASSWORD)]})
        filler = Filler(FakeBrowser(page), [vault])
        main.app.state.agent = SimpleNamespace(tools=SimpleNamespace(password_filler=filler))
        yield SimpleNamespace(client=client, page=page, filler=filler, vault=vault)


def test_a_browser_without_a_passkey_check_or_an_untrusted_pairing_fills_nothing(hub):
    from tests.test_hub_passkeys import pair_native, pair_web, web

    _, browser_token = pair_web(hub.client)
    calls = [
        ("get", "/browser/login-field", None),
        ("post", "/browser/fill", {"origin": SHOP, "password": PASSWORD}),
        ("post", "/browser/vault-fill", {"origin": SHOP}),
    ]
    for method, path, body in calls:
        answer = getattr(hub.client, method)(
            f"{BASE}{path}", headers=web(browser_token), **({"json": body} if body else {})
        )
        assert answer.status_code == 403, answer.text
        assert answer.json()["code"] == "no_passkey"
    # A native app paired with a code a browser minted is never trusted either.
    _, native_token = pair_native(hub.client, minter=browser_token)
    answer = hub.client.post(
        f"{BASE}/browser/vault-fill",
        json={"origin": SHOP},
        headers={"Authorization": f"Bearer {native_token}"},
    )
    assert (answer.status_code, answer.json()["code"]) == (403, "untrusted_pairing")
    assert hub.page.values == {} and hub.vault.asked == []


def test_the_app_reads_the_focused_field_and_the_vaults(hub):
    answer = hub.client.get(f"{BASE}/browser/login-field")
    assert answer.status_code == 200, answer.text
    assert answer.json() == {
        "field": "username",
        "code": False,
        "origin": SHOP,
        "site": "example.com",
        "in_frame": False,
        "vaults": ["bitwarden"],
    }


def test_the_app_fills_and_the_values_go_nowhere_else(hub, caplog):
    caplog.set_level(logging.DEBUG)
    body = {"origin": SHOP, "username": USER, "password": PASSWORD}

    answer = hub.client.post(f"{BASE}/browser/fill", json=body)

    assert answer.status_code == 200, answer.text
    assert answer.json() == {
        "status": "filled",
        "filled": ["username", "password"],
        "code_step": True,
    }
    assert hub.page.values == {"username": USER, "password": PASSWORD}
    assert USER not in answer.text and PASSWORD not in answer.text
    assert USER not in caplog.text and PASSWORD not in caplog.text


def test_the_chat_s_fill_goes_to_the_asked_tab_and_sends_the_form(hub, caplog):
    caplog.set_level(logging.DEBUG)
    other = FakePage("https://news.example.org/")
    hub.filler.browser.pages.insert(0, other)
    hub.page.visible = False
    hub.filler.ask(hub.page)

    found = hub.client.get(f"{BASE}/browser/login-field", params={"from": "chat"})
    assert found.json()["origin"] == SHOP
    body = {"origin": SHOP, "username": USER, "password": PASSWORD}
    answer = hub.client.post(f"{BASE}/browser/fill", json={**body, "from": "chat", "submit": True})

    assert answer.status_code == 200, answer.text
    assert hub.page.values == {"username": USER, "password": PASSWORD}
    assert hub.page.pressed == [("password", "Enter")] and other.values == {}
    assert PASSWORD not in caplog.text
    bad = hub.client.post(f"{BASE}/browser/fill", json={**body, "submit": "yes"})
    assert bad.status_code == 422 and PASSWORD not in bad.text


def test_a_moved_page_a_frame_and_bad_values_are_refused_without_the_values(hub, caplog):
    caplog.set_level(logging.DEBUG)
    hub.page.url = "https://evil.example.net/"
    moved = hub.client.post(f"{BASE}/browser/fill", json={"origin": SHOP, "password": PASSWORD})
    hub.page.url = f"{SHOP}/login"
    hub.page.in_frame = True
    framed = hub.client.post(f"{BASE}/browser/fill", json={"origin": SHOP, "password": PASSWORD})
    hub.page.in_frame = False
    hub.page.url = f"http://{HOST}/login"
    clear = hub.client.post(
        f"{BASE}/browser/fill", json={"origin": f"http://{HOST}", "password": PASSWORD}
    )
    clear_vault = hub.client.post(f"{BASE}/browser/vault-fill", json={"origin": f"http://{HOST}"})
    hub.page.url = f"{SHOP}/login"
    long = hub.client.post(f"{BASE}/browser/fill", json={"origin": SHOP, "password": "x" * 2000})
    lines = hub.client.post(
        f"{BASE}/browser/fill", json={"origin": SHOP, "username": USER, "password": "a\nb"}
    )
    empty = hub.client.post(f"{BASE}/browser/fill", json={"origin": SHOP})
    no_origin = hub.client.post(f"{BASE}/browser/fill", json={"password": PASSWORD})

    assert (moved.status_code, moved.json()["code"]) == (409, "origin_changed")
    assert (framed.status_code, framed.json()["code"]) == (409, "in_frame")
    assert (clear.status_code, clear.json()["code"]) == (409, "insecure")
    assert (clear_vault.status_code, clear_vault.json()["code"]) == (409, "insecure")
    assert hub.vault.asked == []
    assert (long.status_code, long.json()["field"]) == (422, "password")
    assert (lines.status_code, lines.json()["field"]) == (422, "password")
    assert empty.status_code == 422 and no_origin.json()["field"] == "origin"
    assert hub.page.values == {}
    for answer in (moved, framed, clear, long, lines, empty, no_origin):
        assert PASSWORD not in answer.text and USER not in answer.text
    assert PASSWORD not in caplog.text and USER not in caplog.text


def test_the_vault_fills_on_the_app_s_tap_with_no_value_through_the_phone(hub):
    answer = hub.client.post(f"{BASE}/browser/vault-fill", json={"origin": SHOP})
    assert answer.status_code == 200, answer.text
    assert answer.json() == {
        "status": "filled",
        "filled": ["username", "password"],
        "vault": "bitwarden",
        "code_step": True,
    }
    assert USER not in answer.text and PASSWORD not in answer.text
    hub.vault.logins_by_site.clear()
    none = hub.client.post(f"{BASE}/browser/vault-fill", json={"origin": SHOP})
    assert (none.status_code, none.json()["code"]) == (409, "no_login")


CODE = "482915"


def test_the_app_learns_the_page_asks_a_code_and_never_clicks_a_way_in_for_it(hub):
    hub.page.focus = None
    hub.page.fields = set()
    hub.page.code_boxes = 1
    hub.filler.ask(hub.page)

    asked = hub.client.get(f"{BASE}/browser/login-field", params={"from": "chat"}).json()
    hub.page.code_boxes = 0
    waiting = hub.client.get(
        f"{BASE}/browser/login-field", params={"from": "chat", "expect": "code"}
    ).json()
    plain = hub.client.get(f"{BASE}/browser/login-field", params={"from": "chat"}).json()

    assert asked["code"] is True and asked["field"] is None
    assert waiting["code"] is False and plain["code"] is False
    # Only the plain read on a page with no login at all went looking for the way in.
    assert hub.page.entry_asked is True
    hub.page.entry_asked = False
    hub.client.get(f"{BASE}/browser/login-field", params={"from": "chat", "expect": "code"})
    hub.page.code_boxes = 1
    hub.client.get(f"{BASE}/browser/login-field", params={"from": "chat"})
    assert hub.page.entry_asked is False


def test_a_code_is_typed_and_sent_on_the_origin_shown_and_goes_nowhere_else(hub, caplog):
    caplog.set_level(logging.DEBUG)
    hub.page.focus = None
    hub.page.fields = set()
    hub.page.code_boxes = 1

    answer = hub.client.post(
        f"{BASE}/browser/fill",
        json={"origin": SHOP, "code": "482 915", "submit": True},
    )

    assert answer.status_code == 200, answer.text
    assert answer.json() == {"status": "filled", "filled": ["code"], "code_step": True}
    assert hub.page.values == {"code": CODE}
    assert hub.page.pressed == [("code", "Enter")] and hub.page.armed == 1
    assert hub.page.marked == {"code"}
    assert CODE not in answer.text and CODE not in caplog.text


def test_a_code_split_in_boxes_goes_one_character_each(hub):
    hub.page.fields = set()
    hub.page.code_boxes = 6

    answer = hub.client.post(f"{BASE}/browser/fill", json={"origin": SHOP, "code": CODE})
    short = hub.client.post(f"{BASE}/browser/fill", json={"origin": SHOP, "code": "1234"})

    assert answer.status_code == 200, answer.text
    assert hub.page.values == {f"code{i}": c for i, c in enumerate(CODE)}
    assert (short.status_code, short.json()["code"]) == (409, "no_field")


def test_a_code_is_refused_with_a_login_on_a_moved_page_a_frame_or_no_field(hub, caplog):
    caplog.set_level(logging.DEBUG)
    hub.page.fields = set()
    hub.page.code_boxes = 1
    both = hub.client.post(
        f"{BASE}/browser/fill", json={"origin": SHOP, "code": CODE, "password": PASSWORD}
    )
    long = hub.client.post(f"{BASE}/browser/fill", json={"origin": SHOP, "code": "1" * 33})
    lines = hub.client.post(f"{BASE}/browser/fill", json={"origin": SHOP, "code": "12\n34"})
    hub.page.url = "https://login.example.com/"
    sibling = hub.client.post(f"{BASE}/browser/fill", json={"origin": SHOP, "code": CODE})
    hub.page.url = f"http://{HOST}/login"
    clear = hub.client.post(f"{BASE}/browser/fill", json={"origin": f"http://{HOST}", "code": CODE})
    hub.page.url = f"{SHOP}/login"
    hub.page.in_frame = True
    framed = hub.client.post(f"{BASE}/browser/fill", json={"origin": SHOP, "code": CODE})
    hub.page.in_frame = False
    hub.page.code_boxes = 0
    none = hub.client.post(f"{BASE}/browser/fill", json={"origin": SHOP, "code": CODE})

    assert (both.status_code, both.json()["field"]) == (422, "code")
    assert (long.status_code, long.json()["field"]) == (422, "code")
    assert (lines.status_code, lines.json()["field"]) == (422, "code")
    assert (sibling.status_code, sibling.json()["code"]) == (409, "origin_changed")
    assert (clear.status_code, clear.json()["code"]) == (409, "insecure")
    assert (framed.status_code, framed.json()["code"]) == (409, "in_frame")
    assert (none.status_code, none.json()["code"]) == (409, "no_field")
    assert hub.page.values == {}
    for answer in (both, long, lines, sibling, clear, framed, none):
        assert CODE not in answer.text and PASSWORD not in answer.text
    assert CODE not in caplog.text and PASSWORD not in caplog.text


async def test_the_final_submit_clicks_the_button_once_only_when_enter_did_nothing():
    swallowed = FakePage()
    swallowed.enter_submits = False
    moved = FakePage()
    moved.enter_submits = False

    real_press = FakeElement.press

    async def navigates(self, key, **kw):
        await real_press(self, key, **kw)
        self.page.url = f"{SHOP}/account"

    await Filler(FakeBrowser(swallowed)).fill(SHOP, None, Secret(PASSWORD), submit=True)
    FakeElement.press = navigates
    try:
        await Filler(FakeBrowser(moved)).fill(SHOP, None, Secret(PASSWORD), submit=True)
    finally:
        FakeElement.press = real_press
    worked = FakePage()
    await Filler(FakeBrowser(worked)).fill(SHOP, None, Secret(PASSWORD), submit=True)

    assert swallowed.fallback_clicks == 1
    assert moved.fallback_clicks == 0 and worked.fallback_clicks == 0


def test_only_a_paired_app_reaches_the_routes(hub):
    bare = {"Authorization": ""}
    assert hub.client.get(f"{BASE}/browser/login-field", headers=bare).status_code == 401
    body = {"origin": SHOP, "password": PASSWORD}
    assert hub.client.post(f"{BASE}/browser/fill", json=body, headers=bare).status_code == 401
    assert hub.page.values == {}


def test_without_a_remote_browser_or_with_the_feature_off_the_routes_answer_404(hub):
    hub.filler.phone = False
    assert hub.client.post(f"{BASE}/browser/fill", json={"origin": SHOP}).status_code == 404
    hub.filler.vaults = []
    assert hub.client.get(f"{BASE}/browser/login-field").status_code == 404
    assert hub.client.post(f"{BASE}/browser/vault-fill", json={"origin": SHOP}).status_code == 404
    main.app.state.agent = SimpleNamespace(tools=SimpleNamespace())
    assert hub.client.get(f"{BASE}/browser/login-field").status_code == 404


# --- The assistant's tool -----------------------------------------------------------------------


def registry_with(page: FakePage, vault: FakeVault) -> ToolRegistry:
    browser = FakeBrowser(page)
    return ToolRegistry(build_vault_fill_tools(browser, Filler(browser, [vault])))


async def test_the_tool_is_there_only_with_a_vault():
    browser = FakeBrowser(FakePage())
    assert build_vault_fill_tools(browser, Filler(browser, [])) == []
    assert build_vault_fill_tools(None, None) == []


async def test_the_assistant_signs_in_within_an_approved_plan_and_never_sees_the_login():
    page = FakePage()
    registry = registry_with(page, FakeVault({HOST: [(USER, PASSWORD)]}))
    conversation = Conversation(id="plan", turn=1)
    ctx = ToolContext(conversation=conversation, approved_plan=f"Sign in at {SHOP}/login")
    ctx.read_page("www.shop.example.com")

    result = await registry.run("browser_sign_in", {}, ctx)

    assert result["status"] == "filled"
    assert page.values == {"username": USER, "password": PASSWORD}
    seen = json.dumps(result) + json.dumps(conversation.messages, default=str)
    assert USER not in seen and PASSWORD not in seen


async def test_no_login_for_the_site_is_all_the_assistant_learns():
    registry = registry_with(FakePage(), FakeVault({"other.example.org": [(USER, PASSWORD)]}))
    ctx = ToolContext(conversation=Conversation(id="p", turn=1), approved_plan=f"Open {SHOP}")
    result = await registry.run("browser_sign_in", {}, ctx)
    assert result["status"] == "no_login_for_this_site" and PASSWORD not in json.dumps(result)


@pytest.mark.parametrize(
    "plan, taint",
    [
        ("", None),  # the user's own request: they fill it from the app
        ("Sign in at https://other.example.org/", None),  # a plan for another site
        ("Sign in at https://shop.example.com/", None),  # the same site, not this host
        (f"Sign in at {SHOP}", "private_read"),  # a mail was read in the request
        (f"Sign in at {SHOP}", "web_read"),
        (f"Sign in at {SHOP}", "hostile_read"),
        (f"Sign in at {SHOP}", "other_site"),
    ],
)
async def test_a_tainted_request_or_one_without_a_plan_for_the_site_cannot_fill(plan, taint):
    page = FakePage()
    vault = FakeVault({HOST: [(USER, PASSWORD)]})
    registry = registry_with(page, vault)
    ctx = ToolContext(conversation=Conversation(id="t", turn=1), approved_plan=plan)
    if taint == "other_site":
        ctx.read_page("news.example.org")
    elif taint:
        setattr(ctx, taint, True)

    with pytest.raises(ToolError):
        await registry.run("browser_sign_in", {}, ctx)

    assert page.values == {} and vault.asked == []


async def test_the_assistant_never_fills_a_page_served_in_clear_text():
    page = FakePage(f"http://{HOST}/login")
    vault = FakeVault({HOST: [(USER, PASSWORD)]})
    plan = ToolContext(conversation=Conversation(id="h", turn=1), approved_plan=f"Open {HOST}")
    with pytest.raises(ToolError):
        await registry_with(page, vault).run("browser_sign_in", {}, plan)
    assert page.values == {} and vault.asked == []


def test_a_login_s_address_matches_its_exact_host_unless_its_rule_says_otherwise():
    from lineup_agent.vaults import BASE_DOMAIN, EXACT, HOST, NEVER, REGEX, STARTS_WITH, match

    page = "https://www.shop.example.com/login?next=/"
    assert match("https://www.shop.example.com/", page)
    assert match("www.shop.example.com", page)
    assert not match("https://shop.example.com/", page)
    assert not match("https://www.shop.example.com/", "https://evil.www.shop.example.com/")
    assert not match("https://www.shop.example.com:8443/", page)
    assert match("https://shop.example.com/", page, BASE_DOMAIN)
    assert match("https://www.shop.example.com/", page, HOST)
    assert match("https://www.shop.example.com/login", page, STARTS_WITH)
    assert not match("https://www.shop.example.com/account", page, STARTS_WITH)
    assert not match("https://www.shop.example.com/login", page, EXACT)
    assert not match(".*", page, REGEX) and not match("https://www.shop.example.com/", page, NEVER)
    assert not match("https://www.shop.example.com/", "")


@pytest.mark.parametrize(
    "page",
    [
        "https://leclerc.fr.evil.example/",  # the stored host as a prefix of another
        "https://leclerc.fr@evil.example/",  # the stored host as a user name
        "https://evil.example/?https://leclerc.fr",
        "https://leclerc.fr:8443/",  # another port
        "http://leclerc.fr/",  # another scheme
        "https://leclerc.fr/accountevil",  # not under /account on a slash
    ],
)
def test_starts_with_and_exact_compare_parsed_addresses_never_text(page):
    from lineup_agent.vaults import EXACT, HOST, STARTS_WITH, match

    for rule in (STARTS_WITH, EXACT):
        assert not match("https://leclerc.fr/account", page, rule)
    if "accountevil" not in page and "?" not in page:
        assert not match("https://leclerc.fr", page, STARTS_WITH)
        assert not match("https://leclerc.fr", page, HOST) or page == "http://leclerc.fr/"
        assert not match("https://leclerc.fr", page) or page == "http://leclerc.fr/"


def test_starts_with_follows_the_path_on_a_slash_boundary():
    from lineup_agent.vaults import EXACT, STARTS_WITH, match

    assert match("https://leclerc.fr/account", "https://leclerc.fr/account", STARTS_WITH)
    assert match("https://leclerc.fr/account", "https://leclerc.fr/account/login", STARTS_WITH)
    assert match("https://leclerc.fr/account/", "https://leclerc.fr/account/x", STARTS_WITH)
    assert match("https://leclerc.fr", "https://leclerc.fr/anything", STARTS_WITH)
    assert match("https://LECLERC.fr:443/a", "https://leclerc.fr./a", EXACT)
    assert match("https://bücher.example/", "https://xn--bcher-kva.example/")
    # Encoded as browsers do (UTS #46, non-transitional), never folded: faß.de is not fass.de.
    assert not match("https://faß.de/", "https://fass.de/")
    assert match("https://faß.de/", "https://xn--fa-hia.de/")
    # A page's host is taken as the browser reports it, ASCII.
    assert not match("https://fass.de/", "https://faß.de/")
    # A user name in the page's address matches nothing, whatever the rule.
    assert not match("https://leclerc.fr/", "https://user@leclerc.fr/")


# --- The vaults ---------------------------------------------------------------------------------

BW_EMAIL = "lineup@example.com"
BW_PASSWORD = "correct horse battery staple"
COLLECTION = "7d3e0c5e-0000-4000-8000-00000000c001"


def recorded(name: str) -> dict:
    data = json.loads((FIXTURES / name).read_text())
    data.pop("_comment", None)
    return data


def bitwarden(collection: str | None = None, password: str = BW_PASSWORD) -> BitwardenVault:
    return BitwardenVault(
        "https://vault.example.com",
        BW_EMAIL,
        "user.00000000-0000-0000-0000-000000000001",
        "client-secret-not-real",
        password,
        collection=collection,
        http=httpx.AsyncClient(),
    )


def serve_bitwarden(router: respx.MockRouter, kind: str = "") -> respx.Route:
    token = router.post("https://vault.example.com/identity/connect/token").respond(
        json=recorded(f"bitwarden{kind}-token.json")
    )
    router.get("https://vault.example.com/api/sync").respond(
        json=recorded(f"bitwarden{kind}-sync.json")
    )
    return token


@pytest.mark.parametrize("kind", ["", "-argon2"])
async def test_bitwarden_finds_the_login_of_the_exact_site_only(kind):
    with respx.mock(assert_all_called=False) as router:
        token = serve_bitwarden(router, kind)
        vault = bitwarden()
        leclerc = await vault.logins("https://www.leclerc.fr/connexion")
        bare = await vault.logins("https://leclerc.fr/")
        subdomain = await vault.logins("https://user-content.www.leclerc.fr/")
        lookalike = await vault.logins("https://leclerc-fr.com/login")
        never = await vault.logins("https://never.example.org/")
        deleted = await vault.logins("https://deleted.example.org/")
        shop = await vault.logins("https://shop.example.com/")
        base = await vault.logins("https://login.basedomain.co.uk/")
        regex = await vault.logins("https://a.regex.example.org/")
        starts = await vault.logins("https://portal.example.org/login?step=1")

    assert [(x.title, x.username.reveal(), x.password.reveal()) for x in leclerc] == [
        ("Leclerc", "sam@example.com", "leclerc-pass-1")
    ]
    # The item's exact host only: not its parent, not a subdomain under it.
    assert bare == [] and subdomain == []
    # The look-alike is its own host; never-match, deleted and regular expressions are skipped.
    assert [x.title for x in lookalike] == ["Look-alike"]
    assert never == [] and deleted == [] and regex == []
    # An organization's login, with a key of its own.
    assert [(x.title, x.password.reveal()) for x in shop] == [("Shop", "shop-pass-2")]
    # An item whose own rule is the base domain, or starts with, follows that rule.
    assert [x.title for x in base] == ["Base domain"]
    assert [x.title for x in starts] == ["Starts with"]
    sent = dict(httpx.QueryParams(token.calls[0].request.content.decode()))
    assert sent["grant_type"] == "client_credentials" and sent["scope"] == "api"


async def test_bitwarden_reads_one_collection_when_told():
    with respx.mock(assert_all_called=False) as router:
        serve_bitwarden(router)
        shop = await bitwarden(COLLECTION).logins("https://shop.example.com/")
        assert [x.title for x in shop] == ["Shop"]
        assert await bitwarden(COLLECTION).logins("https://bank.example.net/") == []
        assert await bitwarden(COLLECTION).logins("https://www.leclerc.fr/") == []


async def test_bitwarden_with_a_wrong_password_reads_nothing():
    from lineup_agent.vaults import VaultError

    with respx.mock(assert_all_called=False) as router:
        serve_bitwarden(router)
        with pytest.raises(VaultError) as failed:
            await bitwarden(password="hunter2-not-it").logins("https://www.leclerc.fr/")
    assert "hunter2" not in str(failed.value)


async def test_bitwarden_cloud_addresses():
    vault = BitwardenVault("https://vault.bitwarden.eu", "a@example.com", "id", "s", "p")
    assert (vault.api, vault.identity) == (
        "https://api.bitwarden.eu",
        "https://identity.bitwarden.eu",
    )
    assert "secret" not in repr(vault) and "p" not in repr(vault).split("(")[0]


def onepassword_client(items: list[dict]):
    """1Password SDK's client as its answers look in onepassword-sdk 0.5 (ItemOverview, Item,
    ItemField, Website; categories and field types are enums with a value)."""

    def enum(value: str) -> SimpleNamespace:
        return SimpleNamespace(value=value)

    def overview(item):
        websites = [
            SimpleNamespace(url=u, label="website", autofill_behavior="AnywhereOnWebsite")
            for u in item["urls"]
        ]
        return SimpleNamespace(
            id=item["id"],
            title=item["title"],
            category=enum(item["category"]),
            vault_id="v",
            websites=websites,
            state=enum(item.get("state", "active")),
        )

    def full(item):
        fields = [
            SimpleNamespace(
                id="username", title="username", field_type=enum("Text"), value=item["user"]
            ),
            SimpleNamespace(
                id="password",
                title="password",
                field_type=enum("Concealed"),
                value=item["password"],
            ),
        ]
        return SimpleNamespace(
            id=item["id"], title=item["title"], fields=fields, websites=overview(item).websites
        )

    calls: list[tuple] = []

    class Items:
        async def list(self, vault_id):
            calls.append(("list", vault_id))
            return [overview(i) for i in items]

        async def get(self, vault_id, item_id):
            calls.append(("get", vault_id, item_id))
            return full(next(i for i in items if i["id"] == item_id))

    client = SimpleNamespace(items=Items())

    async def make(token: str):
        calls.append(("authenticate", "token" if token else ""))
        return client

    return make, calls


async def test_onepassword_reads_one_vault_and_gets_only_the_matching_item():
    make, calls = onepassword_client(
        [
            {
                "id": "i1",
                "title": "Leclerc",
                "category": "Login",
                "urls": ["https://www.leclerc.fr/"],
                "user": USER,
                "password": PASSWORD,
            },
            {
                "id": "i2",
                "title": "Look-alike",
                "category": "Login",
                "urls": ["https://leclerc-fr.com"],
                "user": "x",
                "password": "y",
            },
            {
                "id": "i3",
                "title": "Card",
                "category": "CreditCard",
                "urls": ["https://www.leclerc.fr/"],
                "user": "",
                "password": "",
            },
            {
                "id": "i4",
                "title": "Old Leclerc",
                "category": "Login",
                "state": "archived",
                "urls": ["https://www.leclerc.fr/"],
                "user": "old",
                "password": "old",
            },
            {
                "id": "i5",
                "title": "Parent",
                "category": "Login",
                "urls": ["https://leclerc.fr/"],
                "user": "parent",
                "password": "parent",
            },
        ]
    )
    vault = OnePasswordVault("ops_not_real", "abcdefghijklmnopqrstuvwxyz", client=make)
    assert await vault.logins("https://user-content.www.leclerc.fr/") == []

    found = await vault.logins("https://www.leclerc.fr/connexion")

    assert [(x.title, x.username.reveal(), x.password.reveal()) for x in found] == [
        ("Leclerc", USER, PASSWORD)
    ]
    assert ("get", "abcdefghijklmnopqrstuvwxyz", "i1") in calls
    assert not any(c[0] == "get" and c[2] != "i1" for c in calls)
    # Only reads: authenticate, list and get.
    assert {c[0] for c in calls} == {"authenticate", "list", "get"}


def test_vaults_are_off_by_default_and_need_their_settings(monkeypatch):
    for name in ("BITWARDEN_ENABLED", "ONEPASSWORD_ENABLED", "BROWSER_PASSWORD_FILL"):
        monkeypatch.delenv(name, raising=False)
    defaults = Settings(_env_file=None, agent_api_token="t", llm_api_key="sk-test")
    assert defaults.bitwarden_enabled is False and defaults.onepassword_enabled is False
    assert defaults.browser_password_fill is True
    assert build_vaults(defaults) == []
    half = defaults.model_copy(
        update={"bitwarden_enabled": True, "bitwarden_email": "a@example.com"}
    )
    assert build_vaults(half) == []
    on = half.model_copy(
        update={
            "bitwarden_client_id": "user.x",
            "bitwarden_client_secret": "s",
            "bitwarden_password": "p",
            "onepassword_enabled": True,
            "onepassword_token": "ops_x",
            "onepassword_vault": "v",
        }
    )
    assert [v.name for v in build_vaults(on)] == ["bitwarden", "onepassword"]


def test_the_features_list_the_vaults_off_and_the_phone_fill(env, monkeypatch):
    monkeypatch.setenv("BROWSER_CDP_HOST", "browser")
    get_settings.cache_clear()
    with TestClient(main.app) as client:
        test_hub_features._app(client)
        rows = test_hub_features.features(client)
    for name in ("password_fill", "vault_bitwarden", "vault_onepassword"):
        assert rows[name]["group"] == "web_browser"
    assert rows["vault_bitwarden"]["on"] is False and rows["vault_onepassword"]["on"] is False
    assert rows["vault_bitwarden"]["configure"]["configured"] is False
    assert rows["password_fill"]["default"] is True
