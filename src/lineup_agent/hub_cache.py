"""The hub's copy of the notes repository (``NOTES_REPO``, docs/hub-api.md §4 and §10.1):
the files of its reminders and handoffs folders and of the assistants' tasks folders, each
with its blob sha (``rev``), in memory and in ``<HUB_DIR>/cache.json``, so no request
reads GitHub.

It is filled by one full read at startup, a poll every 10 minutes that fetches only the
files whose sha changed, ``POST /refresh``, and the server's own writes, applied at once
through ``NotesRepo.observe``.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import cached_property, partial
from pathlib import Path
from typing import Any, Protocol

from fastapi import APIRouter, Request, Response

from lineup_agent.hub import ROUTE, AppDevice, invalid, not_found, read_json, respond
from lineup_agent.hub_store import iso
from lineup_agent.tools.assistant_notes import AUTHOR, ODD_ANSWER, NotesRepo
from lineup_agent.tools.assistant_reminders import parse
from lineup_agent.tools.base import ToolError

log = logging.getLogger(__name__)

SUFFIXES = (".md", ".json", ".txt")
# Where the handoff skill looks for the assistants and their tasks folders: this file in
# the handoffs folder, else in the reminders folder.
AGENTS_FILE = "agents.json"
# The folder the pr-watch skill of claude-code-kit keeps its PR records and lists in.
PR_WATCH = "pr-watch"
POLL_SECONDS = 600.0
STALE_AFTER = timedelta(hours=2)
# A pull to refresh right after a good read is answered from the copy.
MANUAL_COOLDOWN = timedelta(seconds=10)
# How long POST /refresh waits for the read before answering that it is still running.
REFRESH_WAIT_SECONDS = 5.0
FETCH_CONCURRENCY = 8
MAX_ERRORS = 5
# How long an own write outranks a full read whose listing disagrees with it: GitHub's
# listing can lag a write by a moment.
WRITE_GRACE = timedelta(seconds=30)
CACHE_VERSION = 1
REASONS = ("startup", "poll", "webhook", "write", "manual")
# Callers whose change the running read may have listed too early: they get one more read.
FOLLOW_UP = ("webhook", "manual")
_UNSAFE = re.compile(r"[\\\x00-\x1f\x7f]")
# The sources POST /refresh knows (API §4); one this server does not refresh is skipped.
SOURCES = ("notes", "github", "ado", "sessions", "kb")


@dataclass(frozen=True)
class CachedFile:
    path: str
    # The git blob sha; None for a file written here whose sha GitHub did not answer.
    rev: str | None
    text: str

    @property
    def id(self) -> str:
        return self.path.rpartition("/")[2].rpartition(".")[0]

    @cached_property
    def note(self) -> tuple[dict[str, Any], str]:
        """Front matter and body, as the reminders and handoff skills read them."""
        return parse(self.text)

    @cached_property
    def data(self) -> Any:
        """A ``.json`` file's value; None when it is not valid JSON."""
        try:
            return json.loads(self.text)
        except ValueError:
            return None


@dataclass(frozen=True)
class Change:
    """One file that appeared (``old`` None), changed, or went away (``new`` None)."""

    path: str
    old: CachedFile | None
    new: CachedFile | None


ChangeListener = Callable[[list[Change], str], Awaitable[None]]


class Refresher(Protocol):
    """A source ``POST /refresh`` can ask to read again (API §4)."""

    async def refresh(self, why: str = "manual") -> Any: ...

    def freshness(self) -> dict[str, Any]: ...


@dataclass(frozen=True)
class _Write:
    at: datetime
    rev: str | None
    removed: bool


def _clean(path: str) -> bool:
    """Valid UTF-8, with no empty, ``.`` or ``..`` segment, backslash or control character:
    the contents URL built from it cannot point outside the repository."""
    try:
        path.encode()
    except UnicodeEncodeError:
        return False
    return not _UNSAFE.search(path) and all(p not in ("", ".", "..") for p in path.split("/"))


def _error(path: str, exc: Exception) -> str:
    message = str(exc)
    return message if path in message else f"{path}: {message}"


def _moment(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


class HubCache:
    def __init__(
        self,
        writer: NotesRepo,
        file: Path,
        reminders: str = "reminders",
        handoffs: str = "handoffs",
        tasks_path: str | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        *,
        pr_watch: bool = False,
    ) -> None:
        self._writer = writer
        self._file = file
        self.reminders = reminders.strip("/")
        self.handoffs = handoffs.strip("/")
        # pr-watch's folder, for the dev activity (hub_dev.py): copied only when it is on.
        self.pr_watch = PR_WATCH if pr_watch else None
        self._own_tasks = tasks_path.strip("/") if tasks_path else None
        self._clock = clock
        self._files: dict[str, CachedFile] = {}
        self._commit: str | None = None
        self._refreshed_at: datetime | None = None
        self._refreshed_by: str | None = None
        self._listed_at: datetime | None = None
        # The commit of the last whole listing all of whose files were taken as listed.
        self._listed_commit: str | None = None
        # What the last reads could not do: "" for the listing, else by path.
        self._errors: dict[str, str] = {}
        self._generation = 0
        self._touched: dict[str, int] = {}
        self._recent: dict[str, _Write] = {}
        self._lock = asyncio.Lock()
        self._save_lock = asyncio.Lock()
        self._full: asyncio.Task[list[Change]] | None = None
        self._next: asyncio.Task[list[Change]] | None = None
        self._listeners: list[ChangeListener] = []
        writer.observe(self.on_write)

    @property
    def writer(self) -> NotesRepo:
        """The writer this copy observes: what is written through it shows here at once."""
        return self._writer

    # --- What is cached ------------------------------------------------------------------

    @property
    def agents_files(self) -> tuple[str, ...]:
        """Where the handoff skill lists the assistants, newest first."""
        return (f"{self.handoffs}/{AGENTS_FILE}", f"{self.reminders}/{AGENTS_FILE}")

    @property
    def own_tasks(self) -> str | None:
        """The server's own tasks folder, the one its task runner reads."""
        return self._own_tasks

    def task_folders(
        self, agents_files: dict[str, CachedFile | None] | None = None
    ) -> dict[str, str]:
        """Each assistant's tasks folder and its name: the server's own, and the ones the
        cached ``agents.json`` (or ``agents_files``) lists."""
        if agents_files is None:
            agents_files = {path: self._files.get(path) for path in self.agents_files}
        folders: dict[str, str] = {}
        if self._own_tasks:
            folders[self._own_tasks] = AUTHOR
        for path in reversed(self.agents_files):
            cached = agents_files.get(path)
            folders.update(_agents(cached.data if cached else None))
        return folders

    def _folders(self, agents_files: dict[str, CachedFile | None] | None = None) -> tuple[str, ...]:
        watch = (self.pr_watch,) if self.pr_watch else ()
        return (*watch, self.reminders, self.handoffs, *self.task_folders(agents_files))

    @staticmethod
    def _in(path: str, folders: Iterable[str]) -> bool:
        return (
            path.endswith(SUFFIXES)
            and _clean(path)
            and any(path.startswith(f"{f}/") for f in folders)
        )

    def covers(self, path: str) -> bool:
        return self._in(path, self._folders())

    # --- Reading the copy ----------------------------------------------------------------

    @property
    def ready(self) -> bool:
        """The repository was listed whole at least once (now or before a restart)."""
        return self._listed_at is not None

    def file(self, path: str) -> CachedFile | None:
        return self._files.get(path)

    def folder(self, folder: str, recursive: bool = False) -> list[CachedFile]:
        """The files of ``folder`` (``""``: the whole copy), by path; with ``recursive``,
        those of its sub-folders too."""
        prefix = f"{folder.strip('/')}/" if folder.strip("/") else ""
        return [
            cached
            for path, cached in sorted(self._files.items())
            if path.startswith(prefix) and (recursive or "/" not in path[len(prefix) :])
        ]

    def freshness(self) -> dict[str, Any]:
        """``sources.notes`` (API §4). ``stale`` follows the last whole listing: a write
        refreshes a few files, not the rest."""
        stale = self._listed_at is None or self._clock() - self._listed_at > STALE_AFTER
        return {
            "refreshed_at": iso(self._refreshed_at) if self._refreshed_at else None,
            "refreshed_by": self._refreshed_by,
            "stale": stale,
            "commit": self._commit[:7] if self._commit else None,
            "errors": list(self._errors.values())[:MAX_ERRORS],
        }

    def failed(self, paths: Iterable[str] | None = None) -> bool:
        """The last reads could not list the repository or read one of ``paths`` (any file,
        with None)."""
        if paths is None:
            return bool(self._errors)
        return "" in self._errors or any(path in self._errors for path in paths)

    def subscribe(self, listener: ChangeListener) -> None:
        """``listener`` is awaited after each change, inside the call that made it, an own
        write included: it must return fast and queue any slow work (a push send)."""
        self._listeners.append(listener)

    # --- Refreshing ----------------------------------------------------------------------

    async def run(self, poll_seconds: float = POLL_SECONDS) -> None:
        """The background task: a full read now, then one every ``poll_seconds``."""
        why = "startup"
        try:
            while True:
                try:
                    await self.refresh(why)
                except Exception:
                    log.exception("the hub's notes repository %s read failed", why)
                why = "poll"
                await asyncio.sleep(poll_seconds)
        finally:
            await self.aclose()

    async def aclose(self) -> None:
        """Stops the read running, so it never uses the HTTP client once it is closed."""
        tasks = [t for t in (self._next, self._full) if t is not None and not t.done()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def refresh(self, why: str = "manual") -> list[Change]:
        """Lists the repository and fetches the files whose sha changed. A poll made while a
        read runs joins it (or the one queued after it); a webhook or manual call, whose
        change that read may have listed too early, waits for one more read, shared by every
        such call meanwhile. Never raises for GitHub, whose errors go to ``freshness``."""
        if (
            why == "manual"
            and "" not in self._errors
            and self._listed_at is not None
            and self._clock() - self._listed_at < MANUAL_COOLDOWN
        ):
            return []
        # Until the queued read takes over ``_full``, the one it waits for may be done
        # already: a new read started now would run untracked beside it.
        if self._next is not None and not self._next.done():
            return await asyncio.shield(self._next)
        running = self._full
        if running is None or running.done():
            self._full = asyncio.create_task(self._read_all(why))
            return await asyncio.shield(self._full)
        if why not in FOLLOW_UP:
            return await asyncio.shield(running)
        if self._next is None or self._next.done():
            self._next = asyncio.create_task(self._follow(running, why))
        return await asyncio.shield(self._next)

    async def _follow(self, running: asyncio.Task[list[Change]], why: str) -> list[Change]:
        await asyncio.wait([running])
        self._full, self._next = self._next, None
        return await self._read_all(why)

    async def refresh_paths(
        self, paths: Iterable[str], why: str = "webhook", commit: str | None = None
    ) -> list[Change]:
        """Re-reads only ``paths`` (a push's added, modified and removed files); a change to
        ``agents.json`` may add or drop a tasks folder, so it reads everything."""
        wanted = sorted({p for p in paths if self.covers(p)})
        if not wanted:
            return []
        if any(p in self.agents_files for p in wanted):
            return await self.refresh(why)
        gate = asyncio.Semaphore(FETCH_CONCURRENCY)

        async def one(path: str) -> CachedFile | None:
            async with gate:
                return await self._read_one(path)

        async with self._lock:
            start = self._generation
            read = await asyncio.gather(*(one(path) for path in wanted), return_exceptions=True)
            errors: dict[str, str] = {}
            found: dict[str, CachedFile | None] = {}
            for path, result in zip(wanted, read, strict=True):
                if isinstance(result, ToolError):
                    errors[path] = _error(path, result)
                elif isinstance(result, BaseException):
                    raise result
                else:
                    found[path] = result
            changes = []
            for path, new in found.items():
                if self._touched.get(path, 0) > start:
                    continue
                old = self._files.get(path)
                if new is None and old is not None:
                    del self._files[path]
                elif new is not None and new != old:
                    self._files[path] = new
                else:
                    continue
                changes.append(Change(path, old, new))
            if changes:
                # The copy no longer matches that listing: a branch reset to its commit
                # would otherwise be skipped by the next full read.
                self._listed_commit = None
            # The last full read's errors stay for the paths this call did not read.
            for path in found:
                self._errors.pop(path, None)
            self._errors.update(errors)
            self._report(why, errors)
            if found:
                self._refreshed(why, commit)
        await self._after(changes, why)
        return changes

    async def _read_one(self, path: str) -> CachedFile | None:
        found = await self._writer.read_if_any(path)
        return CachedFile(path, found[0], found[1]) if found else None

    async def _read_all(self, why: str) -> list[Change]:
        async with self._lock:
            start, at = self._generation, self._clock()
            self._recent = {p: w for p, w in self._recent.items() if at - w.at <= WRITE_GRACE}
            try:
                changes = await self._list(why, start, at)
            except (ToolError, KeyError, TypeError, ValueError, AttributeError) as exc:
                message = str(exc) if isinstance(exc, ToolError) else ODD_ANSWER
                log.warning("the hub's notes repository %s read failed: %s", why, message)
                self._errors = {"": message}
                return []
            self._touched = {p: g for p, g in self._touched.items() if g > start}
        await self._after(changes, why)
        return changes

    async def _list(self, why: str, start: int, at: datetime) -> list[Change]:
        commit, root = await self._writer.head()
        if (
            commit == self._listed_commit
            and not self._errors
            and all(c.rev is not None for c in self._files.values())
        ):
            # Nothing was pushed since the last whole listing, and all of it is cached.
            self._listed_at = at
            self._refreshed(why, commit)
            return []
        tree = await self._writer.tree((commit, root))
        blobs = tree.blobs
        if tree.truncated:
            blobs = await self._listed_by_folder()
        # agents.json first: it names the tasks folders the rest is filtered with.
        listed = {p: blobs[p] for p in self.agents_files if p in blobs}
        agents, errors = await self._fetch(listed)
        folders = self._folders({p: agents.get(p) or self._files.get(p) for p in listed})
        wanted = {p: sha for p, sha in blobs.items() if self._in(p, folders)}
        rest, more = await self._fetch({p: s for p, s in wanted.items() if p not in agents})
        changes, kept = self._apply(wanted, {**agents, **rest}, start, at)
        self._listed_at = at
        # A write kept over the listing: the next read lists again, even at the same commit.
        self._listed_commit = None if kept else commit
        self._refreshed(why, commit)
        self._errors = {**errors, **more}
        self._report(why, self._errors)
        return changes

    async def _listed_by_folder(self) -> dict[str, str]:
        listed: dict[str, str] = {}
        for folder in self._folders():
            listed.update(await self._writer.list_paths(folder, SUFFIXES))
        return listed

    async def _fetch(self, blobs: dict[str, str]) -> tuple[dict[str, CachedFile], dict[str, str]]:
        """The files whose sha is not the cached one; a file GitHub or the key cannot give
        is an error and keeps its old copy."""
        todo = {
            p: sha for p, sha in blobs.items() if (c := self._files.get(p)) is None or c.rev != sha
        }
        gate = asyncio.Semaphore(FETCH_CONCURRENCY)

        async def one(path: str, sha: str) -> CachedFile:
            async with gate:
                return CachedFile(path, sha, await self._writer.blob(sha))

        results = await asyncio.gather(
            *(one(p, sha) for p, sha in todo.items()), return_exceptions=True
        )
        fetched: dict[str, CachedFile] = {}
        errors: dict[str, str] = {}
        for path, result in zip(todo, results, strict=True):
            if isinstance(result, ToolError):
                errors[path] = _error(path, result)
            elif isinstance(result, BaseException):
                raise result
            else:
                fetched[path] = result
        return fetched, errors

    def _apply(
        self, wanted: dict[str, str], fetched: dict[str, CachedFile], start: int, at: datetime
    ) -> tuple[list[Change], bool]:
        """The listing's changes, and whether an own write was kept against it."""
        # The listing was taken at the read's start: a file this server wrote since then is
        # newer than what the listing says, so it is left as the write made it.
        changes: list[Change] = []
        kept = False
        for path, new in fetched.items():
            if self._touched.get(path, 0) > start:
                continue
            if self._keeps(path, new.rev, at):
                kept = True
                continue
            old = self._files.get(path)
            if new != old:
                self._files[path] = new
                changes.append(Change(path, old, new))
        for path in [p for p in self._files if p not in wanted]:
            if self._touched.get(path, 0) > start:
                continue
            if self._keeps(path, None, at):
                kept = True
                continue
            changes.append(Change(path, self._files.pop(path), None))
        return changes, kept

    def _keeps(self, path: str, listed: str | None, at: datetime) -> bool:
        """An own write made just before the read that the listing does not show yet."""
        write = self._recent.get(path)
        if write is None or at - write.at > WRITE_GRACE:
            return False
        if write.removed:
            return listed is not None
        return write.rev is not None and listed != write.rev

    def _refreshed(self, why: str, commit: str | None = None) -> None:
        self._refreshed_at = self._clock()
        self._refreshed_by = why
        if commit:
            self._commit = commit

    @staticmethod
    def _report(why: str, errors: dict[str, str]) -> None:
        messages = list(errors.values())
        for message in messages[:MAX_ERRORS]:
            log.warning("the hub's notes repository %s read: %s", why, message)
        if len(messages) > MAX_ERRORS:
            log.warning(
                "the hub's notes repository %s read: %d more errors",
                why,
                len(messages) - MAX_ERRORS,
            )

    async def _after(self, changes: list[Change], why: str) -> None:
        # A poll that found nothing new leaves the file as it is: a notes folder is polled
        # every few seconds.
        if changes or why != "poll":
            await self.save()
        if not changes:
            return
        for listener in self._listeners:
            try:
                await listener(changes, why)
            except Exception:
                log.exception("a listener of the hub's cache failed")

    # --- The server's own writes ---------------------------------------------------------

    async def on_write(self, path: str, text: str | None, rev: str | None) -> None:
        """A file written (``text``) or removed (None) by this server, applied at once."""
        if not self.covers(path):
            return
        self._generation += 1
        self._touched[path] = self._generation
        self._recent[path] = _Write(self._clock(), rev, text is None)
        self._listed_commit = None
        old = self._files.get(path)
        new = CachedFile(path, rev, text) if text is not None else None
        if new is None:
            self._files.pop(path, None)
        else:
            self._files[path] = new
        self._refreshed_at = self._clock()
        self._refreshed_by = "write"
        changes = [Change(path, old, new)] if old != new else []
        await self._after(changes, "write")

    # --- cache.json ----------------------------------------------------------------------

    def load(self) -> None:
        """The copy saved before the restart, served until the first read ends; a missing or
        unreadable file starts empty."""
        try:
            saved = json.loads(self._file.read_text())
            if saved.get("version") != CACHE_VERSION:
                raise ValueError(f"version {saved.get('version')!r}")
            files = {
                path: CachedFile(path, entry.get("rev"), entry["text"])
                for path, entry in saved["files"].items()
                if isinstance(entry.get("text"), str)
            }
        except FileNotFoundError:
            return
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            log.warning("the hub's cache.json is unreadable (%s): starting empty", exc)
            return
        self._files = files
        self._commit = saved.get("commit") if isinstance(saved.get("commit"), str) else None
        self._listed_at = _moment(saved.get("listed_at"))
        self._refreshed_at = _moment(saved.get("refreshed_at"))
        why = saved.get("refreshed_by")
        self._refreshed_by = why if why in REASONS else None
        log.info("the hub's cache: %d files from cache.json", len(files))

    async def save(self) -> None:
        payload = {
            "version": CACHE_VERSION,
            "commit": self._commit,
            "listed_at": iso(self._listed_at) if self._listed_at else None,
            "refreshed_at": iso(self._refreshed_at) if self._refreshed_at else None,
            "refreshed_by": self._refreshed_by,
            "files": {p: {"rev": c.rev, "text": c.text} for p, c in sorted(self._files.items())},
        }
        async with self._save_lock:
            try:
                await asyncio.to_thread(write_atomically, self._file, payload)
            except OSError as exc:
                log.warning("could not save the hub's cache.json: %s", exc)


def _agents(data: Any) -> dict[str, str]:
    """``[{"name", "dir"}]`` from ``agents.json``, as folder to name."""
    if not isinstance(data, list):
        return {}
    folders = {}
    for agent in data:
        if not isinstance(agent, dict):
            continue
        name, folder = agent.get("name"), agent.get("dir")
        if isinstance(name, str) and isinstance(folder, str):
            folder = folder.strip("/")
            if folder and _clean(folder):
                folders[folder] = name
    return folders


def write_atomically(file: Path, payload: dict[str, Any]) -> None:
    """Never a half-written file; readable by the agent's user only, since it holds the
    decrypted copy of the repository's encrypted folders."""
    file.parent.mkdir(parents=True, exist_ok=True)
    temporary = file.with_name(f".{file.name}.tmp")
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, file)
    except BaseException:
        with contextlib.suppress(OSError):
            temporary.unlink()
        raise


# --- Routes ------------------------------------------------------------------------------

router = APIRouter(prefix=ROUTE, include_in_schema=False)


def cache_of(request: Request) -> HubCache:
    """The cache, for the routes that serve the notes repository; 404 when it is not set
    up."""
    cache: HubCache | None = getattr(request.app.state, "hub_cache", None)
    if cache is None:
        raise not_found("No notes repository is set up for the hub (NOTES_REPO).")
    return cache


def notes_source(request: Request) -> dict[str, Any]:
    """``{"notes": …}`` for a route's ``sources``, merged with the other sources' entries by
    the routes that show them (API §4)."""
    return {"notes": cache_of(request).freshness()}


def refreshers(request: Request) -> dict[str, Refresher | None]:
    """What ``POST /refresh`` may ask to read again, by source: the notes repository's
    copy here, the other sources as their modules add themselves to
    ``app.state.hub_refreshers``."""
    found: dict[str, Refresher | None] = {"notes": getattr(request.app.state, "hub_cache", None)}
    found.update(getattr(request.app.state, "hub_refreshers", {}))
    return found


def _asked(body: dict[str, Any]) -> list[str]:
    if "sources" not in body:
        return list(SOURCES)
    asked = body["sources"]
    if not isinstance(asked, list) or not all(isinstance(s, str) for s in asked):
        raise invalid("sources", "sources is a list of source names.")
    unknown = [s for s in asked if s not in SOURCES]
    if unknown:
        raise invalid("sources", f"Unknown source {unknown[0]!r}: one of {', '.join(SOURCES)}.")
    return list(dict.fromkeys(asked))


@router.post("/refresh")
async def refresh(request: Request, _: AppDevice) -> Response:
    asked = _asked(await read_json(request))
    readers = refreshers(request)
    content: dict[str, Any] = {"refreshing": [], "skipped": {}, "pending": []}
    for source in asked:
        if readers.get(source) is None:
            # A source served here that no read can hurry says why (``uploaded``: each
            # computer sends it); any other is not set up on this server.
            skips = getattr(request.app.state, "hub_refresh_skips", {})
            content["skipped"][source] = skips.get(source, "not_configured")
        else:
            content["refreshing"].append(source)
    if content["refreshing"]:
        running = {}
        for source in content["refreshing"]:
            reader = readers[source]
            assert reader is not None
            running[source] = asyncio.ensure_future(reader.refresh("manual"))
            # Logged however the request ends, even when its client leaves during the wait.
            running[source].add_done_callback(partial(_quiet, source))
        # The reads go on when the answer leaves: each is shielded inside its refresh.
        _, slow = await asyncio.wait(running.values(), timeout=REFRESH_WAIT_SECONDS)
        content["pending"] = [source for source, task in running.items() if task in slow]
        content["sources"] = {
            s: reader.freshness()
            for s in content["refreshing"]
            if (reader := readers[s]) is not None
        }
    return respond(request, content, 202)


def _quiet(source: str, task: asyncio.Future[Any]) -> None:
    """A refresh asked by POST /refresh: its failure is logged, never lost."""
    if not task.cancelled() and task.exception() is not None:
        log.warning("POST /refresh: the %s refresh failed: %r", source, task.exception())
