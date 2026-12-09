import hashlib
import json
import logging
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI

from lineup_agent import push_relay
from lineup_agent.hub import install
from lineup_agent.hub_apns import ApnsClient, ApnsConfig
from lineup_agent.push_relay import (
    Limits,
    PushRelay,
    RelayStore,
    open_relay,
    router,
    token_ref,
)

TOKEN = "ab12" * 16
OTHER = "cd34" * 16
BUNDLE = "cloud.iris-agent.lineup"
ALERT = {"aps": {"alert": {"title": "Rappel", "body": "Un rappel t'attend"}, "sound": "default"}}


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class Apple:
    """Apple's gateway: answers in order, records every request."""

    def __init__(self, *answers: httpx.Response) -> None:
        self.answers = list(answers)
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.answers:
            answer = self.answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
        return httpx.Response(200, headers={"apns-id": "A-1"})


def apns_client(apple: Apple) -> ApnsClient:
    http = httpx.AsyncClient(transport=httpx.MockTransport(apple.handle))
    config = ApnsConfig(ec.generate_private_key(ec.SECP256R1()), "KEY1234567", "TEAM12", BUNDLE)
    return ApnsClient(config, http, retry_delay=0)


def relay_app(
    tmp_path: Path, apple: Apple | None = None, limits: Limits | None = None, clock=None
) -> FastAPI:
    app = FastAPI()
    install(app)
    app.include_router(router)
    apns = apns_client(apple) if apple is not None else None
    store = RelayStore(tmp_path / "relay.sqlite")
    app.state.push_relay = PushRelay(store, apns, limits or Limits(), clock or Clock())
    return app


async def call(app, method, path, secret=None, body=None, address="127.0.0.1"):
    headers = {"Authorization": f"Bearer {secret}"} if secret else {}
    transport = httpx.ASGITransport(app=app, client=(address, 1234))
    async with httpx.AsyncClient(transport=transport, base_url="http://relay") as client:
        return await client.request(method, f"/relay/v1{path}", json=body, headers=headers)


async def register(app, name="Maison de Sam", address="127.0.0.1", token=None) -> str:
    """A new hub's secret; with ``token``, the hub has registered that device too."""
    answer = await call(app, "POST", "/hubs", body={"name": name}, address=address)
    assert answer.status_code == 201, answer.text
    secret = answer.json()["secret"]
    if token is not None:
        claimed = await call(app, "POST", "/devices", secret, {"device_token": token})
        assert claimed.status_code == 201, claimed.text
    return secret


def relay_hub_id(app) -> str:
    [hub] = app.state.push_relay.store.hubs()
    return hub.id


def push_body(payload=None, token=TOKEN, environment="production") -> dict:
    return {"device_token": token, "environment": environment, "payload": payload or ALERT}


# --- Registration ------------------------------------------------------------------------


async def test_a_hub_registers_and_only_its_secrets_hash_is_kept(tmp_path):
    app = relay_app(tmp_path)
    answer = await call(app, "POST", "/hubs", body={"name": "  Maison   de Sam "})
    assert answer.status_code == 201
    hub, secret = answer.json()["hub"], answer.json()["secret"]
    assert hub["name"] == "Maison de Sam"
    assert hub["id"].startswith("h_")
    assert secret.startswith("relay_")
    assert answer.headers["cache-control"] == "no-store"
    with sqlite3.connect(tmp_path / "relay.sqlite") as db:
        rows = db.execute("SELECT id, secret_hash FROM hubs").fetchall()
    assert rows == [(hub["id"], hashlib.sha256(secret.encode()).hexdigest())]
    for path in tmp_path.iterdir():
        assert secret.encode() not in path.read_bytes()


async def test_two_hubs_get_two_secrets(tmp_path):
    app = relay_app(tmp_path)
    assert await register(app) != await register(app)


@pytest.mark.parametrize("body", [{}, {"name": "  "}, {"name": 4}, {"name": "x" * 61}])
async def test_a_hub_needs_a_short_name(tmp_path, body):
    answer = await call(relay_app(tmp_path), "POST", "/hubs", body=body)
    assert answer.status_code == 422
    assert answer.json()["code"] == "invalid"
    assert answer.json()["field"] == "name"


async def test_registrations_are_limited_per_address_and_a_bad_one_costs_nothing(tmp_path):
    clock = Clock()
    app = relay_app(tmp_path, limits=Limits(registrations_per_day=2), clock=clock)
    await call(app, "POST", "/hubs", body={})
    await register(app)
    await register(app)
    answer = await call(app, "POST", "/hubs", body={"name": "again"})
    assert answer.status_code == 429
    assert answer.json()["code"] == "rate_limited"
    assert 0 < int(answer.headers["retry-after"]) <= 24 * 3600
    await register(app, address="10.0.0.9")
    clock.now += 24 * 3600
    await register(app)


async def test_the_relay_takes_no_more_hubs_than_its_cap(tmp_path):
    app = relay_app(tmp_path, limits=Limits(max_hubs=2))
    await register(app, address="10.0.0.1")
    secret = await register(app, address="10.0.0.2")
    answer = await call(app, "POST", "/hubs", body={"name": "third"}, address="10.0.0.3")
    assert answer.status_code == 409
    assert answer.json()["code"] == "too_many"
    assert (await call(app, "DELETE", "/hubs/me", secret)).status_code == 204
    await register(app, address="10.0.0.3")


async def test_a_hub_deletes_itself_and_its_secret_stops_working(tmp_path):
    apple = Apple()
    app = relay_app(tmp_path, apple)
    secret = await register(app, token=TOKEN)
    other = await register(app, token=OTHER)
    assert (await call(app, "DELETE", "/hubs/me", secret)).status_code == 204
    assert (await call(app, "DELETE", "/hubs/me", secret)).status_code == 401
    assert (await call(app, "POST", "/push", secret, push_body())).status_code == 401
    assert (await call(app, "POST", "/push", other, push_body(token=OTHER))).status_code == 200
    assert len(apple.requests) == 1
    # Its devices went with it: another hub may register them now.
    claimed = await call(app, "POST", "/devices", other, {"device_token": TOKEN})
    assert claimed.status_code == 201


# --- Authentication ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "secret", [None, "relay_" + "x" * 43, "relay_short", "hub_" + "x" * 43, "Basic abc"]
)
async def test_a_push_needs_a_known_hub_secret(tmp_path, secret):
    apple = Apple()
    app = relay_app(tmp_path, apple)
    await register(app)
    answer = await call(app, "POST", "/push", secret, push_body())
    assert answer.status_code == 401
    assert answer.json()["code"] == "unauthorized"
    assert answer.headers["www-authenticate"] == "Bearer"
    assert apple.requests == []


async def test_registrations_from_every_address_together_are_limited(tmp_path):
    clock = Clock()
    app = relay_app(tmp_path, limits=Limits(registrations_per_day_total=3), clock=clock)
    for n in range(3):
        await register(app, address=f"10.0.1.{n}")
    answer = await call(app, "POST", "/hubs", body={"name": "x"}, address="10.0.2.1")
    assert answer.status_code == 429
    assert answer.json()["detail"] == "This relay takes no more hubs today."
    clock.now += 24 * 3600
    await register(app, address="10.0.2.1")


async def test_registrations_from_one_network_are_limited(tmp_path):
    limits = Limits(registrations_per_day=5, registrations_per_day_network=3)
    app = relay_app(tmp_path, limits=limits)
    for n in range(3):
        await register(app, address=f"198.51.100.{n}")
    answer = await call(app, "POST", "/hubs", body={"name": "x"}, address="198.51.100.9")
    assert answer.status_code == 429
    assert answer.json()["detail"] == "Too many hubs registered from this network today."
    v6 = await call(app, "POST", "/hubs", body={"name": "x"}, address="2001:db8:9::1")
    assert v6.status_code == 201
    await register(app, address="198.51.101.1")


async def test_the_spent_global_budget_is_logged_once_per_window(tmp_path, caplog):
    clock = Clock()
    app = relay_app(tmp_path, limits=Limits(registrations_per_day_total=1), clock=clock)
    await register(app, address="10.0.1.1")
    for n in range(3):
        await call(app, "POST", "/hubs", body={"name": "x"}, address=f"10.0.{n + 2}.1")
    assert caplog.text.count("registrations are spent") == 1
    clock.now += 24 * 3600
    await register(app, address="10.0.9.1")
    await call(app, "POST", "/hubs", body={"name": "x"}, address="10.0.8.1")
    assert caplog.text.count("registrations are spent") == 2


@pytest.mark.parametrize(
    ("host", "key"),
    [
        ("203.0.113.7", "203.0.113.7"),
        ("2001:db8:aa:bb::1", "2001:db8:aa::/48"),
        ("2001:db8:aa:ffff:1:2:3:4", "2001:db8:aa::/48"),
        ("::ffff:203.0.113.7", "203.0.113.7"),
        ("testclient", "testclient"),
    ],
)
def test_an_ipv6_caller_is_counted_by_its_48(host, key):
    assert push_relay.budget_key(host) == key


@pytest.mark.parametrize(
    ("host", "network"),
    [
        ("203.0.113.7", "203.0.113.0/24"),
        ("2001:db8:aa:bb::1", "2001:db8::/32"),
        ("::ffff:203.0.113.7", "203.0.113.0/24"),
    ],
)
def test_a_callers_network_is_its_ipv4_24_or_ipv6_32(host, network):
    assert push_relay.network_key(host) == network


async def test_ipv6_addresses_of_one_48_share_a_registration_budget(tmp_path):
    app = relay_app(tmp_path, limits=Limits(registrations_per_day=2))
    await register(app, address="2001:db8:1:1::1")
    await register(app, address="2001:db8:1:2::1")
    answer = await call(app, "POST", "/hubs", body={"name": "x"}, address="2001:db8:1:3::1")
    assert answer.status_code == 429
    await register(app, address="2001:db8:2::1")


async def test_a_hub_with_no_device_that_never_pushed_is_deleted_after_7_days(tmp_path):
    now = [datetime(2026, 12, 1, tzinfo=UTC)]
    app = relay_app(tmp_path, Apple(), limits=Limits(max_hubs=3))
    store = app.state.push_relay.store
    store.now = lambda: now[0]
    unused = await register(app, address="10.0.0.1")
    waiting = await register(app, token=TOKEN, address="10.0.0.2")
    busy = await register(app, token=OTHER, address="10.0.0.3")
    assert (await call(app, "POST", "/push", busy, push_body(token=OTHER))).status_code == 200
    now[0] += timedelta(days=6)
    assert (await call(app, "POST", "/hubs", body={"name": "x"})).status_code == 409
    now[0] += timedelta(days=2)
    await register(app, address="10.0.0.4")
    assert (await call(app, "DELETE", "/hubs/me", unused)).status_code == 401
    # A hub that holds a device is kept, pushed or not.
    assert (await call(app, "POST", "/push", waiting, push_body())).status_code == 200
    assert (await call(app, "POST", "/push", busy, push_body(token=OTHER))).status_code == 200


async def test_a_hub_with_no_device_and_no_push_for_30_days_is_deleted(tmp_path):
    now = [datetime(2026, 12, 1, tzinfo=UTC)]
    app = relay_app(tmp_path, Apple())
    store = app.state.push_relay.store
    store.now = lambda: now[0]
    gone = await register(app, token=TOKEN, address="10.0.0.1")
    kept = await register(app, token=OTHER, address="10.0.0.2")
    for secret, token in ((gone, TOKEN), (kept, OTHER)):
        sent = await call(app, "POST", "/push", secret, push_body(token=token))
        assert sent.status_code == 200
    assert (await call(app, "DELETE", "/devices", gone, {"device_token": TOKEN})).status_code == 204
    now[0] += timedelta(days=29)
    store.expire()
    assert len(store.hubs()) == 2
    now[0] += timedelta(days=2)
    store.expire()
    # The hub still holding a device stays, however long it was quiet.
    assert [hub.name for hub in store.hubs()] == ["Maison de Sam"]
    assert (await call(app, "DELETE", "/hubs/me", gone)).status_code == 401
    assert (await call(app, "POST", "/push", kept, push_body(token=OTHER))).status_code == 200


async def test_only_a_push_apple_took_counts_as_the_hubs_last_push(tmp_path):
    apple = Apple(
        httpx.Response(400, json={"reason": "BadTopic"}),
        httpx.Response(500, json={"reason": "InternalServerError"}),
        httpx.Response(500, json={"reason": "InternalServerError"}),
    )
    app = relay_app(tmp_path, apple)
    secret = await register(app, token=TOKEN)
    assert (await call(app, "POST", "/push", secret, push_body())).status_code == 422
    assert (await call(app, "POST", "/push", secret, push_body())).status_code == 502
    [hub] = app.state.push_relay.store.hubs()
    assert hub.last_push_on is None
    assert (await call(app, "POST", "/push", secret, push_body())).status_code == 200
    [hub] = app.state.push_relay.store.hubs()
    assert hub.last_push_on is not None


# --- Device tokens -----------------------------------------------------------------------


async def test_a_hub_pushes_only_to_device_tokens_it_registered(tmp_path):
    apple = Apple()
    app = relay_app(tmp_path, apple)
    mine = await register(app, token=TOKEN)
    intruder = await register(app, address="10.0.0.2")
    answer = await call(app, "POST", "/push", intruder, push_body())
    assert answer.status_code == 403
    assert answer.json()["code"] == "forbidden"
    taken = await call(app, "POST", "/devices", intruder, {"device_token": TOKEN.upper()})
    assert taken.status_code == 409
    assert taken.json()["code"] == "taken"
    assert (await call(app, "POST", "/push", intruder, push_body())).status_code == 403
    assert apple.requests == []
    assert (
        await call(app, "DELETE", "/devices", intruder, {"device_token": TOKEN})
    ).status_code == 404
    assert (await call(app, "DELETE", "/devices", mine, {"device_token": TOKEN})).status_code == 204
    assert (await call(app, "POST", "/push", mine, push_body())).status_code == 403
    claimed = await call(app, "POST", "/devices", intruder, {"device_token": TOKEN})
    assert claimed.status_code == 201


async def test_claims_lapse_once_their_hub_pushed_nothing_for_30_days(tmp_path):
    now = [datetime(2026, 12, 1, tzinfo=UTC)]
    app = relay_app(tmp_path, Apple())
    app.state.push_relay.store.now = lambda: now[0]
    squatter = await register(app, token=TOKEN)
    claimed = await call(app, "POST", "/devices", squatter, {"device_token": OTHER})
    assert claimed.status_code == 201
    assert (await call(app, "POST", "/push", squatter, push_body())).status_code == 200
    real = await register(app, address="10.0.0.2")
    now[0] += timedelta(days=29)
    taken = await call(app, "POST", "/devices", real, {"device_token": TOKEN})
    assert taken.status_code == 409
    # A push to any of its tokens keeps all the hub's claims: 30 days run again from it.
    assert (await call(app, "POST", "/push", squatter, push_body(token=OTHER))).status_code == 200
    now[0] += timedelta(days=29)
    assert (await call(app, "POST", "/devices", real, {"device_token": TOKEN})).status_code == 409
    now[0] += timedelta(days=2)
    claimed = await call(app, "POST", "/devices", real, {"device_token": TOKEN})
    assert claimed.status_code == 201
    assert (await call(app, "POST", "/push", real, push_body())).status_code == 200
    assert (await call(app, "POST", "/push", squatter, push_body())).status_code == 403


async def test_a_device_paired_with_this_servers_own_hub_is_never_relayed(tmp_path):
    apple = Apple()
    app = relay_app(tmp_path, apple)
    secret = await register(app, token=TOKEN)
    app.state.push_relay.own_token = lambda token: token == TOKEN
    answer = await call(app, "POST", "/devices", secret, {"device_token": OTHER})
    assert answer.status_code == 201
    refused = await call(app, "POST", "/devices", await register(app), {"device_token": TOKEN})
    assert refused.status_code == 409
    assert refused.json()["code"] == "taken"
    # Claimed before the device paired here: still refused.
    assert (await call(app, "POST", "/push", secret, push_body())).status_code == 403
    assert apple.requests == []


async def test_a_device_gone_at_apple_is_released(tmp_path):
    app = relay_app(tmp_path, Apple(httpx.Response(410, json={"reason": "Unregistered"})))
    secret = await register(app, token=TOKEN)
    assert (await call(app, "POST", "/push", secret, push_body())).status_code == 410
    assert (await call(app, "POST", "/push", secret, push_body())).status_code == 403


async def test_a_hub_registers_a_bounded_number_of_devices(tmp_path, monkeypatch):
    monkeypatch.setattr(push_relay, "DEVICES_PER_HUB", 2)
    app = relay_app(tmp_path)
    secret = await register(app, token=TOKEN)
    assert (await call(app, "POST", "/devices", secret, {"device_token": OTHER})).status_code == 201
    third = await call(app, "POST", "/devices", secret, {"device_token": "ef56" * 16})
    assert third.status_code == 409
    assert third.json()["code"] == "too_many"


async def test_a_hub_cannot_set_relay_hub_itself(tmp_path):
    app = relay_app(tmp_path, Apple())
    secret = await register(app, token=TOKEN)
    answer = await call(app, "POST", "/push", secret, push_body({**ALERT, "relay_hub": "h_x"}))
    assert answer.status_code == 422


async def test_device_tokens_are_kept_hashed(tmp_path):
    app = relay_app(tmp_path)
    await register(app, token=TOKEN)
    stored = b"".join(path.read_bytes() for path in tmp_path.iterdir())
    assert TOKEN.encode() not in stored
    assert hashlib.sha256(TOKEN.encode()).hexdigest().encode() in stored


# --- Sending -----------------------------------------------------------------------------


async def test_a_push_goes_to_apple_with_the_apps_topic(tmp_path):
    apple = Apple()
    app = relay_app(tmp_path, apple)
    secret = await register(app, token=TOKEN)
    payload = {
        "aps": {
            "alert": {"title": "Rappel", "body": "Un rappel t'attend"},
            "sound": "default",
            "badge": 3,
            "category": "reminder.due",
            "mutable-content": 1,
        },
        "ref": "n_7c1e",
    }
    answer = await call(app, "POST", "/push", secret, push_body(payload, TOKEN.upper()))
    assert answer.status_code == 200, answer.text
    assert answer.json() == {"apns_id": "A-1"}
    [sent] = apple.requests
    assert str(sent.url) == f"https://api.push.apple.com/3/device/{TOKEN}"
    assert sent.headers["apns-topic"] == BUNDLE
    assert sent.headers["apns-push-type"] == "alert"
    assert sent.headers["apns-priority"] == "10"
    assert "apns-collapse-id" not in sent.headers
    assert json.loads(sent.content) == {**payload, "relay_hub": relay_hub_id(app)}
    again = await call(app, "POST", "/devices", secret, {"device_token": TOKEN})
    assert (again.status_code, again.json()) == (200, {"device": token_ref(TOKEN)})


async def test_every_alert_is_mutable_so_lineup_can_drop_another_hubs(tmp_path):
    apple = Apple()
    app = relay_app(tmp_path, apple)
    secret = await register(app, token=TOKEN)
    alert = {"aps": {"alert": {"title": "Lineup", "body": "Du nouveau sur ton hub"}}}
    silent = {"aps": {"content-available": 1}}
    for payload in (alert, silent):
        answer = await call(app, "POST", "/push", secret, push_body(payload))
        assert answer.status_code == 200, answer.text
    first, second = (json.loads(r.content)["aps"] for r in apple.requests)
    assert first["mutable-content"] == 1 and first["alert"] == alert["aps"]["alert"]
    assert "mutable-content" not in second


async def test_a_silent_push_and_a_badge_only_push_go_at_low_priority(tmp_path):
    apple = Apple()
    app = relay_app(tmp_path, apple)
    secret = await register(app, token=TOKEN)
    silent = {"aps": {"content-available": 1}, "ref": "changed"}
    badge = {"aps": {"content-available": 1, "badge": 2}}
    for payload in (silent, badge):
        answer = await call(app, "POST", "/push", secret, push_body(payload, environment="sandbox"))
        assert answer.status_code == 200, answer.text
    first, second = apple.requests
    assert first.url.host == "api.sandbox.push.apple.com"
    assert (first.headers["apns-push-type"], first.headers["apns-priority"]) == ("background", "5")
    assert (second.headers["apns-push-type"], second.headers["apns-priority"]) == ("alert", "5")


async def test_texts_of_200_characters_are_taken(tmp_path):
    apple = Apple()
    app = relay_app(tmp_path, apple)
    secret = await register(app, token=TOKEN)
    payload = {"aps": {"alert": {"title": "t" * 200, "body": "b" * 200}}, "ref": "r" * 200}
    assert (await call(app, "POST", "/push", secret, push_body(payload))).status_code == 200


def aps(**fields) -> dict:
    return {"aps": {"alert": {"title": "Rappel"}, **fields}}


@pytest.mark.parametrize(
    ("body", "field"),
    [
        (push_body({**ALERT, "hub": {"n": "n_1"}}), "payload"),
        (push_body(aps(**{"thread-id": "x"})), "payload.aps"),
        (push_body(aps(**{"interruption-level": "critical"})), "payload.aps"),
        (push_body({"aps": {"alert": {"title": "a", "subtitle": "b"}}}), "payload.aps.alert"),
        (push_body({"aps": {"alert": "plain text"}}), "payload.aps.alert"),
        (push_body({"aps": {"alert": {"title": " "}}}), "payload.aps.alert"),
        (push_body({"aps": {"alert": {"title": "t" * 201}}}), "payload.aps.alert.title"),
        (push_body({"aps": {"alert": {"body": "b" * 201}}}), "payload.aps.alert.body"),
        (push_body({"aps": {"alert": {"body": 3}}}), "payload.aps.alert.body"),
        (push_body({**ALERT, "ref": "r" * 201}), "payload.ref"),
        (push_body({**ALERT, "ref": {"id": 1}}), "payload.ref"),
        (push_body({**ALERT, "ref": ""}), "payload.ref"),
        (push_body(aps(category="com.other.app")), "payload.aps.category"),
        (push_body(aps(sound="bell.caf")), "payload.aps.sound"),
        (push_body({"aps": {"content-available": 1, "sound": "default"}}), "payload.aps.sound"),
        (push_body({"aps": {"content-available": 2}}), "payload.aps.content-available"),
        (push_body({"aps": {"content-available": True}}), "payload.aps.content-available"),
        (push_body(aps(**{"mutable-content": "1"})), "payload.aps.mutable-content"),
        (push_body(aps(badge=-1)), "payload.aps.badge"),
        (push_body(aps(badge=True)), "payload.aps.badge"),
        (push_body(aps(badge=1.5)), "payload.aps.badge"),
        (push_body({"aps": {"badge": 1}}), "payload.aps"),
        (push_body({"aps": {}}), "payload.aps"),
        (push_body({"ref": "x"}), "payload.aps"),
        ({**push_body(), "payload": []}, "payload"),
        ({**push_body(), "topic": "com.other.app"}, "body"),
        ({**push_body(), "collapse_id": "x"}, "body"),
        (push_body(token="not-hex"), "device_token"),
        (push_body(token="ab"), "device_token"),
        ({"environment": "production", "payload": ALERT}, "device_token"),
        (push_body(environment="development"), "environment"),
    ],
)
async def test_anything_beyond_the_small_payload_is_refused(tmp_path, body, field):
    apple = Apple()
    app = relay_app(tmp_path, apple)
    secret = await register(app, token=TOKEN)
    answer = await call(app, "POST", "/push", secret, body)
    assert answer.status_code == 422, answer.text
    assert answer.json()["code"] == "invalid"
    assert answer.json()["field"] == field
    assert apple.requests == []


async def test_every_category_lineup_knows_is_taken(tmp_path):
    apple = Apple()
    app = relay_app(tmp_path, apple, Limits(pushes_per_minute=100))
    secret = await register(app, token=TOKEN)
    for category in sorted(push_relay.CATEGORIES):
        answer = await call(app, "POST", "/push", secret, push_body(aps(category=category)))
        assert answer.status_code == 200, category
    assert "pr.attention" in push_relay.CATEGORIES


async def test_a_large_body_is_refused(tmp_path):
    app = relay_app(tmp_path, Apple())
    secret = await register(app, token=TOKEN)
    body = {**push_body(), "padding": "x" * 9000}
    answer = await call(app, "POST", "/push", secret, body)
    assert answer.status_code == 413
    assert answer.json()["code"] == "too_large"


async def test_pushes_are_limited_per_hub_and_a_refused_one_costs_nothing(tmp_path):
    clock = Clock()
    apple = Apple()
    app = relay_app(tmp_path, apple, Limits(pushes_per_minute=2, pushes_per_day=3), clock)
    secret = await register(app, token=TOKEN)
    other = await register(app, token=OTHER)
    assert (await call(app, "POST", "/push", secret, push_body(aps(badge=-1)))).status_code == 422
    for _ in range(2):
        assert (await call(app, "POST", "/push", secret, push_body())).status_code == 200
    answer = await call(app, "POST", "/push", secret, push_body())
    assert answer.status_code == 429
    assert answer.json()["code"] == "rate_limited"
    assert 0 < int(answer.headers["retry-after"]) <= 60
    assert (await call(app, "POST", "/push", other, push_body(token=OTHER))).status_code == 200
    clock.now += 61
    assert (await call(app, "POST", "/push", secret, push_body())).status_code == 200
    clock.now += 61
    answer = await call(app, "POST", "/push", secret, push_body())
    assert answer.status_code == 429
    assert int(answer.headers["retry-after"]) > 3600
    assert len(apple.requests) == 4
    clock.now += 24 * 3600
    assert (await call(app, "POST", "/push", secret, push_body())).status_code == 200


@pytest.mark.parametrize(
    ("apple_answer", "status", "code", "reason"),
    [
        (httpx.Response(410, json={"reason": "Unregistered"}), 410, "device_gone", "Unregistered"),
        (
            httpx.Response(400, json={"reason": "BadDeviceToken"}),
            410,
            "device_gone",
            "BadDeviceToken",
        ),
        (
            httpx.Response(400, json={"reason": "DeviceTokenNotForTopic"}),
            410,
            "device_gone",
            "DeviceTokenNotForTopic",
        ),
        (
            httpx.Response(400, json={"reason": "BadExpirationDate"}),
            422,
            "apns_refused",
            "BadExpirationDate",
        ),
        (
            httpx.Response(413, json={"reason": "PayloadTooLarge"}),
            422,
            "apns_refused",
            "PayloadTooLarge",
        ),
        (
            httpx.Response(429, json={"reason": "TooManyRequests"}),
            429,
            "rate_limited",
            "TooManyRequests",
        ),
        (
            httpx.Response(403, json={"reason": "InvalidProviderToken"}),
            502,
            "upstream",
            "InvalidProviderToken",
        ),
        (
            httpx.Response(500, json={"reason": "InternalServerError"}),
            502,
            "upstream",
            "InternalServerError",
        ),
        (httpx.ConnectError("down"), 502, "upstream", "ConnectError"),
    ],
)
async def test_apples_answers_are_mapped_for_the_hub(tmp_path, apple_answer, status, code, reason):
    # Twice: a 429, a 5xx and no answer are tried once more by the APNs client.
    app = relay_app(tmp_path, Apple(apple_answer, apple_answer))
    secret = await register(app, token=TOKEN)
    answer = await call(app, "POST", "/push", secret, push_body())
    assert answer.status_code == status, answer.text
    assert answer.json()["code"] == code
    assert answer.json()["reason"] == reason
    if status == 429:
        assert answer.headers["retry-after"] == "60"


async def test_the_relay_keeps_nothing_about_a_push(tmp_path):
    app = relay_app(tmp_path, Apple())
    secret = await register(app, token=TOKEN)
    payload = {"aps": {"alert": {"title": "Zanzibar", "body": "Quokka"}}, "ref": "Narwhal"}
    assert (await call(app, "POST", "/push", secret, push_body(payload))).status_code == 200
    stored = b"".join(path.read_bytes() for path in tmp_path.iterdir())
    for text in (b"Zanzibar", b"Quokka", b"Narwhal", TOKEN.encode()):
        assert text not in stored


async def test_logs_never_hold_a_device_token_a_secret_or_a_payloads_text(tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    # The agent sets httpx to WARNING (main.py); the mask must hold at any level.
    caplog.set_level(logging.DEBUG, logger="httpx")
    apple = Apple(
        httpx.Response(200, headers={"apns-id": "A-1"}),
        httpx.Response(410, json={"reason": "Unregistered"}),
        httpx.ConnectError("down"),
        httpx.ConnectError("down"),
    )
    app = relay_app(tmp_path, apple)
    secret = await register(app, token=TOKEN)
    payload = {"aps": {"alert": {"title": "Zanzibar", "body": "Quokka"}}, "ref": "Narwhal"}
    for _ in range(3):
        await call(app, "POST", "/push", secret, push_body(payload, TOKEN.upper()))
    await call(app, "POST", "/push", secret, push_body({"aps": {"alert": {"title": "Q" * 300}}}))
    await call(app, "DELETE", "/hubs/me", secret)
    logged = "\n".join(
        [caplog.text] + [str(record.args) for record in caplog.records if record.args]
    )
    for text in (TOKEN, TOKEN.upper(), secret, "Zanzibar", "Quokka", "Narwhal", "QQQQ"):
        assert text not in logged
    assert token_ref(TOKEN) in caplog.text
    assert "410 Unregistered" in caplog.text
    # httpx's own request lines, whatever level its logger is at.
    assert "api.push.apple.com/3/device/<token>" in caplog.text


# --- Off ---------------------------------------------------------------------------------


async def test_the_relay_is_off_unless_enabled(tmp_path):
    app = FastAPI()
    install(app)
    app.include_router(router)
    assert open_relay(app, False, str(tmp_path), None, Limits()) is None
    for method, path in (
        ("POST", "/hubs"),
        ("DELETE", "/hubs/me"),
        ("POST", "/push"),
    ):
        answer = await call(app, method, path, "relay_" + "x" * 43, {"name": "x"})
        assert answer.status_code == 404, path
        assert answer.json()["code"] == "not_found"
    assert (await call(app, "GET", "/nothing")).status_code == 404
    assert not (tmp_path / "relay.sqlite").exists()


async def test_without_an_apns_key_pushes_answer_503(tmp_path):
    app = FastAPI()
    install(app)
    app.include_router(router)
    open_relay(app, True, str(tmp_path), None, Limits())
    secret = await register(app, token=TOKEN)
    answer = await call(app, "POST", "/push", secret, push_body())
    assert answer.status_code == 503
    assert answer.json()["code"] == "disabled"


# --- The operator's command line ---------------------------------------------------------


async def test_the_operator_lists_and_revokes_hubs(tmp_path, monkeypatch, capsys):
    app = FastAPI()
    install(app)
    app.include_router(router)
    open_relay(app, True, str(tmp_path), None, Limits())
    secret = await register(app, name="Chez Sam")

    monkeypatch.setenv("RELAY_DIR", str(tmp_path))
    assert push_relay.main(["list"]) == 0
    line = capsys.readouterr().out.strip()
    hub_id = line.split("\t")[0]
    assert line.endswith("\tChez Sam")
    assert push_relay.main(["revoke", hub_id]) == 0
    assert push_relay.main(["revoke", hub_id]) == 1
    assert (await call(app, "DELETE", "/hubs/me", secret)).status_code == 401


# --- The service on its own (relay/compose.yml) ------------------------------------------


def test_the_service_runs_on_its_own_settings(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setenv("RELAY_DIR", str(tmp_path))
    monkeypatch.setenv("RELAY_MAX_HUBS", "1")
    with TestClient(push_relay.create_app()) as client:
        assert client.get("/health").json() == {"status": "ok"}
        made = client.post("/relay/v1/hubs", json={"name": "Home"})
        assert made.status_code == 201
        assert client.post("/relay/v1/hubs", json={"name": "Two"}).json()["code"] == "too_many"
        secret = made.json()["secret"]
        auth = {"Authorization": f"Bearer {secret}"}
        claimed = client.post("/relay/v1/devices", json={"device_token": TOKEN}, headers=auth)
        assert claimed.status_code == 201
        pushed = client.post("/relay/v1/push", json=push_body(), headers=auth)
        assert pushed.status_code == 503 and pushed.json()["code"] == "disabled"
        assert client.get("/hub/v1/about").status_code == 404
    assert (tmp_path / "relay.sqlite").exists()


def test_the_relay_knows_the_categories_and_environments_the_hubs_send():
    from lineup_agent.hub_push import ENVIRONMENTS, LEVELS

    assert push_relay.CATEGORIES == set(LEVELS)
    assert push_relay.ENVIRONMENTS == ENVIRONMENTS


def test_a_relay_database_made_before_is_used_as_it_is(tmp_path):
    """The same file and schema as the relay that ran inside an agent (HUB_DIR/relay.sqlite):
    copied into RELAY_DIR, its hubs and their device claims go on working."""
    secret = "relay_" + "s" * 43
    db = sqlite3.connect(tmp_path / "relay.sqlite")
    db.executescript(push_relay._SCHEMA)
    db.execute(
        "INSERT INTO hubs (id, name, secret_hash, created_at, last_push_on) "
        "VALUES ('h_0123456789abcdef', 'Home hub', ?, '2026-11-01T10:00:00Z', '2026-12-08')",
        (hashlib.sha256(secret.encode()).hexdigest(),),
    )
    db.execute(
        "INSERT INTO devices (token_hash, hub_id, created_at) "
        "VALUES (?, 'h_0123456789abcdef', '2026-11-01T10:00:00Z')",
        (hashlib.sha256(TOKEN.encode()).hexdigest(),),
    )
    db.commit()
    db.close()
    store = RelayStore(tmp_path / "relay.sqlite")
    assert [hub.name for hub in store.hubs()] == ["Home hub"]
    hub = store.authenticate(secret)
    assert hub is not None and store.owns(hub.id, TOKEN)
    store.close()
