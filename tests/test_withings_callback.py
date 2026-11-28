import logging
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from intelligent_home_agent import main
from intelligent_home_agent.config import get_settings
from intelligent_home_agent.tools.withings import TOKEN_URL


@pytest.fixture
def client(monkeypatch, data_dir):
    for name in ("GITHUB_TOKEN", "ANTHROPIC_API_KEY", "NTFY_URL", "HA_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AGENT_API_TOKEN", "secret-token")
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.setenv("WEB_SEARCH_ENABLED", "false")
    monkeypatch.setenv("WITHINGS_CLIENT_ID", "c1")
    monkeypatch.setenv("WITHINGS_CLIENT_SECRET", "s1")
    monkeypatch.setenv("WITHINGS_REFRESH_TOKEN", "r1")
    monkeypatch.setenv("PUBLIC_URL", "https://agent.example.com")
    monkeypatch.setenv("LANGUAGE", "en")
    get_settings.cache_clear()
    with TestClient(main.app) as test_client:
        yield test_client
    get_settings.cache_clear()


def state_of(link):
    return parse_qs(urlsplit(link).query)["state"][0]


def test_withings_brings_the_user_back_once_with_a_known_state(client, data_dir):
    login = client.app.state.agent.tools.withings_login
    assert login.redirect_uri == "https://agent.example.com/v1/withings/callback"
    state = state_of(login.link())
    body = {"access_token": "a1", "expires_in": 10800, "refresh_token": "n1"}
    with respx.mock(assert_all_called=False) as mock:
        exchange = mock.post(TOKEN_URL).respond(json={"status": 0, "body": body})
        done = client.get(f"/v1/withings/callback?code=c0de&state={state}")
        again = client.get(f"/v1/withings/callback?code=c0de&state={state}")
        forged = client.get("/v1/withings/callback?code=c0de&state=forged")

    assert done.status_code == 200
    assert "Withings is connected" in done.text
    assert done.headers["cache-control"] == "no-store"
    assert again.status_code == forged.status_code == 400
    assert exchange.call_count == 1
    assert '"refresh_token": "n1"' in (data_dir / "withings.json").read_text()
    assert "c0de" not in done.text


def test_a_refused_login_on_withings_side_changes_nothing(client, data_dir):
    login = client.app.state.agent.tools.withings_login
    state = state_of(login.link())
    page = client.get(f"/v1/withings/callback?error=access_denied&state={state}")
    assert page.status_code == 400
    assert not (data_dir / "withings.json").exists()
    # The link stays usable: the user may accept after all.
    with respx.mock(assert_all_called=False) as mock:
        mock.post(TOKEN_URL).mock(
            return_value=httpx.Response(
                200, json={"status": 0, "body": {"access_token": "a", "refresh_token": "n2"}}
            )
        )
        assert client.get(f"/v1/withings/callback?code=x&state={state}").status_code == 200


def test_without_a_public_address_there_is_no_callback(monkeypatch, data_dir):
    monkeypatch.setenv("AGENT_API_TOKEN", "secret-token")
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.setenv("WEB_SEARCH_ENABLED", "false")
    monkeypatch.setenv("WITHINGS_CLIENT_ID", "c1")
    monkeypatch.setenv("WITHINGS_CLIENT_SECRET", "s1")
    monkeypatch.delenv("PUBLIC_URL", raising=False)
    get_settings.cache_clear()
    with TestClient(main.app) as test_client:
        assert test_client.get("/v1/withings/callback?code=x&state=y").status_code == 404
    get_settings.cache_clear()


def test_the_access_log_never_shows_the_callbacks_code():
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("192.0.2.4:5", "GET", "/v1/withings/callback?code=c0de&state=s7", "1.1", 200),
        None,
    )
    for f in logging.getLogger("uvicorn.access").filters:
        f.filter(record)
    assert record.getMessage() == '192.0.2.4:5 - "GET /v1/withings/callback HTTP/1.1" 200'
