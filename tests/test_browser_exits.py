"""The remote browser's exits and site rules (docs/browser.md): the settings and their seed
from the environment, the proxy's lists rendered from them, the hub's routes, and the
control server beside browser-home."""

import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient

from lineup_agent import browser_exits, main
from lineup_agent.browser_exits import ExitsError, ExitsStore, seed, sites_of, validate
from lineup_agent.config import get_settings
from lineup_agent.tools.browser import RemoteBrowser
from tests.test_hub_guides import AGENT_TOKEN, BASE, _pair, assert_error

ROOT = Path(__file__).resolve().parents[1]
BOT = [".captcha-delivery.com", ".datadome.co"]


def seeded(**kwargs):
    base = dict(
        vpn=True,
        home=True,
        vpn_sites=[],
        home_sites=[],
        vpn_country="France",
        home_node="100.80.0.1",
    )
    return seed(**{**base, **kwargs})


def test_the_environment_seeds_the_settings():
    config = seeded(vpn_sites=["Shop.example"], home_sites=[".market.example", "bad name"])
    assert [e["kind"] for e in config["exits"]] == ["direct", "vpn", "home"]
    assert config["exits"][1]["country"] == "France"
    assert config["exits"][2]["node"] == "100.80.0.1"
    assert config["rules"] == [
        {"domain": "shop.example", "exit": "vpn"},
        {"domain": "market.example", "exit": "home"},
    ]
    # A site named for both goes home, as the proxy always sent it.
    both = seeded(vpn_sites=["a.example"], home_sites=["a.example"])
    assert both["rules"] == [{"domain": "a.example", "exit": "home"}]
    # No VPN on this server: the site keeps its rule, to be refused rather than sent direct.
    nothing = seeded(vpn=False, vpn_sites=["a.example"])
    assert nothing["rules"] == [{"domain": "a.example", "exit": "vpn"}]
    assert [e["kind"] for e in nothing["exits"]] == ["direct", "vpn", "home"]


def test_the_settings_are_checked():
    ok = validate(
        {
            "exits": [{"kind": "vpn", "country": " Spain "}, {"kind": "home", "node": "pi"}],
            "rules": [{"domain": "Shop.Example.", "exit": "vpn"}],
        }
    )
    assert ok["exits"][0] == {"id": "direct", "kind": "direct"}
    assert ok["exits"][1]["country"] == "Spain"
    assert ok["rules"] == [{"domain": "shop.example", "exit": "vpn"}]
    for bad, field in [
        ({"exits": [{"kind": "tor"}], "rules": []}, "exits"),
        ({"exits": [{"kind": "home"}, {"kind": "home"}], "rules": []}, "exits"),
        ({"exits": [], "rules": [{"domain": "not a domain", "exit": "direct"}]}, "rules"),
        ({"exits": [], "rules": [{"domain": "a.example", "exit": "vpn"}]}, "rules"),
        (
            {"exits": [], "rules": [{"domain": "a.example", "exit": "direct"}] * 2},
            "rules",
        ),
        ({"exits": [{"kind": "home", "node": "a b; rm"}], "rules": []}, "exits"),
        ([], "body"),
    ]:
        with pytest.raises(ExitsError) as caught:
            validate(bad)
        assert caught.value.field == field


def test_the_proxy_lists_are_rendered_from_the_settings(tmp_path):
    config = {
        "exits": [{"id": "direct", "kind": "direct"}, {"id": "home", "kind": "home", "node": ""}],
        "rules": [
            {"domain": "shop.example", "exit": "home"},
            {"domain": "plain.example", "exit": "direct"},
        ],
    }
    store = ExitsStore(tmp_path / "exits.json", tmp_path / "sites", seeded())
    (tmp_path / "sites").mkdir()
    changes = []
    store.on_changed.append(changes.append)
    store.save(config)
    sites = tmp_path / "sites"
    assert (sites / "home-sites.txt").read_text().split() == [".shop.example", *BOT]
    assert (sites / "vpn-sites.txt").read_text() == ""
    assert (sites / "blocked-sites.txt").read_text() == ""
    assert (sites / "managed").exists()
    assert (sites / "home-sites.txt").stat().st_mode & 0o777 == 0o644
    assert store.get() == config and changes == [config]
    assert sites_of(config) == ([], ["shop.example"], "")


def test_the_environment_rules_until_a_change_is_saved(tmp_path):
    store = ExitsStore(tmp_path / "exits.json", None, seeded(vpn_sites=["a.example"]))
    assert store.get()["rules"] == [{"domain": "a.example", "exit": "vpn"}]
    (tmp_path / "exits.json").write_text("not json")
    assert store.get()["rules"] == [{"domain": "a.example", "exit": "vpn"}]


def test_a_site_whose_exit_this_server_lacks_is_refused_not_sent_direct(tmp_path):
    sites = tmp_path / "sites"
    sites.mkdir()
    config = {
        "exits": [
            {"id": "direct", "kind": "direct"},
            {"id": "vpn", "kind": "vpn", "country": "Spain"},
            {"id": "home", "kind": "home", "node": ""},
        ],
        "rules": [
            {"domain": "shop.example", "exit": "vpn"},
            {"domain": "market.example", "exit": "home"},
        ],
    }
    store = ExitsStore(tmp_path / "exits.json", sites, seeded(), {"home"})
    store.save(config)
    saved = store.get()
    # Both stay listed, the one without an exit here marked, and the lists say where each goes.
    assert saved["rules"] == [
        {"domain": "shop.example", "exit": "vpn", "unavailable": True},
        {"domain": "market.example", "exit": "home"},
    ]
    assert [e.get("unavailable") for e in saved["exits"]] == [None, True, None]
    assert (sites / "vpn-sites.txt").read_text() == ""
    assert (sites / "home-sites.txt").read_text().split() == [".market.example", *BOT]
    # Refused outright: the bot check's domains don't ride with this list.
    assert (sites / "blocked-sites.txt").read_text() == ".shop.example\n"
    assert sites_of(saved) == ([], ["market.example"], "Spain")


def test_the_lists_are_not_written_as_managed_before_the_first_save(tmp_path):
    sites = tmp_path / "sites"
    sites.mkdir()
    store = ExitsStore(tmp_path / "exits.json", sites, seeded(vpn_sites=["a.example"]))
    store.render()
    assert (sites / "vpn-sites.txt").read_text().startswith(".a.example")
    assert not (sites / "managed").exists()
    store.save(store.get())
    assert (sites / "managed").exists()


def test_lists_rendered_from_valid_stored_settings_carry_the_marker(tmp_path):
    sites = tmp_path / "sites"
    sites.mkdir()
    path = tmp_path / "exits.json"
    ExitsStore(path, sites, seeded(vpn_sites=["a.example"])).save(
        {
            "exits": [{"id": "direct", "kind": "direct"}, {"id": "vpn", "kind": "vpn"}],
            "rules": [{"domain": "b.example", "exit": "vpn"}],
        }
    )
    (sites / "managed").unlink()
    ExitsStore(path, sites, seeded(vpn_sites=["a.example"])).render()
    assert (sites / "managed").exists()
    assert (sites / "vpn-sites.txt").read_text().startswith(".b.example")


def test_the_agent_waits_for_the_proxy_site_lists_to_be_written():
    compose = yaml.safe_load((ROOT / "compose/browser.yml").read_text())
    assert compose["services"]["agent"]["depends_on"]["browser-proxy-sites"] == {
        "condition": "service_completed_successfully"
    }


def test_stored_settings_that_fail_validation_leave_the_lists_as_they_are(tmp_path, caplog):
    sites = tmp_path / "sites"
    sites.mkdir()
    store = ExitsStore(tmp_path / "exits.json", sites, seeded(vpn_sites=["env.example"]))
    store.save(
        {
            "exits": [{"id": "direct", "kind": "direct"}, {"id": "vpn", "kind": "vpn"}],
            "rules": [{"domain": "mine.example", "exit": "vpn"}],
        }
    )
    before = {p.name: p.read_text() for p in sites.iterdir()}
    assert ".mine.example" in before["vpn-sites.txt"]
    for broken in ("not json", '{"exits": [{"kind": "tor"}], "rules": []}', "[]"):
        (tmp_path / "exits.json").write_text(broken)
        store.render()
        assert {p.name: p.read_text() for p in sites.iterdir()} == before
        config, invalid = store.load()
        assert invalid and config["rules"] == [{"domain": "env.example", "exit": "vpn"}]
    assert "can't be read" in caplog.text
    # A readable file is rendered again, and a missing one is the environment's seed.
    store.save({"exits": [], "rules": []})
    assert (sites / "vpn-sites.txt").read_text() == ""
    (tmp_path / "exits.json").unlink()
    assert store.load()[1] is False


def test_the_browser_tools_take_the_exits_the_app_set(tmp_path):
    browser = RemoteBrowser(
        "h", 9222, "https://b.example", tmp_path, tmp_path / "s.json", [], vpn_country="France"
    )
    browser.set_sites(["A.example"], [".shop.example"], "")
    assert (browser.vpn_sites, browser.home_sites, browser.vpn_country) == (
        ["a.example"],
        ["shop.example"],
        "France",
    )
    browser.set_sites([], [], "Spain")
    assert browser.vpn_country == "Spain" and browser.vpn_sites == []


# --- The hub -----------------------------------------------------------------------------------


class FakeHome:
    def __init__(self):
        self.chosen = None
        self.down = False

    async def nodes(self):
        if self.down:
            raise httpx.ConnectError("down")
        return [
            {"id": "100.80.0.1", "name": "pi", "dns": "pi.tail.ts.net", "type": "kernel"},
            {"id": "100.80.0.2", "name": "apple-tv", "dns": "tv.tail.ts.net", "type": "userspace"},
        ]

    async def select(self, node):
        self.chosen = node


@pytest.fixture
def env(monkeypatch, tmp_path):
    for name in ("GITHUB_TOKEN", "ANTHROPIC_API_KEY", "NTFY_URL", "HA_TOKEN", "NOTES_REPO"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AGENT_API_TOKEN", AGENT_TOKEN)
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("HUB_ENABLED", "true")
    monkeypatch.setenv("HUB_DIR", str(tmp_path / "hub"))
    monkeypatch.setenv("BROWSER_CDP_HOST", "browser")
    monkeypatch.setenv("BROWSER_PUBLIC_URL", "https://browser.example")
    monkeypatch.setenv("VPN_CONTROL_KEY", "k")
    monkeypatch.setenv("BROWSER_HOME_PROXY", "http://10.0.0.1:1055")
    monkeypatch.setenv("BROWSER_VPN_SITES", "shop.example")
    monkeypatch.setenv("BROWSER_VPN_COUNTRY", "France")
    monkeypatch.setenv("BROWSER_SITES_DIR", str(tmp_path / "sites"))
    (tmp_path / "sites").mkdir()
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


@pytest.fixture
def app(env):
    with TestClient(main.app) as client:
        client.headers["Authorization"] = f"Bearer {_pair(client)}"
        client.home = FakeHome()
        main.app.state.browser_exits.home = client.home
        yield client


def test_the_exits_through_the_hub(app, env):
    first = app.get(f"{BASE}/browser/exits").json()
    assert first["available"] == ["home", "vpn"]
    assert first["rules"] == [{"domain": "shop.example", "exit": "vpn"}]
    assert [n["name"] for n in first["nodes"]] == ["pi", "apple-tv"]
    # The environment's lists were written for the proxy at start.
    assert (env / "sites" / "vpn-sites.txt").read_text().split() == [".shop.example", *BOT]
    changed = {
        "exits": [
            {"kind": "vpn", "country": "Spain"},
            {"kind": "home", "node": "apple-tv"},
        ],
        "rules": [
            {"domain": "leclercdrive.fr", "exit": "home"},
            {"domain": "shop.example", "exit": "vpn"},
        ],
    }
    saved = app.put(f"{BASE}/browser/exits", json=changed)
    assert saved.status_code == 200, saved.text
    assert app.home.chosen == "100.80.0.2"
    assert [e.get("node") for e in saved.json()["exits"] if e["kind"] == "home"] == ["100.80.0.2"]
    assert (env / "sites" / "home-sites.txt").read_text().split() == [".leclercdrive.fr", *BOT]
    assert app.get(f"{BASE}/browser/exits").json()["rules"] == changed["rules"]
    assert json.loads((env / "data" / "browser-exits.json").read_text())["rules"]


def test_the_exits_are_refused_when_wrong(app):
    assert_error(
        app.put(f"{BASE}/browser/exits", json={"exits": [{"kind": "tor"}], "rules": []}),
        422,
        "invalid",
        "exits",
    )
    unknown = {"exits": [{"kind": "home", "node": "nope"}], "rules": []}
    assert_error(app.put(f"{BASE}/browser/exits", json=unknown), 422, "invalid", "exits")
    assert app.home.chosen is None
    app.home.down = True
    assert app.get(f"{BASE}/browser/exits").json()["nodes"] is None
    other = {"exits": [{"kind": "home", "node": "pi"}], "rules": []}
    assert app.put(f"{BASE}/browser/exits", json=other).status_code == 503


# --- The control server beside browser-home ----------------------------------------------------


def control():
    spec = importlib.util.spec_from_file_location(
        "home_control", ROOT / "compose" / "browser" / "home-control" / "control.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


STATUS = {
    "Peer": {
        "a": {
            "HostName": "pi-agence",
            "DNSName": "pi-agence.tail.ts.net.",
            "TailscaleIPs": ["100.80.0.1", "fd7a::1"],
            "OS": "linux",
            "Online": True,
            "ExitNodeOption": True,
            "ExitNode": True,
        },
        "b": {
            "HostName": "apple-tv",
            "DNSName": "tv.tail.ts.net.",
            "TailscaleIPs": ["100.80.0.2"],
            "OS": "tvOS",
            "Online": False,
            "ExitNodeOption": True,
        },
        "c": {"HostName": "laptop", "TailscaleIPs": ["100.80.0.3"], "OS": "macOS"},
    }
}


def test_every_exit_node_is_listed_with_its_type(monkeypatch):
    module = control()
    monkeypatch.setattr(module, "tailscale", lambda *args: json.dumps(STATUS))
    assert module.nodes() == [
        {
            "id": "100.80.0.2",
            "name": "apple-tv",
            "dns": "tv.tail.ts.net",
            "os": "tvOS",
            "online": False,
            "selected": False,
            "type": "userspace",
        },
        {
            "id": "100.80.0.1",
            "name": "pi-agence",
            "dns": "pi-agence.tail.ts.net",
            "os": "linux",
            "online": True,
            "selected": True,
            "type": "kernel",
        },
    ]


def test_only_a_node_of_the_tailnet_can_be_selected(monkeypatch, tmp_path):
    module = control()
    calls = []

    def fake(*args):
        calls.append(args)
        return json.dumps(STATUS)

    monkeypatch.setattr(module, "tailscale", fake)
    monkeypatch.setattr(module, "CHOSEN", str(tmp_path / "exit-node"))
    assert module.select("$(reboot)") is None
    assert module.select("Apple-TV")["id"] == "100.80.0.2"
    assert calls[-1] == ("set", "--exit-node=100.80.0.2", "--exit-node-allow-lan-access")
    assert (tmp_path / "exit-node").read_text() == "100.80.0.2\n"
    assert not any("reboot" in " ".join(c) for c in calls)


def test_the_control_server_answers_the_agent_with_its_key_only(monkeypatch):
    module = control()
    monkeypatch.setattr(module, "KEY", "secret")
    monkeypatch.setattr(module, "ALLOW", {"10.0.0.20"})
    monkeypatch.setattr(module, "tailscale", lambda *args: json.dumps(STATUS))

    class Fake(module.Handler):
        def __init__(self, address, key, path):
            self.client_address = (address, 1)
            self.headers = {"X-Control-Key": key}
            self.path = path
            self.sent = None

        def reply(self, status, body):
            self.sent = status

    for address, key, status in [
        ("10.0.0.20", "secret", 200),
        ("10.0.0.21", "secret", 403),
        ("10.0.0.20", "wrong", 401),
        ("10.0.0.20", "", 401),
    ]:
        handler = Fake(address, key, "/nodes")
        handler.do_GET()
        assert handler.sent == status
    other = Fake("10.0.0.20", "secret", "/status")
    other.do_GET()
    assert other.sent == 404


def test_the_chosen_exit_node_outlasts_the_variable(tmp_path):
    script = ROOT / "compose" / "browser" / "browser-home.sh"
    state = tmp_path
    (state / "exit-node").write_text("100.80.0.2\n")
    # Without an auth key and a login, the script stops at idle() after naming the exit node
    # it would use; the chosen one is what it reads, not the variable.
    probe = tmp_path / "probe.sh"
    probe.write_text(
        'sed -e "s#^exec /usr/local/bin/containerboot#echo node=\\$BROWSER_HOME_EXIT_NODE#" '
        f"{script} > {tmp_path}/run.sh && "
        f"TS_STATE_DIR={state} TS_AUTHKEY=x BROWSER_HOME_EXIT_NODE=100.80.0.1 sh {tmp_path}/run.sh"
    )
    sh = shutil.which("sh")
    if sh is None:
        pytest.skip("no POSIX shell")
    done = subprocess.run([sh, str(probe)], capture_output=True, text=True, check=False)  # noqa: S603
    assert "node=100.80.0.2" in done.stdout, done.stderr


def test_the_module_exposes_the_seed_marker():
    assert browser_exits.MANAGED == "managed"
