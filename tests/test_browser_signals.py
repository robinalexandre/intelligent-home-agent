"""The report of what a bot check sees of the remote browser (scripts/browser-signals.sh)."""

from intelligent_home_agent import browser_signals

SIGNALS = {
    "webdriver": False,
    "user_agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/154.0.0.0 Safari",
    "platform": "Linux x86_64",
    "ua_platform": "Linux",
    "brands": ["Google Chrome", "Chromium", "Not_A Brand"],
    "language": "de-DE",
    "languages": ["de-DE", "de"],
    "time_zone": "Europe/Berlin",
    "screen": [1280, 900],
    "window": [1280, 820, 1280, 900],
    "plugins": 0,
    "pdf_viewer": False,
    "chrome_object": True,
    "hardware_concurrency": 4,
    "device_memory": 8,
    "webgl": {
        "available": True,
        "vendor": "Google Inc. (Google)",
        "renderer": "ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero)), SwiftShader)",
    },
    "console_leak": False,
    "automation_globals": [],
}


def test_the_report_names_each_signal_and_what_gives_the_browser_away():
    report = browser_signals.report(SIGNALS, "de", "Europe/Berlin")

    assert "webdriver: false\n" in report
    assert 'brands: ["Google Chrome", "Chromium", "Not_A Brand"]\n' in report
    assert "languages: de-DE ['de-DE', 'de']\n" in report
    assert "time zone: Europe/Berlin\n" in report
    assert "PDF viewer off (compose/browser/chrome-policies.json)" in report
    assert "SwiftShader" in report and "<- software renderer" in report
    assert "console leak (Runtime.enable): false\n" in report
    assert report.endswith("automation globals: []")


def test_the_report_points_at_a_driven_or_inconsistent_browser():
    signals = {
        **SIGNALS,
        "webdriver": True,
        "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/154.0.0.0",
        "languages": ["en-US"],
        "brands": ["Chromium", "Not_A Brand"],
        "time_zone": "UTC",
        "webgl": {"available": False},
        "console_leak": True,
        "automation_globals": ["__playwright_binding__"],
    }

    report = browser_signals.report(signals, "de", "Europe/Berlin")

    assert "webdriver: true  <- says the browser is driven" in report
    assert "<- does not match the user agent" in report
    assert "<- not Google Chrome (a Chromium build, rarer)" in report
    assert "<- not the user's language (de)" in report
    assert "<- not the user's time zone (Europe/Berlin)" in report
    assert "WebGL: unavailable  <- a desktop browser without WebGL stands out" in report
    assert "<- the debugging session shows in the console" in report
    assert "<- left by a driver" in report
    # Without the user's own, language and time zone are shown, not judged.
    plain = browser_signals.report(signals)
    assert "not the user's" not in plain and "time zone: UTC\n" in plain
