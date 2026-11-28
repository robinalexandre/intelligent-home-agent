"""The remote browser's containers (compose/browser.yml, compose/vpn.yml,
compose/browser-home.yml) and the scripts they run: the lists of sites the filtering proxy
reads (compose/browser/proxy-sites.sh), the routes it includes, the Tailscale node that
goes out at home (home.sh, home-proxy/start.sh), Chrome's profile (profile.sh) and the
phone helper of its page (viewer.sh, viewer/agent-mobile.js), the last run in a real
Chromium or Chrome when one is installed."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from intelligent_home_agent.config import Settings

ROOT = Path(__file__).resolve().parents[1]
FILES = ROOT / "compose" / "browser"
SITES_SCRIPT = FILES / "proxy-sites.sh"
HOME_SCRIPT = FILES / "home.sh"
PROXY_SCRIPT = FILES / "home-proxy" / "start.sh"
PROFILE_SCRIPT = FILES / "profile.sh"
VIEWER_SCRIPT = FILES / "viewer.sh"
HELPER = FILES / "viewer" / "agent-mobile.js"
SQUID = (FILES / "squid.conf").read_text()
SQUID_VPN = (FILES / "squid-vpn.conf").read_text()
SQUID_HOME = (FILES / "squid-home.conf").read_text()
BROWSER = yaml.safe_load((ROOT / "compose" / "browser.yml").read_text())
VPN = yaml.safe_load((ROOT / "compose" / "vpn.yml").read_text())
HOME = yaml.safe_load((ROOT / "compose" / "browser-home.yml").read_text())
BOT_CHECK = [".captcha-delivery.com", ".datadome.co"]


def shell() -> str:
    sh = shutil.which("sh")
    if sh is None:
        pytest.skip("no POSIX shell")
    return sh


def lines(conf: str) -> list[str]:
    return [line for line in conf.splitlines() if line and not line.startswith("#")]


# --- The lists of sites -------------------------------------------------------------------


def write_sites(out: Path, sites: str, home: str = "", **env: str) -> str:
    home_out = out.with_name("home-sites.txt")
    subprocess.run(
        [shell(), str(SITES_SCRIPT)],
        check=True,
        env={
            "PATH": "/usr/bin:/bin",
            "SITES_FILE": str(out),
            "HOME_SITES_FILE": str(home_out),
            "BROWSER_VPN_SITES": sites,
            "BROWSER_HOME_SITES": home,
            **env,
        },
    )
    assert out.stat().st_mode & 0o777 == home_out.stat().st_mode & 0o777 == 0o644
    return out.read_text()


def test_each_site_is_written_with_its_subdomains_one_per_line(tmp_path):
    out = tmp_path / "vpn-sites.txt"

    sites = write_sites(out, "grocer.example, www.shop.example,,.market.example ")
    assert sites == (
        ".grocer.example\n.www.shop.example\n.market.example\n"
        + "".join(f"{d}\n" for d in BOT_CHECK)
    )
    assert write_sites(out, "") == ""
    assert write_sites(out, " , ") == ""
    assert sorted(tmp_path.iterdir()) == [tmp_path / "home-sites.txt", out]


def test_the_home_sites_get_a_list_of_their_own(tmp_path):
    out = tmp_path / "vpn-sites.txt"

    sites = write_sites(out, "market.example", home="grocer.example, .shop.example")
    assert sites.split() == [".market.example", *BOT_CHECK]
    home = (tmp_path / "home-sites.txt").read_text()
    assert home.split() == [".grocer.example", ".shop.example", *BOT_CHECK]


def test_the_bot_check_goes_out_where_the_site_it_guards_does(tmp_path):
    # A bot check seen from another address than the site it guards blocks the visitor.
    out = tmp_path / "vpn-sites.txt"

    assert write_sites(out, "", home="grocer.example") == ""
    home = (tmp_path / "home-sites.txt").read_text().split()
    assert set(BOT_CHECK) <= set(home)
    # Another vendor's domains, or none, by the setting.
    write_sites(out, "", home="grocer.example", BROWSER_BOT_CHECK_SITES="checks.example")
    assert (tmp_path / "home-sites.txt").read_text().split() == [
        ".grocer.example",
        ".checks.example",
    ]
    write_sites(out, "", home="grocer.example", BROWSER_BOT_CHECK_SITES="")
    assert (tmp_path / "home-sites.txt").read_text().split() == [".grocer.example"]


def test_the_proxy_reads_the_lists_the_sites_service_wrote_and_is_recreated_on_a_change():
    services = BROWSER["services"]
    sites, proxy = services["browser-proxy-sites"], services["browser-proxy"]

    for name in ("BROWSER_VPN_SITES", "BROWSER_HOME_SITES", "BROWSER_BOT_CHECK_SITES"):
        assert name in sites["environment"]
        # Also on the proxy, which reads the lists once: a change must recreate it.
        assert proxy["environment"][name] == sites["environment"][name]
    assert sites["environment"]["BROWSER_VPN_SITES"] == "${BROWSER_VPN_SITES:-}"
    assert sites["environment"]["BROWSER_HOME_SITES"] == "${BROWSER_HOME_SITES:-}"
    assert sites["command"] == ["sh", "/opt/agent/proxy-sites.sh"]
    assert "./compose/browser/proxy-sites.sh:/opt/agent/proxy-sites.sh:ro" in sites["volumes"]
    assert "browser_proxy_sites:/sites" in sites["volumes"]
    assert sites["network_mode"] == "none" and sites["restart"] == "no"
    assert proxy["depends_on"] == {
        "browser-proxy-sites": {"condition": "service_completed_successfully"}
    }
    assert "browser_proxy_sites:/etc/squid/sites:ro" in proxy["volumes"]
    assert "browser_proxy_sites" in BROWSER["volumes"]
    assert os.access(SITES_SCRIPT, os.X_OK)


# --- The routes ---------------------------------------------------------------------------


def test_the_listed_sites_never_go_out_directly():
    assert 'acl vpn_sites dstdomain "/etc/squid/sites/vpn-sites.txt"' in SQUID
    assert 'acl home_sites dstdomain "/etc/squid/sites/home-sites.txt"' in SQUID
    assert "never_direct allow vpn_sites" in SQUID and "never_direct allow home_sites" in SQUID
    assert "always_direct" not in SQUID + SQUID_VPN + SQUID_HOME
    # The private destinations are refused before any route is chosen.
    assert SQUID.index("http_access deny private_dst") < SQUID.index("include ")


def test_without_the_overlays_the_routes_are_empty():
    proxy = BROWSER["services"]["browser-proxy"]
    assert "./compose/browser/squid-none.conf:/etc/squid/routes/vpn.conf:ro" in proxy["volumes"]
    assert "./compose/browser/squid-none.conf:/etc/squid/routes/home.conf:ro" in proxy["volumes"]
    assert lines((FILES / "squid-none.conf").read_text()) == []
    assert "include /etc/squid/routes/vpn.conf" in SQUID
    assert "include /etc/squid/routes/home.conf" in SQUID


def test_the_vpn_takes_the_window_abroad_and_the_vpn_sites_but_not_the_home_sites():
    proxy = VPN["services"]["browser-proxy"]
    assert "./compose/browser/squid-vpn.conf:/etc/squid/routes/vpn.conf:ro" in proxy["volumes"]
    assert lines(SQUID_VPN) == [
        "http_port 3129 name=abroad",
        "cache_peer vpn parent 8888 0 no-query no-digest name=vpn",
        "cache_peer_access vpn allow abroad",
        "cache_peer_access vpn deny home_sites",
        "cache_peer_access vpn allow vpn_sites",
        "cache_peer_access vpn deny all",
        "never_direct allow abroad",
    ]


def test_the_home_sites_go_to_the_exit_node_at_home_only():
    proxy = HOME["services"]["browser-proxy"]
    assert "./compose/browser/squid-home.conf:/etc/squid/routes/home.conf:ro" in proxy["volumes"]
    assert lines(SQUID_HOME) == [
        "cache_peer 10.89.44.40 parent 1055 0 no-query no-digest name=home connect-timeout=15",
        "cache_peer_access home deny abroad",
        "cache_peer_access home allow home_sites",
        "cache_peer_access home deny all",
    ]


# --- The home connection ------------------------------------------------------------------


def test_the_home_connection_is_on_an_internal_network_and_never_published():
    services, networks = HOME["services"], HOME["networks"]
    home = services["browser-home"]

    assert home["image"].startswith("tailscale/tailscale:")
    assert "ports" not in home
    assert home["entrypoint"] == ["/bin/sh", "/opt/agent/home.sh"]
    env = home["environment"]
    # Kernel mode: Linux's TCP stack, not Tailscale's own, opens the pages' connections.
    assert env["TS_USERSPACE"] == "false"
    assert home["cap_add"] == ["NET_ADMIN"]
    assert home["devices"] == ["/dev/net/tun:/dev/net/tun"]
    assert "TS_OUTBOUND_HTTP_PROXY_LISTEN" not in env
    proxy = services["browser-home-proxy"]
    assert proxy["network_mode"] == "service:browser-home"
    assert proxy["build"] == "./compose/browser/home-proxy"
    assert "ports" not in proxy
    # From the settings; empty, the service stays idle.
    assert env["TS_AUTHKEY"] == "${BROWSER_HOME_TS_AUTHKEY:-}"
    assert env["BROWSER_HOME_EXIT_NODE"] == "${BROWSER_HOME_EXIT_NODE:-}"
    assert "browser_home_state:/var/lib/tailscale" in home["volumes"]
    assert "browser_home_state" in HOME["volumes"]
    assert home["networks"]["browser_home"] == {"ipv4_address": "10.89.44.40"}
    assert networks["browser_home"]["internal"] is True
    assert networks["browser_home"]["ipam"]["config"] == [{"subnet": "10.89.44.0/24"}]
    # Only the filtering proxy and the agent share it; Chrome doesn't.
    on_home = {n for n, s in services.items() if "browser_home" in (s.get("networks") or {})}
    assert on_home == {"agent", "browser-proxy", "browser-home"}
    assert services["browser-proxy"]["networks"]["browser_home"] == {"ipv4_address": "10.89.44.30"}
    assert services["agent"]["environment"]["BROWSER_HOME_PROXY"] == "http://10.89.44.40:1055"
    # Nothing but its own proxy waits on it: off, it can't hold the stack back.
    waiting = {n for n, s in services.items() if "browser-home" in (s.get("depends_on") or {})}
    assert waiting == {"browser-home-proxy"}


def boot_args(exit_node: str) -> str:
    # --reset: settings saved by an earlier start can't stop `tailscale up` (a restart loop).
    return f"containerboot --reset --exit-node={exit_node} --exit-node-allow-lan-access"


def run_proxy(tmp_path: Path, addresses: list[str]) -> subprocess.CompletedProcess:
    """home-proxy/start.sh with stand-ins for `ip` (Tailscale's address, one answer per
    call, the last one repeated) and tinyproxy."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    answers = tmp_path / "answers"
    answers.write_text("\n".join(addresses) + "\n")
    (bin_dir / "ip").write_text(
        "#!/bin/sh\n"
        f'a=$(head -n 1 "{answers}")\n'
        f'[ "$(wc -l < "{answers}")" -gt 1 ] && sed -i.bak 1d "{answers}"\n'
        '[ -n "$a" ] && echo "5: tailscale0    inet $a/32 scope global tailscale0"\n'
        "exit 0\n"
    )
    (bin_dir / "tinyproxy").write_text("#!/bin/sh\nexec sleep 30\n")
    for tool in ("ip", "tinyproxy"):
        (bin_dir / tool).chmod(0o755)
    try:
        return subprocess.run(
            [shell(), str(PROXY_SCRIPT)],
            env={
                "PATH": f"{bin_dir}:/usr/bin:/bin",
                "PROXY_CONF": str(tmp_path / "home.conf"),
                "PROXY_WATCH_SECONDS": "1",
            },
            capture_output=True,
            text=True,
            timeout=6,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout.decode() if isinstance(exc.stdout, bytes) else exc.stdout or ""
        return subprocess.CompletedProcess(exc.cmd, -1, out, "")


def test_the_home_proxy_listens_inside_and_leaves_from_tailscales_address_only(tmp_path):
    done = run_proxy(tmp_path, ["100.64.0.7"])

    assert done.returncode == -1  # still serving
    conf = (tmp_path / "home.conf").read_text().splitlines()
    assert "Listen 10.89.44.40" in conf and "Port 1055" in conf
    assert "Bind 100.64.0.7" in conf
    assert "Allow 10.89.44.0/24" in conf
    assert "DisableViaHeader Yes" in conf


def test_the_home_proxy_starts_again_when_tailscale_goes_away(tmp_path):
    done = run_proxy(tmp_path, ["100.64.0.7", "100.64.0.7", ""])

    assert done.returncode == 1
    assert "starting again" in done.stdout


def run_home(tmp_path: Path, **env: str) -> subprocess.CompletedProcess:
    """home.sh with a stand-in containerboot, under a time limit (it stays idle, waiting,
    when it can't start)."""
    boot = tmp_path / "containerboot"
    boot.write_text('#!/bin/sh\necho "containerboot $TS_EXTRA_ARGS"\n')
    boot.chmod(0o755)
    script = tmp_path / "home.sh"
    script.write_text(HOME_SCRIPT.read_text().replace("/usr/local/bin/containerboot", str(boot)))
    try:
        return subprocess.run(
            [shell(), str(script)],
            env={"PATH": "/usr/bin:/bin", "TS_STATE_DIR": str(tmp_path), **env},
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout.decode() if isinstance(exc.stdout, bytes) else exc.stdout or ""
        return subprocess.CompletedProcess(exc.cmd, -1, out, "")


def test_the_home_connection_goes_out_through_the_exit_node(tmp_path):
    done = run_home(tmp_path, TS_AUTHKEY="tskey-test", BROWSER_HOME_EXIT_NODE="100.64.0.9")

    assert done.returncode == 0
    assert done.stdout.strip() == boot_args("100.64.0.9")


def test_an_exit_node_given_by_name_waits_instead_of_restarting_in_a_loop(tmp_path):
    idle = run_home(tmp_path, TS_AUTHKEY="tskey-test", BROWSER_HOME_EXIT_NODE="home-pi")

    assert idle.returncode == -1
    assert "must be the exit node's Tailscale address" in idle.stdout
    assert "containerboot" not in idle.stdout

    done = run_home(tmp_path, TS_AUTHKEY="tskey-test", BROWSER_HOME_EXIT_NODE="fd7a:115c:a1e0::1")
    assert done.stdout.strip() == boot_args("fd7a:115c:a1e0::1")


def test_without_its_settings_the_home_connection_stays_idle(tmp_path):
    idle = run_home(tmp_path, TS_AUTHKEY="tskey-test")
    assert idle.returncode == -1 and "BROWSER_HOME_EXIT_NODE is not set" in idle.stdout

    idle = run_home(tmp_path, BROWSER_HOME_EXIT_NODE="100.64.0.9")
    assert idle.returncode == -1 and "BROWSER_HOME_TS_AUTHKEY is not set" in idle.stdout
    # Once logged in, the node's state is enough.
    (tmp_path / "tailscaled.state").write_text("{}")
    done = run_home(tmp_path, BROWSER_HOME_EXIT_NODE="100.64.0.9")
    assert done.stdout.strip() == boot_args("100.64.0.9")


def test_the_sites_are_lists_in_the_settings():
    keys = {"agent_api_token": "t", "anthropic_api_key": "k"}
    settings = Settings(
        _env_file=None,
        browser_vpn_sites="grocer.example, market.example",
        browser_vpn_country="Portugal",
        **keys,
    )

    assert settings.browser_vpn_sites == ["grocer.example", "market.example"]
    assert settings.browser_vpn_country == "Portugal"
    plain = Settings(_env_file=None, **keys)
    assert plain.browser_vpn_sites == [] and plain.browser_home_sites == []
    assert plain.browser_vpn_country is None and plain.browser_home_proxy is None
    settings = Settings(_env_file=None, browser_home_sites="grocer.example", **keys)
    assert settings.browser_home_sites == ["grocer.example"]


# --- Chrome -------------------------------------------------------------------------------


def test_the_browser_is_healthy_when_chrome_answers_its_control_port():
    health = BROWSER["services"]["browser"]["healthcheck"]

    assert health["test"][0] == "CMD-SHELL"
    assert health["test"][1].startswith("curl -sf http://127.0.0.1:9222/json/version")
    assert "pgrep -a chrom" in health["test"][1]  # what runs, when it doesn't answer
    assert health["start_period"] == "120s"


def test_chrome_starts_again_when_its_window_is_closed_or_it_dies():
    assert BROWSER["services"]["browser"]["environment"]["RESTART_APP"] == "true"


def test_chrome_is_a_local_visitors_browser_driven_without_an_automation_flag():
    browser = BROWSER["services"]["browser"]
    flags = browser["environment"]["CHROME_CLI"].split()

    assert browser["environment"]["TZ"] == "${TIMEZONE:-Etc/UTC}"
    assert "--lang=${LANGUAGE:-en}" in flags
    assert "--disable-blink-features=AutomationControlled" in flags
    assert "--remote-debugging-port=9222" in flags
    assert not any(
        f.startswith(("--headless", "--enable-automation", "--user-agent")) for f in flags
    )
    # Chrome 136+ refuses --remote-debugging-port on ~/.config/google-chrome.
    assert "--user-data-dir=/config/chrome-profile" in flags


def test_the_browser_is_google_chrome_stable_with_chromium_for_arm64():
    browser = BROWSER["services"]["browser"]

    assert browser["image"].startswith("${BROWSER_IMAGE:-lscr.io/linuxserver/chrome:")
    assert "platform" not in browser  # an arm64 machine picks Chromium by BROWSER_IMAGE
    volumes = browser["volumes"]
    # Before the downloads and the viewer, and before the browser starts.
    assert "./compose/browser/profile.sh:/custom-cont-init.d/05-profile:ro" in volumes
    assert "./compose/browser/init-downloads.sh:/custom-cont-init.d/10-downloads:ro" in volumes
    assert "browser_profile:/config" in volumes
    # Where Google Chrome reads its managed policies, and where Chromium does.
    policies = "./compose/browser/chrome-policies.json"
    assert f"{policies}:/etc/opt/chrome/policies/managed/agent.json:ro" in volumes
    assert f"{policies}:/etc/chromium/policies/managed/agent.json:ro" in volumes
    assert json.loads((FILES / "chrome-policies.json").read_text())
    assert os.access(PROFILE_SCRIPT, os.X_OK)


CHROME_START = "#!/bin/bash\nwrapped-chrome ${CHROME_CLI}\n"
CHROMIUM_START = "#!/bin/bash\nwrapped-chromium ${CHROME_CLI}\n"


def run_profile(home: Path, defaults: Path, start_text: str = CHROME_START) -> str:
    start = defaults / "autostart_wayland"
    start.parent.mkdir(parents=True, exist_ok=True)
    start.write_text(start_text)
    done = subprocess.run(
        [shell(), str(PROFILE_SCRIPT)],
        check=True,
        capture_output=True,
        text=True,
        env={"PATH": "/usr/bin:/bin", "BROWSER_HOME": str(home), "BROWSER_AUTOSTART": str(start)},
    )
    return done.stdout


def chromium_profile(home: Path) -> Path:
    old = home / ".config" / "chromium"
    (old / "Default").mkdir(parents=True)
    (old / "Default" / "Cookies").write_bytes(b"v10 sessions")
    (old / "Default" / "Login Data").write_bytes(b"v10 passwords")
    (old / "Local State").write_text("{}")
    (old / "SingletonLock").symlink_to("old-container-42")
    start = home / ".config" / "labwc" / "autostart"
    start.parent.mkdir(parents=True)
    start.write_text(CHROMIUM_START)
    return old


def test_chrome_gets_a_copy_of_chromiums_profile_which_stays_as_it_was(tmp_path):
    old = chromium_profile(tmp_path)

    out = run_profile(tmp_path, tmp_path / "defaults")

    new = tmp_path / "chrome-profile"
    assert (new / "Default" / "Cookies").read_bytes() == b"v10 sessions"
    assert (new / "Default" / "Login Data").read_bytes() == b"v10 passwords"
    assert (new / "Local State").read_text() == "{}"
    assert not list(new.glob("Singleton*"))  # the old container's lock
    assert (old / "Default" / "Cookies").read_bytes() == b"v10 sessions"
    assert os.path.islink(old / "SingletonLock")
    assert not (tmp_path / "chrome-profile.copying").exists()
    assert "profile copied" in out


def test_the_profile_chrome_used_in_its_default_folder_is_the_one_taken(tmp_path):
    chromium_profile(tmp_path)
    used = tmp_path / ".config" / "google-chrome"
    (used / "Default").mkdir(parents=True)
    (used / "Default" / "Cookies").write_bytes(b"v10 sessions upgraded by chrome")

    run_profile(tmp_path, tmp_path / "defaults")

    new = tmp_path / "chrome-profile"
    assert (new / "Default" / "Cookies").read_bytes() == b"v10 sessions upgraded by chrome"


def test_the_profile_folder_is_never_overwritten(tmp_path):
    chromium_profile(tmp_path)
    run_profile(tmp_path, tmp_path / "defaults")
    new = tmp_path / "chrome-profile"
    (new / "Default" / "Cookies").write_bytes(b"newer sessions")
    (new / "SingletonLock").symlink_to("chrome-container-7")

    out = run_profile(tmp_path, tmp_path / "defaults")

    assert (new / "Default" / "Cookies").read_bytes() == b"newer sessions"
    assert not list(new.glob("Singleton*"))
    assert "profile copied" not in out


def test_the_start_command_left_by_the_other_image_becomes_this_ones(tmp_path):
    chromium_profile(tmp_path)
    start = tmp_path / ".config" / "labwc" / "autostart"

    run_profile(tmp_path, tmp_path / "defaults")

    assert start.read_text() == CHROME_START
    assert start.stat().st_mode & 0o777 == 0o550
    assert "start command" not in run_profile(tmp_path, tmp_path / "defaults")
    # Back on Chromium (BROWSER_IMAGE): its own start command, the same profile.
    run_profile(tmp_path, tmp_path / "defaults", CHROMIUM_START)
    assert start.read_text() == CHROMIUM_START
    assert (tmp_path / "chrome-profile" / "Default" / "Cookies").read_bytes() == b"v10 sessions"


def test_a_new_volume_is_left_to_the_image(tmp_path):
    run_profile(tmp_path, tmp_path / "defaults")

    assert not (tmp_path / ".config").exists()


# --- The phone helper ---------------------------------------------------------------------

DASHBOARD = '<!doctype html><html><head><meta charset="utf-8"></head><body></body></html>'
IPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Mobile/15E148"
)


def inject(share: Path) -> None:
    subprocess.run(
        [shell(), str(VIEWER_SCRIPT)],
        check=True,
        env={"PATH": "/usr/bin:/bin", "SELKIES_SHARE": str(share), "VIEWER_SCRIPT": str(HELPER)},
    )


def test_the_helper_goes_first_in_both_pages_once(tmp_path):
    for name in ("web", "selkies-dashboard"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "index.html").write_text(DASHBOARD)

    inject(tmp_path)
    inject(tmp_path)

    for name in ("web", "selkies-dashboard"):
        page = (tmp_path / name / "index.html").read_text()
        assert page.count("agent-mobile.js") == 1
        assert page.startswith('<!doctype html><html><head><script src="agent-mobile.js">')
        assert (tmp_path / name / "agent-mobile.js").read_bytes() == HELPER.read_bytes()


def test_a_missing_page_is_left_alone(tmp_path):
    (tmp_path / "web").mkdir()

    inject(tmp_path)

    assert list((tmp_path / "web").iterdir()) == []


def test_the_browser_streams_without_sound_and_mounts_the_helper():
    browser = BROWSER["services"]["browser"]

    assert browser["environment"]["SELKIES_AUDIO_ENABLED"] == "false|locked"
    assert browser["environment"]["SELKIES_MODE"] == "websockets"
    assert browser["environment"]["SELKIES_ENABLE_DUAL_MODE"] == "false"
    assert "./compose/browser/viewer.sh:/custom-cont-init.d/20-viewer:ro" in browser["volumes"]
    assert (
        "./compose/browser/viewer/agent-mobile.js:/opt/agent/agent-mobile.js:ro"
        in browser["volumes"]
    )


# The page's own socket, as Selkies exposes it: what the helper sends is recorded.
TRANSPORT = """
window.sent = [];
window.selkiesTransport = {readyState: 1, send: (m) => window.sent.push(m)};
"""


@pytest.fixture
async def chromium():
    async_api = pytest.importorskip("patchright.async_api")
    from test_browser_page_scripts import launch

    async with async_api.async_playwright() as playwright:
        browser = await launch(playwright)
        yield browser
        await browser.close()


async def open_viewer(chromium, user_agent=None, query="", locale="en-US"):
    context = await chromium.new_context(user_agent=user_agent, has_touch=True, locale=locale)
    page = await context.new_page()
    await page.add_init_script(TRANSPORT)
    page_html = DASHBOARD.replace("<head>", '<head><script src="agent-mobile.js"></script>')

    async def serve(route):
        if route.request.url.endswith("agent-mobile.js"):
            await route.fulfill(body=HELPER.read_text(), content_type="text/javascript")
        else:
            await route.fulfill(body=page_html, content_type="text/html")

    await page.route("https://browser.test/**", serve)
    await page.goto(f"https://browser.test/{query}")
    return page


async def test_on_an_iphone_the_stream_is_drawn_on_a_canvas(chromium):
    page = await open_viewer(chromium, IPHONE, "?lang=en")

    assert page.url == "https://browser.test/?lang=en&offscreen_worker=false"


async def test_elsewhere_or_when_chosen_the_address_is_left_alone(chromium):
    page = await open_viewer(chromium)
    assert page.url == "https://browser.test/"

    page = await open_viewer(chromium, IPHONE, "?offscreen_worker=true")
    assert page.url == "https://browser.test/?offscreen_worker=true"


async def test_pasted_text_is_typed_in_the_site_and_never_kept(chromium):
    page = await open_viewer(chromium, IPHONE)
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


async def test_enter_in_the_field_sends_and_buttons_press_keys(chromium):
    page = await open_viewer(chromium, IPHONE)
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
    assert "allow-native-input" in await page.get_attribute("#agent-input", "class")


async def test_nothing_is_sent_before_the_stream_is_connected(chromium):
    page = await open_viewer(chromium, IPHONE, locale="fr-FR")
    await page.evaluate("window.selkiesTransport.readyState = 0", isolated_context=False)
    await page.click("#agent-input .agent-open")

    await page.fill("#agent-text", "secret")
    await page.click("[data-action=send]")

    sent = await page.evaluate("JSON.stringify(window.sent)", isolated_context=False)
    assert json.loads(sent) == []
    assert await page.input_value("#agent-text") == ""
    # In the phone's language.
    assert "réessayez" in await page.text_content("#agent-note")
