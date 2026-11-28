"""What a bot check sees of the remote browser, read through the agent's own connection.

    scripts/browser-signals.sh [url]
    docker compose exec -T agent python -m intelligent_home_agent.browser_signals [url]

Connects to Chrome as the agent does (tools/browser.py) and opens a tab of its own in the
shared window, so the user's page is left alone. Prints the signals a check such as
DataDome weighs: whether the browser says it is driven (navigator.webdriver), its brand
(Google Chrome or a Chromium build, in the client hints), its language and time zone
against the user's own (LANGUAGE, TIMEZONE), its platform against its user agent, its
screen, its plugins and PDF viewer, its WebGL renderer, and whether the page's console
shows the debugging session (one of the Runtime.enable leaks). With a url, a detection
page (bot.sannysoft.com, browserscan.net's bot detection, creepjs) opens there and its
text follows the signals; the tab stays open, so the user can read the page too from the
browser's link, and compare with the same page opened by hand.
"""

from __future__ import annotations

import asyncio
import json
import os
import socket
import sys
from typing import Any

# Runs in the page's own world (not the isolated one the agent works in), as the page's
# scripts would. An Error whose stack is a getter: the console serialises it only while
# the Runtime domain is on, which calls the getter.
PROBE_JS = """() => {
  let consoleLeak = false;
  const error = new Error('probe');
  Object.defineProperty(error, 'stack', {get() { consoleLeak = true; return ''; }});
  console.debug(error);
  const webgl = (() => {
    try {
      const canvas = document.createElement('canvas');
      const gl = canvas.getContext('webgl') || canvas.getContext('experimental-webgl');
      if (!gl) return {available: false};
      const info = gl.getExtension('WEBGL_debug_renderer_info');
      return {
        available: true,
        vendor: info ? gl.getParameter(info.UNMASKED_VENDOR_WEBGL) : '',
        renderer: info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : '',
      };
    } catch (e) { return {available: false, error: String(e)}; }
  })();
  const data = navigator.userAgentData;
  return {
    webdriver: navigator.webdriver,
    user_agent: navigator.userAgent,
    platform: navigator.platform,
    ua_platform: data ? data.platform : null,
    brands: data ? data.brands.map((b) => b.brand) : [],
    language: navigator.language,
    languages: Array.from(navigator.languages),
    time_zone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    screen: [screen.width, screen.height],
    window: [innerWidth, innerHeight, outerWidth, outerHeight],
    plugins: navigator.plugins.length,
    pdf_viewer: navigator.pdfViewerEnabled,
    chrome_object: typeof window.chrome !== 'undefined',
    hardware_concurrency: navigator.hardwareConcurrency,
    device_memory: navigator.deviceMemory,
    webgl: webgl,
    console_leak: consoleLeak,
    automation_globals: Object.getOwnPropertyNames(window).filter(
      (k) => /playwright|__pw|cdc_|selenium|webdriver|puppeteer/i.test(k)),
  };
}"""

SOFTWARE_RENDERERS = ("swiftshader", "llvmpipe", "softpipe", "mesa offscreen")


def report(signals: dict[str, Any], language: str = "", timezone: str = "") -> str:
    """The signals as lines, each with what it means for a bot check: language and
    timezone are the user's (LANGUAGE, TIMEZONE), which the browser should show as a
    visitor from their home does; empty, not compared."""
    lines: list[str] = []

    def line(name: str, value: Any, note: str = "") -> None:
        shown = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
        lines.append(f"{name}: {shown}" + (f"  <- {note}" if note else ""))

    line(
        "webdriver",
        signals.get("webdriver"),
        "says the browser is driven" if signals.get("webdriver") else "",
    )
    agent = str(signals.get("user_agent") or "")
    platform = str(signals.get("platform") or "")
    mismatch = ("Linux" in platform) != ("Linux" in agent)
    line("user agent", agent, "headless" if "Headless" in agent else "")
    line(
        "platform",
        f"{platform} / {signals.get('ua_platform')}",
        "does not match the user agent" if mismatch else "",
    )
    brands = [str(b) for b in signals.get("brands") or []]
    line(
        "brands",
        brands,
        "" if "Google Chrome" in brands else "not Google Chrome (a Chromium build, rarer)",
    )
    languages = signals.get("languages") or []
    line(
        "languages",
        f"{signals.get('language')} {languages}",
        ""
        if not language or any(str(lang).lower().startswith(language.lower()) for lang in languages)
        else f"not the user's language ({language})",
    )
    zone = signals.get("time_zone")
    line(
        "time zone",
        zone,
        "" if not timezone or zone == timezone else f"not the user's time zone ({timezone})",
    )
    line("screen / window", f"{signals.get('screen')} / {signals.get('window')}")
    plugins, pdf = signals.get("plugins"), signals.get("pdf_viewer")
    line(
        "plugins / PDF viewer",
        f"{plugins} / {pdf}",
        ""
        if pdf and plugins
        else "PDF viewer off (compose/browser/chrome-policies.json), as headless",
    )
    line(
        "window.chrome",
        signals.get("chrome_object"),
        "" if signals.get("chrome_object") else "missing, as in a headless shell",
    )
    line(
        "cores / memory", f"{signals.get('hardware_concurrency')} / {signals.get('device_memory')}"
    )
    webgl = signals.get("webgl") or {}
    renderer = str(webgl.get("renderer") or "")
    if not webgl.get("available"):
        line("WebGL", "unavailable", "a desktop browser without WebGL stands out")
    else:
        software = any(mark in renderer.lower() for mark in SOFTWARE_RENDERERS)
        line(
            "WebGL", f"{webgl.get('vendor')} / {renderer}", "software renderer" if software else ""
        )
    line(
        "console leak (Runtime.enable)",
        signals.get("console_leak"),
        "the debugging session shows in the console" if signals.get("console_leak") else "",
    )
    globals_ = signals.get("automation_globals") or []
    line("automation globals", globals_, "left by a driver" if globals_ else "")
    return "\n".join(lines)


async def read(url: str = "") -> tuple[dict[str, Any], str]:
    """The signals, and the detection page's text when a url is given."""
    from patchright.async_api import async_playwright

    host = os.environ.get("BROWSER_CDP_HOST") or ""
    port = int(os.environ.get("BROWSER_CDP_PORT") or "9223")
    if not host:
        raise SystemExit("BROWSER_CDP_HOST is empty: the agent has no remote browser.")
    ip = socket.getaddrinfo(host, port)[0][4][0]
    async with async_playwright() as playwright:
        browser = await playwright.chromium.connect_over_cdp(f"http://{ip}:{port}")
        page = await browser.contexts[0].new_page()
        text = ""
        if url:
            await page.goto(url, wait_until="domcontentloaded", timeout=60_000)
            await asyncio.sleep(10)  # the detection pages take their time
            text = await page.evaluate("document.body.innerText", isolated_context=False)
        signals = await page.evaluate(PROBE_JS, isolated_context=False)
        # The tab stays open: the user reads the page from the browser's link.
        return signals, text


def main(argv: list[str]) -> None:
    url = argv[1] if len(argv) > 1 else ""
    signals, text = asyncio.run(read(url))
    language = (os.environ.get("LANGUAGE") or "").split("_")[0].split("-")[0]
    print(report(signals, language, os.environ.get("TIMEZONE") or ""))
    if text:
        print("\n--- " + url + " ---")
        print(" ".join(text.split())[:6000])


if __name__ == "__main__":
    main(sys.argv)
