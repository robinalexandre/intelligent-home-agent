"""The hub's guides and workout logs (docs/hub-api.md §9.1, §9.4), through the real app."""

import gzip
import json
import re
import time
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from lineup_agent import hub_guides, main
from lineup_agent.config import get_settings
from lineup_agent.guides import GuideError, GuideStore, validate_guide, validate_log
from lineup_agent.hub_guides import instant_out, invalid_from, zone_name

AGENT_TOKEN = "secret-token"
BASE = "/hub/v1"

WORKOUT = {
    "kind": "workout",
    "title": "Upper body programme",
    "sessions": [
        {
            "name": "Session A",
            "circuits": [
                {
                    "name": "Circuit A",
                    "rounds": 3,
                    "exercises": [
                        {"name": "Push-ups", "reps": 12},
                        {"name": "Plank", "duration": 40, "image": ""},
                    ],
                }
            ],
        }
    ],
}
RECIPE = {
    "kind": "recipe",
    "title": "Sunday batch cooking",
    "duration_minutes": 60,
    "steps": ["Preheat the oven.", {"text": "Cook the rice.", "timer": 660}],
}
LOG = {
    "source": "timer",
    "session": "Session A",
    "started_at": "2026-11-26T02:00:00Z",
    "finished_at": "2026-11-26T02:40:00Z",
    "duration_seconds": 2400,
    "completed": True,
    "feeling": 4,
    "notes": "Good session.",
    "circuits": [
        {
            "name": "Circuit A",
            "rounds_done": 3,
            "rounds_planned": 3,
            "exercises": [
                {
                    "name": "Push-ups",
                    "reps": "12",
                    "load": "",
                    "done": True,
                    "efforts": [{"round": 1, "rpe": 7, "note": "easy"}],
                }
            ],
        }
    ],
}


def _png() -> bytes:
    out = BytesIO()
    Image.new("RGB", (40, 30), "blue").save(out, "PNG")
    return out.getvalue()


def _nested(depth: int) -> str:
    return "[" * depth + "]" * depth


@pytest.fixture
def env(monkeypatch, tmp_path):
    for name in ("GITHUB_TOKEN", "ANTHROPIC_API_KEY", "NTFY_URL", "HA_TOKEN", "NOTES_REPO"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AGENT_API_TOKEN", AGENT_TOKEN)
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("HUB_ENABLED", "true")
    monkeypatch.setenv("HUB_DIR", str(tmp_path / "hub"))
    monkeypatch.setenv("GUIDES_ENABLED", "true")
    monkeypatch.setenv("GUIDES_DIR", str(tmp_path / "guides"))
    monkeypatch.setenv("TIMEZONE", "Europe/Paris")
    monkeypatch.setenv("PUBLIC_URL", "https://agent.example.com")
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


@pytest.fixture
def client(env):
    with TestClient(main.app) as test_client:
        yield test_client


def _pair(client, kind="app") -> str:
    code = client.post(
        f"{BASE}/pairing-codes",
        json={"kind": kind},
        headers={"Authorization": f"Bearer {AGENT_TOKEN}"},
    ).json()["code"]
    platform = "ios" if kind == "app" else "macos"
    answer = client.post(f"{BASE}/devices/pair", json={"code": code, "platform": platform})
    assert answer.status_code == 201, answer.text
    return answer.json()["token"]


@pytest.fixture
def app(client):
    """A client holding an app device's token."""
    client.headers["Authorization"] = f"Bearer {_pair(client)}"
    return client


def tools(client):
    """Where the app keeps the stores the hub serves."""
    return client.app.state


def saved(client, raw=WORKOUT) -> dict:
    guide = validate_guide(raw)
    tools(client).guides.save(guide)
    return guide


def assert_error(answer, status: int, code: str, field: str | None = None) -> dict:
    assert answer.status_code == status, answer.text
    body = answer.json()
    assert body["code"] == code
    assert isinstance(body["detail"], str) and body["detail"]
    assert body.get("field") == field
    assert answer.headers["Cache-Control"] == "no-store"
    return body


# --- Auth --------------------------------------------------------------------------------

SAMPLE_IDS = {
    "guide_id": "upper-body-programme",
    "log_id": "0123456789ab",
    "name": f"{'0' * 64}.png",
}
# Every route of the router, so one added later is checked by itself.
ROUTES = sorted(
    (method, re.sub(r"\{(\w+)\}", lambda m: SAMPLE_IDS[m.group(1)], route.path))
    for route in hub_guides.router.routes
    for method in route.methods
)


def test_the_auth_check_walks_every_route():
    assert len(ROUTES) >= 12
    assert ("GET", f"{BASE}/images/{'0' * 64}.png") in ROUTES


@pytest.mark.parametrize(("method", "path"), ROUTES)
def test_every_route_needs_an_app_token(client, method, path):
    answer = client.request(method, path, json={})
    assert_error(answer, 401, "unauthorized")
    for token in (AGENT_TOKEN, "hub_" + "x" * 43):
        answer = client.request(method, path, json={}, headers={"Authorization": f"Bearer {token}"})
        assert_error(answer, 401, "unauthorized")
    uploader = _pair(client, "uploader")
    answer = client.request(method, path, json={}, headers={"Authorization": f"Bearer {uploader}"})
    assert_error(answer, 403, "forbidden")


def test_an_unconfigured_store_is_not_found(app, monkeypatch):
    monkeypatch.setattr(tools(app), "guides", None)
    assert_error(app.get(f"{BASE}/guides"), 404, "not_found")


def test_the_about_lists_the_guides_when_they_are_on(app, monkeypatch):
    assert "guides" in app.get(f"{BASE}/about").json()["features"]


def test_without_the_setting_there_are_no_guides(env, monkeypatch):
    monkeypatch.setenv("GUIDES_ENABLED", "false")
    get_settings.cache_clear()
    with TestClient(main.app) as client:
        client.headers["Authorization"] = f"Bearer {_pair(client)}"
        assert "guides" not in client.get(f"{BASE}/about").json()["features"]
        assert_error(client.get(f"{BASE}/guides"), 404, "not_found")
        assert client.app.state.agent.tools.get("save_guide") is None


# --- Guides ------------------------------------------------------------------------------


def test_guides_are_listed_newest_first_as_personal_summaries(app):
    saved(app, WORKOUT)
    time.sleep(1.01)
    saved(app, RECIPE)
    answer = app.get(f"{BASE}/guides")
    assert answer.status_code == 200
    guides = answer.json()["guides"]
    assert [g["id"] for g in guides] == ["sunday-batch-cooking", "upper-body-programme"]
    assert guides[0] == {
        "id": "sunday-batch-cooking",
        "kind": "recipe",
        "title": "Sunday batch cooking",
        "description": "",
        "updated_at": guides[0]["updated_at"],
        "steps": 2,
        "duration_minutes": 60,
        "space": "perso",
    }
    assert guides[1]["sessions"] == ["Session A"] and guides[1]["space"] == "perso"
    assert answer.headers["Cache-Control"] == "no-store"
    assert answer.headers["X-Content-Type-Options"] == "nosniff"


def test_an_unchanged_list_answers_304(app):
    saved(app)
    first = app.get(f"{BASE}/guides")
    etag = first.headers["ETag"]
    assert etag.startswith('W/"')
    again = app.get(f"{BASE}/guides", headers={"If-None-Match": etag})
    assert again.status_code == 304 and again.content == b""
    saved(app, RECIPE)
    assert app.get(f"{BASE}/guides", headers={"If-None-Match": etag}).status_code == 200


def test_a_guide_comes_with_its_last_ten_logs(app):
    guide = saved(app)
    for n in range(12):
        app.post(
            f"{BASE}/guides/{guide['id']}/logs",
            json={**LOG, "started_at": f"2026-11-{n + 1:02d}T08:00:00Z"},
        )
    answer = app.get(f"{BASE}/guides/{guide['id']}")
    assert answer.status_code == 200
    body = answer.json()
    assert body["guide"]["title"] == guide["title"] and body["guide"]["space"] == "perso"
    assert body["guide"]["sessions"][0]["circuits"][0]["exercises"][0]["name"] == "Push-ups"
    assert len(body["logs"]) == 10
    assert body["logs"][0]["day"] == "2026-11-12"
    assert {log["space"] for log in body["logs"]} == {"perso"}
    assert_error(app.get(f"{BASE}/guides/nope"), 404, "not_found")


# --- Logging a session -------------------------------------------------------------------


def test_a_logged_session_takes_its_day_in_the_servers_zone(app):
    guide = saved(app)
    answer = app.post(f"{BASE}/guides/{guide['id']}/logs", json=LOG)
    assert answer.status_code == 201, answer.text
    log = answer.json()["log"]
    assert len(log["id"]) == 12
    assert log["guide_id"] == guide["id"] and log["guide_title"] == guide["title"]
    assert log["source"] == "timer" and log["feeling"] == 4 and log["completed"] is True
    assert log["circuits"][0]["exercises"][0]["efforts"] == [{"round": 1, "rpe": 7, "note": "easy"}]
    # 02:00 UTC is 03:00 in Paris.
    assert (log["day"], log["time"]) == ("2026-11-26", "03:00")
    assert log["space"] == "perso" and log["logged_at"]
    assert "tz" not in log and "local_day" not in log


def test_the_phones_zone_and_local_day_and_time_win(app):
    guide = saved(app)
    url = f"{BASE}/guides/{guide['id']}/logs"
    in_new_york = app.post(url, json={**LOG, "tz": "America/New_York"}).json()["log"]
    assert (in_new_york["day"], in_new_york["time"]) == ("2026-11-25", "21:00")
    assert in_new_york["tz"] == "America/New_York"
    told = app.post(
        url, json={**LOG, "tz": "Asia/Tokyo", "local_day": "2026-11-24", "local_time": "07:15"}
    ).json()["log"]
    assert (told["day"], told["time"]) == ("2026-11-24", "07:15")
    period = app.get(f"{BASE}/logs?from=2026-11-24&to=2026-11-25").json()
    assert {log["id"] for log in period["logs"]} == {in_new_york["id"], told["id"]}
    assert "local_day" not in in_new_york and "local_time" not in in_new_york


def test_a_repeated_idempotency_key_logs_the_session_once(app):
    guide = saved(app)
    url = f"{BASE}/guides/{guide['id']}/logs"
    key = {"Idempotency-Key": "4e1f0c8a-7b5d-4b44-9f1e-1d9c2a6b7e30"}
    first = app.post(url, json=LOG, headers=key)
    again = app.post(url, json=LOG, headers=key)
    assert first.status_code == again.status_code == 201
    assert again.json() == first.json()
    assert again.headers["Idempotent-Replayed"] == "true"
    assert len(tools(app).guides.logs(guide["id"])) == 1
    other = app.post(url, json={**LOG, "feeling": 2}, headers=key)
    assert_error(other, 422, "invalid", "Idempotency-Key")


def test_idempotency_keys_belong_to_each_device(app):
    guide = saved(app)
    url = f"{BASE}/guides/{guide['id']}/logs"
    key = {"Idempotency-Key": "same-key"}
    first = app.post(url, json=LOG, headers=key)
    other_device = {**key, "Authorization": f"Bearer {_pair(app)}"}
    second = app.post(url, json=LOG, headers=other_device)
    assert first.json()["log"]["id"] != second.json()["log"]["id"]
    assert "Idempotent-Replayed" not in second.headers


def test_a_retry_after_the_guide_went_still_gets_its_log(app):
    guide = saved(app)
    url = f"{BASE}/guides/{guide['id']}/logs"
    key = {"Idempotency-Key": "retry"}
    first = app.post(url, json=LOG, headers=key)
    store = tools(app).guides
    guides = store.guides()
    del guides[guide["id"]]
    store._write(store._guides_file, guides)
    assert app.post(url, json=LOG, headers=key).json() == first.json()
    assert_error(app.post(url, json=LOG), 404, "not_found")


def test_a_failed_log_is_not_replayed(app):
    guide = saved(app)
    url = f"{BASE}/guides/{guide['id']}/logs"
    key = {"Idempotency-Key": "fix-and-retry"}
    assert app.post(url, json={**LOG, "feeling": 9}, headers=key).status_code == 422
    assert app.post(url, json={**LOG, "feeling": 9}, headers=key).status_code == 422
    assert app.post(f"{BASE}/guides/nope/logs", json=LOG).status_code == 404


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"source": "watch"}, "source"),
        ({"session": 3}, "session"),
        ({"notes": "x" * 2001}, "notes"),
        ({"notes": "x" * 9000}, "notes"),
        ({"notes": ["a"]}, "notes"),
        ({"started_at": "2026-11-26T02:00:00"}, "started_at"),
        ({"started_at": "0001-01-01T00:00:00Z", "tz": "America/New_York"}, "started_at"),
        ({"started_at": "0001-01-01T00:00:00+14:00"}, "started_at"),
        ({"started_at": "9999-12-31T23:59:59Z"}, "started_at"),
        ({"started_at": "1999-12-31T23:59:59Z"}, "started_at"),
        ({"finished_at": "yesterday"}, "finished_at"),
        ({"finished_at": "2101-01-01T00:00:00Z"}, "finished_at"),
        ({"duration_seconds": -1}, "duration_seconds"),
        ({"duration_seconds": "40"}, "duration_seconds"),
        ({"completed": "yes"}, "completed"),
        ({"feeling": 6}, "feeling"),
        ({"feeling": 2.5}, "feeling"),
        ({"tz": "Mars/Olympus_Mons"}, "tz"),
        ({"tz": "../../etc/passwd"}, "tz"),
        ({"tz": "posixrules"}, "tz"),
        ({"tz": "Factory"}, "tz"),
        ({"local_day": "2026-02-30"}, "local_day"),
        ({"local_time": "24:00"}, "local_time"),
        ({"local_time": "7:15"}, "local_time"),
        ({"local_time": "0٣:1٥"}, "local_time"),
        ({"local_day": "٢٠٢٦-11-26"}, "local_day"),
        ({"started_at": None}, "started_at"),
        ({"started_at": ""}, "started_at"),
        ({"session": "", "circuits": []}, "session"),
        ({"session": " ​ ", "circuits": None}, "session"),
        ({"circuits": {"name": "x"}}, "circuits"),
        ({"circuits": [{"name": ["Circuit A"]}]}, "circuits[0].name"),
        (
            {"circuits": [{"exercises": [{"name": "x" * 121}]}]},
            "circuits[0].exercises[0].name",
        ),
        (
            {"circuits": [{"exercises": [{"name": "Push-ups"}, {"load": ["20 kg"]}]}]},
            "circuits[0].exercises[1].load",
        ),
        ({"circuits": [{"exercises": [{"reps": {"n": 12}}]}]}, "circuits[0].exercises[0].reps"),
        ({"circuits": ["x"]}, "circuits[0]"),
        ({"circuits": [{"rounds_done": 51}]}, "circuits[0].rounds_done"),
        ({"circuits": [{"exercises": [{"done": "yes"}]}]}, "circuits[0].exercises[0].done"),
        (
            {"circuits": [{"exercises": [{"efforts": [{"rpe": 11}]}]}]},
            "circuits[0].exercises[0].efforts[0].rpe",
        ),
        (
            {"circuits": [{"exercises": [{"efforts": [{"round": -1}]}]}]},
            "circuits[0].exercises[0].efforts[0].round",
        ),
    ],
)
def test_a_wrong_log_names_its_field(app, change, field):
    guide = saved(app)
    answer = app.post(f"{BASE}/guides/{guide['id']}/logs", json={**LOG, **change})
    assert_error(answer, 422, "invalid", field)
    assert tools(app).guides.logs() == []


def test_a_log_needs_its_start_and_its_session_or_circuits(app):
    guide = saved(app)
    url = f"{BASE}/guides/{guide['id']}/logs"
    assert_error(app.post(url, json={}), 422, "invalid", "started_at")
    assert_error(app.post(url, content=b""), 422, "invalid", "started_at")
    only_start = {"started_at": LOG["started_at"]}
    assert_error(app.post(url, json=only_start), 422, "invalid", "session")
    assert tools(app).guides.logs() == []
    assert app.post(url, json={**LOG, "session": ""}).status_code == 201
    assert app.post(url, json={**LOG, "circuits": []}).status_code == 201


def test_a_partial_change_never_wipes_a_session(app):
    guide = saved(app)
    log = app.post(f"{BASE}/guides/{guide['id']}/logs", json=LOG).json()["log"]
    for partial, field in (
        ({"feeling": 3}, "started_at"),
        ({"started_at": LOG["started_at"], "feeling": 3}, "session"),
    ):
        assert_error(app.put(f"{BASE}/logs/{log['id']}", json=partial), 422, "invalid", field)
    kept = tools(app).guides.get_log(log["id"])
    assert (kept["session"], kept["started_at"], kept["finished_at"]) == (
        "Session A",
        LOG["started_at"],
        LOG["finished_at"],
    )
    assert len(kept["circuits"]) == 1 and kept["feeling"] == 4


@pytest.mark.parametrize(
    ("sent", "kept"),
    [
        ("2026-11-26T02:00:00Z", "2026-11-26T02:00:00Z"),
        ("2026-11-26T03:00:00.123+01:00", "2026-11-26T02:00:00Z"),
        ("2026-11-26T02:00:00.999Z", "2026-11-26T02:00:00Z"),
        ("20261126T020000Z", "2026-11-26T02:00:00Z"),
        ("2026-W48-4T02:00:00+00:00", "2026-11-26T02:00:00Z"),
        ("2026-11-26T02:00:00+00:00:30", "2026-11-26T01:59:30Z"),
    ],
)
def test_an_instant_sent_is_kept_in_the_z_form(app, sent, kept):
    guide = saved(app)
    body = {**LOG, "started_at": sent, "finished_at": sent}
    log = app.post(f"{BASE}/guides/{guide['id']}/logs", json=body).json()["log"]
    assert log["started_at"] == log["finished_at"] == kept
    stored = tools(app).guides.get_log(log["id"])
    assert stored["started_at"] == stored["finished_at"] == kept


def test_a_log_without_an_end_has_a_null_one(app):
    guide = saved(app)
    url = f"{BASE}/guides/{guide['id']}/logs"
    without = {key: value for key, value in LOG.items() if key != "finished_at"}
    for body in ({**LOG, "finished_at": ""}, {**LOG, "finished_at": None}, without):
        assert app.post(url, json=body).json()["log"]["finished_at"] is None


Z_FORM = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")


def test_the_stored_and_the_chats_logs_are_read_in_the_z_form(app):
    guide = saved(app)
    store = tools(app).guides
    # Milliseconds kept, as an older client sent them.
    web = store.add_log(
        validate_log(
            {
                **LOG,
                "started_at": "2026-11-26T02:00:00.123Z",
                "finished_at": "2026-11-26T02:40:00.456Z",
            },
            guide,
        )
    )
    chat_log = {**LOG, "source": "chat", "started_at": "2026-11-25T19:00:00+01:00"}
    chat = store.add_log(validate_log({**chat_log, "finished_at": ""}, guide))
    # Without an offset, an instant is in the server's zone (Paris).
    naive = store.add_log(validate_log({**LOG, "started_at": "2026-11-24T09:00:00"}, guide))
    broken = store.add_log(
        validate_log({**LOG, "started_at": "yesterday", "finished_at": "?"}, guide)
    )
    assert store.get_log(chat["id"])["started_at"] == "2026-11-25T19:00:00+01:00"

    body = app.get(f"{BASE}/logs?from=2026-11-24&to=2026-11-26").json()
    by_id = {log["id"]: log for log in body["logs"]}
    shown = by_id[web["id"]]
    assert (shown["started_at"], shown["finished_at"]) == (
        "2026-11-26T02:00:00Z",
        "2026-11-26T02:40:00Z",
    )
    assert (by_id[chat["id"]]["started_at"], by_id[chat["id"]]["finished_at"]) == (
        "2026-11-25T18:00:00Z",
        None,
    )
    assert by_id[naive["id"]]["started_at"] == "2026-11-24T08:00:00Z"
    assert all(Z_FORM.fullmatch(log["logged_at"]) for log in body["logs"])
    assert Z_FORM.fullmatch(body["latest"]["logged_at"])

    read = app.get(f"{BASE}/logs/{broken['id']}").json()
    assert (read["log"]["started_at"], read["log"]["finished_at"]) == (None, None)
    assert Z_FORM.fullmatch(read["guide"]["created_at"])
    assert Z_FORM.fullmatch(read["guide"]["updated_at"])
    changed = app.put(f"{BASE}/logs/{chat['id']}", json=LOG).json()["log"]
    assert Z_FORM.fullmatch(changed["updated_at"]) and Z_FORM.fullmatch(changed["logged_at"])
    in_guide = app.get(f"{BASE}/guides/{guide['id']}").json()
    starts = [log["started_at"] for log in in_guide["logs"]]
    assert None in starts and all(Z_FORM.fullmatch(s) for s in starts if s is not None)
    assert Z_FORM.fullmatch(in_guide["guide"]["updated_at"])
    assert Z_FORM.fullmatch(app.get(f"{BASE}/guides").json()["guides"][0]["updated_at"])


def test_a_stored_instant_reads_as_the_z_form_or_null():
    assert instant_out("2026-11-26T02:00:00.123456+00:00") == "2026-11-26T02:00:00Z"
    assert instant_out("2026-11-26T09:00:00+09:00") == "2026-11-26T00:00:00Z"
    for unreadable in ("", None, 3, "yesterday", "0001-01-01T00:00:00+14:00"):
        assert instant_out(unreadable) is None


def test_a_deeply_nested_log_is_refused_without_a_crash(app):
    guide = saved(app)
    url = f"{BASE}/guides/{guide['id']}/logs"
    start = f'"started_at": "{LOG["started_at"]}"'
    body = '{"session": "A", ' + start + ', "circuits": ' + _nested(3000) + "}"
    answer = app.post(url, content=body, headers={"Content-Type": "application/json"})
    assert_error(answer, 422, "invalid", "circuits[0]")
    extra = '{"session": "A", ' + start + ', "extra": ' + _nested(3000) + "}"
    answer = app.post(url, content=extra, headers={"Content-Type": "application/json"})
    assert answer.status_code == 201, answer.text


def test_a_log_loses_its_invisible_characters(app):
    guide = saved(app)
    body = {
        **LOG,
        "session": "Session‮ A​ \n  bis",
        "notes": "Line 1\u0000\nLine 2 \U0001f468‍\U0001f469",
    }
    log = app.post(f"{BASE}/guides/{guide['id']}/logs", json=body).json()["log"]
    assert log["session"] == "Session A bis"
    assert log["notes"] == "Line 1\nLine 2 \U0001f468‍\U0001f469"


def test_a_log_body_over_32_kib_is_too_large(app):
    guide = saved(app)
    answer = app.post(f"{BASE}/guides/{guide['id']}/logs", json={**LOG, "x": "a" * 33000})
    assert_error(answer, 413, "too_large")


def test_a_gzipped_log_is_read(app):
    guide = saved(app)
    answer = app.post(
        f"{BASE}/guides/{guide['id']}/logs",
        content=gzip.compress(json.dumps(LOG).encode()),
        headers={"Content-Encoding": "gzip", "Content-Type": "application/json"},
    )
    assert answer.status_code == 201, answer.text


# --- Reading, changing and deleting logs -------------------------------------------------


def test_the_history_of_a_period(app):
    guide = saved(app)
    url = f"{BASE}/guides/{guide['id']}/logs"
    for day in ("2026-11-02", "2026-11-10", "2026-11-11", "2026-11-20"):
        app.post(url, json={**LOG, "started_at": f"{day}T08:00:00Z"})
    answer = app.get(f"{BASE}/logs?from=2026-11-09&to=2026-11-15")
    assert answer.status_code == 200 and answer.headers["ETag"]
    body = answer.json()
    assert (body["from"], body["to"]) == ("2026-11-09", "2026-11-15")
    assert [log["day"] for log in body["logs"]] == ["2026-11-11", "2026-11-10"]
    assert body["latest"]["day"] == "2026-11-20" and body["latest"]["space"] == "perso"
    one_day = app.get(f"{BASE}/logs?to=2026-11-20").json()
    assert one_day["from"] == "2026-11-20" and len(one_day["logs"]) == 1


def test_the_weeks_before_a_period_count_their_sessions(app):
    guide = saved(app)
    url = f"{BASE}/guides/{guide['id']}/logs"
    for day in ("2026-11-02", "2026-11-10", "2026-11-11", "2026-11-20"):
        app.post(url, json={**LOG, "started_at": f"{day}T08:00:00Z"})
    weeks = app.get(f"{BASE}/logs?from=2026-11-09&to=2026-11-15").json()["weeks"]
    # 2 November 2026 is a Monday.
    assert weeks == [{"start": "2026-11-09", "sessions": 2}, {"start": "2026-11-02", "sessions": 1}]


def test_an_empty_history_has_no_latest(app):
    body = app.get(f"{BASE}/logs?to=2026-11-26").json()
    assert body == {
        "from": "2026-11-26",
        "to": "2026-11-26",
        "logs": [],
        "weeks": [],
        "latest": None,
    }


@pytest.mark.parametrize(
    ("query", "field"),
    [
        ("", "to"),
        ("?from=2026-11-01", "to"),
        ("?to=yesterday", "to"),
        ("?from=2026-13-01&to=2026-11-26", "from"),
        ("?from=2026-11-27&to=2026-11-26", "from"),
        ("?from=2026-09-01&to=2026-11-26", "from"),
    ],
)
def test_a_wrong_period_names_its_field(app, query, field):
    assert_error(app.get(f"{BASE}/logs{query}"), 422, "invalid", field)


def test_62_days_is_the_longest_period(app):
    assert app.get(f"{BASE}/logs?from=2026-09-25&to=2026-11-26").status_code == 200


def test_a_log_is_read_with_its_guide(app):
    guide = saved(app)
    log = app.post(f"{BASE}/guides/{guide['id']}/logs", json=LOG).json()["log"]
    answer = app.get(f"{BASE}/logs/{log['id']}")
    body = answer.json()
    assert body["log"]["id"] == log["id"] and body["log"]["space"] == "perso"
    assert body["guide"]["id"] == guide["id"] and body["guide"]["space"] == "perso"
    etag = {"If-None-Match": answer.headers["ETag"]}
    assert app.get(f"{BASE}/logs/{log['id']}", headers=etag).status_code == 304
    app.put(f"{BASE}/logs/{log['id']}", json={**LOG, "feeling": 1})
    assert app.get(f"{BASE}/logs/{log['id']}", headers=etag).status_code == 200
    orphan = tools(app).guides.add_log({"guide_id": "gone", "guide_title": "Old", **LOG})
    assert app.get(f"{BASE}/logs/{orphan['id']}").json()["guide"] is None
    assert_error(app.get(f"{BASE}/logs/0123456789ab"), 404, "not_found")
    assert_error(app.get(f"{BASE}/logs/not-an-id"), 404, "not_found")


def test_changing_a_log_keeps_its_guide_source_and_local_fields(app):
    guide = saved(app)
    url = f"{BASE}/guides/{guide['id']}/logs"
    phone = {"tz": "America/New_York", "local_day": "2026-11-25", "local_time": "21:05"}
    log = app.post(url, json={**LOG, **phone}).json()["log"]
    answer = app.put(
        f"{BASE}/logs/{log['id']}", json={**LOG, "source": "chat", "feeling": 2, "notes": "Hard."}
    )
    assert answer.status_code == 200, answer.text
    changed = answer.json()["log"]
    assert changed["feeling"] == 2 and changed["notes"] == "Hard."
    assert changed["source"] == "timer"
    assert (changed["id"], changed["logged_at"]) == (log["id"], log["logged_at"])
    assert changed["guide_id"] == guide["id"] and changed["updated_at"]
    assert (changed["tz"], changed["day"], changed["time"]) == (
        "America/New_York",
        "2026-11-25",
        "21:05",
    )
    moved = app.put(f"{BASE}/logs/{log['id']}", json={**LOG, "local_time": "20:00"}).json()["log"]
    assert (moved["day"], moved["time"]) == ("2026-11-25", "20:00")
    assert_error(app.put(f"{BASE}/logs/0123456789ab", json=LOG), 404, "not_found")
    assert_error(
        app.put(f"{BASE}/logs/{log['id']}", json={**LOG, "feeling": 8}), 422, "invalid", "feeling"
    )


def _form_edit(store, log_id, body):
    """A change through the store's lenient check, as the chat's tools or a form send it:
    the start rebuilt to the minute, with no local day or time."""
    old = store.get_log(log_id)
    guide = {"id": old["guide_id"], "title": old.get("guide_title", "")}
    return store.update_log(log_id, validate_log(body, guide))


def test_moving_a_hub_log_takes_its_day_from_the_new_start(app):
    guide = saved(app)
    store = tools(app).guides
    phone = {"tz": "Europe/Paris", "local_day": "2026-11-26", "local_time": "03:00"}
    log = app.post(f"{BASE}/guides/{guide['id']}/logs", json={**LOG, **phone}).json()["log"]

    # A form that sends the same start again, rebuilt to the minute.
    same = _form_edit(
        store, log["id"], {**LOG, "started_at": "2026-11-26T02:00:00.000Z", "feeling": 1}
    )
    assert (same["local_day"], same["local_time"]) == ("2026-11-26", "03:00")

    moved = _form_edit(store, log["id"], {**LOG, "started_at": "2026-11-20T07:00:00.000Z"})
    assert (moved["day"], moved["time"], moved["tz"]) == ("2026-11-20", "08:00", "Europe/Paris")
    assert "local_day" not in moved and "local_time" not in moved
    period = app.get(f"{BASE}/logs?from=2026-11-20&to=2026-11-20").json()
    assert [entry["id"] for entry in period["logs"]] == [log["id"]]
    assert app.get(f"{BASE}/logs?from=2026-11-26&to=2026-11-26").json()["logs"] == []

    again = app.put(f"{BASE}/logs/{log['id']}", json={**LOG, **phone}).json()["log"]
    assert (again["day"], again["time"]) == ("2026-11-26", "03:00")
    hub_moved = app.put(
        f"{BASE}/logs/{log['id']}", json={**LOG, "started_at": "2026-11-21T22:30:00Z"}
    ).json()["log"]
    assert (hub_moved["day"], hub_moved["time"], hub_moved["tz"]) == (
        "2026-11-21",
        "23:30",
        "Europe/Paris",
    )
    assert "local_day" not in hub_moved


def test_a_web_edit_from_another_zone_keeps_when_the_session_was(app):
    guide = saved(app)
    store = tools(app).guides
    # Noted in New York at 21:00 (02:00Z); the form shows 2026-11-25 21:00.
    phone = {"tz": "America/New_York", "local_day": "2026-11-25", "local_time": "21:00"}
    log = app.post(f"{BASE}/guides/{guide['id']}/logs", json={**LOG, **phone}).json()["log"]

    # Saved from a browser in Paris, notes changed only: 21:00 there is 20:00Z.
    form = {
        **LOG,
        "started_at": "2026-11-25T20:00:00.000Z",
        "finished_at": "2026-11-25T20:40:00.000Z",
    }
    _form_edit(store, log["id"], {**form, "notes": "Notes only."})
    kept = app.get(f"{BASE}/logs/{log['id']}").json()["log"]
    assert (kept["started_at"], kept["finished_at"]) == (LOG["started_at"], LOG["finished_at"])
    assert (kept["day"], kept["time"], kept["tz"]) == ("2026-11-25", "21:00", "America/New_York")
    assert kept["notes"] == "Notes only."

    # The same form with its time moved to 18:00 in Paris moves the session.
    moved = _form_edit(store, log["id"], {**form, "started_at": "2026-11-25T17:00:00.000Z"})
    assert (moved["day"], moved["time"]) == ("2026-11-25", "12:00")
    assert "local_day" not in moved and moved["tz"] == "America/New_York"


def test_a_phone_change_with_its_own_day_is_not_taken_for_the_form(app):
    guide = saved(app)
    url = f"{BASE}/guides/{guide['id']}/logs"
    phone = {"tz": "America/New_York", "local_day": "2026-11-25", "local_time": "21:00"}
    log = app.post(url, json={**LOG, **phone}).json()["log"]
    # Moved to 21:00 in Paris: read in Paris, the new start shows the old day and time.
    paris = {"tz": "Europe/Paris", "local_day": "2026-11-25", "local_time": "21:00"}
    body = {**LOG, **paris, "started_at": "2026-11-25T20:00:00Z"}
    moved = app.put(f"{BASE}/logs/{log['id']}", json=body).json()["log"]
    assert (moved["started_at"], moved["tz"]) == ("2026-11-25T20:00:00Z", "Europe/Paris")


def test_deleting_a_log(app):
    guide = saved(app)
    log = app.post(f"{BASE}/guides/{guide['id']}/logs", json=LOG).json()["log"]
    answer = app.delete(f"{BASE}/logs/{log['id']}")
    assert answer.status_code == 204 and answer.content == b""
    assert answer.headers["Cache-Control"] == "no-store"
    assert_error(app.delete(f"{BASE}/logs/{log['id']}"), 404, "not_found")
    assert tools(app).guides.logs() == []


# --- Exercise history --------------------------------------------------------------------


def _exercise(name, reps="12", load="", done=True, efforts=()):
    return {"name": name, "reps": reps, "load": load, "done": done, "efforts": list(efforts)}


def _log_with(app, guide, started_at, *circuits, session="Session A", **extra):
    body = {
        **LOG,
        "session": session,
        "started_at": started_at,
        "finished_at": None,
        "circuits": [
            {"name": f"Circuit {n + 1}", "rounds_done": 3, "rounds_planned": 3, "exercises": c}
            for n, c in enumerate(circuits)
        ],
        **extra,
    }
    answer = app.post(f"{BASE}/guides/{guide['id']}/logs", json=body)
    assert answer.status_code == 201, answer.text
    return answer.json()["log"]


def test_an_exercises_history_runs_over_every_log_newest_first(app):
    upper = saved(app)
    legs = saved(app, {**WORKOUT, "title": "Legs programme"})
    oldest = _log_with(
        app,
        upper,
        "2026-11-10T17:00:00Z",
        [_exercise("Push-ups", "10", "", True, [{"round": 1, "rpe": 6}])],
    )
    newest = _log_with(
        app,
        legs,
        "2026-11-24T17:30:00Z",
        [
            _exercise(
                "push-ups ",
                "12",
                "5 kg vest",
                True,
                [{"round": 1, "rpe": 7, "note": "Tight"}, {"round": 2, "rpe": 9}],
            ),
            _exercise("Goblet squat", "12", "16 kg"),
        ],
        session="Session B",
    )
    middle = _log_with(app, upper, "2026-11-17T17:00:00Z", [_exercise("PUSH-UPS", "8", "", False)])
    _log_with(app, upper, "2026-11-20T17:00:00Z", [_exercise("Plank", "40 s")])

    answer = app.get(f"{BASE}/exercises/history", params={"name": "  Push-ups "})
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["name"] == "Push-ups"
    assert [e["log_id"] for e in body["entries"]] == [newest["id"], middle["id"], oldest["id"]]
    assert body["entries"][0] == {
        "log_id": newest["id"],
        "day": "2026-11-24",
        "session": "Session B",
        "reps": "12",
        "load": "5 kg vest",
        "done": True,
        "efforts": [
            {"round": 1, "rpe": 7, "note": "Tight"},
            {"round": 2, "rpe": 9, "note": ""},
        ],
    }
    assert body["entries"][1]["done"] is False and body["entries"][1]["efforts"] == []
    assert answer.headers["ETag"] and answer.headers["Cache-Control"] == "no-store"
    unchanged = app.get(
        f"{BASE}/exercises/history",
        params={"name": "Push-ups"},
        headers={"If-None-Match": answer.headers["ETag"]},
    )
    assert unchanged.status_code == 304


def test_an_exercises_history_can_keep_to_one_guide_and_a_count(app):
    upper = saved(app)
    legs = saved(app, {**WORKOUT, "title": "Legs programme"})
    for day in range(1, 6):
        _log_with(app, upper, f"2026-11-0{day}T08:00:00Z", [_exercise("Push-ups", str(day))])
    _log_with(app, legs, "2026-11-09T08:00:00Z", [_exercise("Push-ups", "20")])

    url = f"{BASE}/exercises/history"
    reps = [e["reps"] for e in app.get(url, params={"name": "Push-ups"}).json()["entries"]]
    assert reps == ["20", "5", "4", "3", "2", "1"]
    of_upper = app.get(url, params={"name": "Push-ups", "guide_id": upper["id"], "limit": 2}).json()
    assert [e["reps"] for e in of_upper["entries"]] == ["5", "4"]
    gone = app.get(url, params={"name": "Push-ups", "guide_id": "deleted-programme"}).json()
    assert gone["entries"] == []
    assert len(app.get(url, params={"name": "Push-ups", "limit": 200}).json()["entries"]) == 6


def test_the_default_history_holds_twenty_entries(app):
    guide = saved(app)
    for n in range(23):
        _log_with(app, guide, f"2026-10-{n + 1:02d}T08:00:00Z", [_exercise("Push-ups", str(n))])
    entries = app.get(f"{BASE}/exercises/history", params={"name": "Push-ups"}).json()["entries"]
    assert len(entries) == 20 and entries[0]["reps"] == "22"


def test_an_exercise_done_in_two_circuits_is_two_entries(app):
    guide = saved(app)
    log = _log_with(
        app,
        guide,
        "2026-11-24T08:00:00Z",
        [_exercise("Push-ups", "12")],
        [_exercise("Plank", "40 s"), _exercise("Push-ups", "8")],
    )
    entries = app.get(f"{BASE}/exercises/history", params={"name": "push-ups"}).json()["entries"]
    assert [(e["log_id"], e["reps"]) for e in entries] == [(log["id"], "12"), (log["id"], "8")]
    one = app.get(f"{BASE}/exercises/history", params={"name": "push-ups", "limit": 1}).json()
    assert [e["reps"] for e in one["entries"]] == ["12"]


def test_an_exercises_history_shows_each_log_on_the_phones_day(app):
    guide = saved(app)
    _log_with(app, guide, "2026-11-25T23:30:00Z", [_exercise("Push-ups")], tz="Asia/Tokyo")
    entries = app.get(f"{BASE}/exercises/history", params={"name": "Push-ups"}).json()["entries"]
    assert entries[0]["day"] == "2026-11-26"


def test_an_unknown_exercise_has_an_empty_history(app):
    guide = saved(app)
    _log_with(app, guide, "2026-11-24T08:00:00Z", [_exercise("Push-ups")])
    body = app.get(f"{BASE}/exercises/history", params={"name": "Pull-ups"}).json()
    assert body == {"name": "Pull-ups", "entries": []}


def test_an_exercises_history_reads_what_older_versions_stored(app):
    store = tools(app).guides
    guide = saved(app)
    log = store.add_log(validate_log({**LOG, "circuits": []}, guide))
    for started_at in ("2026-11-20T08:00:00Z", "2026-11-21T08:00:00Z"):
        store.add_log(validate_log({**LOG, "started_at": started_at, "circuits": []}, guide))
    raw = json.loads((store.directory / "logs.json").read_text())
    by_id = {entry["id"]: entry for entry in raw}
    by_id[log["id"]]["circuits"] = [
        "not a circuit",
        {"name": "Number", "exercises": 3},
        {"name": "Old", "exercises": [{"name": "Push-ups"}, {"reps": "3"}, "x"]},
        {
            "name": "Figures",
            "exercises": [
                {"name": "Push-ups", "reps": 12, "load": 5.5, "efforts": 4},
                {
                    "name": "Push-ups",
                    "reps": ["12"],
                    "load": True,
                    "efforts": [{"round": "1", "rpe": True, "note": 3}, "x"],
                },
            ],
        },
    ]
    by_id[log["id"]]["session"] = 7
    others = [entry for entry in raw if entry["id"] != log["id"]]
    others[0]["circuits"] = 7
    others[1]["circuits"] = {"exercises": [{"name": "Push-ups"}]}
    (store.directory / "logs.json").write_text(json.dumps(raw))
    answer = app.get(f"{BASE}/exercises/history", params={"name": "Push-ups"})
    assert answer.status_code == 200, answer.text
    same = {"log_id": log["id"], "day": log["day"], "session": "7", "done": True}
    assert answer.json()["entries"] == [
        {**same, "reps": "", "load": "", "efforts": []},
        {**same, "reps": "12", "load": "5.5", "efforts": []},
        {
            **same,
            "reps": "",
            "load": "",
            "efforts": [{"round": None, "rpe": None, "note": "3"}],
        },
    ]


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({}, "name"),
        ({"name": ""}, "name"),
        ({"name": " ​ "}, "name"),
        ({"name": "x" * 121}, "name"),
        ({"name": "Push-ups", "guide_id": "Upper Programme"}, "guide_id"),
        ({"name": "Push-ups", "guide_id": "../logs"}, "guide_id"),
        ({"name": "Push-ups", "limit": "0"}, "limit"),
        ({"name": "Push-ups", "limit": "201"}, "limit"),
        ({"name": "Push-ups", "limit": "-3"}, "limit"),
        ({"name": "Push-ups", "limit": "ten"}, "limit"),
        ({"name": "Push-ups", "limit": "２"}, "limit"),
        ({"name": "Push-ups", "limit": "2.5"}, "limit"),
        ({"name": "Push-ups", "limit": "02"}, "limit"),
        ({"name": "Push-ups", "limit": "9" * 5000}, "limit"),
    ],
)
def test_a_wrong_history_query_names_its_field(app, params, field):
    assert_error(app.get(f"{BASE}/exercises/history", params=params), 422, "invalid", field)


def test_the_history_needs_the_guides(app, monkeypatch):
    monkeypatch.setattr(tools(app), "guides", None)
    assert_error(app.get(f"{BASE}/exercises/history?name=Push-ups"), 404, "not_found")


# --- Images ------------------------------------------------------------------------------


def test_a_guide_image_is_served_to_the_app_and_cached_for_good(app):
    name = tools(app).guides.keep_image(_png(), "image/png").removeprefix("images/")
    answer = app.get(f"{BASE}/images/{name}")
    assert answer.status_code == 200 and answer.content == _png()
    assert answer.headers["Content-Type"] == "image/png"
    assert answer.headers["Cache-Control"] == "private, max-age=31536000, immutable"
    assert answer.headers["ETag"] == f'"{name.removesuffix(".png")}"'
    assert answer.headers["X-Content-Type-Options"] == "nosniff"
    assert answer.headers["Referrer-Policy"] == "no-referrer"
    again = app.get(f"{BASE}/images/{name}", headers={"If-None-Match": answer.headers["ETag"]})
    assert again.status_code == 304 and again.content == b""
    for wrong in (f"{'0' * 64}.png", f"{name[:-4]}.exe"):
        assert_error(app.get(f"{BASE}/images/{wrong}"), 404, "not_found")
    # An encoded slash reaches no route; the store refuses any name that is not a hash.
    assert app.get(f"{BASE}/images/..%2Fguides.json").status_code == 404
    store = tools(app).guides
    for wrong in ("../guides.json", "../logs.json", f"{name}\n", f"../images/{name}"):
        assert store.image(wrong) is None


# --- Helpers -----------------------------------------------------------------------------


def test_a_stores_message_names_its_field():
    cases = {
        "time must be HH:MM.": "time",
        "circuits[0].exercises[2].name is required.": "circuits[0].exercises[2].name",
        "The app holds 200 guides at most.": None,
    }
    for message, field in cases.items():
        error = invalid_from(GuideError(message))
        assert (error.status, error.code, error.field, error.detail) == (
            422,
            "invalid",
            field,
            message,
        )


def test_a_zone_is_an_iana_name():
    for name in ("Europe/Paris", "UTC", "America/Argentina/Buenos_Aires", "Etc/GMT+5"):
        assert zone_name(name) == name
    wrong = ("", "Paris", "Europe/Nowhere", "/etc/localtime", "Europe/../UTC", 3, None)
    for name in (*wrong, "posixrules", "Factory", "localtime", "europe/paris", "EUROPE/PARIS"):
        with pytest.raises(Exception, match="IANA"):
            zone_name(name)


def test_the_store_shows_a_log_on_the_phones_day(tmp_path):
    store = GuideStore(tmp_path, timezone="Europe/Paris")
    base = {"guide_id": "g", "guide_title": "G", "started_at": "2026-11-26T02:00:00Z"}
    plain = store.add_log(dict(base))
    assert (plain["day"], plain["time"]) == ("2026-11-26", "03:00")
    zoned = store.add_log({**base, "tz": "America/Los_Angeles"})
    assert (zoned["day"], zoned["time"]) == ("2026-11-25", "18:00")
    told = store.add_log({**base, "local_day": "2026-11-20", "local_time": "06:00"})
    assert (told["day"], told["time"]) == ("2026-11-20", "06:00")
    broken = store.add_log({**base, "tz": "Not/AZone"})
    assert (broken["day"], broken["time"]) == ("2026-11-26", "03:00")
    assert [log["id"] for log in store.logs_between("2026-11-20", "2026-11-20")] == [told["id"]]


def test_the_store_keeps_a_logs_local_fields_when_it_is_changed(tmp_path):
    store = GuideStore(tmp_path, timezone="Europe/Paris")
    log = store.add_log(
        {"guide_id": "g", "tz": "Asia/Tokyo", "local_day": "2026-11-20", "local_time": "06:00"}
    )
    kept = store.update_log(log["id"], {"guide_id": "g", "feeling": 3})
    assert (kept["tz"], kept["local_day"], kept["local_time"]) == (
        "Asia/Tokyo",
        "2026-11-20",
        "06:00",
    )
    moved = store.update_log(log["id"], {"guide_id": "g", "local_day": "2026-11-21"})
    assert (moved["local_day"], moved["local_time"]) == ("2026-11-21", "06:00")
    started = store.update_log(log["id"], {"guide_id": "g", "started_at": "2026-11-22T00:30:00Z"})
    assert "local_day" not in started and "local_time" not in started
    assert (started["tz"], started["day"], started["time"]) == ("Asia/Tokyo", "2026-11-22", "09:30")


@pytest.mark.parametrize(
    "start", ["0001-01-01T00:00:00Z", "0001-01-01T00:00:00+14:00", "9999-12-31T23:59:59-14:00"]
)
def test_a_stored_instant_out_of_range_never_breaks_the_readers(tmp_path, start):
    store = GuideStore(tmp_path, timezone="Europe/Paris")
    good = store.add_log({"guide_id": "g", "started_at": "2020-03-02T08:00:00Z"})
    bad = store.add_log({"guide_id": "g", "started_at": start, "tz": "America/New_York"})
    logged = store.get_log(bad["id"])
    # The day falls back to when it was logged.
    when = store.started({"started_at": bad["logged_at"], "tz": "America/New_York"})
    assert logged["day"] == when.date().isoformat()
    assert {log["id"] for log in store.logs()} == {good["id"], bad["id"]}
    assert [log["id"] for log in store.logs_between("2020-03-02", "2020-03-02")] == [good["id"]]
    assert store.recent_weeks("2100-01-01")


def test_a_stored_instant_out_of_range_still_lists_through_the_hub(app):
    guide = saved(app)
    store = tools(app).guides
    store.add_log(
        {"guide_id": guide["id"], "started_at": "0001-01-01T00:00:00Z", "tz": "America/New_York"}
    )
    assert app.get(f"{BASE}/logs?to=2026-11-26").status_code == 200
    assert app.get(f"{BASE}/guides/{guide['id']}").status_code == 200
    assert isinstance(store.logs_between("2026-11-20", "2026-11-26"), list)


def test_a_guide_saved_from_the_chat_refreshes_the_apps(app, monkeypatch):
    sent = []
    monkeypatch.setattr(app.app.state.hub_push, "refresh_devices", lambda *args: sent.append(args))
    saved(app, RECIPE)
    for _ in range(100):
        if sent:
            break
        time.sleep(0.01)
    assert sent == [({"guides"}, [])]


# --- Planned sessions ----------------------------------------------------------------------


def test_nothing_is_planned_at_first(app):
    answer = app.get(f"{BASE}/workouts/schedule")
    assert answer.status_code == 200, answer.text
    assert answer.json() == {"slots": [], "tz": "Europe/Paris", "window": None}


def test_planned_sessions_are_kept_with_the_phones_zone(app):
    body = {
        "slots": [{"weekday": 5, "time": "07:30"}, {"weekday": 2, "time": "14:00"}],
        "tz": "America/New_York",
    }
    answer = app.put(f"{BASE}/workouts/schedule", json=body)
    assert answer.status_code == 200, answer.text
    shown = answer.json()
    assert shown["slots"] == [{"weekday": 2, "time": "14:00"}, {"weekday": 5, "time": "07:30"}]
    assert shown["tz"] == "America/New_York"
    assert shown["window"]["time"] in ("14:00", "07:30")
    # Without tz, the zone stays; an empty list plans nothing.
    answer = app.put(f"{BASE}/workouts/schedule", json={"slots": []})
    assert answer.json() == {"slots": [], "tz": "America/New_York", "window": None}
    assert app.get(f"{BASE}/workouts/schedule").json()["tz"] == "America/New_York"


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({}, "slots"),
        ({"slots": [{"weekday": 9, "time": "14:00"}]}, "slots[0].weekday"),
        ({"slots": [{"weekday": 2, "time": "2pm"}]}, "slots[0].time"),
        ({"slots": [], "tz": "Mars/Olympus"}, "tz"),
    ],
)
def test_a_wrong_schedule_names_its_field(app, body, field):
    assert_error(app.put(f"{BASE}/workouts/schedule", json=body), 422, "invalid", field)


def test_without_guides_there_is_no_schedule(app, monkeypatch):
    monkeypatch.setattr(tools(app), "guides", None)
    assert_error(app.get(f"{BASE}/workouts/schedule"), 404, "not_found")
    overview = app.get(f"{BASE}/overview", params={"space": "perso"}).json()
    assert overview["today"]["workout_schedule"] is None


def test_the_overview_gives_the_schedule_in_perso_only(app):
    every_day = [{"weekday": d, "time": "23:59"} for d in range(1, 8)]
    app.put(f"{BASE}/workouts/schedule", json={"slots": every_day, "tz": "Europe/Paris"})
    perso = app.get(f"{BASE}/overview", params={"space": "perso"}).json()["today"]
    schedule = perso["workout_schedule"]
    assert len(schedule["slots"]) == 7
    assert schedule["window"]["time"] == "23:59"
    assert schedule["window"]["from"] < schedule["window"]["until"]
    pro = app.get(f"{BASE}/overview", params={"space": "pro"}).json()["today"]
    assert pro["workout_schedule"] is None
