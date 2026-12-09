import asyncio
import gzip
import json
import logging
import sqlite3
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import respx
import uvicorn
from fastapi import FastAPI, Request, Response
from fastapi.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from lineup_agent import __version__, hub_store, main
from lineup_agent.config import Settings, get_settings
from lineup_agent.hub import (
    API_LEVEL,
    PAIR_ATTEMPTS,
    PAIR_FLOOD_FAILURES,
    RateLimiter,
    _budget_key,
    _request_hash,
    idempotent,
    install,
    read_json,
    respond,
)
from lineup_agent.hub_store import HubStore

AGENT_TOKEN = "secret-token"
BASE = "/hub/v1"
ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def env(monkeypatch, tmp_path):
    for name in ("GITHUB_TOKEN", "ANTHROPIC_API_KEY", "NTFY_URL", "HA_TOKEN", "NOTES_REPO"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AGENT_API_TOKEN", AGENT_TOKEN)
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("HUB_ENABLED", "true")
    monkeypatch.setenv("HUB_DIR", str(tmp_path / "hub"))
    monkeypatch.setenv("ASSISTANT_NAME", "Nova")
    monkeypatch.setenv("PUBLIC_URL", "https://agent.example.com")
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


@pytest.fixture
def client(env):
    with TestClient(main.app) as test_client:
        yield test_client


def hub_app(tmp_path: Path) -> FastAPI:
    """A bare app with the Hub's error handling and store, for helper routes."""
    app = FastAPI()
    install(app)
    app.state.hub = HubStore(tmp_path / "bare" / "hub.sqlite")
    return app


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def mint(client, kind="app", token=AGENT_TOKEN, **extra) -> dict:
    answer = client.post(
        f"{BASE}/pairing-codes", json={"kind": kind, **extra}, headers=bearer(token)
    )
    assert answer.status_code == 201, answer.text
    return answer.json()


def pair(client, kind="app", name="Sam's iPhone", platform="ios", **extra) -> tuple[dict, str]:
    code = mint(client, kind)["code"]
    answer = client.post(
        f"{BASE}/devices/pair", json={"code": code, "name": name, "platform": platform, **extra}
    )
    assert answer.status_code == 201, answer.text
    return answer.json()["device"], answer.json()["token"]


def tags(text: str) -> str:
    """``text`` spelled in Unicode tag characters, which no screen shows."""
    return "".join(chr(0xE0000 + ord(ch)) for ch in text)


def assert_error(answer, status: int, code: str, field: str | None = None) -> dict:
    assert answer.status_code == status, answer.text
    body = answer.json()
    assert body["code"] == code
    assert isinstance(body["detail"], str) and body["detail"]
    assert body.get("field") == field
    assert answer.headers["Cache-Control"] == "no-store"
    return body


# --- Pairing codes -------------------------------------------------------------------------


def test_the_agent_token_mints_a_pairing_code_with_its_link(client):
    answer = client.post(f"{BASE}/pairing-codes", json={"kind": "app"}, headers=bearer(AGENT_TOKEN))
    assert answer.status_code == 201
    body = answer.json()
    assert len(body["code"]) == 10
    assert body["pair_url"] == f"hub://pair?host=agent.example.com&code={body['code']}"
    expires = datetime.fromisoformat(body["expires_at"])
    assert body["expires_at"].endswith("Z")
    assert timedelta(minutes=9) < expires - datetime.now(UTC) <= timedelta(minutes=10)


def test_every_answer_carries_the_security_headers_and_no_store(client):
    answer = client.post(f"{BASE}/pairing-codes", json={"kind": "app"}, headers=bearer(AGENT_TOKEN))
    assert answer.headers["Cache-Control"] == "no-store"
    assert answer.headers["X-Content-Type-Options"] == "nosniff"
    assert answer.headers["X-Frame-Options"] == "DENY"


def test_minting_needs_the_agent_token_or_an_app(client):
    assert_error(client.post(f"{BASE}/pairing-codes", json={"kind": "app"}), 401, "unauthorized")
    answer = client.post(f"{BASE}/pairing-codes", json={"kind": "app"}, headers=bearer("nope"))
    assert_error(answer, 401, "unauthorized")
    assert answer.headers["WWW-Authenticate"] == "Bearer"
    _, app_token = pair(client)
    assert mint(client, "uploader", token=app_token)["code"]


def test_an_uploader_may_not_mint_codes(client):
    _, uploader = pair(client, kind="uploader", name="mac", platform="macos")
    answer = client.post(f"{BASE}/pairing-codes", json={"kind": "app"}, headers=bearer(uploader))
    assert_error(answer, 403, "forbidden")


def test_minting_checks_the_kind_and_the_name(client):
    for body, field in (
        ({}, "kind"),
        ({"kind": "admin"}, "kind"),
        ({"kind": "app", "name": "x" * 61}, "name"),
        ({"kind": "app", "name": 3}, "name"),
    ):
        answer = client.post(f"{BASE}/pairing-codes", json=body, headers=bearer(AGENT_TOKEN))
        assert_error(answer, 422, "invalid", field)


def test_minting_ignores_an_idempotency_key_and_never_stores_the_code(client, env):
    headers = {**bearer(AGENT_TOKEN), "Idempotency-Key": "7b0c5f0e-1d2c-4a8b-9a51-3c1f"}
    first = client.post(f"{BASE}/pairing-codes", json={"kind": "app"}, headers=headers)
    again = client.post(f"{BASE}/pairing-codes", json={"kind": "app"}, headers=headers)
    assert first.status_code == again.status_code == 201
    assert again.json()["code"] != first.json()["code"]
    assert "Idempotent-Replayed" not in again.headers
    db = sqlite3.connect(env / "hub" / "hub.sqlite")
    dump = "\n".join(db.iterdump())
    db.close()
    for answer in (first, again):
        assert answer.json()["code"] not in dump
        assert answer.json()["pair_url"] not in dump


class Things:
    """A helper creating route on a bare app, run through ``idempotent``."""

    def __init__(self, tmp_path: Path, answers=None, delay: float = 0.0) -> None:
        self.runs = 0
        self.answers = iter(answers) if answers is not None else None
        self.app = hub_app(tmp_path)

        @self.app.post(f"{BASE}/things")
        async def create_thing(request: Request) -> Response:
            body = await read_json(request)

            async def create():
                self.runs += 1
                run = self.runs
                await asyncio.sleep(delay)
                if self.answers is not None:
                    return next(self.answers)
                return 201, {"n": run}

            return await idempotent(request, request.headers.get("x-scope", "d_1"), create, body)

    def close(self) -> None:
        self.app.state.hub.close()


def test_a_repeated_idempotency_key_replays_the_first_answer(tmp_path):
    things = Things(tmp_path)
    with TestClient(things.app) as test_client:
        key = {"Idempotency-Key": "7b0c5f0e-1d2c-4a8b-9a51-3c1f"}
        first = test_client.post(f"{BASE}/things", json={"a": 1}, headers=key)
        again = test_client.post(f"{BASE}/things", json={"a": 1}, headers=key)
        assert first.status_code == again.status_code == 201
        assert again.json() == first.json() == {"n": 1}
        assert again.headers["Idempotent-Replayed"] == "true"
        other = test_client.post(f"{BASE}/things", json={"a": 1}, headers={"Idempotency-Key": "x"})
        assert other.json() == {"n": 2}
    things.close()


def test_idempotency_keys_belong_to_their_caller(tmp_path):
    things = Things(tmp_path)
    with TestClient(things.app) as test_client:
        key = {"Idempotency-Key": "same"}
        by_one = test_client.post(f"{BASE}/things", headers={**key, "X-Scope": "d_1"})
        by_two = test_client.post(f"{BASE}/things", headers={**key, "X-Scope": "d_2"})
        assert by_one.json() != by_two.json()
    things.close()


def test_a_malformed_idempotency_key_is_refused(tmp_path):
    things = Things(tmp_path)
    with TestClient(things.app) as test_client:
        for key in ("has spaces", "x" * 101):
            answer = test_client.post(f"{BASE}/things", headers={"Idempotency-Key": key})
            assert_error(answer, 400, "bad_request")
    assert things.runs == 0
    things.close()


def test_only_successful_creations_are_replayed(tmp_path):
    answers = [(409, {"detail": "busy", "code": "x"}), (201, {"n": 1}), (201, {"n": 2})]
    things = Things(tmp_path, answers)
    with TestClient(things.app) as test_client:
        key = {"Idempotency-Key": "k"}
        assert test_client.post(f"{BASE}/things", headers=key).status_code == 409
        assert test_client.post(f"{BASE}/things", headers=key).json() == {"n": 1}
        assert test_client.post(f"{BASE}/things", headers=key).json() == {"n": 1}
        assert test_client.post(f"{BASE}/things").json() == {"n": 2}
    things.close()


def test_an_idempotency_key_reused_on_another_route_is_refused(tmp_path):
    things = Things(tmp_path)
    things.app.state.hub.remember("d_1", "k1", "POST", f"{BASE}/reminders", 201, {})
    with TestClient(things.app) as test_client:
        answer = test_client.post(f"{BASE}/things", headers={"Idempotency-Key": "k1"})
        assert_error(answer, 422, "invalid", "Idempotency-Key")
    assert things.runs == 0
    things.close()


def test_an_idempotency_key_reused_with_another_body_is_refused(tmp_path):
    things = Things(tmp_path)
    with TestClient(things.app) as test_client:
        key = {"Idempotency-Key": "k"}
        assert test_client.post(f"{BASE}/things", json={"a": 1}, headers=key).status_code == 201
        same = test_client.post(f"{BASE}/things", json={"a": 1}, headers=key)
        assert same.headers["Idempotent-Replayed"] == "true"
        answer = test_client.post(f"{BASE}/things", json={"a": 2}, headers=key)
        assert_error(answer, 422, "invalid", "Idempotency-Key")
    assert things.runs == 1
    things.close()


async def test_concurrent_repeats_of_a_key_run_once(tmp_path):
    things = Things(tmp_path, delay=0.05)
    transport = httpx.ASGITransport(app=things.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://hub") as http:
        key = {"Idempotency-Key": "slow"}
        answers = await asyncio.gather(
            *(http.post(f"{BASE}/things", json={"a": 1}, headers=key) for _ in range(3)),
            http.post(f"{BASE}/things", json={"a": 1}, headers={"Idempotency-Key": "other"}),
        )
    assert things.runs == 2
    assert [a.json() for a in answers[:3]] == [answers[0].json()] * 3
    assert sum(a.headers.get("Idempotent-Replayed") == "true" for a in answers[:3]) == 2
    assert answers[3].json() != answers[0].json()
    things.close()


def test_the_pair_link_uses_the_request_host_without_a_public_url(client):
    client.app.state.settings.public_url = None
    try:
        body = mint(client)
    finally:
        client.app.state.settings.public_url = "https://agent.example.com"
    assert body["pair_url"].startswith("hub://pair?host=testserver&code=")


def test_a_home_server_in_plain_http_says_so_in_its_pair_link(client):
    """The app takes "scheme=http" for an address of a home network only (docs/install.md)."""
    client.app.state.settings.public_url = "http://192.168.1.20"
    try:
        body = mint(client)
    finally:
        client.app.state.settings.public_url = "https://agent.example.com"
    assert body["pair_url"] == f"hub://pair?host=192.168.1.20&code={body['code']}&scheme=http"
    assert "scheme" not in mint(client)["pair_url"]


# --- Pairing -------------------------------------------------------------------------------


def test_pairing_answers_the_device_and_its_token(client):
    code = mint(client)["code"]
    answer = client.post(
        f"{BASE}/devices/pair",
        json={"code": code, "name": "Sam's iPhone", "platform": "ios", "app_version": "1.0 (12)"},
    )
    assert answer.status_code == 201
    body = answer.json()
    assert body["token"].startswith("hub_") and len(body["token"]) == 47
    device = body["device"]
    assert device["id"].startswith("d_")
    assert {k: device[k] for k in ("name", "kind", "platform", "machine", "app_version")} == {
        "name": "Sam's iPhone",
        "kind": "app",
        "platform": "ios",
        "machine": None,
        "app_version": "1.0 (12)",
    }
    assert device["is_me"] is True
    assert device["revoked_at"] is None
    assert device["push"] == {"registered": False, "environment": None}


def test_a_code_pairs_one_device_only(client):
    code = mint(client)["code"]
    body = {"code": code, "name": "A", "platform": "ios"}
    assert client.post(f"{BASE}/devices/pair", json=body).status_code == 201
    assert_error(client.post(f"{BASE}/devices/pair", json=body), 404, "not_found")


def test_an_expired_or_wrong_code_answers_404(client):
    code = mint(client)["code"]
    store = client.app.state.hub
    store.now = lambda: datetime.now(UTC) + timedelta(minutes=11)
    expired = client.post(f"{BASE}/devices/pair", json={"code": code, "platform": "ios"})
    assert_error(expired, 404, "not_found")
    wrong = client.post(f"{BASE}/devices/pair", json={"code": "ZZZZZZZZZZ", "platform": "ios"})
    assert_error(wrong, 404, "not_found")


def test_an_uploader_code_pairs_an_uploader_with_its_machine(client):
    code = mint(client, "uploader", name="mac")["code"]
    answer = client.post(
        f"{BASE}/devices/pair", json={"code": code, "platform": "macos", "machine": "Mac"}
    )
    device = answer.json()["device"]
    assert (device["kind"], device["name"], device["machine"]) == ("uploader", "mac", "mac")


def test_a_device_without_a_name_gets_its_platforms(client):
    code = mint(client)["code"]
    answer = client.post(f"{BASE}/devices/pair", json={"code": code, "platform": "macos"})
    assert answer.json()["device"]["name"] == "Mac"


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"platform": "ios"}, "code"),
        ({"code": 12, "platform": "ios"}, "code"),
        ({"code": "ABCDEFGHJK"}, "platform"),
        ({"code": "ABCDEFGHJK", "platform": "android"}, "platform"),
        ({"code": "ABCDEFGHJK", "platform": "ios", "name": "x" * 61}, "name"),
        ({"code": "ABCDEFGHJK", "platform": "ios", "machine": "my mac!"}, "machine"),
        ({"code": "ABCDEFGHJK", "platform": "ios", "app_version": "1" * 41}, "app_version"),
    ],
)
def test_pairing_checks_its_fields(client, body, field):
    assert_error(client.post(f"{BASE}/devices/pair", json=body), 422, "invalid", field)


def test_pairing_is_limited_to_five_attempts_a_minute_per_address(client):
    now = [0.0]
    client.app.state.hub_pairing_limiter = RateLimiter(5, 60.0, clock=lambda: now[0])
    body = {"code": "ZZZZZZZZZZ", "platform": "ios"}
    for _ in range(5):
        assert client.post(f"{BASE}/devices/pair", json=body).status_code == 404
    now[0] = 20.0
    answer = client.post(f"{BASE}/devices/pair", json=body)
    assert_error(answer, 429, "rate_limited")
    assert answer.headers["Retry-After"] == "40"
    now[0] = 60.0
    assert client.post(f"{BASE}/devices/pair", json=body).status_code == 404


def _flood_warnings(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if "from every caller" in r.getMessage()]


def test_a_flood_of_wrong_codes_is_logged_and_still_answers_404(env, caplog):
    caplog.set_level(logging.WARNING, logger="lineup_agent.hub")
    proxied = ProxyHeadersMiddleware(main.app, trusted_hosts="testclient")
    with TestClient(proxied) as test_client:
        body = {"code": "ZZZZZZZZZZ", "platform": "ios"}

        def attempt(n: int) -> int:
            headers = {"X-Forwarded-For": f"2001:db8:{n:x}::1"}
            return test_client.post(f"{BASE}/devices/pair", json=body, headers=headers).status_code

        assert [attempt(n) for n in range(PAIR_FLOOD_FAILURES)] == [404] * PAIR_FLOOD_FAILURES
        assert not _flood_warnings(caplog)
        assert attempt(PAIR_FLOOD_FAILURES) == 404
    assert len(_flood_warnings(caplog)) == 1


def test_the_flood_is_logged_once_a_minute_however_long_it_lasts(env, caplog):
    caplog.set_level(logging.WARNING, logger="lineup_agent.hub")
    proxied = ProxyHeadersMiddleware(main.app, trusted_hosts="testclient")
    with TestClient(proxied) as test_client:
        now = [0.0]
        state = main.app.state
        state.hub_pairing_flood = RateLimiter(PAIR_FLOOD_FAILURES, 60.0, clock=lambda: now[0])
        state.hub_pairing_limiter = RateLimiter(PAIR_ATTEMPTS, 60.0, clock=lambda: now[0])
        body = {"code": "ZZZZZZZZZZ", "platform": "ios"}

        def attempt(address: str) -> int:
            headers = {"X-Forwarded-For": address}
            return test_client.post(f"{BASE}/devices/pair", json=body, headers=headers).status_code

        flood = [attempt(f"203.0.113.{n}") for n in range(PAIR_FLOOD_FAILURES + 30)]
        assert flood == [404] * (PAIR_FLOOD_FAILURES + 30)
        assert len(_flood_warnings(caplog)) == 1
        now[0] = 60.0
        again = [attempt(f"198.51.100.{n}") for n in range(PAIR_FLOOD_FAILURES + 1)]
        assert again == [404] * (PAIR_FLOOD_FAILURES + 1)
    assert len(_flood_warnings(caplog)) == 2


def test_malformed_pairing_requests_spend_no_budget(env, caplog):
    caplog.set_level(logging.WARNING, logger="lineup_agent.hub")
    proxied = ProxyHeadersMiddleware(main.app, trusted_hosts="testclient")
    with TestClient(proxied) as test_client:

        def attempt(address: str, body: dict) -> httpx.Response:
            headers = {"X-Forwarded-For": address}
            return test_client.post(f"{BASE}/devices/pair", json=body, headers=headers)

        flood = [attempt(f"203.0.113.{n % 4}", {}).status_code for n in range(40)]
        assert flood == [422] * 40
        code = test_client.post(
            f"{BASE}/pairing-codes", json={"kind": "app"}, headers=bearer(AGENT_TOKEN)
        ).json()["code"]
        assert attempt("203.0.113.0", {"code": code, "platform": "ios"}).status_code == 201
    assert not [r for r in caplog.records if "rate limited" in r.getMessage()]


def test_every_spent_pairing_attempt_names_its_caller(env, caplog):
    caplog.set_level(logging.INFO, logger="lineup_agent.hub")
    proxied = ProxyHeadersMiddleware(main.app, trusted_hosts="testclient")
    with TestClient(proxied) as test_client:
        body = {"code": "ZZZZZZZZZZ", "platform": "ios"}
        for n in range(PAIR_FLOOD_FAILURES):
            headers = {"X-Forwarded-For": f"203.0.113.{n % 4}"}
            test_client.post(f"{BASE}/devices/pair", json=body, headers=headers)
    refused = [r.getMessage() for r in caplog.records if "pairing refused from" in r.getMessage()]
    assert len(refused) == PAIR_FLOOD_FAILURES
    assert {line.rsplit("from ", 1)[1].split(":")[0] for line in refused} == {
        f"203.0.113.{n}" for n in range(4)
    }


def test_an_address_over_its_own_budget_does_not_count_in_the_flood(env, caplog):
    caplog.set_level(logging.WARNING, logger="lineup_agent.hub")
    proxied = ProxyHeadersMiddleware(main.app, trusted_hosts="testclient")
    with TestClient(proxied) as test_client:
        body = {"code": "ZZZZZZZZZZ", "platform": "ios"}

        def attempt(address: str) -> int:
            headers = {"X-Forwarded-For": address}
            return test_client.post(f"{BASE}/devices/pair", json=body, headers=headers).status_code

        assert [attempt("203.0.113.7") for _ in range(40)] == [404] * 5 + [429] * 35
        others = [attempt(f"198.51.100.{n}") for n in range(PAIR_FLOOD_FAILURES - PAIR_ATTEMPTS)]
        assert others == [404] * 15
        assert not _flood_warnings(caplog)
        assert attempt("198.51.100.200") == 404
    assert len(_flood_warnings(caplog)) == 1


def _pair_from(test_client: TestClient, address: str, code: str) -> httpx.Response:
    return test_client.post(
        f"{BASE}/devices/pair",
        json={"code": code, "platform": "ios"},
        headers={"X-Forwarded-For": address},
    )


def _agent_code(test_client: TestClient) -> str:
    return test_client.post(
        f"{BASE}/pairing-codes", json={"kind": "app"}, headers=bearer(AGENT_TOKEN)
    ).json()["code"]


def test_a_valid_code_pairs_during_a_flood_of_wrong_codes(env):
    proxied = ProxyHeadersMiddleware(main.app, trusted_hosts="testclient")
    with TestClient(proxied) as test_client:
        code = _agent_code(test_client)
        flood = [
            _pair_from(test_client, f"203.0.113.{n}", "ZZZZZZZZZZ").status_code
            for n in range(PAIR_FLOOD_FAILURES + 10)
        ]
        assert flood == [404] * (PAIR_FLOOD_FAILURES + 10)
        assert _pair_from(test_client, "198.51.100.5", code).status_code == 201


def test_a_successful_pairing_does_not_count_in_the_flood(env, caplog):
    caplog.set_level(logging.WARNING, logger="lineup_agent.hub")
    proxied = ProxyHeadersMiddleware(main.app, trusted_hosts="testclient")
    with TestClient(proxied) as test_client:
        for n in range(PAIR_FLOOD_FAILURES + 5):
            code = _agent_code(test_client)
            assert _pair_from(test_client, f"198.51.100.{n}", code).status_code == 201
        assert _pair_from(test_client, "203.0.113.1", "ZZZZZZZZZZ").status_code == 404
    assert not _flood_warnings(caplog)


def test_a_flood_of_wrong_codes_locks_the_live_codes_at_the_threshold(env, monkeypatch):
    monkeypatch.setattr(hub_store, "CODE_FAILED_ATTEMPTS", 3)
    proxied = ProxyHeadersMiddleware(main.app, trusted_hosts="testclient")
    with TestClient(proxied) as test_client:
        code = _agent_code(test_client)
        tried = [
            _pair_from(test_client, f"203.0.113.{n}", "ZZZZZZZZZZ").status_code for n in range(3)
        ]
        assert tried == [404] * 3
        assert_error(_pair_from(test_client, "198.51.100.4", code), 404, "not_found")
        assert _pair_from(test_client, "198.51.100.4", _agent_code(test_client)).status_code == 201


def test_uvicorn_takes_the_trusted_proxy_from_forwarded_allow_ips(monkeypatch):
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", "10.231.41.1")
    config = uvicorn.Config("lineup_agent.main:app", proxy_headers=True)
    assert config.forwarded_allow_ips == "10.231.41.1"


def test_the_rate_limiter_counts_each_address_apart():
    limiter = RateLimiter(2, 60.0, clock=lambda: 0.0)
    assert limiter.wait("a") == limiter.wait("a") == 0
    assert limiter.wait("a") == 60
    assert limiter.wait("b") == 0


def test_behind_the_proxy_each_caller_has_its_own_pairing_budget(env):
    # Traefik's connections come from a trusted address; uvicorn's middleware then takes
    # the caller from X-Forwarded-For, as with FORWARDED_ALLOW_IPS in production.
    proxied = ProxyHeadersMiddleware(main.app, trusted_hosts="testclient")
    with TestClient(proxied) as test_client:
        body = {"code": "ZZZZZZZZZZ", "platform": "ios"}

        def attempt(address: str) -> httpx.Response:
            headers = {"X-Forwarded-For": address}
            return test_client.post(f"{BASE}/devices/pair", json=body, headers=headers)

        for _ in range(5):
            assert attempt("203.0.113.7").status_code == 404
        assert_error(attempt("203.0.113.7"), 429, "rate_limited")
        code = test_client.post(
            f"{BASE}/pairing-codes", json={"kind": "app"}, headers=bearer(AGENT_TOKEN)
        ).json()["code"]
        answer = test_client.post(
            f"{BASE}/devices/pair",
            json={"code": code, "platform": "ios"},
            headers={"X-Forwarded-For": "198.51.100.4"},
        )
        assert answer.status_code == 201


def test_an_untrusted_peer_cannot_pick_its_address_with_x_forwarded_for(env):
    proxied = ProxyHeadersMiddleware(main.app, trusted_hosts="10.231.41.1")
    with TestClient(proxied) as test_client:
        body = {"code": "ZZZZZZZZZZ", "platform": "ios"}
        answers = [
            test_client.post(
                f"{BASE}/devices/pair", json=body, headers={"X-Forwarded-For": f"203.0.113.{n}"}
            )
            for n in range(6)
        ]
    assert [a.status_code for a in answers[:5]] == [404] * 5
    assert_error(answers[5], 429, "rate_limited")


def test_an_ignored_x_forwarded_for_from_a_private_peer_is_logged_once(env, caplog):
    caplog.set_level(logging.WARNING, logger="lineup_agent.hub")
    with TestClient(main.app, client=("172.18.0.1", 50000)) as test_client:
        body = {"code": "ZZZZZZZZZZ", "platform": "ios"}
        for _ in range(2):
            headers = {"X-Forwarded-For": "203.0.113.7"}
            test_client.post(f"{BASE}/devices/pair", json=body, headers=headers)
    warnings = [r.getMessage() for r in caplog.records if "not trusted" in r.getMessage()]
    assert len(warnings) == 1
    assert "172.18.0.1" in warnings[0] and "FORWARDED_ALLOW_IPS" in warnings[0]


def test_a_trusted_or_direct_caller_logs_no_forwarding_warning(env, caplog):
    caplog.set_level(logging.WARNING, logger="lineup_agent.hub")
    proxied = ProxyHeadersMiddleware(main.app, trusted_hosts="172.18.0.1")
    with TestClient(proxied, client=("172.18.0.1", 50000)) as test_client:
        body = {"code": "ZZZZZZZZZZ", "platform": "ios"}
        test_client.post(f"{BASE}/devices/pair", json=body, headers={"X-Forwarded-For": "10.0.0.9"})
    with TestClient(main.app, client=("172.18.0.1", 50000)) as test_client:
        test_client.post(f"{BASE}/devices/pair", json=body)
    assert not [r for r in caplog.records if "not trusted" in r.getMessage()]


def test_an_ipv6_caller_is_counted_by_its_64(env):
    proxied = ProxyHeadersMiddleware(main.app, trusted_hosts="testclient")
    with TestClient(proxied) as test_client:
        body = {"code": "ZZZZZZZZZZ", "platform": "ios"}

        def attempt(address: str) -> httpx.Response:
            headers = {"X-Forwarded-For": address}
            return test_client.post(f"{BASE}/devices/pair", json=body, headers=headers)

        for n in range(1, 6):
            assert attempt(f"2001:db8:0:7::{n}").status_code == 404
        assert_error(attempt("2001:db8:0:7:ffff::1"), 429, "rate_limited")
        assert attempt("2001:db8:0:8::1").status_code == 404


def test_the_pairing_budget_key():
    assert _budget_key("203.0.113.7") == "203.0.113.7"
    assert _budget_key("2001:db8:0:7:1:2:3:4") == "2001:db8:0:7::/64"
    assert _budget_key("::ffff:203.0.113.7") == "203.0.113.7"
    assert _budget_key("testclient") == "testclient"


def test_revoking_a_device_cancels_the_codes_it_minted(client):
    _, phone_token = pair(client)
    thief, thief_token = pair(client, name="Volé")
    code = mint(client, token=thief_token)["code"]
    answer = client.delete(f"{BASE}/devices/{thief['id']}", headers=bearer(phone_token))
    assert answer.status_code == 204
    again = client.post(f"{BASE}/devices/pair", json={"code": code, "platform": "ios"})
    assert_error(again, 404, "not_found")


def test_revoking_with_cascade_revokes_the_devices_it_paired(client):
    _, phone_token = pair(client)
    thief, thief_token = pair(client, name="Volé")
    code = mint(client, token=thief_token)["code"]
    paired_answer = client.post(f"{BASE}/devices/pair", json={"code": code, "platform": "ios"})
    second, second_token = paired_answer.json()["device"], paired_answer.json()["token"]
    assert second["paired_by"] == thief["id"]
    answer = client.delete(
        f"{BASE}/devices/{thief['id']}?cascade=true", headers=bearer(phone_token)
    )
    assert answer.status_code == 204
    assert client.get(f"{BASE}/devices/me", headers=bearer(second_token)).status_code == 401
    assert client.get(f"{BASE}/devices/me", headers=bearer(phone_token)).status_code == 200


def test_pairing_events_are_logged_without_secrets(client, caplog):
    caplog.set_level(logging.INFO, logger="lineup_agent.hub")
    phone, phone_token = pair(client)
    minted = mint(client, token=phone_token)
    wrong = client.post(f"{BASE}/devices/pair", json={"code": "ZZZZZZZZZZ", "platform": "ios"})
    assert wrong.status_code == 404
    client.delete(f"{BASE}/devices/{phone['id']}", headers=bearer(phone_token))
    now = [0.0]
    client.app.state.hub_pairing_limiter = limiter = RateLimiter(1, 60.0, clock=lambda: now[0])
    limiter.wait("testclient")
    for _ in range(10):
        limited = client.post(f"{BASE}/devices/pair", json={"code": "x", "platform": "ios"})
        assert limited.status_code == 429
    lines = [r.getMessage() for r in caplog.records if r.name == "lineup_agent.hub"]
    assert len([line for line in lines if "rate limited for testclient" in line]) == 1
    now[0] = 30.0
    client.post(f"{BASE}/devices/pair", json={"code": "x", "platform": "ios"})
    now[0] = 61.0
    limiter.wait("testclient")
    client.post(f"{BASE}/devices/pair", json={"code": "x", "platform": "ios"})
    lines = [r.getMessage() for r in caplog.records if r.name == "lineup_agent.hub"]
    assert len([line for line in lines if "rate limited for testclient" in line]) == 2
    text = "\n".join(lines)
    assert any("minted by agent from testclient" in line for line in lines)
    assert any(f"minted by {phone['id']}" in line for line in lines)
    assert any(f"{phone['id']} (app, ios) paired from testclient" in line for line in lines)
    assert any("refused from testclient" in line for line in lines)
    assert any(f"{phone['id']} revoked by {phone['id']}" in line for line in lines)
    assert any("rate limited for testclient" in line for line in lines)
    assert phone_token not in text and minted["code"] not in text


# --- Bodies --------------------------------------------------------------------------------


def test_a_malformed_body_is_a_bad_request(client):
    for content in (b"{nope", b"[1, 2]", b'"text"'):
        answer = client.post(
            f"{BASE}/devices/pair",
            content=content,
            headers={"Content-Type": "application/json"},
        )
        assert_error(answer, 400, "bad_request")


def test_deeply_nested_json_is_a_bad_request(client):
    answer = client.post(
        f"{BASE}/devices/pair",
        content=b"[" * 16_000,
        headers={"Content-Type": "application/json"},
    )
    assert_error(answer, 400, "bad_request")


@pytest.mark.parametrize(
    "content",
    [b'{"a": NaN}', b'{"a": Infinity}', b'{"a": [-Infinity]}', b'{"a": 1e400}'],
)
def test_a_body_with_a_number_json_cannot_hold_is_a_bad_request(tmp_path, content):
    things = Things(tmp_path)
    with TestClient(things.app) as test_client:
        answer = test_client.post(
            f"{BASE}/things",
            content=content,
            headers={"Content-Type": "application/json", "Idempotency-Key": "k"},
        )
        assert_error(answer, 400, "bad_request")
    assert things.runs == 0
    things.close()


def test_a_body_with_a_lone_surrogate_is_a_bad_request(tmp_path, client):
    things = Things(tmp_path)
    plain = {"Content-Type": "application/json"}
    with TestClient(things.app) as test_client:
        for content in (b'{"a": "x\\ud800y"}', b'{"x\\udfff": 1}', b'{"a": ["\\udbff"]}'):
            answer = test_client.post(
                f"{BASE}/things", content=content, headers={**plain, "Idempotency-Key": "k"}
            )
            assert_error(answer, 400, "bad_request")
        paired_ok = test_client.post(
            f"{BASE}/things", content=b'{"a": "\\ud83d\\ude00"}', headers=plain
        )
        assert paired_ok.status_code == 201
    assert things.runs == 1
    things.close()
    _, token = pair(client)
    answer = client.patch(
        f"{BASE}/devices/me", content=b'{"name": "x\\ud800y"}', headers={**bearer(token), **plain}
    )
    assert_error(answer, 400, "bad_request")


def test_the_request_hash_survives_any_string():
    assert _request_hash({"a": "x\ud800y"}) != _request_hash({"a": "xy"})
    assert _request_hash({"b": 1, "a": "é"}) == _request_hash({"a": "é", "b": 1})


def test_an_answer_never_holds_nan_or_a_lone_surrogate(tmp_path):
    app = hub_app(tmp_path)

    @app.get(f"{BASE}/nan")
    async def nan(request: Request) -> Response:
        return respond(request, {"a": float("nan")})

    @app.get(f"{BASE}/surrogate")
    async def surrogate(request: Request) -> Response:
        return respond(request, {"a": "x\ud800y"})

    with TestClient(app, raise_server_exceptions=False) as test_client:
        answer = test_client.get(f"{BASE}/nan")
        assert_error(answer, 500, "internal")
        assert b"NaN" not in answer.content
        answer = test_client.get(f"{BASE}/surrogate")
        assert answer.status_code == 200
        assert answer.json() == {"a": "x?y"}
    app.state.hub.close()


def test_a_recursion_error_while_parsing_is_a_bad_request(client, monkeypatch):
    # Python 3.12 and 3.13 raise RecursionError on deep nesting, later ones ValueError.
    parse = json.loads

    def too_deep(data, *args, **kwargs):
        if data == b"[[[[":
            raise RecursionError("maximum recursion depth exceeded")
        return parse(data, *args, **kwargs)

    monkeypatch.setattr(json, "loads", too_deep)
    answer = client.post(
        f"{BASE}/devices/pair", content=b"[[[[", headers={"Content-Type": "application/json"}
    )
    assert_error(answer, 400, "bad_request")


def test_a_route_may_allow_more_inflated_than_raw_bytes(tmp_path):
    app = hub_app(tmp_path)

    @app.post(f"{BASE}/ingest")
    async def ingest(request: Request) -> Response:
        body = await read_json(request, limit=4000, raw_limit=1000)
        return respond(request, {"size": len(body["pad"])})

    gz = {"Content-Type": "application/json", "Content-Encoding": "gzip"}
    plain = {"Content-Type": "application/json"}
    with TestClient(app) as test_client:
        packed = gzip.compress(json.dumps({"pad": " " * 3000}).encode())
        assert len(packed) < 1000
        answer = test_client.post(f"{BASE}/ingest", content=packed, headers=gz)
        assert answer.json() == {"size": 3000}
        big = gzip.compress(json.dumps({"pad": " " * 5000}).encode())
        too_big = test_client.post(f"{BASE}/ingest", content=big, headers=gz)
        assert_error(too_big, 413, "too_large")
        raw = json.dumps({"pad": "x" * 1500}).encode()
        assert_error(
            test_client.post(f"{BASE}/ingest", content=raw, headers=plain), 413, "too_large"
        )
    app.state.hub.close()


def test_a_body_over_32_kib_is_too_large(client):
    body = {"code": "ABCDEFGHJK", "platform": "ios", "name": "x" * 40_000}
    assert_error(client.post(f"{BASE}/devices/pair", json=body), 413, "too_large")


def test_a_gzipped_body_is_read(client):
    code = mint(client)["code"]
    raw = gzip.compress(json.dumps({"code": code, "platform": "ios", "name": "Gz"}).encode())
    answer = client.post(
        f"{BASE}/devices/pair",
        content=raw,
        headers={"Content-Type": "application/json", "Content-Encoding": "gzip"},
    )
    assert answer.status_code == 201
    assert answer.json()["device"]["name"] == "Gz"


def test_a_gzipped_body_is_limited_once_inflated(client):
    inflated = json.dumps({"code": "x", "platform": "ios", "pad": " " * 100_000}).encode()
    raw = gzip.compress(inflated)
    assert len(raw) < 32 * 1024
    answer = client.post(
        f"{BASE}/devices/pair",
        content=raw,
        headers={"Content-Type": "application/json", "Content-Encoding": "gzip"},
    )
    assert_error(answer, 413, "too_large")


def test_a_corrupt_or_unknown_encoding_is_a_bad_request(client):
    for raw, encoding in (
        (b"not gzip", "gzip"),
        (gzip.compress(b"{}")[:-6], "gzip"),
        (b"{}", "br"),
    ):
        answer = client.post(
            f"{BASE}/devices/pair",
            content=raw,
            headers={"Content-Type": "application/json", "Content-Encoding": encoding},
        )
        assert_error(answer, 400, "bad_request")


# --- Devices -------------------------------------------------------------------------------


def test_devices_lists_every_device_and_marks_the_caller(client):
    phone, phone_token = pair(client)
    mac, _ = pair(client, name="Mac", platform="macos")
    answer = client.get(f"{BASE}/devices", headers=bearer(phone_token))
    assert answer.status_code == 200
    devices = {d["id"]: d for d in answer.json()["devices"]}
    assert devices.keys() == {phone["id"], mac["id"]}
    assert devices[phone["id"]]["is_me"] is True
    assert devices[mac["id"]]["is_me"] is False


def test_a_get_carries_an_etag_and_answers_304_when_unchanged(client):
    _, token = pair(client)
    first = client.get(f"{BASE}/devices/me", headers=bearer(token))
    etag = first.headers["ETag"]
    assert etag.startswith('W/"')
    again = client.get(f"{BASE}/devices/me", headers={**bearer(token), "If-None-Match": etag})
    assert again.status_code == 304
    assert again.content == b""
    assert again.headers["ETag"] == etag
    stale = client.get(f"{BASE}/devices/me", headers={**bearer(token), "If-None-Match": 'W/"x"'})
    assert stale.status_code == 200


def test_the_agent_token_is_not_a_device_token(client):
    assert_error(client.get(f"{BASE}/devices", headers=bearer(AGENT_TOKEN)), 401, "unauthorized")
    assert_error(client.get(f"{BASE}/devices"), 401, "unauthorized")
    fake = "hub_" + "A" * 43
    assert_error(client.get(f"{BASE}/devices", headers=bearer(fake)), 401, "unauthorized")


def test_an_uploader_only_reads_itself(client):
    device, uploader = pair(client, kind="uploader", name="mac", platform="macos")
    me = client.get(f"{BASE}/devices/me", headers=bearer(uploader))
    assert me.status_code == 200
    assert me.json()["device"]["id"] == device["id"]
    assert_error(client.get(f"{BASE}/devices", headers=bearer(uploader)), 403, "forbidden")
    patch = client.patch(f"{BASE}/devices/me", json={"name": "x"}, headers=bearer(uploader))
    assert_error(patch, 403, "forbidden")
    delete = client.delete(f"{BASE}/devices/{device['id']}", headers=bearer(uploader))
    assert_error(delete, 403, "forbidden")


def test_a_device_renames_itself_and_sets_its_machine(client):
    _, token = pair(client, name="Mac", platform="macos")
    answer = client.patch(
        f"{BASE}/devices/me",
        json={"name": "  MacBook   of Sam ", "machine": "mac", "app_version": "1.1 (20)"},
        headers=bearer(token),
    )
    assert answer.status_code == 200
    device = answer.json()["device"]
    assert (device["name"], device["machine"], device["app_version"]) == (
        "MacBook of Sam",
        "mac",
        "1.1 (20)",
    )
    cleared = client.patch(f"{BASE}/devices/me", json={"machine": None}, headers=bearer(token))
    assert cleared.json()["device"]["machine"] is None
    assert cleared.json()["device"]["name"] == "MacBook of Sam"


def test_a_name_loses_its_control_and_bidi_characters(client):
    _, token = pair(client)
    england = "\U0001f3f4\U000e0067\U000e0062\U000e0065\U000e006e\U000e0067\U000e007f"
    zwj = "\N{ZERO WIDTH JOINER}"
    family = f"Famille \U0001f468{zwj}\U0001f469{zwj}\U0001f467 {england}"
    rlo = "\N{RIGHT-TO-LEFT OVERRIDE}"
    zwsp, lri, shy, bom, rlm = (
        "\N{ZERO WIDTH SPACE}",
        "\N{LEFT-TO-RIGHT ISOLATE}",
        "\N{SOFT HYPHEN}",
        "\N{ZERO WIDTH NO-BREAK SPACE}",
        "\N{RIGHT-TO-LEFT MARK}",
    )
    cancel = "\U000e007f"
    for sent, kept in (
        (f"a\x00b{rlo}c\x07", "abc"),
        (f"Mac{zwsp}{lri} {shy}{bom}pro{rlm}", "Mac pro"),
        ("tab\there\nnew\N{LINE SEPARATOR}line", "tab here new line"),
        (family, family),
        ("A" + tags("hidden"), "A"),
        ("A" + tags("hidden") + cancel + " B", "A B"),
        ("\U0001f3f4" + tags("gbeng") + " drapeau", "\U0001f3f4 drapeau"),
        (f"{england}{tags('x')}{england}", england * 2),
    ):
        answer = client.patch(f"{BASE}/devices/me", json={"name": sent}, headers=bearer(token))
        assert answer.status_code == 200, answer.text
        assert answer.json()["device"]["name"] == kept
    only_controls = client.patch(
        f"{BASE}/devices/me", json={"name": f"\x00{rlo}"}, headers=bearer(token)
    )
    assert_error(only_controls, 422, "invalid", "name")


def test_an_empty_patch_changes_nothing(client):
    device, token = pair(client)
    answer = client.patch(f"{BASE}/devices/me", json={}, headers=bearer(token))
    assert answer.json()["device"]["name"] == device["name"]


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"name": ""}, "name"),
        ({"name": None}, "name"),
        ({"name": "x" * 61}, "name"),
        ({"machine": "../etc"}, "machine"),
        ({"app_version": ["1"]}, "app_version"),
    ],
)
def test_a_patch_checks_its_fields(client, body, field):
    _, token = pair(client)
    answer = client.patch(f"{BASE}/devices/me", json=body, headers=bearer(token))
    assert_error(answer, 422, "invalid", field)


def test_deleting_a_device_revokes_its_token_at_once(client):
    _, phone_token = pair(client)
    mac, mac_token = pair(client, name="Mac", platform="macos")
    answer = client.delete(f"{BASE}/devices/{mac['id']}", headers=bearer(phone_token))
    assert answer.status_code == 204
    assert answer.headers["Cache-Control"] == "no-store"
    assert_error(client.get(f"{BASE}/devices/me", headers=bearer(mac_token)), 401, "unauthorized")
    listed = client.get(f"{BASE}/devices", headers=bearer(phone_token)).json()["devices"]
    assert listed[-1]["id"] == mac["id"]
    assert listed[-1]["revoked_at"] is not None


def test_deleting_oneself_unpairs(client):
    me, token = pair(client)
    assert client.delete(f"{BASE}/devices/{me['id']}", headers=bearer(token)).status_code == 204
    assert_error(client.get(f"{BASE}/devices/me", headers=bearer(token)), 401, "unauthorized")


def test_deleting_an_unknown_device_answers_404(client):
    _, token = pair(client)
    for device_id in ("d_00000000", "not-an-id"):
        answer = client.delete(f"{BASE}/devices/{device_id}", headers=bearer(token))
        assert_error(answer, 404, "not_found")


def test_a_device_id_with_a_trailing_newline_never_reaches_the_store(client, monkeypatch):
    _, token = pair(client)
    calls = []
    monkeypatch.setattr(client.app.state.hub, "revoke", lambda device_id: calls.append(device_id))
    answer = client.delete(f"{BASE}/devices/d_00000000%0A", headers=bearer(token))
    assert_error(answer, 404, "not_found")
    assert calls == []


def test_a_request_updates_last_seen_at_most_once_a_minute(client):
    _, token = pair(client)
    store = client.app.state.hub
    paired_at = datetime.now(UTC).replace(microsecond=0)
    store.now = lambda: paired_at
    first = client.get(f"{BASE}/devices/me", headers=bearer(token)).json()["device"]["last_seen_at"]
    within = paired_at + timedelta(seconds=59)
    store.now = lambda: within
    seen = client.get(f"{BASE}/devices/me", headers=bearer(token)).json()["device"]
    assert seen["last_seen_at"] == first
    later = datetime.now(UTC) + timedelta(minutes=2)
    store.now = lambda: later
    seen = client.get(f"{BASE}/devices/me", headers=bearer(token)).json()["device"]
    assert seen["last_seen_at"] == later.strftime("%Y-%m-%dT%H:%M:%SZ")


# --- The error envelope --------------------------------------------------------------------


def test_an_unknown_hub_route_answers_the_envelope(client):
    assert_error(client.get(f"{BASE}/nothing-here"), 404, "not_found")


def test_a_wrong_method_answers_the_envelope(client):
    assert_error(client.put(f"{BASE}/devices/pair"), 405, "bad_request")


def test_an_unexpected_error_answers_the_envelope_inside_the_hub_only(tmp_path, caplog):
    app = hub_app(tmp_path)

    @app.get(f"{BASE}/broken")
    async def broken() -> Response:
        raise RuntimeError("token=hub_secret")

    @app.get("/elsewhere")
    async def elsewhere() -> Response:
        raise RuntimeError("boom")

    with TestClient(app, raise_server_exceptions=False) as test_client:
        answer = test_client.get(f"{BASE}/broken")
        body = assert_error(answer, 500, "internal")
        assert "hub_secret" not in body["detail"]
        assert answer.headers["X-Content-Type-Options"] == "nosniff"
        outside = test_client.get("/elsewhere")
        assert outside.status_code == 500
        assert outside.text == "Internal Server Error"
    assert any(f"GET {BASE}/broken failed" in r.getMessage() for r in caplog.records)
    app.state.hub.close()


def test_routes_outside_the_hub_keep_their_errors(client):
    answer = client.get("/nothing-here")
    assert answer.status_code == 404
    assert answer.json() == {"detail": "Not Found"}
    assert client.get("/health/ha").json() == {"detail": "Invalid or missing token"}


def test_hub_routes_stay_out_of_the_openapi_schema(env, monkeypatch):
    monkeypatch.setenv("API_DOCS", "true")
    get_settings.cache_clear()
    with TestClient(main.app) as client:
        paths = client.get("/openapi.json").json()["paths"]
    assert not [path for path in paths if path.startswith(BASE)]


# --- Off, and about --------------------------------------------------------------------------


def test_every_hub_route_answers_404_while_the_hub_is_off(env, monkeypatch):
    monkeypatch.setenv("HUB_ENABLED", "false")
    get_settings.cache_clear()
    with TestClient(main.app) as client:
        for method, path in (
            ("GET", "/about"),
            ("POST", "/pairing-codes"),
            ("POST", "/devices/pair"),
            ("GET", "/devices"),
            ("GET", "/settings"),
            ("PUT", "/devices/me/push"),
        ):
            answer = client.request(method, f"{BASE}{path}", headers=bearer(AGENT_TOKEN))
            assert_error(answer, 404, "not_found")
        # No pairing tool without the hub.
        assert "send_hub_pairing_link" not in client.app.state.agent.tools.names()


def test_about_answers_without_a_token_and_with_one(client):
    public = client.get(f"{BASE}/about")
    assert public.status_code == 200
    assert public.json() == {
        "assistant_name": "Nova",
        "languages": ["en", "fr", "es", "zh"],
        # The app's chat comes with the hub, and the requests answered in it; the
        # portrait with the memory, local by default; the main chats and the accounts
        # with the hub.
        "features": [
            "accounts",
            "chat",
            "devices",
            "main_channels",
            "overview",
            "portrait",
            "requests",
            "settings",
        ],
        "api_level": API_LEVEL,
    }
    _, token = pair(client)
    # The release only to a paired app: a stranger cannot tell which one runs here.
    assert client.get(f"{BASE}/about", headers=bearer(token)).json() == {
        **public.json(),
        "version": __version__,
    }
    assert client.get(f"{BASE}/about", headers=bearer("hub_wrong")).json() == public.json()


def test_about_names_the_server_language_first_and_push_when_it_is_on(env, monkeypatch):
    monkeypatch.setenv("LANGUAGE", "fr")
    # Nothing set about pushes: through the published relay, registered at the first start.
    monkeypatch.delenv("HUB_PUSH")
    get_settings.cache_clear()
    hub = {"id": "h_1", "name": "Home hub", "created_at": "2026-12-08T10:00:00Z"}
    with respx.mock(assert_all_called=False) as relay:
        registered = relay.post("https://lineup-agent.tech/relay/v1/hubs").respond(
            201, json={"hub": hub, "secret": "relay_1"}
        )
        with TestClient(main.app) as client:
            about = client.get(f"{BASE}/about").json()
            for _ in range(100):
                if registered.called:
                    break
                time.sleep(0.01)
    assert registered.call_count == 1
    assert json.loads(registered.calls[0].request.content) == {"name": "Home hub"}
    assert about["languages"] == ["fr", "en", "es", "zh"]
    assert about["features"] == [
        "accounts",
        "chat",
        "devices",
        "main_channels",
        "overview",
        "portrait",
        "push",
        "requests",
        "settings",
    ]


def test_an_empty_pairing_body_is_refused_without_spending_an_attempt(client):
    for _ in range(PAIR_ATTEMPTS + 2):
        assert_error(client.post(f"{BASE}/devices/pair", json={}), 422, "invalid", "code")
    pair(client)


# --- Settings ------------------------------------------------------------------------------

HUB_SECRETS = ("HUB_APNS_KEY", "HUB_APNS_KEY_ID", "HUB_APNS_TEAM_ID", "HUB_APNS_BUNDLE_ID")


def hub_settings(monkeypatch, **values: str) -> Settings:
    for name in (*HUB_SECRETS, "HUB_DIR", "HUB_PRO_GROUPS", "HUB_ENABLED", "HUB_PUSH") + (
        "HUB_PUSH_RELAY_URL",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AGENT_API_TOKEN", AGENT_TOKEN)
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    return Settings(_env_file=None)  # type: ignore[call-arg]


def test_the_hub_settings_default_to_off(monkeypatch):
    settings = hub_settings(monkeypatch, DATA_DIR="data")
    assert settings.hub_enabled is False
    assert settings.hub_path == str(Path("data") / "hub")
    assert settings.hub_pro_groups == ["work"]
    assert settings.hub_pro_kinds == [] and settings.hub_kb_pro_topics == []
    assert settings.hub_apns_key is None
    assert settings.hub_apns_bundle_id is None
    # Without a key of its own, the hub pushes through the published app's relay.
    assert settings.hub_push is None and settings.push_mode == "relay"
    assert settings.push_relay_url == "https://lineup-agent.tech/relay/v1"


@pytest.mark.parametrize(
    ("values", "mode"),
    [
        ({}, "relay"),
        ({"HUB_PUSH_RELAY_URL": "https://relay.example.com"}, "relay"),
        ({"HUB_PUSH_RELAY_URL": "off"}, "off"),
        ({"HUB_PUSH": "off"}, "off"),
        # Settings written before the relay was the default keep their choice.
        ({"HUB_PUSH": "off", "HUB_PUSH_RELAY_URL": "https://relay.example.com"}, "off"),
        ({"HUB_PUSH": "relay"}, "relay"),
        # A key of its own wins, unless HUB_PUSH says otherwise.
        (
            {
                "HUB_APNS_KEY": "k",
                "HUB_APNS_KEY_ID": "ABC123",
                "HUB_APNS_TEAM_ID": "TEAM123",
                "HUB_APNS_BUNDLE_ID": "com.example.lineup",
            },
            "direct",
        ),
        (
            {
                "HUB_PUSH": "relay",
                "HUB_APNS_KEY": "k",
                "HUB_APNS_KEY_ID": "ABC123",
                "HUB_APNS_TEAM_ID": "TEAM123",
            },
            "relay",
        ),
        # Universal links of your own build need no push key.
        ({"HUB_APNS_TEAM_ID": "TEAM123", "HUB_APNS_BUNDLE_ID": "com.example"}, "relay"),
    ],
)
def test_the_push_mode_follows_what_is_set(monkeypatch, values, mode):
    assert hub_settings(monkeypatch, **values).push_mode == mode


def test_a_blank_hub_secret_is_unset(monkeypatch):
    settings = hub_settings(monkeypatch, **{name: "" for name in HUB_SECRETS})
    assert settings.hub_apns_key is None
    assert settings.hub_apns_key_id is None
    assert settings.hub_apns_team_id is None
    assert settings.hub_apns_bundle_id is None


def test_hub_settings_are_read(monkeypatch):
    settings = hub_settings(
        monkeypatch,
        HUB_DIR="/srv/hub",
        HUB_APNS_KEY_ID="ABC123",
        HUB_PRO_GROUPS=" Example Corp, side project ,,",
        HUB_PRO_KINDS="handoff,session",
    )
    assert settings.hub_path == "/srv/hub"
    assert settings.hub_apns_key_id == "ABC123"
    assert settings.hub_pro_groups == ["Example Corp", "side project"]
    assert settings.hub_pro_kinds == ["handoff", "session"]


@pytest.mark.parametrize(
    ("values", "missing"),
    [
        ({"HUB_PUSH": "direct", "HUB_APNS_KEY": "k"}, "HUB_APNS_KEY_ID"),
        # A key of its own, half set: not silently the relay.
        ({"HUB_APNS_KEY": "k"}, "HUB_APNS_KEY_ID"),
        ({"HUB_PUSH": "relay", "HUB_PUSH_RELAY_URL": "off"}, "HUB_PUSH_RELAY_URL"),
        ({"HUB_PUSH": "relay", "HUB_PUSH_RELAY_URL": "http://relay.example.com"}, "https"),
        ({"HUB_PUSH_RELAY_URL": "http://relay.example.com"}, "https"),
    ],
)
def test_a_push_mode_without_what_it_needs_is_refused(monkeypatch, values, missing):
    with pytest.raises(ValueError, match=missing):
        hub_settings(monkeypatch, **values)
