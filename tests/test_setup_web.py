"""The setup page (scripts/setup_web.py): the secret that locks it (hash only, constant-time,
five tries a minute per address, twenty in all, an hour, spent once setup is applied),
CSRF, nothing left open after setup, nothing typed in a log, the same .env as the terminal
wizard writes, and its QR code."""

import http.client
import importlib.util
import io
import ipaddress
import json
import os
import re
import stat
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
spec = importlib.util.spec_from_file_location("setup_web", SCRIPTS / "setup_web.py")
web = importlib.util.module_from_spec(spec)
sys.modules["setup_web"] = web
spec.loader.exec_module(web)
qr = sys.modules["setup_qr"]
wizard = web.wizard

ADDRESS = "203.0.113.5"
API_KEY = "sk-ant-api03-FAKEKEYfakekeyFAKEKEY"
BOT = "123456:AAfakeTelegramToken_x"
SUB_TOKEN = "sk-ant-oat01-fakeSubscriptionToken"
PAIR_CODE = "ABCDE-FGHJK"

ANSWERS = {
    "language": "fr",
    "timezone": "Europe/Paris",
    "assistant_name": "Jo",
    "user_name": "Sam",
    "model": {"provider": "anthropic", "api_key": API_KEY},
    "home": {"city": "Paris", "latitude": 48.857, "longitude": 2.352, "country_code": "FR"},
    # The groups' defaults but the app's notifications (turned off), the food journal, and
    # the calendar to connect later.
    "features": [
        "lineup",
        "memory",
        "dreams",
        "foresight",
        "autonomy",
        "guides",
        "meals",
        "departure",
        "web_pages",
        "calendar",
    ],
    "telegram": {"token": BOT, "chat_id": "4242"},
}


class FakeResponse(io.BytesIO):
    def __init__(self, status: int, body: dict) -> None:
        super().__init__(json.dumps(body).encode())
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeAgent:
    """The agent behind the page: its health, and the pairing codes it mints."""

    def __init__(self) -> None:
        self.up = True
        self.engine: str | None = None
        self.minted: list[dict] = []

    def __call__(self, target, timeout=None):
        url = target if isinstance(target, str) else target.full_url
        if url.endswith("/health"):
            if not self.up:
                raise OSError("refused")
            engine = {"engine": self.engine} if self.engine else {}
            return FakeResponse(200, {"status": "ok", **engine})
        assert url.endswith("/hub/v1/pairing-codes")
        self.minted.append(
            {"auth": target.headers["Authorization"], "body": json.loads(target.data)}
        )
        return FakeResponse(
            201,
            {
                "code": PAIR_CODE,
                "expires_at": "2026-12-08T10:10:00Z",
                "pair_url": f"hub://pair?host={ADDRESS}&code={PAIR_CODE}",
            },
        )


class Clock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def agent():
    return FakeAgent()


def make(tmp_path, clock, agent, **kwargs):
    setup = web.Setup(
        tmp_path / "state",
        address=ADDRESS,
        clock=clock,
        lookup=lambda city, language: None,
        find_chat=lambda token: (4242, "Sam"),
        open_url=agent,
        **kwargs,
    )
    return setup


class Page:
    """The setup page on a free port of this machine, and a browser of sorts."""

    def __init__(self, setup) -> None:
        self.setup = setup
        self.server = web.serve(setup, "127.0.0.1", 0)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.cookie = ""
        self.csrf = ""

    def request(self, method, path, body=None, headers=None, raw=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        sent = {"Host": f"127.0.0.1:{self.port}"}
        if body is not None:
            sent["Content-Type"] = "application/json"
        if self.cookie:
            sent["Cookie"] = self.cookie
        if self.csrf:
            sent["X-Setup-CSRF"] = self.csrf
        sent.update(headers or {})
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        conn.request(method, path, body=data, headers=sent)
        response = conn.getresponse()
        payload = response.read()
        conn.close()
        try:
            parsed = json.loads(payload) if payload else {}
        except ValueError:
            parsed = payload
        return response.status, parsed, response.headers

    def unlock(self, secret, headers=None):
        status, data, headers_back = self.request(
            "POST", "/setup/api/unlock", {"secret": secret}, headers
        )
        if status == 200:
            cookie = headers_back["Set-Cookie"]
            assert "HttpOnly" in cookie and "Secure" in cookie and "SameSite=Strict" in cookie
            self.cookie = cookie.split(";")[0]
            self.csrf = data["csrf"]
        return status, data

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def page(tmp_path, clock, agent):
    setup = make(tmp_path, clock, agent)
    code = setup.open()
    p = Page(setup)
    p.code = code
    yield p
    p.close()


# --- the secret ----------------------------------------------------------------------


def test_a_code_made_here_is_kept_as_its_hash_and_in_a_root_only_file(tmp_path, clock, agent):
    setup = make(tmp_path, clock, agent)
    code = setup.open()
    assert re.fullmatch(r"[23456789A-HJKMNP-TW-Z]{5}(-[23456789A-HJKMNP-TW-Z]{5}){2}", code)
    state = tmp_path / "state"
    assert (state / "secret.sha256").read_text().strip() == web.hash_secret(code)
    for name in ("secret.sha256", "setup-code", "state.json"):
        assert stat.S_IMODE((state / name).stat().st_mode) == 0o600


def test_a_secret_made_in_the_browser_comes_as_its_hash_and_no_code_is_made(tmp_path, clock, agent):
    secret = "K7QX2M9PHTRWZ4NCB8YJ6GF3DSAEV"[:27]
    state = tmp_path / "state"
    state.mkdir()
    (state / "secret.sha256").write_text(web.hash_secret(secret) + "\n")
    setup = make(tmp_path, clock, agent)
    assert setup.open() is None
    assert not (state / "setup-code").exists()
    page = Page(setup)
    try:
        assert page.unlock(secret)[0] == 200
    finally:
        page.close()


def test_the_code_is_read_as_typed_from_a_log(page):
    sloppy = " " + page.code.lower().replace("-", " ") + " "
    assert page.unlock(sloppy)[0] == 200


def test_wrong_secrets_slow_an_address_down_then_stop_it(page, clock):
    for left in range(19, 14, -1):
        assert page.unlock("WRONG-WRONG-WRONG") == (401, {"error": "wrong", "left": left})
    status, data = page.unlock(page.code)
    assert status == 429 and data["error"] == "slow_down"  # even the right one waits
    clock.now += 61
    assert page.unlock("WRONG")[0] == 401
    status, data = page.unlock("WRONG")  # then a growing wait between two tries
    assert (status, data["retry"]) == (429, 2)
    for _ in range(14):
        clock.now += web.MAX_BACKOFF + 1
        assert page.unlock("WRONG")[0] == 401
    clock.now += web.MAX_BACKOFF + 1
    status, data = page.unlock(page.code)  # twenty: this address is done for this opening
    assert status == 429 and data["retry"] > web.MAX_BACKOFF
    # The secret is never burnt from outside: the owner's own browser still gets in.
    assert (page.setup.dir / "secret.sha256").exists()
    assert page.setup.unlock(page.code, "192.0.2.77")[0] == 200


def test_many_addresses_guessing_pause_the_page_but_never_burn_the_secret(tmp_path, clock, agent):
    secret = "Q7RT2XM9PHKWZ4NCB8YJ6GF3DSA"
    state = tmp_path / "state"
    state.mkdir()
    (state / "secret.sha256").write_text(web.hash_secret(secret) + "\n")
    setup = make(tmp_path, clock, agent)
    setup.open()
    for i in range(web.GLOBAL_TRIES):
        assert setup.unlock("WRONG", f"198.51.{i // 200}.{i % 200}")[0] == 401
    # Locked for wrong tries from anywhere, a fresh address included...
    status, data = setup.unlock("WRONG", "192.0.2.1")
    assert status == 429 and data["retry"] > web.GLOBAL_LOCK - 5
    assert (state / "secret.sha256").exists()
    assert setup.closed() is None
    # ...but never for the right secret: the attackers cannot keep the owner out.
    assert setup.unlock(secret, "192.0.2.2")[0] == 200


def test_the_lock_lifts_for_wrong_tries_after_its_pause(tmp_path, clock, agent):
    setup = make(tmp_path, clock, agent)
    setup.open()
    for i in range(web.GLOBAL_TRIES):
        setup.unlock("WRONG", f"198.51.{i // 200}.{i % 200}")
    assert setup.unlock("WRONG", "192.0.2.1")[0] == 429
    clock.now += web.GLOBAL_LOCK + 1
    assert setup.unlock("WRONG", "192.0.2.3")[0] == 401


def test_ipv6_tries_count_by_their_64(tmp_path, clock, agent):
    setup = make(tmp_path, clock, agent)
    code = setup.open()
    for i in range(web.TRIES_PER_MINUTE):
        assert setup.unlock("WRONG", f"2001:db8:1:2::{i + 1:x}")[0] == 401
    assert setup.unlock(code, "2001:db8:1:2:ffff::9")[0] == 429  # same /64: waits
    assert web.bucket("2001:db8:1:2:abcd::1") == "2001:db8:1:2::/64"
    assert web.bucket("::ffff:192.0.2.5") == "192.0.2.5"
    assert web.bucket("192.0.2.5") == "192.0.2.5"
    assert setup.unlock(code, "2001:db8:1:3::1")[0] == 200  # another /64: its own count


def test_a_forwarded_address_counts_only_from_the_proxys_own_address(tmp_path, clock, agent):
    # The page is reached here from 127.0.0.1; the proxy it trusts is elsewhere.
    setup = make(tmp_path, clock, agent, trust_proxy=frozenset({"10.89.231.10"}))
    code = setup.open()
    page = Page(setup)
    try:
        for i in range(5):
            # A caller writing a new X-Forwarded-For each time is still one caller.
            page.unlock("WRONG", {"X-Forwarded-For": f"198.51.100.{i}"})
        assert page.unlock(code, {"X-Forwarded-For": "198.51.100.99"})[0] == 429
    finally:
        page.close()


def test_the_compose_files_trust_caddys_fixed_address_only():
    import yaml

    root = Path(__file__).resolve().parent.parent
    deploy = yaml.safe_load((root / "compose" / "deploy.yml").read_text())
    caddy_ip = deploy["services"]["caddy"]["networks"]["default"]["ipv4_address"]
    pool = deploy["networks"]["default"]["ipam"]["config"][0]
    assert ipaddress.ip_address(caddy_ip) in ipaddress.ip_network(pool["subnet"])
    # Outside the range Docker hands out, so no other container can be given it.
    assert ipaddress.ip_address(caddy_ip) not in ipaddress.ip_network(pool["ip_range"])
    command = deploy["services"]["setup"]["command"]
    assert command[command.index("--trust-proxy") + 1] == caddy_ip
    assert deploy["services"]["agent"]["environment"]["FORWARDED_ALLOW_IPS"] == caddy_ip
    caddyfile = (root / "deploy" / "Caddyfile").read_text()
    # Overwritten with the caller's own address, never appended to what it sent.
    assert caddyfile.count("header_up X-Forwarded-For {remote_host}") == 2


def test_another_address_has_its_own_minute_behind_the_proxy(tmp_path, clock, agent):
    setup = make(tmp_path, clock, agent, trust_proxy=frozenset({"127.0.0.1"}))
    code = setup.open()
    page = Page(setup)
    try:
        for _ in range(5):
            page.unlock("WRONG", {"X-Forwarded-For": "198.51.100.7"})
        assert page.unlock(code, {"X-Forwarded-For": "198.51.100.7"})[0] == 429
        assert page.unlock(code, {"X-Forwarded-For": "198.51.100.8"})[0] == 200
    finally:
        page.close()


def test_the_tries_survive_a_restart(tmp_path, clock, agent):
    setup = make(tmp_path, clock, agent)
    setup.open()
    for _ in range(3):
        setup.unlock("WRONG", "192.0.2.1")
    again = make(tmp_path, clock, agent)
    assert again.open() is None  # the same opening: no new code
    assert again.state["failures"] == 3


def test_the_page_closes_an_hour_after_it_opened(page, clock):
    clock.now += web.WINDOW + 1
    assert page.unlock(page.code) == (410, {"error": "closed", "reason": "expired"})
    status, data, _ = page.request("GET", "/setup/api/info")
    assert data == {"open": False, "reason": "expired", "code_on_server": True, "plain_http": False}


def test_the_secret_opens_one_session_once(page):
    assert page.unlock(page.code)[0] == 200
    assert not (page.setup.dir / "secret.sha256").exists()
    assert not (page.setup.dir / "setup-code").exists()
    other = Page(page.setup)
    try:
        assert other.unlock(page.code) == (410, {"error": "closed", "reason": "used"})
    finally:
        other.close()


def test_the_session_ends_with_its_hour_and_the_page_with_it(page, clock):
    page.unlock(page.code)
    assert page.request("GET", "/setup/api/progress")[0] == 200
    clock.now += web.SESSION_TTL + 1
    assert page.setup.over()
    assert page.request("GET", "/setup/api/progress")[0] == 404
    assert page.request("POST", "/setup/api/finish", {"answers": ANSWERS})[0] == 404
    assert page.request("GET", "/setup")[0] == 404
    assert page.request("POST", "/setup/api/unlock", {"secret": page.code})[0] == 404


def test_a_reloaded_page_gets_its_session_back_with_its_cookie_only(page):
    page.unlock(page.code)
    status, data, _ = page.request("GET", "/setup/api/session")
    assert status == 200 and data["csrf"] == page.csrf
    page.cookie = ""
    assert page.request("GET", "/setup/api/session")[:2] == (200, {"session": False})


def test_the_cookie_lives_an_hour(page):
    status, _, headers = page.request("POST", "/setup/api/unlock", {"secret": page.code})
    assert status == 200
    assert f"Max-Age={web.SESSION_TTL}" in headers["Set-Cookie"]
    assert headers["Set-Cookie"].startswith("__Host-lineup-setup=")


def test_a_hash_given_by_root_is_taken_at_the_first_start_only(tmp_path, clock, agent):
    secret = "K7QX2M9PHTRWZ4NCB8YJ6GF3DSA"
    status = tmp_path / "status"
    status.mkdir()
    (status / "given.sha256").write_text(web.hash_secret(secret) + "\n")
    setup = make(tmp_path, clock, agent, status=status, given_hash=status / "given.sha256")
    assert setup.open() is None
    assert setup.unlock(secret, "192.0.2.1")[0] == 200
    # Restarted: the given hash is not taken again, the page stays closed.
    again = make(tmp_path, clock, agent, status=status, given_hash=status / "given.sha256")
    assert again.open() is None
    assert again.closed() == "used"
    assert web.main(["--state", str(tmp_path / "state"), "--address", ADDRESS]) == 0


def test_the_comparison_is_constant_time(monkeypatch, page):
    used = []
    real = web.hmac.compare_digest
    monkeypatch.setattr(web.hmac, "compare_digest", lambda a, b: used.append((a, b)) or real(a, b))
    page.unlock("WRONG")
    assert used and all(len(a) == 64 for a, _ in used)  # hashes, never the secret itself


# --- the session and CSRF ------------------------------------------------------------


def test_nothing_but_the_shell_and_info_without_the_secret(page):
    assert page.request("GET", "/setup")[0] == 200
    assert page.request("GET", "/setup/api/progress")[0] == 403
    assert page.request("POST", "/setup/api/finish", {"answers": ANSWERS})[0] == 403
    assert page.request("POST", "/setup/api/city", {"name": "Paris"})[0] == 403
    assert page.request("GET", "/setup/api/pair.svg")[0] == 403
    assert page.request("GET", "/v1/ask")[0] == 404
    assert page.request("GET", "/setup/../etc/passwd")[0] == 404


@pytest.mark.parametrize(
    "headers",
    [
        {"X-Setup-CSRF": "not-the-token"},
        {"X-Setup-CSRF": ""},
        {"Origin": "https://evil.example"},
        {"Sec-Fetch-Site": "cross-site"},
        {"Content-Type": "application/x-www-form-urlencoded"},
        {"Content-Type": "text/plain"},
    ],
)
def test_a_write_from_elsewhere_is_refused(page, headers):
    page.unlock(page.code)
    status, data, _ = page.request("POST", "/setup/api/finish", {"answers": ANSWERS}, headers)
    assert status == 403
    assert not (page.setup.dir / "apply.env").exists()


def test_unlocking_from_another_site_is_refused(page):
    status, _, _ = page.request(
        "POST", "/setup/api/unlock", {"secret": page.code}, {"Origin": "https://evil.example"}
    )
    assert status == 403
    assert page.setup.state.get("failures", 0) == 0


def test_the_page_loads_nothing_from_elsewhere_and_runs_nothing_inline(page):
    status, body, headers = page.request("GET", "/setup")
    html = body.decode()
    assert "default-src 'none'" in headers["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert headers["X-Frame-Options"] == "DENY"
    assert headers["Cache-Control"] == "no-store"
    assert headers["Referrer-Policy"] == "no-referrer"
    assert not re.search(r"<script(?![^>]*\bsrc=)", html)
    assert not re.search(r"""(src|href)=["']?(https?:)?//""", html)
    assert " on" not in re.sub(r"<[^>]*>", "", html) or not re.search(r"\son\w+=", html)
    js = (SCRIPTS / "setup_web" / "setup.js").read_text()
    assert "innerHTML" not in js and "eval(" not in js


def test_a_large_body_is_refused(page):
    page.unlock(page.code)
    raw = b'{"answers": "' + b"x" * (web.MAX_BODY + 10) + b'"}'
    assert page.request("POST", "/setup/api/finish", headers={}, raw=raw)[0] in {400, 403}


# --- the answers ----------------------------------------------------------------------


def test_the_answers_write_the_env_the_terminal_wizard_writes(page):
    page.unlock(page.code)
    status, data, _ = page.request("POST", "/setup/api/finish", {"answers": ANSWERS})
    assert (status, data) == (200, {"ok": True})
    path = page.setup.dir / "apply.env"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    env = wizard.load_env(path)
    # Root makes the agent's token (deploy/setup_drop.py): the page never writes one.
    assert "AGENT_API_TOKEN" not in env
    assert env == {
        "COMPOSE_PATH_SEPARATOR": ":",
        "COMPOSE_FILE": "docker-compose.yml:compose/deploy.yml",
        "LLM_PROVIDER": "anthropic",
        "LLM_API_KEY": API_KEY,
        "LLM_MODEL": "claude-sonnet-5-5",
        "ASSISTANT_NAME": "Jo",
        "USER_NAME": "Sam",
        "LANGUAGE": "fr",
        "TIMEZONE": "Europe/Paris",
        "HOME_CITY": "Paris",
        "HOME_COUNTRY": "FR",
        "HOME_LATITUDE": "48.857",
        "HOME_LONGITUDE": "2.352",
        "AGENT_DOMAIN": ADDRESS,
        "PUBLIC_URL": f"https://{ADDRESS}",
        "TELEGRAM_BOT_TOKEN": BOT,
        "TELEGRAM_CHAT_IDS": "4242",
        "HUB_ENABLED": "true",
        "HUB_PUSH": "off",
        "DREAMS_ENABLED": "true",
        "FORESIGHT_ENABLED": "true",
        "STANDING_APPROVALS": "true",
        "GUIDES_ENABLED": "true",
        "MEALS_ENABLED": "true",
        # Telegram is connected by its token; the calendar waits for its login.
        "WANTED_FEATURES": "calendar",
    }
    assert path.read_text().startswith("# Written by scripts/setup.py")


@pytest.mark.parametrize("language", ["es", "zh"])
def test_the_page_offers_spanish_and_chinese(language):
    env = web.build_env({**ANSWERS, "language": language}, address=ADDRESS)
    assert env["LANGUAGE"] == language
    html = (SCRIPTS / "setup_web" / "index.html").read_text()
    assert f'<option value="{language}">' in html
    with pytest.raises(web.BadAnswer):
        web.build_env({**ANSWERS, "language": "de"}, address=ADDRESS)


def test_next_everywhere_turns_on_the_groups_defaults():
    env = web.build_env({"model": {"provider": "anthropic", "api_key": API_KEY}}, address=ADDRESS)
    on = {k: v for k, v in env.items() if v in {"true", "false", "off", "relay", "small"}}
    assert on == {
        "HUB_ENABLED": "true",
        # The app's notifications, through the published relay at its default address.
        "HUB_PUSH": "relay",
        "DREAMS_ENABLED": "true",
        "FORESIGHT_ENABLED": "true",
        "STANDING_APPROVALS": "true",
        "MEMORY_NOTES": "true",
        "GUIDES_ENABLED": "true",
    }
    assert "WANTED_FEATURES" not in env  # nothing to connect
    assert "HUB_PUSH_RELAY_URL" not in env
    # The knowledge base, its notes on the server: its Compose file, no notes repository.
    assert env["COMPOSE_FILE"] == "docker-compose.yml:compose/deploy.yml:compose/kb.yml"
    assert not {"KB_REPO", "KB_GITHUB_TOKEN", "KB_TOKEN", "NOTES_REPO"} & set(env)


def test_the_knowledge_base_syncs_with_a_repository_named_on_the_page():
    answers = {
        "model": {"provider": "anthropic", "api_key": API_KEY},
        "kb_git": {"repo": "someone/notes", "token": "github_pat_reads"},
    }
    env = web.build_env(answers, address=ADDRESS)
    assert env["KB_REPO"] == "someone/notes" and env["KB_GITHUB_TOKEN"] == "github_pat_reads"
    assert env["COMPOSE_FILE"].endswith(":compose/kb.yml")
    for wrong in ("someone", "a/b/c", "someone/notes;x"):
        with pytest.raises(web.BadAnswer, match="kb_repo"):
            web.build_env({**answers, "kb_git": {"repo": wrong}}, address=ADDRESS)
    # Not with the knowledge base off, nor on a deploy whose kb never reads the agent's .env.
    off = [key for key in web.feature_groups.defaults() if key not in {"kb", "memory_notes"}]
    with pytest.raises(web.BadAnswer, match="kb_repo"):
        web.build_env({**answers, "features": off}, address=ADDRESS)
    with pytest.raises(web.BadAnswer, match="kb_repo"):
        web.build_env(answers, address=ADDRESS, unavailable=web.COMPOSE_ONLY_UNAVAILABLE)
    plain = web.build_env({**answers, "features": off, "kb_git": {}}, address=ADDRESS)
    assert "compose/kb.yml" not in plain["COMPOSE_FILE"] and "KB_REPO" not in plain


def test_a_group_turned_on_writes_what_needs_no_secret_and_keeps_the_rest_to_connect():
    everything = [key for key in web.feature_groups.ITEMS]
    env = web.build_env(
        {"model": {"provider": "anthropic", "api_key": API_KEY}, "features": everything},
        address=ADDRESS,
    )
    for item in web.feature_groups.ITEMS.values():
        for key, value in item.on.items():
            assert env[key] == value, key
    assert env["WHISPER_MODEL"] == "small" and env["EXTRAS"] == "documents,voice"
    waiting = env["WANTED_FEATURES"].split(",")
    assert waiting == [k for k, i in web.feature_groups.ITEMS.items() if i.connect]
    # No secret, no account was asked: none is written.
    assert not set(env) & {"MAIL_ACCOUNTS", "CALDAV_URL", "DRIVES", "NOTES_REPO", "HA_TOKEN"}

    # Default-on items left unchecked are turned off; an item brings what it needs.
    env = web.build_env(
        {"model": {"provider": "anthropic", "api_key": API_KEY}, "features": ["dev", "foresight"]},
        address=ADDRESS,
    )
    assert env["MEMORY_STORE"] == "off" and env["DEPARTURE_CHECK"] == "false"
    assert env["WEB_PAGES_ENABLED"] == "false" and "GUIDES_ENABLED" not in env
    assert env["HUB_DEV"] == "true" and env["WANTED_FEATURES"] == "github"
    assert env["DREAMS_ENABLED"] == env["FORESIGHT_ENABLED"] == "true"
    # The app's chat stays: the page pairs the app.
    assert env["HUB_ENABLED"] == "true"


@pytest.mark.parametrize("features", ["mail", ["nope"], [1], ["mail"] * 100, [{"key": "mail"}]])
def test_features_the_page_does_not_offer_are_sent_back(features):
    with pytest.raises(web.BadAnswer) as error:
        web.build_env({**ANSWERS, "features": features}, address=ADDRESS)
    assert error.value.field == "features"


def test_a_compose_only_deploy_offers_no_voice():
    unavailable = web.COMPOSE_ONLY_UNAVAILABLE
    offered = {i["key"] for g in web.groups_offered(unavailable) for i in g["items"]}
    assert offered == set(web.feature_groups.ITEMS) - {"voice", "voice_replies"}
    with pytest.raises(web.BadAnswer):
        web.build_env(
            {**ANSWERS, "features": ["voice_replies"]}, address=ADDRESS, unavailable=unavailable
        )


def test_the_page_gets_the_groups_once_unlocked(page):
    status, data = page.unlock(page.code)
    assert status == 200
    groups = data["groups"]
    assert [g["key"] for g in groups] == [g.key for g in web.feature_groups.GROUPS]
    items = {i["key"]: i for g in groups for i in g["items"]}
    assert items["lineup"]["fixed"] and items["mail"]["connect"] and not items["meals"]["connect"]
    assert items["dev"]["requires"] == ["github"]


def test_the_subscription_is_signed_in_with_its_token_as_the_terminal_does():
    env = web.build_env(
        {"model": {"provider": wizard.SUBSCRIPTION, "subscription_token": SUB_TOKEN}},
        address=ADDRESS,
    )
    assert env["ENGINE"] == "subscription"
    assert env["CLAUDE_CODE_OAUTH_TOKEN"] == SUB_TOKEN
    assert env["EXTRAS"] == "documents,subscription"
    assert "LLM_API_KEY" not in env
    with_key = web.build_env(
        {"model": {"provider": wizard.SUBSCRIPTION, "subscription_token": "t", "api_key": "k"}},
        address=ADDRESS,
    )
    assert with_key["LLM_API_KEY"] == "k"


def test_the_chatgpt_plan_takes_no_secret_on_the_page():
    env = web.build_env({"model": {"provider": wizard.CHATGPT}}, address=ADDRESS)
    assert (env["LLM_PROVIDER"], env["ENGINE"]) == ("openai", "chatgpt-subscription")
    assert not {"LLM_API_KEY", "LLM_MODEL", "SUBSCRIPTION_MODEL", "EXTRAS"} & set(env)
    with_key = web.build_env(
        {"model": {"provider": wizard.CHATGPT, "api_key": "k", "model": "gpt-test"}},
        address=ADDRESS,
    )
    assert with_key["LLM_API_KEY"] == "k" and with_key["LLM_MODEL"] == "gpt-test"
    assert with_key["SUBSCRIPTION_MODEL"] == "gpt-test"
    assert wizard.CHATGPT in web.COMPOSE_ONLY_PROVIDERS


@pytest.mark.parametrize(
    ("model", "field"),
    [
        ({"provider": wizard.CHATGPT, "api_key": "k"}, "model_name"),
        ({"provider": "anthropic"}, "api_key"),
        ({"provider": "openai", "api_key": "k"}, "model_name"),
        ({"provider": "openai-compatible", "base_url": "ftp://x"}, "base_url"),
        ({"provider": wizard.SUBSCRIPTION}, "subscription_token"),
        ({"provider": "lmstudio"}, "provider"),
        ({"provider": "anthropic", "api_key": "k\nAGENT_API_TOKEN=mine"}, "api_key"),
    ],
)
def test_an_answer_the_wizard_would_refuse_is_sent_back_to_its_field(model, field):
    with pytest.raises(web.BadAnswer) as error:
        web.build_env({"model": model}, address=ADDRESS)
    assert error.value.field == field


@pytest.mark.parametrize("field", ["assistant_name", "user_name", "timezone"])
def test_no_line_break_can_write_a_second_setting(field):
    answers = {**ANSWERS, field: "Jo\nAGENT_API_TOKEN=attacker"}
    with pytest.raises(web.BadAnswer):
        web.build_env(answers, address=ADDRESS)


def test_an_unknown_time_zone_is_sent_back():
    with pytest.raises(web.BadAnswer) as error:
        web.build_env({**ANSWERS, "timezone": "Mars/Olympus"}, address=ADDRESS)
    assert error.value.field == "identity"


def test_local_and_keyless_models():
    env = web.build_env({"model": {"provider": "ollama", "model": "qwen3"}}, address=ADDRESS)
    assert env["LLM_PROVIDER"] == "ollama"
    assert "compose/ollama.yml" in env["COMPOSE_FILE"]
    model = {"provider": "openai-compatible", "base_url": "http://192.0.2.9/v1", "model": "m"}
    env = web.build_env({"model": model}, address=ADDRESS)
    assert env["LLM_BASE_URL"] == "http://192.0.2.9/v1"


def test_a_change_of_the_terminal_wizard_is_caught_not_answered_wrong(monkeypatch):
    real = wizard.ask_identity

    def asks_one_more(p, env):
        real(p, env)
        p.yes("A new question?", False)

    monkeypatch.setattr(wizard, "ask_identity", asks_one_more)
    with pytest.raises(web.BadAnswer):
        web.build_env(ANSWERS, address=ADDRESS)

    def asks_a_choice_first(p, env):
        p.pick("Something", {"a": "a"}, "a")
        real(p, env)

    monkeypatch.setattr(wizard, "ask_identity", asks_a_choice_first)
    with pytest.raises(web.Drift):
        web.build_env(ANSWERS, address=ADDRESS)


def test_the_page_offers_the_wizards_providers_but_lm_studio():
    offered = {*wizard.MODELS, wizard.SUBSCRIPTION, wizard.CHATGPT} - {"lmstudio"}
    assert set(web.PROVIDERS) == offered


def test_the_compose_file_it_names_is_in_the_wizards_order():
    assert "deploy" in wizard.COMPOSE_ORDER
    assert (ROOT / "compose" / "deploy.yml").exists()


# --- once applied, and done ------------------------------------------------------------


PAIR_LINK = f"hub://pair?host={ADDRESS}&code={PAIR_CODE}"


def root_minted(page, link=PAIR_LINK):
    """What deploy/lineup apply leaves in root's folder once the agent answers."""
    (page.setup.status / "pair.json").write_text(
        json.dumps({"link": link, "expires_at": "2026-12-08T10:10:00Z"})
    )
    (page.setup.status / "apply-status").write_text("ready\n")


def run_to_the_end(page, agent):
    page.unlock(page.code)
    assert page.request("POST", "/setup/api/finish", {"answers": ANSWERS})[0] == 200
    (page.setup.status / "apply-status").write_text("starting\n")
    assert page.request("GET", "/setup/api/progress")[1] == {"stage": "starting"}
    assert page.request("POST", "/setup/api/pair", {})[0] == 202
    root_minted(page)
    assert page.request("GET", "/setup/api/progress")[1] == {"stage": "ready"}
    status, data, _ = page.request("POST", "/setup/api/pair", {})
    assert status == 200
    return data


def test_the_secret_is_spent_once_the_answers_are_applied(page, agent):
    run_to_the_end(page, agent)
    assert not (page.setup.dir / "secret.sha256").exists()
    assert not (page.setup.dir / "setup-code").exists()
    other = Page(page.setup)
    try:
        assert other.unlock(page.code) == (410, {"error": "closed", "reason": "applied"})
    finally:
        other.close()
    assert page.request("POST", "/setup/api/finish", {"answers": ANSWERS})[0] == 409


def test_the_last_step_shows_the_code_root_minted(page, agent):
    data = run_to_the_end(page, agent)
    assert data["link"] == PAIR_LINK
    assert data["web_link"] == f"https://{ADDRESS}/lineup/pair?host={ADDRESS}&code={PAIR_CODE}"
    assert agent.minted == []  # the page never calls the agent with its token
    status, svg, headers = page.request("GET", "/setup/api/pair.svg")
    assert status == 200 and headers["Content-Type"] == "image/svg+xml"
    assert svg.startswith(b"<svg")


def test_a_home_server_in_plain_http_says_so_and_keeps_its_session(tmp_path, clock, agent):
    """compose/deploy-http.yml: a browser drops a "Secure" cookie over HTTP, so the page sets
    one without it, under a name without "__Host-", and warns before the code is typed."""
    setup = make(tmp_path, clock, agent, plain_http=True)
    code = setup.open()
    p = Page(setup)
    try:
        assert p.request("GET", "/setup/api/info")[1]["plain_http"] is True
        status, data, headers = p.request("POST", "/setup/api/unlock", {"secret": code})
        assert status == 200
        cookie = headers["Set-Cookie"]
        assert cookie.startswith("lineup-setup=") and "Secure" not in cookie
        assert "HttpOnly" in cookie and "SameSite=Strict" in cookie
        p.cookie, p.csrf = cookie.split(";")[0], data["csrf"]
        status, session, _ = p.request("GET", "/setup/api/session")
        assert status == 200 and session["plain_http"] is True
        # The secure cookie's name is not taken over HTTP, nor the other way round.
        p.cookie = "__Host-" + p.cookie
        assert p.request("GET", "/setup/api/session")[1] == {"session": False}
        p.cookie = cookie.split(";")[0]
        assert p.request("POST", "/setup/api/finish", {"answers": ANSWERS})[0] == 200
        assert p.request("POST", "/setup/api/pair", {})[0] == 202
        link = f"hub://pair?host={ADDRESS}&code={PAIR_CODE}&scheme=http"
        root_minted(p, link)
        status, data, _ = p.request("POST", "/setup/api/pair", {})
        assert status == 200 and data["link"] == link
        assert data["web_link"].startswith(f"http://{ADDRESS}/lineup/pair?")
    finally:
        p.close()


def test_the_page_over_https_never_says_it_is_plain(page):
    assert page.request("GET", "/setup/api/info")[1]["plain_http"] is False


def test_a_new_code_is_asked_of_root_and_waited_for(page, agent, clock):
    run_to_the_end(page, agent)
    clock.now += 5
    assert page.request("POST", "/setup/api/pair", {"new": True})[0] == 202
    assert (page.setup.dir / "pair-request").exists()
    os.utime(page.setup.status / "pair.json", (clock.now - 10, clock.now - 10))
    assert page.request("POST", "/setup/api/pair", {})[0] == 202  # the old one: not shown
    root_minted(page, f"hub://pair?host={ADDRESS}&code=NEWCODE234")
    os.utime(page.setup.status / "pair.json", (clock.now + 1, clock.now + 1))
    status, data, _ = page.request("POST", "/setup/api/pair", {})
    assert status == 200 and data["link"].endswith("code=NEWCODE234")


def test_a_link_root_did_not_write_is_not_shown(page, agent):
    page.unlock(page.code)
    assert page.request("POST", "/setup/api/finish", {"answers": ANSWERS})[0] == 200
    root_minted(page, "javascript:alert(1)")
    assert page.request("POST", "/setup/api/pair", {})[0] == 503
    assert not (page.setup.dir / "pair-seen").exists()


def test_once_shown_root_deletes_the_code_and_the_page_keeps_showing_it(page, agent):
    data = run_to_the_end(page, agent)
    assert (page.setup.dir / "pair-seen").exists()  # deploy/lineup apply removes pair.json
    (page.setup.status / "pair.json").unlink()
    assert page.request("GET", "/setup/api/progress")[1] == {"stage": "ready"}
    assert page.request("POST", "/setup/api/pair", {})[1] == data


def test_without_root_the_page_mints_with_the_token_it_wrote(tmp_path, clock, agent):
    out = tmp_path / ".env"
    setup = make(tmp_path, clock, agent, env_out=out)
    code = setup.open()
    setup.unlock(code, "192.0.2.1")
    assert setup.apply(ANSWERS)[0] == 200
    assert setup.progress() == {"stage": "ready"}
    status, data = setup.pair()
    assert status == 200 and data["link"] == PAIR_LINK
    token = wizard.load_env(out)["AGENT_API_TOKEN"]
    assert agent.minted == [{"auth": f"Bearer {token}", "body": {"kind": "app"}}]


def test_the_engine_s_program_on_its_way_is_said_once_the_agent_answers(tmp_path, clock, agent):
    setup = make(tmp_path, clock, agent, env_out=tmp_path / ".env")
    setup.unlock(setup.open(), "192.0.2.1")
    assert setup.apply(ANSWERS)[0] == 200
    agent.engine = "installing"
    assert setup.progress() == {"stage": "ready", "engine": "installing"}
    agent.engine = "failed"
    assert setup.progress() == {"stage": "ready", "engine": "failed"}
    agent.engine = "ready"
    assert setup.progress() == {"stage": "ready"}


def test_with_root_in_between_the_engine_is_said_once_the_pairing_code_is_there(page, agent):
    run_to_the_end(page, agent)
    agent.engine = "installing"
    assert page.request("GET", "/setup/api/progress")[1] == {
        "stage": "ready",
        "engine": "installing",
    }


def test_the_agent_still_building_is_said(page, agent):
    page.unlock(page.code)
    page.request("POST", "/setup/api/finish", {"answers": ANSWERS})
    agent.up = False
    (page.setup.status / "apply-status").write_text("building\n")
    assert page.request("GET", "/setup/api/progress")[1] == {"stage": "building"}
    (page.setup.status / "apply-status").write_text("failed\n")
    assert page.request("GET", "/setup/api/progress")[1] == {"stage": "failed"}


def test_no_setup_page_is_left_open_after_completion(page, agent, tmp_path, clock):
    run_to_the_end(page, agent)
    assert page.request("POST", "/setup/api/done", {})[0] == 200
    assert page.setup.stop.is_set()
    assert (page.setup.dir / "done").exists()
    for method, path in [
        ("GET", "/setup"),
        ("GET", "/setup/setup.js"),
        ("GET", "/setup/api/info"),
        ("GET", "/setup/api/pair.svg"),
        ("POST", "/setup/api/unlock"),
        ("POST", "/setup/api/pair"),
    ]:
        body = {"secret": page.code} if method == "POST" else None
        assert page.request(method, path, body)[0] == 404, path
    # Started again (a reboot, a restart policy), it serves nothing and ends at once.
    state = str(page.setup.dir)
    assert web.main(["--state", state, "--address", ADDRESS, "--port", "0"]) == 0


def test_the_pairing_step_closes_by_itself(page, agent, clock):
    run_to_the_end(page, agent)
    clock.now += web.PAIRING_TTL + 1
    assert page.request("GET", "/setup")[0] == 404
    assert page.request("GET", "/setup/api/progress")[0] == 404


def test_with_env_out_the_env_is_written_where_asked(tmp_path, clock, agent):
    out = tmp_path / "data" / ".env"
    out.parent.mkdir()
    setup = make(tmp_path, clock, agent, env_out=out)
    code = setup.open()
    assert setup.unlock(code, "192.0.2.1")[0] == 200
    assert setup.apply(ANSWERS) == (200, {"ok": True})
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    assert not (setup.dir / "apply.env").exists()


# --- no secret in a log ----------------------------------------------------------------


def test_nothing_typed_ever_lands_in_a_log(tmp_path, clock, agent, capsys, caplog):
    secret = "Q7RT2XM9PHKWZ4NCB8YJ6GF3DSA"
    state = tmp_path / "state"
    state.mkdir()
    (state / "secret.sha256").write_text(web.hash_secret(secret) + "\n")
    setup = make(tmp_path, clock, agent)
    setup.open()
    page = Page(setup)
    try:
        page.unlock("WRONG-GUESS-AAAAA")
        page.unlock(secret)
        page.request("POST", "/setup/api/telegram", {"token": BOT})
        page.request("POST", "/setup/api/city", {"name": "Paris"})
        answers = {
            **ANSWERS,
            "model": {
                "provider": wizard.SUBSCRIPTION,
                "subscription_token": SUB_TOKEN,
                "api_key": API_KEY,
            },
        }
        page.request("POST", "/setup/api/finish", {"answers": answers})
        root_minted(page)
        page.request("POST", "/setup/api/pair", {})
        page.request("POST", "/setup/api/done", {})
    finally:
        page.close()
    out = capsys.readouterr()
    logged = out.out + out.err + caplog.text
    assert "setup: unlocked" in logged and "setup: setup done" in logged
    session = page.cookie.split("=", 1)[1]
    typed = [secret, web.normalize(secret), "WRONG-GUESS", API_KEY, BOT, SUB_TOKEN, PAIR_CODE]
    for value in [*typed, page.csrf, session, "Sam", "Paris"]:
        assert value not in logged, value


def test_a_code_made_here_is_shown_once_on_the_server_and_nowhere_else(tmp_path, capsys):
    state = tmp_path / "state"
    args = ["--state", str(state), "--address", ADDRESS, "--host", "127.0.0.1", "--port", "0"]
    thread = threading.Thread(target=web.main, args=(args,), daemon=True)
    thread.start()
    # Waits on the code itself: on a loaded machine the thread starts late, and the file
    # can exist a moment before its text does.
    code = ""
    for _ in range(1500):
        path = state / "setup-code"
        code = path.read_text().strip() if path.exists() else ""
        if code:
            break
        threading.Event().wait(0.02)
    assert code
    # Done from outside its process (deploy/lineup, another instance): main ends.
    web.Setup(state, address=ADDRESS).done()
    thread.join(timeout=10)
    assert not thread.is_alive()
    logged = capsys.readouterr().out
    assert logged.count(code) == 1 and f"setup: setup code: {code}" in logged


# --- the QR code ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "hub://pair?host=203.0.113.5&code=ABCDE-FGHJK",
        "hub://pair?host=agent.example.com&code=ABCDE-FGHJK",
        "hub://pair?host=a-rather-long-name-for-a-server.tail1234.ts.net&code=ABCDE-FGHJK",
        "y" * 77,
        "x" * 200,
        "a",
    ],
)
@pytest.mark.parametrize("mask", range(8))
def test_the_qr_code_is_the_standard_one(text, mask):
    qrcode = pytest.importorskip("qrcode")
    from qrcode.util import MODE_8BIT_BYTE, QRData

    ours = qr.qr_matrix(text, mask=mask)
    version = (len(ours) - 17) // 4
    theirs = qrcode.QRCode(
        version=version,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        mask_pattern=mask,
        border=0,
    )
    theirs.add_data(QRData(text.encode(), mode=MODE_8BIT_BYTE))
    theirs.make(fit=False)
    assert ours == theirs.get_matrix()


def test_the_smallest_version_that_holds_the_text_is_used():
    assert len(qr.qr_matrix("a")) == 21
    assert len(qr.qr_matrix("hub://pair?host=203.0.113.5&code=ABCDE-FGHJK")) == 33  # version 4


def test_the_qr_svg_is_plain_and_too_long_a_text_is_refused():
    svg = qr.qr_svg("hub://pair?host=203.0.113.5&code=ABCDE-FGHJK")
    assert svg.startswith('<svg xmlns="http://www.w3.org/2000/svg"') and "<script" not in svg
    with pytest.raises(ValueError):
        qr.qr_matrix("x" * 300)


# --- the page's words -------------------------------------------------------------------


def test_every_language_has_every_word_the_page_uses():
    words = json.loads((SCRIPTS / "setup_web" / "strings.json").read_text())
    assert list(words) == ["en", "fr", "es", "zh"]
    for lang in ("fr", "es", "zh"):
        assert set(words[lang]) == set(words["en"]), lang
    html = (SCRIPTS / "setup_web" / "index.html").read_text()
    js = (SCRIPTS / "setup_web" / "setup.js").read_text()
    used = set(re.findall(r'data-t="(\w+)"', html))
    used |= set(re.findall(r"\bt\('(\w+)'", js))
    used |= {f"provider_{name}" for name in web.PROVIDERS}
    used |= {f"closed_{reason}" for reason in ("expired", "no_secret", "applied", "used")}
    used |= {f"wait_{stage}" for stage in ("building", "starting", "waiting")}
    used |= {
        f"error_answer_{field}"
        for field in ("api_key", "model_name", "base_url", "subscription_token", "city")
    }
    # Every group and every item: its name and a line on it.
    for group in web.feature_groups.GROUPS:
        used.add(f"group_{group.key}")
        for item in group.items:
            used |= {f"item_{item.key}", f"item_{item.key}_hint"}
    assert used <= set(words["en"]), used - set(words["en"])
