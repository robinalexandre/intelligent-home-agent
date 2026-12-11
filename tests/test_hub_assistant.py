"""What the Lineup app hands to the assistant (docs/hub-api.md §9.5, §6.2)."""

import asyncio
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from lineup_agent import hub_assistant, main
from lineup_agent.guides import GuideStore, validate_guide
from lineup_agent.hub import RateLimiter
from lineup_agent.hub_assistant import AssistantRequests, job_stopped
from lineup_agent.hub_assistant import router as assistant_router
from lineup_agent.jobs import REPORT_RUBRIC, REVIEW_RUBRIC, Job
from lineup_agent.tools.assistant_reminders import parse
from lineup_agent.tools.base import ToolError
from tests.test_hub_notes import (  # noqa: F401 (fixtures)
    BASE,
    H,
    assert_error,
    by_id,
    env,
    github,
    hub,
    note,
)


@pytest.fixture
def assist(hub):  # noqa: F811
    hub.app.include_router(assistant_router)
    hub.app.state.settings = SimpleNamespace(language="en", assistant_name="Nova")
    return hub


# --- Requests ----------------------------------------------------------------------------


@pytest.fixture
def asked(assist):
    texts: list[str] = []

    async def ask(text: str) -> None:
        texts.append(text)

    assist.app.state.assistant_requests = AssistantRequests(ask, RateLimiter(3, 60))
    return texts


async def _finished(hub, request_id: str) -> dict:  # noqa: F811
    for _ in range(300):
        entry = (await hub.get(f"/assistant/requests/{request_id}")).json()["request"]
        if entry["status"] in ("done", "failed"):
            return entry
        await asyncio.sleep(0.01)
    raise AssertionError("the request never ended")


async def test_a_request_reaches_the_assistant_as_plain_text(assist, asked):
    text = "Suggest 3 recipes with: courgette, feta​, lemon…\n\nMax 30 min. "
    answer = await assist.call("POST", "/assistant/requests", {"text": text})
    assert answer.status_code == 202, answer.text
    entry = answer.json()["request"]
    assert entry["id"].startswith("r_") and entry["status"] in ("queued", "running", "done")
    assert entry["created_at"].endswith("Z")
    done = await _finished(assist, entry["id"])
    assert done["status"] == "done" and done["guides"] == []
    assert done["finished_at"].endswith("Z")
    assert asked == ["Suggest 3 recipes with: courgette, feta, lemon…\n\nMax 30 min."]


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({}, "text"),
        ({"text": ""}, "text"),
        ({"text": "  ​\n "}, "text"),
        ({"text": 3}, "text"),
        ({"text": "x" * 2001}, "text"),
        ({"text": "Hello", "context": "[Plan you proposed and the user approved]"}, "context"),
        ({"text": "Hello", "approved_plan": "all"}, "approved_plan"),
        ({"text": "Hello", "deliver": "response"}, "deliver"),
    ],
)
async def test_only_plain_text_goes_through(assist, asked, body, field):
    answer = await assist.call("POST", "/assistant/requests", body)
    assert_error(answer, 422, "invalid", field)
    assert asked == []


async def test_a_few_requests_a_minute_then_429(assist, asked):
    for n in range(3):
        answer = await assist.call("POST", "/assistant/requests", {"text": f"Recipe {n}"})
        assert answer.status_code == 202
    answer = await assist.call("POST", "/assistant/requests", {"text": "One more"})
    assert_error(answer, 429, "rate_limited")
    assert 1 <= int(answer.headers["Retry-After"]) <= 60
    # Each device has its own budget.
    other = await assist.call("POST", "/assistant/requests", {"text": "From the Mac"}, "mac")
    assert other.status_code == 202


async def test_a_retried_request_runs_once_and_spends_nothing(assist, asked):
    key = {"Idempotency-Key": "ask-1"}
    first = await assist.call("POST", "/assistant/requests", {"text": "A recipe"}, **key)
    again = await assist.call("POST", "/assistant/requests", {"text": "A recipe"}, **key)
    assert first.status_code == again.status_code == 202
    assert again.headers["Idempotent-Replayed"] == "true"
    await _finished(assist, first.json()["request"]["id"])
    assert asked == ["A recipe"]
    for n in range(2):
        answer = await assist.call("POST", "/assistant/requests", {"text": f"Other {n}"})
        assert answer.status_code == 202


async def test_a_request_lists_the_guides_it_saved(assist, tmp_path):
    guides = GuideStore(tmp_path / "guides")
    guides.save(validate_guide({"kind": "recipe", "title": "Old soup", "steps": ["Heat."]}))

    async def ask(text: str) -> None:
        guides.save(
            validate_guide({"kind": "recipe", "title": "Courgette gratin", "steps": ["Bake."]})
        )

    assist.app.state.assistant_requests = AssistantRequests(ask, guides=guides)
    answer = await assist.call("POST", "/assistant/requests", {"text": "A gratin, please"})
    done = await _finished(assist, answer.json()["request"]["id"])
    assert done["status"] == "done" and done["guides"] == ["courgette-gratin"]


async def test_a_failed_request_says_so(assist):
    async def ask(text: str) -> None:
        raise RuntimeError("down")

    assist.app.state.assistant_requests = AssistantRequests(ask)
    answer = await assist.call("POST", "/assistant/requests", {"text": "A recipe"})
    assert (await _finished(assist, answer.json()["request"]["id"]))["status"] == "failed"


async def test_without_a_chat_requests_are_off(assist):
    for state in (None, AssistantRequests(None)):
        assist.app.state.assistant_requests = state
        answer = await assist.call("POST", "/assistant/requests", {"text": "x"})
        assert_error(answer, 503, "disabled")
        assert_error(await assist.get("/assistant/requests/r_0123456789ab"), 503, "disabled")


async def test_an_unknown_request_is_not_found_and_only_an_app_may_ask(assist, asked):
    assert_error(await assist.get("/assistant/requests/r_0123456789ab"), 404, "not_found")
    for device, status, code in ((None, 401, "unauthorized"), ("uploader", 403, "forbidden")):
        answer = await assist.call("POST", "/assistant/requests", {"text": "x"}, device)
        assert_error(answer, status, code)


def test_a_request_is_answered_in_the_chat_under_a_copy_of_it():
    sent: list[str] = []
    asked: list[str] = []

    class Channel:
        async def send(self, text: str, reply_to=None) -> None:
            sent.append(text)

    class Session:
        name = "telegram"
        channel = Channel()

        async def request(self, text: str, context=None, files=None, *, scheduled=False):
            # The user's own message: neither scheduled nor carrying a context.
            assert (context, files, scheduled) == (None, None, False)
            asked.append(text)
            return "Here are 3 recipes."

    state = SimpleNamespace(chats={"telegram": Session()}, settings=SimpleNamespace(language="en"))
    asyncio.run(main.ask_from_app(SimpleNamespace(state=state), "Three recipes\nwith feta"))
    assert sent == ["📱 From Lineup\n> Three recipes\n> with feta"]
    assert asked == ["Three recipes\nwith feta"]


# --- A handoff sent to a coding job ------------------------------------------------------


class FakeJob(SimpleNamespace):
    pass


class FakeJobs:
    """JobRunner.start and ask, recorded."""

    def __init__(self, fails: int = 0) -> None:
        self.started: list[tuple] = []
        self.rubrics: list[str | None] = []
        self.fails = fails
        self.asked: list[tuple] = []
        self.closed: set[str] = set()

    async def start(
        self,
        title,
        request,
        repo="",
        branch="",
        complexity="normal",
        *,
        quiet=False,
        announce=False,
        rubric=None,
    ):
        if self.fails:
            self.fails -= 1
            raise ToolError("the backend is down")
        self.started.append((title, request, repo, branch, complexity, announce))
        self.rubrics.append(rubric)
        return FakeJob(id=f"j{len(self.started):03d}", title=title)

    async def ask(self, job_id, text, *, announce=False) -> None:
        if job_id in self.closed:
            raise ToolError(f"Job {job_id} is failed: start a new one.")
        self.asked.append((job_id, text, announce))

    async def stop(self, job_id):
        if job_id not in {f"j{n:03d}" for n in range(1, len(self.started) + 1)}:
            raise ToolError(f"No job {job_id}.")
        self.closed.add(job_id)


def _stopped_job(job_id="j001", status="done", report="Done: no blocker.") -> Job:
    return Job(job_id, "t", "r", "s", status=status, report=report)


PLAIN = f"{H}2026-11-26-plain.md"
PLAIN_DONE = f"{H}done/2026-11-26-plain.md"
SENT_LINE = "- 2026-11-26 10:00 · iphone: Sent to Nova: job j001\n"


def _jobs(hub, **kwargs) -> FakeJobs:  # noqa: F811
    jobs = FakeJobs(**kwargs)
    hub.app.state.jobs = jobs
    hub.app.state.hub_reply_hook = hub_assistant.answer_job
    return jobs


async def _rewrite(hub, path: str, body: str | None = None, **fields: str) -> None:  # noqa: F811
    meta, current = parse(hub.github.text(path))
    hub.github.set(path, note({**meta, **fields}, body or current))
    await hub.cache.refresh_paths([path])


async def _sent(hub) -> FakeJobs:  # noqa: F811
    jobs = _jobs(hub)
    assert (await hub.call("POST", "/handoffs/2026-11-26-plain/assistant")).status_code == 200
    return jobs


async def test_a_handoff_sent_to_the_assistant_starts_a_job_and_is_marked(assist):
    jobs = _jobs(assist)
    answer = await assist.call("POST", "/handoffs/2026-11-26-plain/assistant")
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert (body["job"], body["started"], body["handoff"]["assistant_job"]) == (
        "j001",
        True,
        "j001",
    )
    [(title, request, repo, branch, complexity, announce)] = jobs.started
    assert (title, repo, branch, complexity, announce) == (
        "Continue the importer",
        "acme/widgets",
        "feat/import/csv",
        "normal",
        True,
    )
    # A note without scope is read as edit.
    assert request.startswith(hub_assistant.SCOPE_SENTENCES["edit"])
    assert "handoffs/2026-11-26-plain.md" in request
    assert "## Goal\n\nFinish it." in request and "## Next steps\n\nTests." in request
    text = assist.github.text(PLAIN)
    # The assistant works on it now: no computer picks it up.
    assert parse(text)[0]["assistant_job"] == "j001" and parse(text)[0]["for"] == "nova"
    assert text.endswith(f"## Replies\n\n{SENT_LINE}")
    listed = by_id((await assist.get("/handoffs")).json()["handoffs"])
    assert listed["2026-11-26-plain"]["assistant_job"] == "j001"
    assert listed["2026-11-24-phone"]["assistant_job"] is None


async def test_a_handoff_already_sent_answers_its_job(assist):
    jobs = _jobs(assist)
    first = (await assist.call("POST", "/handoffs/2026-11-26-plain/assistant")).json()
    writes = len(assist.github.writes())
    again = await assist.call("POST", "/handoffs/2026-11-26-plain/assistant", device="mac")
    assert again.status_code == 200, again.text
    assert (again.json()["job"], again.json()["started"]) == ("j001", False)
    assert again.json()["handoff"]["assistant_job"] == first["handoff"]["assistant_job"]
    assert len(jobs.started) == 1 and len(assist.github.writes()) == writes


async def test_a_send_repeated_with_its_key_is_replayed(assist):
    jobs = _jobs(assist)
    key = {"Idempotency-Key": "send-1"}
    first = await assist.call("POST", "/handoffs/2026-11-26-plain/assistant", **key)
    again = await assist.call("POST", "/handoffs/2026-11-26-plain/assistant", **key)
    assert first.status_code == again.status_code == 200
    assert again.headers["Idempotent-Replayed"] == "true"
    assert again.json() == first.json()
    assert len(jobs.started) == 1
    assert assist.github.text(PLAIN).count("Sent to Nova") == 1


@pytest.mark.parametrize("scope", ["read", "review", "edit", "push"])
async def test_the_note_scope_is_a_constraint_of_the_job(assist, scope):
    jobs = _jobs(assist)
    await _rewrite(assist, PLAIN, scope=scope)
    answer = await assist.call("POST", "/handoffs/2026-11-26-plain/assistant")
    assert answer.status_code == 200, answer.text
    request = jobs.started[0][1]
    sentences = hub_assistant.SCOPE_SENTENCES
    assert sentences[scope] in request
    assert not any(sentences[other] in request for other in set(sentences) - {scope})
    # A report or a posted review is graded as such, not as a pull request.
    assert jobs.rubrics[0] == {"read": REPORT_RUBRIC, "review": REVIEW_RUBRIC}.get(scope)


async def test_what_is_never_sent_to_a_job(assist):
    jobs = _jobs(assist)
    assert_error(
        await assist.call("POST", "/handoffs/2026-11-24-phone/assistant"), 409, "needs_repo"
    )
    assert_error(
        await assist.call("POST", "/handoffs/2026-11-25-run/assistant"), 409, "runs_by_itself"
    )
    assert_error(await assist.call("POST", "/handoffs/2026-11-20-old/assistant"), 404, "not_found")
    forbidden = await assist.call("POST", "/handoffs/2026-11-26-plain/assistant", device="uploader")
    assert_error(forbidden, 403, "forbidden")
    stale = await assist.call(
        "POST", "/handoffs/2026-11-26-plain/assistant", **{"If-Match": '"0000"'}
    )
    assert_error(stale, 412, "changed_elsewhere")
    await _rewrite(assist, PLAIN, scope="ops")
    assert_error(
        await assist.call("POST", "/handoffs/2026-11-26-plain/assistant"), 409, "ops_scope"
    )
    assert jobs.started == [] and assist.github.writes() == []


async def test_a_send_needs_the_jobs_on(assist):
    answer = await assist.call("POST", "/handoffs/2026-11-26-plain/assistant")
    assert_error(answer, 503, "jobs_off")
    assert assist.github.writes() == []


async def test_a_long_handoff_loses_its_other_sections_first(assist):
    jobs = _jobs(assist)
    long = "## Goal\n\nFinish it.\n\n## Where it stands\n\n" + "x" * 7000
    await _rewrite(assist, PLAIN, body=f"{long}\n\n## Next steps\n\nTests.")
    answer = await assist.call("POST", "/handoffs/2026-11-26-plain/assistant")
    assert answer.status_code == 200, answer.text
    request = jobs.started[0][1]
    assert len(request) <= hub_assistant.MAX_REQUEST_CHARS
    assert "Finish it." in request and "Tests." in request and "xxx" not in request
    assert "Left out for length: Where it stands." in request
    await _rewrite(
        assist, f"{H}2026-11-24-phone.md", repo="acme/widgets", body="## Goal\n\n" + "y" * 7000
    )
    too_long = await assist.call("POST", "/handoffs/2026-11-24-phone/assistant")
    assert_error(too_long, 422, "too_long")
    assert len(jobs.started) == 1


async def test_a_job_whose_record_failed_is_recorded_on_the_retry(assist, monkeypatch):
    jobs = _jobs(assist)
    replace = assist.cache.writer.replace
    failures = [ToolError("GitHub unavailable")]

    async def flaky(current, text, why):
        if failures:
            raise failures.pop()
        await replace(current, text, why)

    monkeypatch.setattr(assist.cache.writer, "replace", flaky)
    path = "/handoffs/2026-11-26-plain/assistant"
    assert_error(await assist.call("POST", path), 502, "upstream")
    answer = await assist.call("POST", path)
    assert answer.status_code == 200, answer.text
    assert (answer.json()["job"], answer.json()["started"]) == ("j001", True)
    assert len(jobs.started) == 1
    assert parse(assist.github.text(PLAIN))[0]["assistant_job"] == "j001"


async def test_a_job_that_does_not_start_writes_nothing(assist):
    _jobs(assist, fails=1)
    assert_error(await assist.call("POST", "/handoffs/2026-11-26-plain/assistant"), 502, "upstream")
    assert assist.github.writes() == []


async def test_a_job_that_ended_closes_its_handoff(assist):
    await _sent(assist)
    await job_stopped(assist.app, _stopped_job(report="Approved.\n\nNo blocker."))
    assert PLAIN not in assist.github.files
    meta, body = parse(assist.github.text(PLAIN_DONE))
    assert meta["closed"] == "2026-11-26 10:00" and "status" not in meta
    assert body.endswith("- 2026-11-26 10:00 · nova: Approved. No blocker.")
    listed = by_id((await assist.get("/handoffs?include=done")).json()["handoffs"])
    assert listed["2026-11-26-plain"]["state"] == "done"


async def test_a_job_that_waits_leaves_its_handoff_waiting_and_the_reply_answers_it(assist):
    jobs = await _sent(assist)
    await job_stopped(assist.app, _stopped_job(status="idle", report="Which base?"))
    assert parse(assist.github.text(PLAIN))[0]["status"] == "needs-you"
    listed = by_id((await assist.get("/handoffs")).json()["handoffs"])
    assert listed["2026-11-26-plain"]["waits_for_you"] is True
    answer = await assist.call("POST", "/handoffs/2026-11-26-plain/reply", {"text": "main"})
    assert answer.status_code == 200, answer.text
    assert jobs.asked == [("j001", "main", True)]
    meta, body = parse(assist.github.text(PLAIN))
    assert "status" not in meta
    assert body.endswith("nova: Which base?\n- 2026-11-26 10:00 · iphone: main")
    assert answer.json()["handoff"]["waits_for_you"] is False


REVIEW_URL = "https://github.com/acme/widgets/pull/3#pullrequestreview-42"


async def _review_sent(hub) -> None:  # noqa: F811
    await _rewrite(hub, PLAIN, scope="review", pr="https://github.com/acme/widgets/pull/3")
    await _sent(hub)


async def test_a_job_that_posted_its_review_closes_its_handoff(assist):
    await _review_sent(assist)
    job = _stopped_job(status="idle", report="Approved.")
    job.stop, job.review_url = "report", REVIEW_URL
    await job_stopped(assist.app, job)
    assert PLAIN not in assist.github.files
    meta, body = parse(assist.github.text(PLAIN_DONE))
    assert meta["closed"] == "2026-11-26 10:00" and "status" not in meta
    assert body.endswith("nova: Approved.")


@pytest.mark.parametrize(
    ("status", "stop", "url", "left"),
    [
        ("idle", "question", REVIEW_URL, "needs-you"),
        ("idle", "report", "", "needs-you"),
        ("idle", "unfinished", "", "needs-you"),
        ("failed", "report", REVIEW_URL, "failed"),
    ],
)
async def test_a_review_job_that_did_not_finish_stays_open(assist, status, stop, url, left):
    await _review_sent(assist)
    job = _stopped_job(status=status, report="Stuck.")
    job.stop, job.review_url = stop, url
    await job_stopped(assist.app, job)
    assert parse(assist.github.text(PLAIN))[0]["status"] == left


async def test_another_job_that_links_a_review_stays_open(assist):
    await _sent(assist)
    job = _stopped_job(status="idle")
    job.stop, job.review_url = "report", REVIEW_URL
    await job_stopped(assist.app, job)
    assert parse(assist.github.text(PLAIN))[0]["status"] == "needs-you"


async def test_a_failed_job_keeps_its_handoff_open_and_a_reply_only_adds_a_line(assist):
    jobs = await _sent(assist)
    await job_stopped(assist.app, _stopped_job(status="failed", report="Boom."))
    assert parse(assist.github.text(PLAIN))[0]["status"] == "failed"
    jobs.closed.add("j001")
    answer = await assist.call("POST", "/handoffs/2026-11-26-plain/reply", {"text": "retry"})
    assert answer.status_code == 200, answer.text
    assert jobs.asked == [] and parse(assist.github.text(PLAIN))[0]["status"] == "failed"


async def test_a_reply_to_a_job_that_does_not_wait_does_not_reach_it(assist):
    jobs = await _sent(assist)
    answer = await assist.call("POST", "/handoffs/2026-11-26-plain/reply", {"text": "hi"})
    assert answer.status_code == 200 and jobs.asked == []


async def test_a_stop_of_another_job_changes_no_handoff(assist):
    await _sent(assist)
    writes = len(assist.github.writes())
    await job_stopped(assist.app, _stopped_job(job_id="beef"))
    assert len(assist.github.writes()) == writes


async def test_a_job_report_holding_a_secret_is_masked_on_the_note(assist):
    await _sent(assist)
    token = "ghp_" + "a1B2" * 9
    await job_stopped(assist.app, _stopped_job(report=f"Pushed with {token}"))
    text = assist.github.text(PLAIN_DONE)
    assert token not in text and "Pushed with [redacted]" in text


# --- A job run again with other settings -------------------------------------------------


async def _came_back(hub, status="needs-you") -> FakeJobs:  # noqa: F811
    jobs = await _sent(hub)
    await job_stopped(hub.app, _stopped_job(status="idle" if status == "needs-you" else status))
    return jobs


async def test_a_job_that_came_back_runs_again_in_another_repo(assist):
    jobs = await _came_back(assist)
    item = (await assist.get("/handoffs/2026-11-26-plain")).json()["handoff"]
    assert (item["rescopable"], item["copyable"]) == (True, True)
    asked = {"repo": "acme/gadgets", "scope": "push", "text": "The API lives there"}
    answer = await assist.call(
        "POST", "/handoffs/2026-11-26-plain/scope", asked, **{"If-Match": item["rev"]}
    )
    assert answer.status_code == 200, answer.text
    rerun = answer.json()["handoff"]
    assert "replaces" not in answer.json() and rerun["id"] == "2026-11-26-plain"
    assert (rerun["repo"], rerun["branch"], rerun["scope"], rerun["assistant_job"]) == (
        "acme/gadgets",
        None,
        "push",
        "j002",
    )
    assert (rerun["status"], rerun["rescopable"], rerun["waits_for_you"]) == (None, False, False)
    # A new repo starts from its default branch; the user's words reach the new job.
    title, request, repo, branch, _, announce = jobs.started[1]
    assert (repo, branch, announce) == ("acme/gadgets", "", True)
    assert request.startswith(hub_assistant.SCOPE_SENTENCES["push"])
    assert "iphone: The API lives there" in request and jobs.rubrics[1] is None
    assert "j001" in jobs.closed
    text = assist.github.text(PLAIN)
    assert text.endswith(
        "- 2026-11-26 10:00 · iphone: The API lives there\n"
        "- 2026-11-26 10:00 · iphone: Sent to Nova again: job j002, repo acme/gadgets, branch "
        "none, scope push (before: acme/widgets, feat/import/csv, edit).\n"
    )
    # What the old job says now changes nothing; the new one comes back to the note.
    await job_stopped(assist.app, _stopped_job(job_id="j001", status="idle"))
    assert "status" not in parse(assist.github.text(PLAIN))[0]
    await job_stopped(assist.app, _stopped_job(job_id="j002", status="failed", report="No."))
    assert parse(assist.github.text(PLAIN))[0]["status"] == "failed"


async def test_a_failed_job_runs_again_with_a_narrower_scope_on_its_branch(assist):
    jobs = await _came_back(assist, status="failed")
    answer = await assist.call("POST", "/handoffs/2026-11-26-plain/scope", {"scope": "read"})
    assert answer.status_code == 200, answer.text
    _, request, repo, branch, _, _ = jobs.started[1]
    assert (repo, branch) == ("acme/widgets", "feat/import/csv")
    assert request.startswith(hub_assistant.SCOPE_SENTENCES["read"])
    assert jobs.rubrics[1] == REPORT_RUBRIC


async def test_what_never_runs_again_here(assist):
    url = "/handoffs/2026-11-26-plain/scope"
    _jobs(assist)
    # Not sent to a job yet, and a run note on a computer: nothing to run again here.
    assert_error(await assist.call("POST", url, {"scope": "push"}), 409, "not_rescopable")
    run = await assist.call("POST", "/handoffs/2026-11-25-run/scope", {"scope": "push"})
    assert_error(run, 409, "not_rescopable")
    jobs = await _sent(assist)
    # A job still at work is not run again.
    assert_error(await assist.call("POST", url, {"scope": "push"}), 409, "not_rescopable")
    await job_stopped(assist.app, _stopped_job(status="idle"))
    for body, field in (
        ({}, "scope"),
        ({"scope": "edit"}, "scope"),
        ({"repo": "acme/widgets"}, "repo"),
        ({"repo": "none"}, "repo"),
        ({"repo": "widgets"}, "repo"),
        ({"branch": "-x"}, "branch"),
        ({"scope": "ops"}, "scope"),
        ({"scope": "review"}, "scope"),
        ({"scope": "push", "text": 3}, "text"),
    ):
        assert_error(await assist.call("POST", url, body), 422, "invalid", field)
    stale = await assist.call("POST", url, {"scope": "push"}, **{"If-Match": '"0000"'})
    assert_error(stale, 412, "changed_elsewhere")
    assert len(jobs.started) == 1


async def test_a_rerun_needs_the_jobs_on(assist):
    await _came_back(assist)
    assist.app.state.jobs = None
    answer = await assist.call("POST", "/handoffs/2026-11-26-plain/scope", {"scope": "push"})
    assert_error(answer, 503, "jobs_off")


# --- Wiring ------------------------------------------------------------------------------


def test_the_features_follow_the_chat_and_the_jobs():
    async def ask(text: str) -> None:
        return None

    class Runner:
        listeners: list = []

        def on_stop(self, listener) -> None:
            self.listeners.append(listener)

    app = SimpleNamespace(state=SimpleNamespace())
    assert hub_assistant.open_assistant(app, None, None) == set()
    assert not hasattr(app.state, "hub_reply_hook")
    runner = Runner()
    assert hub_assistant.open_assistant(app, ask, runner) == {"requests", "jobs"}
    assert app.state.assistant_requests.enabled and app.state.jobs is runner
    assert app.state.hub_reply_hook is hub_assistant.answer_job and len(runner.listeners) == 1


def test_the_app_offers_requests_only_with_a_chat(env, monkeypatch):  # noqa: F811
    # Not even the app's own chat.
    monkeypatch.setenv("HUB_CHAT", "false")
    main.get_settings.cache_clear()
    with TestClient(main.app) as client:
        assert client.app.state.assistant_requests.enabled is False
        features = client.get(f"{BASE}/about").json()["features"]
        assert "requests" not in features and "jobs" not in features
