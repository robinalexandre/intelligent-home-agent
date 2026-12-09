"""The hub's optional features (docs/hub-api.md §2.5): the one list, GET /about, the
switches of GET /features and PUT /features/{name}, kept in features.json."""

import json
import logging
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lineup_agent import (
    feature_groups,
    hub_assistant,
    hub_autonomy,
    hub_dev,
    hub_dreams,
    hub_features,
    hub_followups,
    hub_github,
    hub_guides,
    hub_kb,
    hub_location,
    hub_mail,
    hub_mail_automations,
    hub_meals,
    hub_notes,
    hub_overview,
    hub_portrait,
    hub_sentinel,
    hub_sessions,
    hub_webhook,
    main,
)
from lineup_agent.config import Settings, get_settings
from lineup_agent.conversations import Conversation
from lineup_agent.hub import ROUTE
from lineup_agent.hub_features import BY_NAME, FEATURES, feature_of, with_choices
from lineup_agent.meals import MealStore
from lineup_agent.tools import ToolContext, ToolRegistry, build_meal_tools
from tests.test_hub_guides import AGENT_TOKEN, BASE, _pair, assert_error

MEAL = {"date": "2026-11-25", "time": "12:40", "moment": "lunch", "text": "4 eggs"}


@pytest.fixture
def env(monkeypatch, tmp_path):
    for name in ("GITHUB_TOKEN", "ANTHROPIC_API_KEY", "NTFY_URL", "HA_TOKEN", "NOTES_REPO"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AGENT_API_TOKEN", AGENT_TOKEN)
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("HUB_ENABLED", "true")
    monkeypatch.setenv("HUB_DIR", str(tmp_path / "hub"))
    monkeypatch.setenv("GUIDES_ENABLED", "false")
    monkeypatch.setenv("GUIDES_DIR", str(tmp_path / "guides"))
    monkeypatch.setenv("MEALS_ENABLED", "true")
    monkeypatch.setenv("MEALS_DIR", str(tmp_path / "meals"))
    monkeypatch.setenv("MEALS_AUTO_ESTIMATE", "false")
    monkeypatch.setenv("STANDING_APPROVALS", "true")
    monkeypatch.setenv("TIMEZONE", "Europe/Paris")
    monkeypatch.setenv("PUBLIC_URL", "https://agent.example.com")
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def _app(test_client: TestClient) -> TestClient:
    test_client.headers["Authorization"] = f"Bearer {_pair(test_client)}"
    return test_client


@pytest.fixture
def app(env):
    with TestClient(main.app) as test_client:
        yield _app(test_client)


def about(client) -> list[str]:
    return client.get(f"{BASE}/about").json()["features"]


def features(client, **headers) -> dict[str, dict]:
    answer = client.get(f"{BASE}/features", headers=headers)
    assert answer.status_code == 200, answer.text
    return {f["name"]: f for f in answer.json()["features"]}


def switch(client, name: str, on: bool) -> dict:
    answer = client.put(f"{BASE}/features/{name}", json={"on": on})
    assert answer.status_code == 200, answer.text
    return answer.json()["feature"]


# --- The list ----------------------------------------------------------------------------


def test_every_feature_has_a_unique_name_and_every_language():
    names = [name for feature in FEATURES for name in feature.names]
    assert len(names) == len(set(names))
    assert not set(names) & hub_features.CORE
    for feature in FEATURES:
        for words in (feature.label, feature.needs, feature.about):
            assert set(words) == {"en", "fr", "es", "zh"}, feature.name
        assert re.fullmatch(r"[a-z][a-z_]*", feature.name)


def test_every_feature_says_what_it_does_in_one_short_line():
    """Each row of the app's list gets its own line, never one shared sentence."""
    for language in ("en", "fr", "es", "zh"):
        lines = [feature.about[language] for feature in FEATURES]
        assert len(lines) == len(set(lines))
        for feature, line in zip(FEATURES, lines, strict=True):
            assert line.endswith((".", "。")) and len(line) <= 90, (feature.name, line)


def test_every_name_the_server_can_list_is_in_the_list():
    known = {name for feature in FEATURES for name in feature.names}
    assert known >= {
        "push",
        "reminders",
        "handoffs",
        "tasks",
        "requests",
        "jobs",
        "handoff_signing",
        "kb",
        "knowledge",
        "guides",
        "meals",
        "location",
        "sessions",
        "dev",
        "autonomy",
        "followups",
        "sentinel",
        "portrait",
        "dreams",
    }


def test_the_assistants_own_features_are_listed_for_their_switch():
    own = {f.name for f in FEATURES if not f.in_app}
    assert BY_NAME["dreams"].in_app and BY_NAME["dreams"].runs is not None
    assert own >= {
        "foresight",
        "memory_notes",
        "workouts",
        "investments",
        "car",
        "cameras",
        "router",
        "voice_replies",
        "browser",
    }
    for feature in FEATURES:
        assert feature.in_app or not feature.paths
        for key in feature.off or {}:
            assert key in Settings.model_fields, key
        # One the app may switch says what turning it off sets; one it only shows, not yet.
        if not feature.in_app and feature.field is None and feature.switch:
            assert feature.off, feature.name


def test_an_assistants_feature_turned_off_is_off_at_startup(env, monkeypatch):
    monkeypatch.setenv("CAR_PROVIDER", "audi")
    monkeypatch.setenv("CAR_VIN", "WAUZZZ0000000000")
    monkeypatch.setenv("CAR_REFRESH_TOKEN", "token")
    monkeypatch.setenv("DREAMS_ENABLED", "true")
    hub = env / "hub"
    hub.mkdir()
    (hub / "features.json").write_text(json.dumps({"car": False, "dreams": False}))
    started = with_choices(Settings())
    assert not started.car_enabled and started.dreams_enabled is False
    assert Settings().car_enabled
    # Turned on again, .env applies.
    (hub / "features.json").write_text(json.dumps({"car": True}))
    assert with_choices(Settings()).car_enabled


def test_an_assistants_feature_switches_for_the_next_start(app):
    state = features(app)
    assert state["dreams"]["on"] is False and state["dreams"]["switchable"] is True
    assert state["car"]["switchable"] is False and "CAR_PROVIDER" in state["car"]["missing"]
    on = switch(app, "dreams", True)
    assert on["on"] is True and on["served"] is False and on["restart_needed"] is True
    assert "dreams" not in about(app)
    off = switch(app, "dreams", False)
    assert off["restart_needed"] is False


def test_the_app_switches_the_boolean_settings_and_hides_the_others():
    fields = {f.name: f.field for f in FEATURES}
    assert fields["meals"] == "meals_enabled"
    assert fields["guides"] == "guides_enabled"
    assert fields["autonomy"] == "standing_approvals"
    assert fields["followups"] == "follow_ups"
    assert fields["sentinel"] == "sentinel"
    assert fields["location"] == "location_enabled"
    assert fields["sessions"] == "hub_sessions"
    assert fields["dev"] == "hub_dev"
    assert fields["reminders"] is None and fields["kb"] is None and fields["push"] is None


def test_requests_name_every_chat_they_are_served_with():
    """The app's chat alone serves them (hub_assistant.open_assistant): its setting says so,
    and is no boolean, so the app's switch hides requests without turning the chat off."""
    requests = BY_NAME["requests"]
    assert requests.setting == "HUB_CHAT, WAHA_URL or TELEGRAM_BOT_TOKEN"
    assert requests.field is None
    assert "HUB_CHAT" in requests.needs["en"] and "HUB_CHAT" in requests.needs["fr"]


@pytest.mark.parametrize(
    ("module", "owners"),
    [
        (hub_meals, {"meals"}),
        (hub_location, {"location"}),
        (hub_sessions, {"sessions"}),
        (hub_dev, {"dev"}),
        (hub_github, {"dev"}),
        (hub_webhook, {"dev"}),
        (hub_guides, {"guides"}),
        (hub_kb, {"kb"}),
        (hub_autonomy, {"autonomy"}),
        (hub_mail, {"mail_folders"}),
        (hub_mail_automations, {"mail_automations"}),
        (hub_followups, {"followups"}),
        (hub_sentinel, {"sentinel"}),
        (hub_portrait, {"portrait"}),
        (hub_dreams, {"dreams"}),
        (hub_notes, {"reminders", "handoffs", "tasks", "handoff_signing"}),
        (hub_assistant, {"requests", "jobs"}),
    ],
)
def test_every_route_of_a_feature_module_belongs_to_its_feature(module, owners):
    for route in module.router.routes:
        path = re.sub(r"\{\w+\}", "x", route.path).removeprefix(ROUTE)
        feature = feature_of(path)
        assert feature is not None and feature.name in owners, path


def test_a_coding_jobs_route_inside_a_handoff_belongs_to_the_jobs():
    assert feature_of("/handoffs/h1/assistant").name == "jobs"
    assert feature_of("/handoffs/h1/scope").name == "jobs"
    assert feature_of("/handoffs/h1").name == "handoffs"
    assert feature_of("/handoffsx") is None
    assert feature_of("/settings") is None and feature_of("/features/meals") is None


def test_the_choices_replace_the_boolean_settings_at_startup(env):
    hub = env / "hub"
    hub.mkdir()
    (hub / "features.json").write_text(
        json.dumps({"meals": False, "guides": True, "kb": False, "nope": True, "tasks": "x"})
    )
    settings = with_choices(Settings())
    assert settings.meals_enabled is False and settings.guides_enabled is True
    assert Settings().meals_enabled is True


def test_without_the_hub_the_choices_change_nothing(env, monkeypatch):
    monkeypatch.setenv("HUB_ENABLED", "false")
    hub = env / "hub"
    hub.mkdir()
    (hub / "features.json").write_text(json.dumps({"meals": False}))
    assert with_choices(Settings()).meals_enabled is True


def test_an_unreadable_choice_file_falls_back_on_the_settings(env, caplog):
    hub = env / "hub"
    hub.mkdir()
    (hub / "features.json").write_text("{not json")
    with caplog.at_level(logging.WARNING):
        assert with_choices(Settings()).meals_enabled is True
    assert "unreadable" in caplog.text


# --- GET /about and GET /features --------------------------------------------------------


def test_the_about_lists_what_runs_and_is_on(app):
    listed = about(app)
    assert {"devices", "settings", "meals", "autonomy"} <= set(listed)
    assert "guides" not in listed and "kb" not in listed


def test_the_features_say_on_switchable_and_what_is_missing(app):
    state = features(app)
    assert list(state) == [f.name for f in FEATURES]
    assert state["meals"] == {
        "configure": None,
        "not_in_app": None,
        "server_add": None,
        "name": "meals",
        "label": "Food journal",
        "setting": "MEALS_ENABLED",
        "on": True,
        "default": True,
        "served": True,
        "switchable": True,
        "missing": None,
        "restart_needed": False,
        "set_in": "app",
        "description": "Meals noted with a photo or a few words, and the day's totals.",
        "group": "health_outdoors",
        "group_label": "Health, sport, outdoors",
        "doc": "meals.md",
    }
    assert state["guides"]["on"] is False and state["guides"]["switchable"] is True
    assert state["kb"]["switchable"] is False and "KB_URL" in state["kb"]["missing"]
    assert state["reminders"]["switchable"] is False
    assert "NOTES_REPO" in state["reminders"]["missing"]
    assert state["push"]["switchable"] is False
    # Follow-ups are on by default, but need a mailbox one may write to and a chat.
    assert state["followups"]["on"] is False and state["followups"]["missing"]


def test_the_features_say_where_each_is_switched_and_where_it_belongs(app):
    """The app groups the list like the setup and never mistakes a feature it cannot switch
    for one still to set up: ``set_in`` says where its switch is."""
    state = features(app)
    assert state["push"]["set_in"] == "device"
    assert state["handoff_signing"]["set_in"] == "server"
    shown = {f.name for f in FEATURES if not f.switch and not f.per_device}
    # Only what the server alone may turn on; the rest of the setup is switched here.
    assert shown == {"handoff_signing"}
    assert {state[name]["set_in"] for name in shown} == {"server"}
    assert {"telegram", "connectors", "drives"} <= {f.name for f in FEATURES if f.switch}
    assert {f["set_in"] for name, f in state.items() if name not in {"push", *shown}} == {"app"}
    assert [f["name"] for f in state.values() if f["group"] is None] == []
    assert state["reminders"]["group"] == "work_code" and state["reminders"]["doc"] == "tasks.md"
    assert state["chat"]["group"] == state["requests"]["group"] == "talk"
    assert len({f["description"] for f in state.values()}) == len(state)


def test_the_features_speak_the_callers_language(app):
    state = features(app, **{"Accept-Language": "fr-FR,fr;q=0.9"})
    assert state["meals"]["label"] == "Journal alimentaire"
    assert state["meals"]["group_label"] == "Santé, sport, dehors"
    assert state["meals"]["description"].startswith("Tes repas")
    assert "assistant de configuration" in state["kb"]["missing"]
    answer = app.get(f"{BASE}/features?lang=fr", headers={"Accept-Language": "en"})
    assert answer.json()["features"][0]["label"] == "Notifications"
    listed = {f["name"]: f for f in answer.json()["features"]}
    assert listed["meals"]["label"] == "Journal alimentaire"


@pytest.mark.parametrize(
    ("accepted", "language"), [("es-ES,es;q=0.9", "es"), ("zh-Hans-CN", "zh"), ("de-DE", "en")]
)
def test_spanish_and_chinese_callers_get_their_words_and_others_english(app, accepted, language):
    meals = next(f for f in FEATURES if f.name == "meals")
    state = features(app, **{"Accept-Language": accepted})
    assert state["meals"]["label"] == meals.label[language]
    assert state["meals"]["description"] == meals.about[language]


@pytest.mark.parametrize(
    ("method", "path"), [("GET", f"{BASE}/features"), ("PUT", f"{BASE}/features/meals")]
)
def test_the_switches_need_an_app_token(env, method, path):
    with TestClient(main.app) as client:
        assert_error(client.request(method, path, json={"on": False}), 401, "unauthorized")
        uploader = {"Authorization": f"Bearer {_pair(client, 'uploader')}"}
        answer = client.request(method, path, json={"on": False}, headers=uploader)
        assert_error(answer, 403, "forbidden")


# --- PUT /features/{name} ----------------------------------------------------------------


def test_turning_a_feature_off_hides_it_and_keeps_its_data(app, caplog):
    made = app.post(f"{BASE}/meals", json=MEAL)
    assert made.status_code == 201, made.text
    assert app.app.state.agent.tools.get("add_meal") is not None
    with caplog.at_level(logging.INFO):
        off = switch(app, "meals", False)
    assert off["on"] is False and off["served"] is False
    # The assistant's own tools for meals stay until the next start.
    assert off["restart_needed"] is True
    assert "meals" not in about(app)
    assert_error(app.get(f"{BASE}/meals?date=2026-11-25"), 404, "not_found")
    assert_error(app.post(f"{BASE}/meals", json=MEAL), 404, "not_found")
    assert re.search(r"Hub feature meals turned off by d_[0-9a-f]{8}", caplog.text)
    on = switch(app, "meals", True)
    assert on["on"] is True and on["served"] is True and on["restart_needed"] is False
    assert "meals" in about(app)
    meals = app.get(f"{BASE}/meals?date=2026-11-25").json()["meals"]
    assert [m["text"] for m in meals] == ["4 eggs"]


NOW = datetime(2026, 12, 9, 9, 0, tzinfo=UTC)


def _ran_before(env, meals: dict | None = None, choices: dict | None = None) -> None:
    """A hub that ran before the journal was opt-in: its store, and maybe meals and choices."""
    (env / "hub").mkdir(parents=True, exist_ok=True)
    (env / "hub" / "hub.sqlite").write_bytes(b"")
    if meals is not None:
        (env / "meals").mkdir(parents=True, exist_ok=True)
        (env / "meals" / "meals.json").write_text(json.dumps(meals))
    if choices is not None:
        (env / "hub" / "features.json").write_text(json.dumps(choices))


def _meal(day: str, created: str) -> dict:
    return {**MEAL, "id": "a1b2c3d4e5f6", "date": day, "created_at": created, "estimate": None}


def test_the_food_journal_is_off_for_a_new_setup():
    assert Settings.model_fields["meals_enabled"].default is False
    item = next(i for g in feature_groups.GROUPS for i in g.items if i.key == "meals")
    assert item.default is False
    assert BY_NAME["meals"].label["fr"] == "Journal alimentaire"


def test_a_new_hub_keeps_what_its_setup_chose(env):
    # MEALS_ENABLED from the setup, nothing noted yet: the journal stays on, at every start.
    assert hub_features.opt_in_meals(Settings(), NOW) is None
    assert (env / "hub" / hub_features.OPT_IN_FILE).exists()
    _ran_before(env)
    assert hub_features.opt_in_meals(Settings(), NOW) is None
    assert not (env / "hub" / "features.json").exists()
    assert with_choices(Settings()).meals_enabled is True


def test_a_hub_with_meals_noted_this_month_keeps_the_journal(env):
    _ran_before(env, {"a1b2c3d4e5f6": _meal("2026-11-20", "2026-11-20T12:00:00+00:00")})
    assert hub_features.opt_in_meals(Settings(), NOW) is True
    saved = json.loads((env / "hub" / "features.json").read_text())
    assert saved["meals"] is True and saved["updated_by"] == hub_features.OPT_IN_BY
    assert with_choices(Settings()).meals_enabled is True


def test_a_hub_with_no_recent_meal_turns_the_journal_off_once(env, caplog):
    _ran_before(
        env,
        {"a1b2c3d4e5f6": _meal("2026-10-01", "2026-10-01T12:00:00+00:00")},
        {"guides": True},
    )
    with caplog.at_level(logging.INFO):
        assert hub_features.opt_in_meals(Settings(), NOW) is False
    assert "Food journal turned off" in caplog.text
    saved = json.loads((env / "hub" / "features.json").read_text())
    assert saved["meals"] is False and saved["guides"] is True
    assert with_choices(Settings()).meals_enabled is False
    # Turned on again from the app, it stays on whatever is noted.
    hub_features.FeatureSwitches(env / "hub" / "features.json", Settings()).set(
        "meals", True, "d_1"
    )
    assert hub_features.opt_in_meals(Settings(), NOW) is None
    assert with_choices(Settings()).meals_enabled is True


def test_the_opt_in_never_overrides_a_switch_nor_an_unreadable_file(env):
    _ran_before(env, choices={"meals": True})
    assert hub_features.opt_in_meals(Settings(), NOW) is None
    assert json.loads((env / "hub" / "features.json").read_text()) == {"meals": True}
    (env / "hub" / hub_features.OPT_IN_FILE).unlink()
    (env / "hub" / "features.json").write_text("{not json")
    assert hub_features.opt_in_meals(Settings(), NOW) is None
    assert not (env / "hub" / hub_features.OPT_IN_FILE).exists()


async def test_meals_told_to_the_assistant_keep_the_journal(env):
    _ran_before(env)
    registry = ToolRegistry()
    store = MealStore(Path(Settings().meals_path))
    registry.extend(build_meal_tools(store, "https://agent.example.com", "UTC"))
    told = {"date": "2026-12-08", "moment": "dinner", "time": "20:00", "text": "Pasta"}
    added = await registry.run("add_meal", told, ToolContext(Conversation(id="t", turn=1)))
    assert added["result"] == "added"
    assert hub_features.opt_in_meals(Settings(), NOW) is True


def test_a_journal_off_at_startup_has_no_card_no_advice_and_no_tools(env):
    _ran_before(env)
    get_settings.cache_clear()
    with TestClient(main.app) as client:
        client = _app(client)
        assert client.app.state.settings.meals_enabled is False
        assert client.app.state.meals is None and client.app.state.hub_push.meals is None
        assert client.app.state.agent.tools.get("add_meal") is None
        assert "meals" not in about(client)
        assert client.get(f"{BASE}/overview").json()["today"]["meals"] is None
        state = features(client)["meals"]
        assert state["on"] is False and state["switchable"] is True
        # On again from Features: the card and the journal come back.
        switch(client, "meals", True)
        assert client.get(f"{BASE}/overview").json()["today"]["meals"] is not None


def test_a_journal_turned_off_leaves_the_overview_and_the_pushes_at_once(app):
    assert app.get(f"{BASE}/overview").json()["today"]["meals"] is not None
    switch(app, "meals", False)
    assert app.get(f"{BASE}/overview").json()["today"]["meals"] is None
    assert app.app.state.hub_push.meals is None
    switch(app, "meals", True)
    assert app.app.state.hub_push.meals is app.app.state.meals


def test_the_choice_is_kept_in_the_hub_folder_and_survives_a_restart(env):
    with TestClient(main.app) as client:
        switch(_app(client), "meals", False)
    saved = json.loads((env / "hub" / "features.json").read_text())
    assert saved["meals"] is False and saved["updated_by"].startswith("d_")
    assert (env / "hub" / "features.json").stat().st_mode & 0o777 == 0o600
    get_settings.cache_clear()
    with TestClient(main.app) as client:
        client = _app(client)
        assert client.app.state.settings.meals_enabled is False
        assert client.app.state.agent.tools.get("add_meal") is None
        assert "meals" not in about(client)
        state = features(client)["meals"]
        assert state["on"] is False and state["default"] is True and state["switchable"]
        # Back on: the app gets its journal at once, the assistant at the next start.
        on = switch(client, "meals", True)
        assert on["served"] is True and on["restart_needed"] is True
        assert "meals" in about(client)
        assert client.get(f"{BASE}/meals?date=2026-11-25").status_code == 200


def test_a_feature_off_in_the_settings_starts_from_the_app(app):
    assert_error(app.get(f"{BASE}/guides"), 404, "not_found")
    on = switch(app, "guides", True)
    assert on["on"] is True and on["served"] is True and on["restart_needed"] is True
    assert "guides" in about(app)
    assert app.get(f"{BASE}/guides").status_code == 200


def test_standing_approvals_stop_applying_at_once(app):
    registry = app.app.state.agent.tools
    granted = registry.autonomy
    assert granted is not None
    off = switch(app, "autonomy", False)
    assert off["restart_needed"] is False and registry.autonomy is None
    assert_error(app.get(f"{BASE}/autonomy"), 404, "not_found")
    switch(app, "autonomy", True)
    assert registry.autonomy is granted
    assert app.get(f"{BASE}/autonomy").status_code == 200


def test_a_feature_not_set_up_cannot_be_turned_on(app):
    body = assert_error(app.put(f"{BASE}/features/kb", json={"on": True}), 409, "not_set_up")
    assert "KB_URL" in body["missing"]
    assert BY_NAME["kb"].field is None


def test_push_is_set_on_each_device(app):
    assert_error(app.put(f"{BASE}/features/push", json={"on": False}), 400, "bad_request")


def test_handoff_signing_is_set_on_the_server_only(app, env):
    body = assert_error(
        app.put(f"{BASE}/features/handoff_signing", json={"on": True}), 400, "bad_request"
    )
    assert "HUB_SIGNING" in body["detail"]
    state = features(app)["handoff_signing"]
    assert state["switchable"] is False and state["on"] is False
    assert feature_of("/handoffs/h1/launch").name == "handoff_signing"
    assert feature_of("/handoff-key").name == "handoff_signing"
    # Even written by hand, features.json neither turns it on nor hides it.
    (env / "hub" / "features.json").write_text(json.dumps({"handoff_signing": True}))
    assert with_choices(Settings()).hub_signing is False


def test_the_list_shows_everything_the_setup_offers():
    """Every item of the setup (feature_groups.ITEMS) has its row in the app's list, so a
    user finds there whatever they could have turned on at setup."""
    from lineup_agent import feature_groups

    for item in feature_groups.ITEMS.values():
        assert item.hub, f"{item.key}: add a Feature to hub_features.FEATURES"


def test_what_the_setup_offers_is_switched_and_configured_here(app, monkeypatch):
    monkeypatch.setenv("NTFY_URL", "https://ntfy.example.com/topic")
    monkeypatch.setenv("WEB_PAGES_ENABLED", "false")
    get_settings.cache_clear()
    app.app.state.settings = get_settings()
    app.app.state.hub_switches.env = get_settings()
    state = features(app)
    assert state["ntfy"]["on"] is True and state["ntfy"]["missing"] is None
    assert state["ntfy"]["switchable"] is True and state["ntfy"]["set_in"] == "app"
    assert state["ntfy"]["group"] == "talk"
    assert state["ntfy"]["configure"]["configured"] is True
    assert state["ntfy"]["configure"]["test"] is True
    assert state["web_pages"]["on"] is False and state["web_pages"]["missing"] is None
    assert state["web_pages"]["switchable"] is True and state["web_pages"]["configure"] is None
    assert state["connectors"]["on"] is False and "MCP_SERVERS" in state["connectors"]["missing"]
    assert state["connectors"]["configure"]["configured"] is False
    assert state["connectors"]["configure"]["what"].startswith("The service's MCP server")
    assert state["connectors"]["group"] == "money" and state["connectors"]["doc"] == "connectors.md"
    assert state["telegram"]["missing"] and state["home_devices"]["group"] == "home_car"
    # Turned off, ntfy waits for the next start and blanks NTFY_URL then.
    assert switch(app, "ntfy", False)["restart_needed"] is True
    assert with_choices(get_settings()).ntfy_url is None
    # Nothing of the assistant alone is listed by GET /about: the app's screens are unchanged.
    assert not {"ntfy", "web_pages", "connectors", "telegram"} & set(about(app))


def test_what_only_the_server_decides_says_why(app):
    state = features(app)
    assert state["handoff_signing"]["switchable"] is False
    assert "lost phone" in state["handoff_signing"]["not_in_app"]
    assert "compose/kb.yml" in state["kb"]["not_in_app"]
    assert state["meals"]["not_in_app"] is None
    body = assert_error(
        app.put(f"{BASE}/features/handoff_signing", json={"on": True}), 400, "bad_request"
    )
    assert "on the server (HUB_SIGNING)" in body["detail"]
    french = app.put(
        f"{BASE}/features/handoff_signing", json={"on": True}, headers={"Accept-Language": "fr"}
    ).json()
    assert french["detail"].startswith("Passations qui se lancent seules se règle sur le serveur")


def test_every_feature_and_every_setup_item_is_turned_on_from_the_app_or_says_why():
    """What the user asked: everything the setup offers is turned on and set from the app,
    with a key where one is needed; what cannot be says why, in every language."""
    from lineup_agent import feature_groups, feature_settings

    def from_app(feature) -> bool:
        return (
            feature.switch
            or feature.per_device
            or feature.name in feature_settings.CONFIGS
            or bool(feature.via)
        )

    for feature in FEATURES:
        assert from_app(feature) or feature.not_in_app, feature.name
        if feature.not_in_app:
            assert set(feature.not_in_app) == {"en", "fr", "es", "zh"}, feature.name
        for name in feature.via:
            assert from_app(BY_NAME[name]), (feature.name, name)
        # A feature switched only once set up has a sheet to set it up, or says why not.
        if feature.switch and feature.field is None and not feature.via and not feature.service:
            assert feature.name in feature_settings.CONFIGS or feature.not_in_app, feature.name
    for item in feature_groups.ITEMS.values():
        hub = [BY_NAME[name] for name in item.hub]
        assert any(from_app(f) or f.not_in_app for f in hub), item.key
    for name, config in feature_settings.CONFIGS.items():
        assert name in BY_NAME, name
        for words in (config.what, *(f.label for f in config.fields)):
            assert set(words) == {"en", "fr", "es", "zh"}, name


def test_the_overview_is_always_on_with_the_hub(app):
    # Today is built from what the features on serve: no switch, never gated.
    assert "overview" in hub_features.CORE and "overview" in about(app)
    assert "overview" not in features(app)
    assert_error(app.put(f"{BASE}/features/overview", json={"on": False}), 404, "not_found")
    for route in hub_overview.router.routes:
        assert feature_of(route.path.removeprefix(ROUTE)) is None


def test_a_switch_checks_its_name_and_body(app):
    assert_error(app.put(f"{BASE}/features/nope", json={"on": True}), 404, "not_found")
    assert_error(app.put(f"{BASE}/features/meals", json={}), 422, "invalid", "on")
    assert_error(app.put(f"{BASE}/features/meals", json={"on": "yes"}), 422, "invalid", "on")


def test_a_name_no_feature_claims_is_listed_as_it_runs(app):
    app.app.state.hub_features.add("telescope")
    assert "telescope" in about(app)


def test_the_web_app_name_of_the_knowledge_map_follows_its_feature(app, monkeypatch):
    app.app.state.hub_features.update({"kb", "knowledge"})
    assert {"kb", "knowledge"} <= set(about(app))
    switch(app, "kb", False)
    assert not {"kb", "knowledge"} & set(about(app))
