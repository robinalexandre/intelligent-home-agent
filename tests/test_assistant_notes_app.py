import pytest

from intelligent_home_agent.assistant_notes_app import NotesApp
from intelligent_home_agent.tools import ToolError
from intelligent_home_agent.tools.assistant_notes import _SECRET, with_field
from intelligent_home_agent.tools.assistant_reminders import parse
from tests.test_guides import make_client  # noqa: F401


class FakeRepo:
    """The notes repository, in memory: the same calls and answers as NotesRepo."""

    def __init__(self, files: dict[str, str] | None = None) -> None:
        self.files_ = dict(files or {})

    async def files(self, folder: str, recursive: bool = True) -> list[str]:
        return [
            path
            for path in self.files_
            if path.startswith(f"{folder}/") and (recursive or "/" not in path[len(folder) + 1 :])
        ]

    async def text(self, path: str) -> str:
        if path not in self.files_:
            raise ToolError(f"GitHub could not read {path}: HTTP 404")
        return self.files_[path]

    async def text_if_any(self, path: str) -> str | None:
        return self.files_.get(path)

    async def create(self, folder: str, title: str, text: str, today: str) -> str:
        if _SECRET.search(text):
            raise ToolError("This looks like it contains a key or token: samve it out.")
        path = f"{folder}/{today}-{title.lower().replace(' ', '-')}.md"
        self.files_[path] = text
        return path

    async def put(self, path: str, text: str, why: str) -> None:
        self.files_[path] = text

    async def delete(self, path: str) -> bool:
        return self.files_.pop(path, None) is not None

    async def close(self, path: str, closed_at: str) -> str:
        folder, _, name = path.rpartition("/")
        moved = f"{folder}/past/{name}"
        self.files_[moved] = with_field(self.files_.pop(path), "closed", closed_at)
        return moved

    async def close_for_day(self, path: str, day: str) -> None:
        self.files_[path] = with_field(self.files_[path], "done", day)


SAM = "---\ntitle: Call Sam\non: 2026-01-05\ngroup: Example Co\n---\n\nAbout the quote.\n"
STANDUP = "---\ntitle: Standup\non: 2099-01-01 09:30\nevery: weekday\ntimes: 09:30\n---\n\nNotes.\n"
HANDOFF = (
    "---\ntitle: Finish the page\nfrom: laptop\ndate: 2026-11-20 18:00\nrepo: jo/shop\n"
    "branch: none\n"
    "---\n\n## Goal\n\nFinish.\n"
)
RUNNING = "---\ntitle: Run the tests\nfor: desktop\nrun: now\nstatus: done\n---\n\nTests.\n"


@pytest.fixture
def app(make_client):  # noqa: F811
    client = make_client(GUIDES_ENABLED="true")
    tools = client.app.state.agent.tools
    repo = FakeRepo(
        {
            "reminders/sam.md": SAM,
            "reminders/standup.md": STANDUP,
            "reminders/past/old.md": "---\ntitle: Old\non: 2026-01-01\n---\n\nx\n",
            "handoffs/page.md": HANDOFF,
            "handoffs/run.md": RUNNING,
        }
    )
    tools.notes_app = NotesApp(repo)
    return client, f"/guides/{tools.guides.token()}/api", repo


def test_without_the_notes_the_pages_answer_404(app):
    client, base, _ = app
    client.app.state.agent.tools.notes_app = None
    assert client.get(f"{base}/reminders").status_code == 404


def test_a_wrong_token_sees_nothing(app):
    client, _, _ = app
    assert client.get("/guides/wrong-token-0123456789abcdef/api/reminders").status_code == 404
    assert client.get("/guides/wrong-token-0123456789abcdef/api/handoffs").status_code == 404


def test_the_open_reminders_list_those_due_first_without_the_past_ones(app):
    client, base, repo = app
    reminders = client.get(f"{base}/reminders").json()["reminders"]
    assert [r["id"] for r in reminders] == ["sam", "standup"]
    sam, standup = reminders
    assert sam["due"] and sam["group"] == "Example Co" and sam["details"] == "About the quote."
    assert not standup["due"] and standup["every"] == "weekday"
    assert not sam["expired"] and not standup["expired"]
    repo.files_["reminders/sam.md"] = with_field(SAM, "until", "2026-01-10")
    sam = client.get(f"{base}/reminders/sam").json()["reminder"]
    assert sam["expired"] and not sam["due"]
    assert client.get(f"{base}/reminders/sam").json()["reminder"]["title"] == "Call Sam"
    assert client.get(f"{base}/reminders/nope").status_code == 404
    assert client.get(f"{base}/reminders/..%2Fsecrets").status_code == 404


def test_a_reminder_added_in_the_app_follows_the_skills_format(app):
    client, base, repo = app
    added = client.post(
        f"{base}/reminders",
        json={"title": "Pay  the\ncanteen", "on": "2026-12-01 08:00", "every": "Monday"},
    )
    assert added.status_code == 201
    reminder = added.json()["reminder"]
    meta, body = parse(repo.files_[f"reminders/{reminder['id']}.md"])
    assert meta["title"] == "Pay the canteen"
    assert meta["on"] == "2026-12-01 08:00" and meta["every"] == "monday"
    assert "created" in meta and "until" not in meta
    assert body == "Pay the canteen"


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"title": ""}, "title is required"),
        ({"on": "tomorrow"}, "on must be"),
        ({"until": "2026-12-01 10:00"}, "until must be"),
        ({"every": "sometimes"}, "every is"),
        ({"details": "ghp_abcdefghijklmnopqrstuvwxyz"}, "key or token"),
    ],
)
def test_a_reminder_is_checked_before_it_is_written(app, change, message):
    client, base, _ = app
    answer = client.post(f"{base}/reminders", json={"title": "x", "on": "2026-12-01", **change})
    assert answer.status_code in (422, 502)
    assert message in answer.json()["detail"]


def test_changing_a_reminder_keeps_what_the_app_does_not_show(app):
    client, base, repo = app
    repo.files_["reminders/sam.md"] = with_field(SAM, "machine", "desktop")
    changed = client.put(
        f"{base}/reminders/sam",
        json={
            "title": "Call Sam",
            "on": "2026-02-01",
            "until": "2026-02-10",
            "details": "Soon.",
        },
    )
    assert changed.status_code == 200
    meta, body = parse(repo.files_["reminders/sam.md"])
    assert meta == {
        "title": "Call Sam",
        "on": "2026-02-01",
        "machine": "desktop",
        "until": "2026-02-10",
    }
    assert body == "Soon."

    client.put(f"{base}/reminders/standup", json={"title": "Standup", "on": "2099-01-01"})
    meta, _ = parse(repo.files_["reminders/standup.md"])
    assert "every" not in meta and "times" not in meta


def test_done_moves_a_one_off_to_past_and_closes_a_repeating_one_for_today(app):
    client, base, repo = app
    assert client.post(f"{base}/reminders/sam/done", json={}).json() == {
        "closed": "reminders/past/sam.md"
    }
    assert "reminders/sam.md" not in repo.files_

    assert "closed_for_today" in client.post(f"{base}/reminders/standup/done", json={}).json()
    assert "done" in parse(repo.files_["reminders/standup.md"])[0]
    client.post(f"{base}/reminders/standup/done", json={"stop": True})
    assert "reminders/past/standup.md" in repo.files_

    assert client.delete(f"{base}/reminders/past").status_code == 404


def test_deleting_a_reminder(app):
    client, base, repo = app
    assert client.delete(f"{base}/reminders/sam").status_code == 204
    assert "reminders/sam.md" not in repo.files_
    assert client.delete(f"{base}/reminders/sam").status_code == 404


def test_the_handoffs_list_and_one_that_runs_by_itself_is_never_changed(app):
    client, base, repo = app
    handoffs = client.get(f"{base}/handoffs").json()["handoffs"]
    page = next(h for h in handoffs if h["id"] == "page")
    assert page["editable"] and page["repo"] == "jo/shop" and page["branch"] is None
    run = next(h for h in handoffs if h["id"] == "run")
    assert not run["editable"] and run["for"] == "desktop" and run["status"] == "done"

    refused = client.put(f"{base}/handoffs/run", json={"title": "x", "body": "y"})
    assert refused.status_code == 409
    assert repo.files_["handoffs/run.md"] == RUNNING


def test_a_handoff_is_changed_in_place_and_added_in_the_skills_format(app):
    client, base, repo = app
    changed = client.put(
        f"{base}/handoffs/page", json={"title": "Finish", "body": "## Goal\n\nAll of it."}
    )
    assert changed.status_code == 200
    meta, body = parse(repo.files_["handoffs/page.md"])
    assert meta["title"] == "Finish" and meta["from"] == "laptop"
    assert body == "## Goal\n\nAll of it."

    added = client.post(
        f"{base}/handoffs",
        json={"title": "Bug", "repo": "jo/shop", "goal": "Fix it.", "next_steps": "Test it."},
    )
    assert added.status_code == 201
    handoff = added.json()["handoff"]
    meta, body = parse(repo.files_[f"handoffs/{handoff['id']}.md"])
    assert meta["from"] == "phone" and meta["repo"] == "jo/shop" and meta["branch"] == "none"
    assert body == "## Goal\n\nFix it.\n\n## Next steps\n\nTest it."

    assert client.post(f"{base}/handoffs", json={"title": "Bug", "goal": "x"}).status_code == 422
    bad_repo = {"title": "B", "repo": "shop", "goal": "x", "next_steps": "y"}
    assert client.post(f"{base}/handoffs", json=bad_repo).status_code == 422

    assert client.delete(f"{base}/handoffs/page").status_code == 204
    assert "handoffs/page.md" not in repo.files_


def test_the_page_is_told_the_notes_are_on(app):
    client, base, _ = app
    assert client.get(base.removesuffix("api") + "app.json").json()["features"]["notes"]


def test_the_notes_need_the_setting_and_a_repository_the_agent_may_write(make_client):  # noqa: F811
    on = {"GUIDES_ENABLED": "true", "GUIDES_NOTES_ENABLED": "true"}
    assert make_client(**on).app.state.agent.tools.notes_app is None
    repo = {"GITHUB_TOKEN": "ghp-test", "NOTES_REPO": "jo/notes"}
    assert make_client(**on, **repo).app.state.agent.tools.notes_app is None
    notes = make_client(**on, **repo, NOTES_WRITE="true").app.state.agent.tools.notes_app
    assert notes is not None and (notes.reminders, notes.handoffs) == ("reminders", "handoffs")
