"""The sites the remote browser's normal window reaches through the VPN or your home
connection (docs/browser.md): what the filtering proxy reads, written at start from
BROWSER_VPN_SITES, BROWSER_HOME_SITES and BROWSER_HOME_PROXY
(compose/browser/browser-proxy-sites.sh), the Compose files that wire them, and the start
of the Tailscale node that goes out at home."""

import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from lineup_agent.config import Settings
from tests.test_compose import load as compose_file

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "compose" / "browser" / "browser-proxy-sites.sh"
HOME_SCRIPT = ROOT / "compose" / "browser" / "browser-home.sh"
PROXY_SCRIPT = ROOT / "compose" / "browser" / "home-proxy" / "start.sh"
SQUID = (ROOT / "compose" / "browser" / "squid.conf").read_text()
SQUID_VPN = (ROOT / "compose" / "browser" / "squid-vpn.conf").read_text()
BROWSER = yaml.safe_load((ROOT / "compose" / "browser.yml").read_text())
HOME = yaml.safe_load((ROOT / "compose" / "browser-home.yml").read_text())
VPN = yaml.safe_load((ROOT / "compose" / "vpn.yml").read_text())
BOT_CHECK = [".captcha-delivery.com", ".datadome.co"]
HOME_PROXY = "http://10.89.44.40:1055"


def shell() -> str:
    sh = shutil.which("sh")
    if sh is None:
        pytest.skip("no POSIX shell")
    return sh


def write_sites(out: Path, sites: str, home: str = "", proxy: str = "") -> str:
    (out / "lists").mkdir(exist_ok=True)
    subprocess.run(
        [shell(), str(SCRIPT)],
        check=True,
        env={
            "PATH": "/usr/bin:/bin",
            "SITES_DIR": str(out),
            "LISTS_DIR": str(out / "lists"),
            "BROWSER_VPN_SITES": sites,
            "BROWSER_HOME_SITES": home,
            "BROWSER_HOME_PROXY": proxy,
        },
    )
    assert (out / "home-peer.conf").stat().st_mode & 0o777 == 0o644
    for name in ("vpn-sites.txt", "home-sites.txt"):
        assert (out / "lists" / name).stat().st_mode & 0o777 == 0o644
    return (out / "lists" / "vpn-sites.txt").read_text()


def test_each_site_is_written_with_its_subdomains_one_per_line(tmp_path):
    sites = write_sites(tmp_path, "shop.example, www.store.example,,.market.example ")
    assert sites == (
        ".shop.example\n.www.store.example\n.market.example\n"
        + "".join(f"{d}\n" for d in BOT_CHECK)
    )
    assert write_sites(tmp_path, "") == ""
    assert write_sites(tmp_path, " , ") == ""
    # The home peer and the addresses stay out of the folder the agent writes in.
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "agent-src.txt",
        "browser-src.txt",
        "home-peer.conf",
        "lists",
    ]
    assert sorted(p.name for p in (tmp_path / "lists").iterdir()) == [
        "blocked-sites.txt",
        "home-sites.txt",
        "vpn-sites.txt",
    ]


def test_the_lists_the_agent_manages_are_left_alone_from_its_first_save(tmp_path):
    write_sites(tmp_path, "shop.example")
    lists = tmp_path / "lists"
    (lists / "vpn-sites.txt").write_text(".mine.example\n")
    # No marker yet: the environment still rules, as at the first start.
    assert write_sites(tmp_path, "shop.example").startswith(".shop.example")
    (lists / "managed").write_text("")
    (lists / "vpn-sites.txt").write_text(".mine.example\n")
    assert write_sites(tmp_path, "other.example") == ".mine.example\n"


def test_squid_takes_the_browser_and_agent_addresses_from_files(tmp_path):
    write_sites(tmp_path, "")
    assert (tmp_path / "browser-src.txt").read_text() == "10.89.42.10/32\n"
    assert (tmp_path / "agent-src.txt").read_text() == "10.89.42.20/32\n"
    subprocess.run(
        [shell(), str(SCRIPT)],
        check=True,
        env={
            "PATH": "/usr/bin:/bin",
            "SITES_DIR": str(tmp_path),
            "LISTS_DIR": str(tmp_path / "lists"),
            "PROXY_BROWSER_SRC": "10.1.0.10/32",
            "PROXY_AGENT_SRC": "10.1.0.20/32, 10.1.1.20/32",
        },
    )
    assert (tmp_path / "browser-src.txt").read_text() == "10.1.0.10/32\n"
    assert (tmp_path / "agent-src.txt").read_text() == "10.1.0.20/32\n10.1.1.20/32\n"


def test_the_home_sites_get_a_list_of_their_own(tmp_path):
    sites = write_sites(tmp_path, "market.example", home="shop.example, .store.example")
    assert sites.split() == [".market.example", *BOT_CHECK]
    home = (tmp_path / "lists" / "home-sites.txt").read_text()
    assert home.split() == [".shop.example", ".store.example", *BOT_CHECK]


def test_the_bot_check_goes_out_where_the_site_it_guards_does(tmp_path):
    # A check served from its own domains, seen from this machine's address while the site
    # sees the home's, blocks the browser outright.
    assert write_sites(tmp_path, "", home="shop.example") == ""
    home = (tmp_path / "lists" / "home-sites.txt").read_text().split()
    assert ".captcha-delivery.com" in home and ".datadome.co" in home


def test_the_home_proxy_becomes_squids_parent_for_the_home_sites_only(tmp_path):
    write_sites(tmp_path, "", home="shop.example", proxy=HOME_PROXY + "/")
    assert (tmp_path / "home-peer.conf").read_text().splitlines() == [
        "cache_peer 10.89.44.40 parent 1055 0 no-query no-digest name=home connect-timeout=15",
        "cache_peer_access home deny abroad",
        "cache_peer_access home allow home_sites",
        "cache_peer_access home deny all",
    ]
    # Without a proxy, no parent: the home sites then fail rather than go out from here.
    write_sites(tmp_path, "", home="shop.example")
    assert (tmp_path / "home-peer.conf").read_text() == ""


def test_a_home_proxy_without_a_port_stops_the_proxy_from_starting(tmp_path):
    done = subprocess.run(
        [shell(), str(SCRIPT)],
        env={"PATH": "/usr/bin:/bin", "SITES_DIR": str(tmp_path), "BROWSER_HOME_PROXY": "home"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 1 and "must be http://host:port" in done.stderr


def test_squid_is_told_after_the_start_and_when_a_domain_moves_between_lists(tmp_path):
    # pidof, kill and sleep are stubs: the first sleep moves a domain from one list to the
    # other, which leaves the two lists run together exactly as they were.
    lists = tmp_path / "lists"
    lists.mkdir()
    (lists / "vpn-sites.txt").write_text(".a.example\n")
    (lists / "home-sites.txt").write_text(".b.example\n")
    (lists / "blocked-sites.txt").write_text("")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stubs = {
        "pidof": "echo 42 7 19",
        "fake-kill": f'echo "$@" >> {tmp_path}/kills',
        "sleep": (
            f"if [ ! -e {tmp_path}/moved ]; then touch {tmp_path}/moved; "
            f"printf '.b.example\\n' > {lists}/vpn-sites.txt; "
            f"printf '.a.example\\n' > {lists}/home-sites.txt; fi"
        ),
    }
    for name, body in stubs.items():
        stub = bin_dir / name
        stub.write_text(f"#!/bin/sh\n{body}\n")
        stub.chmod(0o755)
    script = (ROOT / "compose" / "browser" / "proxy-reload.sh").read_text()
    # Three rounds instead of for ever.
    # (kill is a shell builtin, so a stub of it would never run.)
    script = script.replace("while :; do", "for _round in 1 2 3; do")
    (tmp_path / "reload.sh").write_text(script.replace("kill -HUP", "fake-kill -HUP"))
    done = subprocess.run(
        [shell(), str(tmp_path / "reload.sh")],
        env={"PATH": f"{bin_dir}:/usr/bin:/bin", "LISTS_DIR": str(lists)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    # One HUP at the start (the master, the lowest number), one for the move, none for nothing.
    assert (tmp_path / "kills").read_text().splitlines() == ["-HUP 7", "-HUP 7"]


def test_the_proxy_reads_what_the_sites_service_wrote():
    services = BROWSER["services"]
    sites, proxy = services["browser-proxy-sites"], services["browser-proxy"]

    for name in ("BROWSER_VPN_SITES", "BROWSER_HOME_SITES", "BROWSER_HOME_PROXY"):
        assert sites["environment"][name] == f"${{{name}:-}}"
        # The proxy reads the lists as it starts: a change of a list must recreate it.
        assert proxy["environment"][name] == sites["environment"][name]
    assert sites["environment"]["BOT_CHECK_SITES"] == ",".join(d.lstrip(".") for d in BOT_CHECK)
    assert sites["command"] == ["sh", "/opt/agent/browser-proxy-sites.sh"]
    assert (
        "./compose/browser/browser-proxy-sites.sh:/opt/agent/browser-proxy-sites.sh:ro"
        in sites["volumes"]
    )
    assert "browser_proxy_sites:/sites" in sites["volumes"]
    assert "browser_proxy_lists:/lists" in sites["volumes"]
    assert sites["network_mode"] == "none" and sites["restart"] == "no"
    assert proxy["depends_on"] == {
        "browser-proxy-sites": {"condition": "service_completed_successfully"}
    }
    assert "browser_proxy_sites:/etc/squid/sites:ro" in proxy["volumes"]
    assert "browser_proxy_lists:/etc/squid/lists:ro" in proxy["volumes"]
    assert (
        "browser_proxy_sites" in BROWSER["volumes"] and "browser_proxy_lists" in BROWSER["volumes"]
    )
    # The agent writes the lists and nothing else; Squid and the watcher only read them, and
    # the home peer and the addresses are out of the agent's reach.
    agent, reload_ = services["agent"], services["browser-proxy-reload"]
    assert "browser_proxy_lists:/browser-sites" in agent["volumes"]
    assert not any(v.startswith("browser_proxy_sites") for v in agent["volumes"])
    assert reload_["volumes"][1] == "browser_proxy_lists:/lists:ro"
    assert reload_["pid"] == "service:browser-proxy" and reload_["network_mode"] == "none"


@pytest.mark.parametrize("squid", [SQUID, SQUID_VPN])
def test_the_home_sites_go_out_at_home_only_and_the_agent_may_only_wake_them(squid):
    assert 'acl home_sites dstdomain "/etc/squid/lists/home-sites.txt"' in squid
    # A site whose exit this server doesn't have is refused before anything allows it.
    assert 'acl blocked_sites dstdomain "/etc/squid/lists/blocked-sites.txt"' in squid
    assert squid.index("http_access deny blocked_sites") < squid.index("http_access allow browser")
    assert "include /etc/squid/sites/home-peer.conf" in squid
    assert "never_direct allow home_sites" in squid
    assert "always_direct" not in squid
    # The agent may only CONNECT to a home site, for its wake-up of the home parent.
    assert 'acl agent src "/etc/squid/sites/agent-src.txt"' in squid
    assert 'acl browser src "/etc/squid/sites/browser-src.txt"' in squid
    agent_rules = [
        line for line in squid.splitlines() if line.startswith("http_access") and "agent" in line
    ]
    assert agent_rules == [
        "http_access deny !browser !agent",
        "http_access allow agent CONNECT home_sites !abroad",
    ]
    assert squid.index("http_access deny private_dst") < squid.index("allow agent")
    assert BROWSER["services"]["agent"]["environment"]["BROWSER_HOME_FILTER_PROXY"] == (
        "10.89.42.30:3128"
    )


def test_the_vpn_sites_go_through_the_vpn_and_never_direct():
    assert 'acl vpn_sites dstdomain "/etc/squid/lists/vpn-sites.txt"' in SQUID_VPN
    rules = [line for line in SQUID_VPN.splitlines() if "vpn_sites" in line and "acl " not in line]
    assert rules == ["cache_peer_access vpn allow vpn_sites", "never_direct allow vpn_sites"]
    # The abroad window's own route is untouched, a home site never takes the VPN, and the
    # default still refuses the peer.
    assert (
        SQUID_VPN.index("cache_peer_access vpn allow abroad")
        < SQUID_VPN.index("cache_peer_access vpn deny home_sites")
        < SQUID_VPN.index("cache_peer_access vpn allow vpn_sites")
        < SQUID_VPN.index("cache_peer_access vpn deny all")
    )
    assert VPN["services"]["browser-proxy"]["volumes"] == [
        "./compose/browser/squid-vpn.conf:/etc/squid/squid.conf:ro"
    ]


def test_the_home_connection_is_on_an_internal_network_and_never_published():
    services, networks = HOME["services"], HOME["networks"]
    home = services["browser-home"]

    assert home["image"].startswith("tailscale/tailscale:")
    assert "ports" not in home
    assert home["entrypoint"] == ["/bin/sh", "/opt/agent/browser-home.sh"]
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
    # From the settings, never written here; empty, the service stays idle.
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
    for name in ("agent", "browser-proxy", "browser-proxy-sites"):
        assert services[name]["environment"]["BROWSER_HOME_PROXY"] == HOME_PROXY
    # Nothing but its own proxy waits on it: off, it can't hold the stack back.
    waiting = {n for n, s in services.items() if "browser-home" in (s.get("depends_on") or {})}
    assert waiting == {"browser-home-proxy", "browser-home-control"}
    assert proxy["depends_on"] == {"browser-home": {"condition": "service_started"}}
    assert proxy["restart"] == "unless-stopped"


def boot_args(exit_node: str) -> str:
    # --reset: settings saved by an earlier start can't stop `tailscale up` (a restart loop).
    return f"containerboot --reset --exit-node={exit_node} --exit-node-allow-lan-access"


def run_proxy(
    tmp_path: Path,
    addresses: list[str],
    restart_seconds: str = "0",
    timeout: float = 6,
    refused: str = "",
) -> subprocess.CompletedProcess:
    """compose/browser/home-proxy/start.sh with stand-ins for `ip` (Tailscale's address, one
    answer per call, the last one repeated), tinyproxy and the firewall's tools, which
    write their calls to tmp_path/rules (`refused`: the one that fails)."""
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
    for tool in ("iptables", "ip6tables"):
        # -N and -C answer "not there yet", as on a fresh network.
        (bin_dir / tool).write_text(
            "#!/bin/sh\n"
            f'[ "{tool}" = "{refused}" ] && exit 4\n'
            f'echo "{tool} $*" >> "{tmp_path / "rules"}"\n'
            'case "$2" in -C) exit 1 ;; esac\n'
            "exit 0\n"
        )
    for tool in ("ip", "tinyproxy", "iptables", "ip6tables"):
        (bin_dir / tool).chmod(0o755)
    try:
        return subprocess.run(
            [shell(), str(PROXY_SCRIPT)],
            env={
                "PATH": f"{bin_dir}:/usr/bin:/bin",
                "PROXY_CONF": str(tmp_path / "home.conf"),
                "PROXY_WATCH_SECONDS": "1",
                "PROXY_RESTART_SECONDS": restart_seconds,
            },
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout.decode() if isinstance(exc.stdout, bytes) else exc.stdout or ""
        return subprocess.CompletedProcess(exc.cmd, -1, out, "")


def test_the_home_proxy_leaves_from_tailscales_address_only(tmp_path):
    done = run_proxy(tmp_path, ["100.64.0.8"])

    assert done.returncode == -1  # still serving
    conf = (tmp_path / "home.conf").read_text().splitlines()
    assert "Listen 10.89.44.40" in conf and "Port 1055" in conf
    assert "Bind 100.64.0.8" in conf
    assert "Allow 10.89.44.0/24" in conf
    assert "DisableViaHeader Yes" in conf


PRIVATE_V4 = [
    "0.0.0.0/8",
    "10.0.0.0/8",
    "100.64.0.0/10",
    "127.0.0.0/8",
    "169.254.0.0/16",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "224.0.0.0/3",
]
PRIVATE_V6 = ["::/128", "::1/128", "fc00::/7", "fe80::/10", "ff00::/8"]


def test_the_home_proxy_is_refused_every_private_address_by_the_firewall(tmp_path):
    # Its name lookups happen after the filtering proxy's checks, and the agent reaches it
    # directly: the address it connects to is checked in its own network.
    done = run_proxy(tmp_path, ["100.64.0.8"])

    assert done.returncode == -1
    rules = (tmp_path / "rules").read_text().splitlines()
    jump = "OUTPUT -m owner --uid-owner tinyproxy -m conntrack --ctstate NEW -j home-proxy-guard"
    for tool, ranges in (("iptables", PRIVATE_V4), ("ip6tables", PRIVATE_V6)):
        mine = [r.removeprefix(f"{tool} -w ") for r in rules if r.startswith(f"{tool} ")]
        rejected = [r.split()[3] for r in mine if r.endswith("-j REJECT")]
        assert rejected == ranges
        assert mine[-2:] == [f"-C {jump}", f"-I {jump}"]
    # Docker's DNS, before the loopback range is refused.
    assert "iptables -w -A home-proxy-guard -d 127.0.0.11/32 -j RETURN" == rules[1]
    # The stack's own networks are in the private ranges.
    subnets = [
        c["subnet"]
        for f in (ROOT / "compose").glob("*.yml")
        for n in (compose_file(str(f.relative_to(ROOT))).get("networks") or {}).values()
        for c in ((n or {}).get("ipam") or {}).get("config", [])
    ]
    assert subnets and all(s.startswith("10.89.") for s in subnets)
    # The proxy runs as the user the rules name, without the container's NET_ADMIN.
    conf = (tmp_path / "home.conf").read_text().splitlines()
    assert "User tinyproxy" in conf and "Group tinyproxy" in conf
    assert HOME["services"]["browser-home-proxy"]["cap_add"] == ["NET_ADMIN"]
    assert "iptables ip6tables" in (PROXY_SCRIPT.parent / "Dockerfile").read_text()


def test_without_its_firewall_rules_the_home_proxy_does_not_start(tmp_path):
    done = run_proxy(tmp_path, ["100.64.0.8"], refused="iptables")

    assert done.returncode == 1
    assert "can't refuse private addresses (iptables); not starting" in done.stdout
    assert not (tmp_path / "home.conf").exists()


def test_the_home_proxy_starts_again_when_tailscale_goes_away(tmp_path):
    done = run_proxy(tmp_path, ["100.64.0.8", "100.64.0.8", ""])

    assert done.returncode == 1
    assert "starting again" in done.stdout


def test_the_home_proxy_waits_for_browser_home_to_come_back_before_starting_again(tmp_path):
    # Started again by Docker while browser-home is still down, it would fail for good.
    waiting = run_proxy(tmp_path, ["100.64.0.8", ""], restart_seconds="30", timeout=5)

    assert waiting.returncode == -1  # still waiting, not yet exited
    assert "starting again in 30s" in waiting.stdout


def run_home(tmp_path: Path, **env: str) -> subprocess.CompletedProcess:
    """compose/browser/browser-home.sh with a stand-in containerboot, under a time limit (it
    stays idle, waiting, when it can't start)."""
    boot = tmp_path / "containerboot"
    boot.write_text('#!/bin/sh\necho "containerboot $TS_EXTRA_ARGS"\n')
    boot.chmod(0o755)
    script = tmp_path / "browser-home.sh"
    script.write_text(HOME_SCRIPT.read_text().replace("/usr/local/bin/containerboot", str(boot)))
    try:
        return subprocess.run(
            [shell(), str(script)],
            env={"PATH": "/usr/bin:/bin", "TS_STATE_DIR": str(tmp_path), **env},
            capture_output=True,
            text=True,
            timeout=6,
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
    settings = Settings(_env_file=None, browser_vpn_sites="shop.example, store.example", **keys)

    assert settings.browser_vpn_sites == ["shop.example", "store.example"]
    assert settings.browser_vpn_country is None
    assert Settings(_env_file=None, **keys).browser_vpn_sites == []
    settings = Settings(_env_file=None, browser_home_sites="shop.example", **keys)
    assert settings.browser_home_sites == ["shop.example"]
    assert settings.browser_home_proxy is None
