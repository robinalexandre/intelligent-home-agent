"""The notes as a local folder that Syncthing keeps in step (NOTES_DIR, notes_folder.py):
the same answers as the GitHub repository, conditional writes against the file on disk, and
the hub's copy finding what Syncthing brought."""

import os
from datetime import UTC, datetime
from pathlib import Path

import pytest

from lineup_agent import main
from lineup_agent.config import Settings
from lineup_agent.hub_cache import HubCache
from lineup_agent.notes_folder import FolderNotes, FolderReader, blob_sha
from lineup_agent.tools.assistant_notes import (
    FileVersion,
    HoldsSecret,
    NoFreeName,
    RevChanged,
    StaleFile,
    WriteConflict,
)
from lineup_agent.tools.base import ToolError

REMINDER = "---\ntitle: Call the accountant\non: 2026-12-05\n---\n\nThe balance sheet.\n"
TASK = "---\ntitle: Morning briefing\non: 2026-11-20 08:00\nevery: day\n---\n\nThe briefing.\n"


def write(root: Path, path: str, text: str) -> None:
    full = root / path
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text(text, encoding="utf-8")


@pytest.fixture
def notes(tmp_path) -> FolderNotes:
    root = tmp_path / "sync"
    root.mkdir()
    return FolderNotes(root, "nova")


def sha(text: str) -> str:
    return blob_sha(text.encode())


# --- Reading -----------------------------------------------------------------------------


async def test_files_read_with_the_blob_sha_github_gives_a_file_in_clear(notes):
    write(notes.root, "reminders/a.md", REMINDER)
    found = await notes.get("reminders/a.md")
    assert found is not None
    assert (found.sha, found.text, found.encrypted) == (sha(REMINDER), REMINDER, False)
    assert await notes.read_if_any("reminders/a.md") == (sha(REMINDER), REMINDER)
    assert await notes.read_if_any("reminders/none.md") is None
    assert await notes.version("reminders/none.md") is None


async def test_listings_leave_out_conflict_copies_half_written_files_and_the_sync_machinery(notes):
    write(notes.root, "reminders/a.md", REMINDER)
    write(notes.root, "reminders/a.sync-conflict-20261209-101010-ABCDEFG.md", "other")
    write(notes.root, "reminders/.a.md.12.tmp", "half")
    write(notes.root, "reminders/past/old.md", REMINDER)
    write(notes.root, ".git/HEAD", "ref")
    write(notes.root, ".state/log", "x")
    write(notes.root, ".stfolder/marker", "")
    write(notes.root, "pr-watch/1.json", "{}")
    assert await notes.files("reminders") == ["reminders/a.md", "reminders/past/old.md"]
    assert list(await notes.list_paths("reminders", ".md", recursive=False)) == ["reminders/a.md"]
    tree = await notes.tree()
    assert set(tree.blobs) == {"reminders/a.md", "reminders/past/old.md", "pr-watch/1.json"}
    assert await notes.blob(tree.blobs["pr-watch/1.json"]) == "{}"


async def test_the_head_moves_when_any_file_changes_and_only_then(notes):
    write(notes.root, "reminders/a.md", REMINDER)
    first = await notes.head()
    assert await notes.head() == first
    write(notes.root, "reminders/a.md", REMINDER + "more\n")
    assert await notes.head() != first


@pytest.mark.parametrize(
    "path", ["../outside.md", "reminders/../../x.md", "", ".git/config", "a/./b.md", "a//b.md"]
)
async def test_a_path_out_of_the_folder_or_into_its_machinery_is_refused(notes, path):
    with pytest.raises(ToolError):
        await notes.read_if_any(path)
    with pytest.raises(ToolError):
        await notes.put(path, "x", "add")


async def test_a_link_out_of_the_folder_is_refused(notes, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.md").write_text("secret")
    os.symlink(outside, notes.root / "link")
    with pytest.raises(ToolError):
        await notes.text("link/secret.md")


async def test_a_write_never_follows_a_link_out_of_the_folder(notes, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    os.symlink(outside, notes.root / "reminders")
    with pytest.raises(ToolError):
        await notes.put("reminders/a.md", REMINDER, "add")
    with pytest.raises(ToolError):
        await notes.create("reminders", "x", REMINDER, "2026-12-09")
    assert list(outside.iterdir()) == []


async def test_other_branches_are_read_on_github_or_not_at_all(notes):
    assert await notes.read_on("pr-cache", "pr-watch/snapshot.json") is None


# --- Writing -----------------------------------------------------------------------------


async def test_a_new_note_takes_a_free_name_and_is_told_to_the_observers(notes):
    told = []

    async def observer(path, text, rev):
        told.append((path, text, rev))

    notes.observe(observer)
    write(notes.root, "reminders/2026-12-09-call-the-accountant.md", "taken")
    path = await notes.create("reminders", "Call the accountant", REMINDER, "2026-12-09")
    assert path == "reminders/2026-12-09-call-the-accountant-2.md"
    assert (notes.root / path).read_text() == REMINDER
    assert told == [(path, REMINDER, sha(REMINDER))]


async def test_no_free_name_after_the_last_attempt(notes):
    for suffix in ("", "-2", "-3", "-4", "-5"):
        write(notes.root, f"reminders/2026-12-09-x{suffix}.md", "taken")
    with pytest.raises(NoFreeName):
        await notes.create("reminders", "x", REMINDER, "2026-12-09")


async def test_a_note_holding_a_secret_is_never_written(notes):
    with pytest.raises(HoldsSecret):
        await notes.create("reminders", "key", "token ghp_" + "a" * 36, "2026-12-09")
    assert not (notes.root / "reminders").exists()


async def test_put_over_a_version_fails_once_syncthing_changed_the_file(notes):
    write(notes.root, "pr-watch/1.json", '{"v": 1}')
    seen = await notes.version("pr-watch/1.json")
    write(notes.root, "pr-watch/1.json", '{"v": 2}')
    with pytest.raises(WriteConflict):
        await notes.put("pr-watch/1.json", '{"v": 3}', "refresh", over=seen)
    assert (notes.root / "pr-watch/1.json").read_text() == '{"v": 2}'
    fresh = await notes.version("pr-watch/1.json")
    await notes.put("pr-watch/1.json", '{"v": 3}', "refresh", over=fresh)
    assert (notes.root / "pr-watch/1.json").read_text() == '{"v": 3}'


async def test_put_new_and_rev_follow_the_github_rules(notes):
    await notes.put("pr-watch/2.json", "{}", "add", new=True)
    with pytest.raises(WriteConflict):
        await notes.put("pr-watch/2.json", "{}", "add", new=True)
    with pytest.raises(RevChanged):
        await notes.put("pr-watch/2.json", "[]", "update", rev="0" * 40)
    await notes.put("pr-watch/2.json", "[]", "update", rev=sha("{}"))
    with pytest.raises(RevChanged):
        await notes.put("pr-watch/gone.json", "[]", "update", rev=sha("{}"))
    await notes.put("pr-watch/3.json", "{}", "add", rev="")


async def test_delete_over_a_version_and_a_missing_file(notes):
    assert await notes.delete("pr-watch/1.json", over=FileVersion(sha("{}"), "{}", False)) is False
    write(notes.root, "pr-watch/1.json", "{}")
    with pytest.raises(WriteConflict):
        await notes.delete("pr-watch/1.json", over=FileVersion(sha("[]"), "[]", False))
    assert await notes.delete("pr-watch/1.json", over=FileVersion(sha("{}"), "{}", False))
    assert await notes.delete("pr-watch/1.json") is False


async def test_commit_checks_every_version_before_writing_anything(notes):
    write(notes.root, "pr-watch/1.json", "{}")
    write(notes.root, "pr-watch/2.json", "{}")
    changes = {"pr-watch/1.json": '{"a": 1}', "pr-watch/2.json": None, "pr-watch/3.json": "[]"}
    with pytest.raises(WriteConflict):
        await notes.commit(
            changes, "refresh", over={"pr-watch/3.json": FileVersion("x", "", False)}
        )
    assert (notes.root / "pr-watch/1.json").read_text() == "{}"
    await notes.commit(changes, "refresh", over={"pr-watch/3.json": None})
    assert (notes.root / "pr-watch/1.json").read_text() == '{"a": 1}'
    assert not (notes.root / "pr-watch/2.json").exists()
    assert (notes.root / "pr-watch/3.json").read_text() == "[]"


async def test_close_moves_the_note_to_past_with_a_closed_line(notes):
    write(notes.root, "reminders/a.md", REMINDER)
    moved = await notes.close("reminders/a.md", "2026-12-09 10:00")
    assert moved == "reminders/past/a.md"
    assert "closed: 2026-12-09 10:00" in (notes.root / moved).read_text()
    assert not (notes.root / "reminders/a.md").exists()


async def test_close_for_day_keeps_the_note_with_a_done_line(notes):
    write(notes.root, "nova/tasks/t.md", TASK)
    await notes.close_for_day("nova/tasks/t.md", "2026-12-09")
    assert "done: 2026-12-09" in (notes.root / "nova/tasks/t.md").read_text()


async def test_replace_remove_and_move_refuse_a_stale_file(notes):
    write(notes.root, "handoffs/h.md", REMINDER)
    current = await notes.get("handoffs/h.md")
    write(notes.root, "handoffs/h.md", REMINDER + "changed\n")
    with pytest.raises(StaleFile):
        await notes.replace(current, "new", "update")
    with pytest.raises(StaleFile):
        await notes.remove(current)
    with pytest.raises(StaleFile):
        await notes.move(current, "handoffs/done", "moved", "close")
    assert not (notes.root / "handoffs/done/h.md").exists()
    current = await notes.get("handoffs/h.md")
    assert await notes.move(current, "handoffs/done", "moved", "close") == "handoffs/done/h.md"
    assert not (notes.root / "handoffs/h.md").exists()


async def test_a_write_never_leaves_a_temporary_file(notes):
    await notes.put("reminders/a.md", REMINDER, "add")
    assert [p.name for p in (notes.root / "reminders").iterdir()] == ["a.md"]


# --- What is private ---------------------------------------------------------------------


async def test_private_folders_follow_gitattributes_or_the_setting(tmp_path):
    root = tmp_path / "sync"
    write(
        root,
        ".gitattributes",
        "*.json merge=json\n"
        "# encrypted folders (sync.sh crypt): everything below is kept by sync.sh\n"
        "assistant/** filter=git-crypt diff=git-crypt merge=crypt\n",
    )
    notes = FolderNotes(root)
    assert notes.keeps_private("assistant/facts")
    assert not notes.keeps_private("reminders")
    assert FolderNotes(root, private=True).keeps_private("reminders")
    assert not FolderNotes(tmp_path / "empty").keeps_private("assistant/facts")
    assert notes.encrypts("assistant/facts/x.md") is False


# --- Readers and the hub's copy ----------------------------------------------------------


async def test_the_reader_gives_one_folders_notes_by_name(notes):
    write(notes.root, "reminders/a.md", REMINDER)
    write(notes.root, "reminders/past/b.md", REMINDER)
    write(notes.root, "reminders/agents.json", "[]")
    assert await FolderReader(notes, "reminders").named_files() == {"a.md": REMINDER}


async def test_the_hubs_copy_finds_what_syncthing_brought(notes, tmp_path):
    write(notes.root, "reminders/a.md", REMINDER)
    cache = HubCache(
        notes, tmp_path / "hub" / "cache.json", clock=lambda: datetime(2026, 12, 9, tzinfo=UTC)
    )
    await cache.refresh("startup")
    assert cache.file("reminders/a.md").text == REMINDER
    write(notes.root, "handoffs/h.md", "---\ntitle: h\n---\n")
    (notes.root / "reminders/a.md").unlink()
    changes = await cache.refresh("poll")
    assert {c.path for c in changes} == {"handoffs/h.md", "reminders/a.md"}
    assert cache.file("reminders/a.md") is None
    assert await cache.refresh("poll") == []
    path = await notes.create("reminders", "Own", REMINDER, "2026-12-09")
    assert cache.file(path).text == REMINDER


# --- Settings ----------------------------------------------------------------------------


def settings(tmp_path, **values) -> Settings:
    return Settings(
        _env_file=None,
        agent_api_token="test",
        llm_api_key="test",
        data_dir=str(tmp_path / "data"),
        **values,
    )


def test_the_folder_is_the_notes_writer_with_github_kept_for_its_branches(tmp_path):
    s = settings(
        tmp_path, notes_dir=str(tmp_path / "sync"), notes_repo="me/config", github_token="t"
    )
    writer = main.notes_repo(s, None)
    assert isinstance(writer, FolderNotes)
    assert writer.root == tmp_path / "sync"
    assert writer._remote is not None
    assert s.notes_on
    assert "me/config" not in main._crypt_repos(s)


def test_the_memory_in_the_notes_repo_is_read_from_the_folder(tmp_path):
    s = settings(
        tmp_path,
        notes_dir=str(tmp_path / "sync"),
        notes_repo="me/config",
        memory_store="github",
        memory_repo="me/config",
        memory_crypt_key="a2V5",
    )
    assert main.memory_in_notes_dir(s)
    kept = main.build_kept(s, None)
    assert kept.memory is not None
    assert main._crypt_repos(s) == {}


def test_tasks_on_the_folder_need_no_github(tmp_path):
    s = settings(tmp_path, notes_dir=str(tmp_path / "sync"), tasks_store="github")
    folder = main.build_task_folder(s, None)
    assert folder is not None
