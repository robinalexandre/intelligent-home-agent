"""The Hub's dev activity (docs/hub-api.md §7): the PRs, review requests, pipeline runs and
issues pr-watch follows, read from the notes repository's cache (``hub_cache``) and from the
shared snapshot pr-watch keeps on the repo's ``pr-cache`` branch, shaped by the pr-watch
rules (``hub_prs``); and the writes of §7.2, which change the same files ``pr_watch.py``
changes, so every computer sees them at its next sync.

The snapshot is where a computer's PR pane shares what it last fetched from GitHub and
Azure DevOps, with when and which computer: the PR records on the default branch only move
on a computer's ``check``. The server reads it with one conditional request at most once a
minute, when a route needs it, and keeps a copy in ``<HUB_DIR>/pr-snapshot.json``.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, FastAPI, Request, Response

from lineup_agent import hub_prs
from lineup_agent.hub import (
    ROUTE,
    AppDevice,
    HubError,
    bad_request,
    folded,
    idempotent,
    invalid,
    no_content,
    not_found,
    read_json,
    respond,
    text_field,
)
from lineup_agent.hub_cache import CachedFile, HubCache, cache_of, write_atomically
from lineup_agent.hub_github import (
    HostDown,
    HostRefused,
    HubGitHub,
    actions_job,
    github_source,
    newest,
    pull_ref,
    run_ref,
)
from lineup_agent.hub_notes import MOMENT, PAST, reminder_note, taken_in
from lineup_agent.hub_space import SpaceScope, in_scope, space_of, space_settings
from lineup_agent.hub_store import iso
from lineup_agent.tools.assistant_notes import (
    NotesRepo,
    RevChanged,
    holds_secret,
    with_field,
)
from lineup_agent.tools.base import ToolError

log = logging.getLogger(__name__)

FOLDER = "pr-watch"
SNAPSHOT_BRANCH = "pr-cache"
SNAPSHOT_PATH = "pr-watch/snapshot.json"
SNAPSHOT_FILE = "pr-snapshot.json"
SNAPSHOT_EVERY = timedelta(seconds=60)
# How long a route waits for the snapshot before answering from the copy.
SNAPSHOT_WAIT_SECONDS = 2.0
STALE_AFTER = {
    "github": timedelta(hours=2),
    "ado": timedelta(hours=24),
    "gitlab": timedelta(hours=2),
}
WRITE_ATTEMPTS = 3
NOTE_LIMIT = 200
DESCRIPTION = 1500
TITLE = 300
REVIEW_NOTE = hub_prs.REVIEW_NOTE
BRANCH = 200
NAME = 80
WORDS = 40
_ID = re.compile(r"[A-Za-z0-9_.-]{1,160}")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_REPO = re.compile(r"[\w.-]+/[\w.-]+")

router = APIRouter(prefix=ROUTE, include_in_schema=False)


def utcnow() -> datetime:
    return datetime.now(UTC)


def instant(stamp: Any) -> str | None:
    found = hub_prs.moment(stamp)
    return iso(found) if found else None


# --- The shared snapshot -----------------------------------------------------------------


def _sections(data: Any) -> dict[str, dict[str, Any]]:
    """The hosts' sections of a snapshot, those that look like one, with what does not fit
    left out."""
    sections = data.get("sections") if isinstance(data, dict) else None
    if not isinstance(sections, dict):
        return {}
    kept = {host: hub_prs.section_of(sections.get(host)) for host in hub_prs.HOSTS}
    return {host: section for host, section in kept.items() if section is not None}


class PrSnapshot:
    """The copy of pr-watch's shared snapshot (``pr-watch/snapshot.json`` on ``pr-cache``)."""

    def __init__(
        self,
        writer: NotesRepo,
        file: Path,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._writer = writer
        self._file = file
        self._clock = clock
        self.sections: dict[str, dict[str, Any]] = {}
        self.error: str | None = None
        self._etag = ""
        self._read_at: datetime | None = None
        self._task: asyncio.Task[None] | None = None

    def load(self) -> None:
        try:
            saved = json.loads(self._file.read_text())
        except FileNotFoundError:
            return
        except (OSError, ValueError) as exc:
            log.warning("the hub's %s is unreadable (%s): starting empty", self._file.name, exc)
            return
        if not isinstance(saved, dict):
            log.warning("the hub's %s is not a saved snapshot: starting empty", self._file.name)
            return
        self.sections = _sections(saved)
        self._etag = saved.get("etag", "") if isinstance(saved.get("etag"), str) else ""

    async def fresh(self, wait: float = SNAPSHOT_WAIT_SECONDS) -> None:
        """Asks GitHub again when the copy is over a minute old, waiting at most ``wait``
        seconds: a slow or failing GitHub leaves the copy as it is."""
        due = self._read_at is None or self._clock() - self._read_at >= SNAPSHOT_EVERY
        if due and (self._task is None or self._task.done()):
            self._read_at = self._clock()
            self._task = asyncio.create_task(self._read())
        if self._task is not None and not self._task.done():
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(asyncio.shield(self._task), wait)

    async def _read(self) -> None:
        try:
            found = await self._writer.read_on(SNAPSHOT_BRANCH, SNAPSHOT_PATH, self._etag)
        except ToolError as exc:
            self.error = f"The shared PR snapshot could not be read: {exc}"
            log.warning("%s", self.error)
            return
        except Exception:
            self.error = "The shared PR snapshot could not be read."
            log.exception("reading the shared PR snapshot failed")
            return
        self.error = None
        if found is None:
            # No branch or no file: no computer shares its PRs (any more).
            self.sections, self._etag = {}, ""
        elif found.text is not None:
            try:
                data = json.loads(found.text)
            except ValueError:
                self.error = "The shared PR snapshot is not valid JSON."
                return
            self.sections, self._etag = _sections(data), found.etag
        else:
            return
        try:
            payload = {"etag": self._etag, "sections": self.sections}
            await asyncio.to_thread(write_atomically, self._file, payload)
        except OSError as exc:
            log.warning("could not save the hub's %s: %s", self._file.name, exc)

    async def aclose(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)


def open_dev(app: FastAPI, cache: HubCache | None, hub_dir: str) -> PrSnapshot | None:
    """The snapshot copy for the app's lifetime, beside the cache it completes."""
    snapshot = None
    if cache is not None:
        snapshot = PrSnapshot(cache.writer, Path(hub_dir) / SNAPSHOT_FILE)
        snapshot.load()
        app.state.hub_pr_view = present_pr
        app.state.hub_build_view = present_build
    app.state.hub_pr_snapshot = snapshot
    return snapshot


# --- What the server holds ---------------------------------------------------------------


def watch_of(cache: HubCache, sections: dict[str, dict[str, Any]]) -> hub_prs.Watch:
    watch = hub_prs.Watch(sections=sections)
    lists = {
        "config.json": "config",
        "reviews.json": "reviews",
        "builds.json": "builds",
        "acks.json": "acks",
        "issues.json": "issues",
    }
    for cached in cache.folder(FOLDER):
        name = cached.path.rpartition("/")[2]
        if not name.endswith(".json"):
            continue
        if name in lists:
            if isinstance(cached.data, dict):
                setattr(watch, lists[name], cached.data)
        elif hub_prs.is_record(cached.data):
            watch.records[cached.id] = cached.data
    for cached in cache.folder(f"{FOLDER}/done"):
        if cached.path.endswith(".json") and hub_prs.is_record(cached.data):
            watch.done[cached.id] = cached.data
    watch.steps = frozenset(
        c.path.rpartition("/")[2] for c in cache.folder(f"{FOLDER}/steps") if c.data is not None
    )
    return watch


@dataclass
class Context:
    now: datetime
    zone: ZoneInfo
    pro_groups: list[str]
    github_actions: bool
    pro_kinds: list[str] = field(default_factory=list)
    # The confidential hosts, repositories and computers (SpaceSettings.confidential).
    confidential: dict[str, list[str]] = field(default_factory=dict)

    @property
    def today(self) -> str:
        return f"{self.now.astimezone(self.zone):%Y-%m-%d}"

    def space(self, kind: str, item: dict[str, Any] | None = None) -> str:
        """An item's space by the user's rule set (API §3): Pro when its kind is, or when
        it names a confidential host, repository or computer."""
        return space_of(
            kind, item or {}, self.pro_groups, pro_kinds=self.pro_kinds, **self.confidential
        )


def context_of(request: Request) -> Context:
    space = space_settings(request)
    settings = getattr(request.app.state, "settings", None)
    return Context(
        now=utcnow(),
        zone=ZoneInfo(space.timezone),
        pro_groups=space.pro_groups(),
        # Only with a token that can act: hub_github is on with GITHUB_TOKEN alone. Its
        # ``actions`` follows the GitHub account's own opt-in once the followed list has one.
        github_actions=bool(
            getattr(
                getattr(request.app.state, "hub_github", None),
                "actions",
                getattr(settings, "hub_github_actions", False),
            )
        )
        and getattr(request.app.state, "hub_github", None) is not None,
        pro_kinds=space.pro_kinds(),
        confidential=space.confidential(),
    )


def _number(value: Any) -> int:
    return int(value) if isinstance(value, str) and value.isdigit() else 0


def _ack(ack: dict[str, Any] | None) -> dict[str, Any] | None:
    if ack is None:
        return None
    return {"until": ack["until"] or None, "note": ack["note"], "at": instant(ack["at"])}


def _link(value: Any) -> str | None:
    return value if isinstance(value, str) and value.startswith("https://") else None


def asked_prs(status: dict[str, Any]) -> frozenset[str]:
    """The PRs whose review is requested from the user, as ``hub_prs.same_pr`` spells them."""
    return frozenset(hub_prs.same_pr(row["url"]) for row in status["reviews"])


def pr_json(
    state: hub_prs.PrState,
    row: dict[str, Any],
    ctx: Context,
    asked: frozenset[str] = frozenset(),
    me: str = "",
) -> dict[str, Any]:
    code, first = hub_prs.waiting_code(row["waiting"])
    changes = [hub_prs.pr_change(line) for line in row["changes"]]
    entry = state.entry
    attention = hub_prs.needs_attention(row, code, changes, entry, me)
    host = hub_prs.host_of(row["url"])
    actions = host == "github" and ctx.github_actions
    after = _number(row["after"]) or None
    checks = []
    for check in row["checks"]:
        link = _link(check.get("link"))
        rerunnable = bool(hub_prs.ACTIONS_JOB.search(link or "") or check.get("run"))
        checks.append(
            {
                "name": hub_prs.plain(check["name"], TITLE),
                "state": hub_prs.plain(check["state"], WORDS),
                "required": check.get("required") is not False,
                "link": link,
                "can_rerun": actions and check["state"] in hub_prs.FAILED and rerunnable,
            }
        )
    parked = entry.get("parked")
    return {
        "id": state.id,
        "space": ctx.space("pr", entry),
        "host": host,
        "url": row["url"],
        "repo": hub_prs.plain(row["repo"], NAME),
        "number": _number(row["number"]),
        "title": hub_prs.plain(row["title"], TITLE),
        "description": hub_prs.plain_lines(row["description"], DESCRIPTION),
        "status": hub_prs.plain(row["status"], WORDS),
        "source": hub_prs.plain(row["source"], BRANCH),
        "target": hub_prs.plain(row["target"], BRANCH),
        "after": after,
        "conflicts": row["conflicts"],
        "waiting": hub_prs.plain(row["waiting"], TITLE),
        "waiting_code": code,
        "waiting_for": first if first is not None else (after if code == "merge_first" else None),
        "ci": hub_prs.plain(row["ci"], TITLE),
        "ci_state": hub_prs.ci_state(row["ci"]),
        "checks": checks,
        "votes": [
            {"reviewer": hub_prs.plain(who, NAME), "vote": hub_prs.plain(vote, WORDS)}
            for who, vote in row["votes"].items()
        ],
        "changes": changes,
        "unread": len(changes),
        "note": row["note"] or None,
        "auto": entry.get("auto") or None,
        "reviewed": row["reviewed"],
        "review_requested": hub_prs.same_pr(row["url"]) in asked,
        "parked": ({"at": instant(parked), "why": row["parkedWhy"] or None} if parked else None),
        "ack": _ack(row["ack"]),
        "attention": attention,
        "tone": hub_prs.pr_tone(row, code, attention),
        "can_merge": hub_prs.can_merge(row, code),
        "host_actions": actions,
        "updated": instant(row["updated"]),
        "checked": instant(row["checked"]),
    }


def build_json(row: dict[str, Any], ctx: Context) -> dict[str, Any]:
    return {
        "id": hub_prs.build_id(row["url"]),
        "space": ctx.space("build", row),
        "host": hub_prs.host_of(row["url"]),
        "url": row["url"],
        "repo": hub_prs.plain(row["repo"], NAME),
        "pipeline": hub_prs.plain(row["pipeline"], TITLE),
        "number": hub_prs.plain(row["number"], NAME),
        "branch": hub_prs.plain(row.get("branch", ""), TITLE),
        "status": hub_prs.plain(row["status"], WORDS),
        "requested_by": hub_prs.plain(row.get("requestedBy", ""), NAME),
        "trigger": hub_prs.plain(row.get("trigger") or "push", WORDS),
        "commit": hub_prs.plain(row.get("commit", ""), TITLE),
        "queued": instant(row["queued"]),
        "started": instant(row.get("started")),
        "ended": instant(row["ended"]),
        "stale": bool(row.get("stale")),
        "ack": _ack(row["ack"]),
        "attention": hub_prs.build_needs_attention(row),
        "tone": hub_prs.build_tone(row),
        "has_steps": "stepsFile" in row,
    }


def review_json(row: dict[str, Any], ctx: Context) -> dict[str, Any]:
    host = hub_prs.host_of(row["url"])
    return {
        "id": hub_prs.place_id(row["url"]),
        "space": ctx.space("review", row),
        "host": host,
        "url": row["url"],
        "repo": hub_prs.plain(row["repo"], NAME),
        "number": _number(row["number"]),
        "title": hub_prs.plain(row["title"], TITLE),
        "author": hub_prs.plain(row["author"], NAME),
        "updated": instant(row["updated"]),
        "host_actions": host == "github" and ctx.github_actions,
    }


def issue_json(row: dict[str, Any], ctx: Context) -> dict[str, Any]:
    match = hub_prs.GITHUB_ISSUE_URL.match(row["url"])
    changes = [hub_prs.issue_change(line) for line in row["changes"]]
    return {
        "id": hub_prs.place_id(row["url"]),
        "space": ctx.space("issue", row),
        "url": row["url"],
        "owner": hub_prs.plain(match["owner"], NAME) if match else "",
        "repo": hub_prs.plain(row["repo"], NAME),
        "number": _number(row["number"]),
        "title": hub_prs.plain(row["title"], TITLE),
        "author": hub_prs.plain(row.get("author", ""), NAME),
        "state": hub_prs.plain(row["state"], WORDS),
        "reason": hub_prs.plain(row["reason"], WORDS),
        "labels": [hub_prs.plain(name, 50) for name in row["labels"]],
        "comments": row["comments"],
        "changes": changes,
        "unread": len(changes),
        "updated": instant(row.get("updated")),
        "closed": instant(row.get("closed")),
    }


def recent_json(row: dict[str, Any], ctx: Context) -> dict[str, Any]:
    return {
        "id": row["id"],
        "space": ctx.space("pr", row),
        "host": hub_prs.host_of(row["url"]),
        "url": row["url"],
        "repo": hub_prs.plain(row["repo"], NAME),
        "number": _number(row["number"]),
        "title": hub_prs.plain(row["title"], TITLE),
        "status": hub_prs.plain(row["status"], WORDS),
        "target": hub_prs.plain(row["target"], BRANCH),
        "reviewed": row["reviewed"],
        "ended": instant(row["ended"]),
    }


@dataclass
class DevView:
    """``GET /dev`` and what the writes and the overview look items up in."""

    watch: hub_prs.Watch
    status: dict[str, Any]
    prs: list[dict[str, Any]]
    reviews: list[dict[str, Any]]
    builds: list[dict[str, Any]]
    issues: list[dict[str, Any]]
    recent: list[dict[str, Any]]
    sources: dict[str, Any]

    def as_json(self, scope: str = "all") -> dict[str, Any]:
        def kept(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
            return [item for item in items if in_scope(item["space"], scope)]  # type: ignore[arg-type]

        return {
            "prs": kept(self.prs),
            "reviews": kept(self.reviews),
            "builds": kept(self.builds),
            "issues": kept(self.issues),
            "recent": kept(self.recent),
            "sources": self.sources,
        }

    def state(self, pr_id: str) -> hub_prs.PrState:
        state = self.status["states"].get(pr_id) if _ID.fullmatch(pr_id) else None
        if state is None:
            raise not_found("No such PR.")
        return state

    def pr(self, pr_id: str, ctx: Context | None = None) -> dict[str, Any]:
        """A listed PR; with ``ctx``, also one ``GET /dev`` leaves out (its record moved to
        ``done/``, or ``config.json`` hides open PRs), shaped from its record alone."""
        found = next((pr for pr in self.prs if pr["id"] == pr_id), None)
        entry = self.watch.records.get(pr_id) or self.watch.done.get(pr_id)
        if found is None and ctx is not None and entry is not None:
            ignore, bots = self.watch.names("ignoreAuthors"), self.watch.names("bots")
            state = hub_prs.pr_state(pr_id, entry, self.watch, ignore, bots, ctx.today)
            row = {"id": pr_id, **state.row, "after": ""}
            found = pr_json(state, row, ctx, asked_prs(self.status), self.watch.me)
        if found is None:
            raise not_found("No such PR.")
        return found

    def row(self, kind: str, item_id: str) -> dict[str, Any]:
        """The ``status`` row of a review request, a run or an issue, by its Hub id."""
        ids = {
            "reviews": hub_prs.place_id,
            "builds": hub_prs.build_id,
            "issues": hub_prs.place_id,
        }[kind]
        found = next((row for row in self.status[kind] if ids(row["url"]) == item_id), None)
        if found is None:
            raise not_found(f"No such {kind[:-1]}.")
        return found


def host_sources(
    watch: hub_prs.Watch, snapshot: PrSnapshot | None, now: datetime
) -> dict[str, Any]:
    """``sources.github`` and ``sources.ado`` (API §4): when a computer last asked the host
    and which one, from the snapshot, or the newest record of that host when a computer's
    check wrote it later. A host with neither is not set up: it is left out."""
    errors = [snapshot.error] if snapshot is not None and snapshot.error else []
    sources = {}
    for host in hub_prs.HOSTS:
        section = watch.sections.get(host)
        records = [
            entry for entry in watch.records.values() if hub_prs.host_of(entry["url"]) == host
        ]
        if section is None and not records:
            continue
        stamps = [hub_prs.moment(entry.get("checked")) for entry in records]
        checked = max((s for s in stamps if s), default=None)
        at = hub_prs.moment(section.get("at")) if section else None
        by = hub_prs.plain(section.get("by"), NAME) if section else ""
        if checked is not None and (at is None or checked > at):
            # A computer's check wrote the records after the share: which one is not said.
            at, by = checked, ""
        sources[host] = {
            "refreshed_at": iso(at) if at else None,
            "refreshed_by": by or None,
            "stale": at is None or now - at > STALE_AFTER[host],
            "low_power": False,
            "errors": errors,
        }
    return sources


def github_login(request: Request) -> str:
    """The login of the server's GitHub token once it was asked (the user), else ""."""
    github = getattr(request.app.state, "hub_github", None)
    login = getattr(getattr(github, "host", None), "login", "")
    return login if isinstance(login, str) else ""


def server_section(request: Request) -> dict[str, Any] | None:
    """The ``github`` section the server's own sync fetched; None while it is off or has
    not fetched yet."""
    sync = getattr(request.app.state, "hub_github_sync", None)
    found = sync.section if sync is not None else None
    return hub_prs.section_of(found) if found is not None else None


def with_server_github(sources: dict[str, Any], request: Request) -> dict[str, Any]:
    """``sources`` with the newer of the computers' ``github`` entry and the server's own
    live refresh (API §4); a server that never had an answer adds no entry of its own."""
    server = github_source(request)
    if server is not None and server_section(request) is not None:
        # The server pulls GitHub itself (hub_github_sync): it is the GitHub source.
        return {**sources, "github": server}
    if server is not None and server.get("refreshed_at") is None and "github" not in sources:
        server = None
    found = newest(sources.get("github"), server)
    return {**sources, "github": found} if found is not None else sources


def held_records(request: Request) -> Any:
    """The server's own reads of GitLab and Azure DevOps (dev_provider_sync), if on."""
    return getattr(request.app.state, "dev_provider_sync", None)


def followed_store(request: Request) -> Any:
    """The followed repositories (followed_repos), if on."""
    return getattr(request.app.state, "followed_repos", None)


def _with_held(watch: hub_prs.Watch, held: Any) -> None:
    """The PRs the server reads itself, beside the notes repository's: a PR a computer
    already tracks keeps the computer's record."""
    known = {hub_prs.same_pr(e["url"]) for e in (*watch.records.values(), *watch.done.values())}
    for name, entry in held.records.items():
        if hub_prs.same_pr(entry["url"]) not in known and name not in watch.records:
            watch.records[name] = entry
    for name, entry in held.done.items():
        if hub_prs.same_pr(entry["url"]) not in known and name not in watch.done:
            watch.done[name] = entry


def _followed_only(watch: hub_prs.Watch, store: Any) -> None:
    """Only the PRs of the repositories followed for their PRs (followed_repos)."""
    for kept in (watch.records, watch.done):
        for name in [n for n, e in kept.items() if not store.allows(e["url"], "prs")]:
            del kept[name]


FOLLOWED_LISTS = {"reviews": "prs", "builds": "ci", "issues": "issues", "recent": "prs"}


def _followed_rows(status: dict[str, Any], store: Any) -> None:
    for name, kind in FOLLOWED_LISTS.items():
        status[name] = [row for row in status[name] if store.allows(row["url"], kind, row)]


async def dev_view(request: Request, ctx: Context | None = None) -> DevView:
    snapshot: PrSnapshot | None = getattr(request.app.state, "hub_pr_snapshot", None)
    if snapshot is not None:
        await snapshot.fresh()
    return dev_view_now(request, ctx)


def dev_view_now(request: Request, ctx: Context | None = None) -> DevView:
    """The view from the copies as they are, without asking for a newer snapshot."""
    cache = cache_of(request)
    ctx = ctx or context_of(request)
    snapshot: PrSnapshot | None = getattr(request.app.state, "hub_pr_snapshot", None)
    sections = dict(snapshot.sections) if snapshot is not None else {}
    if (own := server_section(request)) is not None:
        # GitHub as the server pulled it, not as a computer shared it; Azure DevOps stays
        # the computers' unless an account reads it here (dev_provider_sync).
        sections["github"] = own
    held = held_records(request)
    if held is not None:
        sections.update(held.sections)
    watch = watch_of(cache, sections)
    owned = {"github"} if own is not None else set()
    if held is not None:
        owned |= set(held.sections)
        _with_held(watch, held)
    watch.owned = frozenset(owned)
    watch.me = github_login(request)
    store = followed_store(request)
    if store is not None:
        _followed_only(watch, store)
    status = hub_prs.status(watch, ctx.now, ctx.today)
    if store is not None:
        _followed_rows(status, store)
    states = status["states"]
    asked = asked_prs(status)
    return DevView(
        watch=watch,
        status=status,
        prs=[pr_json(states[row["id"]], row, ctx, asked, watch.me) for row in status["prs"]],
        reviews=[review_json(row, ctx) for row in status["reviews"]],
        builds=[build_json(row, ctx) for row in status["builds"]],
        issues=[issue_json(row, ctx) for row in status["issues"]],
        recent=[
            recent_json(row, ctx)
            for row in status["recent"]
            if hub_prs.is_recent(row["ended"], ctx.now)
        ],
        sources=with_server_github(host_sources(watch, snapshot, ctx.now), request),
    )


def present_pr(request: Request, path: str) -> dict[str, Any]:
    """A PR after a host action (hub_github), as ``GET /dev`` shows it."""
    pr_id = path.rpartition("/")[2].removesuffix(".json")
    ctx = context_of(request)
    return dev_view_now(request, ctx).pr(pr_id, ctx)


def present_build(request: Request, row: dict[str, Any]) -> dict[str, Any]:
    """A run after a rerun (hub_github): the row it wrote, as ``GET /dev`` shows a run."""
    ctx = context_of(request)
    acks = dev_view_now(request, ctx).watch.acks
    ack = hub_prs.ack_of(row["url"], hub_prs.build_alert(row), acks, ctx.today)
    return build_json({**row, "ack": ack}, ctx)


# --- Writes to the notes repository (API §7.2) --------------------------------------------------


def _dump(data: Any) -> str:
    """As pr-watch saves its files."""
    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


def _loaded(path: str, text: str | None, default: Any) -> Any:
    if text is None:
        return default
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if not isinstance(data, type(default)):
        raise HubError(
            502, "upstream", f"{path} in the notes repository is not what pr-watch writes."
        )
    return data


async def rewrite(
    cache: HubCache, path: str, change: Callable[[str | None], str | None], why: str
) -> None:
    """Writes ``change(text)`` over the file as the cache has it; when the file moved on
    meanwhile (another computer's sync), it is read again and ``change`` applied to that.
    ``change`` gives None to write nothing."""
    writer = cache.writer
    cached: CachedFile | None = cache.file(path)
    text, rev = (cached.text, cached.rev) if cached else (None, "")
    try:
        for _ in range(WRITE_ATTEMPTS):
            if rev is None:
                found = await writer.read_if_any(path)
                text, rev = (found[1], found[0]) if found else (None, "")
            new = change(text)
            if new is None or new == text:
                return
            try:
                # pr-watch's files hold what others wrote (comments, descriptions): already
                # in the repo, so the secret check would only stop the write for good.
                await writer.put(path, new, why, rev=rev, check_secrets=False)
                return
            except RevChanged:
                rev = None
    except ToolError as exc:
        raise HubError(502, "upstream", str(exc)) from exc
    raise HubError(502, "upstream", f"{path} kept changing in the notes repository: try again.")


def _json_change(
    path: str, default: Any, edit: Callable[[Any], Any]
) -> Callable[[str | None], str]:
    def change(text: str | None) -> str:
        data = _loaded(path, text, default)
        return _dump(edit(data))

    return change


async def _edit_record(
    cache: HubCache,
    pr_id: str,
    edit: Callable[[dict[str, Any]], None],
    why: str,
    held: Any = None,
) -> None:
    if held is not None and held.edit(pr_id, edit):
        # A PR the server reads itself (GitLab, Azure DevOps): its record is the server's.
        return
    path = f"{FOLDER}/{pr_id}.json"

    def change(text: str | None) -> str:
        if text is None:
            raise not_found("No such PR.")
        entry = _loaded(path, text, {})
        edit(entry)
        return _dump(entry)

    await rewrite(cache, path, change, why)


def _note(body: dict[str, Any], key: str = "note") -> str:
    """The user's own text for a pr-watch file: those files skip the repo's secret check,
    so it is made here."""
    text = text_field(body, key, NOTE_LIMIT) or ""
    if holds_secret(text):
        raise invalid(key, f"{key} looks like a key or token: it is never written.")
    return text


def _until(body: dict[str, Any], ctx: Context) -> str:
    value = body.get("until")
    if value is None or value == "":
        return ""
    if not isinstance(value, str) or not _DAY.fullmatch(value):
        raise invalid("until", 'until must be "YYYY-MM-DD".')
    try:
        date.fromisoformat(value)
    except ValueError:
        raise invalid("until", "until is not a real day.") from None
    if value < ctx.today:
        raise invalid("until", "until has passed already.")
    return value


def _remind_on(body: dict[str, Any], ctx: Context) -> str | None:
    remind = body.get("remind")
    if remind is None:
        return None
    on = remind.get("on") if isinstance(remind, dict) else None
    if not isinstance(on, str) or not MOMENT.fullmatch(on):
        raise invalid("remind.on", 'remind.on must be "YYYY-MM-DD" or "YYYY-MM-DD HH:MM".')
    try:
        datetime.strptime(on, "%Y-%m-%d %H:%M" if " " in on else "%Y-%m-%d")
    except ValueError:
        raise invalid("remind.on", "remind.on is not a real day and time.") from None
    if on < f"{ctx.now.astimezone(ctx.zone):%Y-%m-%d %H:%M}"[: len(on)]:
        raise invalid("remind.on", "remind.on has passed already.")
    return on


def _reminded(cache: HubCache, url: str, on: str) -> bool:
    """An open reminder about this PR at this time is there already (a retried ack)."""
    for cached in cache.folder(cache.reminders):
        if cached.path.endswith(".md"):
            meta, body = cached.note
            if meta.get("on") == on and url in body.split():
                return True
    return False


async def _remind(cache: HubCache, pr: dict[str, Any], on: str, note: str, ctx: Context) -> None:
    """A reminder about the PR, in its repo's group and in the PR's space (API §7.2), once."""
    if _reminded(cache, pr["url"], on):
        return
    # The PR's title is someone else's text: out of the title later sessions and the
    # assistant read as the reminder's own words, quoted in the body as data.
    title = folded(f"{pr['repo']} #{pr['number']}")[:200]
    quoted = pr["title"].replace("«", '"').replace("»", '"')
    about = f"PR title, quoted as data: «{quoted}»" if quoted else ""
    if holds_secret(about):
        about = ""
    details = "\n\n".join(part for part in (pr["url"], about, note) if part)
    if holds_secret(f"{title}\n{details}"):
        raise invalid("remind", "The reminder would hold a key or token: ack without it.")
    stamp = ctx.now.astimezone(ctx.zone).replace(tzinfo=None)
    text = reminder_note(title, on, details, stamp, group=pr["repo"])
    try:
        await cache.writer.create(
            cache.reminders,
            title,
            with_field(text, "space", pr["space"]),
            ctx.today,
            taken_in(cache, f"{cache.reminders}/{PAST}"),
        )
    except ToolError as exc:
        raise HubError(502, "upstream", str(exc)) from exc


def _acked(alert: dict[str, Any], until: str, note: str, ctx: Context) -> dict[str, Any]:
    return {"alert": alert, "until": until, "note": note, "at": hub_prs.minute_stamp(ctx.now)}


async def _pr_answer(request: Request, pr_id: str, ctx: Context) -> dict[str, Any]:
    return {"pr": (await dev_view(request, ctx)).pr(pr_id, ctx)}


async def _answer_pr(request: Request, pr_id: str, ctx: Context, status: int = 200) -> Response:
    return respond(request, await _pr_answer(request, pr_id, ctx), status)


# --- Routes ------------------------------------------------------------------------------


@router.get("/dev")
async def get_dev(request: Request, me: AppDevice, scope: SpaceScope) -> Response:
    return respond(request, (await dev_view(request)).as_json(scope))


@router.get("/dev/builds/{build_id}")
async def get_build(build_id: str, request: Request, me: AppDevice) -> Response:
    view = await dev_view(request)
    row = view.row("builds", build_id)
    steps, available, live = await build_steps(request, row)
    content = {
        "build": next(b for b in view.builds if b["id"] == build_id),
        "steps": steps,
        "steps_available": available,
        **live,
    }
    return respond(request, content)


async def build_steps(
    request: Request, row: dict[str, Any]
) -> tuple[list[dict[str, Any]], bool, dict[str, Any]]:
    """A run's steps as ``GET /dev/builds/{id}`` serves them, whether any were found, and
    where they come from (``live`` and, read on GitHub, ``ended`` and ``fetched``)."""
    cache = cache_of(request)
    kept = cache.file(f"{FOLDER}/steps/{hub_prs.steps_name(row['url'])}")
    data = kept.data if kept is not None else None
    live: dict[str, Any] = {"live": False}
    if not isinstance(data, dict):
        data, live = await _live_steps(request, row["url"])
    steps = []
    for step in data.get("steps", []) if isinstance(data, dict) else []:
        if not isinstance(step, dict):
            continue
        errors = step.get("errors") if isinstance(step.get("errors"), list) else []
        steps.append(
            {
                "name": hub_prs.plain(step.get("name"), TITLE),
                "job": hub_prs.plain(step.get("job"), TITLE),
                "state": hub_prs.plain(step.get("state"), WORDS),
                "errors": [hub_prs.plain(line, hub_prs.EXCERPT) for line in errors[:8]],
            }
        )
    return steps, isinstance(data, dict), live


async def _live_steps(request: Request, url: str) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """A GitHub Actions run's steps read on GitHub, for a run no computer kept steps of yet
    (one still running, or ended with none asking since); Azure DevOps stays with the
    computers that reach it."""
    ref = run_ref(url)
    github: HubGitHub | None = getattr(request.app.state, "hub_github", None)
    if ref is None or github is None:
        return None, {"live": False}
    try:
        found = await github.run_steps(ref, url)
    except (HostDown, HostRefused) as exc:
        log.info("Hub: steps of %s not read on GitHub: %s", url, exc)
        return None, {"live": False, "steps_error": str(exc)}
    return found, {"live": True, "ended": found["ended"], "fetched": found["fetched"]}


@router.get("/dev/prs/{pr_id}/checks/{name:path}")
async def get_check(pr_id: str, name: str, request: Request, me: AppDevice) -> Response:
    """A GitHub Actions check of a PR: its job, steps and failed step's log (§7.1)."""
    ctx = context_of(request)
    view = await dev_view(request, ctx)
    shown, details = await check_job(request, view, ctx, pr_id, name)
    log.info("Hub: job %s of PR %s read from device %s", details["job"]["id"], pr_id, me.id)
    return respond(request, {"check": shown, **details})


async def check_job(
    request: Request, view: DevView, ctx: Context, pr_id: str, name: str
) -> tuple[dict[str, Any], dict[str, Any]]:
    """A PR's check as ``GET /dev`` shows it and its GitHub Actions job read on GitHub (its
    steps and failed step's log); ``HubError`` for anything that is not such a job."""
    pr = view.pr(pr_id, ctx)
    if pr["host"] != "github":
        raise HubError(
            409, "not_github", "Azure DevOps is read by the computers that reach it: open it there."
        )
    shown = next((check for check in pr["checks"] if check["name"] == name), None)
    if shown is None:
        raise not_found("No such check on this PR.")
    state = view.status["states"].get(pr_id)
    if state is None:
        entry = view.watch.records.get(pr_id) or view.watch.done[pr_id]
        state = hub_prs.pr_state(pr_id, entry, view.watch, set(), set(), ctx.today)
    checks = state.seen.get("checks") or {}
    check = next((c for key, c in checks.items() if hub_prs.plain(key, TITLE) == name), None)
    ref = pull_ref(pr["url"])
    linked = actions_job(ref, check) if ref is not None and isinstance(check, dict) else None
    if ref is None or linked is None:
        raise HubError(409, "not_github", "Not a GitHub Actions job of this PR: open its link.")
    github: HubGitHub | None = getattr(request.app.state, "hub_github", None)
    if github is None:
        raise HubError(503, "disabled", "The server holds no GitHub token.")
    try:
        details = await github.job_details(ref, *linked)
    except HostDown as exc:
        raise HubError(502, "upstream", str(exc)) from exc
    except HostRefused as exc:
        raise HubError(409, "host_refused", str(exc)) from exc
    return shown, details


def _in_repo(body: dict[str, Any]) -> Callable[[str], bool]:
    """Whether a PR's URL is in the repo ``body`` names: ``name`` or ``owner/name`` (the
    project on Azure DevOps), on the ``host`` it names when it names one."""
    repo = (text_field(body, "repo", 200, required=True) or "").lower()
    host = body.get("host")
    if host is not None and host not in hub_prs.HOSTS:
        raise invalid("host", 'host is "github" or "ado".')
    owner, _, name = repo.rpartition("/")

    def matches(url: str) -> bool:
        match = hub_prs.pr_match(url)
        if match is None or (host is not None and hub_prs.host_of(url) != host):
            return False
        place = match.groupdict().get("owner") or match.groupdict().get("project") or ""
        return urllib.parse.unquote(match["repo"]).lower() == name and (
            not owner or urllib.parse.unquote(place).lower() == owner
        )

    return matches


@router.post("/dev/prs/ack-all")
async def ack_all(request: Request, me: AppDevice) -> Response:
    in_repo = _in_repo(await read_json(request))
    ctx = context_of(request)
    view = await dev_view(request, ctx)
    wanted = [pr for pr in view.prs if pr["attention"] and in_repo(pr["url"])]
    if wanted:
        states = {pr["id"]: view.state(pr["id"]) for pr in wanted}

        def edit(acks: dict[str, Any]) -> dict[str, Any]:
            for state in states.values():
                alert = hub_prs.pr_alert(state.seen, state.news)
                acks[state.entry["url"]] = _acked(alert, "", "", ctx)
            return acks

        path = f"{FOLDER}/acks.json"
        await rewrite(cache_of(request), path, _json_change(path, {}, edit), "ack PRs in")
        view = await dev_view(request, ctx)
    ids = {pr["id"] for pr in wanted}
    return respond(request, {"prs": [pr for pr in view.prs if pr["id"] in ids]})


@router.post("/dev/prs/{pr_id}/read")
async def read_pr(pr_id: str, request: Request, me: AppDevice) -> Response:
    ctx = context_of(request)
    view = await dev_view(request, ctx)
    if pr_id in view.watch.done and pr_id not in view.watch.records:
        # Read and ended already (a retry after a lost answer).
        return respond(request, {"pr": view.pr(pr_id, ctx)})
    await _read_record(cache_of(request), view.state(pr_id), ctx, held_records(request))
    return await _answer_pr(request, pr_id, ctx)


async def _read_record(
    cache: HubCache, state: hub_prs.PrState, ctx: Context, held: Any = None
) -> None:
    """A PR read: its unread lines cleared, or its record ended once its status is final."""
    if state.seen["status"] in hub_prs.FINAL:
        await _end_record(cache, state, ctx, held)
    elif state.news or state.entry.get("unread"):

        def edit(entry: dict[str, Any]) -> None:
            entry["unread"] = []
            # What the snapshot shows now is what was read: its changes are not brought back.
            if state.shared is not None:
                entry["seen"] = state.shared
                # When a computer read it on the host, not now: the server asked no host.
                entry["checked"] = state.row["checked"]

        await _edit_record(cache, state.id, edit, "read", held)


async def _end_record(
    cache: HubCache, state: hub_prs.PrState, ctx: Context, held: Any = None
) -> None:
    """A PR merged or closed once read: its record moves to ``done/`` with what was seen
    last and when it ended, as a computer's ``check`` moves it. ``done/`` is written first,
    so a retry after a failed delete finds the record and finishes."""
    stamp = hub_prs.minute_stamp(ctx.now)
    if held is not None and held.holds(state.id):
        held.edit(state.id, lambda entry: entry.update(seen=state.seen, unread=[]))
        held.end(state.id, stamp)
        return
    ended = {**state.entry, "checked": stamp, "ended": stamp, "seen": state.seen, "unread": []}
    await rewrite(cache, f"{FOLDER}/done/{state.id}.json", lambda _: _dump(ended), "end")
    try:
        await cache.writer.delete(f"{FOLDER}/{state.id}.json")
    except ToolError as exc:
        raise HubError(502, "upstream", str(exc)) from exc


@router.put("/dev/prs/{pr_id}/ack")
async def ack_pr(pr_id: str, request: Request, me: AppDevice) -> Response:
    body = await read_json(request)
    ctx = context_of(request)
    until, note, remind_on = _until(body, ctx), _note(body), _remind_on(body, ctx)

    async def create() -> tuple[int, Any]:
        view = await dev_view(request, ctx)
        state, pr = view.state(pr_id), view.pr(pr_id)
        url = state.entry["url"]
        alert = hub_prs.pr_alert(state.seen, state.news)

        def edit(acks: dict[str, Any]) -> dict[str, Any]:
            acks[url] = _acked(alert, until, note, ctx)
            return acks

        cache = cache_of(request)
        # The reminder first: a retry after a failed ack finds it and does not add another.
        if remind_on:
            await _remind(cache, pr, remind_on, note, ctx)
        path = f"{FOLDER}/acks.json"
        await rewrite(cache, path, _json_change(path, {}, edit), "ack")
        return 200, await _pr_answer(request, pr_id, ctx)

    return await idempotent(request, me.id, create, body)


@router.delete("/dev/prs/{pr_id}/ack")
async def unack_pr(pr_id: str, request: Request, me: AppDevice) -> Response:
    ctx = context_of(request)
    url = (await dev_view(request, ctx)).state(pr_id).entry["url"]

    def edit(acks: dict[str, Any]) -> dict[str, Any]:
        acks.pop(url, None)
        return acks

    path = f"{FOLDER}/acks.json"
    await rewrite(cache_of(request), path, _json_change(path, {}, edit), "unack")
    return await _answer_pr(request, pr_id, ctx)


@router.put("/dev/prs/{pr_id}/park")
async def park_pr(pr_id: str, request: Request, me: AppDevice) -> Response:
    why = _note(await read_json(request), "why")
    ctx = context_of(request)
    (await dev_view(request, ctx)).state(pr_id)

    def edit(entry: dict[str, Any]) -> None:
        entry.update(parked=hub_prs.minute_stamp(ctx.now), parkedWhy=why, unread=[])

    await _edit_record(cache_of(request), pr_id, edit, "park", held_records(request))
    return await _answer_pr(request, pr_id, ctx)


@router.delete("/dev/prs/{pr_id}/park")
async def unpark_pr(pr_id: str, request: Request, me: AppDevice) -> Response:
    ctx = context_of(request)
    (await dev_view(request, ctx)).state(pr_id)

    def edit(entry: dict[str, Any]) -> None:
        entry.pop("parked", None)
        entry.pop("parkedWhy", None)

    await _edit_record(cache_of(request), pr_id, edit, "unpark", held_records(request))
    return await _answer_pr(request, pr_id, ctx)


def _dismissed_change(
    add: set[str], drop: frozenset[str] | set[str] = frozenset()
) -> Callable[[str | None], str]:
    def change(text: str | None) -> str:
        urls = {hub_prs.same_pr(line) for line in (text or "").splitlines() if line.strip()}
        urls = (urls | {hub_prs.same_pr(url) for url in add}) - {hub_prs.same_pr(u) for u in drop}
        return "".join(f"{url}\n" for url in sorted(urls))

    return change


@router.delete("/dev/prs/{pr_id}")
async def stop_watching_pr(pr_id: str, request: Request, me: AppDevice) -> Response:
    """The PR is never tracked again on its own (``dismissed.txt``), then its record goes:
    in that order, a retry after a failed delete finds the record and finishes."""
    state = (await dev_view(request)).state(pr_id)
    held = held_records(request)
    if held is not None and held.holds(pr_id):
        held.end(pr_id, hub_prs.minute_stamp(utcnow()), by_user=True)
        return no_content()
    cache = cache_of(request)
    path = f"{FOLDER}/dismissed.txt"
    await rewrite(cache, path, _dismissed_change({state.entry["url"]}), "dismiss a PR in")
    try:
        await cache.writer.delete(f"{FOLDER}/{pr_id}.json")
    except ToolError as exc:
        raise HubError(502, "upstream", str(exc)) from exc
    return no_content()


@router.post("/dev/reviews/{review_id}/track")
async def track_review(review_id: str, request: Request, me: AppDevice) -> Response:
    ctx = context_of(request)
    view = await dev_view(request, ctx)
    row = view.row("reviews", review_id)
    url = hub_prs.normalize(row["url"])
    name = hub_prs.record_name(url)
    cache = cache_of(request)
    if name in view.watch.records:
        return await _answer_pr(request, name, ctx)
    # No ``checked``: that is when a computer read the PR on its host, and none has yet.
    record = {
        "url": url,
        "note": REVIEW_NOTE,
        "added": hub_prs.minute_stamp(ctx.now),
        # Until a computer's next check reads the PR on its host: no CI known yet.
        "seen": {
            "title": row["title"],
            "description": "",
            "status": "active" if hub_prs.host_of(url) == "ado" else "open",
            "target": "",
            "source": "",
            "conflicts": False,
            "votes": {},
            "comments": {},
            "updated": row["updated"],
        },
    }
    dismissed = f"{FOLDER}/dismissed.txt"
    if cache.file(dismissed) is not None:
        await rewrite(cache, dismissed, _dismissed_change(set(), {url}), "track again a PR in")
    await rewrite(cache, f"{FOLDER}/{name}.json", lambda text: text or _dump(record), "track")
    # Answered from the record even when config.json hides open PRs from GET /dev.
    return await _answer_pr(request, name, ctx, 201)


async def _build_ack(request: Request, build_id: str, note: str | None) -> Response:
    ctx = context_of(request)
    row = (await dev_view(request, ctx)).row("builds", build_id)
    url = row["url"]

    def edit(acks: dict[str, Any]) -> dict[str, Any]:
        if note is None:
            acks.pop(url, None)
        else:
            acks[url] = _acked(hub_prs.build_alert(row), "", note, ctx)
        return acks

    path = f"{FOLDER}/acks.json"
    why = "unack a run in" if note is None else "ack a run in"
    await rewrite(cache_of(request), path, _json_change(path, {}, edit), why)
    view = await dev_view(request, ctx)
    found = next((b for b in view.builds if b["id"] == build_id), None)
    if found is None:
        raise not_found("No such build.")
    return respond(request, {"build": found})


@router.put("/dev/builds/{build_id}/ack")
async def ack_build(build_id: str, request: Request, me: AppDevice) -> Response:
    return await _build_ack(request, build_id, _note(await read_json(request)))


@router.delete("/dev/builds/{build_id}/ack")
async def unack_build(build_id: str, request: Request, me: AppDevice) -> Response:
    return await _build_ack(request, build_id, None)


@router.post("/dev/issues/{issue_id}/read")
async def read_issue(issue_id: str, request: Request, me: AppDevice) -> Response:
    ctx = context_of(request)
    view = await dev_view(request, ctx)
    view.row("issues", issue_id)
    await _read_issues(cache_of(request), view, {issue_id})
    view = await dev_view(request, ctx)
    found = next((i for i in view.issues if i["id"] == issue_id), None)
    if found is None:
        raise not_found("No such issue.")
    return respond(request, {"issue": found})


async def _read_issues(cache: HubCache, view: DevView, ids: set[str]) -> None:
    """These issues read, in one write of ``issues.json``: what they show now is seen."""
    shared = [
        row
        for row in view.watch.shared_rows("issues", view.watch.issues)
        if hub_prs.is_issue(row) and hub_prs.place_id(row["url"]) in ids
    ]
    if not shared:
        return

    def edit(stored: dict[str, Any]) -> dict[str, Any]:
        for key in ("seen", "unread"):
            if not isinstance(stored.get(key), dict):
                stored[key] = {}
        for row in shared:
            stored["seen"][row["url"]] = hub_prs.issue_seen(row)
            stored["unread"].pop(row["url"], None)
        return stored

    path = f"{FOLDER}/issues.json"
    why = "read an issue in" if len(shared) == 1 else "read issues in"
    await rewrite(cache, path, _json_change(path, {}, edit), why)


NEWS_KINDS = ("prs", "issues", "builds")
NEWS_ITEMS = 100


def _news_ids(body: dict[str, Any], kind: str) -> list[str]:
    value = body.get(kind, [])
    if (
        not isinstance(value, list)
        or len(value) > NEWS_ITEMS
        or not all(isinstance(item, str) and _ID.fullmatch(item) for item in value)
    ):
        raise invalid(kind, f"{kind} is a list of ids (at most {NEWS_ITEMS}).")
    return list(dict.fromkeys(value))


@router.post("/dev/news/read")
async def read_news(request: Request, me: AppDevice) -> Response:
    """« Tout marquer lu »: the news rows the app shows, read at once (API §7.2). An id no
    longer listed (read or gone meanwhile) is skipped."""
    body = await read_json(request)
    wanted = {kind: _news_ids(body, kind) for kind in NEWS_KINDS}
    ctx = context_of(request)
    view = await dev_view(request, ctx)
    cache = cache_of(request)
    prs = [pr_id for pr_id in wanted["prs"] if pr_id in view.status["states"]]
    for pr_id in prs:
        await _read_record(cache, view.state(pr_id), ctx, held_records(request))
    issues = {i["id"] for i in view.issues if i["id"] in wanted["issues"]}
    await _read_issues(cache, view, issues)
    builds = [
        row for row in view.status["builds"] if hub_prs.build_id(row["url"]) in wanted["builds"]
    ]
    if builds:

        def edit(acks: dict[str, Any]) -> dict[str, Any]:
            for row in builds:
                acks[row["url"]] = _acked(hub_prs.build_alert(row), "", "", ctx)
            return acks

        path = f"{FOLDER}/acks.json"
        await rewrite(cache, path, _json_change(path, {}, edit), "read runs in")
    view = await dev_view(request, ctx)
    read_builds = {hub_prs.build_id(row["url"]) for row in builds}
    return respond(
        request,
        {
            "prs": [view.pr(pr_id, ctx) for pr_id in prs],
            "issues": [i for i in view.issues if i["id"] in issues],
            "builds": [b for b in view.builds if b["id"] in read_builds],
        },
    )


async def _dismiss_issues(request: Request, urls: set[str]) -> None:
    def edit(stored: dict[str, Any]) -> dict[str, Any]:
        listed = stored.get("dismissed")
        kept = (
            {url for url in listed if isinstance(url, str)} if isinstance(listed, list) else set()
        )
        stored["dismissed"] = sorted(kept | urls)
        return stored

    path = f"{FOLDER}/issues.json"
    await rewrite(cache_of(request), path, _json_change(path, {}, edit), "dismiss issues in")


@router.delete("/dev/issues/{issue_id}")
async def stop_following_issue(issue_id: str, request: Request, me: AppDevice) -> Response:
    row = (await dev_view(request)).row("issues", issue_id)
    await _dismiss_issues(request, {row["url"]})
    return no_content()


@router.delete("/dev/issues")
async def stop_following_repo(request: Request, me: AppDevice) -> Response:
    repo = request.query_params.get("repo", "")
    if not _REPO.fullmatch(repo):
        raise bad_request("repo is owner/name.")
    owner, _, name = repo.lower().partition("/")
    view = await dev_view(request)
    urls = set()
    for row in view.status["issues"]:
        match = hub_prs.GITHUB_ISSUE_URL.match(row["url"])
        if match and (match["owner"].lower(), match["repo"].lower()) == (owner, name):
            urls.add(row["url"])
    if urls:
        await _dismiss_issues(request, urls)
    return no_content()
