"""What root takes from the setup page's drop folder (deploy/setup_drop.py): the page runs as
another uid and may be compromised, so root follows no link, takes no file of another
owner, and writes .env only from keys and values on its short list."""

import importlib.util
import io
import json
import os
import stat
import sys
from pathlib import Path

import pytest

from lineup_agent.i18n import SUPPORTED_LANGUAGES

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("setup_drop", ROOT / "deploy" / "setup_drop.py")
drop = importlib.util.module_from_spec(spec)
sys.modules["setup_drop"] = drop
spec.loader.exec_module(drop)
web_spec = importlib.util.spec_from_file_location(
    "setup_web_for_drop", ROOT / "scripts" / "setup_web.py"
)
web = importlib.util.module_from_spec(web_spec)
web_spec.loader.exec_module(web)

ADDRESS = "203.0.113.5"
UID = os.getuid()
GOOD = (
    "COMPOSE_PATH_SEPARATOR=:\n"
    "COMPOSE_FILE=docker-compose.yml:compose/deploy.yml\n"
    "LLM_PROVIDER=anthropic\n"
    "LLM_API_KEY=sk-ant-api03-FAKE\n"
    "LLM_MODEL=claude-sonnet-5-5\n"
    "ASSISTANT_NAME=Jo\n"
    "HOME_CITY=L'Isle-sur-la-Sorgue\n"
    f"AGENT_DOMAIN={ADDRESS}\n"
    f"PUBLIC_URL=https://{ADDRESS}\n"
    "HUB_ENABLED=true\n"
)


@pytest.fixture
def folder(tmp_path):
    d = tmp_path / "drop"
    d.mkdir()
    return d


def run(folder, tmp_path, uid=UID, extra=()):
    out = tmp_path / ".env"
    marker = tmp_path / "applied"
    args = ["apply", "--drop", str(folder), "--address", ADDRESS, "--out", str(out)]
    code = drop.main([*args, "--marker", str(marker), "--uid", str(uid), *extra])
    return code, out


def reopen(tmp_path):
    """What lineup setup --reopen does: .env set aside, root's mark taken away."""
    for name in (".env", "applied"):
        (tmp_path / name).unlink(missing_ok=True)


def test_a_plain_file_of_the_page_is_written_by_root_from_its_checked_keys(folder, tmp_path):
    (folder / "apply.env").write_text(GOOD)
    code, out = run(folder, tmp_path)
    assert code == 0
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    text = out.read_text()
    assert "LLM_API_KEY=sk-ant-api03-FAKE" in text and "HOME_CITY=L'Isle-sur-la-Sorgue" in text
    assert text.count("COMPOSE_FILE=") == 1
    # The agent's published image, pulled: nothing is built on the server.
    assert "COMPOSE_FILE=docker-compose.yml:compose/prebuilt.yml:compose/deploy.yml\n" in text
    assert "AGENT_VARIANT" not in text
    assert not (folder / "apply.env").exists()
    assert (tmp_path / "applied").exists()


def test_root_makes_the_agents_token_and_never_takes_one(folder, tmp_path):
    (folder / "apply.env").write_text(GOOD)
    assert run(folder, tmp_path)[0] == 0
    first = drop.read_env_token(tmp_path / ".env")
    assert len(first) >= 43
    reopen(tmp_path)
    (folder / "apply.env").write_text(GOOD)
    assert run(folder, tmp_path)[0] == 0
    assert drop.read_env_token(tmp_path / ".env") != first
    reopen(tmp_path)
    (folder / "apply.env").write_text(GOOD + "AGENT_API_TOKEN=" + "a" * 43 + "\n")
    code, out = run(folder, tmp_path)
    assert code == 1 and not out.exists()


def test_the_answers_are_taken_once(folder, tmp_path, capsys):
    (folder / "apply.env").write_text(GOOD)
    assert run(folder, tmp_path)[0] == 0
    before = (tmp_path / ".env").read_text()
    (folder / "apply.env").write_text(GOOD.replace("FAKE", "SWAPPED"))
    assert run(folder, tmp_path)[0] == 1
    assert "already applied once" in capsys.readouterr().err
    assert (tmp_path / ".env").read_text() == before
    assert not (folder / "apply.env").exists()  # refused, and never read again
    # Even with the mark gone, a set-up .env is not replaced.
    (tmp_path / "applied").unlink()
    (folder / "apply.env").write_text(GOOD.replace("FAKE", "SWAPPED"))
    assert run(folder, tmp_path)[0] == 1
    assert (tmp_path / ".env").read_text() == before
    # The owner reopens setup on the server: taken again.
    reopen(tmp_path)
    (folder / "apply.env").write_text(GOOD.replace("FAKE", "SWAPPED"))
    assert run(folder, tmp_path)[0] == 0
    assert "SWAPPED" in (tmp_path / ".env").read_text()


def test_a_marker_left_as_a_link_still_refuses(folder, tmp_path):
    (tmp_path / "applied").symlink_to(tmp_path / "nowhere")
    (folder / "apply.env").write_text(GOOD)
    assert run(folder, tmp_path)[0] == 1


def test_what_the_web_page_writes_is_taken(folder, tmp_path):
    answers = {
        "language": "fr",
        "timezone": "Europe/Paris",
        "assistant_name": "Jo",
        "user_name": "Sam",
        "model": {"provider": web.wizard.SUBSCRIPTION, "subscription_token": "sk-ant-oat01-x"},
        "home": {"city": "Paris", "latitude": 48.857, "longitude": 2.352, "country_code": "FR"},
        "app": {"meals": True, "location": True},
        "telegram": {"token": "123:abc", "chat_id": "42"},
    }

    def as_the_page_writes(env):
        del env["AGENT_API_TOKEN"]
        return web.wizard.render(env)

    (folder / "apply.env").write_text(as_the_page_writes(web.build_env(answers, address=ADDRESS)))
    code, out = run(folder, tmp_path)
    assert code == 0
    assert "EXTRAS=documents,subscription" in out.read_text()
    reopen(tmp_path)
    ollama = web.build_env({"model": {"provider": "ollama", "model": "m"}}, address=ADDRESS)
    (folder / "apply.env").write_text(as_the_page_writes(ollama))
    assert run(folder, tmp_path)[0] == 0
    assert "compose/ollama.yml" in out.read_text()


def test_every_group_the_page_offers_is_taken_and_nothing_to_connect_brings_a_secret(
    folder, tmp_path
):
    everything = list(web.feature_groups.ITEMS)
    answers = {"model": {"provider": "anthropic", "api_key": "sk-x"}, "features": everything}
    env = web.build_env(answers, address=ADDRESS)
    del env["AGENT_API_TOKEN"]
    (folder / "apply.env").write_text(web.wizard.render(env))
    code, out = run(folder, tmp_path)
    assert code == 0
    text = out.read_text()
    # The speech model's part of the image, made by root from WHISPER_MODEL.
    assert "WHISPER_MODEL=small" in text and "EXTRAS=documents,voice" in text
    assert "WANTED_FEATURES=" in text and "STANDING_APPROVALS=true" in text
    # The knowledge base runs: root names its Compose file after its own.
    kb = "COMPOSE_FILE=docker-compose.yml:compose/prebuilt.yml:compose/deploy.yml:compose/kb.yml"
    assert f"{kb}\n" in text
    # Everything off that is on by default too.
    reopen(tmp_path)
    env = web.build_env({**answers, "features": []}, address=ADDRESS)
    del env["AGENT_API_TOKEN"]
    (folder / "apply.env").write_text(web.wizard.render(env))
    assert run(folder, tmp_path)[0] == 0
    assert "MEMORY_STORE=off" in out.read_text()
    assert "compose/kb.yml" not in out.read_text()


def test_the_knowledge_base_synced_with_a_repository_is_taken(folder, tmp_path):
    answers = {
        "model": {"provider": "ollama", "model": "m"},
        "kb_git": {"repo": "someone/notes", "token": "github_pat_reads"},
    }
    env = web.build_env(answers, address=ADDRESS)
    del env["AGENT_API_TOKEN"]
    (folder / "apply.env").write_text(web.wizard.render(env))
    code, out = run(folder, tmp_path)
    assert code == 0
    text = out.read_text()
    assert "KB_REPO=someone/notes\n" in text and "KB_GITHUB_TOKEN=github_pat_reads\n" in text
    files = (
        "docker-compose.yml:compose/prebuilt.yml:compose/deploy.yml:compose/ollama.yml"
        ":compose/kb.yml"
    )
    assert f"COMPOSE_FILE={files}\n" in text


def test_the_settings_the_groups_write_are_on_roots_list_with_their_values():
    for item in web.feature_groups.ITEMS.values():
        for key, value in {**item.on, **item.off}.items():
            form = drop.FORMS[key]
            assert value in form if isinstance(form, set) else form.fullmatch(value), key
    keys = ",".join(web.feature_groups.ITEMS)
    assert drop.FORMS["WANTED_FEATURES"].fullmatch(keys)
    assert not drop.FORMS["WANTED_FEATURES"].fullmatch("mail,MAIL_ACCOUNTS=x")


def test_a_compose_only_deploy_refuses_the_voice(folder, tmp_path):
    (folder / "apply.env").write_text(GOOD + "WHISPER_MODEL=small\nEXTRAS=documents,voice\n")
    with pytest.raises(drop.Refused, match="voice"):
        drop.apply(
            folder, ADDRESS, tmp_path / ".env", tmp_path / "applied", UID, None, compose_only=True
        )


def test_a_link_is_never_followed(folder, tmp_path):
    secret = tmp_path / "root-only"
    secret.write_text(GOOD)
    (folder / "apply.env").symlink_to(secret)
    code, out = run(folder, tmp_path)
    assert code == 1 and not out.exists()


def test_a_hard_link_is_refused(folder, tmp_path):
    other = tmp_path / "elsewhere"
    other.write_text(GOOD)
    os.link(other, folder / "apply.env")
    assert run(folder, tmp_path)[0] == 1


def test_a_file_of_another_owner_is_refused(folder, tmp_path):
    (folder / "apply.env").write_text(GOOD)
    assert run(folder, tmp_path, uid=UID + 1)[0] == 1


def test_a_fifo_or_a_folder_is_refused(folder, tmp_path):
    os.mkfifo(folder / "apply.env")
    assert run(folder, tmp_path)[0] == 1
    assert not (folder / "apply.env").exists()  # refused, then taken away
    (folder / "apply.env").mkdir()
    assert run(folder, tmp_path)[0] == 1


def test_too_large_is_refused(folder, tmp_path):
    (folder / "apply.env").write_text(GOOD + "# " + "x" * drop.MAX_SIZE + "\n")
    assert run(folder, tmp_path)[0] == 1


@pytest.mark.parametrize(
    "line",
    [
        "COMPOSE_FILE=docker-compose.yml:/tmp/evil.yml",
        "COMPOSE_PROJECT_NAME=other",
        "COMPOSE_PROFILES=setup",
        "DOCKER_HOST=tcp://203.0.113.9:2375",
        "AGENT_IMAGE=ghcr.io/attacker/root:latest",
        "SYSTEM_PACKAGES=evil",
        "EXTRAS=documents,evil @ https://attacker.example/x.whl",
        "AGENT_BIND=0.0.0.0",
        "AGENT_DOMAIN=attacker.example",
        "PUBLIC_URL=https://attacker.example",
        "TS_AUTHKEY=tskey",
        "LINEUP_SETUP_STATE=/",
        "ACME_CA=https://attacker.example/dir",
        "DATA_DIR=/",
        "lower=case",
        "NOT A SETTING",
    ],
)
def test_a_key_root_does_not_take_from_the_page_refuses_the_file(folder, tmp_path, line):
    (folder / "apply.env").write_text(GOOD + line + "\n")
    code, out = run(folder, tmp_path)
    assert code == 1 and not out.exists()


@pytest.mark.parametrize(
    "line",
    [
        "ASSISTANT_NAME=$(touch /pwned)",
        "ASSISTANT_NAME=`id`",
        "ASSISTANT_NAME=${HOME}",
        'ASSISTANT_NAME="quoted"',
        "ASSISTANT_NAME='quoted'",
        "ASSISTANT_NAME=Jo\\nX=1",
        "ASSISTANT_NAME=Jo #comment",
        "ASSISTANT_NAME=Jo\r",
        "LLM_BASE_URL=file:///etc/shadow",
        "LLM_API_KEY=key$(id)",
        "TELEGRAM_CHAT_IDS=1;2",
        "HOME_LATITUDE=1e9",
        "LANGUAGE=de",
        "LLM_PROVIDER=evil",
        "AGENT_API_TOKEN=" + "a" * 43,
    ],
)
def test_a_value_out_of_its_form_refuses_the_file(folder, tmp_path, line):
    key = line.split("=", 1)[0]
    base = "\n".join(x for x in GOOD.splitlines() if not x.startswith(key + "="))
    (folder / "apply.env").write_text(base + "\n" + line + "\n")
    code, out = run(folder, tmp_path)
    assert code == 1 and not out.exists()


@pytest.mark.parametrize("language", SUPPORTED_LANGUAGES)
def test_every_language_the_page_offers_is_taken(folder, tmp_path, language):
    (folder / "apply.env").write_text(GOOD + f"LANGUAGE={language}\n")
    code, out = run(folder, tmp_path)
    assert code == 0 and f"LANGUAGE={language}\n" in out.read_text()


def test_roots_acme_directory_is_kept_and_the_pages_is_not(folder, tmp_path):
    ca = "https://acme.example/dir"
    (folder / "apply.env").write_text(GOOD)
    code, out = run(folder, tmp_path, extra=["--acme-ca", ca])
    assert code == 0 and f"ACME_CA={ca}\n" in out.read_text()
    reopen(tmp_path)
    (folder / "apply.env").write_text(GOOD + f"ACME_CA={ca}\n")
    assert run(folder, tmp_path)[0] == 1


HOME = "192.168.1.20"


def home_run(folder, tmp_path, https, address=HOME):
    (folder / "apply.env").write_text(
        GOOD.replace(f"AGENT_DOMAIN={ADDRESS}", f"AGENT_DOMAIN={address}").replace(
            f"PUBLIC_URL=https://{ADDRESS}", f"PUBLIC_URL=https://{address}"
        )
    )
    out, marker = tmp_path / ".env", tmp_path / "applied"
    args = ["apply", "--drop", str(folder), "--address", address, "--out", str(out)]
    code = drop.main([*args, "--marker", str(marker), "--uid", str(UID), "--https", https])
    return code, out


def test_a_home_server_without_https_is_served_in_plain_http_by_caddy(folder, tmp_path):
    code, out = home_run(folder, tmp_path, "lan-http")
    assert code == 0
    text = out.read_text()
    assert f"PUBLIC_URL=http://{HOME}\n" in text and f"AGENT_DOMAIN={HOME}\n" in text
    files = "docker-compose.yml:compose/prebuilt.yml:compose/deploy.yml:compose/deploy-http.yml"
    assert f"COMPOSE_FILE={files}\n" in text


def test_a_home_server_through_tailscale_keeps_https_on_its_tailnet_name(folder, tmp_path):
    name = "lineup.example-tailnet.ts.net"
    code, out = home_run(folder, tmp_path, "tailscale", address=name)
    assert code == 0
    text = out.read_text()
    assert f"PUBLIC_URL=https://{name}\n" in text
    files = (
        "docker-compose.yml:compose/prebuilt.yml:compose/deploy.yml:compose/deploy-tailscale.yml"
    )
    assert f"COMPOSE_FILE={files}\n" in text


def test_voice_messages_take_the_published_agent_that_has_them():
    """The default image has no speech model's libraries: the full variant has them, so the
    server still pulls instead of building."""
    text = drop.render(
        {"LLM_PROVIDER": "anthropic", "LLM_MODEL": "m", "WHISPER_MODEL": "small"}, ADDRESS
    )
    assert "EXTRAS=documents,voice\n" in text and "AGENT_VARIANT=full\n" in text
    assert web.wizard.agent_variant({"EXTRAS": "documents,voice"}) == "full"
    with pytest.raises(drop.Refused):
        drop.checked(GOOD + "AGENT_VARIANT=full\n", ADDRESS)  # root's, never the page's


@pytest.mark.parametrize("address", [ADDRESS, "100.80.1.2", "lineup.example.com", "8.8.8.8"])
def test_plain_http_is_never_for_a_public_address(folder, tmp_path, address):
    code, out = home_run(folder, tmp_path, "lan-http", address=address)
    assert code == 1 and not out.exists()
    with pytest.raises(drop.Refused):
        drop.render({}, address, https="lan-http")


def test_an_unknown_way_to_https_is_refused(folder, tmp_path):
    code, out = home_run(folder, tmp_path, "plain")
    assert code == 1 and not out.exists()


@pytest.mark.parametrize(
    ("address", "home"),
    [
        ("192.168.0.1", True),
        ("10.1.2.3", True),
        ("172.16.0.1", True),
        ("172.31.9.9", True),
        ("169.254.1.1", True),
        ("172.32.0.1", False),
        ("100.64.0.1", False),
        ("127.0.0.1", False),
        ("203.0.113.5", False),
        ("lineup.local", False),
    ],
)
def test_plain_http_is_for_a_home_networks_address_only(address, home):
    """The same list as deploy/install.sh's home_network (tests/test_deploy.py)."""
    assert drop.on_home_network(address) is home


def test_tailscales_status_is_read_for_the_command():
    status = {
        "BackendState": "Running",
        "Self": {"DNSName": "lineup.example-tailnet.ts.net."},
        "CertDomains": ["lineup.example-tailnet.ts.net"],
    }
    assert drop.tailscale_status(json.dumps(status)) == "Running lineup.example-tailnet.ts.net yes"
    no_certs = {**status, "CertDomains": None}
    assert drop.tailscale_status(json.dumps(no_certs)).endswith(" no")
    login = {"BackendState": "NeedsLogin", "Self": {"DNSName": ""}}
    assert drop.tailscale_status(json.dumps(login)) == "NeedsLogin - no"
    # A name that is not a tailnet's, or words that could reach the shell, never come out.
    odd = {"BackendState": "Running", "Self": {"DNSName": "x;rm -rf /.ts.net."}}
    assert drop.tailscale_status(json.dumps(odd)) == "Running - no"
    for text in ("not json", json.dumps({"BackendState": "Run ning"})):
        with pytest.raises(drop.Refused):
            drop.tailscale_status(text)


def test_a_pairing_link_for_plain_http_is_taken_and_nothing_else_after_it(tmp_path):
    env = tmp_path / ".env"
    env.write_text("AGENT_API_TOKEN=" + "t" * 43 + "\n")
    status = tmp_path / "status"
    status.mkdir()
    link = f"hub://pair?host={HOME}&code=QDR2SZQ73E&scheme=http"
    drop.pair(env, status, opener=FakeMinter({"pair_url": link}), group=os.getgid())
    assert json.loads((status / "pair.json").read_text())["link"] == link
    with pytest.raises(drop.Refused):
        drop.pair(env, status, opener=FakeMinter({"pair_url": link + "&x=1"}), group=os.getgid())


class FakeMinter:
    def __init__(self, answer):
        self.answer = answer
        self.asked = []

    def __call__(self, request, timeout=None):
        self.asked.append((request.full_url, request.headers["Authorization"]))
        return _Ctx(io.BytesIO(json.dumps(self.answer).encode()))


class _Ctx:
    def __init__(self, inner):
        self.inner = inner

    def __enter__(self):
        return self.inner

    def __exit__(self, *exc):
        return False


def test_root_mints_the_pairing_code_and_the_page_gets_only_its_link(tmp_path):
    env = tmp_path / ".env"
    env.write_text("AGENT_API_TOKEN=" + "t" * 43 + "\n")
    status = tmp_path / "status"
    status.mkdir()
    link = f"hub://pair?host={ADDRESS}&code=QDR2SZQ73E"
    minter = FakeMinter(
        {"code": "QDR2SZQ73E", "expires_at": "2026-12-08T10:10:00Z", "pair_url": link}
    )
    group = os.getgid()  # the page's group on a server (10001); a test cannot chown to it
    drop.pair(env, status, opener=minter, group=group)
    shown = json.loads((status / "pair.json").read_text())
    assert shown == {"link": link, "expires_at": "2026-12-08T10:10:00Z"}
    assert "t" * 43 not in (status / "pair.json").read_text()
    assert minter.asked == [(f"{drop.AGENT}/hub/v1/pairing-codes", "Bearer " + "t" * 43)]
    # Not for anyone on the host: root and the page's group only.
    info = (status / "pair.json").stat()
    assert stat.S_IMODE(info.st_mode) == 0o640 and info.st_gid == group
    with pytest.raises(drop.Refused):
        drop.pair(env, status, opener=FakeMinter({"pair_url": "javascript:alert(1)"}), group=group)


def _minting(tmp_path):
    env = tmp_path / ".env"
    env.write_text("AGENT_API_TOKEN=" + "t" * 43 + "\n")
    status = tmp_path / "status"
    status.mkdir()
    marker = status / "applied"
    marker.write_text("2026-12-08T10:00:00Z\n")
    link = f"hub://pair?host={ADDRESS}&code=QDR2SZQ73E"
    return env, status, marker, FakeMinter({"pair_url": link, "expires_at": "x"})


def test_root_mints_only_within_the_pairing_window(tmp_path):
    env, status, marker, minter = _minting(tmp_path)
    taken = marker.stat().st_mtime
    kw = {"opener": minter, "group": os.getgid(), "marker": marker}
    drop.pair(env, status, clock=lambda: taken + drop.PAIRING_WINDOW - 1, **kw)
    with pytest.raises(drop.Refused, match="window is over"):
        drop.pair(env, status, clock=lambda: taken + drop.PAIRING_WINDOW + 1, **kw)
    assert len(minter.asked) == 1  # the agent was not even asked
    marker.unlink()
    with pytest.raises(drop.Refused, match="no answers taken"):
        drop.pair(env, status, **kw)


def test_root_mints_a_few_codes_at_most(tmp_path):
    env, status, marker, minter = _minting(tmp_path)
    kw = {"opener": minter, "group": os.getgid(), "marker": marker}
    for _ in range(drop.MAX_CODES):
        drop.pair(env, status, **kw)
    with pytest.raises(drop.Refused, match="pairing codes made already"):
        drop.pair(env, status, **kw)
    assert len(minter.asked) == drop.MAX_CODES
    with pytest.raises(SystemExit):  # never without root's marker, so never ungated
        drop.main(["pair", "--env", str(env), "--status", str(status)])


def test_the_helper_mints_with_the_window_and_closes_the_page_by_itself():
    helper = (Path(__file__).parent.parent / "deploy" / "lineup").read_text()
    # Every pairing code root mints is held to the window and the cap.
    for line in [ln for ln in helper.split("\n") if "setup_drop.py pair" in ln]:
        follow = helper[helper.index(line) :].split("\n")[1]
        assert '--marker "$STATUS/applied"' in line + follow
    # The window's end closes the page whatever it does: a timer set when answers are taken,
    # and at boot when it already passed; closing stops its container and removes drop/.
    assert "systemd-run" in helper and "--on-active=1800" in helper and "setup-close" in helper
    assert drop.PAIRING_WINDOW == 1800 == web.PAIRING_TTL
    close = helper[helper.index("close_page() {") :].split("\n}\n")[0]
    assert "rm -sf setup" in close and 'rm -rf "$DROP"' in close and "pair-count" in close
    assert 'find "$STATUS/applied" -mmin +30' in helper


# Every character str.splitlines() ends a line on, other than "\n" (and "\r\n").
BREAKS = ["\r", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", " ", " "]


@pytest.mark.parametrize("sep", BREAKS, ids=[f"U+{ord(c):04X}" for c in BREAKS])
def test_no_other_line_break_can_carry_a_second_setting(folder, tmp_path, sep):
    smuggled = GOOD.replace("ASSISTANT_NAME=Jo\n", f"ASSISTANT_NAME=Jo{sep}COMPOSE_FILE=evil.yml\n")
    (folder / "apply.env").write_text(smuggled)
    code, out = run(folder, tmp_path)
    assert code == 1 and not out.exists()
    # Not even inside a value no parser would split on.
    (folder / "apply.env").write_text(GOOD.replace("Jo\n", f"J{sep}o\n"))
    assert run(folder, tmp_path)[0] == 1


@pytest.mark.parametrize("sep", BREAKS, ids=[f"U+{ord(c):04X}" for c in BREAKS])
def test_the_page_and_the_wizard_split_lines_on_newline_only(sep):
    with pytest.raises(web.BadAnswer):
        web.build_env({"assistant_name": f"Jo{sep}COMPOSE_FILE=evil.yml"}, address=ADDRESS)
    text = f"ASSISTANT_NAME=Jo{sep}COMPOSE_FILE=evil.yml\nLLM_MODEL=m\n"
    assert web.wizard.env_lines(text) == [
        f"ASSISTANT_NAME=Jo{sep}COMPOSE_FILE=evil.yml",
        "LLM_MODEL=m",
    ]
    merged = web.wizard.merge_env(text, {"LLM_MODEL": "n"})
    assert merged == f"ASSISTANT_NAME=Jo{sep}COMPOSE_FILE=evil.yml\nLLM_MODEL=n\n"


def test_status_is_for_root_and_the_page_only():
    helper = (Path(__file__).parent.parent / "deploy" / "lineup").read_text()
    assert 'install -d -m 750 -o root -g "$PAGE_UID" "$STATUS"' in helper
    install = (Path(__file__).parent.parent / "deploy" / "install.sh").read_text()
    assert "install -d -m 750 -o root -g 10001 /var/lib/lineup/setup/status" in install
    # The code goes once the page showed it.
    assert 'rm -f "$DROP/pair-seen" "$STATUS/pair.json"' in helper


def test_a_key_set_twice_refuses_the_file(folder, tmp_path):
    (folder / "apply.env").write_text(GOOD + "LLM_MODEL=other\n")
    assert run(folder, tmp_path)[0] == 1


def test_env_is_never_written_through_a_link(folder, tmp_path):
    (folder / "apply.env").write_text(GOOD)
    target = tmp_path / "root-file"
    target.write_text("keep")
    (tmp_path / ".env").symlink_to(target)
    (tmp_path / "..env.new").symlink_to(target)
    assert run(folder, tmp_path)[0] == 0
    assert target.read_text() == "keep"
    assert not (tmp_path / ".env").is_symlink()


def test_the_code_is_shown_only_from_a_plain_file_of_the_page(folder, tmp_path, capsys):
    (folder / "setup-code").write_text("7KQ4M-XH2PT-9WRCA\n")
    assert drop.main(["code", "--drop", str(folder), "--uid", str(UID)]) == 0
    assert capsys.readouterr().out == "7KQ4M-XH2PT-9WRCA\n"
    (folder / "setup-code").unlink()
    (folder / "setup-code").symlink_to(tmp_path / "secret")
    (tmp_path / "secret").write_text("7KQ4M-XH2PT-9WRCA\n")
    assert drop.main(["code", "--drop", str(folder), "--uid", str(UID)]) == 1
    (folder / "setup-code").unlink()
    (folder / "setup-code").write_text("root:x:0:0:root:/root:/bin/sh\n")
    assert drop.main(["code", "--drop", str(folder), "--uid", str(UID)]) == 1


def test_the_page_sends_back_what_root_would_refuse():
    for name in ('Jo "x"', "Jo $HOME", "Jo `id`", "Jo #1", "'Jo", "Jo\\x"):
        with pytest.raises(web.BadAnswer):
            web.build_env({"assistant_name": name}, address=ADDRESS)
