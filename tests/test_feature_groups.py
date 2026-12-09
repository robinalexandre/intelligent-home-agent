"""The setup's ten groups (lineup_agent.feature_groups): every optional feature of the hub in
exactly one, every category of the site's catalogue in one, what each item writes a real
setting; and GET /hub/v1/to-connect, what was chosen at setup and is still to connect."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lineup_agent import feature_groups, main
from lineup_agent.config import Settings, get_settings
from lineup_agent.feature_groups import BUILT_IN, GROUPS, ITEMS
from lineup_agent.hub_features import FEATURES
from tests.test_hub_guides import AGENT_TOKEN, BASE, _pair, assert_error

ROOT = Path(__file__).resolve().parent.parent


def categories(page: str) -> list[str]:
    text = (ROOT / "docs" / page).read_text()
    return re.findall(r"^<!-- category: ([a-z][a-z0-9-]*)", text, flags=re.M)


def test_every_hub_feature_belongs_to_exactly_one_group_and_one_item():
    owners: dict[str, list[str]] = {}
    for group in GROUPS:
        for item in group.items:
            for name in item.hub:
                owners.setdefault(name, []).append(f"{group.key}/{item.key}")
    assert set(owners) == {feature.name for feature in FEATURES}
    assert {name: where for name, where in owners.items() if len(where) > 1} == {}


@pytest.mark.parametrize("page", ["features.md", "features.fr.md"])
def test_every_category_of_the_catalogue_maps_to_one_group(page):
    found = categories(page)
    assert len(found) == 18
    mapped = [c for group in GROUPS for c in group.categories]
    assert len(mapped) == len(set(mapped))
    assert sorted([*mapped, *BUILT_IN]) == sorted(found)


def test_ten_groups_of_items_with_their_words_and_real_settings():
    assert len(GROUPS) == 10
    keys = [item.key for group in GROUPS for item in group.items]
    assert len(keys) == len(set(keys)) == len(ITEMS)
    fields = set(Settings.model_fields)
    for group in GROUPS:
        assert set(group.label) == {"en", "fr", "es", "zh"} and group.emoji
    for item in ITEMS.values():
        assert re.fullmatch(r"[a-z][a-z_]*", item.key)
        assert set(item.label) == {"en", "fr", "es", "zh"}
        assert set(item.requires) <= set(ITEMS) and item.key not in item.requires
        for name in (*item.on, *item.off, *item.connect):
            assert name.lower() in fields, (item.key, name)
        # One that needs nothing to connect turns something on (a setting or a Compose
        # file), or is on by default.
        turns_on = item.on or item.off or item.compose
        assert item.connect or turns_on or item.fixed or item.requires, item.key
        assert item.compose is None or (ROOT / "compose" / f"{item.compose}.yml").is_file()
        assert (ROOT / "docs" / item.doc).is_file(), item.doc
    # The page's defaults need no secret: Next everywhere gives a working install.
    assert not [key for key in feature_groups.defaults() if ITEMS[key].connect]


def test_requirements_come_along_and_the_wanted_list_keeps_known_items_once():
    assert feature_groups.with_requirements(["leaving_home"]) == [
        "leaving_home",
        "location",
        "departure",
    ]
    assert feature_groups.wanted("mail, nope,mail,dreams,calendar") == ["mail", "calendar"]


def test_connected_reads_text_and_settings_alike():
    mail = ITEMS["mail"]
    assert not feature_groups.connected(mail, {"MAIL_ACCOUNTS": ""}.get)
    assert feature_groups.connected(mail, {"MAIL_ACCOUNTS": "[{}]"}.get)
    calendar = ITEMS["calendar"]
    assert not feature_groups.connected(calendar, {"CALDAV_URL": "off"}.get)
    assert feature_groups.connected(calendar, {"CALDAV_URL": "https://dav.example.com"}.get)
    assert not feature_groups.connected(mail, lambda _name: [])


def test_the_app_s_notifications_are_on_by_default_with_nothing_to_connect():
    push = ITEMS["push"]
    assert push.default and not push.connect
    # Turned off on the setup page, pushes stay off even without a key of their own.
    assert push.off == {"HUB_PUSH": "off"}


# --- GET /hub/v1/to-connect ----------------------------------------------------------------


@pytest.fixture
def env(monkeypatch, tmp_path):
    for name in ("GITHUB_TOKEN", "ANTHROPIC_API_KEY", "NTFY_URL", "HA_TOKEN", "NOTES_REPO"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AGENT_API_TOKEN", AGENT_TOKEN)
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("HUB_ENABLED", "true")
    monkeypatch.setenv("HUB_DIR", str(tmp_path / "hub"))
    monkeypatch.setenv("PUBLIC_URL", "https://agent.example.com")
    monkeypatch.setenv("WANTED_FEATURES", "mail,telegram,investments,unknown")
    # Telegram was connected since the setup.
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setenv("TELEGRAM_CHAT_IDS", "42")
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def test_the_app_reads_what_is_still_to_connect_in_its_language(env):
    with TestClient(main.app) as client:
        client.headers["Authorization"] = f"Bearer {_pair(client)}"
        answer = client.get(f"{BASE}/to-connect?lang=fr")
        assert answer.status_code == 200, answer.text
        body = answer.json()
    assert body["count"] == 2
    assert [item["key"] for item in body["items"]] == ["mail", "investments"]
    mail = body["items"][0]
    assert mail == {
        "key": "mail",
        "label": "Mails, nouveaux mails et relances",
        "group": "mail_calendar",
        "group_label": "Mails et agenda",
        "wizard": "mail",
        "doc": "mail-calendar.md",
    }


def test_nothing_chosen_nothing_to_connect(env, monkeypatch):
    monkeypatch.delenv("WANTED_FEATURES")
    get_settings.cache_clear()
    with TestClient(main.app) as client:
        client.headers["Authorization"] = f"Bearer {_pair(client)}"
        assert client.get(f"{BASE}/to-connect").json() == {"count": 0, "items": []}


def test_the_list_needs_an_app_token(env):
    with TestClient(main.app) as client:
        assert_error(client.get(f"{BASE}/to-connect"), 401, "unauthorized")
