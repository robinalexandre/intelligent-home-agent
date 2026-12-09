"""Pro or Perso (hub_space.py, docs/hub-api.md §3): the user's rule set, its settings route
and where it is kept."""

import json
from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from lineup_agent.hub import install
from lineup_agent.hub_space import (
    KINDS,
    SpaceSettings,
    in_scope,
    note_space,
    repo_key,
    router,
    space_of,
)
from lineup_agent.hub_store import HubStore

BASE = "/hub/v1"
NOW = datetime(2026, 11, 26, 9, 0, tzinfo=UTC)


# --- The rule ----------------------------------------------------------------------------


@pytest.mark.parametrize("kind", sorted(KINDS - {"note"}))
def test_with_an_empty_rule_set_everything_is_perso(kind):
    assert space_of(kind, {"group": "work", "where": "repo", "machine": "mac"}) == "perso"


def test_a_notes_own_space_wins_over_every_rule():
    assert space_of("reminder", {"space": "Pro "}) == "pro"
    assert space_of("handoff", {"space": "perso"}, pro_kinds=["handoff"]) == "perso"
    assert space_of("task", {"space": "elsewhere"}) == "perso"


def test_a_kind_the_user_made_pro_is_pro():
    assert space_of("handoff", {}, pro_kinds=["handoff", "session"]) == "pro"
    assert space_of("session", {}, pro_kinds=["handoff", "session"]) == "pro"
    assert space_of("meal", {}, pro_kinds=["handoff", "session"]) == "perso"


def test_a_reminder_in_a_pro_group_is_pro_case_and_spacing_aside():
    groups = ["Example  Corp"]
    assert space_of("reminder", {"group": "example corp"}, groups) == "pro"
    assert space_of("reminder", {"group": "none"}, groups) == "perso"
    assert space_of("reminder", {"group": "Other"}, groups) == "perso"
    # The group rule is the reminders' only: a handoff's group says nothing.
    assert space_of("handoff", {"group": "example corp"}, groups) == "perso"


def test_a_knowledge_note_follows_its_topics_and_its_name():
    pro, perso = ["clients", "home-lab"], ["cooking"]
    assert note_space({"topics": ["clients"]}, pro, perso) == "pro"
    assert note_space({"name": "notes on the home lab setup"}, pro, perso) == "pro"
    assert note_space({"topics": ["cooking"], "name": "clients dinner"}, pro, perso) == "pro"
    assert note_space({"topics": ["cooking"]}, pro, perso) == "perso"
    assert note_space({"topics": ["cooking", "clients"]}, pro, perso) == "pro"
    assert note_space({"topics": ["travel"]}, pro, perso) == "perso"
    assert note_space({"extra": {"space": "perso"}, "topics": ["clients"]}, pro, perso) == "perso"
    assert space_of("note", {"topics": ["clients"]}, pro_topics=pro, perso_topics=perso) == "pro"
    assert space_of("note", {}, pro_kinds=["note"]) == "pro"


def test_a_reminder_naming_its_folder_or_computer_is_pro_only_when_turned_on():
    assert space_of("reminder", {"where": "~/dev/site"}) == "perso"
    assert space_of("reminder", {"where": "~/dev/site"}, work_fields=True) == "pro"
    assert space_of("reminder", {"machine": "office-pc"}, work_fields=True) == "pro"
    assert space_of("reminder", {"where": "none", "machine": ""}, work_fields=True) == "perso"
    assert space_of("reminder", {"where": "x", "space": "perso"}, work_fields=True) == "perso"
    assert space_of("handoff", {"where": "~/dev/site"}, work_fields=True) == "perso"


def test_a_note_under_a_pro_root_is_pro_unless_it_says_otherwise():
    roots = ["memory-repos"]
    assert note_space({"root": "memory-repos", "topics": ["cooking"]}, [], ["cooking"]) == "perso"
    assert note_space({"root": "memory-repos"}, [], [], roots) == "pro"
    assert note_space({"root": "knowledge"}, [], [], roots) == "perso"
    mine = {"root": "memory-repos", "extra": {"space": "perso"}}
    assert note_space(mine, [], [], roots) == "perso"
    assert space_of("note", {"root": "memory-repos"}, pro_roots=roots) == "pro"


def test_the_server_rules_reach_the_rule_set(tmp_path):
    rules = SpaceSettings(
        tmp_path / "settings.json",
        "UTC",
        kb_pro_roots=[" memory-repos ", "memory-repos"],
        reminder_work_fields=True,
    )
    assert rules.kb_pro_roots == ["memory-repos"]
    assert rules.space("reminder", {"machine": "office-pc"}) == "pro"
    plain = SpaceSettings(tmp_path / "other.json", "UTC")
    assert plain.space("reminder", {"machine": "office-pc"}) == "perso"
    assert rules.rev() != plain.rev()
    assert "kb_pro_roots" not in rules.as_json()


CONFIDENTIAL = {
    "pro_hosts": ["git.example.com"],
    "pro_repos": ["example-corp/billing"],
    "pro_machines": ["work-laptop"],
}


@pytest.mark.parametrize(
    ("kind", "item"),
    [
        ("pr", {"url": "https://git.example.com/team/app/pull/4"}),
        ("pr", {"url": "https://ssh.git.example.com/team/app/pull/4"}),
        ("build", {"url": "https://github.com/example-corp/billing/actions/runs/9"}),
        ("reminder", {"title": "Answer", "body": "See git.example.com/team/app/-/issues/2"}),
        ("handoff", {"repo": "Example-Corp/Billing", "title": "Fix the export"}),
        ("handoff", {"title": "Pick it up", "from": "Work-Laptop"}),
        ("task", {"for": "work-laptop"}),
        ("chat", {"body": "Cloned git@git.example.com:team/app.git"}),
    ],
)
def test_an_item_naming_a_confidential_host_repo_or_computer_is_pro(kind, item):
    assert space_of(kind, item, **CONFIDENTIAL) == "pro"
    assert space_of(kind, item) == "perso"


@pytest.mark.parametrize(
    "item",
    [
        {"url": "https://example.com/git.example.community"},
        {"url": "https://notgit.example.com/x/pull/1"},
        {"repo": "example-corp/billing-docs"},
        {"repo": "other/example-corp/billings"},
        {"body": "lunch with the work-laptop crowd"},
        {"space": "perso", "url": "https://git.example.com/a/b/pull/1"},
    ],
)
def test_a_near_miss_or_the_notes_own_space_stays_perso(item):
    assert space_of("handoff", item, **CONFIDENTIAL) == "perso"


def test_the_confidential_names_are_compared_in_one_form(tmp_path):
    rules = SpaceSettings(
        tmp_path / "settings.json",
        "UTC",
        pro_hosts=["https://www.Git.Example.com:8443/path", ""],
        pro_repos=["https://github.com/Example-Corp/Billing.git"],
        pro_machines=[" Work-Laptop "],
    )
    assert rules.confidential() == {
        "pro_hosts": ["git.example.com"],
        "pro_repos": ["example-corp/billing"],
        "pro_machines": ["work-laptop"],
    }
    assert rules.space("pr", {"url": "https://git.example.com/a/b/pull/1"}) == "pro"


@pytest.mark.parametrize(
    ("typed", "named"),
    [
        (
            "https://dev.azure.com/example-org/billing/_git/app",
            "https://example-org.visualstudio.com/billing/_git/app/pullrequest/12",
        ),
        ("billing/_git/app", "git@ssh.dev.azure.com:v3/example-org/billing/app"),
        ("example-org/billing/app", "https://dev.azure.com/example-org/billing/_git/app"),
        (
            "https://gitlab.example.com/group/sub/app.git",
            "https://gitlab.example.com/group/sub/app/-/merge_requests/3",
        ),
        (
            "https://github.com/Example-Corp/Billing",
            "https://github.com/example-corp/billing/pull/4",
        ),
        ("example-corp/billing.git", "git@github.com:example-corp/billing.git"),
    ],
)
def test_a_repository_is_read_from_its_address_as_its_forge_lays_it_out(typed, named):
    assert space_of("pr", {"url": named}, pro_repos=[typed]) == "pro"


@pytest.mark.parametrize(
    "named",
    [
        "https://dev.azure.com/example-org/billing/_git/app-docs/pullrequest/1",
        "https://github.com/example-corp/app/pull/4",
        "https://github.com/someone/billing/pull/4",
    ],
)
def test_another_repository_of_the_same_forge_stays_perso(named):
    typed = "https://dev.azure.com/example-org/billing/_git/app"
    assert space_of("pr", {"url": named}, pro_repos=[typed]) == "perso"


def test_every_text_inside_the_item_is_read():
    item = {
        "url": "https://github.com/a/b/pull/1",
        "seen": {"checks": [{"link": "https://ci.git.example.com/9"}]},
    }
    assert space_of("pr", item, pro_hosts=["git.example.com"]) == "pro"


def test_a_name_kept_by_the_first_rule_set_still_matches(tmp_path, caplog):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"pro_repos": ["_git/app", "Example-Org/Billing/App"]}))
    with caplog.at_level("WARNING"):
        rules = SpaceSettings(path, "UTC")
    assert rules.confidential()["pro_repos"] == ["_git/app", "billing/app"]
    assert "'_git/app'" in caplog.text and "no layout" in caplog.text
    url = "https://dev.azure.com/example-org/billing/_git/app/pullrequest/3"
    assert rules.space("pr", {"url": url}) == "pro"
    assert rules.space("pr", {"url": url.replace("/app/", "/app-docs/")}) == "perso"
    assert repo_key("") == "" and repo_key("_git") == "_git"


@pytest.mark.parametrize(
    "text",
    [
        "Merged dev.azure.com/example-org/billing/_git/app/pullrequest/3.",
        "See `https://dev.azure.com/example-org/billing/_git/app`!",
        "In billing/_git/app, the export failed.",
        "Clone (git@ssh.dev.azure.com:v3/example-org/billing/app);",
        "Space in the project: https://dev.azure.com/example-org/Billing%20Team/_git/app",
    ],
)
def test_azure_devops_names_are_found_however_they_are_written(text):
    repos = ["https://dev.azure.com/example-org/billing/_git/app", "billing team/app"]
    assert space_of("chat", {"body": text}, pro_repos=repos) == "pro"


def test_a_crafted_address_never_breaks_the_rule():
    item = {"body": "http://[::1 and https://[zz]:99999/a/b/pull/1 then git.example.com"}
    assert space_of("chat", item, pro_repos=["a/b"], pro_hosts=["git.example.com"]) == "pro"
    # The address cannot be read, but the plain-text scan still finds the name in it.
    assert space_of("chat", {"body": "http://[::1/x/y"}, pro_repos=["x/y"]) == "pro"
    assert space_of("chat", {"body": "http://[::1/x/y"}, pro_repos=["o/z"]) == "perso"


def test_the_rule_refuses_what_it_cannot_judge():
    with pytest.raises(ValueError):
        space_of("pizza", {})
    with pytest.raises(TypeError):
        space_of("reminder", {}, "work")


def test_a_scope_holds_its_space_or_both():
    assert in_scope("pro", "all") and in_scope("pro", "pro") and not in_scope("pro", "perso")


# --- The rule set's store ----------------------------------------------------------------


def test_the_settings_seed_the_rule_set_until_the_app_writes_it(tmp_path):
    path = tmp_path / "settings.json"
    seeded = SpaceSettings(
        path,
        "Europe/Paris",
        pro_groups=[" work ", "Work", ""],
        pro_kinds=["handoff", "pizza"],
        kb_pro_topics=["Clients"],
        now=lambda: NOW,
    )
    assert seeded.pro_groups() == ["work"]
    assert seeded.pro_kinds() == ["handoff"]
    assert seeded.kb_topics() == (["clients"], [])
    assert seeded.space("handoff", {}) == "pro"
    seeded.update({"pro_kinds": []}, "d_1")
    saved = json.loads(path.read_text())
    assert saved["pro_kinds"] == [] and "pro_groups" not in saved
    assert saved["updated_by"] == "d_1" and saved["updated_at"] == "2026-11-26T09:00:00Z"
    # After a restart: what the app wrote stays, what it did not follows the settings.
    again = SpaceSettings(path, "Europe/Paris", pro_groups=["side"], pro_kinds=["handoff"])
    assert again.pro_kinds() == [] and again.pro_groups() == ["side"]


def test_an_unreadable_file_is_kept_aside_by_the_next_write(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{not json")
    rules = SpaceSettings(path, "UTC", pro_groups=["work"])
    assert rules.pro_groups() == ["work"]
    rules.update({"pro_groups": ["clients"]}, "d_1")
    assert (tmp_path / "settings.json.broken").read_text() == "{not json"
    assert json.loads(path.read_text())["pro_groups"] == ["clients"]


def test_the_rev_moves_with_the_rule_set(tmp_path):
    rules = SpaceSettings(tmp_path / "settings.json", "UTC")
    before = rules.rev()
    rules.update({"kb_perso_topics": ["cooking"]}, "d_1")
    assert rules.rev() != before


# --- GET and PUT /settings ---------------------------------------------------------------


@pytest.fixture
def app(tmp_path):
    app = FastAPI()
    install(app)
    app.include_router(router)
    app.state.hub = HubStore(tmp_path / "hub.sqlite")
    app.state.hub_space = SpaceSettings(
        tmp_path / "settings.json", "Europe/Paris", pro_groups=["work"]
    )
    yield app
    app.state.hub.close()


def paired(app, kind="app") -> dict[str, str]:
    store: HubStore = app.state.hub
    code = store.mint_code(kind, None, "agent").code
    _, token = store.pair(code, None, "ios", None, None, "iPhone")
    return {"Authorization": f"Bearer {token}"}


def test_the_app_reads_the_rule_set(app):
    client = TestClient(app)
    answer = client.get(f"{BASE}/settings", headers=paired(app))
    assert answer.json() == {
        "pro_groups": ["work"],
        "pro_kinds": [],
        "kb_pro_topics": [],
        "kb_perso_topics": [],
        "pro_hosts": [],
        "pro_repos": [],
        "pro_machines": [],
        "timezone": "Europe/Paris",
    }


def test_a_write_replaces_the_lists_it_sends_and_keeps_the_others(app):
    client = TestClient(app)
    auth = paired(app)
    body = {"pro_kinds": ["handoff", "handoff"], "kb_pro_topics": [" Clients "]}
    answer = client.put(f"{BASE}/settings", json=body, headers=auth)
    assert answer.status_code == 200
    assert answer.json()["pro_kinds"] == ["handoff"]
    assert answer.json()["kb_pro_topics"] == ["clients"]
    assert answer.json()["pro_groups"] == ["work"]
    sent_back = {**answer.json(), "pro_groups": []}
    assert client.put(f"{BASE}/settings", json=sent_back, headers=auth).json()["pro_groups"] == []


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"pro_groups": "work"}, "pro_groups"),
        ({"pro_groups": [" "]}, "pro_groups"),
        ({"pro_groups": ["x" * 81]}, "pro_groups"),
        ({"pro_groups": [f"g{n}" for n in range(51)]}, "pro_groups"),
        ({"pro_kinds": ["pizza"]}, "pro_kinds"),
        ({"pro_kinds": "handoff"}, "pro_kinds"),
        ({"kb_pro_topics": [3]}, "kb_pro_topics"),
        ({"kb_perso_topics": ["x" * 61]}, "kb_perso_topics"),
        ({"pro_hosts": "git.example.com"}, "pro_hosts"),
        ({"pro_hosts": ["https://"]}, "pro_hosts"),
        ({"pro_repos": [7]}, "pro_repos"),
        ({"pro_machines": [f"m{n}" for n in range(51)]}, "pro_machines"),
        ({"timezone": "UTC"}, "timezone"),
    ],
)
def test_a_write_the_rule_set_cannot_hold_is_refused(app, body, field):
    answer = TestClient(app).put(f"{BASE}/settings", json=body, headers=paired(app))
    assert answer.status_code == 422
    assert answer.json()["field"] == field
    assert app.state.hub_space.pro_groups() == ["work"]


def test_the_settings_are_for_paired_apps_only(app):
    client = TestClient(app)
    assert client.get(f"{BASE}/settings").status_code == 401
    assert client.get(f"{BASE}/settings", headers=paired(app, "uploader")).status_code == 403
