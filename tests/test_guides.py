import json
import logging
import re
import shutil
import subprocess
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from intelligent_home_agent import main
from intelligent_home_agent.config import get_settings
from intelligent_home_agent.conversations import Attachment
from intelligent_home_agent.guides import (
    GuideError,
    GuideStore,
    HideToken,
    validate_guide,
    validate_log,
)
from intelligent_home_agent.guides_words import EN, FR, app_words
from intelligent_home_agent.main import with_waiting
from intelligent_home_agent.tools import ToolError, build_guide_tools
from intelligent_home_agent.tools.base import ToolContext, ToolRegistry
from intelligent_home_agent.tools.proposals import build_proposal_tools

STATIC = Path(__file__).parent.parent / "src" / "intelligent_home_agent" / "guides_static"

WORKOUT = {
    "kind": "workout",
    "title": "Upper body and core",
    "equipment": "5 kg dumbbells, a mat",
    "sessions": [
        {
            "name": "Session A",
            "circuits": [
                {
                    "name": "Circuit A",
                    "rounds": 3,
                    "rest_between_exercises": 20,
                    "rest_between_rounds": 90,
                    "exercises": [
                        {"name": "Push-ups", "reps": 12, "load": "bodyweight"},
                        {"name": "Dumbbell row", "reps": "10 each side", "load": "5 kg"},
                        {"name": "Plank", "duration": 40, "instructions": "Flat back."},
                    ],
                },
                {
                    "name": "Circuit B",
                    "rounds": 2,
                    "exercises": [{"name": "Crunches", "reps": "15"}],
                },
            ],
        }
    ],
}

RECIPE = {
    "kind": "recipe",
    "title": "Sunday batch cooking",
    "servings": "4 servings",
    "duration_minutes": 60,
    "ingredients": [
        "Basmati rice",
        {"name": "Chicken", "quantity": "600 g", "group": "Roast chicken"},
    ],
    "steps": [
        {"text": "Heat the oven to 200 °C."},
        {"text": "Cook the rice.", "timer": 660, "timer_label": "Rice"},
        "Let it cool.",
    ],
}


def _png() -> bytes:
    out = BytesIO()
    Image.new("RGB", (40, 30), "blue").save(out, "PNG")
    return out.getvalue()


def test_a_workout_is_checked_and_defaulted():
    guide = validate_guide(WORKOUT)
    assert guide["id"] == "upper-body-and-core"
    circuit = guide["sessions"][0]["circuits"][0]
    assert circuit["rounds"] == 3 and circuit["rest_between_rounds"] == 90
    assert circuit["exercises"][0]["reps"] == "12"
    assert circuit["exercises"][2]["duration"] == 40
    assert guide["sessions"][0]["circuits"][1]["rest_between_exercises"] == 0


def test_a_session_without_a_name_is_numbered_in_the_users_language():
    raw = {"kind": "workout", "title": "Quick", "sessions": [{"circuits": [{"exercises": [
        {"name": "Squats", "reps": 10}]}]}]}  # fmt: skip
    assert validate_guide(raw)["sessions"][0]["name"] == "Session 1"
    french = validate_guide(raw, "fr")["sessions"][0]
    assert french["name"] == "Séance 1" and french["circuits"][0]["name"] == "Circuit 1"


def test_a_recipe_takes_plain_strings_for_ingredients_and_steps():
    guide = validate_guide(RECIPE)
    assert guide["ingredients"][0] == {"name": "Basmati rice", "quantity": "", "group": ""}
    assert guide["steps"][1]["timer"] == 660
    assert guide["steps"][2]["text"] == "Let it cool."


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"kind": "pdf"}, "kind"),
        ({"title": ""}, "title is required"),
        ({"id": "Not Good"}, "id may only"),
        ({"sessions": []}, "sessions must be a non-empty list"),
    ],
)
def test_a_wrong_guide_is_refused_with_what_to_fix(change, message):
    with pytest.raises(GuideError, match=message):
        validate_guide({**WORKOUT, **change})


def test_an_exercise_needs_reps_or_a_duration():
    bad = json.loads(json.dumps(WORKOUT))
    bad["sessions"][0]["circuits"][0]["exercises"][0] = {"name": "Push-ups"}
    with pytest.raises(GuideError, match=r"exercises\[0\] needs reps or a duration"):
        validate_guide(bad)


def test_rests_and_rounds_stay_in_bounds():
    bad = json.loads(json.dumps(WORKOUT))
    bad["sessions"][0]["circuits"][0]["rounds"] = 0
    with pytest.raises(GuideError, match="rounds must be between 1"):
        validate_guide(bad)
    bad["sessions"][0]["circuits"][0]["rounds"] = 3
    bad["sessions"][0]["circuits"][0]["rest_between_rounds"] = "long"
    with pytest.raises(GuideError, match="number of seconds"):
        validate_guide(bad)


def test_the_token_is_made_once_and_kept(tmp_path):
    store = GuideStore(tmp_path)
    token = store.token()
    assert len(token) >= 32
    assert (tmp_path / "token").stat().st_mode & 0o777 == 0o600
    assert GuideStore(tmp_path).token() == token
    assert GuideStore(tmp_path, "set-in-the-settings-0123456789").token().startswith("set-in")
    # Too short to be a secret: the kept one stays.
    assert GuideStore(tmp_path, "short").token() == token


def test_a_log_keeps_only_checked_fields():
    guide = validate_guide(WORKOUT)
    log = validate_log(
        {
            "session": "Session A",
            "feeling": 9,
            "duration_seconds": 1500,
            "completed": True,
            "extra": "dropped",
            "circuits": [
                {
                    "name": "Circuit A",
                    "rounds_done": 2,
                    "rounds_planned": 3,
                    "exercises": [{"name": "Push-ups", "reps": "10", "load": "", "done": True}],
                }
            ],
        },
        guide,
    )
    assert "extra" not in log
    assert log["feeling"] is None
    assert log["guide_id"] == guide["id"]
    assert log["circuits"][0]["rounds_done"] == 2


def tools_of(store, url="https://agent.example.com", language="en"):
    registry = ToolRegistry(build_guide_tools(store, url, language))
    registry.extend(build_proposal_tools(registry))
    return registry


async def test_the_assistant_saves_lists_reads_and_updates_a_guide(tmp_path, ctx):
    store = GuideStore(tmp_path)
    tools = {t.name: t for t in build_guide_tools(store, "https://agent.example.com")}
    saved = await tools["save_guide"].handler({"guide": WORKOUT}, ctx)
    token = store.token()
    assert saved["result"] == "created"
    assert saved["url"] == f"https://agent.example.com/guides/{token}/#/g/upper-body-and-core"
    assert "address_note" not in saved
    await tools["save_guide"].handler({"guide": RECIPE}, ctx)

    listed = await tools["list_guides"].handler({}, ctx)
    assert listed["app_url"] == f"https://agent.example.com/guides/{token}/"
    assert {g["kind"] for g in listed["guides"]} == {"workout", "recipe"}

    got = await tools["get_guide"].handler({"id": saved["id"]}, ctx)
    got["guide"]["sessions"][0]["circuits"][0]["rounds"] = 4
    again = await tools["save_guide"].handler({"guide": got["guide"]}, ctx)
    assert again["result"] == "updated"
    kept = store.get(saved["id"])
    assert kept["sessions"][0]["circuits"][0]["rounds"] == 4
    assert kept["created_at"] <= kept["updated_at"]
    assert (tmp_path / "guides.json").stat().st_mode & 0o777 == 0o600

    with pytest.raises(ToolError, match="list_guides"):
        await tools["get_guide"].handler({"id": "nope"}, ctx)


async def test_without_an_address_the_links_are_paths_and_the_model_is_told(tmp_path, ctx):
    tools = {t.name: t for t in build_guide_tools(GuideStore(tmp_path), None)}
    saved = await tools["save_guide"].handler({"guide": RECIPE}, ctx)
    assert saved["url"].startswith("/guides/") and "GUIDES_URL" in saved["address_note"]


async def test_an_image_is_a_kept_file_copied_for_the_app(tmp_path, ctx):
    store = GuideStore(tmp_path)
    tools = {t.name: t for t in build_guide_tools(store, None)}
    ctx.conversation.files["push-ups.png"] = Attachment(
        "push-ups.png", "image/png", _png(), "agent"
    )
    guide = json.loads(json.dumps(WORKOUT))
    guide["sessions"][0]["circuits"][0]["exercises"][0]["image"] = "push-ups.png"
    await tools["save_guide"].handler({"guide": guide}, ctx)
    exercise = store.get("upper-body-and-core")["sessions"][0]["circuits"][0]["exercises"][0]
    image = exercise["image"]
    assert image.startswith("images/") and image.endswith(".png")
    assert store.image(image.removeprefix("images/")).read_bytes() == _png()

    # The app shows nothing from elsewhere: a web address is no image.
    guide["sessions"][0]["circuits"][0]["exercises"][0]["image"] = "https://evil.example/x.png"
    with pytest.raises(ToolError, match="No kept image"):
        await tools["save_guide"].handler({"guide": guide}, ctx)


async def test_a_guide_written_after_a_read_of_others_content_waits_for_the_go(tmp_path, ctx):
    store = GuideStore(tmp_path)
    tools = tools_of(store)
    after_page = ToolContext(conversation=ctx.conversation, tainted=True)
    parked = await tools.run("save_guide", {"guide": RECIPE}, after_page)
    assert parked["status"] == "waiting_for_the_user" and store.guides() == {}
    assert after_page.actions[0]["summary"] == (
        "Save the guide “Sunday batch cooking” in the guides app"
    )
    # A guide that could never be saved is refused before it is parked.
    with pytest.raises(ToolError, match="kind must be one of"):
        await tools.run("save_guide", {"guide": {"kind": "pdf"}}, after_page)
    assert len(after_page.actions) == 1

    with_waiting("", after_page.actions, ctx.conversation)
    ctx.conversation.turn += 1
    await tools.run("run_proposals", {}, ToolContext(conversation=ctx.conversation))
    assert set(store.guides()) == {"sunday-batch-cooking"}


async def test_the_history_reads_what_the_app_logged(tmp_path, ctx):
    store = GuideStore(tmp_path)
    tools = {t.name: t for t in build_guide_tools(store, None)}
    empty = await tools["get_guide_history"].handler({}, ctx)
    assert empty["sessions"] == []
    guide = validate_guide(WORKOUT)
    store.save(guide)
    for feeling in (2, 4):
        store.add_log(validate_log({"session": "Session A", "feeling": feeling}, guide))
    history = await tools["get_guide_history"].handler({"id": guide["id"], "limit": 1}, ctx)
    assert [s["feeling"] for s in history["sessions"]] == [4]
    with pytest.raises(ToolError):
        await tools["get_guide_history"].handler({"id": "nope"}, ctx)


def test_the_effort_felt_on_each_round_is_kept_and_a_skipped_one_dropped():
    guide = validate_guide(WORKOUT)
    efforts = [
        {"round": 1, "rpe": 6, "note": ""},
        {"round": 2, "rpe": 9, "note": "elbow pain"},
        {"round": 3, "rpe": None, "note": "  "},
        {"round": 3, "rpe": 14, "note": ""},
    ]
    log = validate_log(
        {
            "circuits": [
                {"name": "Circuit A", "exercises": [{"name": "Push-ups", "efforts": efforts}]}
            ]
        },
        guide,
    )
    assert log["circuits"][0]["exercises"][0]["efforts"] == [
        {"round": 1, "rpe": 6, "note": ""},
        {"round": 2, "rpe": 9, "note": "elbow pain"},
    ]
    too_long = [{"round": 1, "rpe": 5, "note": "x" * 201}]
    with pytest.raises(GuideError, match="too long"):
        validate_log(
            {"circuits": [{"exercises": [{"name": "Push-ups", "efforts": too_long}]}]}, guide
        )


# --- The app's pages -------------------------------------------------------------------


@pytest.fixture
def make_client(monkeypatch):
    clients = []

    def make(**env):
        for name in ("GITHUB_TOKEN", "ANTHROPIC_API_KEY", "NTFY_URL", "HA_TOKEN"):
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setenv("AGENT_API_TOKEN", "secret-token")
        monkeypatch.setenv("LLM_API_KEY", "sk-test")
        monkeypatch.setenv("ASSISTANT_NAME", "Nova")
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        get_settings.cache_clear()
        client = TestClient(main.app)
        client.__enter__()
        clients.append(client)
        return client

    yield make
    for client in clients:
        client.__exit__(None, None, None)
    get_settings.cache_clear()


@pytest.fixture
def client(make_client):
    return make_client(GUIDES_ENABLED="true", GUIDES_URL="https://agent.example.com")


def test_the_app_answers_only_under_its_token(client):
    store = client.app.state.agent.tools.guides
    base = f"/guides/{store.token()}/"
    page = client.get(base)
    assert page.status_code == 200
    assert '<script type="module" src="app.js">' in page.text
    assert page.headers["referrer-policy"] == "no-referrer"
    assert "default-src 'self'" in page.headers["content-security-policy"]
    assert "noindex" in page.headers["x-robots-tag"]
    for name in ("app.js", "plan.js", "app.css", "sw.js", "apple-touch-icon.png", "app.json"):
        assert client.get(base + name).status_code == 200, name
    splash = client.get(base + "splash-1179x2556.png")
    assert splash.status_code == 200 and splash.headers["content-type"] == "image/png"
    assert Image.open(BytesIO(splash.content)).size == (1179, 2556)
    assert client.get(base + "splash-4000x4000.png").status_code == 404
    for href in re.findall(r'href="(splash-[^"]+)"', page.text):
        assert client.get(base + href).status_code == 200, href
    manifest = client.get(base + "manifest.webmanifest").json()
    assert manifest["start_url"] == "./" and manifest["display"] == "standalone"
    assert manifest["name"] == "Nova · Guides" and manifest["lang"] == "en"

    for wrong in ("/guides/wrong-token-0123456789abcdef/", "/guides/x/api/guides"):
        assert client.get(wrong).status_code == 404
    assert client.get(base + "guides.py").status_code == 404
    assert client.get(base + "images/..%2Ftoken").status_code == 404
    # The agent's own API still wants its bearer token: the app's opens nothing else.
    assert client.post("/v1/ask", json={"text": "hi"}).status_code == 401


def test_the_app_is_off_unless_asked_for(make_client):
    client = make_client()
    assert client.app.state.agent.tools.guides is None
    token = "a-token-the-app-would-take-0123"
    assert client.get(f"/guides/{token}/").status_code == 404
    assert client.get(f"/guides/{token}/app.json").status_code == 404


def test_the_page_gets_its_words_in_the_users_language(make_client):
    client = make_client(GUIDES_ENABLED="true", LANGUAGE="fr")
    store = client.app.state.agent.tools.guides
    app = client.get(f"/guides/{store.token()}/app.json").json()
    assert app["language"] == "fr"
    assert app["words"]["start_session"] == "Commencer la séance"
    assert app["words"]["a_photo_is_enough"] == "Une photo suffit : Nova estime le reste."
    assert app["features"] == {"meals": False, "notes": False}


def test_the_access_log_never_shows_the_token():
    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
        ("192.0.2.10:5000", "GET", "/guides/s3cret-token-0123456789abc/api/guides?x=1", "1.1",
         200), None,
    )  # fmt: skip
    assert HideToken().filter(record)
    assert "s3cret" not in record.getMessage()
    assert "/guides/***/api/guides?x=1" in record.getMessage()
    assert any(isinstance(f, HideToken) for f in logging.getLogger("uvicorn.access").filters)


def test_the_app_reads_guides_and_logs_a_session(client):
    store = client.app.state.agent.tools.guides
    guide = validate_guide(WORKOUT)
    store.save(guide)
    api = f"/guides/{store.token()}/api/guides"
    assert client.get(api).json()["guides"][0]["sessions"] == ["Session A"]
    detail = client.get(f"{api}/{guide['id']}")
    assert detail.headers["cache-control"] == "no-store"
    assert detail.json()["guide"]["title"] == guide["title"]

    log = {"session": "Session A", "feeling": 3, "notes": "Push-ups hard on round 3"}
    assert client.post(f"{api}/{guide['id']}/logs", json=log).status_code == 201
    assert client.post(f"{api}/{guide['id']}/logs", content=b"[1]").status_code == 422
    assert client.post(f"{api}/nope/logs", json=log).status_code == 404
    too_big = {"notes": "x" * 40_000}
    assert client.post(f"{api}/{guide['id']}/logs", json=too_big).status_code == 413
    assert client.get(f"{api}/{guide['id']}").json()["logs"][0]["notes"] == log["notes"]
    assert store.logs()[0]["guide_title"] == guide["title"]


# --- The page itself -------------------------------------------------------------------


def test_every_word_the_page_shows_is_there_in_english_and_in_french():
    script = (STATIC / "app.js").read_text()
    used = set(re.findall(r'\btr?\("([a-z_0-9-]+)"', script))
    used |= set(re.findall(r'plural\([^,()]+(?:\([^)]*\))?, "([a-z_]+)"\)', script))
    used |= set(re.findall(r'"(n_[a-z]+)"', script))
    used |= set(re.findall(r'words\("([a-z_]+)"\)', script))
    used |= {f"kind_{k}" for k in ("workout", "recipe", "guide")}
    used |= {f"kicker_{k}" for k in ("workout", "recipe", "guide")}
    used |= {f"phase_{k}" for k in ("prepare", "work", "rest", "round-rest", "circuit-rest")}
    used |= {f"moment_{k}" for k in ("breakfast", "lunch", "snack", "aperitif", "dinner")}
    effort = ("very_easy", "easy", "moderate", "hard", "very_hard", "all_out")
    used |= {f"effort_{k}" for k in effort}
    used.discard("key")  # the example in t()'s own comment
    assert used - set(EN) == set()
    assert set(FR) == set(EN)
    for key, word in EN.items():
        assert type(FR[key]) is type(word), key
        if isinstance(word, list):
            assert len(FR[key]) == len(word), key
    # The page itself holds no words of one language.
    assert not re.search(r"[éèàçêôû]", script + (STATIC / "plan.js").read_text())


def test_the_words_fall_back_to_english_and_carry_the_assistants_name():
    words = app_words("de", "Nova")
    assert words["start_session"] == "Start the session"
    assert words["source_chat"] == "Noted by Nova"
    assert words["estimating_n"] == {
        "one": "Nova is estimating your meal…",
        "other": "Nova is estimating {n} meals…",
    }


def run_node(script: str) -> dict:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    out = subprocess.run(
        [node, "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    return json.loads(out.stdout)


def test_the_page_logic_builds_the_session_timeline():
    """plan.js run by node, as the page runs it; skipped where node is missing."""
    session = validate_guide(WORKOUT)["sessions"][0]
    result = run_node(f"""
import {{
  timeline, draftLog, nextWork, clock, remaining, effortWord, effortHue, estimate,
}} from "{(STATIC / "plan.js").as_uri()}";
const session = {json.dumps(session)};
const steps = timeline(session);
const work = steps.map((s, i) => [s, i]).filter(([s]) => s.type === "work");
const done = new Set(work.slice(0, 4).map(([, i]) => i));
console.log(JSON.stringify({{
  types: steps.map((s) => s.type + (s.seconds ? ":" + s.seconds : "")),
  draft: draftLog(session, steps, done, {{ "0:1": [{{ round: 1, rpe: 8, note: "strain" }}] }}),
  words: [1, 3, 6, 7, 9, 10].map(effortWord),
  hues: [effortHue(1), effortHue(10)],
  estimate: estimate(session),
  next: nextWork(steps, 0).exercise,
  clocks: [clock(0), clock(59.2), clock(660), clock(3725)],
  paused: remaining({{ paused: 12, end: 0 }}, 1e12),
}}));
""")
    # 3 rounds of 3 exercises, 20 s between them, 90 s between rounds; then 2 rounds of
    # one exercise with no rest set.
    assert result["types"] == [
        "prepare:10",
        "work", "rest:20", "work", "rest:20", "work:40", "round-rest:90",
        "work", "rest:20", "work", "rest:20", "work:40", "round-rest:90",
        "work", "rest:20", "work", "rest:20", "work:40", "circuit-rest:90",
        "work", "work",
    ]  # fmt: skip
    draft = result["draft"]
    assert [c["rounds_done"] for c in draft["circuits"]] == [1, 0]
    assert draft["circuits"][0]["exercises"][2]["reps"] == "40 s"
    assert draft["circuits"][0]["exercises"][1]["efforts"] == [
        {"round": 1, "rpe": 8, "note": "strain"}
    ]
    assert draft["circuits"][0]["exercises"][0]["efforts"] == []
    # Keys: the page shows the word of the user's language for each.
    assert result["words"] == ["very_easy", "easy", "moderate", "hard", "very_hard", "all_out"]
    assert all(f"effort_{word}" in EN for word in result["words"])
    assert result["hues"] == [140, 0]
    # 10 s ready, 3 × (2 sets of reps at 45 s + 40 s), 4 rests of 20 s per round, two of
    # 90 s between rounds, 90 s before circuit B, 2 sets of crunches.
    assert result["estimate"] == 10 + 3 * (90 + 40) + 3 * 40 + 2 * 90 + 90 + 2 * 45
    assert result["next"] == 0
    assert result["clocks"] == ["0:00", "1:00", "11:00", "1:02:05"]
    assert result["paused"] == 12


def test_the_page_scripts_parse():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    for name in ("app.js", "plan.js", "sw.js"):
        kind = "module" if name != "sw.js" else "commonjs"
        subprocess.run(
            [node, "--check", f"--input-type={kind}"],
            input=(STATIC / name).read_text(),
            text=True,
            check=True,
            timeout=30,
        )
