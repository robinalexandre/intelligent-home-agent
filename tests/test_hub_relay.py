"""Pushes through the published app's relay (hub_relay.py, docs/hub-api.md §11.4): one
registration kept for the owner only, each device token registered, the push handed over
with the hub's secret in the relay's fixed payload, and nothing of the item's text in what
the relay gets."""

import asyncio
import json
import stat
import sys

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from lineup_agent.hub import install
from lineup_agent.hub import router as hub_router
from lineup_agent.hub_apns import Push
from lineup_agent.hub_push import Event, Prefs, PushCenter, alert_payload, router
from lineup_agent.hub_relay import (
    REGISTRATION_FILE,
    RelayClient,
    build_relay,
    relay_base,
    relay_payload,
)
from lineup_agent.hub_store import HubStore
from lineup_agent.i18n import strings

RELAY = "https://relay.example.com"
TOKEN = "ab" * 32


class FakeRelay:
    """The relay's contract (docs/hub-api.md §11.4): registration, device tokens, pushes."""

    def __init__(self) -> None:
        self.registrations: list[dict] = []
        self.pushes: list[httpx.Request] = []
        self.devices: list[tuple[str, dict]] = []
        self.secrets = {"relay_1"}
        self.owned: set[str] = set()
        self.answers: list[httpx.Response] = []
        self.down = False

    def handle(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("down")
        body = json.loads(request.content or b"{}")
        if request.url.path == "/relay/v1/hubs":
            self.registrations.append(body)
            n = len(self.registrations)
            self.secrets.add(f"relay_{n}")
            hub = {"id": f"h_{n}", "name": body["name"], "created_at": "2026-12-06T10:00:00Z"}
            return httpx.Response(201, json={"hub": hub, "secret": f"relay_{n}"})
        if request.headers["authorization"].removeprefix("Bearer ") not in self.secrets:
            return httpx.Response(401, json={"detail": "unknown", "code": "unauthorized"})
        if request.url.path == "/relay/v1/devices":
            self.devices.append((request.method, body))
            if request.method == "POST":
                self.owned.add(body["device_token"])
                return httpx.Response(201, json={"device": "0123456789ab"})
            self.owned.discard(body["device_token"])
            return httpx.Response(204)
        assert request.url.path == "/relay/v1/push"
        assert set(body) == {"device_token", "environment", "payload"}
        self.pushes.append(request)
        if body["device_token"] not in self.owned:
            return httpx.Response(403, json={"detail": "register", "code": "forbidden"})
        if self.answers:
            return self.answers.pop(0)
        return httpx.Response(200, json={"apns_id": "id-1"})


def client_for(relay: FakeRelay, tmp_path, **kwargs) -> RelayClient:
    http = httpx.AsyncClient(transport=httpx.MockTransport(relay.handle))
    return RelayClient(RELAY, tmp_path, http, retry_delay=0, **kwargs)


def push(payload=None) -> Push:
    return Push(TOKEN, "production", payload or {"aps": {"badge": 1}}, collapse_id="badge")


async def test_the_hub_registers_once_and_keeps_its_id_and_secret_for_its_owner(tmp_path):
    relay = FakeRelay()
    client = client_for(relay, tmp_path, bundle_id="com.example.lineup")
    assert client.hub_id is None
    assert (await client.send(push())).ok
    assert (await client.send(push())).ok
    assert relay.registrations == [{"name": "Home hub"}] and client.hub_id == "h_1"
    saved = json.loads((tmp_path / REGISTRATION_FILE).read_text())
    assert saved == {"url": RELAY, "hub_id": "h_1", "secret": "relay_1"}
    if sys.platform != "win32":
        assert stat.S_IMODE((tmp_path / REGISTRATION_FILE).stat().st_mode) == 0o600
    # After a restart the kept secret is used, with no new registration.
    again = client_for(relay, tmp_path)
    assert again.hub_id == "h_1"
    assert (await again.send(push())).ok and len(relay.registrations) == 1


async def test_a_token_the_relay_does_not_hold_is_registered_then_pushed(tmp_path):
    relay = FakeRelay()
    result = await client_for(relay, tmp_path).send(push())
    assert result.ok and result.apns_id == "id-1"
    assert relay.devices == [("POST", {"device_token": TOKEN})] and len(relay.pushes) == 2
    [first, second] = relay.pushes
    assert second.headers["authorization"] == "Bearer relay_1"
    assert json.loads(second.content) == {
        "device_token": TOKEN,
        "environment": "production",
        "payload": {"aps": {"badge": 1, "content-available": 1}},
    }


def test_the_payload_keeps_only_what_the_relay_takes():
    direct = {
        "aps": {
            "alert": {"title": "Lineup", "subtitle": "x", "body": "Something new"},
            "thread-id": "hub",
            "interruption-level": "active",
            "category": "reminder.due",
            "mutable-content": 1,
            "sound": "default",
            "badge": 2,
        },
        "hub": {"n": "n_1"},
    }
    assert relay_payload(direct) == {
        "aps": {
            "alert": {"title": "Lineup", "body": "Something new"},
            "category": "reminder.due",
            "mutable-content": 1,
            "sound": "default",
            "badge": 2,
        },
        "ref": "n_1",
    }
    silent = {"aps": {"content-available": 1}, "hub": {"changed": ["reminders"], "cleared": []}}
    assert relay_payload(silent) == {"aps": {"content-available": 1}}


async def test_what_the_relay_gets_holds_no_text_of_the_item(tmp_path):
    relay = FakeRelay()
    event = Event("reminder.due", "call-jo", "perso", "Call Jo", body="About the lease")
    payload = alert_payload(event, "n_1", Prefs.of({}), 2, strings("en"), relayed=True)
    await client_for(relay, tmp_path).send(push(payload))
    sent = json.loads(relay.pushes[-1].content)["payload"]
    assert "Call Jo" not in str(sent) and "lease" not in str(sent) and "call-jo" not in str(sent)
    assert sent["ref"] == "n_1" and sent["aps"]["category"] == "reminder.due"
    assert sent["aps"]["mutable-content"] == 1 and "hub" not in sent


async def test_a_secret_the_relay_forgot_registers_again_once(tmp_path):
    relay = FakeRelay()
    client = client_for(relay, tmp_path)
    await client.send(push())
    relay.secrets.clear()
    assert (await client.send(push())).ok
    assert len(relay.registrations) == 2 and client.hub_id == "h_2"


async def test_a_gone_token_and_a_transient_failure_answer_as_apple_would(tmp_path):
    relay = FakeRelay()
    relay.owned.add(TOKEN)
    client = client_for(relay, tmp_path)
    relay.answers = [httpx.Response(410, json={"code": "device_gone", "reason": "Unregistered"})]
    assert (await client.send(push())).gone
    relay.answers = [httpx.Response(502, json={"code": "upstream"}), httpx.Response(200)]
    assert (await client.send(push())).ok and len(relay.pushes) == 3


async def test_a_relay_that_does_not_answer_is_a_result_never_an_exception(tmp_path):
    relay = FakeRelay()
    relay.down = True
    client = client_for(relay, tmp_path)
    result = await client.send(push())
    assert result.status == 0 and not (tmp_path / REGISTRATION_FILE).exists()
    assert await client.add_device(TOKEN) is False


async def test_another_relays_secret_is_not_used(tmp_path):
    (tmp_path / REGISTRATION_FILE).write_text(
        json.dumps({"url": "https://other.example.com", "hub_id": "h_9", "secret": "relay_9"})
    )
    relay = FakeRelay()
    await client_for(relay, tmp_path).send(push())
    assert len(relay.registrations) == 1


@pytest.mark.parametrize("url", [None, "", "http://relay.example.com"])
def test_a_relay_without_an_https_address_is_off(tmp_path, url):
    assert build_relay(url, tmp_path, None, None) is None


@pytest.mark.parametrize("url", [RELAY, f"{RELAY}/", f"{RELAY}/relay/v1", f"{RELAY}/relay/v1/"])
async def test_the_relay_s_address_may_name_its_api_root(tmp_path, url):
    assert relay_base(url) == RELAY
    relay = FakeRelay()
    http = httpx.AsyncClient(transport=httpx.MockTransport(relay.handle))
    client = RelayClient(url, tmp_path, http, retry_delay=0)
    assert (await client.send(push())).ok
    # The paths stay /relay/v1/…, and a hub registered under the other spelling keeps its
    # registration.
    assert relay.registrations == [{"name": "Home hub"}]
    assert json.loads((tmp_path / REGISTRATION_FILE).read_text())["url"] == RELAY


async def test_a_hub_no_device_wants_pushes_from_never_registers_with_the_relay(tmp_path):
    """A test run, a demo or a server just installed: no phone asked for pushes, so the
    relay never hears of it, however often it starts."""
    store = HubStore(tmp_path / "hub.sqlite")
    relay = FakeRelay()
    try:
        for _ in range(3):
            center = PushCenter(store, client_for(relay, tmp_path), "UTC", relayed=True)
            center.start()
            await asyncio.sleep(0.05)
            await center.aclose()
        code = store.mint_code("app", None, "agent").code
        store.pair(code, None, "ios", None, None, "iPhone")
        paired = PushCenter(store, client_for(relay, tmp_path), "UTC", relayed=True)
        paired.start()
        await asyncio.sleep(0.05)
        await paired.aclose()
        assert relay.registrations == [] and not (tmp_path / REGISTRATION_FILE).exists()
    finally:
        store.close()


async def test_a_hub_whose_devices_want_pushes_registers_at_start_when_it_lost_it(tmp_path):
    store = HubStore(tmp_path / "hub.sqlite")
    relay = FakeRelay()
    code = store.mint_code("app", None, "agent").code
    device, _ = store.pair(code, None, "ios", None, None, "iPhone")
    store.set_push(device.id, TOKEN, "production", {})
    try:
        center = PushCenter(store, client_for(relay, tmp_path), "UTC", relayed=True)
        center.start()
        await asyncio.sleep(0.05)
        await center.aclose()
        assert relay.registrations == [{"name": "Home hub"}]
        # A restart reads the registration kept in HUB_DIR.
        again = PushCenter(store, client_for(relay, tmp_path), "UTC", relayed=True)
        again.start()
        await asyncio.sleep(0.05)
        await again.aclose()
        assert len(relay.registrations) == 1 and again.transport.hub_id == "h_1"
        # A relay that does not answer leaves the hub as it was, to register at the next push.
        relay.down = True
        (tmp_path / REGISTRATION_FILE).unlink()
        down = PushCenter(store, client_for(relay, tmp_path), "UTC", relayed=True)
        down.start()
        await asyncio.sleep(0.05)
        await down.aclose()
        assert down.transport.hub_id is None
    finally:
        store.close()


# --- The app learns its hub's relay id ----------------------------------------------------


@pytest.fixture
def relayed_app(tmp_path):
    store = HubStore(tmp_path / "hub.sqlite")
    relay = FakeRelay()
    app = FastAPI()
    install(app)
    app.include_router(router)
    app.include_router(hub_router)
    app.state.hub = store
    app.state.hub_push = PushCenter(store, client_for(relay, tmp_path), "UTC", relayed=True)
    yield app, store, relay
    store.close()


def test_registering_for_pushes_claims_the_token_and_names_the_relay_hub(relayed_app):
    app, store, relay = relayed_app
    code = store.mint_code("app", None, "agent").code
    _, token = store.pair(code, None, "ios", None, None, "iPhone")
    auth = {"Authorization": f"Bearer {token}"}
    client = TestClient(app)
    answer = client.put(
        "/hub/v1/devices/me/push",
        json={"apns_token": TOKEN, "environment": "production"},
        headers=auth,
    )
    assert answer.status_code == 200 and answer.json()["relay_hub"] == "h_1"
    assert relay.devices == [("POST", {"device_token": TOKEN})]
    assert client.delete("/hub/v1/devices/me/push", headers=auth).status_code == 204
    assert relay.devices[-1] == ("DELETE", {"device_token": TOKEN})


def test_about_names_the_relay_hub_to_a_paired_app_once_registered(relayed_app):
    app, store, _ = relayed_app
    app.state.settings = type("S", (), {"language": "en", "assistant_name": "Assistant"})()
    code = store.mint_code("app", None, "agent").code
    _, token = store.pair(code, None, "ios", None, None, "iPhone")
    auth = {"Authorization": f"Bearer {token}"}
    client = TestClient(app)
    assert "relay_hub" not in client.get("/hub/v1/about", headers=auth).json()
    asyncio.run(app.state.hub_push.transport.register())
    assert client.get("/hub/v1/about", headers=auth).json()["relay_hub"] == "h_1"
    # Without a token, or with a wrong one, nobody learns it: the app trusts only its own answer.
    assert "relay_hub" not in client.get("/hub/v1/about").json()
    wrong = {"Authorization": "Bearer hub_wrong"}
    assert "relay_hub" not in client.get("/hub/v1/about", headers=wrong).json()
