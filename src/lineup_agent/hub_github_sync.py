"""GitHub pulled by the server itself (docs/hub.md, docs/hub-api.md §4 and §7).

Every ``HUB_GITHUB_POLL_SECONDS`` (3 minutes by default; 0 turns it off), and on each pull to
refresh, the server asks GitHub with its own token for everything the app shows of it:

- the open PRs involving the token's user (``involves:``, archived repos left out) that no
  record follows yet: tracked as pr-watch tracks the user's own (``auto``: ``opened``,
  ``assigned``, ``approved``, else ``involved``), never one in ``done/`` or in
  ``dismissed.txt``;
- every tracked GitHub PR, its record brought up to date as ``hub_github``'s refresh does
  (``pr_watch.py check --quiet``): checks, comments, votes, conflicts and status;
- the PRs whose review is requested from the user, the issues they follow and their pipeline
  runs, found as pr-watch finds them, kept as the ``github`` section of pr-watch's shared
  snapshot (same shape) in ``<HUB_DIR>/github-sync.json``; the dev view shows it in place of
  the one a computer shared. The lists a search finds are searched one a run (the first run
  all of them), the search limit tripping on a few in a row; the review requests follow the
  PRs themselves in between (``requested_reviewers``).

What it writes to the notes repository (new records, records that changed, those moved to
``done/``) goes in one commit per poll at most, none when nothing changed, each record in
place of the very version it was computed from. Reads are conditional (``If-None-Match``:
a ``304`` costs nothing against the rate limit) and a rate limit is waited out resource by
resource (``github_limits``): the search limit, the one GitHub trips first, leaves the
records' reads going. The computers' pr-watch files stay for their own Claude Code sessions.
Azure DevOps stays with the computers that reach it: the server holds no credential for it.

GitHub's webhooks are the first source where they are set up (docs/dev-activity.md): a delivery
about a PR, a review, a comment, a check, a status or a workflow run (``WEBHOOK_EVENTS``)
names what to read, and a run a few seconds later reads that alone, no search, a new PR of
the user's taken from the payload. The poll is the safety net: a repo whose webhook spoke in
the last ``WEBHOOK_TRUST`` is read again only every ``HUB_GITHUB_RESYNC_SECONDS`` (a missed
or failed delivery is caught then), one that never did, or fell silent, every poll as before;
a restart reads everything once, and the lists (new PRs, review requests, issues) still come
from the poll's searches, the only way to see the repos that send no webhook.
"""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import re
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
from fastapi import FastAPI

from lineup_agent import hub_prs
from lineup_agent.github_limits import CORE, SEARCH, GitHubLimits, reached, resource_of
from lineup_agent.hub_cache import CachedFile, HubCache, write_atomically
from lineup_agent.hub_github import (
    API_VERSION,
    DONE,
    ENDED_BY_USER,
    FETCH_CONCURRENCY,
    FINAL,
    MACHINE,
    PAGE,
    SKIPS_SHOWN,
    WATCH,
    Asked,
    GitHubHost,
    HostDown,
    HostRefused,
    HubGitHub,
    Pull,
    StaleSnapshot,
    _config,
    _dump,
    _looked_since,
    _message,
    _saw_later,
    _scrubbed,
    advance,
    host_stamp,
    is_entry,
    pull_of,
    pull_ref,
    record_name,
    stamp,
    unreadable,
    watched,
)
from lineup_agent.tools.assistant_notes import FileVersion, NotesRepo, WriteConflict
from lineup_agent.tools.base import ToolError
from lineup_agent.tools.github import API_URL

log = logging.getLogger(__name__)

POLL_SECONDS = 180
STATE_FILE = "github-sync.json"
STATE_VERSION = 1
# How long the poll waits for the notes repository's first read before asking GitHub.
READY_WAIT = 5.0
# The answers kept with their ETag, to ask again conditionally.
ETAGS_KEPT = 4000
ISSUE_DAYS = 30
# The lists found by a search, one of them a run at most (``GitHubSync._searches``).
SEARCHES = ("prs", "reviews", "issues")
# How often a PR (or a repo's runs) is read again anyway while its repo's webhook speaks.
RESYNC_SECONDS = 1800
# A repo whose last delivery is older than this is polled as if it had no webhook.
WEBHOOK_TRUST = timedelta(hours=24)
# A delivery waits this long for the ones that follow it (a run's checks come in a burst).
KICK_DELAY = 3.0
# Deliveries kept for the next run; past that, the next poll reads everything instead.
KICKS_KEPT = 200
# The deliveries the sync reads (docs/dev-activity.md); ``push`` is the notes repository's
# (hub_webhook).
WEBHOOK_EVENTS = frozenset(
    {
        "pull_request",
        "pull_request_review",
        "pull_request_review_comment",
        "issue_comment",
        "issues",
        "check_run",
        "check_suite",
        "status",
        "workflow_run",
    }
)
KEEP_DAYS = hub_prs.KEEP_DAYS
BUILD_HOURS = hub_prs.BUILD_HOURS
# pr-watch's auto-tracked PRs (``AUTO_TRACK``), and those the user is otherwise involved in.
AUTO = {
    "opened": "opened by you",
    "assigned": "assigned to you",
    "approved": "approved by you",
    "involved": "involves you",
}
RUN_STATES = {
    "queued": "queued",
    "waiting": "queued",
    "requested": "queued",
    "pending": "queued",
    "in_progress": "running",
}
RUN_RESULTS = {
    "success": "succeeded",
    "neutral": "succeeded",
    "failure": "failed",
    "timed_out": "failed",
    "action_required": "failed",
    "startup_failure": "failed",
    "cancelled": "canceled",
    "skipped": "canceled",
    "stale": "canceled",
}
_REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")


def utcnow() -> datetime:
    return datetime.now(UTC)


def second_stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- GitHub, asked conditionally -------------------------------------------------------------


class RateLimited(HostDown):
    """GitHub's rate limit on ``resource`` is reached: nothing is asked of it before
    ``until``."""

    def __init__(self, until: datetime, resource: str = CORE) -> None:
        super().__init__(reached(resource, until))
        self.until = until
        self.resource = resource


class ConditionalHost(GitHubHost):
    """The server's GitHub, each read asked with the ETag of its last answer (a ``304``
    gives that answer again, free against the rate limit), and no read at all of a resource
    while its rate limit holds; the searches go through the shared gate, one at a time."""

    def __init__(
        self,
        http: httpx.AsyncClient,
        token: str,
        api_url: str = API_URL,
        clock: Callable[[], datetime] = utcnow,
        limits: GitHubLimits | None = None,
    ) -> None:
        super().__init__(http, token, api_url)
        self._clock = clock
        self.limits = limits if limits is not None else GitHubLimits(clock)
        self._known: OrderedDict[str, tuple[str, Any]] = OrderedDict()
        self.asked = 0
        self.unchanged = 0

    def blocked(self, resource: str = CORE) -> datetime | None:
        return self.limits.blocked(resource)

    async def _get(self, path: str) -> Any:
        return await self.read(path)

    async def read(self, path: str) -> Any:
        resource = resource_of(path)
        if (until := self.blocked(resource)) is not None:
            raise RateLimited(until, resource)
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
        }
        known = self._known.get(path)
        if known is not None:
            headers["If-None-Match"] = known[0]
        try:
            if resource == SEARCH:
                async with self.limits.search() as held:
                    if held is not None:
                        raise RateLimited(held, SEARCH)
                    resp = await self._http.get(
                        f"{self._api}/{path}", headers=headers, follow_redirects=True
                    )
            else:
                resp = await self._http.get(
                    f"{self._api}/{path}", headers=headers, follow_redirects=True
                )
        except httpx.HTTPError as exc:
            raise HostDown(f"GitHub unavailable: {type(exc).__name__}") from exc
        self.asked += 1
        verdict = self.limits.note(resp, path)
        if verdict.refused and verdict.until is not None:
            raise RateLimited(verdict.until, verdict.resource)
        status = resp.status_code
        if status == 304 and known is not None:
            self.unchanged += 1
            self._known.move_to_end(path)
            return copy.deepcopy(known[1])
        if status >= 500 or status == 429:
            raise HostDown(f"GitHub {_message(resp)}")
        if resp.is_error:
            raise HostRefused(status, f"GitHub {_message(resp)}")
        if not resp.is_success:
            raise HostDown("GitHub answered oddly.")
        try:
            data = resp.json() if resp.content.strip() else {}
        except ValueError as exc:
            raise HostDown("GitHub answered oddly.") from exc
        if etag := resp.headers.get("etag"):
            self._known[path] = (etag, data)
            self._known.move_to_end(path)
            while len(self._known) > ETAGS_KEPT:
                self._known.popitem(last=False)
        return copy.deepcopy(data)


# --- What a poll finds -------------------------------------------------------------------------


@dataclass
class Found:
    """One part of what a poll looks up: its rows (None: not asked, or GitHub did not
    answer, so the last ones stay) and its error lines."""

    rows: list[Any] | None = None
    errors: list[str] = field(default_factory=list)
    limited: bool = False


def _dicts(value: Any) -> list[dict[str, Any]]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _login(value: Any) -> str:
    login = value.get("login") if isinstance(value, dict) else None
    return login if isinstance(login, str) else ""


def _auto_kinds(config: dict[str, Any]) -> set[str]:
    """``autoTrack`` in config.json, as pr-watch reads it (all kinds by default)."""
    kinds = config.get("autoTrack", list(AUTO))
    return {kind for kind in kinds if kind in AUTO} if isinstance(kinds, list) else set()


def _empty_section() -> dict[str, Any]:
    return {"at": "", "by": "", "kinds": {}, "prs": {}, "builds": [], "reviews": [], "issues": []}


def _repo_of(url: str) -> str:
    match = hub_prs.GITHUB_URL.match(url)
    return f"{match['owner']}/{match['repo']}".lower() if match else ""


# --- What a webhook names ----------------------------------------------------------------------


@dataclass
class Targets:
    """What deliveries ask to read: the PRs (one spelling each), the untracked PRs that may
    be the user's (search-shaped items, by URL), which lists, and which repos' runs."""

    prs: set[str] = field(default_factory=set)
    candidates: dict[str, dict[str, Any]] = field(default_factory=dict)
    reviews: bool = False
    issues: bool = False
    builds: set[str] = field(default_factory=set)
    repos: set[str] = field(default_factory=set)
    # More deliveries than kept: the next poll reads everything, nothing can be named.
    everything: bool = False

    def merge(self, other: Targets) -> Targets:
        return Targets(
            self.prs | other.prs,
            {**self.candidates, **other.candidates},
            self.reviews or other.reviews,
            self.issues or other.issues,
            self.builds | other.builds,
            self.repos | other.repos,
            self.everything or other.everything,
        )


def _logins(value: Any) -> set[str]:
    return {_login(item).lower() for item in _dicts(value)} - {""}


def _pr_item(pr: dict[str, Any], me: str, involved: bool) -> tuple[str, dict[str, Any]] | None:
    """A PR of a payload as a search item ``_new_prs`` reads, with whether the delivery
    itself shows the user involved (asked a review, commenting, reviewing)."""
    url = hub_prs.normalize(str(pr.get("html_url") or ""))
    if pull_ref(url) is None:
        return None
    mine = me.lower()
    item = {
        "html_url": url,
        "title": str(pr.get("title") or ""),
        "user": pr.get("user") if isinstance(pr.get("user"), dict) else {},
        "assignees": _dicts(pr.get("assignees")),
        "updated_at": str(pr.get("updated_at") or ""),
        "involved": bool(mine) and (involved or mine in _logins(pr.get("requested_reviewers"))),
    }
    return url, item


def targets_of(event: str, payload: dict[str, Any], me: str) -> Targets | None:
    """What a delivery names, None when it names nothing the sync reads."""
    repository = payload.get("repository")
    repo = repository.get("full_name") if isinstance(repository, dict) else None
    if not isinstance(repo, str) or not _REPO.fullmatch(repo):
        return None
    found = Targets(repos={repo.lower()})
    mine = me.lower()
    sender = _login(payload.get("sender")).lower()
    by_me = bool(mine) and sender == mine

    def pull(pr: Any, involved: bool) -> None:
        if isinstance(pr, dict) and (named := _pr_item(pr, me, involved)) is not None:
            url, item = named
            found.prs.add(hub_prs.same_pr(url))
            found.candidates[url] = item

    if event == "pull_request":
        action = str(payload.get("action") or "")
        pr = payload.get("pull_request")
        pull(pr, False)
        asked = (
            isinstance(pr, dict) and bool(mine) and mine in _logins(pr.get("requested_reviewers"))
        )
        # The review requests move when one is made or taken back, or when a PR the user
        # was asked to review closes or turns into a draft.
        if action.startswith("review_request") or (
            asked and action in ("closed", "converted_to_draft", "ready_for_review")
        ):
            found.reviews = True
    elif event in ("pull_request_review", "pull_request_review_comment"):
        pull(payload.get("pull_request"), by_me)
        found.reviews = found.reviews or (by_me and event == "pull_request_review")
    elif event == "issue_comment":
        issue = payload.get("issue")
        if isinstance(issue, dict) and isinstance(issue.get("pull_request"), dict):
            pull(issue, by_me)
        else:
            found.issues = True
    elif event == "issues":
        found.issues = True
    elif event in ("check_run", "check_suite"):
        subject = payload.get(event)
        linked = subject.get("pull_requests") if isinstance(subject, dict) else None
        for pr in _dicts(linked):
            number = pr.get("number")
            if isinstance(number, int) and not isinstance(number, bool):
                found.prs.add(hub_prs.same_pr(f"https://github.com/{repo}/pull/{number}"))
    elif event == "status":
        # The commit's PR is not named: every tracked PR of the repo is read (304s mostly).
        found.prs.add(f"{repo.lower()}/*")
    elif event == "workflow_run":
        found.builds.add(repo)
        run = payload.get("workflow_run")
        for pr in _dicts(run.get("pull_requests") if isinstance(run, dict) else None):
            number = pr.get("number")
            if isinstance(number, int) and not isinstance(number, bool):
                found.prs.add(hub_prs.same_pr(f"https://github.com/{repo}/pull/{number}"))
    else:
        return None
    return found


class GitHubSync:
    def __init__(
        self,
        github: HubGitHub,
        host: ConditionalHost,
        file: Path,
        every: float = POLL_SECONDS,
        clock: Callable[[], datetime] = utcnow,
        sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
        resync: float = RESYNC_SECONDS,
        kick_delay: float = KICK_DELAY,
    ) -> None:
        self.github = github
        self.host = host
        self.every = every
        self.resync = resync
        self._kick_delay = kick_delay
        self._file = file
        self._clock = clock
        self._sleep = sleep
        # pr-watch's ``github`` section, as the server last fetched it.
        self.section: dict[str, Any] | None = None
        self._skipped: dict[str, int] = {}
        # The repos whose webhook delivered lately (lower-case, with the last delivery's
        # stamp): their PRs and runs are read on a delivery, else at the resync.
        self._webhook_repos: dict[str, str] = {}
        # When each tracked PR, and each repo's runs, were last read in this process: a
        # restart reads everything once.
        self._looked: dict[str, datetime] = {}
        self._looked_runs: dict[str, datetime] = {}
        # Deliveries waiting for a run, and what they name once read.
        self._kicks: list[tuple[str, dict[str, Any]]] = []
        self._pending: Targets | None = None
        # When each list (``SEARCHES``) was last found, and those a webhook asked for that
        # wait for a run's one search.
        self._searched: dict[str, datetime] = {}
        self._wanted: list[str] = []
        self._drain: asyncio.Task[None] | None = None
        # Actions and refreshes share the conditional reads and the rate limit's wait.
        github.host = host
        github.runner = self.run
        github.on_approved = self.drop_review
        # The followed repositories (followed_repos) and the dev activity's switch, once
        # main wires them: a repository not followed is not asked about.
        self.followed: Any = None
        self.is_off: Callable[[], bool] = lambda: False

    @property
    def cache(self) -> HubCache:
        return self.github.cache

    @property
    def writer(self) -> NotesRepo:
        return self.github.writer

    # --- State -----------------------------------------------------------------------------

    def load(self) -> None:
        try:
            saved = json.loads(self._file.read_text())
            if not isinstance(saved, dict) or saved.get("version") != STATE_VERSION:
                raise ValueError("not a saved sync")
        except FileNotFoundError:
            return
        except (OSError, ValueError) as exc:
            log.warning("the hub's %s is unreadable (%s): starting empty", self._file.name, exc)
            return
        self.section = hub_prs.section_of(saved.get("section"))
        webhooks = saved.get("webhooks")
        if isinstance(webhooks, dict):
            self._webhook_repos = {
                repo: at
                for repo, at in webhooks.items()
                if isinstance(repo, str) and isinstance(at, str)
            }
        searched = saved.get("searched")
        if isinstance(searched, dict):
            self._searched = {
                kind: at
                for kind in SEARCHES
                if (at := hub_prs.moment(searched.get(kind))) is not None
            }

    async def _save(self) -> None:
        payload = {
            "version": STATE_VERSION,
            "section": self.section,
            "webhooks": self._webhook_repos,
            "searched": {kind: second_stamp(at) for kind, at in self._searched.items()},
        }
        try:
            await asyncio.to_thread(write_atomically, self._file, payload)
        except OSError as exc:
            log.warning("could not save the hub's %s: %s", self._file.name, exc)

    def drop_review(self, url: str) -> None:
        """A review request approved from the app leaves the list before the next poll."""
        if self.section is not None:
            rows = [r for r in self.section.get("reviews", []) if r.get("url") != url]
            self.section = {**self.section, "reviews": rows}

    # --- The poll --------------------------------------------------------------------------

    def pause(self) -> float:
        """Seconds to the next poll: longer while a rate limit holds."""
        wait = self.every
        if (until := self.host.blocked()) is not None:
            wait = max(wait, (until - self._clock()).total_seconds() + 1)
        return wait

    async def run_forever(self) -> None:
        """The poll, from the notes repository's first read on; it shares the single flight of
        ``HubGitHub.refresh`` with a pull to refresh (one running is joined)."""
        while not self.cache.ready:
            await self._sleep(READY_WAIT)
        while True:
            try:
                await self.github.refresh("poll")
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("the hub's GitHub poll failed")
            await self._sleep(self.pause())

    # --- Webhooks ----------------------------------------------------------------------------

    def kick(self, event: str, payload: dict[str, Any]) -> bool:
        """A delivery about GitHub (``WEBHOOK_EVENTS``): read a few seconds later, with the
        ones that follow it, by one run that asks only what they name. False when the event
        is not one the sync reads."""
        if event not in WEBHOOK_EVENTS:
            return False
        if len(self._kicks) >= KICKS_KEPT:
            self._pending = (self._pending or Targets()).merge(Targets(everything=True))
        else:
            self._kicks.append((event, payload))
        if self._drain is None or self._drain.done():
            self._drain = asyncio.create_task(self._drain_kicks())
        return True

    def trusts(self, repo: str, now: datetime) -> bool:
        """Whether ``repo``'s webhook delivered within ``WEBHOOK_TRUST``: its PRs and runs
        are then read on a delivery, else at the resync."""
        at = hub_prs.moment(self._webhook_repos.get(repo.lower(), ""))
        return at is not None and now - at <= WEBHOOK_TRUST

    async def _drain_kicks(self) -> None:
        while self._kicks or self._pending is not None:
            await self._sleep(self._kick_delay)
            me = await self.host.me()
            kicks, self._kicks = self._kicks, []
            at = stamp(self._clock())
            for event, payload in kicks:
                found = targets_of(event, payload, me)
                if found is None:
                    continue
                self._pending = found if self._pending is None else self._pending.merge(found)
                for repo in found.repos:
                    self._webhook_repos[repo] = at
            if self._pending is None:
                return
            try:
                await self.github.refresh("webhook")
            except Exception:
                # The targets stay pending: the next poll reads them.
                log.exception("the hub's GitHub webhook run failed")
                return
            if self._kicks:
                continue
            if self._pending is not None:
                # A run started before the targets were set left them: one more run.
                try:
                    await self.github.refresh("webhook")
                except Exception:
                    log.exception("the hub's GitHub webhook run failed")
                return

    async def aclose(self) -> None:
        task = self._drain
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    def _due(self, cached: CachedFile, now: datetime, why: str, targets: Targets | None) -> bool:
        """Whether a record is read this run: named by a delivery; a pull to refresh; a repo
        without a webhook speaking; else at the resync."""
        url = cached.data["url"]
        if targets is not None and (targets.everything or hub_prs.same_pr(url) in targets.prs):
            return True
        repo = _repo_of(url)
        if targets is not None and f"{repo}/*" in targets.prs:
            return True
        if why == "webhook":
            return False
        if why == "manual" or not self.trusts(repo, now):
            return True
        last = self._looked.get(url)
        return last is None or (now - last).total_seconds() >= self.resync

    def _quiet_repos(self, now: datetime) -> set[str]:
        """The repos whose runs the poll leaves alone: their webhook speaks and their runs
        were read less than the resync ago."""
        return {
            repo
            for repo in self._webhook_repos
            if self.trusts(repo, now)
            and (last := self._looked_runs.get(repo)) is not None
            and (now - last).total_seconds() < self.resync
        }

    async def run(self, why: str) -> list[str]:
        """One run: what GitHub shows now, written where it changed. The paths written. A
        ``poll`` reads what is due, a ``manual`` refresh everything, a ``webhook`` run what
        the deliveries named; targets a run could not read stay for the next."""
        if self.is_off() or self._paused():
            return []
        targets, self._pending = self._pending, None
        if why == "webhook" and targets is None:
            return []
        try:
            return await self._run(why, targets)
        except BaseException:
            if targets is not None:
                self._pending = targets if self._pending is None else targets.merge(self._pending)
            raise

    def _paused(self) -> bool:
        """The GitHub account paused, or removed by the user: GitHub is asked nothing."""
        if self.followed is None:
            return False
        account = self.followed.account_for("github")
        if account is None:
            return "github-github.com" in self.followed.removed
        return bool(account.get("paused"))

    def _follows(self, url: str, kind: str) -> bool:
        return self.followed is None or self.followed.allows(url, kind)

    def _followed_for(self, kind: str) -> set[str]:
        """The github.com repositories listed as followed for ``kind``."""
        account = self.followed.account_for("github") if self.followed is not None else None
        if account is None:
            return set()
        return {
            path
            for path, kinds in self.followed.followed(account["id"]).items()
            if kind in kinds and _REPO.fullmatch(path)
        }

    def _searches(self, why: str, targets: Targets | None, config: dict[str, Any]) -> set[str]:
        """The lists this run searches GitHub for: one at most, since the search API's limit
        trips on a few in a row. A webhook's run, the list it named (the other one waits for
        the next run); else every list never fetched yet (the first run), or the one a
        webhook left waiting, or the one fetched longest ago."""
        on = [kind for kind in SEARCHES if _searched_on(kind, config)]
        if why == "webhook" and targets is not None and not targets.everything:
            asked = (("reviews", targets.reviews), ("issues", targets.issues))
            named = [kind for kind, wanted in asked if wanted and kind in on]
            self._wanted += [k for k in named[1:] if k not in self._wanted]
            return set(named[:1])
        never = {kind for kind in on if kind not in self._searched}
        if never:
            return never
        wanted = [kind for kind in self._wanted if kind in on]
        if wanted:
            return {wanted[0]}
        return {min(on, key=lambda kind: self._searched[kind])} if on else set()

    def _searched_now(self, kinds: set[str], parts: dict[str, Found], now: datetime) -> None:
        """When each list was last found, for the next runs' choice."""
        for kind in kinds:
            found = parts[kind]
            if found.rows is not None and not found.limited:
                self._searched[kind] = now
                self._wanted = [k for k in self._wanted if k != kind]
            elif kind not in self._wanted:
                self._wanted.append(kind)

    async def _run(self, why: str, targets: Targets | None) -> list[str]:
        github = self.github
        if not self.cache.ready:
            await github.settle(
                False, ["The notes repository was not read yet: no PR was asked."], why
            )
            return []
        if (until := self.host.blocked()) is not None:
            await github.settle(False, [str(RateLimited(until))], why)
            return []
        now = self._clock()
        asked_before, unchanged_before = self.host.asked, self.host.unchanged
        config = _config(self.cache)
        me = await self.host.me()
        before = hub_prs.section_of(self.section) or _empty_section()
        named = why == "webhook" and targets is not None and not targets.everything
        quiet = self._quiet_repos(now) if why == "poll" else set()
        searched = self._searches(why, targets, config) if me else set()

        async def none() -> Found:
            return Found()

        if me and named:
            parts = await asyncio.gather(
                self._new_prs(me, config, now, candidates=targets.candidates),
                self._reviews(config) if "reviews" in searched else none(),
                self._issues(me, config, now) if "issues" in searched else none(),
                self._builds(me, config, now, before["builds"], only=targets.builds)
                if targets.builds
                else none(),
            )
        elif me:
            # A list turned off answers without a search: it is asked every run.
            lists = searched | {kind for kind in SEARCHES if not _searched_on(kind, config)}
            parts = await asyncio.gather(
                self._new_prs(me, config, now) if "prs" in lists else none(),
                self._reviews(config) if "reviews" in lists else none(),
                self._issues(me, config, now) if "issues" in lists else none(),
                self._builds(me, config, now, before["builds"], quiet=quiet),
            )
        else:
            note = "GitHub did not say whose token this is: no new PR, review or run looked up."
            parts = [Found(errors=[note]), Found(), Found(), Found()]
        new, reviews, issues, builds = parts
        self._searched_now(searched, dict(zip(SEARCHES, parts, strict=False)), now)
        errors = [line for part in parts for line in part.errors]
        limited = any(part.limited for part in parts)

        records = watched(self.cache)
        looked = [
            c
            for c in records
            if self._due(c, now, why, targets) and self._follows(c.data["url"], "prs")
        ]
        ignore, bots = await github.ignored()
        since = {cached.path: github.asked(cached.path) for cached in looked}
        gate = asyncio.Semaphore(FETCH_CONCURRENCY)

        async def look(cached: CachedFile) -> Pull:
            ref = pull_ref(cached.data["url"])
            if ref is None:
                raise HostRefused(400, "not a GitHub PR URL the hub reads")
            async with gate:
                return await self.host.pull(ref)

        looks = await asyncio.gather(*(look(c) for c in looked), return_exceptions=True)
        at = second_stamp(now)
        shared: dict[str, dict[str, Any]] = {}
        to_write: list[tuple[CachedFile, dict[str, Any]]] = []
        answered = any(part.rows is not None for part in parts)
        missed: set[str] = set()
        # The PRs read this run, by ``same_pr``: their review request as they say it.
        pulls: dict[str, Pull] = {}
        own_end: set[str] = set()
        for cached, found in zip(looked, looks, strict=True):
            url = cached.data["url"]
            name = _name(url)
            if isinstance(found, RateLimited):
                limited = True
                missed.add(hub_prs.same_pr(url))
            elif isinstance(found, HostDown | HostRefused):
                errors.append(f"{name}: {found}")
                if isinstance(found, HostDown):
                    missed.add(hub_prs.same_pr(url))
            elif isinstance(found, Exception):
                log.error("the hub's GitHub poll could not read %s", name, exc_info=found)
                errors.append(f"{name}: GitHub answered oddly ({type(found).__name__}).")
            elif isinstance(found, BaseException):
                raise found
            else:
                seen = found.seen
                answered = True
                self._looked[url] = now
                pulls[hub_prs.same_pr(url)] = found
                shared[url] = {"at": at, "me": me, "seen": seen}
                entry = _scrubbed(cached.data)
                check = advance(entry, seen, stamp(now), ignore, bots, me=me)
                if check.changed:
                    to_write.append((cached, seen))
                    if check.final and await self._ended_by(found, entry, me):
                        own_end.add(cached.path)
                else:
                    self._skipped.pop(cached.path, None)
        reviews = await self._asked(
            reviews, before["reviews"], pulls, records, me, read_others=why != "webhook"
        )
        errors += reviews.errors
        limited = limited or reviews.limited
        for cached in records:
            url = cached.data["url"]
            if url not in shared and url in before["prs"]:
                shared[url] = before["prs"][url]
        if missed:
            # GitHub did not answer for these: the next run reads them, due or not.
            again = Targets(prs=missed)
            self._pending = again if self._pending is None else self._pending.merge(again)
        for _, entry in new.rows or []:
            shared[entry["url"]] = {"at": at, "me": me, "seen": entry["seen"]}
        written = await self._write(
            to_write, new.rows or [], since, ignore, bots, errors, me, own_end
        )
        errors += [
            f"{c.path}: not a record pr-watch reads, skipped." for c in unreadable(self.cache)
        ]

        if answered or named:
            self.section = _scrubbed(
                self._section(before, at, shared, reviews, issues, builds, bool(records))
            )
            await self._save()
        notices = [
            str(RateLimited(until, resource))
            for resource in (CORE, SEARCH)
            if (until := self.host.blocked(resource)) is not None
        ]
        if limited and not notices:
            notices = [str(RateLimited(now))]
        errors = list(dict.fromkeys([*notices, *errors]))
        await github.settle(answered or (not records and not errors), errors, why)
        asked, unchanged = self.host.asked - asked_before, self.host.unchanged - unchanged_before
        log.info(
            "the hub's GitHub %s: %d of %d PRs read, %d requests, %d answered 304 (free); "
            "windows: %s",
            why,
            len(looked),
            len(records),
            asked,
            unchanged,
            self.host.limits.summary(),
        )
        if written:
            log.info("the hub's GitHub %s wrote %d records in one commit", why, len(written))
        return written

    def _section(
        self,
        before: dict[str, Any],
        at: str,
        shared: dict[str, dict[str, Any]],
        reviews: Found,
        issues: Found,
        builds: Found,
        records: bool,
    ) -> dict[str, Any]:
        kinds = dict(before["kinds"])
        if shared or not records:
            kinds["prs"] = at
        section = {**before, "at": at, "by": MACHINE, "kinds": kinds, "prs": shared}
        if reviews.rows is not None:
            section["reviews"] = reviews.rows
        if issues.rows is not None:
            section["issues"] = issues.rows
        if reviews.rows is not None or issues.rows is not None:
            kinds["lists"] = at
        if builds.rows is not None:
            section["builds"] = builds.rows
            if not builds.errors:
                kinds["runs"] = kinds["running"] = at
        return section

    async def _ended_by(self, found: Pull, entry: dict[str, Any], me: str) -> bool:
        """Whether the user merged or closed the PR themselves: no news then."""
        ref = pull_ref(entry["url"])
        status = found.seen.get("status")
        if not me or ref is None or entry["seen"].get("status") in FINAL:
            return False
        if status == "merged":
            return found.merged_by.lower() == me.lower()
        try:
            return status == "closed" and (await self.host.closer(ref)).lower() == me.lower()
        except (HostDown, HostRefused):
            return False

    async def _asked(
        self,
        found: Found,
        last: list[dict[str, Any]],
        pulls: dict[str, Pull],
        records: list[CachedFile],
        me: str,
        read_others: bool,
    ) -> Found:
        """The review requests as the PRs themselves say them, whether the search ran this
        time or not: a row goes once its PR no longer asks the user (they reviewed it, the
        request was taken back, it closed or turned draft), a tracked PR read now that asks
        them gets its row. ``read_others``: the rows nothing tracks have their PR read too
        (alone, mostly a free ``304``). Its errors are its own reads'."""
        rows = found.rows if found.rows is not None else [r for r in last if hub_prs.is_review(r)]
        if not me:
            return Found(rows=found.rows)
        errors: list[str] = []
        limited = False
        tracked = {hub_prs.same_pr(cached.data["url"]) for cached in records}
        for row in rows if read_others else []:
            key = hub_prs.same_pr(row["url"])
            ref = pull_ref(hub_prs.normalize(row["url"]))
            if key in pulls or key in tracked or ref is None:
                continue
            try:
                pulls[key] = await self._pull_alone(ref)
            except RateLimited:
                limited = True
                break
            except (HostDown, HostRefused) as exc:
                errors.append(f"review requests: {ref.label}: {exc}")
        kept = [r for r in rows if _asks(pulls.get(hub_prs.same_pr(r["url"])), me) is not False]
        listed = {hub_prs.same_pr(row["url"]) for row in kept}
        for cached in records:
            url = cached.data["url"]
            pull = pulls.get(hub_prs.same_pr(url))
            if hub_prs.same_pr(url) not in listed and _asks(pull, me) and pull is not None:
                kept.append(_review_row(url, pull))
        return Found(rows=kept, errors=errors, limited=limited)

    async def _pull_alone(self, ref: Any) -> Pull:
        """A PR's own answer, without its comments, reviews and checks."""
        pr = await self.host.read(ref.path)
        if not isinstance(pr, dict):
            raise HostDown("GitHub answered oddly.")
        seen = {
            "title": str(pr.get("title") or ""),
            "status": "merged" if pr.get("merged_at") else str(pr.get("state") or ""),
            "updated": host_stamp(pr.get("updated_at")),
        }
        return pull_of(pr, seen, "")

    # --- Writing the records ---------------------------------------------------------------

    async def _write(
        self,
        to_write: list[tuple[CachedFile, dict[str, Any]]],
        new: list[tuple[str, dict[str, Any]]],
        since: dict[str, Asked],
        ignore: set[str],
        bots: set[str],
        errors: list[str],
        me: str = "",
        own_end: set[str] | frozenset[str] = frozenset(),
    ) -> list[str]:
        """The records that changed and the new ones, in one commit: each in place of the
        version just read (a new one only where there is none), so a computer's commit landed
        meanwhile makes it read again once, else wait for the next poll. ``own_end``: the
        records of PRs the user merged or closed themselves."""
        if not to_write and not new:
            return []
        written: list[str] = []
        lines: list[str] = []
        stale: list[str] = []
        async with self.github.write_lock:
            for attempt in (1, 2):
                lines, stale = [], []
                changes, over = await self._batch(
                    to_write, new, since, ignore, bots, lines, stale, me, own_end
                )
                if not changes:
                    break
                count = sum(1 for p in over if not p.startswith(f"{DONE}/"))
                why = f"refresh {count} GitHub PR{'s' if count > 1 else ''} in {WATCH}"
                try:
                    await self.writer.commit(changes, why, over=over, check_secrets=False)
                except WriteConflict:
                    if attempt == 1:
                        continue
                    lines.append(
                        "The notes repository kept moving: the PRs wait for the next poll."
                    )
                except ToolError as exc:
                    lines.append(f"The PR records could not be written: {exc}")
                else:
                    written = sorted(path for path, text in changes.items() if text is not None)
                    for path in changes:
                        self._skipped.pop(path, None)
                break
        for path in stale:
            skipped = self._skipped[path] = self._skipped.get(path, 0) + 1
            if skipped >= SKIPS_SHOWN:
                lines.append(
                    f"{_name(self._url(path))}: not updated for {skipped} refreshes in a row, "
                    "its record showing a later look than GitHub's."
                )
        errors += lines
        return written

    def _url(self, path: str) -> str:
        cached = self.cache.file(path)
        url = cached.data.get("url") if cached and isinstance(cached.data, dict) else None
        return url if isinstance(url, str) else path

    async def _batch(
        self,
        to_write: list[tuple[CachedFile, dict[str, Any]]],
        new: list[tuple[str, dict[str, Any]]],
        since: dict[str, Asked],
        ignore: set[str],
        bots: set[str],
        lines: list[str],
        stale: list[str],
        me: str = "",
        own_end: set[str] | frozenset[str] = frozenset(),
    ) -> tuple[dict[str, str | None], dict[str, FileVersion | None]]:
        """``hub_github.HubGitHub.record``'s rules, for a commit of them all: ``stale`` gets
        the records written or looked at since GitHub was asked, left for the next poll."""
        changes: dict[str, str | None] = {}
        over: dict[str, FileVersion | None] = {}
        at = stamp(self._clock())
        for cached, seen in to_write:
            path, name = cached.path, _name(cached.data["url"])
            try:
                if self.github.writes(path) != since[path].writes:
                    raise StaleSnapshot(path)
                found = await self.writer.version(path)
                if found is None:
                    continue
                entry = _entry(path, found)
                if _saw_later(entry.get("seen"), seen) or _looked_since(entry, found, since[path]):
                    raise StaleSnapshot(path, found.sha)
            except StaleSnapshot:
                log.info("the hub's GitHub poll: %s changed meanwhile, next time", name)
                stale.append(path)
                continue
            except ToolError as exc:
                lines.append(f"{name}: {exc}")
                continue
            step = advance(entry, seen, at, ignore, bots, me=me)
            if not step.changed:
                continue
            ended = {**step.entry, ENDED_BY_USER: True} if path in own_end else step.entry
            text = _dump(_scrubbed(ended))
            over[path] = found
            if step.final:
                done = f"{DONE}/{path.rpartition('/')[2]}"
                try:
                    # An ended record already there is replaced only as it was just read.
                    over[done] = await self.writer.version(done)
                except ToolError as exc:
                    del over[path]
                    lines.append(f"{name}: {exc}")
                    continue
                changes[done] = text
                changes[path] = None
            else:
                changes[path] = text
        for path, entry in new:
            if self.cache.file(path) is None and path not in changes:
                changes[path] = _dump(_scrubbed(entry))
                over[path] = None
        return changes, over

    # --- New PRs ---------------------------------------------------------------------------

    def _known(self) -> set[str]:
        """The PRs not to track again on their own: those tracked, ended or dismissed."""
        known = set()
        for folder in (WATCH, DONE):
            for cached in self.cache.folder(folder):
                url = cached.data.get("url") if isinstance(cached.data, dict) else None
                if isinstance(url, str):
                    known.add(hub_prs.same_pr(url))
        dismissed = self.cache.file(f"{WATCH}/dismissed.txt")
        for line in (dismissed.text if dismissed else "").splitlines():
            if line.strip():
                known.add(hub_prs.same_pr(line))
        return known

    async def _search(self, query: str) -> list[dict[str, Any]]:
        found = await self.host.read(
            f"search/issues?q={quote(query)}&sort=updated&order=desc&per_page={PAGE}"
        )
        items = found.get("items") if isinstance(found, dict) else None
        if not isinstance(items, list):
            raise HostDown("GitHub answered oddly.")
        return _dicts(items)

    async def _new_prs(
        self,
        me: str,
        config: dict[str, Any],
        now: datetime,
        candidates: dict[str, dict[str, Any]] | None = None,
    ) -> Found:
        """The open PRs involving the user that nothing tracks yet, as records to add: those
        the search finds, or ``candidates`` (a webhook's PRs, read without a search, kept only
        when the payload or the reviews show the user in them)."""
        kinds = _auto_kinds(config)
        if not kinds or config.get("openPrs", True) is False:
            return Found(rows=[])
        if candidates is not None:
            items = list(candidates.values())
        else:
            try:
                items = await self._search(f"is:pr is:open involves:{me} archived:false")
            except (HostDown, HostRefused) as exc:
                return Found(errors=[f"your PRs: {exc}"], limited=isinstance(exc, RateLimited))
        known, rows, errors = self._known(), [], []
        mine = me.lower()
        for item in items:
            url = hub_prs.normalize(str(item.get("html_url") or ""))
            ref = pull_ref(url)
            if ref is None or hub_prs.same_pr(url) in known or not self._follows(url, "prs"):
                continue
            if candidates is not None and not (
                item.get("involved")
                or _login(item.get("user")).lower() == mine
                or mine in _logins(item.get("assignees"))
            ):
                continue
            known.add(hub_prs.same_pr(url))
            try:
                why = await self._why(item, ref, me)
                if why not in kinds:
                    continue
                seen = await self.host.snapshot(ref)
            except RateLimited as exc:
                return Found(rows=rows, errors=[*errors, f"your PRs: {exc}"], limited=True)
            except (HostDown, HostRefused) as exc:
                errors.append(f"{ref.label}: {exc}")
                continue
            if seen["status"] in FINAL:
                continue
            entry = {
                "url": url,
                "note": AUTO[why],
                "added": stamp(now),
                "checked": stamp(now),
                "seen": seen,
                "auto": why,
                **({"reviewed": True} if why == "approved" else {}),
            }
            rows.append((f"{WATCH}/{record_name(url)}", entry))
        return Found(rows=rows, errors=errors)

    async def _why(self, item: dict[str, Any], ref: Any, me: str) -> str:
        """Why the PR is the user's, as pr-watch's searches tell it."""
        mine = me.lower()
        if _login(item.get("user")).lower() == mine:
            return "opened"
        if any(_login(a).lower() == mine for a in _dicts(item.get("assignees"))):
            return "assigned"
        reviews = _dicts(await self.host.read(f"{ref.path}/reviews?per_page={PAGE}"))
        states = [
            review.get("state")
            for review in reviews
            if _login(review.get("user")).lower() == mine
            and review.get("state") in {"APPROVED", "CHANGES_REQUESTED", "DISMISSED"}
        ]
        return "approved" if states and states[-1] == "APPROVED" else "involved"

    # --- Review requests -------------------------------------------------------------------

    async def _reviews(self, config: dict[str, Any]) -> Found:
        """The open, non-draft PRs whose review is requested from the user (pr-watch's)."""
        if config.get("reviews", True) is False:
            return Found(rows=[])
        try:
            items = await self._search(
                "is:pr is:open draft:false review-requested:@me archived:false"
            )
        except (HostDown, HostRefused) as exc:
            return Found(errors=[f"review requests: {exc}"], limited=isinstance(exc, RateLimited))
        rows = []
        for item in items:
            url = str(item.get("html_url") or "")
            match = hub_prs.GITHUB_URL.match(url)
            if match is None or not self._follows(url, "prs"):
                continue
            rows.append(
                {
                    "url": url,
                    "repo": match["repo"],
                    "number": match["id"],
                    "title": str(item.get("title") or ""),
                    "author": _login(item.get("user")),
                    "updated": host_stamp(item.get("updated_at")),
                }
            )
        return Found(rows=rows)

    # --- Issues ----------------------------------------------------------------------------

    async def _issues(self, me: str, config: dict[str, Any], now: datetime) -> Found:
        """The issues the user follows, as pr-watch's ``github_followed_issues`` finds them:
        those they subscribed to (open, or closed in the last 7 days) and those involving
        them, active lately; an issue seen before carries the comments posted since."""
        if config.get("issues", True) is False:
            return Found(rows=[])
        days = config.get("issueDays", ISSUE_DAYS)
        active = days if isinstance(days, int | float) and not isinstance(days, bool) else 30
        # Whole days: the same URLs all day long, so their ETags hold.
        closed_since = f"{now - timedelta(days=KEEP_DAYS):%Y-%m-%d}"
        active_since = f"{now - timedelta(days=max(0, min(active, 3650))):%Y-%m-%d}"
        items: dict[str, dict[str, Any]] = {}
        try:
            for state in ("state=open", f"state=closed&since={closed_since}T00:00:00Z"):
                found = await self.host.read(
                    f"issues?filter=subscribed&{state}&sort=updated&per_page={PAGE}"
                )
                items.update(
                    {str(i.get("html_url")): i for i in _dicts(found) if "pull_request" not in i}
                )
            # One search for both: the open ones active lately and those closed this week
            # were all updated since the earlier of the two days.
            found = await self._search(
                f"is:issue involves:{me} archived:false updated:>={min(active_since, closed_since)}"
            )
            for item in found:
                updated = str(item.get("updated_at") or "")[:10]
                if "pull_request" in item or (
                    item.get("state") == "open" and updated < active_since
                ):
                    continue
                items[str(item.get("html_url"))] = item
        except (HostDown, HostRefused) as exc:
            return Found(errors=[f"issues: {exc}"], limited=isinstance(exc, RateLimited))
        issues = self.cache.file(f"{WATCH}/issues.json")
        stored = issues.data if issues is not None and isinstance(issues.data, dict) else {}
        seen = stored.get("seen") if isinstance(stored.get("seen"), dict) else {}
        listed = stored.get("dismissed")
        gone = {u for u in listed if isinstance(u, str)} if isinstance(listed, list) else set()
        oldest = now - timedelta(days=KEEP_DAYS)
        rows = []
        for item in items.values():
            row = _issue_row(item)
            if row is None or row["url"] in gone or not self._follows(row["url"], "issues"):
                continue
            closed = hub_prs.moment(row["closed"])
            if row["state"] != "open" and closed is not None and closed < oldest:
                continue
            rows.append(row)
        errors: list[str] = []
        limited = False
        for row in rows:
            before = seen.get(row["url"])
            try:
                await self._new_comments(row, before, me)
            except RateLimited as exc:
                errors.append(f"issues: {exc}")
                limited = True
                break
            except (HostDown, HostRefused) as exc:
                errors.append(f"{row['repo']} #{row['number']}: {exc}")
        rows.sort(key=lambda row: row["at"], reverse=True)
        return Found(rows=rows, errors=errors, limited=limited)

    async def _new_comments(self, row: dict[str, Any], before: Any, me: str) -> None:
        if not isinstance(before, dict):
            return
        was_at = before.get("at") if isinstance(before.get("at"), str) else ""
        was_count = before.get("comments") if isinstance(before.get("comments"), int) else 0
        if not was_at or row["comments"] <= was_count or row["at"] <= was_at:
            return
        found = await self.host.read(
            f"repos/{row['owner']}/{row['repo']}/issues/{row['number']}/comments"
            f"?since={quote(was_at)}&per_page={PAGE}"
        )
        row["newComments"] = [
            {
                "author": hub_prs.plain(_login(comment.get("user")) or "ghost", 40),
                "at": str(comment.get("created_at") or ""),
                "text": hub_prs.plain(comment.get("body") or "", hub_prs.EXCERPT),
            }
            for comment in _dicts(found)
            if str(comment.get("created_at") or "") > was_at
            and _login(comment.get("user")).lower() != me.lower()
        ]

    # --- Pipeline runs ---------------------------------------------------------------------

    async def _builds(
        self,
        me: str,
        config: dict[str, Any],
        now: datetime,
        last: list[dict[str, Any]],
        only: set[str] | None = None,
        quiet: set[str] | None = None,
    ) -> Found:
        """The user's runs as pr-watch's ``fetch_builds`` finds them: dispatched by hand, or
        started by their pushes outside a PR, in the repos of the tracked and ended PRs, those
        they pushed to lately and ``githubRepos``; ``only`` those repos (a webhook's), without
        the events, and never the ``quiet`` ones (their webhook speaks). A repo not asked
        keeps its runs last found while they are recent, marked stale when it did not answer.
        A renamed repo answers under its old name too (GitHub redirects it), with the same
        runs: they are the new name's, each listed once."""
        limit = hub_prs.Watch(config=config).runs_per_repo()
        if limit == 0:
            return Found(rows=[])
        errors: list[str] = []
        if only is not None:
            repos = {r for r in only if _REPO.fullmatch(r)}
        else:
            repos = {r for r in _names(config.get("githubRepos")) if _REPO.fullmatch(r)}
            for folder in (WATCH, DONE):
                for cached in self.cache.folder(folder):
                    url = cached.data.get("url") if isinstance(cached.data, dict) else None
                    if isinstance(url, str) and (match := hub_prs.GITHUB_URL.match(url)):
                        repos.add(f"{match['owner']}/{match['repo']}")
            try:
                events = await self.host.read(f"users/{quote(me)}/events?per_page={PAGE}")
                for event in _dicts(events):
                    repo = event.get("repo")
                    name = repo.get("name") if isinstance(repo, dict) else None
                    name = name if isinstance(name, str) else ""
                    pushed = hub_prs.moment(event.get("created_at"))
                    recent = pushed is not None and now - pushed <= timedelta(hours=BUILD_HOURS)
                    if event.get("type") == "PushEvent" and recent and _REPO.fullmatch(name):
                        repos.add(name)
            except RateLimited as exc:
                return Found(errors=[f"pipeline runs: {exc}"], limited=True)
            except (HostDown, HostRefused) as exc:
                errors.append(f"pipeline runs: {exc}")
        if only is None:
            repos |= self._followed_for("ci")
        by_name = {r.lower(): r for r in sorted(repos)}
        repos = {r for r in by_name.values() if self._follows(f"https://github.com/{r}", "ci")}
        kept = {r for r in repos if r.lower() in (quiet or set())}
        repos -= kept
        gate = asyncio.Semaphore(FETCH_CONCURRENCY)

        async def runs(place: str) -> list[dict[str, Any]]:
            owner, repo = place.split("/", 1)
            async with gate:
                found = await self.host.read(
                    f"repos/{owner}/{repo}/actions/runs?actor={quote(me)}&per_page={2 * limit}"
                )
            listed = _dicts(found.get("workflow_runs") if isinstance(found, dict) else None)
            mine = [
                run
                for run in listed
                if run.get("event") == "workflow_dispatch"
                or (run.get("event") == "push" and not run.get("pull_requests"))
            ]
            return [row for run in mine[:limit] if (row := _run_row(run, repo)) is not None]

        places = sorted(repos)
        found = await asyncio.gather(*(runs(p) for p in places), return_exceptions=True)
        rows: list[dict[str, Any]] = []
        asked = {p.lower() for p in places}
        failed: set[str] = set()
        limited = False
        for place, result in zip(places, found, strict=True):
            if isinstance(result, RateLimited):
                limited = True
                failed.add(place.lower())
            elif isinstance(result, HostDown | HostRefused):
                errors.append(f"pipeline runs of {place}: {result}")
                failed.add(place.lower())
            elif isinstance(result, BaseException):
                raise result
            else:
                answered = {place.lower(), *(_run_place(row["url"]).lower() for row in result)}
                self._looked_runs.update(dict.fromkeys(answered, now))
                asked |= answered
                rows += result
        if limited:
            errors.append(f"pipeline runs: {RateLimited(self.host.blocked() or now)}")
        for row in last:
            place = _run_place(str(row.get("url") or "")).lower()
            when = row.get("ended") or row.get("queued") or ""
            if not hub_prs.recent_enough(str(when), now):
                continue
            if place in failed:
                rows.append({**row, "stale": True})
            elif place not in asked:
                rows.append(row)
        rows = [row for row in rows if hub_prs.is_build(row)]
        rows = hub_prs.order_builds(hub_prs.unique_builds(rows), now)
        return Found(rows=rows, errors=errors, limited=limited)


def _name(url: str) -> str:
    ref = pull_ref(url)
    return ref.label if ref else url


def _searched_on(kind: str, config: dict[str, Any]) -> bool:
    """Whether ``config.json`` lets this list search GitHub (off, it is simply empty)."""
    if kind == "prs":
        return bool(_auto_kinds(config)) and config.get("openPrs", True) is not False
    return config.get(kind, True) is not False


def _asks(pull: Pull | None, me: str) -> bool | None:
    """Whether the PR asks the user's review: None when it was not read, or only a team is
    asked (the user may be in it)."""
    if pull is None:
        return None
    if pull.seen.get("status") != "open" or pull.draft:
        return False
    if me.lower() in pull.requested:
        return True
    return None if pull.teams else False


def _review_row(url: str, pull: Pull) -> dict[str, Any]:
    """A review request as the search lists it, from the PR itself."""
    match = hub_prs.GITHUB_URL.match(url)
    return {
        "url": url,
        "repo": match["repo"] if match else "",
        "number": match["id"] if match else "",
        "title": str(pull.seen.get("title") or ""),
        "author": pull.author,
        "updated": str(pull.seen.get("updated") or ""),
    }


def _names(value: Any) -> set[str]:
    return {v for v in value if isinstance(v, str)} if isinstance(value, list) else set()


def _entry(path: str, found: FileVersion) -> dict[str, Any]:
    try:
        entry = _scrubbed(json.loads(found.text))
    except ValueError as exc:
        raise ToolError(f"{path} is not valid JSON") from exc
    if not is_entry(entry):
        raise ToolError(f"{path} is not a record pr-watch reads")
    return entry


def _issue_row(item: dict[str, Any]) -> dict[str, Any] | None:
    """An issue as pr-watch's share lists it; anyone writes a title or a label: plain text."""
    url = str(item.get("html_url") or "")
    match = hub_prs.GITHUB_ISSUE_URL.match(url)
    if match is None:
        return None
    comments = item.get("comments")
    labels = [label.get("name") for label in _dicts(item.get("labels"))]
    return {
        "url": url,
        "repo": match["repo"],
        "owner": match["owner"],
        "number": match["id"],
        "title": hub_prs.plain(item.get("title") or "", 200),
        "author": hub_prs.plain(_login(item.get("user")) or "ghost", 40),
        "state": str(item.get("state") or "open"),
        "reason": str(item.get("state_reason") or "").replace("_", " "),
        "labels": sorted(hub_prs.plain(name or "", 50) for name in labels),
        "comments": comments if isinstance(comments, int) and not isinstance(comments, bool) else 0,
        "at": str(item.get("updated_at") or ""),
        "updated": host_stamp(item.get("updated_at")),
        "closed": host_stamp(item.get("closed_at")),
    }


def _run_row(run: dict[str, Any], repo: str) -> dict[str, Any] | None:
    """A workflow run as pr-watch's ``github_my_runs`` lists it; its own link names the repo
    as it is now, where ``repo`` may be a name it had before."""
    url = run.get("html_url")
    if not isinstance(url, str) or not url.startswith("https://github.com/"):
        return None
    status = RUN_STATES.get(str(run.get("status"))) or RUN_RESULTS.get(
        str(run.get("conclusion") or ""), "failed"
    )
    commit = (run.get("head_commit") or {}).get("message") or run.get("display_title") or ""
    return {
        "url": url,
        "repo": _run_place(url).partition("/")[2] or repo,
        "pipeline": str(run.get("name") or run.get("path") or "workflow"),
        "number": str(run.get("id") or ""),
        "branch": str(run.get("head_branch") or ""),
        "status": status,
        "requestedBy": _login(run.get("actor")),
        "trigger": "push" if run.get("event") == "push" else "manual",
        "commit": hub_prs.plain(str(commit).strip().split("\n")[0], 200),
        "queued": host_stamp(run.get("created_at")),
        "started": host_stamp(run.get("run_started_at")),
        "ended": host_stamp(run.get("updated_at")) if status not in hub_prs.BUILD_RUNNING else "",
    }


def _run_place(url: str) -> str:
    match = hub_prs.GITHUB_RUN_URL.match(url)
    return f"{match['owner']}/{match['repo']}" if match else ""


def open_github_sync(
    app: FastAPI,
    http: httpx.AsyncClient,
    token: str | None,
    github: HubGitHub | None,
    hub_dir: str,
    every: float,
    limits: GitHubLimits | None = None,
    resync: float = RESYNC_SECONDS,
) -> GitHubSync | None:
    """The server's own GitHub sync, on with the hub's GitHub and a poll interval; ``limits``
    is the token's rate limits as the other clients of the process see them, ``resync`` how
    often a PR whose repo's webhook speaks is read again anyway."""
    app.state.hub_github_sync = None
    if github is None or not token or every <= 0:
        return None
    host = ConditionalHost(http, token, limits=limits)
    sync = GitHubSync(github, host, Path(hub_dir) / STATE_FILE, every, resync=resync)
    sync.load()
    app.state.hub_github_sync = sync
    return sync
