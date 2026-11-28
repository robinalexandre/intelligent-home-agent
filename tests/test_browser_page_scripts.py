"""The scripts the remote browser runs in pages (tools/browser.py, browser_signals.py), run
in a real Chromium or Chrome when one is installed (`patchright install chromium`, or a
Chrome on the PATH); skipped otherwise, as in CI."""

import shutil

import pytest

from intelligent_home_agent.tools import browser as browser_module

# A bank's invoices page, in short: a long side bar, then rows with a check box and a
# download button that is a bare icon.
INVOICES = """
<html><body>
<aside>{links}</aside>
<main>
  <h1>Invoices</h1>
  <table>{rows}</table>
</main>
</body></html>
"""
ROW = """
<tr>
  <td><input type="checkbox" aria-label="Select"></td>
  <td>{month} 2026</td><td>6.00 €</td>
  <td><button class="btn-icon"><svg class="icon-download"><use href="#download"></use>
  </svg></button></td>
</tr>
"""
MONTHS = ["March", "May", "June", "July"]


async def launch(playwright):
    """patchright's own Chromium, else a Chrome or Chromium found on the PATH."""
    try:
        return await playwright.chromium.launch()
    except Exception as exc:
        for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
            if path := shutil.which(name):
                return await playwright.chromium.launch(executable_path=path)
        pytest.skip(f"no Chromium to run the page scripts: {exc}")


@pytest.fixture
async def page():
    async_api = pytest.importorskip("patchright.async_api")
    async with async_api.async_playwright() as playwright:
        chromium = await launch(playwright)
        page = await chromium.new_page()
        links = "".join(f'<a href="/s{n}">Setting {n}</a>' for n in range(200))
        rows = "".join(ROW.format(month=m) for m in MONTHS)
        await page.set_content(INVOICES.format(links=links, rows=rows))
        yield page
        await chromium.close()


async def snapshot(page):
    return await page.evaluate(browser_module._SNAPSHOT_JS, 20)


async def test_the_main_area_comes_before_a_long_side_bar_and_icons_get_a_name(page):
    data = await snapshot(page)

    names = [e["text"] for e in data["elements"]]
    assert names[:8] == [
        "Select",
        "download icon in row «March 2026 6.00 €»",
        "Select",
        "download icon in row «May 2026 6.00 €»",
        "Select",
        "download icon in row «June 2026 6.00 €»",
        "Select",
        "download icon in row «July 2026 6.00 €»",
    ]
    assert names[8] == "Setting 0"
    assert data["more"] == 188


async def test_an_icon_keeps_its_label_or_title(page):
    await page.evaluate(
        "() => { const b = document.querySelectorAll('button');"
        " b[0].setAttribute('aria-label', 'Download invoice');"
        " b[1].title = 'Save'; }"
    )
    names = [e["text"] for e in (await snapshot(page))["elements"] if e["tag"] == "button"]
    assert names[:2] == ["Download invoice", "Save"]


async def test_numbers_stay_the_same_while_the_page_does(page):
    first = {e["text"]: e["id"] for e in (await snapshot(page))["elements"]}
    await page.check("input[type=checkbox] >> nth=0")
    second = {e["text"]: e["id"] for e in (await snapshot(page))["elements"]}

    assert second == first


async def test_a_rows_icon_is_found_by_the_rows_text_never_its_check_box(page):
    find = browser_module._ROW_TARGET_JS
    clicked = []
    await page.expose_function("clicked", lambda month: clicked.append(month))
    await page.evaluate(
        "() => document.querySelectorAll('tr').forEach((tr) => tr.querySelector('button')"
        ".addEventListener('click', () => window.clicked(tr.cells[1].innerText)))",
        isolated_context=False,  # the page's own world, where the exposed function lives
    )

    found = await page.evaluate(find, {"row": "July 2026", "name": "download"})
    await page.click(f"[data-agent-id='{found['id']}']")
    alone = await page.evaluate(find, {"row": "may 2026", "name": ""})
    await page.click(f"[data-agent-id='{alone['id']}']")

    assert found["name"] == "download icon in row «July 2026 6.00 €»"
    assert clicked == ["July 2026", "May 2026"]
    missing = await page.evaluate(find, {"row": "August 2026", "name": ""})
    assert missing["error"] == "No row shows «August 2026»."
    several = await page.evaluate(find, {"row": "2026", "name": "download"})
    assert several["error"].startswith("Several match in «2026»")


async def test_numbers_from_the_row_search_agree_with_the_snapshot(page):
    found = await page.evaluate(
        browser_module._ROW_TARGET_JS, {"row": "June 2026", "name": "download"}
    )
    ids = {e["text"]: e["id"] for e in (await snapshot(page))["elements"]}
    assert ids["download icon in row «June 2026 6.00 €»"] == found["id"]


async def test_a_check_box_without_a_label_is_named_as_one(page):
    await page.evaluate(
        "() => document.querySelectorAll('input').forEach((i) => i.removeAttribute('aria-label'))"
    )
    names = [e["text"] for e in (await snapshot(page))["elements"] if e["tag"] == "input"]
    assert names[0] == "checkbox in row «March 2026 6.00 €»"


async def test_the_signals_probe_reads_the_browser_from_the_pages_own_world(page):
    from intelligent_home_agent import browser_signals

    signals = await page.evaluate(browser_signals.PROBE_JS, isolated_context=False)

    assert signals["time_zone"] and signals["languages"] and signals["user_agent"]
    assert isinstance(signals["webgl"], dict) and "available" in signals["webgl"]
    assert isinstance(signals["console_leak"], bool)
    assert "webdriver:" in browser_signals.report(signals)
