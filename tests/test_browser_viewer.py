"""The remote browser's page as a phone sees it: the helper injected into Selkies' page
(compose/browser/browser-viewer.sh) and what it does there
(compose/browser/viewer/phone-helper.js), run in a real Chromium when one is installed;
skipped otherwise, as in CI."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
INJECT = ROOT / "compose" / "browser" / "browser-viewer.sh"
SCRIPT = ROOT / "compose" / "browser" / "viewer" / "phone-helper.js"
DASHBOARD = '<!doctype html><html><head><meta charset="utf-8"></head><body></body></html>'
IPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Mobile/15E148"
)


def inject(share: Path) -> None:
    sh = shutil.which("sh")
    if sh is None:
        pytest.skip("no POSIX shell")
    subprocess.run(
        [sh, str(INJECT)],
        check=True,
        env={"PATH": "/usr/bin:/bin", "SELKIES_SHARE": str(share), "VIEWER_SCRIPT": str(SCRIPT)},
    )


def test_the_helper_goes_first_in_both_pages_once(tmp_path):
    for name in ("web", "selkies-dashboard"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "index.html").write_text(DASHBOARD)

    inject(tmp_path)
    inject(tmp_path)

    for name in ("web", "selkies-dashboard"):
        page = (tmp_path / name / "index.html").read_text()
        assert page.count("phone-helper.js") == 1
        assert page.startswith('<!doctype html><html><head><script src="phone-helper.js">')
        assert (tmp_path / name / "phone-helper.js").read_bytes() == SCRIPT.read_bytes()


def test_a_missing_page_is_left_alone(tmp_path):
    (tmp_path / "web").mkdir()

    inject(tmp_path)

    assert list((tmp_path / "web").iterdir()) == []


def test_the_browser_streams_without_sound_and_mounts_the_helper():
    compose = yaml.safe_load((ROOT / "compose" / "browser.yml").read_text())
    browser = compose["services"]["browser"]

    assert browser["environment"]["SELKIES_AUDIO_ENABLED"] == "false|locked"
    assert browser["environment"]["SELKIES_MODE"] == "websockets"
    assert browser["environment"]["SELKIES_ENABLE_DUAL_MODE"] == "false"
    volumes = browser["volumes"]
    assert "./compose/browser/browser-viewer.sh:/custom-cont-init.d/20-viewer:ro" in volumes
    assert "./compose/browser/viewer/phone-helper.js:/opt/agent/phone-helper.js:ro" in volumes


# The page's own socket, as Selkies exposes it: what the helper sends is recorded.
TRANSPORT = """
window.sent = [];
window.selkiesTransport = {readyState: 1, send: (m) => window.sent.push(m)};
"""


@pytest.fixture
async def browser():
    async_api = pytest.importorskip("patchright.async_api")
    async with async_api.async_playwright() as playwright:
        try:
            chromium = await playwright.chromium.launch()
        except Exception as exc:
            pytest.skip(f"no Chromium to run the page: {exc}")
        yield chromium
        await chromium.close()


async def open_viewer(browser, user_agent=None, query="", locale="en-US"):
    context = await browser.new_context(user_agent=user_agent, has_touch=True, locale=locale)
    page = await context.new_page()
    await page.add_init_script(TRANSPORT)
    page_html = DASHBOARD.replace("<head>", '<head><script src="phone-helper.js"></script>')

    async def serve(route):
        if route.request.url.endswith("phone-helper.js"):
            await route.fulfill(body=SCRIPT.read_text(), content_type="text/javascript")
        else:
            await route.fulfill(body=page_html, content_type="text/html")

    await page.route("https://browser.test/**", serve)
    await page.goto(f"https://browser.test/{query}")
    return page


async def test_on_an_iphone_the_stream_is_drawn_on_a_canvas(browser):
    page = await open_viewer(browser, IPHONE, "?lang=en")

    assert page.url == "https://browser.test/?lang=en&offscreen_worker=false"


async def test_elsewhere_or_when_chosen_the_address_is_left_alone(browser):
    page = await open_viewer(browser)
    assert page.url == "https://browser.test/"

    page = await open_viewer(browser, IPHONE, "?offscreen_worker=true")
    assert page.url == "https://browser.test/?offscreen_worker=true"


async def test_pasted_text_is_typed_in_the_site_and_never_kept(browser):
    page = await open_viewer(browser, IPHONE)
    await page.click("#agent-input .agent-open")
    await page.check("#agent-hidden")

    assert await page.get_attribute("#agent-text", "type") == "password"
    assert await page.eval_on_selector("#agent-text", "e => e.autocomplete") == "current-password"

    await page.fill("#agent-text", "correct, horse\n")
    await page.click("[data-action=send]")

    assert await page.evaluate("window.sent", isolated_context=False) == ["co,end,correct, horse"]
    assert await page.input_value("#agent-text") == ""
    stored = await page.evaluate(
        "[localStorage.length, sessionStorage.length]", isolated_context=False
    )
    assert stored == [0, 0]
    assert "Sent" in await page.text_content("#agent-note")


async def test_the_helper_speaks_the_phones_language(browser):
    page = await open_viewer(browser, IPHONE, locale="fr-FR")

    assert "Saisir" in await page.text_content("#agent-input .agent-open")
    page = await open_viewer(browser, IPHONE, locale="es-ES")
    assert "Escribir" in await page.text_content("#agent-input .agent-open")
    page = await open_viewer(browser, IPHONE, locale="zh-CN")
    assert "粘贴" in await page.text_content("#agent-input .agent-open")
    page = await open_viewer(browser, IPHONE, locale="de-DE")
    assert "Type / paste" in await page.text_content("#agent-input .agent-open")


async def test_enter_in_the_field_sends_and_buttons_press_keys(browser):
    page = await open_viewer(browser, IPHONE)
    await page.click("#agent-input .agent-open")

    await page.fill("#agent-text", "sam@example.com")
    await page.press("#agent-text", "Enter")
    await page.click("[data-key=tab]")
    await page.click("[data-zoom=equal]")

    assert await page.evaluate("window.sent", isolated_context=False) == [
        "co,end,sam@example.com",
        "kd,65289",
        "ku,65289",
        "kd,65507",
        "kd,61",
        "ku,61",
        "ku,65507",
    ]
    # Selkies leaves the keys typed in the helper to the page.
    classes = await page.get_attribute("#agent-input", "class")
    assert "allow-native-input" in classes


async def test_nothing_is_sent_before_the_stream_is_connected(browser):
    page = await open_viewer(browser, IPHONE)
    await page.evaluate("window.selkiesTransport.readyState = 0", isolated_context=False)
    await page.click("#agent-input .agent-open")

    await page.fill("#agent-text", "secret")
    await page.click("[data-action=send]")

    assert (
        json.loads(await page.evaluate("JSON.stringify(window.sent)", isolated_context=False)) == []
    )
    assert await page.input_value("#agent-text") == ""
    assert "try again" in await page.text_content("#agent-note")
