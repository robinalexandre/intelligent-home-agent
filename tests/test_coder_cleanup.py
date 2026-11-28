"""The coder's disk cleanup: finished jobs, artifacts, worktrees, branches, caches, tmp."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

import pytest

from coder import cleanup
from coder import sessions as claude_sessions

DAY = 24 * 3600
NOW = time.time()


@pytest.fixture
def work(monkeypatch, tmp_path):
    root = tmp_path / "work"
    (root / "jobs").mkdir(parents=True)
    (root / "repos").mkdir()
    home = tmp_path / "home"
    monkeypatch.setattr(cleanup, "WORK", root)
    monkeypatch.setattr(cleanup, "REPOS", root / "repos")
    monkeypatch.setattr(
        cleanup,
        "CACHES",
        (home / ".npm", home / ".cache" / "ms-playwright", home / ".cache" / "pip"),
    )
    monkeypatch.setattr(cleanup, "IDLE_SECONDS", 2 * DAY)
    monkeypatch.setattr(cleanup, "RETENTION_SECONDS", 7 * DAY)
    (tmp_path / "tmp").mkdir()
    monkeypatch.setattr(cleanup, "TMP", tmp_path / "tmp")
    monkeypatch.setattr(claude_sessions, "CONFIG", root / ".claude")
    monkeypatch.setenv("CODER_WORK", str(root))
    return root


def write(path: Path, size: int = 64 * 1024, age: float = 0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(os.urandom(size))
    if age:
        os.utime(path, (NOW - age, NOW - age))
    return path


def age(path: Path, seconds: float) -> None:
    """Ages ``path`` and everything below it."""
    for root, dirs, files in os.walk(path):
        for name in dirs + files:
            os.utime(
                os.path.join(root, name), (NOW - seconds, NOW - seconds), follow_symlinks=False
            )
    os.utime(path, (NOW - seconds, NOW - seconds))


def repo(folder: Path) -> Path:
    """A git repository with its code, a tracked build/ folder and heavy artifacts."""
    write(folder / "src" / "app.ts")
    write(folder / "build" / "deploy.sh")
    (folder / ".gitignore").write_text("node_modules\ndist\n.venv\n")
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(folder)]
    subprocess.run(["git", "init", "-q", str(folder)], check=True)
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run([*git, "commit", "-qm", "init"], check=True)
    write(folder / "node_modules" / "react" / "index.js", 256 * 1024)
    write(folder / "packages" / "ui" / "node_modules" / "x" / "x.js")
    write(folder / "dist" / "bundle.js")
    write(folder / ".venv" / "lib" / "site.py")
    return folder


def git(folder: Path, *args: str) -> str:
    cmd = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(folder), *args]
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()


def pushed(folder: Path) -> Path:
    """``folder``, a repository whose branch is on a remote, as after a clone and a push."""
    remote = folder.parent / f".{folder.name}-remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    git(folder, "remote", "add", "origin", str(remote))
    git(folder, "push", "-q", "origin", "HEAD")
    git(folder, "fetch", "-q", "origin")
    return folder


def session(folder: str, sid: str = "rc1", *, ago: float = 60, alive: bool = False) -> dict:
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - ago))
    return {"id": sid, "folder": folder, "reachable": alive, "last_activity": stamp}


def sessions_are(monkeypatch, *found: dict) -> None:
    monkeypatch.setattr(claude_sessions, "sessions", lambda *_a, **_k: list(found))


def job(
    work: Path, job_id: str, status: str = "idle", idle: float = 0, *, push: bool = False
) -> Path:
    file = work / "jobs" / f"{job_id}.json"
    data = {"id": job_id, "repo": "me/shop", "status": status, "session_id": f"s-{job_id}"}
    file.write_text(json.dumps(data))
    if idle:
        os.utime(file, (NOW - idle, NOW - idle))
    clone = repo(work / job_id / "shop")
    return pushed(clone) if push else clone


def test_artifacts_go_and_the_code_and_what_git_tracks_stay(work, tmp_path):
    folder = repo(work / "repos" / "shop")
    outside = write(tmp_path / "elsewhere" / "node_modules" / "keep.js").parent
    (folder / "lib").mkdir()
    (folder / "lib" / "node_modules").symlink_to(outside)

    freed = cleanup.clean(folder)

    assert freed >= 256 * 1024
    for gone in ("node_modules", "packages/ui/node_modules", "dist", ".venv"):
        assert not (folder / gone).exists(), gone
    for kept in ("src/app.ts", "build/deploy.sh", ".git/HEAD", ".gitignore"):
        assert (folder / kept).exists(), kept
    # A link is never followed, nor removed.
    assert (folder / "lib" / "node_modules").is_symlink()
    assert (outside / "keep.js").exists()
    status = subprocess.run(
        ["git", "-C", str(folder), "status", "--porcelain"], capture_output=True, text=True
    )
    # Nothing git tracks was touched.
    assert status.stdout.strip() == ""


def test_a_closed_job_is_cleaned_once_and_an_idle_one_after_48_hours(work):
    closed = job(work, "ab12")
    fresh = job(work, "cd34")
    idle = job(work, "ef56", idle=3 * DAY)
    running = job(work, "gh78", status="running", idle=3 * DAY)

    assert cleanup.clean_job("ab12") > 0
    assert not (closed / "node_modules").exists() and (closed / "src" / "app.ts").exists()
    assert (work / "jobs" / "ab12.cleaned").exists()

    cleanup.sweep_jobs(NOW)
    assert not (idle / "node_modules").exists() and (idle / "src" / "app.ts").exists()
    assert (fresh / "node_modules").exists()
    assert (running / "node_modules").exists()

    # Cleaned since its last event: not walked again; a new turn makes it due again.
    write(idle / "node_modules" / "again.js")
    cleanup.sweep_jobs(NOW + DAY)
    assert (idle / "node_modules" / "again.js").exists()
    later = time.time() + 10
    os.utime(work / "jobs" / "ef56.json", (later, later))
    cleanup.sweep_jobs(later + 3 * DAY)
    assert not (idle / "node_modules").exists()


def test_no_job_id_reaches_outside_its_own_folder(work):
    kept = repo(work / "repos" / "shop")
    assert cleanup.clean_job("repos") == 0
    assert cleanup.clean_job("../repos") == 0
    assert cleanup.clean_job("nope") == 0
    assert (kept / "node_modules").exists()


def test_clones_nobody_worked_in_for_48_hours_lose_their_artifacts_only(work, monkeypatch):
    old = repo(work / "repos" / "old")
    age(old, 3 * DAY)
    edited = repo(work / "repos" / "edited")
    age(edited, 3 * DAY)
    write(edited / "src" / "app.ts")
    installed = repo(work / "repos" / "installed")
    age(installed, 3 * DAY)
    write(installed / "node_modules" / ".package-lock.json")
    in_session = repo(work / "repos" / "in-session")
    age(in_session, 3 * DAY)

    # Remote Control starts at the root of the clones: that alone keeps none of them.
    sessions_are(monkeypatch, session("repos/in-session/src"), session("repos", "rc2"))
    cleanup.sweep_repos(NOW)

    assert not (old / "node_modules").exists() and not (old / "dist").exists()
    assert (old / "src" / "app.ts").exists() and (old / ".git").is_dir()
    assert (edited / "node_modules").exists()
    assert (installed / "dist").exists()
    assert (in_session / "node_modules").exists()


def test_caches_over_the_limit_are_emptied_largest_first(work):
    npm, playwright, pip = cleanup.CACHES
    write(npm / "_cacache" / "a", 3 * 1024 * 1024)
    write(playwright / "chromium" / "chrome", 5 * 1024 * 1024)
    write(pip / "http" / "b", 1024 * 1024)

    assert cleanup.purge_caches(NOW, limit=20 * 1024 * 1024) == 0
    assert playwright.exists()

    # A job running: it may be installing; nothing is touched.
    (work / "jobs" / "zz99.json").write_text(json.dumps({"status": "running"}))
    assert cleanup.purge_caches(NOW, limit=6 * 1024 * 1024) == 0
    (work / "jobs" / "zz99.json").unlink()

    freed = cleanup.purge_caches(NOW, limit=6 * 1024 * 1024)
    assert freed >= 5 * 1024 * 1024
    assert not playwright.exists()
    assert npm.exists() and pip.exists()


def test_the_sweep_goes_on_when_a_step_fails(work, monkeypatch):
    idle = job(work, "ab12", idle=3 * DAY)

    def broken(_now):
        raise OSError("boom")

    monkeypatch.setattr(cleanup, "sweep_repos", broken)
    assert cleanup.sweep(NOW) > 0
    assert not (idle / "node_modules").exists()


def test_the_report_details_the_disk_largest_first(work):
    job(work, "ab12")
    repo(work / "repos" / "shop")
    write(cleanup.CACHES[1] / "chromium" / "chrome", 1024 * 1024)
    write(work / ".claude" / "projects" / "x.jsonl")

    data = cleanup.report()

    assert data["disk"]["total_bytes"] >= data["disk"]["free_bytes"] > 0
    assert data["jobs"]["count"] == 1
    (one,) = data["jobs"]["largest"]
    assert one["job"] == "ab12" and one["repo"] == "me/shop"
    assert 0 < one["artifacts_bytes"] < one["bytes"]
    assert data["repos"]["largest"][0]["repo"] == "shop"
    assert data["caches"]["largest"][0]["bytes"] >= 1024 * 1024
    assert data["caches"]["max_bytes"] == cleanup.CACHE_MAX_BYTES
    assert [o["folder"] for o in data["other"]] == [".claude"]
    assert data["idle_hours"] == 48


def test_a_finished_job_whose_work_is_pushed_goes_with_its_worktrees(work, monkeypatch):
    clone = job(work, "ab12", push=True)
    git(clone, "worktree", "add", "-q", str(work / "ab12" / "review"), "-b", "review")
    git(work / "ab12" / "review", "push", "-q", "origin", "review")
    outside = cleanup.TMP / "wt"
    git(clone, "worktree", "add", "-q", "--detach", str(outside))
    write(work / "ab12" / "tmp" / "scratch.log")
    # The job's own session wrote there a minute ago: it is the one that finished.
    sessions_are(monkeypatch, session("ab12/shop", "s-ab12", alive=True))

    assert cleanup.clean_job("ab12") > 256 * 1024
    assert not (work / "ab12").exists() and not outside.exists()


def test_a_job_keeps_what_exists_nowhere_else(work, monkeypatch):
    clone = job(work, "cd34", push=True)
    pushed_tree = work / "cd34" / "pushed"
    git(clone, "worktree", "add", "-q", "--detach", str(pushed_tree))
    local_tree = work / "cd34" / "local"
    git(clone, "worktree", "add", "-q", str(local_tree), "-b", "wip")
    write(local_tree / "new.ts")
    git(local_tree, "add", ".")
    git(local_tree, "commit", "-qm", "not pushed")
    write(work / "cd34" / "tmp" / "scratch.log")
    sessions_are(monkeypatch)

    cleanup.clean_job("cd34")

    assert (local_tree / "new.ts").exists() and (clone / "src" / "app.ts").exists()
    assert not pushed_tree.exists() and "pushed" not in git(clone, "worktree", "list")
    # A tracked build/ folder of a worktree kept is code, not an artifact.
    assert (local_tree / "build" / "deploy.sh").exists()
    assert not (clone / "node_modules").exists() and not (work / "cd34" / "tmp").exists()
    assert (work / "jobs" / "cd34.cleaned").exists()


def test_a_job_another_session_works_in_is_left_whole(work, monkeypatch):
    clone = job(work, "ef56", push=True)
    sessions_are(monkeypatch, session("ef56/shop", "rc1", ago=5 * DAY, alive=True))
    cleanup.clean_job("ef56")
    assert (clone / "src" / "app.ts").exists() and not (clone / "node_modules").exists()

    # Not alive and quiet for more than 48 hours: no longer at work there.
    sessions_are(monkeypatch, session("ef56/shop", "rc1", ago=3 * DAY))
    cleanup.clean_job("ef56")
    assert not (work / "ef56").exists()


def test_an_idle_job_goes_after_48_hours(work, monkeypatch):
    sessions_are(monkeypatch)
    job(work, "gh78", idle=3 * DAY, push=True)
    job(work, "ij90", idle=DAY, push=True)
    cleanup.sweep_jobs(NOW)
    assert not (work / "gh78").exists() and (work / "ij90" / "shop").exists()


def test_old_worktrees_and_branches_of_the_clones_go_once_pushed(work, monkeypatch):
    sessions_are(monkeypatch)
    clone = pushed(repo(work / "repos" / "shop"))
    old = work / "repos" / "shop-old"
    git(clone, "worktree", "add", "-q", str(old), "-b", "old")
    git(old, "push", "-q", "origin", "old")
    dirty = work / "repos" / "shop-dirty"
    git(clone, "worktree", "add", "-q", "--detach", str(dirty))
    write(dirty / "src" / "app.ts")
    git(clone, "branch", "merged")
    git(clone, "push", "-q", "origin", "merged")
    git(clone, "checkout", "-q", "-b", "local")
    write(clone / "src" / "more.ts")
    git(clone, "add", ".")
    git(clone, "commit", "-qm", "local only")
    git(clone, "checkout", "-q", "-")
    git(clone, "fetch", "-q", "origin")
    for tree in (clone, old, dirty):
        age(tree, 10 * DAY)

    cleanup.sweep_repos(NOW + 10 * DAY)

    assert not old.exists()
    assert (dirty / "src" / "app.ts").exists()
    branches = git(clone, "branch", "--format=%(refname:short)").split()
    assert "merged" not in branches and "old" not in branches
    assert "local" in branches and ({"main", "master"} & set(branches))


def test_recent_worktrees_and_branches_stay(work, monkeypatch):
    sessions_are(monkeypatch)
    clone = pushed(repo(work / "repos" / "shop"))
    tree = work / "repos" / "shop-new"
    git(clone, "worktree", "add", "-q", str(tree), "-b", "new")
    git(tree, "push", "-q", "origin", "new")
    cleanup.sweep_repos(time.time())
    assert tree.exists() and "new" in git(clone, "branch")


def test_old_temporary_files_of_the_coder_go(work):
    tmp = cleanup.TMP
    old = write(tmp / "jest_abc" / "cache.bin", age=3 * DAY).parent
    age(old, 3 * DAY)
    fresh = write(tmp / "vite-123" / "dep.js").parent
    kept = write(tmp / "claude-10002" / "out.txt", age=3 * DAY).parent
    age(kept, 3 * DAY)
    loose = write(tmp / "build.log", age=3 * DAY)

    assert cleanup.purge_tmp(NOW) > 0
    assert not old.exists() and not loose.exists()
    assert fresh.exists() and kept.exists()
