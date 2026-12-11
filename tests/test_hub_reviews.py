"""A review run on a computer closes its handoff once its report is in (docs/hub.md)."""

import asyncio
import contextlib

import pytest

from lineup_agent.hub_notes import finished_review
from lineup_agent.hub_reviews import ReviewCloser
from lineup_agent.tools.assistant_reminders import parse
from tests.test_hub_notes import H, by_id, github, hub, note  # noqa: F401 (fixtures)

PATH = f"{H}2026-11-26-review.md"
CLOSED = f"{H}done/2026-11-26-review.md"
REPORT = "## Run on mac, 2026-11-26 09:30 · done\n\nReview posted: approved."
META = {
    "title": "Review widgets #3",
    "from": "nova",
    "date": "2026-11-26 09:00",
    "for": "mac",
    "run": "now",
    "scope": "review",
    "status": "done",
    "signed_by": "lineup",
    "signature": "abc",
}


@pytest.fixture
def closer(hub):  # noqa: F811
    closer = ReviewCloser(hub.cache, "Europe/Paris")
    hub.cache.subscribe(closer.on_changes)
    return closer


async def _synced(hub, closer, **fields: str) -> None:  # noqa: F811
    hub.github.set(PATH, note({**META, **fields}, f"## Goal\n\nReview it.\n\n{REPORT}"))
    await hub.cache.refresh("webhook")
    await _settled(closer)


async def _settled(closer) -> None:
    while closer._tasks:
        await asyncio.gather(*closer._tasks)
        await asyncio.sleep(0)


async def test_a_finished_review_closes_and_its_report_stays_readable(hub, closer):  # noqa: F811
    await _synced(hub, closer, status="running")
    assert PATH in hub.github.files
    await _synced(hub, closer)
    assert PATH not in hub.github.files
    assert parse(hub.github.text(CLOSED))[0]["closed"] == "2026-11-26 10:00"
    assert "2026-11-26-review" not in by_id((await hub.get("/handoffs")).json()["handoffs"])
    listed = by_id((await hub.get("/handoffs?include=done")).json()["handoffs"])
    assert listed["2026-11-26-review"]["state"] == "done"
    assert REPORT in listed["2026-11-26-review"]["body"]


@pytest.mark.parametrize(
    "fields",
    [
        {"status": "failed"},
        {"status": "needs-you"},
        {"status": "queued"},
        {"status": ""},
        {"scope": "push"},
        {"scope": "read"},
        {"scope": "push", "review": "yes"},
        {"run": ""},
        {"signed_by": "mac"},
    ],
)
async def test_what_is_not_a_finished_review_stays_open(hub, closer, fields):  # noqa: F811
    await _synced(hub, closer, **fields)
    assert PATH in hub.github.files and CLOSED not in hub.github.files


async def test_a_review_the_assistant_wrote_read_only_closes_too(hub, closer):  # noqa: F811
    await _synced(hub, closer, scope="read", review="yes")
    assert CLOSED in hub.github.files


@pytest.mark.parametrize("by_hand", [False, True])
async def test_a_restored_review_stays_open(hub, closer, by_hand):  # noqa: F811
    if by_hand:
        hub.github.set(CLOSED, note({**META, "closed": "2026-11-26 09:40"}))
        await hub.cache.refresh("webhook")
    else:
        await _synced(hub, closer)
    answer = await hub.call("POST", "/handoffs/2026-11-26-review/restore")
    assert answer.status_code == 200, answer.text
    await _settled(closer)
    await closer.check()
    assert PATH in hub.github.files and CLOSED not in hub.github.files


async def test_a_review_finished_while_the_server_was_down_closes_at_the_start(hub):  # noqa: F811
    hub.github.set(PATH, note(META))
    await hub.cache.refresh("startup")
    run = asyncio.create_task(ReviewCloser(hub.cache, "Europe/Paris").run())
    for _ in range(100):
        if CLOSED in hub.github.files and PATH not in hub.github.files:
            break
        await asyncio.sleep(0.01)
    run.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await run
    assert CLOSED in hub.github.files and PATH not in hub.github.files


async def test_a_note_changed_meanwhile_is_closed_at_the_next_look(hub, closer):  # noqa: F811
    hub.github.races = 1
    await _synced(hub, closer)
    assert PATH in hub.github.files
    await closer.check()
    assert "changed elsewhere" in hub.github.text(CLOSED)


async def test_a_review_holding_a_secret_is_left_open_and_tried_once(hub, closer, caplog):  # noqa: F811
    token = "ghp_" + "a1B2" * 9
    hub.github.set(PATH, note(META, f"Found {token}"))
    await hub.cache.refresh("webhook")
    await _settled(closer)
    await closer.check()
    assert PATH in hub.github.files and caplog.text.count("stays open") == 1


def test_a_note_without_fields_is_no_review():
    assert not finished_review({})
