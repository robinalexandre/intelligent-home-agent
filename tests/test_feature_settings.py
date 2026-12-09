"""A feature's settings set from the Lineup app (docs/hub-api.md §2.8): the sheet the server
describes, what it accepts, where it keeps it, that no secret ever comes back, the test of a
connection, what applies at once and the restart."""

import ast
import asyncio
import json
import logging
import stat
from pathlib import Path

import httpx
import pytest

from lineup_agent import dev_providers, feature_settings, hub_feature_settings, hub_messages
from lineup_agent.config import Settings, get_settings
from lineup_agent.feature_settings import AppSettings, with_app_settings
from lineup_agent.hub_features import with_choices
from tests import test_hub_features
from tests.test_hub_features import BASE, about, features, switch

env = pytest.fixture(test_hub_features.env.__wrapped__, name="env")
app = pytest.fixture(test_hub_features.app.__wrapped__, name="app")

TOKEN = "123456789:AAH-secret-bot-token-0123456789abcdef"
HA_TOKEN = "eyJhbGciOiJIUzI1NiJ9.ha-secret-token"
ADDRESSES = {
    "ha.home": ["192.168.1.5"],
    "homeassistant.local": ["192.168.1.6"],
    "ntfy.example.com": ["93.184.216.34"],
    "mcp.example.com": ["93.184.216.35"],
    "inside.example.com": ["10.0.0.5"],
    "metadata.example.com": ["169.254.169.254"],
    "self.example.com": ["127.0.0.1"],
}


@pytest.fixture(autouse=True)
def dns(monkeypatch):
    async def resolve(host: str, port: int) -> list[str]:
        if host not in ADDRESSES:
            raise OSError("unknown")
        return ADDRESSES[host]

    monkeypatch.setattr(dev_providers, "resolve", resolve)
    for limiter in (hub_feature_settings.WRITES, hub_feature_settings.TESTS):
        limiter._hits.clear()
    hub_feature_settings.RESTARTS._hits.clear()


def sheet(client, name: str, **headers) -> dict:
    answer = client.get(f"{BASE}/features/{name}/settings", headers=headers)
    assert answer.status_code == 200, answer.text
    return answer.json()["settings"]


def put(client, name: str, values=None, remove=None, **headers):
    body = {"values": values or {}, **({"remove": remove} if remove is not None else {})}
    return client.put(f"{BASE}/features/{name}/settings", json=body, headers=headers)


def fields(settings: dict) -> dict[str, dict]:
    return {f["key"]: f for f in settings["fields"]}


# --- The sheet --------------------------------------------------------------------------------


def test_the_server_describes_each_sheet(app):
    telegram = sheet(app, "telegram")
    assert telegram["what"] == "A bot from @BotFather and your chat ID."
    assert telegram["test"] is True and telegram["applies"] == "restart"
    assert telegram["configured"] is False and telegram["available"] is True
    token, chats = fields(telegram)["TELEGRAM_BOT_TOKEN"], fields(telegram)["TELEGRAM_CHAT_IDS"]
    assert token["kind"] == "secret" and token["set"] is False and "value" not in token
    assert chats["kind"] == "list" and chats["item"] == "number" and chats["value"] == []
    ha = fields(sheet(app, "home_assistant"))
    assert (
        ha["HA_URL"]["lan"] is True and ha["HA_URL"]["value"] == "http://homeassistant.local:8123"
    )
    hosting = fields(sheet(app, "hosting", **{"Accept-Language": "fr"}))
    assert hosting["HOSTING_PROVIDER"]["label"] == "Hébergeur"
    assert [c["value"] for c in hosting["HOSTING_PROVIDER"]["choices"]] == ["hostinger", "hetzner"]
    mail = fields(sheet(app, "followups"))["ACCOUNTS"]
    assert mail["kind"] == "sign_in" and mail["target"] == "accounts" and mail["set"] is False
    connectors = fields(sheet(app, "connectors"))["MCP_SERVERS"]
    assert [f["key"] for f in connectors["fields"]] == ["name", "label", "url", "token", "writes"]


def test_a_feature_without_a_sheet_answers_404(app):
    assert app.get(f"{BASE}/features/meals/settings").status_code == 404
    assert app.get(f"{BASE}/features/nothing/settings").status_code == 404
    assert put(app, "meals", {"MEALS_ENABLED": True}).status_code == 404


def test_only_a_paired_app_reads_or_writes(app):
    bare = {"Authorization": ""}
    assert app.get(f"{BASE}/features/telegram/settings", headers=bare).status_code == 401
    answer = app.put(f"{BASE}/features/telegram/settings", json={"values": {}}, headers=bare)
    assert answer.status_code == 401
    assert app.post(f"{BASE}/restart", headers=bare).status_code == 401


# --- Secrets ------------------------------------------------------------------------------------


def test_a_secret_is_kept_on_the_server_and_never_comes_back(app, env, caplog):
    caplog.set_level(logging.DEBUG)
    answer = put(app, "telegram", {"TELEGRAM_BOT_TOKEN": TOKEN, "TELEGRAM_CHAT_IDS": [42, "43"]})
    assert answer.status_code == 200, answer.text
    assert TOKEN not in answer.text
    body = answer.json()
    token = fields(body["settings"])["TELEGRAM_BOT_TOKEN"]
    assert token == {**token, "set": True, "from": "app"} and "value" not in token
    assert fields(body["settings"])["TELEGRAM_CHAT_IDS"]["value"] == [42, 43]
    assert body["settings"]["configured"] is True
    # Waits for the next start: Telegram is a chat the server opens at startup.
    assert body["feature"]["restart_needed"] is True and body["feature"]["missing"] is None
    for text in (app.get(f"{BASE}/features").text, sheet(app, "telegram").__repr__()):
        assert TOKEN not in text
    assert TOKEN not in caplog.text and "TELEGRAM_BOT_TOKEN" in caplog.text
    hub = env / "hub"
    values = json.loads((hub / feature_settings.VALUES_FILE).read_text())
    secrets = json.loads((hub / feature_settings.SECRETS_FILE).read_text())
    assert values["values"] == {"telegram_chat_ids": [42, 43]}
    assert secrets["secrets"] == {"telegram_bot_token": TOKEN}
    for name in (feature_settings.VALUES_FILE, feature_settings.SECRETS_FILE):
        assert stat.S_IMODE((hub / name).stat().st_mode) == 0o600
    # The next start reads it, over .env.
    started = with_app_settings(get_settings())
    assert started.telegram_bot_token.get_secret_value() == TOKEN
    assert started.telegram_chat_ids == [42, 43] and started.telegram_enabled


def test_a_secret_left_out_stays_and_remove_blanks_it(app, monkeypatch):
    monkeypatch.setenv("HA_TOKEN", "from-dotenv-token")
    get_settings.cache_clear()
    app.app.state.hub_switches.env = app.app.state.hub_switches.base = get_settings()
    ha = fields(sheet(app, "home_assistant"))
    assert ha["HA_TOKEN"]["set"] is True and ha["HA_TOKEN"]["from"] == "server"
    # The same address, written again: the token kept stays.
    answer = put(app, "home_assistant", {"HA_URL": "http://homeassistant.local:8123/"})
    assert answer.status_code == 200, answer.text
    assert fields(answer.json()["settings"])["HA_TOKEN"]["set"] is True
    answer = put(app, "home_assistant", remove=["HA_TOKEN"])
    assert answer.status_code == 422 and answer.json()["field"] == "HA_TOKEN"
    # Removed with the whole feature switched off, .env's token is blanked at startup.
    assert switch(app, "home_assistant", False)["on"] is False
    assert with_choices(with_app_settings(get_settings())).ha_token is None


def test_a_kept_secret_never_leaves_for_a_new_address(app):
    """A token kept on the server is bound to the address it was given for: a new address
    without the token again is refused, saved or tested, and nothing is sent anywhere."""
    network = FakeNetwork(lambda r: httpx.Response(200))
    app.app.state.settings_network = network
    saved = put(app, "home_assistant", {"HA_URL": "http://ha.home:8123", "HA_TOKEN": HA_TOKEN})
    assert saved.status_code == 200, saved.text
    moved = {"HA_URL": "http://192.168.1.99:8123"}
    for answer in (
        put(app, "home_assistant", moved),
        app.post(f"{BASE}/features/home_assistant/test", json={"values": moved}),
    ):
        assert answer.status_code == 422, answer.text
        assert answer.json()["field"] == "HA_TOKEN"
        assert answer.json()["detail"].startswith("The address changed")
    assert network.seen == []
    french = put(app, "home_assistant", moved, **{"Accept-Language": "fr"})
    assert french.json()["detail"].startswith("L'adresse a changé")
    # The same address, tested with the token kept: it goes there.
    same = app.post(
        f"{BASE}/features/home_assistant/test", json={"values": {"HA_URL": "http://ha.home:8123"}}
    )
    assert same.json()["ok"] is True
    assert [str(r.url) for r in network.seen] == ["http://ha.home:8123/api/"]
    assert network.seen[0].headers["Authorization"] == f"Bearer {HA_TOKEN}"
    # A new address with the token again is fine.
    again = put(app, "home_assistant", {**moved, "HA_TOKEN": "eyJ-new-token-0001"})
    assert again.status_code == 200, again.text
    # Another hosting provider is another destination too.
    put(app, "hosting", {"HOSTING_PROVIDER": "hetzner", "HOSTING_API_TOKEN": "hz-secret-token"})
    answer = put(app, "hosting", {"HOSTING_PROVIDER": "hostinger"})
    assert answer.status_code == 422 and answer.json()["field"] == "HOSTING_API_TOKEN"


def test_a_connectors_token_stays_with_its_address(app):
    network = FakeNetwork(lambda r: httpx.Response(200))
    app.app.state.settings_network = network
    first = [{"name": "bank", "url": "https://mcp.example.com/mcp", "token": "tok-123456"}]
    assert put(app, "connectors", {"MCP_SERVERS": first}).status_code == 200
    moved = [{"name": "bank", "url": "https://ntfy.example.com/mcp"}]
    for answer in (
        put(app, "connectors", {"MCP_SERVERS": moved}),
        app.post(f"{BASE}/features/connectors/test", json={"values": {"MCP_SERVERS": moved}}),
    ):
        assert answer.status_code == 422 and answer.json()["field"] == "MCP_SERVERS"
        assert "enter the key again" in answer.json()["detail"]
    assert network.seen == []


def test_an_address_set_in_the_app_is_guarded_at_runtime_too(app, env):
    """Not only checked when saved: what the server calls for it resolves and checks each
    address at every connection (a name rebound later reaches nothing it refuses)."""
    from lineup_agent.home_devices import home_network_client

    put(app, "home_devices", {"DEVIALET_URL": "http://192.168.1.40"})
    settings = with_app_settings(get_settings())
    assert feature_settings.set_in_app(settings, "DEVIALET_URL")
    client = home_network_client(settings)
    pool = client._transport._pool
    assert isinstance(pool._network_backend, feature_settings._GuardedBackend)
    assert pool._network_backend.lan is True
    assert not feature_settings.set_in_app(settings, "HA_URL")


def _guarded(client: httpx.AsyncClient) -> bool:
    pool = getattr(client._transport, "_pool", None)
    return isinstance(getattr(pool, "_network_backend", None), feature_settings._GuardedBackend)


def _ha(settings):
    from lineup_agent.ha_client import HomeAssistantClient

    transport = feature_settings.transport_for(settings, "HA_URL", proxy=settings.ha_proxy_url)
    return HomeAssistantClient("http://ha.home:8123", "token", transport=transport)._http


def _home(settings):
    from lineup_agent.home_devices import home_network_client

    return home_network_client(settings)


def _plain(key: str):
    def build(settings):
        return feature_settings.client_for(settings, key, httpx.AsyncClient())

    return build


# Every address a sheet takes, with the client the server calls it through.
RUNTIME_CLIENTS = {
    "HA_URL": _ha,
    "HUE_BRIDGE_URL": _home,
    "DEVIALET_URL": _home,
    "ROUTER_URL": _home,
    "NTFY_URL": _plain("NTFY_URL"),
    "MCP_SERVERS": _plain("MCP_SERVERS"),
}


def _bitwarden(settings):
    from lineup_agent.vaults import BitwardenVault

    vault = BitwardenVault(settings.bitwarden_url, "me@example.com", "id", "secret", "pw")
    return asyncio.run(vault._client())


# The addresses whose client is guarded whether or not the app set them.
ALWAYS_GUARDED = {"BITWARDEN_URL": _bitwarden}


def test_every_address_of_a_sheet_is_guarded_at_each_connection(env):
    """Every url a Configure sheet takes goes through the guarded transport once the app set
    it: a new url field without its client here fails."""
    from lineup_agent.home_devices import HOME_NETWORK_URLS

    fields_ = feature_settings.url_fields()
    assert set(fields_) == set(RUNTIME_CLIENTS) | set(ALWAYS_GUARDED)
    assert set(HOME_NETWORK_URLS) <= set(fields_)
    for key, build in ALWAYS_GUARDED.items():
        client = build(get_settings())
        assert _guarded(client), key
        assert client._transport._pool._network_backend.lan is fields_[key], key
    for key, build in RUNTIME_CLIENTS.items():
        assert not _guarded(build(get_settings())), key
    store = AppSettings(env / "hub")
    for key, build in RUNTIME_CLIENTS.items():
        value = [] if key == "MCP_SERVERS" else "https://ntfy.example.com/t"
        store.update({key.lower(): value}, "d_1")
        settings = with_app_settings(get_settings())
        client = build(settings)
        assert _guarded(client), key
        assert client._transport._pool._network_backend.lan is fields_[key], key


def test_an_optional_secret_is_removed(app, env):
    assert (
        put(
            app, "ntfy", {"NTFY_URL": "https://ntfy.example.com/t", "NTFY_TOKEN": "tk_secret_1"}
        ).status_code
        == 200
    )
    answer = put(app, "ntfy", remove=["NTFY_TOKEN"])
    assert answer.status_code == 200, answer.text
    assert fields(answer.json()["settings"])["NTFY_TOKEN"]["set"] is False
    stored = AppSettings(env / "hub").overrides()
    assert stored["ntfy_token"] is None
    assert with_app_settings(get_settings()).ntfy_token is None


# --- What is accepted ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "values", "field", "words"),
    [
        ("telegram", {"TELEGRAM_CHAT_IDS": ["me"]}, "TELEGRAM_CHAT_IDS", "A whole number."),
        ("telegram", {"TELEGRAM_BOT_TOKEN": 42}, "TELEGRAM_BOT_TOKEN", "Write it as text"),
        ("telegram", {"NOT_A_SETTING": "x"}, "NOT_A_SETTING", "cannot use this value"),
        ("hosting", {"HOSTING_PROVIDER": "aws"}, "HOSTING_PROVIDER", "Pick one"),
        (
            "leaving_home_wifi",
            {"DEPARTURE_WIFI_MINUTES": 999},
            "DEPARTURE_WIFI_MINUTES",
            "1 to 240",
        ),
        ("reminders", {"NOTES_REPO": "not a repo"}, "NOTES_REPO", "expected form"),
        ("ntfy", {"NTFY_URL": "ftp://ntfy.example.com"}, "NTFY_URL", "https://"),
        ("ntfy", {"NTFY_URL": "http://ntfy.example.com/t"}, "NTFY_URL", "only calls this service"),
        ("ntfy", {"NTFY_URL": "https://nowhere.invalid/t"}, "NTFY_URL", "cannot find"),
        ("ntfy", {"NTFY_URL": "https://user:pw@ntfy.example.com/t"}, "NTFY_URL", "https://"),
        ("pictures", {"GENERATION_DEFAULT_PROVIDER": "gemini"}, None, None),
    ],
)
def test_each_kind_is_checked(app, name, values, field, words):
    answer = put(app, name, values)
    if field is None:
        assert answer.status_code == 200, answer.text
        return
    assert answer.status_code == 422, answer.text
    body = answer.json()
    assert body["code"] == "invalid" and body["field"] == field
    assert words in body["detail"]


def test_one_of_two_keys_is_needed(app):
    answer = put(app, "pictures", remove=["GENERATION_GEMINI_API_KEY"])
    assert answer.status_code == 422 and answer.json()["field"] == "GENERATION_GEMINI_API_KEY"
    assert "at least one" in answer.json()["detail"]


def test_a_camera_stream_is_an_rtsp_address_on_the_home_network(app, monkeypatch):
    monkeypatch.setattr(feature_settings.Config, "available", lambda self: True)
    for bad in (
        "Lounge=http://192.168.1.60/snapshot.jpg",
        "Lounge=file:///etc/passwd",
        "Lounge=concat:rtsp://192.168.1.60/a|file:///etc/passwd",
        "rtsp://192.168.1.60/no-name",
    ):
        answer = put(app, "cameras", {"CAMERAS_RTSP": bad})
        assert answer.status_code == 422, bad
        assert answer.json()["field"] == "CAMERAS_RTSP"
        assert "etc/passwd" not in answer.text and "snapshot" not in answer.text
    for refused in (
        "Lounge=rtsp://u:p@127.0.0.1:554/ch1",
        "Lounge=rtsp://169.254.169.254/x",
        "Lounge=rtsp://192.168.1.60/ok;Hall=rtsp://self.example.com/x",
    ):
        answer = put(app, "cameras", {"CAMERAS_RTSP": refused})
        assert answer.status_code == 422 and "never calls" in answer.json()["detail"], refused
    good = "Lounge=rtsp://user:pass1234@192.168.1.60:554/ch1;Hall=rtsps://ha.home/x"
    answer = put(app, "cameras", {"CAMERAS_RTSP": good})
    assert answer.status_code == 200, answer.text
    assert "pass1234" not in answer.text


def test_the_server_never_calls_a_private_address_unless_on_the_home_network(app):
    """No SSRF: what the server calls for a service out there must be public. Home Assistant
    is on the home network: a private address is fine, never the server's own or the
    cloud's metadata."""
    answer = put(app, "ntfy", {"NTFY_URL": "https://inside.example.com/topic"})
    assert answer.status_code == 422 and "private network" in answer.json()["detail"]
    answer = put(app, "connectors", {"MCP_SERVERS": [{"name": "x", "url": "https://10.1.2.3/mcp"}]})
    assert answer.status_code == 422 and answer.json()["field"] == "MCP_SERVERS"
    assert put(app, "home_assistant", {"HA_URL": "http://192.168.1.20:8123"}).status_code == 200
    assert put(app, "home_assistant", {"HA_URL": "http://ha.home:8123"}).status_code == 200
    for refused in (
        "http://127.0.0.1:8123",
        "http://self.example.com:8123",
        "http://169.254.169.254/latest",
        "http://metadata.example.com",
    ):
        answer = put(app, "home_assistant", {"HA_URL": refused})
        assert answer.status_code == 422, refused
        assert "never calls" in answer.json()["detail"]


def test_errors_speak_the_apps_language(app):
    answer = put(app, "hosting", {"HOSTING_PROVIDER": "aws"}, **{"Accept-Language": "fr-FR"})
    assert answer.json()["detail"] == "Choisis une des propositions."
    answer = put(
        app, "ntfy", {"NTFY_URL": "https://inside.example.com/t"}, **{"Accept-Language": "zh"}
    )
    assert answer.json()["detail"].startswith("inside.example.com 位于私有网络")
    answer = app.get(f"{BASE}/features/nothing/settings?lang=es")
    assert answer.json()["detail"] == "Esta función no tiene ajustes que hacer aquí."
    # Without a language asked, English, as older apps always had.
    assert app.get(f"{BASE}/features/nothing/settings").json()["detail"].startswith("This feature")


def test_a_connector_keeps_its_token_when_edited_without_it(app, env):
    first = [
        {
            "name": "bank",
            "label": "Qonto",
            "url": "https://mcp.example.com/mcp",
            "token": "tok-123456",
        }
    ]
    answer = put(app, "connectors", {"MCP_SERVERS": first})
    assert answer.status_code == 200, answer.text
    listed = fields(answer.json()["settings"])["MCP_SERVERS"]["value"]
    assert listed == [
        {
            "name": "bank",
            "label": "Qonto",
            "url": "https://mcp.example.com/mcp",
            "token": {"set": True},
            "writes": "off",
            "signed_in": None,
        }
    ]
    assert "tok-123456" not in answer.text
    renamed = [{"name": "bank", "label": "My bank", "url": "https://mcp.example.com/mcp"}]
    assert put(app, "connectors", {"MCP_SERVERS": renamed}).status_code == 200
    started = with_app_settings(get_settings())
    assert started.mcp_servers[0].label == "My bank"
    assert started.mcp_servers[0].token.get_secret_value() == "tok-123456"
    twice = [*renamed, *renamed]
    assert put(app, "connectors", {"MCP_SERVERS": twice}).json()["detail"].startswith("Two of them")
    # A list that holds a token is kept with the secrets, whole.
    assert not (env / "hub" / feature_settings.VALUES_FILE).exists()
    kept = json.loads((env / "hub" / feature_settings.SECRETS_FILE).read_text())["secrets"]
    assert kept["mcp_servers"][0]["token"] == "tok-123456"


def test_writes_are_rate_limited(app):
    for _ in range(hub_feature_settings.WRITES.limit):
        assert put(app, "outdoor", {"OUTDOOR_ACTIVITIES": ["surf"]}).status_code == 200
    answer = put(app, "outdoor", {"OUTDOOR_ACTIVITIES": ["surf"]})
    assert answer.status_code == 429 and answer.headers["Retry-After"]


# --- Applying -------------------------------------------------------------------------------


def test_pictures_apply_at_once(app):
    registry = app.app.state.agent.tools
    assert "generate_image" not in registry.names()
    answer = put(app, "pictures", {"GENERATION_OPENAI_API_KEY": "sk-openai-secret-1"})
    assert answer.status_code == 200, answer.text
    feature = answer.json()["feature"]
    assert feature["restart_needed"] is False and feature["served"] is True and feature["on"]
    assert "generate_image" in registry.names()
    # Off, the tools go at once too; on again, they come back with the key kept.
    turned = switch(app, "pictures", False)
    assert turned["on"] is False and turned["restart_needed"] is False
    assert "generate_image" not in registry.names()
    assert switch(app, "pictures", True)["served"] is True
    assert "generate_image" in registry.names()


def test_a_tool_only_switch_applies_at_once(app):
    registry = app.app.state.agent.tools
    assert "domain_lookup" not in registry.names()
    turned = switch(app, "investigations", True)
    assert turned["restart_needed"] is False and turned["served"] is True
    assert "domain_lookup" in registry.names()
    assert switch(app, "investigations", False)["restart_needed"] is False
    assert "domain_lookup" not in registry.names()


def test_what_waits_for_a_restart_says_so_and_the_restart_runs(app):
    listed = app.get(f"{BASE}/features").json()
    assert listed["restart"] == {"available": False, "needed": False}
    put(app, "outdoor", {"OUTDOOR_ACTIVITIES": ["surf", "wingfoil"]})
    assert app.get(f"{BASE}/features").json()["restart"]["needed"] is True
    answer = app.post(f"{BASE}/restart", headers={"Accept-Language": "fr"})
    assert answer.status_code == 409 and answer.json()["detail"].startswith("Rien ne relance")
    stopped = []
    app.app.state.restart_available = True
    app.app.state.restart = lambda: stopped.append(True)
    hub_feature_settings.RESTART_DELAY = 0.0
    answer = app.post(f"{BASE}/restart")
    assert answer.status_code == 202 and answer.json() == {"restarting": True}
    app.get(f"{BASE}/about")  # lets the loop run the stop it scheduled
    assert stopped == [True]


def test_a_feature_set_up_from_the_app_is_ready_for_the_next_start(app):
    state = features(app)["reminders"]
    assert state["missing"] and state["configure"]["configured"] is False
    answer = put(app, "reminders", {"NOTES_REPO": "me/notes", "GITHUB_TOKEN": "github_pat_secret"})
    assert answer.status_code == 200, answer.text
    state = answer.json()["feature"]
    assert state["missing"] is None and state["restart_needed"] is True
    assert state["configure"]["configured"] is True and "reminders" not in about(app)


def test_a_sheet_needs_its_extra(app, monkeypatch):
    monkeypatch.setattr(feature_settings.Config, "available", lambda self: self.module is None)
    state = features(app)["voice_messages"]
    assert state["configure"]["available"] is False
    assert "add voice to EXTRAS" in state["not_in_app"]
    answer = put(app, "voice_messages", {"WHISPER_MODEL": "small"})
    assert answer.status_code == 409 and answer.json()["code"] == "not_available"


# --- Tests of a connection --------------------------------------------------------------------


class FakeNetwork:
    def __init__(self, handler) -> None:
        self.handler = handler
        self.seen: list[httpx.Request] = []

    def client(self, lan: bool = False) -> httpx.AsyncClient:
        def handle(request: httpx.Request) -> httpx.Response:
            self.seen.append(request)
            return self.handler(request)

        return httpx.AsyncClient(transport=httpx.MockTransport(handle))

    async def aclose(self) -> None:
        pass


def test_telegram_is_tested_with_the_token_not_saved_yet(app):
    network = FakeNetwork(lambda r: httpx.Response(200, json={"ok": True}))
    app.app.state.settings_network = network
    answer = app.post(
        f"{BASE}/features/telegram/test", json={"values": {"TELEGRAM_BOT_TOKEN": TOKEN}}
    )
    assert answer.status_code == 200, answer.text
    assert answer.json() == {"ok": True, "message": "It works."}
    assert network.seen[0].url.path == f"/bot{TOKEN}/getMe"
    assert TOKEN not in answer.text
    # Tested, not kept.
    assert fields(sheet(app, "telegram"))["TELEGRAM_BOT_TOKEN"]["set"] is False


def test_a_refused_key_is_said_in_the_apps_language_without_it(app):
    app.app.state.settings_network = FakeNetwork(lambda r: httpx.Response(401))
    put(app, "home_assistant", {"HA_URL": "http://ha.home:8123", "HA_TOKEN": HA_TOKEN})
    answer = app.post(f"{BASE}/features/home_assistant/test?lang=fr", json={})
    assert answer.json() == {"ok": False, "message": "Home Assistant a refusé la clé ou le jeton."}
    assert HA_TOKEN not in answer.text


def test_an_unreachable_service_is_said(app):
    def down(request):
        raise httpx.ConnectError("refused")

    app.app.state.settings_network = FakeNetwork(down)
    put(app, "hosting", {"HOSTING_PROVIDER": "hetzner", "HOSTING_API_TOKEN": "hz-secret-token"})
    answer = app.post(f"{BASE}/features/hosting/test", json={})
    assert answer.json() == {"ok": False, "message": "The server could not reach Hetzner Cloud."}


def test_a_feature_without_a_test_answers_404(app):
    assert app.post(f"{BASE}/features/outdoor/test", json={}).status_code == 404


async def test_the_guarded_client_refuses_private_addresses_at_connection():
    network = feature_settings.Network()
    try:
        with pytest.raises(feature_settings.SettingError):
            await network.client(lan=False).get("https://inside.example.com/")
        with pytest.raises(feature_settings.SettingError):
            await network.client(lan=True).get("http://127.0.0.1:8123/")
    finally:
        await network.aclose()


# --- Startup ------------------------------------------------------------------------------------


def test_what_the_app_set_wins_over_dotenv_and_a_bad_value_is_left_out(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_API_TOKEN", "token-for-tests-0123456789")
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.setenv("HUB_ENABLED", "true")
    monkeypatch.setenv("HUB_DIR", str(tmp_path))
    monkeypatch.setenv("NTFY_URL", "https://from-dotenv.example.com/t")
    store = AppSettings(tmp_path)
    store.update(
        {"ntfy_url": None, "hosting_provider": "nowhere", "outdoor_activities": ["surf"]}, "d_1"
    )
    settings = with_app_settings(Settings())
    assert settings.ntfy_url is None
    assert settings.outdoor_activities == ["surf"]
    assert settings.hosting_provider == ""


def test_a_mailbox_added_in_accounts_starts_what_needs_one_without_a_restart(app):
    """Folder suggestions, the Mails screen and the follow-ups start with the first mailbox
    the agent may write to, added in the Accounts screen, and leave with the last one."""

    async def no_check(*_args) -> None:
        return None

    app.app.state.accounts.check = no_check
    before = about(app)
    assert not {"mail_folders", "mail_automations", "followups"} & set(before)
    mail = features(app)["mail_folders"]
    assert mail["missing"] and mail["configure"]["configured"] is False
    body = {
        "provider": "fastmail",
        "address": "jo@example.com",
        "password": "app-password-1",
        "services": {"mail": {"on": True, "access": "write"}},
    }
    added = app.post(f"{BASE}/accounts", json=body)
    assert added.status_code == 201, added.text
    now = set(about(app))
    assert {"mail_folders", "mail_automations", "followups"} <= now
    registry = app.app.state.agent.tools
    assert registry.folder_suggestions is not None and registry.followups is not None
    assert "follow_up_email" in registry.names()
    state = features(app)["mail_folders"]
    assert state["missing"] is None and state["configure"]["configured"] is True
    removed = app.delete(f"{BASE}/accounts/{added.json()['account']['id']}")
    assert removed.status_code == 204
    assert not {"mail_folders", "mail_automations", "followups"} & set(about(app))


def test_the_backup_leaves_the_secrets_out():
    from lineup_agent import hub_backup

    assert feature_settings.SECRETS_FILE in hub_backup.LEFT_OUT
    assert feature_settings.VALUES_FILE in hub_backup.FILES


# --- Every message in the app's languages ------------------------------------------------------

SCREENS = (
    "hub_features.py",
    "hub_feature_settings.py",
    "hub_accounts.py",
    "accounts.py",
    "hub_repos.py",
    "hub_connector_sign_in.py",
    "hub_handoff_trust.py",
)
ERRORS = {"HubError": 2, "AccountError": 2, "invalid": 1, "bad_request": 0, "not_found": 0}


def _template(node) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(
            str(part.value) if isinstance(part, ast.Constant) else "{}" for part in node.values
        )
    return None


def test_every_error_the_app_shows_is_in_every_language():
    """An error of the screens where the app shows the server's words (Features, Accounts,
    followed repositories) has its French, Spanish and Chinese in hub_messages."""
    folder = Path(hub_messages.__file__).parent
    missing = []
    for name in SCREENS:
        tree = ast.parse((folder / name).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            called = getattr(node.func, "id", getattr(node.func, "attr", ""))
            index = ERRORS.get(called)
            if index is None or len(node.args) <= index:
                continue
            text = _template(node.args[index])
            if text is None or not any(c.isalpha() for c in text.replace("{}", "")):
                continue
            if text not in hub_messages.MESSAGES:
                missing.append(f"{name}:{node.lineno} {text}")
    assert missing == []
    for english, words in hub_messages.MESSAGES.items():
        assert len(words) == 3 and all(w.count("{}") == english.count("{}") for w in words), english


def test_a_message_with_values_is_translated_with_them():
    detail = "The sign-in could not start: gitlab.example.com could not be resolved"
    assert hub_messages.localize(detail, "fr") == (
        "La connexion n'a pas pu démarrer : gitlab.example.com est introuvable"
    )
    assert hub_messages.localize("Something new.", "fr") == "Something new."
    assert hub_messages.localize("No such account.", "en") == "No such account."
