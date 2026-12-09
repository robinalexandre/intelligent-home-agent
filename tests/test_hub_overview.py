import json
from datetime import datetime
from types import SimpleNamespace

import httpx
import pytest

from lineup_agent import hub_dev, hub_overview
from lineup_agent.hub_overview import next_time, note_state
from lineup_agent.hub_prs import build_id
from tests.test_hub_dev import (
    ADO,
    GH,
    HUMAN_COMMENT,
    NEVER_ASKED,
    Clock,
    Repo,
    make_hub,
    rid,
    sample_files,
    with_snapshot_pr,
)

RUNS = "https://github.com/acme/widgets/actions/runs/"
BUILDS = "https://dev.azure.com/contoso/Shop/_build/results?buildId="


def note(body: str = "", **fields: str) -> str:
    head = "".join(f"{key}: {value}\n" for key, value in fields.items())
    return f"---\n{head}---\n\n{body}"


# 2026-11-26 14:30 UTC is 15:30 in Paris, a Thursday.
NOTES = {
    "reminders/r-due.md": note("Le bilan.", title="Appeler le comptable", on="2026-11-26 09:00"),
    "reminders/r-repeat.md": note(
        title="Pilules", on="2026-11-01", every="day", times="12:00, 08:00"
    ),
    "reminders/r-later.md": note(title="Sortir le chien", on="2026-11-26 17:00"),
    "reminders/r-weekday.md": note(
        title="Standup notes",
        on="2026-11-02 19:00",
        every="weekday",
        where="dev/shop",
        group="work",
    ),
    "reminders/r-done.md": note(
        title="Courrier", on="2026-11-01 09:00", every="day", done="2026-11-26"
    ),
    "reminders/r-tomorrow.md": note(title="Demain", on="2026-11-27"),
    "reminders/r-expired.md": note(title="Old", on="2026-11-01", every="day", until="2026-11-20"),
    "reminders/r-work.md": note(title="Point Acme", on="2026-11-25", group="Work"),
    "reminders/past/r-closed.md": note(title="Closed", on="2026-11-20", closed="2026-11-21 09:00"),
    "reminders/plain.md": "Remember the milk.\n",
    "handoffs/h-needs.md": note(
        title="Fix the importer",
        **{"from": "mac"},
        date="2026-11-26 10:00",
        repo="acme/widgets",
        run="now",
        status="needs-you",
        ended="2026-11-26 15:00",
    ),
    "handoffs/h-failed.md": note(
        title="Upgrade deps",
        **{"from": "mac"},
        date="2026-11-26 09:00",
        repo="none",
        run="now",
        status="failed",
        ended="2026-11-26 14:00",
    ),
    "handoffs/h-done.md": note(
        title="Write docs",
        **{"from": "mac"},
        date="2026-11-26 09:00",
        run="now",
        status="done",
        ended="2026-11-26 13:00",
    ),
    "handoffs/h-running.md": note(
        title="Long job",
        **{"from": "mac"},
        date="2026-11-26 09:00",
        run="now",
        status="running",
        started="2026-11-26 15:20",
    ),
    "handoffs/h-queued.md": note(
        title="Later job", **{"from": "mac"}, date="2026-11-26 09:00", run="2026-11-27 08:00"
    ),
    "handoffs/h-windows.md": note(
        title="From the PC", **{"from": "windows"}, date="2026-11-25 18:00"
    ),
    "handoffs/h-mac.md": note(title="From the Mac", **{"from": "mac"}, date="2026-11-25 19:00"),
    "handoffs/h-for-pc.md": note(
        title="For the PC", **{"from": "iphone", "for": "windows"}, date="2026-11-25 21:00"
    ),
    "handoffs/h-iphone.md": note(
        title="From the phone", **{"from": "iphone"}, date="2026-11-25 20:00", space="perso"
    ),
    "handoffs/done/h-old.md": note(title="Old", **{"from": "windows"}, date="2026-11-01 09:00"),
}
TASKS = {
    "assistant/tasks/t-brief.md": note(
        title="Briefing", on="2026-11-01 18:00", every="day", digest="yes"
    ),
    "assistant/tasks/t-news.md": note(title="News", on="2026-11-01 17:00", every="day"),
    "assistant/tasks/t-alone.md": note(
        title="Weekly sheet", on="2026-11-01 16:00", every="day", digest="no"
    ),
    "assistant/tasks/t-late.md": note(title="Late", on="2026-11-01 20:00", every="day"),
    "assistant/tasks/t-once.md": note(title="Once", on="2026-11-26 21:00"),
    "assistant/tasks/t-tomorrow.md": note(title="Tomorrow", on="2026-11-27 09:00"),
    "assistant/tasks/t-pro.md": note(
        title="Tech watch", on="2026-11-01 22:00", every="day", space="pro"
    ),
    "assistant/tasks/t-with.md": note(title="Weather", on="2026-11-01 18:00", every="day"),
    "assistant/tasks/t-fresh.md": note(
        title="Watch", on="2026-11-01 18:00", every="day", fresh="yes"
    ),
}


@pytest.fixture
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(hub_dev, "utcnow", clock)
    return clock


class Meals:
    def day(self, day):
        assert day == "2026-11-26"
        totals = {
            "protein_g": 64.5,
            "kcal": 1180,
            "fat_g": 0,
            "carbs_g": 0,
            "meals": 2,
            "estimated": 2,
        }
        return {"date": day, "meals": [], "totals": totals}

    def targets_json(self):
        return {"protein_g": [100, 125], "kcal": [2300, 2500]}


class Guides:
    timezone = "Europe/Paris"

    def schedule(self):
        return {"slots": [{"weekday": 4, "time": "18:00"}], "tz": "Europe/Paris"}

    def logs_between(self, start, end):
        return [log for log in self.logs() if start <= log["day"] <= end]

    def logs(self, limit=20):
        return [
            {
                "id": "a1b2c3d4e5f6",
                "day": "2026-11-24",
                "guide_title": "Full body",
                "session": "Séance A",
            }
        ]


class Sessions:
    def __init__(self):
        self.asked = []

    def summaries(self, filters, limit):
        self.asked.append((filters.kind, limit))
        return [{"id": "s1", "title": "Fix the importer"}], None

    def uploads(self):
        return [{"machine": "mac", "last_upload_at": "2026-11-26T14:27:00Z"}]

    def space(self):
        return "pro"


@pytest.fixture
def github():
    repo = Repo(sample_files())
    for path, text in NOTES.items():
        repo.set(path, text)
    for path, text in TASKS.items():
        repo.set(path, text, encrypted=True)
    return repo


@pytest.fixture
async def http(github):
    async with httpx.AsyncClient(transport=httpx.MockTransport(github.handle)) as client:
        yield client


async def overview_hub(tmp_path, http, clock, **options):
    """The dev test hub with the overview on, for a user whose dev items and handoffs are
    Pro (the rule set, API §3)."""
    hub = await make_hub(tmp_path, http, clock, **options)
    hub.app.include_router(hub_overview.router)
    kinds = ["pr", "review", "build", "issue", "handoff"]
    hub.app.state.hub_space.update({"pro_kinds": kinds}, "test")
    return hub


@pytest.fixture
async def hub(tmp_path, http, clock):
    hub = await overview_hub(tmp_path, http, clock)
    hub.app.state.meals, hub.app.state.guides = Meals(), Guides()
    hub.app.state.hub_sessions = Sessions()
    return hub


async def overview(hub, query: str = "", who: str = "mac") -> dict:
    answer = await hub.call("GET", f"/overview{query}", who)
    assert answer.status_code == 200, answer.text
    return answer.json()


def kinds(items):
    return [(item["kind"], item["id"], item["reason"]) for item in items]


async def test_attention_is_ordered_by_severity_then_age(hub):
    body = await overview(hub)
    assert body["space"] == "all" and body["generated_at"] == "2026-11-26T14:30:00Z"
    assert kinds(body["attention"]) == [
        ("handoff", "h-failed", "failed"),
        ("handoff", "h-needs", "needs_you"),
        ("pr", rid(ADO + "77"), "ci_requeue"),
        ("pr", rid(ADO + "79"), "unread_comment"),
        ("pr", rid(ADO + "80"), "ci_fix"),
        ("pr", rid(GH + "412"), "ci_fix"),
        ("build", build_id(RUNS + "500"), "run_failed"),
        ("review", "Shop-shop-api-81", "review_requested"),
        ("review", "acme-gadgets-78", "review_requested"),
        ("reminder", "r-work", "due"),
        ("reminder", "r-repeat", "due"),
        ("reminder", "r-due", "due"),
        # No front matter: due, as the reminders skill shows it, with no time to sort by.
        ("reminder", "plain", "due"),
        ("handoff", "h-windows", "open_elsewhere"),
        ("handoff", "h-iphone", "open_elsewhere"),
    ]
    assert body["counts"] == {"attention": 15, "pro_attention": 11, "perso_attention": 4}


async def test_attention_items_say_what_and_why(hub):
    items = {item["id"]: item for item in (await overview(hub))["attention"]}
    pr = items[rid(GH + "412")]
    assert pr == {
        "kind": "pr",
        "id": rid(GH + "412"),
        "space": "pro",
        "title": "fix(deps): bump foo",
        "ref": "widgets #412",
        "reason": "ci_fix",
        "severity": 2,
        "tone": "attention",
        "host": "github",
        "at": "2026-11-26T14:20:00Z",
        "unread": True,
        "also": [],
    }
    run = items[build_id(RUNS + "500")]
    assert (run["severity"], run["title"], run["ref"], run["at"]) == (
        3,
        "CI",
        "widgets · main",
        "2026-11-26T10:05:00Z",
    )
    review = items["acme-gadgets-78"]
    assert (review["severity"], review["tone"], review["ref"]) == (4, "pending", "gadgets #78")
    assert items["r-due"]["at"] == "2026-11-26T08:00:00Z" and items["r-due"]["space"] == "perso"
    assert items["r-repeat"]["at"] == "2026-11-26T07:00:00Z"
    assert items["r-work"]["space"] == "pro" and items["r-work"]["ref"] == "Work"
    assert items["h-needs"]["ref"] == "widgets" and items["h-needs"]["at"] == "2026-11-26T14:00:00Z"
    assert items["h-failed"]["ref"] is None and items["h-failed"]["severity"] == 1
    assert items["h-windows"]["severity"] == 6 and items["h-windows"]["tone"] == "pending"
    assert items["h-windows"]["at"] == "2026-11-25T17:00:00Z"
    assert "h-mac" not in items and "h-queued" not in items and "h-old" not in items
    assert "r-later" not in items and "r-expired" not in items and "plain" in items


async def test_open_handoffs_wait_for_the_computers_that_did_not_write_them(hub):
    mac = {item["id"] for item in (await overview(hub))["attention"]}
    phone = {item["id"] for item in (await overview(hub, who="iphone"))["attention"]}
    assert {"h-windows", "h-iphone"} <= mac and "h-mac" not in mac
    assert {"h-windows", "h-mac"} <= phone and "h-iphone" not in phone
    # A note for the PC waits on the PC only.
    assert "h-for-pc" not in mac and "h-for-pc" not in phone


async def test_running_news_since_yesterday_and_ready(hub):
    body = await overview(hub)
    # Newest first: queued at 14:27, started at 15:20 Paris (14:20), started at 12:56.
    assert kinds(body["running"]) == [
        ("build", build_id(RUNS + "501"), "running"),
        ("handoff", "h-running", "running"),
        ("build", build_id(BUILDS + "101"), "running"),
    ]
    # Newest first: 13:00 UTC, then two at 12:00 UTC (the handoff ended at 13:00 Paris). The
    # run that succeeded at 09:10 UTC is no news by 14:30, nor issue 10, relabelled 6 days ago.
    assert kinds(body["news"]) == [
        ("pr", rid(GH + "432"), "merged"),
        ("issue", "acme-widgets-9", "commented"),
        ("handoff", "h-done", "run_done"),
    ]
    issue = next(i for i in body["news"] if i["id"] == "acme-widgets-9")
    assert issue["ref"] == "acme/widgets#9" and issue["unread"]
    assert kinds(body["since_yesterday"]) == [
        ("pr", rid(ADO + "70"), "closed"),
        ("pr", rid(GH + "398"), "merged"),
    ]
    assert kinds(body["ready"]) == [("pr", rid(GH + "420"), "merge")]
    assert body["ready"][0]["tone"] == "ok"


def run(number: str, pipeline: str, status: str, ended: str) -> dict:
    return {
        "url": RUNS + number,
        "repo": "widgets",
        "pipeline": pipeline,
        "number": number,
        "branch": "main",
        "status": status,
        "requestedBy": "Sam",
        "trigger": "manual",
        "commit": "fix: x",
        "queued": ended,
        "started": ended,
        "ended": ended,
    }


async def test_only_the_last_run_of_a_pipeline_that_succeeded_lately_is_news(
    tmp_path, github, http, clock
):
    data = json.loads(github.snapshot)
    data["sections"]["github"]["builds"] += [
        run("600", "Deploy", "succeeded", "2026-11-26T14:00Z"),
        run("599", "Deploy", "succeeded", "2026-11-26T13:50Z"),
        run("598", "Docs", "succeeded", "2026-11-26T12:00Z"),
        run("597", "Lint", "failed", "2026-11-26T14:10Z"),
        run("596", "Lint", "succeeded", "2026-11-26T14:05Z"),
    ]
    github.snapshot = json.dumps(data).encode()
    hub = await overview_hub(tmp_path, http, clock)
    news = [item for item in (await overview(hub))["news"] if item["kind"] == "build"]
    assert kinds(news) == [("build", build_id(RUNS + "600"), "run_done")]
    clock.now = clock.now.replace(hour=16, minute=1)
    later = [item for item in (await overview(hub))["news"] if item["kind"] == "build"]
    assert later == []


async def test_a_merged_pr_with_a_human_comment_is_news_then_ended(hub, github):
    with_snapshot_pr(github, GH + "432", comments={"issue/9": HUMAN_COMMENT})
    body = await overview(hub)
    assert rid(GH + "432") not in {item["id"] for item in body["attention"]}
    merged = next(item for item in body["news"] if item["id"] == rid(GH + "432"))
    assert merged["reason"] == "merged" and merged["unread"]
    assert (await hub.call("POST", f"/dev/prs/{rid(GH + '432')}/read")).status_code == 200
    body = await overview(hub)
    assert rid(GH + "432") not in {item["id"] for item in body["news"] + body["attention"]}
    assert ("pr", rid(GH + "432"), "merged") in kinds(body["since_yesterday"])


async def test_a_pr_that_ended_is_news_whatever_changed_on_it(tmp_path, github, http, clock):
    seen = {"title": "chore: x", "votes": {}, "comments": {}, "target": "main", "source": "c"}
    for number, status, line in (
        ("440", "merged", "build started -> passed"),
        ("441", "closed", "merge conflicts resolved"),
    ):
        record = {
            "url": GH + number,
            "checked": "2026-11-26T10:00Z",
            "unread": [line],
            "seen": {**seen, "status": status},
        }
        github.set(f"pr-watch/{rid(GH + number)}.json", json.dumps(record))
    hub = await overview_hub(tmp_path, http, clock)
    news = kinds((await overview(hub))["news"])
    assert ("pr", rid(GH + "440"), "merged") in news and ("pr", rid(GH + "441"), "closed") in news


def own_record(number: str, unread: list[str], status: str = "open", **fields) -> str:
    seen = {"title": "chore: x", "votes": {}, "comments": {}, "target": "main", "source": "c"}
    return json.dumps(
        {
            "url": GH + number,
            "auto": "opened",
            "checked": "2026-11-26T10:00Z",
            "unread": unread,
            "seen": {**seen, "status": status, "updated": "2026-11-26T09:00Z"},
            **fields,
        }
    )


async def test_a_newer_ci_change_supersedes_the_older_and_green_alone_is_no_news(
    tmp_path, github, http, clock
):
    github.set(f"pr-watch/{rid(GH + '450')}.json", own_record("450", ["CI failed", "CI green"]))
    github.set(
        f"pr-watch/{rid(GH + '451')}.json",
        own_record("451", ["build started -> passed", "CI green"]),
    )
    github.set(f"pr-watch/{rid(GH + '452')}.json", own_record("452", ["CI green", "CI failed"]))
    hub = await overview_hub(tmp_path, http, clock)
    body = await overview(hub)
    news = kinds(body["news"])
    assert ("pr", rid(GH + "450"), "ci_green") in news
    assert rid(GH + "451") not in {item["id"] for item in body["news"]}
    # Green then failed: the failure tells it (a fix to make, never news).
    assert rid(GH + "452") not in {item["id"] for item in body["news"]}


async def test_a_merged_pr_is_news_until_the_end_of_the_users_day(tmp_path, github, http, clock):
    # 22:59 UTC on the 25th is 23:59 in Paris: yesterday there; 23:01 UTC is today.
    for number, at in (("460", "2026-11-25T22:59Z"), ("461", "2026-11-25T23:01Z")):
        github.set(
            f"pr-watch/{rid(GH + number)}.json",
            own_record(number, ["open -> merged"], "merged", newsAt=at),
        )
    hub = await overview_hub(tmp_path, http, clock)
    shown = {item["id"] for item in (await overview(hub))["news"]}
    assert rid(GH + "461") in shown and rid(GH + "460") not in shown


async def test_a_pr_the_user_ended_themselves_is_no_news(tmp_path, github, http, clock):
    github.set(
        f"pr-watch/{rid(GH + '462')}.json",
        own_record("462", ["open -> merged"], "merged", endedByUser=True),
    )
    hub = await overview_hub(tmp_path, http, clock)
    assert rid(GH + "462") not in {item["id"] for item in (await overview(hub))["news"]}


async def test_a_run_read_is_no_news(tmp_path, github, http, clock):
    data = json.loads(github.snapshot)
    data["sections"]["github"]["builds"] += [run("600", "Deploy", "succeeded", "2026-11-26T14:00Z")]
    github.snapshot = json.dumps(data).encode()
    acks = json.loads(github.files.get("pr-watch/acks.json") or "{}") or {}
    acks[RUNS + "600"] = {
        "alert": {"status": "succeeded", "ended": "2026-11-26T14:00Z"},
        "until": "",
        "note": "",
        "at": "2026-11-26T14:10Z",
    }
    github.set("pr-watch/acks.json", json.dumps(acks))
    hub = await overview_hub(tmp_path, http, clock)
    assert build_id(RUNS + "600") not in {i["id"] for i in (await overview(hub))["news"]}


async def test_a_failing_dev_activity_leaves_the_rest_of_the_overview(hub, monkeypatch):
    async def broken(request, ctx=None):
        raise AttributeError("'int' object has no attribute 'lower'")

    monkeypatch.setattr(hub_overview, "dev_view", broken)
    body = await overview(hub)
    assert {item["kind"] for item in body["attention"]} == {"handoff", "reminder"}
    assert body["today"]["meals"] is not None and body["sources"]["notes"]
    for host in ("github", "ado"):
        assert body["sources"][host]["errors"] == ["The dev activity could not be read."]
        assert body["sources"][host]["stale"] and body["sources"][host]["refreshed_at"] is None


async def test_today_holds_later_reminders_tasks_meals_and_the_last_workout(hub):
    today = (await overview(hub))["today"]
    # Ordered by when they come; `next` only on a repeating one, as GET /reminders says.
    assert [(r["id"], r["next"], r["state"]) for r in today["reminders_later"]] == [
        ("r-later", None, "later"),
        ("r-weekday", "2026-11-26 19:00", "later"),
    ]
    once = next(t for t in today["tasks"] if t["id"] == "t-once")
    assert once["next"] is None and once["on"] == "2026-11-26 21:00"
    later = today["reminders_later"][1]
    assert later["space"] == "pro" and later["where"] == "dev/shop" and later["every"] == "weekday"
    assert later["rev"] and later["editable"] and later["closed"] is None
    tasks = [
        (t["id"], t["agent"], t["digest"], t["digest_of"], t["folded_into"]) for t in today["tasks"]
    ]
    # Only a repeating task due at the digest's own time is folded into it, not a fresh one.
    assert tasks == [
        ("t-alone", "assistant", False, None, None),
        ("t-news", "assistant", False, None, None),
        ("t-brief", "assistant", True, 1, None),
        ("t-fresh", "assistant", False, None, None),
        ("t-with", "assistant", False, None, "t-brief"),
        ("t-late", "assistant", False, None, None),
        ("t-once", "assistant", False, None, None),
        ("t-pro", "assistant", False, None, None),
    ]
    assert today["tasks"][0]["next"] == "2026-11-26 16:00" and today["tasks"][0]["space"] == "perso"
    assert today["meals"] == {
        "date": "2026-11-26",
        "meals": 2,
        "protein_g": 64.5,
        "kcal": 1180,
        "targets": {"protein_g": [100, 125], "kcal": [2300, 2500]},
    }
    assert today["last_workout"] == {
        "log_id": "a1b2c3d4e5f6",
        "day": "2026-11-24",
        "guide_title": "Full body",
        "session": "Séance A",
    }
    # Thursday 26 November: the planned session of 18:00 is offered from 16:00 Paris time.
    assert today["workout_schedule"] == {
        "slots": [{"weekday": 4, "time": "18:00"}],
        "tz": "Europe/Paris",
        "window": {
            "day": "2026-11-26",
            "weekday": 4,
            "time": "18:00",
            "from": "2026-11-26T15:00:00Z",
            "until": "2026-11-26T23:00:00Z",
        },
    }


async def test_recent_sessions_and_every_source(hub):
    body = await overview(hub)
    assert body["recent_sessions"] == [{"id": "s1", "title": "Fix the importer"}]
    assert hub.app.state.hub_sessions.asked == [("interactive", 3)]
    assert set(body["sources"]) == {"notes", "github", "ado", "sessions"}
    assert body["sources"]["github"]["refreshed_by"] == "mac"
    assert body["sources"]["notes"]["refreshed_by"] == "startup"
    assert body["sources"]["sessions"]["machines"][0]["machine"] == "mac"


async def test_a_scope_keeps_its_own_items_and_counts_both(hub):
    perso = await overview(hub, "?space=perso")
    assert {
        i["space"] for key in ("attention", "running", "news", "ready") for i in perso[key]
    } <= {"perso"}
    assert kinds(perso["attention"]) == [
        ("reminder", "r-repeat", "due"),
        ("reminder", "r-due", "due"),
        ("reminder", "plain", "due"),
        ("handoff", "h-iphone", "open_elsewhere"),
    ]
    assert perso["counts"] == {"attention": 4, "pro_attention": 11, "perso_attention": 4}
    assert perso["recent_sessions"] == [] and perso["today"]["meals"] is not None
    assert perso["running"] == perso["ready"] == perso["since_yesterday"] == []
    assert [r["id"] for r in perso["today"]["reminders_later"]] == ["r-later"]
    assert "t-pro" not in [t["id"] for t in perso["today"]["tasks"]]
    pro = await overview(hub, "?space=pro")
    assert pro["counts"]["attention"] == 11 and pro["today"]["meals"] is None
    assert pro["today"]["last_workout"] is None and [t["id"] for t in pro["today"]["tasks"]] == [
        "t-pro"
    ]
    assert pro["since_yesterday"] and pro["recent_sessions"]


async def test_every_review_and_run_shown_is_one_the_dev_activity_lists(hub):
    dev = await hub.dev()
    body = await overview(hub)
    listed = {("review", r["id"]) for r in dev["reviews"]} | {
        ("build", b["id"]) for b in dev["builds"]
    }
    shown = {
        (item["kind"], item["id"])
        for key in ("attention", "running", "news", "since_yesterday", "ready")
        for item in body[key]
        if item["kind"] in ("review", "build")
    }
    assert shown <= listed
    # Both hosts, and rows only the shared snapshot holds.
    assert {("review", "Shop-shop-api-81"), ("review", "acme-gadgets-78")} <= listed
    assert {("build", build_id(BUILDS + "101")), ("build", build_id(RUNS + "501"))} <= listed


async def test_with_the_dev_activity_off_the_notes_still_render(hub):
    hub.app.state.hub_pr_snapshot = None
    body = await overview(hub)
    shown = [i for key in ("attention", "running", "news", "ready") for i in body[key]]
    assert {item["kind"] for item in shown} <= {"reminder", "handoff"}
    assert body["since_yesterday"] == []
    assert "github" not in body["sources"] and "ado" not in body["sources"]
    assert body["sources"]["notes"] and body["today"]["reminders_later"]


async def test_a_later_feature_plugs_its_items_in(hub):
    async def parcels(request, ctx):
        item = hub_overview._item("task", "p1", "perso", "Parcel at the locker", "due", "ok")
        return {"news": [item], "unknown": [item]}

    async def broken(request, ctx):
        raise RuntimeError("down")

    hub.app.state.hub_overview_extras = [broken, parcels]
    body = await overview(hub)
    assert ("task", "p1", "due") in kinds(body["news"])
    assert "unknown" not in body


async def test_recent_sessions_follow_their_space(hub):
    hub.app.state.hub_sessions.space = lambda: "perso"
    assert (await overview(hub, "?space=perso"))["recent_sessions"]
    assert (await overview(hub, "?space=pro"))["recent_sessions"] == []


async def test_a_handoff_the_assistant_works_on_needs_you_only_when_its_job_asks(
    tmp_path, github, http, clock
):
    for name, status in (("h-job-asks", "needs-you"), ("h-job-runs", "running")):
        github.set(
            f"handoffs/{name}.md",
            note(
                title=name,
                **{"from": "iphone"},
                date="2026-11-26 11:00",
                assistant_job="job-1",
                status=status,
            ),
        )
    hub = await overview_hub(tmp_path, http, clock)
    body = await overview(hub)
    assert ("handoff", "h-job-asks", "needs_you") in kinds(body["attention"])
    everywhere = [i["id"] for key in ("attention", "running", "news") for i in body[key]]
    assert "h-job-runs" not in everywhere


async def test_without_a_config_repo_the_rest_still_renders(tmp_path, http, clock):
    hub = await overview_hub(tmp_path, http, clock, cache=False)
    hub.app.state.meals = hub.app.state.guides = None
    body = await overview(hub)
    assert (
        body["attention"] == body["running"] == body["news"] == []
        and body["counts"]["attention"] == 0
    )
    assert body["today"] == {
        "reminders_later": [],
        "tasks": [],
        "meals": None,
        "last_workout": None,
        "workout_schedule": None,
    }
    assert body["recent_sessions"] == [] and body["sources"] == {}


async def test_an_unchanged_overview_answers_304_within_the_minute(hub, clock):
    first = await hub.call("GET", "/overview")
    clock.now = clock.now.replace(second=40)
    again = await hub.call("GET", "/overview", headers={"If-None-Match": first.headers["ETag"]})
    assert again.status_code == 304
    assert (await hub.call("GET", "/overview?space=nope")).status_code == 400


# --- Reminder times ----------------------------------------------------------------------


NOW = datetime(2026, 11, 26, 15, 30)


@pytest.mark.parametrize(
    ("meta", "expected"),
    [
        ({"on": "2026-11-26 17:00"}, "2026-11-26 17:00"),
        ({"on": "2026-11-27"}, "2026-11-27"),
        ({"on": "2026-11-26"}, None),
        ({"on": "2026-11-26 09:00"}, None),
        ({"on": ""}, None),
        ({"on": "2026-11-01", "every": "day", "times": "08:00, 18:00"}, "2026-11-26 18:00"),
        (
            {"on": "2026-11-01", "every": "day", "times": "08:00", "done": "2026-11-26"},
            "2026-11-27 08:00",
        ),
        ({"on": "2026-11-01 09:00", "every": "weekday"}, "2026-11-27 09:00"),
        ({"on": "2026-11-01 09:00", "every": "monday"}, "2026-11-30 09:00"),
        ({"on": "2026-12-10", "every": "day"}, "2026-12-10 09:00"),
        ({"on": "2026-11-01", "every": "day", "until": "2026-11-26"}, None),
        ({"on": "2026-11-15 09:00", "every": "month"}, "2026-12-15 09:00"),
        ({"on": "2026-11-01", "every": "0 days"}, None),
        ({"on": "garbage", "every": "day"}, None),
    ],
)
def test_next_time(meta, expected):
    assert next_time(meta, NOW) == expected


def test_note_state():
    assert note_state({"on": "2026-11-26 09:00"}, NOW) == "due"
    assert note_state({"on": "2026-11-26 17:00"}, NOW) == "later"
    assert note_state({"on": "2026-11-01", "every": "day", "until": "2026-11-20"}, NOW) == "expired"


def test_the_overview_router_has_one_route():
    assert [route.path for route in hub_overview.router.routes] == ["/hub/v1/overview"]


GADGETS = "https://github.com/acme/gadgets/pull/"


def followed(url: str, **fields) -> str:
    """A record of someone else's PR the user follows, its required CI failed."""
    return json.dumps(
        {
            "url": url,
            "added": "2026-11-25T08:00Z",
            "checked": "2026-11-26T10:00Z",
            "seen": {
                "title": "feat: gizmo",
                "description": "Adds the gizmo.",
                "status": "open",
                "target": "main",
                "source": "feat/gizmo",
                "conflicts": False,
                "votes": {},
                "comments": {},
                "updated": "2026-11-26T11:00Z",
                "checks": {"build": {"state": "failed", "required": None}},
            },
            **fields,
        }
    )


@pytest.mark.parametrize(
    "why", [{"auto": "involved", "note": "involves you"}, {"note": "review requested"}]
)
async def test_a_followed_review_request_is_one_row_with_both_statuses(hub, github, why):
    github.set(f"pr-watch/{rid(GADGETS + '78')}.json", followed(GADGETS + "78", **why))
    await hub.cache.refresh("poll")
    body = await overview(hub)
    rows = [item for item in body["attention"] if item["ref"] == "gadgets #78"]
    assert rows == [
        {
            "kind": "pr",
            "id": rid(GADGETS + "78"),
            "space": "pro",
            "title": "feat: gizmo",
            "ref": "gadgets #78",
            "reason": "review_requested",
            "severity": 4,
            "tone": "pending",
            "host": "github",
            "at": "2026-11-26T11:00:00Z",
            "unread": False,
            "also": ["ci_failing"],
        }
    ]
    assert body["counts"]["attention"] == 15
    # The row opens the PR's full detail, which says its review is asked; no fix asked.
    dev = (await hub.call("GET", "/dev", "mac")).json()
    pr = next(pr for pr in dev["prs"] if pr["id"] == rid(GADGETS + "78"))
    assert (pr["waiting_code"], pr["attention"], pr["tone"]) == ("ci_fix", False, "quiet")
    assert pr["review_requested"] and pr["checks"][0]["state"] == "failed"
    assert not any(other["review_requested"] for other in dev["prs"] if other is not pr)


def as_user(hub, login: str = "ana") -> None:
    """The server's GitHub token, its login known (the user's)."""
    host = SimpleNamespace(login=login)
    hub.app.state.hub_github = SimpleNamespace(host=host, freshness=lambda: dict(NEVER_ASKED))


async def test_only_a_comment_naming_the_user_raises_a_followed_review_request(hub, github):
    as_user(hub)
    record = json.loads(followed(GADGETS + "78", auto="involved"))
    record["unread"] = ["new comment by jane: please rename this"]
    github.set(f"pr-watch/{rid(GADGETS + '78')}.json", json.dumps(record))
    await hub.cache.refresh("poll")
    rows = [i for i in (await overview(hub))["attention"] if i["ref"] == "gadgets #78"]
    assert [(r["severity"], r["tone"], r["unread"], r["also"]) for r in rows] == [
        (4, "pending", True, ["ci_failing"])
    ]
    record["unread"].append("new comment by jane: @ana what do you think?")
    github.set(f"pr-watch/{rid(GADGETS + '78')}.json", json.dumps(record))
    await hub.cache.refresh("poll")
    rows = [i for i in (await overview(hub))["attention"] if i["ref"] == "gadgets #78"]
    assert [(r["kind"], r["severity"], r["tone"], r["unread"], r["also"]) for r in rows] == [
        ("pr", 2, "attention", True, ["ci_failing", "unread_comment"])
    ]


async def test_the_authors_answer_to_the_users_review_is_news_not_a_task(hub, github):
    """What kept reviewed PRs in "À traiter": the author answering the user's review
    comments ("Fixed in …") on a PR the user follows for its review."""
    as_user(hub)
    record = json.loads(followed(GADGETS + "79", auto="involved"))
    record["seen"]["checks"] = {"build": {"state": "passed", "required": None}}
    record["seen"]["conflicts"] = True
    record["seen"]["votes"] = {"ana": "changes requested"}
    record["unread"] = ["new comment by jane on src/a.py: Confirmed and fixed in 1a2b3c4."]
    record["newsAt"] = "2026-11-26T12:00Z"
    github.set(f"pr-watch/{rid(GADGETS + '79')}.json", json.dumps(record))
    await hub.cache.refresh("poll")
    body = await overview(hub)
    assert rid(GADGETS + "79") not in {item["id"] for item in body["attention"]}
    assert ("pr", rid(GADGETS + "79"), "commented") in kinds(body["news"])
    # Its news fades a day after it came (the clock reads 2026-11-26 14:30 UTC).
    record["newsAt"] = "2026-11-25T14:29Z"
    github.set(f"pr-watch/{rid(GADGETS + '79')}.json", json.dumps(record))
    await hub.cache.refresh("poll")
    assert rid(GADGETS + "79") not in {item["id"] for item in (await overview(hub))["news"]}


async def test_a_failed_ci_asks_a_fix_only_on_the_users_own_prs(hub, github):
    github.set(f"pr-watch/{rid(GADGETS + '90')}.json", followed(GADGETS + "90", auto="involved"))
    github.set(f"pr-watch/{rid(GADGETS + '91')}.json", followed(GADGETS + "91", auto="opened"))
    github.set(f"pr-watch/{rid(GADGETS + '92')}.json", followed(GADGETS + "92"))
    await hub.cache.refresh("poll")
    reasons = {item["id"]: item["reason"] for item in (await overview(hub))["attention"]}
    assert rid(GADGETS + "90") not in reasons
    assert reasons[rid(GADGETS + "91")] == "ci_fix"
    # A record pr-watch's own tracking wrote without saying why is the user's, as before.
    assert reasons[rid(GADGETS + "92")] == "ci_fix"
