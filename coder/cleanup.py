"""Keeps the coder's disk in check: the server's disk is shared with everything else on it.

Every job clones a repository and installs its dependencies, builds it, runs its browsers;
the user's Remote Control sessions do the same in /work/repos. Nothing of that is needed
once the work is over, and it adds up to gigabytes in a few days. So:

- a job closed by the agent (done, failed, stopped), or idle for IDLE_SECONDS, goes
  entirely: its git worktrees (``git worktree remove``, then ``prune``), its clone with
  its local branches, its temporary folders. Unless it holds work found nowhere else
  (commits on no remote, uncommitted changes) or another session still works there: then
  only its heavy artifacts, its pushed worktrees and its temporary folders go;
- the clones of /work/repos keep their code and their local work, and lose their heavy
  artifacts once nothing touched them for IDLE_SECONDS; their extra worktrees and local
  branches untouched for RETENTION_SECONDS go too, when every commit of theirs is on a
  remote and no session works there;
- the package managers' caches (npm, pnpm, pip, Playwright's browsers...) are emptied,
  largest first, once together they outgrow CACHE_MAX_BYTES, and never while a job runs;
- the coder's own files in the temporary folder untouched for IDLE_SECONDS go.

A session is at work in a folder when it wrote there within IDLE_SECONDS or its process is
still alive (a Remote Control session left open). Only folders named in ARTIFACTS go from
a clone kept, never one git tracks a file in, never through a symbolic link, and nothing
outside the coder's own folders. Run every CLEANUP_SECONDS by the entrypoint; the jobs
service calls ``clean_job`` when the agent closes a job and ``report`` for the disk's
detail.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from coder import sessions as claude_sessions

log = logging.getLogger("coder.cleanup")

WORK = Path(os.environ.get("CODER_WORK", "/work"))
REPOS = Path(os.environ.get("CODER_REPOS", "/work/repos"))
HOME = Path(os.environ.get("HOME", "/home/coder"))
IDLE_SECONDS = float(os.environ.get("CODER_IDLE_HOURS", "48")) * 3600
RETENTION_SECONDS = float(os.environ.get("CODER_RETENTION_DAYS", "7")) * 24 * 3600
TMP = Path(tempfile.gettempdir())
# Claude Code's own scratch there (the live sessions' command outputs) is left to it.
TMP_KEPT = ("claude",)
# How far back a session still alive (a Remote Control one left open) is looked for.
ALIVE_SECONDS = 30 * 24 * 3600
CACHE_MAX_BYTES = int(float(os.environ.get("CODER_CACHE_MAX_GB", "5")) * 1024**3)
CLEANUP_SECONDS = int(os.environ.get("CODER_CLEANUP_SECONDS", "3600"))
# The first sweep waits a little: the container just started, the sync is cloning.
FIRST_SWEEP_SECONDS = 600
# Folders a project rebuilds by itself: dependencies, builds, test and tool caches.
ARTIFACTS = frozenset(
    {
        "node_modules",
        ".pnpm-store",
        ".next",
        ".nuxt",
        ".svelte-kit",
        ".turbo",
        ".parcel-cache",
        ".vite",
        ".angular",
        ".expo",
        ".cache",
        "dist",
        "build",
        "out",
        "storybook-static",
        "coverage",
        ".nyc_output",
        "playwright-report",
        "test-results",
        "blob-report",
        ".venv",
        "venv",
        ".tox",
        ".nox",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".hypothesis",
        "target",
        ".gradle",
    }
)
# The package managers' and browsers' caches, shared by every job.
CACHES = (
    HOME / ".npm",
    HOME / ".cache" / "pip",
    HOME / ".cache" / "uv",
    HOME / ".cache" / "pnpm",
    HOME / ".local" / "share" / "pnpm" / "store",
    HOME / ".cache" / "yarn",
    HOME / ".yarn" / "berry" / "cache",
    HOME / ".bun" / "install" / "cache",
    HOME / ".cache" / "ms-playwright",
    HOME / ".cache" / "puppeteer",
    HOME / ".cache" / "Cypress",
    HOME / ".cache" / "node-gyp",
    HOME / ".cargo" / "registry",
    HOME / "go" / "pkg" / "mod",
    # pnpm keeps its store at the root of the volume when the project is not on HOME's.
    WORK / ".pnpm-store",
)
CLEANED = ".cleaned"
# A job's temporary folders, removed with its artifacts.
JOB_TEMP = frozenset({"tmp", ".tmp", "temp"})


def size_of(path: Path) -> int:
    """The bytes ``path`` takes on the disk, its links not followed."""
    try:
        if path.is_symlink() or not path.is_dir():
            return path.lstat().st_blocks * 512
    except OSError:
        return 0
    total = 0
    for root, dirs, files in os.walk(path, onerror=lambda _e: None):
        for name in dirs + files:
            try:
                total += os.lstat(os.path.join(root, name)).st_blocks * 512
            except OSError:
                continue
    return total


def _tracked_dirs(repo: Path) -> set[str]:
    """Every folder of ``repo`` git tracks a file in, relative to it."""
    out = subprocess.run(
        ["git", "ls-files", "-z"], cwd=repo, capture_output=True, timeout=120, check=False
    )
    if out.returncode:
        return set()
    found: set[str] = set()
    for name in out.stdout.decode(errors="replace").split("\0"):
        parts = name.split("/")[:-1]
        for i in range(1, len(parts) + 1):
            found.add("/".join(parts[:i]))
    return found


def artifacts(folder: Path, names: frozenset[str] = ARTIFACTS) -> list[Path]:
    """The heavy folders under ``folder`` that can go: named in ``names``, not tracked by
    the git repository they are in, not reached through a link."""
    found: list[Path] = []
    repos: list[tuple[Path, set[str]]] = []
    for root, dirs, files in os.walk(folder, onerror=lambda _e: None):
        here = Path(root)
        # A worktree's .git is a file.
        if ".git" in dirs or ".git" in files:
            repos.append((here, _tracked_dirs(here)))
        keep = []
        for name in dirs:
            path = here / name
            if name == ".git" or path.is_symlink():
                continue
            if name in names:
                owner = next((r for r in reversed(repos) if path.is_relative_to(r[0])), None)
                if owner is None or str(path.relative_to(owner[0])) not in owner[1]:
                    found.append(path)
                    continue
            keep.append(name)
        dirs[:] = keep
    return found


def clean(folder: Path, names: frozenset[str] = ARTIFACTS) -> int:
    """Removes the artifacts under ``folder``; the bytes freed."""
    freed = 0
    for path in artifacts(folder, names):
        size = size_of(path)
        shutil.rmtree(path, ignore_errors=True)
        if not path.exists():
            freed += size
    return freed


def _job(file: Path) -> dict[str, Any]:
    try:
        data = json.loads(file.read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _job_folder(job_id: str) -> Path | None:
    folder = WORK / job_id
    if not job_id or job_id.startswith(".") or "/" in job_id or folder == REPOS:
        return None
    return folder if folder.is_dir() else None


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, timeout=120, check=False
    )


def _unpushed(repo: Path, *refs: str) -> bool:
    """Commits of ``refs`` (every local branch by default) on no remote."""
    out = _git(repo, "log", "-1", "--format=%H", *(refs or ("--branches",)), "--not", "--remotes")
    return out.returncode != 0 or bool(out.stdout.strip())


def _changed(repo: Path) -> bool:
    """Uncommitted changes to what git tracks."""
    out = _git(repo, "status", "--porcelain", "--untracked-files=no")
    return out.returncode != 0 or bool(out.stdout.strip())


def worktrees(repo: Path) -> list[dict[str, Any]]:
    """The extra worktrees of ``repo``, its own left out: path, branch, locked."""
    out = _git(repo, "worktree", "list", "--porcelain")
    found: list[dict[str, Any]] = []
    for block in out.stdout.strip().split("\n\n")[1:] if out.returncode == 0 else []:
        item: dict[str, Any] = {"branch": "", "locked": False}
        for line in block.splitlines():
            key, _, value = line.partition(" ")
            if key == "worktree":
                item["path"] = Path(value)
            elif key == "branch":
                item["branch"] = value.removeprefix("refs/heads/")
            elif key == "locked":
                item["locked"] = True
        if "path" in item:
            found.append(item)
    return found


def _repos_in(folder: Path) -> list[Path]:
    """The git repositories at ``folder`` or one level below (a job's clone)."""
    candidates = [folder, *(p for p in folder.iterdir() if p.is_dir() and not p.is_symlink())]
    return [p for p in candidates if (p / ".git").is_dir()]


def _rel(path: Path) -> str:
    return str(path.relative_to(WORK)) if path.is_relative_to(WORK) else str(path)


def _stamp(value: Any) -> float:
    try:
        parsed = datetime.strptime(str(value), "%Y-%m-%dT%H:%M:%SZ")
        return parsed.replace(tzinfo=UTC).timestamp()
    except ValueError:
        return 0.0


def _active(now: float) -> list[dict[str, Any]]:
    """The sessions at work: written to within IDLE_SECONDS, or with their process alive."""
    found = claude_sessions.sessions(0.0, now, within_seconds=ALIVE_SECONDS)
    return [
        s
        for s in found
        if s.get("reachable") or now - _stamp(s.get("last_activity")) < IDLE_SECONDS
    ]


def _in_use(path: Path, active: list[dict[str, Any]], ignore: str = "") -> bool:
    """A session other than ``ignore`` works in ``path``, below it, or in the repository
    it belongs to (not merely in WORK or REPOS, where Remote Control starts)."""
    here = _rel(path)
    roots = {_rel(WORK), _rel(REPOS), "", "."}
    for session in active:
        folder = str(session.get("folder") or "").rstrip("/")
        if not folder or (ignore and session.get("id") == ignore):
            continue
        if folder == here or folder.startswith(f"{here}/"):
            return True
        if folder not in roots and here.startswith(f"{folder}/"):
            return True
    return False


def _inside(path: Path, *roots: Path) -> bool:
    return any(path.resolve().is_relative_to(root.resolve()) for root in roots)


def remove_worktrees(
    repo: Path,
    within: tuple[Path, ...],
    active: list[dict[str, Any]],
    *,
    now: float,
    older_than: float = 0,
    force: bool = False,
    ignore: str = "",
) -> int:
    """Removes the extra worktrees of ``repo`` under ``within`` whose commits are all on a
    remote, not locked, not in use, untouched for ``older_than``; then prunes the ones
    already gone. ``force`` drops their uncommitted changes. The bytes freed."""
    freed = 0
    for tree in worktrees(repo):
        path = tree["path"]
        if not path.is_dir() or tree["locked"] or not _inside(path, *within):
            continue
        if _in_use(path, active, ignore) or _unpushed(path, "HEAD"):
            continue
        if older_than and _touched(path, now, older_than, git_dir=True):
            continue
        size = size_of(path)
        args = ["worktree", "remove", *(["--force"] if force else []), str(path)]
        if _git(repo, *args).returncode == 0:
            freed += size
            log.info("Worktree %s removed", path)
    _git(repo, "worktree", "prune")
    return freed


def prune_branches(repo: Path, now: float, older_than: float) -> list[str]:
    """Deletes the local branches whose last commit is older than ``older_than`` and on a
    remote: not the one checked out, not the default one, not one a worktree has."""
    default = _git(repo, "symbolic-ref", "--short", "refs/remotes/origin/HEAD").stdout.strip()
    kept = {default.removeprefix("origin/"), "main", "master"}
    kept.add(_git(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip())
    kept |= {t["branch"] for t in worktrees(repo)}
    out = _git(
        repo, "for-each-ref", "--format=%(refname:short) %(committerdate:unix)", "refs/heads"
    )
    deleted = []
    for line in out.stdout.splitlines():
        name, _, when = line.rpartition(" ")
        if name in kept or now - float(when or 0) < older_than or _unpushed(repo, name):
            continue
        if _git(repo, "branch", "-D", name).returncode == 0:
            deleted.append(name)
    if deleted:
        log.info("Repository %s: branches %s deleted", repo.name, ", ".join(deleted))
    return deleted


def _keeps_work(folder: Path) -> bool:
    """Something under ``folder`` exists nowhere else: commits on no remote, changes."""
    for repo in _repos_in(folder):
        if _unpushed(repo) or _changed(repo):
            return True
        for tree in worktrees(repo):
            if tree["path"].is_dir() and (
                _unpushed(tree["path"], "HEAD") or _changed(tree["path"])
            ):
                return True
    return False


def clean_job(job_id: str, now: float | None = None) -> int:
    """A finished job's folder removed, or only its artifacts, pushed worktrees and
    temporary folders when it keeps work found nowhere else or a session works there;
    the bytes freed."""
    folder = _job_folder(job_id)
    if folder is None:
        return 0
    now = time.time() if now is None else now
    own = str(_job(WORK / "jobs" / f"{job_id}.json").get("session_id") or "")
    active = _active(now)
    within = (folder, TMP)
    if not _in_use(folder, active, own) and not _keeps_work(folder):
        freed = 0
        for repo in _repos_in(folder):
            freed += remove_worktrees(repo, within, active, now=now, force=True, ignore=own)
        freed += size_of(folder)
        shutil.rmtree(folder, ignore_errors=True)
        log.info("Job %s: its folder removed (%.1f MB)", job_id, freed / 1024**2)
        return freed
    freed = clean(folder) + clean(folder, JOB_TEMP)
    for repo in _repos_in(folder):
        freed += remove_worktrees(repo, within, active, now=now, ignore=own)
    (WORK / "jobs" / f"{job_id}{CLEANED}").touch()
    if freed:
        log.info("Job %s: %.1f MB of artifacts removed", job_id, freed / 1024**2)
    return freed


def running_jobs() -> set[str]:
    return {
        file.stem
        for file in (WORK / "jobs").glob("*.json")
        if _job(file).get("status") == "running"
    }


def sweep_jobs(now: float) -> int:
    """Cleans the jobs idle for IDLE_SECONDS and not cleaned since their last event."""
    freed = 0
    for file in (WORK / "jobs").glob("*.json"):
        if _job(file).get("status") == "running":
            continue
        try:
            changed = file.stat().st_mtime
        except OSError:
            continue
        marker = file.with_name(f"{file.stem}{CLEANED}")
        if marker.exists() and marker.stat().st_mtime >= changed:
            continue
        if now - changed >= IDLE_SECONDS:
            freed += clean_job(file.stem, now)
    return freed


def _touched(repo: Path, now: float, window: float = 0, *, git_dir: bool = False) -> bool:
    """Local work changed, or an artifact installed or built, within ``window``
    (IDLE_SECONDS); with ``git_dir``, a commit or a checkout too."""
    window = window or IDLE_SECONDS
    out = subprocess.run(
        ["git", "status", "--porcelain", "-z", "--untracked-files=all"],
        cwd=repo,
        capture_output=True,
        timeout=120,
        check=False,
    )
    names = [line[3:] for line in out.stdout.decode(errors="replace").split("\0") if line]
    paths = [repo / name for name in names]
    for path in artifacts(repo):
        paths.append(path)
        with os.scandir(path) as entries:
            paths.extend(Path(e.path) for e in entries)
    if git_dir:
        admin = Path(_git(repo, "rev-parse", "--absolute-git-dir").stdout.strip() or repo / ".git")
        paths += [admin / "HEAD", admin / "index", admin / "logs" / "HEAD"]
    for path in paths:
        try:
            if now - path.lstat().st_mtime < window:
                return True
        except OSError:
            continue
    return False


def sweep_repos(now: float) -> int:
    """Cleans the clones of REPOS nobody worked in for IDLE_SECONDS, their code kept, and
    their worktrees and local branches untouched for RETENTION_SECONDS."""
    if not REPOS.is_dir():
        return 0
    active = _active(now)
    freed = 0
    for repo in sorted(REPOS.iterdir()):
        if repo.is_symlink() or not (repo / ".git").is_dir() or _in_use(repo, active):
            continue
        freed += remove_worktrees(repo, (REPOS, TMP), active, now=now, older_than=RETENTION_SECONDS)
        prune_branches(repo, now, RETENTION_SECONDS)
        if _touched(repo, now):
            continue
        if done := clean(repo):
            log.info("Repository %s: %.1f MB of artifacts removed", repo.name, done / 1024**2)
        freed += done
    return freed


def _newest(path: Path) -> float:
    newest = path.lstat().st_mtime
    if path.is_dir() and not path.is_symlink():
        for root, dirs, files in os.walk(path, onerror=lambda _e: None):
            for name in dirs + files:
                with_time = os.lstat(os.path.join(root, name)).st_mtime
                newest = max(newest, with_time)
    return newest


def purge_tmp(now: float) -> int:
    """Removes the coder's own entries of TMP untouched for IDLE_SECONDS; the bytes freed."""
    freed = 0
    uid = os.getuid()
    for entry in TMP.iterdir():
        try:
            info = entry.lstat()
            if entry.name.startswith(TMP_KEPT) or info.st_uid != uid:
                continue
            if stat.S_ISSOCK(info.st_mode) or now - _newest(entry) < IDLE_SECONDS:
                continue
        except OSError:
            continue
        size = size_of(entry)
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry, ignore_errors=True)
        else:
            entry.unlink(missing_ok=True)
        if not entry.exists() and not entry.is_symlink():
            freed += size
    if freed:
        log.info("Temporary files: %.1f MB removed", freed / 1024**2)
    return freed


def _busy(now: float) -> bool:
    """A job's turn runs, or a session wrote within the last minutes."""
    if running_jobs():
        return True
    found = claude_sessions.sessions(0.0, now, within_seconds=claude_sessions.RUNNING_SECONDS)
    return any(s.get("status") == claude_sessions.RUNNING for s in found)


def purge_caches(now: float, limit: int | None = None) -> int:
    """Empties the largest caches until together they fit in ``limit``; the bytes freed."""
    limit = CACHE_MAX_BYTES if limit is None else limit
    sizes = sorted(((size_of(p), p) for p in CACHES if p.is_dir()), reverse=True)
    total = sum(size for size, _ in sizes)
    if total <= limit or _busy(now):
        return 0
    freed = 0
    for size, path in sizes:
        if total - freed <= limit:
            break
        shutil.rmtree(path, ignore_errors=True)
        if not path.exists():
            freed += size
            log.info("Cache %s: %.1f MB removed", path, size / 1024**2)
    return freed


def sweep(now: float | None = None) -> int:
    now = time.time() if now is None else now
    freed = 0
    for step in (sweep_jobs, sweep_repos, purge_tmp, purge_caches):
        try:
            freed += step(now)
        except Exception:
            log.exception("Cleanup step %s failed", step.__name__)
    if freed:
        log.info("Cleanup: %.1f MB freed", freed / 1024**2)
    return freed


def _largest(items: list[dict[str, Any]], count: int = 8) -> list[dict[str, Any]]:
    return sorted(items, key=lambda i: i["bytes"], reverse=True)[:count]


def _group(items: list[dict[str, Any]], count: int = 8) -> dict[str, Any]:
    total = sum(i["bytes"] for i in items)
    return {"bytes": total, "count": len(items), "largest": _largest(items, count)}


def report() -> dict[str, Any]:
    """What the coder holds on the disk: the disk itself, then the jobs, the clones of
    REPOS, the caches and the rest of WORK, the largest first."""
    disk = shutil.disk_usage(WORK)
    jobs = []
    for file in (WORK / "jobs").glob("*.json"):
        if (folder := _job_folder(file.stem)) is not None:
            data = _job(file)
            jobs.append(
                {
                    "job": file.stem,
                    "repo": data.get("repo", ""),
                    "status": data.get("status", ""),
                    "bytes": size_of(folder),
                    "artifacts_bytes": sum(size_of(p) for p in artifacts(folder)),
                }
            )
    repos = []
    if REPOS.is_dir():
        for repo in REPOS.iterdir():
            if repo.is_dir() and not repo.is_symlink():
                repos.append(
                    {
                        "repo": repo.name,
                        "bytes": size_of(repo),
                        "artifacts_bytes": sum(size_of(p) for p in artifacts(repo)),
                    }
                )
    caches = [{"cache": str(p), "bytes": size_of(p)} for p in CACHES if p.is_dir()]
    known = {REPOS, WORK / "jobs", WORK / ".pnpm-store"} | {WORK / j["job"] for j in jobs}
    others = [
        {"folder": p.name, "bytes": size_of(p)}
        for p in WORK.iterdir()
        if p not in known and not p.is_symlink()
    ]
    return {
        "disk": {"total_bytes": disk.total, "used_bytes": disk.used, "free_bytes": disk.free},
        "jobs": _group(jobs),
        "repos": _group(repos),
        "caches": _group(caches, 20) | {"max_bytes": CACHE_MAX_BYTES},
        "other": _largest(others),
        "idle_hours": IDLE_SECONDS / 3600,
        "retention_days": RETENTION_SECONDS / 86400,
    }


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    if "--loop" not in sys.argv:
        sweep()
        return
    time.sleep(FIRST_SWEEP_SECONDS)
    while True:
        sweep()
        time.sleep(CLEANUP_SECONDS)


if __name__ == "__main__":
    main()
