"""GitHub from the server (docs/hub-api.md §4 and §7.3): the host actions (approve, merge,
rerun a check or a workflow run) behind ``HUB_GITHUB_ACTIONS``, and a GitHub-only live refresh
that updates the pr-watch records of the notes repository as the computer named ``MACHINE``.

The refresh does what ``pr_watch.py check --quiet`` does on a computer, for the GitHub PRs
only: each tracked record's ``seen`` is replaced by what GitHub shows now, and what changed is
added to its ``unread`` lines; a PR that reached a final state moves to ``done/``. A record is
written only when something changed, so a refresh with no news makes no commit. Azure DevOps
stays with the computers that reach it: the server holds no credential for it.

With ``HUB_GITHUB_POLL_SECONDS`` on, ``hub_github_sync`` runs in its place (``runner``), on a
timer and on a pull to refresh: the same rules, plus the PRs, review requests, issues and
runs it finds, in one commit per poll.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import unquote
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, FastAPI, Request, Response

from lineup_agent import hub_prs, redaction
from lineup_agent.hub import (
    ROUTE,
    AppDevice,
    HubError,
    invalid,
    not_found,
    read_json,
    respond,
)
from lineup_agent.hub_cache import CachedFile, HubCache, _moment, write_atomically
from lineup_agent.hub_space import space_of
from lineup_agent.hub_store import iso
from lineup_agent.redaction import bounded
from lineup_agent.tools.assistant_notes import (
    AUTHOR,
    REDACTED,
    FileVersion,
    NotesRepo,
    WriteConflict,
    holds_secret,
    redact_data,
)
from lineup_agent.tools.base import ToolError
from lineup_agent.tools.github import API_URL

log = logging.getLogger(__name__)

WATCH = "pr-watch"
DONE = f"{WATCH}/done"
STEPS = f"{WATCH}/steps"
# The files of pr-watch/ that are not PR records.
NOT_RECORDS = frozenset({"config.json", "reviews.json", "builds.json", "acks.json", "issues.json"})
# A record's maps keyed by logins and check names, not by setting names.
_DATA_KEYED = ("votes", "checks")
# The machine name the server's refresh is shown with, as a computer's sync name would be.
MACHINE = AUTHOR
FINAL = frozenset({"merged", "completed", "abandoned", "closed"})
EXCERPT = 400
DESCRIPTION = 1500
UNREAD_KEPT = 20
ENDED_BY_USER = hub_prs.ENDED_BY_USER
MAX_ERRORS = 5
# A record left as it was this many refreshes in a row is named in ``freshness``.
SKIPS_SHOWN = 3
STALE_AFTER = timedelta(hours=2)
# A pull to refresh right after a good refresh is answered from the records.
MANUAL_COOLDOWN = timedelta(seconds=10)
FETCH_CONCURRENCY = 8
STATE_VERSION = 1
STATE_FILE = "github.json"
METHODS = ("squash", "merge", "rebase")
API_VERSION = "2022-11-28"
# GitHub's largest page: each list of a PR is read in one.
PAGE = 100

_NAME = r"[A-Za-z0-9_.-]+"
GITHUB_PR = re.compile(rf"https://github\.com/(?P<owner>{_NAME})/(?P<repo>{_NAME})/pull/(?P<n>\d+)")
GITHUB_RUN = re.compile(
    rf"https://github\.com/(?P<owner>{_NAME})/(?P<repo>{_NAME})/actions/runs/(?P<run>\d+)"
)
ACTIONS_JOB = re.compile(
    rf"https://github\.com/(?P<owner>{_NAME})/(?P<repo>{_NAME})"
    r"/actions/runs/(?P<run>\d+)/job/(?P<job>\d+)"
)
# The places ``hub_prs.place_id`` names review requests by.
ADO_PLACE = re.compile(
    r"https://(?:dev\.azure\.com/(?P<org>[^/]+)|(?P<org2>[^./]+)\.visualstudio\.com)"
    r"/(?P<project>[^/]+)/_git/(?P<repo>[^/]+)/pullrequest/(?P<id>\d+)"
)
GITHUB_PLACE = re.compile(
    r"https://github\.com/(?P<owner>[^/]+)/(?P<repo>[^/]+)/(?:pull|issues)/(?P<id>\d+)"
)
_ID = re.compile(r"[A-Za-z0-9_.-]{1,200}")
_BUILD_ID = re.compile(r"b_[0-9a-f]{8}")
# Azure DevOps is read by the computers that reach it (their pr-watch), never by the server.
ADO_UNREACHABLE = "The server does not reach Azure DevOps: act from a computer that does."

# An Actions job's details (API §7.1, GET /dev/prs/{id}/checks/{name}).
JOB_KEPT = timedelta(minutes=10)
JOB_RUNNING_KEPT = timedelta(seconds=20)
JOBS_KEPT = 64
LOG_LINES = 150
LOG_BYTES = 16_384
LOG_LINE = 1000
# The tail of a log read and the part of it redacted whole before the excerpt is cut.
LOG_DOWNLOAD = 8 * 1024 * 1024
LOG_WINDOW = 65_536
# GitHub's own steps around the workflow's: they log no ``##[group]Run`` line.
_FRAME_STEPS = frozenset({"Set up job", "Complete job"})
# The lines GitHub opens its post steps and the job's end with, after the workflow's steps.
_AFTER_STEPS = frozenset({"Post job cleanup.", "Cleaning up orphan processes"})
NAME_LIMIT = 300
WORD_LIMIT = 40
# A review comment read for a session (``HubGitHub.review_comment``).
COMMENT_LIMIT = 4000
_COMMENT_LINK = re.compile(
    r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/pull/[0-9]+#discussion_r[0-9]+"
)
# A workflow run's steps (API §7.1, GET /dev/builds/{id}), in pr-watch's words.
RUN_KEPT = timedelta(seconds=10)
RUNS_KEPT = 32
RUN_STEPS = 300
RUN_ERRORS = 8
RUN_STEP_STATES = {
    "success": "succeeded",
    "failure": "failed",
    "cancelled": "canceled",
    "timed_out": "failed",
    "skipped": "skipped",
    "neutral": "succeeded",
    "action_required": "failed",
}
_JOB_FAILED = frozenset({"failure", "cancelled", "timed_out"})
_RUN_ISSUES = frozenset({"issues", "failed", "canceled"})
NO_DETAILS = "no step details kept: see the build log"
_LOG_STAMP = re.compile(r"^﻿?\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z ?")
_ANSI = re.compile(r"\x1b\[[0-9;:?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)?|\x1b[@-_]")
_LOG_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_LOG_MARKER = re.compile(r"##\[(?P<kind>[a-z]+)\](?P<rest>.*)")
STEP_STATES = {
    "success": "passed",
    "skipped": "skipped",
    "neutral": "skipped",
    "cancelled": "canceled",
}

# GitHub's check and status states, in pr-watch's words.
CHECK_STATES = {
    "success": "passed",
    "failure": "failed",
    "error": "failed",
    "timed_out": "failed",
    "cancelled": "failed",
    "action_required": "failed",
    "pending": "running",
    "in_progress": "running",
    "neutral": "skipped",
}
FAILED = frozenset({"failed", "broken", "expired"})
MAIN_BRANCHES = frozenset({"main", "master", "develop", "development", "trunk"})
# pr-watch's waiting texts (``waiting_for``) and the codes the API names them with (§7.1).
WAITING_CODES = {
    "a conflict fix": "conflict_fix",
    "CI to be queued again": "ci_requeue",
    "a CI fix": "ci_fix",
    "changes from us": "changes_from_us",
    "CI": "ci",
    "a review": "review",
    "a review, then CI queued again": "review_then_ci_requeue",
    "the merge": "merge",
}


# --- Ids and places ------------------------------------------------------------------------


@dataclass(frozen=True)
class PullRef:
    owner: str
    repo: str
    number: int

    @property
    def path(self) -> str:
        return f"repos/{self.owner}/{self.repo}/pulls/{self.number}"

    @property
    def label(self) -> str:
        return f"{self.repo} #{self.number}"


@dataclass(frozen=True)
class RunRef:
    owner: str
    repo: str
    run: int


def _sane(owner: str, repo: str) -> bool:
    """No ``.`` or ``..`` segment: the API URL built from them stays the repo's."""
    return all(part.strip(".") for part in (owner, repo))


def pull_ref(url: str) -> PullRef | None:
    match = GITHUB_PR.fullmatch(url)
    if match is None or not _sane(match["owner"], match["repo"]):
        return None
    return PullRef(match["owner"], match["repo"], int(match["n"]))


def run_ref(url: str) -> RunRef | None:
    match = GITHUB_RUN.fullmatch(url)
    if match is None or not _sane(match["owner"], match["repo"]):
        return None
    return RunRef(match["owner"], match["repo"], int(match["run"]))


def host_of(url: str) -> str | None:
    """``github``, ``ado`` (Azure DevOps) or None, as pr-watch splits its sections."""
    return hub_prs.host_of(url) or None


def record_name(url: str) -> str:
    """The record's file name, as pr-watch's ``entry_path`` builds it."""
    match = re.search(r"/(?P<repo>[^/]+)/(?:pull|pullrequest)/(?P<n>\d+)$", url)
    repo, number = (match["repo"], match["n"]) if match else ("pr", "0")
    digest = hashlib.sha1(url.encode(), usedforsecurity=False).hexdigest()[:8]
    return f"{re.sub(r'[^A-Za-z0-9_.-]', '-', repo)}-{number}-{digest}.json"


def review_id(url: str) -> str:
    """A review request's id (API §7.1), as ``hub_prs.place_id`` gives it:
    ``owner-repo-number`` (GitHub) or ``project-repo-number`` (Azure DevOps)."""
    if match := ADO_PLACE.match(url):
        parts = [match["project"], match["repo"], match["id"]]
    elif match := GITHUB_PLACE.match(url):
        parts = [match["owner"], match["repo"], match["id"]]
    else:
        return "x-" + hashlib.sha1(url.encode(), usedforsecurity=False).hexdigest()[:12]
    return "-".join(re.sub(r"[^A-Za-z0-9_.-]", "-", unquote(part)) for part in parts)


def build_id(url: str) -> str:
    """A pipeline run's id (API §7.1): ``b_`` and 8 hex characters of its URL's sha1."""
    return "b_" + hashlib.sha1(url.encode(), usedforsecurity=False).hexdigest()[:8]


def steps_path(url: str) -> str:
    """Where a computer keeps an ended run's steps, as pr-watch's ``_steps_path`` names it."""
    return f"{STEPS}/{hashlib.sha1(url.encode(), usedforsecurity=False).hexdigest()[:16]}.json"


# --- The pr-watch rules the refresh applies ------------------------------------------------


def stamp(moment: datetime) -> str:
    """A moment as pr-watch writes it (minutes, UTC)."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%MZ")


def host_stamp(value: Any) -> str:
    """An ISO instant from GitHub, as pr-watch writes it; "" when missing or odd."""
    moment = _moment(re.sub(r"\.\d+", "", value)) if isinstance(value, str) else None
    return stamp(moment) if moment else ""


def instant(value: Any) -> str | None:
    """A pr-watch stamp as an API instant (``…:00Z``); None when missing or odd."""
    moment = _moment(value)
    return iso(moment) if moment else None


def ci_summary(checks: dict[str, dict[str, Any]]) -> str:
    """Driven by the required checks, all of them when the host does not say which are."""
    required = {name: c for name, c in checks.items() if c.get("required") is not False}
    states = {c.get("state") for c in required.values()}
    optional_failed = sorted(
        name for name, c in checks.items() if name not in required and c.get("state") in FAILED
    )
    suffix = f" (optional failed: {', '.join(optional_failed)})" if optional_failed else ""
    if not checks:
        return "no CI"
    if states & FAILED:
        return "CI failed" + suffix
    if states - {"passed", "skipped"}:
        return "CI running" + suffix
    return "CI green" + suffix


def waiting_for(seen: dict[str, Any]) -> str:
    """What the PR waits for next, from what was seen (pr-watch's text)."""
    if seen.get("status") in FINAL:
        return seen["status"]
    checks = seen.get("checks") or {}
    votes = set((seen.get("votes") or {}).values())
    target = seen.get("target") or ""
    ci = ci_summary(checks)
    required = [c for c in checks.values() if c.get("required") is not False]
    approved = bool(votes & {"approved", "approved with suggestions"})
    expired = any(c.get("state") == "expired" for c in required)
    if seen.get("conflicts"):
        return "a conflict fix"
    if expired and approved:
        return "CI to be queued again"
    if any(c.get("state") in {"failed", "broken"} for c in required):
        return "a CI fix"
    if votes & {"rejected", "waiting for author", "changes requested"}:
        return "changes from us"
    if ci == "no CI" and target and target not in MAIN_BRANCHES:
        return f"the PR into {target} to merge first"
    if ci.startswith("CI running"):
        return "CI"
    if not approved:
        return "a review, then CI queued again" if expired else "a review"
    return "the merge"


def waiting_code(waiting: str) -> str:
    if waiting in FINAL:
        return waiting
    if waiting.startswith("the PR into "):
        return "merge_first"
    return WAITING_CODES.get(waiting, "review")


def label(entry: dict[str, Any]) -> str:
    """The prefix pr-watch puts before each change line of a PR."""
    url = entry.get("url", "")
    match = re.search(r"/(?P<repo>[^/]+)/(?:pull|pullrequest)/(?P<n>\d+)$", url)
    where = f"{match['repo']} #{match['n']}" if match else url
    title = (entry.get("seen") or {}).get("title") or ""
    return f"{where} ({title[:57] + '...' if len(title) > 60 else title})"


def change_lines(
    entry: dict[str, Any], now: dict[str, Any], ignore: set[str], bots: set[str]
) -> list[str]:
    """What changed between the record's ``seen`` and ``now``, as pr-watch's ``changes``
    writes it (each line starts with the PR's label)."""
    before, name, lines = entry.get("seen") or {}, label(entry), []
    before_votes, now_votes = before.get("votes") or {}, now.get("votes") or {}
    if now.get("status") != before.get("status"):
        lines.append(f"{name}: {before.get('status')} -> {now.get('status')}")
    if now.get("conflicts") and not before.get("conflicts"):
        lines.append(f"{name}: merge conflicts with {now.get('target') or 'its target branch'}")
    elif before.get("conflicts") and not now.get("conflicts") and now.get("status") not in FINAL:
        lines.append(f"{name}: merge conflicts resolved")
    for reviewer, vote in now_votes.items():
        if before_votes.get(reviewer) != vote and reviewer not in ignore:
            lines.append(f"{name}: {reviewer} voted {vote}")
    for reviewer, vote in before_votes.items():
        if reviewer not in now_votes and reviewer not in ignore:
            lines.append(f"{name}: {reviewer}'s vote ({vote}) was reset or dismissed")
    before_comments = before.get("comments") or {}
    for key, comment in (now.get("comments") or {}).items():
        authors = {comment.get("author"), comment.get("author_id")}
        if key in before_comments or authors & ignore:
            continue
        where = f" on {comment['file']}" if comment.get("file") else ""
        text = " ".join((comment.get("text") or "").split())
        bot = " (bot)" if authors & bots else ""
        lines.append(f"{name}: new comment by {comment.get('author')}{bot}{where}: {text}")
    if "checks" in before:
        before_checks, now_checks = before["checks"] or {}, now.get("checks") or {}
        for check, now_check in now_checks.items():
            old = (before_checks.get(check) or {}).get("state")
            if old != now_check.get("state"):
                link = now_check.get("link")
                shown = f" {link}" if now_check.get("state") != "passed" and link else ""
                lines.append(
                    f"{name}: {check} {old or 'started'} -> {now_check.get('state')}{shown}"
                )
        summary = ci_summary(now_checks)
        if summary != ci_summary(before_checks) and summary.startswith(("CI green", "CI failed")):
            lines.append(f"{name}: {summary}")
    return lines


@dataclass(frozen=True)
class Advance:
    """A record after a look at GitHub: written only when ``changed``; ``final`` moves it to
    ``done/``."""

    entry: dict[str, Any]
    changed: bool
    final: bool
    lines: list[str]


def advance(
    entry: dict[str, Any],
    now: dict[str, Any],
    at: str,
    ignore: set[str],
    bots: set[str],
    quiet: frozenset[str] = frozenset(),
    me: str = "",
) -> Advance:
    """pr-watch's ``check --quiet`` for one record: ``now`` becomes what was seen and its
    changes are kept as unread lines (none while the PR is parked), ``newsAt`` saying when
    the last ones came. ``quiet`` lines are no news: what the user just did from the app
    (their own approval). A comment, review or vote of the user's own (``me``) since the
    last look read what was unread before it, as reading it in the app would."""
    prefix = f"{label(entry)}: "
    found = [] if entry.get("parked") else change_lines(entry, now, ignore, bots)
    fresh = [line for f in found if (line := f.removeprefix(prefix)) not in quiet]
    if now.get("status") in FINAL:
        done = {**entry, "checked": at, "ended": at, "seen": now}
        return Advance(done, True, True, fresh)
    before = entry.get("seen") or {}
    unread = list(entry.get("unread") or [])
    left = [] if hub_prs.acted(before, now, me) else unread
    kept = list(dict.fromkeys(left + fresh))[-UNREAD_KEPT:]
    changed = now != entry.get("seen") or kept != unread
    updated = {**entry, "checked": at, "seen": now, "unread": kept}
    if [line for line in kept if line not in unread]:
        updated["newsAt"] = at
    return Advance(updated, changed, False, fresh)


def seen_from(
    pr: dict[str, Any],
    issue_comments: list[Any],
    review_comments: list[Any],
    reviews: list[Any],
    checks: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """What pr-watch records as ``seen`` for a GitHub PR, from GitHub's answers, as GitHub
    gives it: ``look`` masks it whole, as a stored record is (``_scrubbed``)."""
    comments: dict[str, dict[str, Any]] = {}
    for kind, items in (
        ("issue", issue_comments),
        ("review", review_comments),
        ("summary", reviews),
    ):
        for item in items:
            if not isinstance(item, dict) or (kind == "summary" and not item.get("body")):
                continue
            author = (item.get("user") or {}).get("login") or "ghost"
            comments[f"{kind}/{item.get('id')}"] = {
                "author": author,
                "author_id": author,
                "text": _excerpt(item.get("body"), EXCERPT),
                "file": item.get("path"),
            }
    votes = {
        (review.get("user") or {}).get("login") or "ghost": review["state"]
        .lower()
        .replace("_", " ")
        for review in reviews
        if isinstance(review, dict) and review.get("state") in {"APPROVED", "CHANGES_REQUESTED"}
    }
    return {
        "title": pr["title"],
        "description": _excerpt(pr.get("body"), DESCRIPTION),
        "status": "merged" if pr.get("merged_at") else pr["state"],
        "target": pr["base"]["ref"],
        "source": pr["head"]["ref"],
        "conflicts": pr.get("mergeable_state") == "dirty",
        "votes": votes,
        "comments": comments,
        "checks": checks,
        "updated": host_stamp(pr.get("updated_at")),
    }


def checks_from(runs: dict[str, Any], statuses: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Check runs (Actions and apps) and commit statuses of the head commit, by name."""
    checks: dict[str, dict[str, Any]] = {}
    for run in runs.get("check_runs") or []:
        state = run.get("conclusion") if run.get("status") == "completed" else run.get("status")
        checks[run["name"]] = {
            "state": CHECK_STATES.get(state, state),
            "required": None,
            "link": run.get("html_url"),
            "run": run["id"],
        }
    for status in statuses.get("statuses") or []:
        checks[status["context"]] = {
            "state": CHECK_STATES.get(status.get("state"), status.get("state")),
            "required": None,
            "link": status.get("target_url"),
        }
    return checks


def can_rerun(check: dict[str, Any]) -> bool:
    """A check run (an Actions job or another app's); a commit status, set by an outside
    service, is not, whatever its link."""
    run = check.get("run")
    return isinstance(run, int) and not isinstance(run, bool)


def actions_job(ref: PullRef, check: dict[str, Any]) -> tuple[int, int] | None:
    """The run and job a check run links to when it is an Actions job of this repo's; None
    for another app's. A commit status never is one: anyone who may set a status picks its
    link. The link only says which job to ask GitHub about, never which run to rerun."""
    link = check.get("link")
    match = ACTIONS_JOB.fullmatch(link) if can_rerun(check) and isinstance(link, str) else None
    if match is None:
        return None
    same = (match["owner"].lower(), match["repo"].lower()) == (ref.owner.lower(), ref.repo.lower())
    return (int(match["run"]), int(match["job"])) if same else None


# --- An Actions job's steps and log ---------------------------------------------------------


def job_state(status: Any, conclusion: Any) -> str:
    """A job's or a step's state in the app's words; an ended one GitHub names oddly
    counts as failed."""
    if status == "completed":
        return STEP_STATES.get(conclusion, "failed") if isinstance(conclusion, str) else "failed"
    return "running" if status == "in_progress" else "queued"


def _plain(value: Any, limit: int) -> str:
    """A name from the workflow (someone else's text): one line, masked like a record."""
    return redaction.redact(hub_prs.plain(value, limit), REDACTED)


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def job_of(found: Any, run: int) -> dict[str, Any]:
    """The job and its steps from GitHub's answer; ``HostDown`` when it is not one, and
    ``HostRefused`` when GitHub puts the job in another run than the check links to."""
    if not isinstance(found, dict) or _int(found.get("id")) is None:
        raise HostDown("GitHub answered oddly.")
    if found.get("run_id") != run:
        raise HostRefused(409, "GitHub puts this job in another run than its check links to.")
    listed = found.get("steps")
    steps = []
    for step in listed if isinstance(listed, list) else []:
        if not isinstance(step, dict) or _int(step.get("number")) is None:
            continue
        steps.append(
            {
                "number": step["number"],
                "name": _plain(step.get("name"), NAME_LIMIT),
                "state": job_state(step.get("status"), step.get("conclusion")),
                "started": _when(step.get("started_at")),
                "completed": _when(step.get("completed_at")),
            }
        )
    steps.sort(key=lambda step: step["number"])
    link = found.get("html_url")
    return {
        "job": {
            "id": found["id"],
            "name": _plain(found.get("name"), NAME_LIMIT),
            "state": job_state(found.get("status"), found.get("conclusion")),
            "status": hub_prs.plain(found.get("status"), WORD_LIMIT),
            "conclusion": hub_prs.plain(found.get("conclusion"), WORD_LIMIT) or None,
            "started": _when(found.get("started_at")),
            "completed": _when(found.get("completed_at")),
            "url": link if isinstance(link, str) and ACTIONS_JOB.fullmatch(link) else None,
        },
        "steps": steps,
        "failed_step": next((s["number"] for s in steps if s["state"] == "failed"), None),
    }


def failed_jobs(found: Any) -> list[int]:
    """The ids of a run's jobs that ended badly, whose annotations say why."""
    jobs = found.get("jobs") if isinstance(found, dict) else None
    return [
        job["id"]
        for job in (jobs if isinstance(jobs, list) else [])
        if isinstance(job, dict)
        and _int(job.get("id")) is not None
        and job.get("conclusion") in _JOB_FAILED
    ]


def annotation_lines(found: Any) -> list[str]:
    """A job's failure annotations, as pr-watch keeps them under its failed step."""
    lines = []
    for item in found[:10] if isinstance(found, list) else []:
        if not isinstance(item, dict) or item.get("annotation_level") != "failure":
            continue
        path = item.get("path")
        where = f"{path}: " if isinstance(path, str) and path else ""
        lines.append(_plain(f"{where}{item.get('message') or ''}", EXCERPT))
    return lines


def run_steps_of(found: Any, errors: dict[int, list[str]]) -> tuple[list[dict[str, Any]], bool]:
    """A workflow run's steps in pr-watch's shape (``name``, ``job``, ``state``, ``errors``),
    job after job, and whether every job ended. The first failed step of a job holds its
    annotations; once it all ended, a step with issues and nothing said says so."""
    jobs = found.get("jobs") if isinstance(found, dict) else None
    if not isinstance(jobs, list):
        raise HostDown("GitHub answered oddly.")
    steps: list[dict[str, Any]] = []
    ended = bool(jobs)
    for job in jobs:
        if not isinstance(job, dict):
            continue
        ended = ended and job.get("status") == "completed"
        said = list(errors.get(_int(job.get("id")) or 0, []))[:RUN_ERRORS]
        listed = job.get("steps")
        for step in listed if isinstance(listed, list) else []:
            if not isinstance(step, dict):
                continue
            status = step.get("status")
            if status == "completed":
                state = RUN_STEP_STATES.get(step.get("conclusion") or "")
                if state is None:
                    continue
            else:
                state = "running" if status == "in_progress" else "queued"
            steps.append(
                {
                    "name": _plain(step.get("name"), NAME_LIMIT),
                    "job": _plain(job.get("name"), NAME_LIMIT),
                    "state": state,
                    "errors": said if state == "failed" else [],
                }
            )
            if state == "failed":
                said = []
    if ended:
        for step in steps:
            if step["state"] in _RUN_ISSUES and not step["errors"]:
                step["errors"] = [NO_DETAILS]
    return steps[:RUN_STEPS], ended


def _when(value: Any) -> str | None:
    moment = _moment(re.sub(r"\.\d+", "", value)) if isinstance(value, str) else None
    return iso(moment) if moment else None


def _cleaned(line: str) -> str:
    """A raw log line with no timestamp, colour or control character."""
    line = _LOG_STAMP.sub("", line.rstrip("\r"), count=1)
    return _LOG_CONTROL.sub("", _ANSI.sub("", line)).rstrip()


def _shown(line: str) -> str | None:
    """GitHub's markers turned into words; None for a line that only closes a group."""
    marker = _LOG_MARKER.fullmatch(line)
    if marker is None:
        return line
    kind, rest = marker["kind"], marker["rest"]
    if kind == "endgroup":
        return None
    if kind in ("error", "warning", "notice"):
        return f"{kind.capitalize()}: {rest}"
    return rest


def _sections(lines: list[str]) -> list[list[str]]:
    """The log cut where each step's ``##[group]Run`` opens; the first part is GitHub's own
    set-up."""
    sections: list[list[str]] = [[]]
    for line in lines:
        if line.startswith("##[group]Run "):
            sections.append([])
        sections[-1].append(line)
    return sections


def _failed_part(lines: list[str], steps: list[dict[str, Any]]) -> list[str] | None:
    """The lines of the first failed step: by its place among the steps that logged a
    ``Run`` group when they match one for one (a composite action nests its own), else the
    first part that carries an error marker; None when neither can be told."""
    sections = _sections(lines)
    ran = [
        step
        for step in steps
        if step["state"] not in ("skipped", "queued")
        and step["name"] not in _FRAME_STEPS
        and not step["name"].startswith("Post ")
    ]
    failed = next((step for step in ran if step["state"] == "failed"), None)
    if failed is not None and len(sections) - 1 == len(ran):
        part: list[str] | None = sections[ran.index(failed) + 1]
    else:
        part = next(
            (part for part in sections if any(line.startswith("##[error]") for line in part)),
            None,
        )
    if part is None:
        return None
    end = next((i for i, line in enumerate(part) if line in _AFTER_STEPS), len(part))
    return part[:end] or None


def _tail_text(data: bytes) -> str:
    """The last ``LOG_DOWNLOAD`` bytes of a log, from the first whole line in them."""
    if len(data) > LOG_DOWNLOAD:
        data = data[-LOG_DOWNLOAD:]
        data = data[data.find(b"\n") + 1 :]
    return data.decode("utf-8", errors="replace")


def _tail(lines: list[str], count: int, size: int) -> list[str]:
    """The last lines that fit in ``count`` lines and ``size`` bytes."""
    kept: list[str] = []
    used = 0
    for line in reversed(lines):
        used += len(line.encode()) + 1
        if len(kept) == count or (used > size and kept):
            break
        kept.append(line)
    return kept[::-1]


def log_excerpt(raw: str, steps: list[dict[str, Any]], failed_step: int | None) -> dict[str, Any]:
    """The lines of the job's first failed step (else the log's last ones), at most
    ``LOG_LINES`` lines and ``LOG_BYTES`` bytes. Third-party text: redacted whole, a window
    well past the excerpt, before it is cut, so a mask never depends on the cut."""
    cleaned = [_cleaned(line) for line in raw.split("\n")]
    part = _failed_part(cleaned, steps)
    shown = [line for one in (part or cleaned) if (line := _shown(one)) is not None]
    while shown and not shown[-1].strip():
        shown.pop()
    window = _tail(shown, LOG_LINES * 4, LOG_WINDOW)
    redacted = redaction.redact("\n".join(window), REDACTED).split("\n")
    clipped = [line if len(line) <= LOG_LINE else line[:LOG_LINE] + "…" for line in redacted]
    kept = _tail(clipped, LOG_LINES, LOG_BYTES)
    while kept and not kept[0].strip():
        kept.pop(0)
    return {
        "step": failed_step if part is not None else None,
        "text": "\n".join(kept),
        "lines": len(kept),
        "truncated": len(kept) < len(shown) or clipped != redacted,
    }


# --- GitHub ----------------------------------------------------------------------------------


class HostDown(Exception):
    """GitHub did not answer, or answered oddly: ``502 upstream``."""


class HostRefused(Exception):
    """GitHub answered no (not mergeable, own PR, a token that may not act): ``409``."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def _message(resp: httpx.Response) -> str:
    try:
        body = resp.json()
    except ValueError:
        body = None
    message = body.get("message") if isinstance(body, dict) else None
    text = " ".join(str(message).split())[:200] if message else ""
    return f"HTTP {resp.status_code}: {text}" if text else f"HTTP {resp.status_code}"


def _partly(reviews: Any, runs: Any, statuses: Any) -> bool:
    """One of these lists has more than the page read of it (or does not say how many)."""

    def beyond(listing: Any, key: str) -> bool:
        items = listing.get(key) if isinstance(listing, dict) else None
        total = listing.get("total_count") if isinstance(listing, dict) else None
        if not isinstance(items, list):
            return False
        if isinstance(total, int) and not isinstance(total, bool):
            return total > len(items)
        return len(items) >= PAGE

    full = isinstance(reviews, list) and len(reviews) >= PAGE
    return full or beyond(runs, "check_runs") or beyond(statuses, "statuses")


def _login_of(user: Any) -> str:
    login = user.get("login") if isinstance(user, dict) else None
    return login if isinstance(login, str) else ""


@dataclass(frozen=True)
class Pull:
    """A PR as GitHub showed it: ``seen`` as pr-watch records it, its head commit, and what
    the PR itself says of its review request and of who merged it."""

    seen: dict[str, Any]
    head: str
    # The logins asked to review (lower case), and whether a team is asked too.
    requested: frozenset[str] = frozenset()
    teams: bool = False
    draft: bool = False
    author: str = ""
    merged_by: str = ""


def pull_of(pr: dict[str, Any], seen: dict[str, Any], head: str) -> Pull:
    users = pr.get("requested_reviewers")
    teams = pr.get("requested_teams")
    return Pull(
        seen=seen,
        head=head,
        requested=frozenset(_login_of(user).lower() for user in users if _login_of(user))
        if isinstance(users, list)
        else frozenset(),
        teams=isinstance(teams, list) and bool(teams),
        draft=pr.get("draft") is True,
        author=_login_of(pr.get("user")),
        merged_by=_login_of(pr.get("merged_by")),
    )


class GitHubHost:
    """The calls the hub makes to GitHub's REST API with the server's token."""

    def __init__(self, http: httpx.AsyncClient, token: str, api_url: str = API_URL) -> None:
        self._http = http
        self._token = token
        self._api = api_url.rstrip("/")
        self._me: str | None = None

    async def call(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        """GitHub's answer; only a 2xx is one. A read follows GitHub's redirects (a renamed
        or moved repo), a write never does: it was not made, so it is refused."""
        try:
            resp = await self._http.request(
                method,
                f"{self._api}/{path}",
                json=body,
                headers={
                    "Authorization": f"Bearer {self._token}",
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": API_VERSION,
                },
                follow_redirects=method == "GET",
            )
        except httpx.HTTPError as exc:
            raise HostDown(f"GitHub unavailable: {type(exc).__name__}") from exc
        status = resp.status_code
        if status >= 500 or status == 429:
            raise HostDown(f"GitHub {_message(resp)}")
        if 300 <= status < 400 and method != "GET":
            raise HostRefused(
                status, f"GitHub HTTP {status}: the repository moved, nothing was done."
            )
        if resp.is_error:
            raise HostRefused(status, f"GitHub {_message(resp)}")
        if not resp.is_success:
            raise HostDown("GitHub answered oddly.")
        if not resp.content.strip():
            return {}
        try:
            return resp.json()
        except ValueError as exc:
            raise HostDown("GitHub answered oddly.") from exc

    async def _get(self, path: str) -> Any:
        return await self.call("GET", path)

    async def me(self) -> str:
        """The token's login, whose own comments are no news; "" when GitHub does not say."""
        if self._me is None:
            try:
                found = await self._get("user")
            except (HostDown, HostRefused):
                return ""
            login = found.get("login") if isinstance(found, dict) else None
            self._me = login if isinstance(login, str) else ""
        return self._me

    @property
    def login(self) -> str:
        """The token's login once ``me`` asked for it, else ""."""
        return self._me or ""

    def use_token(self, token: str) -> None:
        """Another token for the same reads (the GitHub account signed in from the app's
        followed repositories): whose it is is asked again."""
        if token and token != self._token:
            self._token = token
            self._me = None

    async def snapshot(self, ref: PullRef) -> dict[str, Any]:
        """The PR as pr-watch records it in ``seen``."""
        return (await self.look(ref))[0]

    async def look(self, ref: PullRef, whole: bool = False) -> tuple[dict[str, Any], str]:
        """The PR as pr-watch records it in ``seen``, and its head commit. Each list is read
        in one page; ``whole``: an open PR with more reviews or checks than that is refused,
        since a failed check or a later vote may be on a page not read."""
        found = await self.pull(ref, whole)
        return found.seen, found.head

    async def pull(self, ref: PullRef, whole: bool = False) -> Pull:
        """``look``, with what the PR itself says of whose review it asks and who ended it."""
        pr = await self._get(ref.path)
        try:
            sha = pr["head"]["sha"]
            if not isinstance(sha, str):
                raise TypeError("head.sha")
            commit = f"repos/{ref.owner}/{ref.repo}/commits/{sha}"
            issue, review, summary, runs, statuses = await asyncio.gather(
                self._get(
                    f"repos/{ref.owner}/{ref.repo}/issues/{ref.number}/comments?per_page={PAGE}"
                ),
                self._get(f"{ref.path}/comments?per_page={PAGE}"),
                self._get(f"{ref.path}/reviews?per_page={PAGE}"),
                self._get(f"{commit}/check-runs?per_page={PAGE}"),
                self._get(f"{commit}/status?per_page={PAGE}"),
            )
            # Masked as the stored record is, key for key: compared with it, the same PR is
            # no news, even when the masking changes a check's name or a link.
            seen = _scrubbed(seen_from(pr, issue, review, summary, checks_from(runs, statuses)))
        except (KeyError, TypeError, AttributeError) as exc:
            raise HostDown("GitHub answered oddly.") from exc
        if whole and seen["status"] not in FINAL and _partly(summary, runs, statuses):
            raise HostRefused(
                409, "Too many reviews or checks to read them all here: merge it on GitHub."
            )
        return pull_of(pr, seen, sha)

    async def closer(self, ref: PullRef) -> str:
        """Who closed the PR (its issue's ``closed_by``), "" when GitHub does not say."""
        found = await self._get(f"repos/{ref.owner}/{ref.repo}/issues/{ref.number}")
        return _login_of(found.get("closed_by") if isinstance(found, dict) else None)

    async def approve(self, ref: PullRef) -> None:
        await self.call("POST", f"{ref.path}/reviews", {"event": "APPROVE"})

    async def merge(self, ref: PullRef, method: str | None, head: str) -> str:
        """Merges ``head`` with ``method``, else the way the repo allows: squash first, else a
        merge commit, else a rebase. GitHub refuses when the PR's head moved since. Answers
        the method used."""
        if method is None:
            repo = await self._get(f"repos/{ref.owner}/{ref.repo}")
            if not isinstance(repo, dict) or repo.get("allow_squash_merge", True):
                method = "squash"
            elif repo.get("allow_merge_commit", True):
                method = "merge"
            else:
                method = "rebase"
        await self.call("PUT", f"{ref.path}/merge", {"merge_method": method, "sha": head})
        return method

    async def rerun_check(self, ref: PullRef, check: dict[str, Any], head: str) -> None:
        """Re-runs the failed jobs of an Actions run, or re-requests another app's check.
        The run is the one GitHub gives for the job, and only when that job ran on ``head``,
        the PR's head commit."""
        base = f"repos/{ref.owner}/{ref.repo}"
        if (linked := actions_job(ref, check)) is not None:
            run = await self._job_run(ref, *linked, head)
            await self.call("POST", f"{base}/actions/runs/{run}/rerun-failed-jobs")
        elif can_rerun(check):
            await self.call("POST", f"{base}/check-runs/{check['run']}/rerequest")
        else:
            raise HostRefused(422, "A commit status is set by an outside service: rerun it there.")

    async def _job_run(self, ref: PullRef, run: int, job: int, head: str) -> int:
        found = await self._get(f"repos/{ref.owner}/{ref.repo}/actions/jobs/{job}")
        run_id = found.get("run_id") if isinstance(found, dict) else None
        if not isinstance(run_id, int) or isinstance(run_id, bool):
            raise HostDown("GitHub answered oddly.")
        if run_id != run or found.get("head_sha") != head:
            raise HostRefused(
                409, "This check's job did not run on the PR's head commit: nothing was rerun."
            )
        return run_id

    async def rerun_run(self, ref: RunRef) -> None:
        await self.call("POST", f"repos/{ref.owner}/{ref.repo}/actions/runs/{ref.run}/rerun")

    async def job(self, ref: PullRef, job: int) -> Any:
        return await self._get(f"repos/{ref.owner}/{ref.repo}/actions/jobs/{job}")

    async def run(self, ref: RunRef) -> Any:
        return await self._get(f"repos/{ref.owner}/{ref.repo}/actions/runs/{ref.run}")

    async def run_jobs(self, ref: RunRef) -> Any:
        return await self._get(
            f"repos/{ref.owner}/{ref.repo}/actions/runs/{ref.run}/jobs?per_page={PAGE}"
        )

    async def annotations(self, ref: RunRef, job: int) -> Any:
        return await self._get(f"repos/{ref.owner}/{ref.repo}/check-runs/{job}/annotations")

    async def review_comment(self, ref: PullRef, comment: int) -> Any:
        return await self._get(f"repos/{ref.owner}/{ref.repo}/pulls/comments/{comment}")

    async def job_log(self, ref: PullRef, job: int) -> str:
        """The job's log as plain text, its last ``LOG_DOWNLOAD`` bytes at most. GitHub
        answers with a redirect to a signed address, asked without the token."""
        path = f"repos/{ref.owner}/{ref.repo}/actions/jobs/{job}/logs"
        try:
            resp = await self._http.get(
                f"{self._api}/{path}",
                headers={
                    "Authorization": f"Bearer {self._token}",
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": API_VERSION,
                },
                follow_redirects=False,
            )
        except httpx.HTTPError as exc:
            raise HostDown(f"GitHub unavailable: {type(exc).__name__}") from exc
        if resp.status_code >= 500 or resp.status_code == 429:
            raise HostDown(f"GitHub {_message(resp)}")
        if resp.is_error:
            raise HostRefused(resp.status_code, f"GitHub {_message(resp)}")
        if resp.is_success:
            return _tail_text(resp.content)
        location = resp.headers.get("location", "")
        target = resp.url.join(location) if location else None
        if not resp.is_redirect or target is None or target.scheme != "https":
            raise HostDown("GitHub answered oddly.")
        try:
            async with self._http.stream("GET", target, follow_redirects=True) as found:
                if not found.is_success:
                    raise HostDown(f"GitHub's log store answered HTTP {found.status_code}.")
                kept = bytearray()
                async for chunk in found.aiter_bytes():
                    kept += chunk
                    if len(kept) > 2 * LOG_DOWNLOAD:
                        del kept[: len(kept) - LOG_DOWNLOAD]
        except httpx.HTTPError as exc:
            raise HostDown(f"GitHub's log store unavailable: {type(exc).__name__}") from exc
        return _tail_text(bytes(kept))


# --- Reading the records ---------------------------------------------------------------------


def _strings(item: dict[str, Any], *keys: str) -> bool:
    """Each of ``keys`` is missing or a string."""
    return all(isinstance(item.get(key, ""), str) for key in keys)


def is_entry(entry: Any) -> bool:
    """A PR record pr-watch can read (``hub_prs.is_record``, as GET /dev reads them): any
    other one is skipped everywhere, so its content never reaches the rules above."""
    return hub_prs.is_record(entry)


def _in_watch(cached: CachedFile, folders: tuple[str, ...] = (WATCH, DONE)) -> bool:
    folder, _, name = cached.path.rpartition("/")
    return (
        folder in folders
        and name.endswith(".json")
        and not (folder == WATCH and name in NOT_RECORDS)
    )


def is_record(cached: CachedFile) -> bool:
    return _in_watch(cached) and is_entry(cached.data)


def _config(cache: HubCache) -> dict[str, Any]:
    cached = cache.file(f"{WATCH}/config.json")
    return cached.data if cached and isinstance(cached.data, dict) else {}


def _names(value: Any) -> set[str]:
    return {v for v in value if isinstance(v, str)} if isinstance(value, list) else set()


def watched(cache: HubCache) -> list[CachedFile]:
    """The tracked GitHub PRs the user follows: open ones (``openPrs``) and parked ones
    (``parked``), as config.json turns them on."""
    return [
        cached
        for cached in cache.folder(WATCH)
        if is_record(cached) and host_of(cached.data["url"]) == "github" and _wanted(cache, cached)
    ]


def _wanted(cache: HubCache, cached: CachedFile) -> bool:
    config = _config(cache)
    wanted = {False: config.get("openPrs", True) is not False, True: config.get("parked", True)}
    parked = cached.data.get("parked") if isinstance(cached.data, dict) else None
    return wanted[bool(parked)] is not False


def unreadable(cache: HubCache) -> list[CachedFile]:
    """The records of pr-watch/ the refresh cannot read, other than Azure DevOps ones:
    skipped, and said so in ``freshness``."""
    found = []
    for cached in cache.folder(WATCH):
        if not _in_watch(cached, (WATCH,)) or is_record(cached):
            continue
        url = cached.data.get("url") if isinstance(cached.data, dict) else None
        ado = isinstance(url, str) and host_of(url) == "ado"
        if not ado and _wanted(cache, cached):
            found.append(cached)
    return found


def _dump(entry: dict[str, Any]) -> str:
    return json.dumps(entry, ensure_ascii=False, indent=1) + "\n"


def _excerpt(body: Any, limit: int) -> str:
    """A PR's description or a comment, redacted whole (bounded well past the cut) and cut
    after: a secret whose telling part lies past the cut is masked all the same."""
    text = bounded(str(body or ""), limit + 16_384)
    text = redaction.redact(text, REDACTED)
    return text if len(text) <= limit else text[:limit]


def _scrubbed(entry: Any) -> Any:
    """A record with what looks like a key redacted, as a snapshot is (``seen_from``): each
    string on its own, so a mask never breaks the JSON around it. ``votes`` and ``checks``
    are keyed by logins and check names, never taken for setting names (``token-bot``).
    The writer's own check is off for these files (it would read the JSON syntax), so a
    string the write would refuse is masked whole here."""
    return _keyless(redact_data(entry, _DATA_KEYED))


def _keyless(value: Any) -> Any:
    if isinstance(value, str):
        return REDACTED if holds_secret(value) else value
    if isinstance(value, list):
        return [_keyless(item) for item in value]
    if isinstance(value, dict):
        return {_keyless(key): _keyless(item) for key, item in value.items()}
    return value


def _saw_later(seen: Any, now: dict[str, Any]) -> bool:
    """The record saw the PR after ``now`` was asked (a computer's newer look)."""
    before = _moment(seen.get("updated")) if isinstance(seen, dict) else None
    after = _moment(now.get("updated"))
    return before is not None and after is not None and before > after


@dataclass(frozen=True)
class Asked:
    """What the server knew of a record when it asked GitHub for a snapshot: how many times
    it had written it, the version the cache held, and when."""

    writes: int
    rev: str | None
    at: datetime


def _looked_since(entry: dict[str, Any], found: FileVersion, since: Asked) -> bool:
    """Another version than the one known when GitHub was asked, checked that minute or
    later: a computer's look, maybe newer than the snapshot even when the PR's ``updated``
    did not move (a check run changing state)."""
    checked = _moment(entry.get("checked"))
    minute = since.at.astimezone(UTC).replace(second=0, microsecond=0)
    other = since.rev is not None and found.sha != since.rev
    return other and checked is not None and checked >= minute


class StaleSnapshot(Exception):
    """The record was written after the snapshot to apply was asked: applying it would put
    older news back. ``sha``: the version found then."""

    def __init__(self, path: str, sha: str | None = None) -> None:
        super().__init__(path)
        self.sha = sha


# --- The service -----------------------------------------------------------------------------


class HubGitHub:
    def __init__(
        self,
        host: GitHubHost,
        cache: HubCache,
        writer: NotesRepo,
        file: Path,
        actions: bool = False,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.host = host
        self.cache = cache
        self.writer = writer
        self.actions = actions
        self._file = file
        self._clock = clock
        self._refreshed_at: datetime | None = None
        self._errors: list[str] = []
        self._running: asyncio.Task[list[str]] | None = None
        # Writes to the notes repository go one at a time: two commits at once race for the branch.
        self._write_lock = asyncio.Lock()
        # How many times the server wrote each path: a snapshot asked before a write is older
        # than what that write put there.
        self._writes: dict[str, int] = {}
        # How many refreshes in a row left each record as it was, its snapshot being older.
        self._skipped: dict[str, int] = {}
        # The server's GitHub sync (hub_github_sync), when on: what a refresh runs in place
        # of the records-only one, and what is told of a PR approved from the app.
        self.runner: Callable[[str], Awaitable[list[str]]] | None = None
        self.on_approved: Callable[[str], None] | None = None
        # Actions jobs read lately, by repo and job id: until when, and what was read.
        self._jobs: dict[tuple[str, str, int], tuple[datetime, dict[str, Any]]] = {}
        # Workflow runs read lately, by repo and run id: until when, and what was read.
        self._runs: dict[tuple[str, str, int], tuple[datetime, dict[str, Any]]] = {}
        writer.observe(self._wrote)

    def now(self) -> datetime:
        return self._clock()

    async def _wrote(self, path: str, _text: str | None, _sha: str | None) -> None:
        self._writes[path] = self._writes.get(path, 0) + 1

    def writes(self, path: str) -> int:
        return self._writes.get(path, 0)

    @property
    def write_lock(self) -> asyncio.Lock:
        return self._write_lock

    def asked(self, path: str, rev: str | None = None) -> Asked:
        """What to pass as ``since`` to ``record`` with a snapshot asked from now on; ``rev``
        in place of the cache's version, when a newer one was read since."""
        cached = self.cache.file(path)
        known = rev if rev is not None else cached.rev if cached else None
        return Asked(self.writes(path), known, self._clock())

    async def aclose(self) -> None:
        """Stops the refresh running, so it never writes once the HTTP client is closed."""
        task = self._running
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    # --- An Actions job's details ----------------------------------------------------------

    async def job_details(self, ref: PullRef, run: int, job: int) -> dict[str, Any]:
        """The job, its steps and, once it failed, its first failed step's log lines. An
        ended job no longer changes: it is kept ``JOB_KEPT``, one still running (or whose
        log could not be read) ``JOB_RUNNING_KEPT``."""
        key = (ref.owner.lower(), ref.repo.lower(), job)
        now = self._clock()
        kept = self._jobs.get(key)
        if kept is not None and now < kept[0]:
            return kept[1]
        details = job_of(await self.host.job(ref, job), run)
        state = details["job"]["state"]
        details["log"], details["log_error"] = None, None
        if state == "failed":
            try:
                raw = await self.host.job_log(ref, job)
                details["log"] = log_excerpt(raw, details["steps"], details["failed_step"])
            except (HostDown, HostRefused) as exc:
                details["log_error"] = str(exc)
        details["fetched"] = iso(now)
        ended = state not in ("queued", "running") and details["log_error"] is None
        self._jobs[key] = (now + (JOB_KEPT if ended else JOB_RUNNING_KEPT), details)
        for stale in [k for k, (until, _) in self._jobs.items() if until <= now]:
            del self._jobs[stale]
        while len(self._jobs) > JOBS_KEPT:
            del self._jobs[min(self._jobs, key=lambda k: self._jobs[k][0])]
        return details

    # --- A review comment's place --------------------------------------------------------

    async def review_comment(self, ref: PullRef, comment: int) -> dict[str, Any]:
        """A review comment's file, lines and words, read once when the user sends it to a
        session: the records keep only its file and an excerpt. Someone else's text: one
        file name, plain lines cut at ``COMMENT_LIMIT``, redacted whole."""
        found = await self.host.review_comment(ref, comment)
        if not isinstance(found, dict) or _int(found.get("id")) != comment:
            raise HostDown("GitHub answered oddly.")
        line = _int(found.get("line")) or _int(found.get("original_line"))
        start = _int(found.get("start_line")) or _int(found.get("original_start_line"))
        if start is None or line is None or start >= line:
            start = None
        body = hub_prs.plain_lines(found.get("body"), COMMENT_LIMIT)
        link = found.get("html_url")
        return {
            "file": _plain(found.get("path"), NAME_LIMIT) or None,
            "line": line,
            "start_line": start,
            "text": redaction.redact(body, REDACTED),
            "url": link if isinstance(link, str) and _COMMENT_LINK.fullmatch(link) else None,
        }

    # --- A workflow run's steps ------------------------------------------------------------

    async def run_steps(self, ref: RunRef, url: str) -> dict[str, Any]:
        """A workflow run's steps as GitHub shows them now (``steps``, ``ended``, ``fetched``),
        read again ``RUN_KEPT`` later at most. Once the run ended they are kept where a
        computer would keep them (``pr-watch/steps/``), so they are read there from then on."""
        key = (ref.owner.lower(), ref.repo.lower(), ref.run)
        now = self._clock()
        kept = self._runs.get(key)
        if kept is not None and now < kept[0]:
            return kept[1]
        found = await self.host.run_jobs(ref)
        errors: dict[int, list[str]] = {}
        for job in failed_jobs(found):
            try:
                errors[job] = annotation_lines(await self.host.annotations(ref, job))
            except (HostDown, HostRefused) as exc:
                log.info("Hub: no annotations for job %s of run %s: %s", job, ref.run, exc)
        steps, ended = run_steps_of(found, errors)
        if ended:
            run = await self.host.run(ref)
            ended = isinstance(run, dict) and run.get("status") == "completed"
        answer = {"steps": steps, "ended": ended, "fetched": iso(now)}
        self._runs[key] = (now + RUN_KEPT, answer)
        for stale in [k for k, (until, _) in self._runs.items() if until <= now]:
            del self._runs[stale]
        while len(self._runs) > RUNS_KEPT:
            del self._runs[min(self._runs, key=lambda k: self._runs[k][0])]
        if ended and steps:
            await self._keep_steps(url, steps)
        return answer

    async def _keep_steps(self, url: str, steps: list[dict[str, Any]]) -> None:
        """Writes an ended run's steps as pr-watch's ``build_details`` does; only logged when
        it fails, and left alone when a computer already wrote them."""
        path = steps_path(url)
        async with self._write_lock:
            try:
                if await self.writer.version(path) is not None:
                    return
                text = _dump(_scrubbed({"url": url, "steps": steps}))
                await self.writer.put(path, text, "add", check_secrets=False, new=True)
            except Exception as exc:
                log.warning("Hub: the steps of %s were read but not kept: %r", url, exc)

    # --- Freshness -------------------------------------------------------------------------

    def freshness(self) -> dict[str, Any]:
        """The server's own ``sources.github`` entry (API §4): when it last asked GitHub."""
        at = self._refreshed_at
        return {
            "refreshed_at": iso(at) if at else None,
            "refreshed_by": MACHINE if at else None,
            "stale": at is None or self._clock() - at > STALE_AFTER,
            "low_power": False,
            "errors": self._errors[:MAX_ERRORS],
        }

    def load(self) -> None:
        try:
            saved = json.loads(self._file.read_text())
            if saved.get("version") != STATE_VERSION:
                raise ValueError(f"version {saved.get('version')!r}")
        except FileNotFoundError:
            return
        except (OSError, ValueError, AttributeError) as exc:
            log.warning("the hub's github.json is unreadable (%s): starting empty", exc)
            return
        self._refreshed_at = _moment(saved.get("refreshed_at"))
        errors = saved.get("errors")
        self._errors = [e for e in errors if isinstance(e, str)] if isinstance(errors, list) else []

    async def _save(self) -> None:
        payload = {
            "version": STATE_VERSION,
            "refreshed_at": iso(self._refreshed_at) if self._refreshed_at else None,
            "errors": self._errors,
        }
        try:
            await asyncio.to_thread(write_atomically, self._file, payload)
        except OSError as exc:
            log.warning("could not save the hub's github.json: %s", exc)

    # --- The live refresh ------------------------------------------------------------------

    async def refresh(self, why: str = "manual") -> list[str]:
        """Asks GitHub for every watched GitHub PR and writes the records that changed: the
        paths written. A call made while one runs joins it; a pull to refresh right after a
        good one is answered from the records. Never raises for GitHub, whose errors go to
        ``freshness``."""
        last = self._refreshed_at
        if (
            why == "manual"
            and not self._errors
            and last is not None
            and self._clock() - last < MANUAL_COOLDOWN
        ):
            return []
        if self._running is None or self._running.done():
            self._running = asyncio.create_task((self.runner or self._refresh)(why))
        return await asyncio.shield(self._running)

    async def settle(self, answered: bool, errors: list[str], why: str) -> None:
        """A refresh's end: when GitHub last answered, and what it could not give."""
        if answered:
            self._refreshed_at = self._clock()
        self._errors = errors
        for line in errors[:MAX_ERRORS]:
            log.warning("the hub's GitHub %s refresh: %s", why, line)
        await self._save()

    async def _refresh(self, why: str) -> list[str]:
        if not self.cache.ready:
            # No record is known yet: GitHub was not asked, so no refresh to claim.
            self._errors = ["The notes repository was not read yet: no PR was asked."]
            await self._save()
            return []
        records = watched(self.cache)
        odd = unreadable(self.cache)
        ignore, bots = await self.ignored()
        gate = asyncio.Semaphore(FETCH_CONCURRENCY)
        since = {cached.path: self.asked(cached.path) for cached in records}

        async def look(cached: CachedFile) -> dict[str, Any]:
            ref = pull_ref(cached.data["url"])
            if ref is None:
                raise HostRefused(400, "not a GitHub PR URL the hub reads")
            async with gate:
                return await self.host.snapshot(ref)

        found = await asyncio.gather(*(look(c) for c in records), return_exceptions=True)
        errors: list[str] = []
        written: list[str] = []
        answered = False
        for cached, now in zip(records, found, strict=True):
            where = pull_ref(cached.data["url"])
            name = where.label if where else cached.data["url"]
            if isinstance(now, HostDown | HostRefused):
                errors.append(f"{name}: {now}")
                continue
            if isinstance(now, Exception):
                log.error("the hub's GitHub refresh could not read %s", name, exc_info=now)
                errors.append(f"{name}: GitHub answered oddly ({type(now).__name__}).")
                continue
            if isinstance(now, BaseException):
                raise now
            answered = True
            try:
                path = await self._apply(cached, now, ignore, bots, since[cached.path])
            except StaleSnapshot:
                skipped = self._skipped[cached.path] = self._skipped.get(cached.path, 0) + 1
                log.info("the hub's GitHub refresh: %s changed meanwhile, next time", name)
                if skipped >= SKIPS_SHOWN:
                    errors.append(
                        f"{name}: not updated for {skipped} refreshes in a row, its record "
                        "showing a later look than GitHub's."
                    )
                continue
            except ToolError as exc:
                errors.append(f"{name}: {exc}")
                continue
            except Exception as exc:
                log.exception("the hub's GitHub refresh could not write %s", name)
                errors.append(f"{name}: its record could not be updated ({type(exc).__name__}).")
                continue
            self._skipped.pop(cached.path, None)
            if path:
                written.append(path)
        errors += [f"{c.path}: not a record pr-watch reads, skipped." for c in odd]
        await self.settle(answered or not records, errors, why)
        if written:
            log.info("the hub's GitHub %s refresh wrote %d records", why, len(written))
        return written

    async def _apply(
        self,
        cached: CachedFile,
        now: dict[str, Any],
        ignore: set[str],
        bots: set[str],
        since: Asked,
    ) -> str | None:
        """The refresh's write of one record; a record with no news is not even read."""
        me = self.host.login
        at = stamp(self._clock())
        if not advance(_scrubbed(cached.data), now, at, ignore, bots, me=me).changed:
            return None
        return await self.record(cached.path, now, ignore, bots, since=since)

    async def ignored(self) -> tuple[set[str], set[str]]:
        """The authors whose comments are no news (config.json's and the token's own), and
        the bots, whose comments are marked."""
        config = _config(self.cache)
        me = await self.host.me()
        return _names(config.get("ignoreAuthors")) | ({me} - {""}), _names(config.get("bots"))

    async def record(
        self,
        path: str,
        now: dict[str, Any],
        ignore: set[str],
        bots: set[str],
        extra: dict[str, Any] | None = None,
        create: dict[str, Any] | None = None,
        quiet: frozenset[str] = frozenset(),
        since: Asked | None = None,
    ) -> str | None:
        """Applies ``now`` to the record as it is on GitHub this moment (a computer may have
        written it since the cache read it) and writes it when it changed, in place of that
        very version: its path then, a ``done/`` one once final, or None when the record is
        gone. ``extra`` sets fields (``reviewed``); ``create`` is the record to start when
        there is none; ``quiet`` lines are no news. ``since`` is ``asked(path)`` from before
        ``now`` was asked: ``StaleSnapshot`` when the server wrote the record since, when a
        computer checked it since, or when the record saw the PR later than ``now`` did."""
        async with self._write_lock:
            if since is not None and self.writes(path) != since.writes:
                raise StaleSnapshot(path)
            for attempt in (1, 2):
                found = await self.writer.version(path)
                if found is None and create is None:
                    return None
                entry = self._entry(path, found) if found else dict(create or {})
                if found is not None and (
                    _saw_later(entry.get("seen"), now)
                    or (since is not None and _looked_since(entry, found, since))
                ):
                    raise StaleSnapshot(path, found.sha)
                entry.setdefault("seen", now)
                step = advance(
                    entry, now, stamp(self._clock()), ignore, bots, quiet, self.host.login
                )
                updated = {**step.entry, **(extra or {})}
                marked = all(entry.get(key) == value for key, value in (extra or {}).items())
                if found is not None and not step.changed and marked:
                    return path
                # Masked string by string: the writer's own check would run the rules again
                # over the JSON syntax, so it is skipped (as for every pr-watch file).
                text = _dump(_scrubbed(updated))
                try:
                    if step.final:
                        done = f"{DONE}/{path.rpartition('/')[2]}"
                        await self.writer.put(done, text, "close", check_secrets=False)
                        if found is not None:
                            await self.writer.delete(path, over=found)
                        return done
                    await self._put(path, text, "refresh", found)
                    return path
                except WriteConflict:
                    # A computer's commit landed since the read: once more on its version.
                    if attempt == 2:
                        raise
        return None

    @staticmethod
    def _entry(path: str, found: FileVersion) -> dict[str, Any]:
        try:
            entry = _scrubbed(json.loads(found.text))
        except ValueError as exc:
            raise ToolError(f"{path} is not valid JSON") from exc
        if not is_entry(entry):
            raise ToolError(f"{path} is not a record pr-watch reads")
        return entry

    async def _put(self, path: str, text: str, why: str, found: FileVersion | None) -> None:
        if found is None:
            await self.writer.put(path, text, why, check_secrets=False, new=True)
        else:
            await self.writer.put(path, text, why, check_secrets=False, over=found)

    async def mark(self, path: str, change: Callable[[Any], Any]) -> None:
        """Rewrites a shared pr-watch file (``reviews.json``, ``builds.json``) through
        ``change``, in place of the version it read; nothing when it is missing, unreadable
        or unchanged."""
        async with self._write_lock:
            await self._mark(path, change)

    async def _mark(self, path: str, change: Callable[[Any], Any]) -> None:
        for attempt in (1, 2):
            found = await self.writer.version(path)
            if found is None:
                return
            try:
                data = json.loads(found.text)
            except ValueError:
                return
            changed = change(data)
            if changed is None or changed == data:
                return
            try:
                await self.writer.put(
                    path, _dump(_scrubbed(changed)), "update", check_secrets=False, over=found
                )
                return
            except WriteConflict:
                if attempt == 2:
                    raise

    async def requeue(self, url: str, change: Callable[[Any], Any]) -> None:
        """A run re-run on GitHub: its row of ``builds.json`` through ``change`` first, then
        the steps kept for it removed (a re-run keeps the run's URL: they are those of the
        attempt before). Each is only logged when it fails: the re-run stands."""
        steps = steps_path(url)
        async with self._write_lock:
            try:
                await self._mark(f"{WATCH}/builds.json", change)
            except Exception as exc:
                log.warning("Hub: %s rerun, but builds.json was not updated: %r", url, exc)
            try:
                found = await self.writer.version(steps)
                if found is not None:
                    await self.writer.delete(steps, over=found)
            except Exception as exc:
                log.warning("Hub: %s rerun, but its old steps stay: %r", url, exc)


# --- The PR and run objects (API §7.1) --------------------------------------------------------
#
# The routes answer with the item as GET /dev shows it: hub_dev.open_dev wires that view in
# through ``app.state.hub_pr_view`` and ``app.state.hub_build_view``. The views below follow
# the same rules from the record alone, for when it fails or is not wired.


_COMMENT = re.compile(
    r"new comment by (?P<author>.+?)(?P<bot> \(bot\))?(?: on (?P<file>\S+))?: (?P<text>.*)", re.S
)
_STATUSES = r"(?:open|active|draft|merged|completed|closed|abandoned|None)"


def change_of(line: str) -> dict[str, Any]:
    """One unread line as a Change (API §7.1); third-party text stays plain data."""
    change: dict[str, Any] = {"kind": "check", "text": line, "author": None, "bot": False}
    change.update(file=None, excerpt=None)
    if match := _COMMENT.fullmatch(line):
        change.update(
            kind="comment",
            author=match["author"],
            bot=bool(match["bot"]),
            file=match["file"],
            excerpt=" ".join(match["text"].split())[:EXCERPT],
        )
    elif " voted " in line or "'s vote (" in line:
        change["kind"] = "vote"
        change["author"] = (
            line.split(" voted ")[0] if " voted " in line else line.split("'s vote")[0]
        )
    elif "merge conflicts" in line:
        change["kind"] = "conflict"
    elif line.startswith("CI green"):
        change["kind"] = "ci_green"
    elif re.fullmatch(rf"{_STATUSES} -> {_STATUSES}", line):
        change["kind"] = "status"
    return change


def acked(url: str, alert: dict[str, Any], acks: dict[str, Any], today: str) -> dict | None:
    """The user's ack of this alert while it holds (pr-watch's ``ack_of``)."""
    ack = acks.get(url) if isinstance(acks, dict) else None
    if not isinstance(ack, dict) or not _strings(ack, "until", "note"):
        return None
    if ack.get("until") and today > ack["until"]:
        return None
    was = ack.get("alert")
    was = was if isinstance(was, dict) else {}
    same = (was.get("waiting"), was.get("conflicts")) == (alert["waiting"], alert["conflicts"])
    if not (same and set(alert["comments"]) <= _names(was.get("comments"))):
        return None
    return {
        "until": ack.get("until") or None,
        "note": ack.get("note") or "",
        "at": instant(ack.get("at")),
    }


def pr_view(
    cached: CachedFile,
    acks: dict[str, Any],
    actions: bool,
    today: str,
    pro_kinds: Iterable[str] = (),
    me: str = "",
    confidential: Mapping[str, Iterable[str]] | None = None,
) -> dict:
    entry = cached.data
    seen = entry.get("seen") or {}
    url = entry["url"]
    match = re.search(r"/(?P<repo>[^/]+)/(?:pull|pullrequest)/(?P<n>\d+)$", url)
    host = host_of(url)
    waiting = waiting_for(seen)
    code = waiting_code(waiting)
    unread = [] if entry.get("parked") else list(entry.get("unread") or [])
    changes = [change_of(line) for line in unread]
    alert = {
        "waiting": waiting,
        "conflicts": bool(seen.get("conflicts")),
        "comments": sorted(line for line in unread if line.startswith("new comment")),
    }
    ack = acked(url, alert, acks, today)
    reviewed = bool(entry.get("reviewed"))
    needs = hub_prs.asks_user(entry, code, alert["conflicts"], changes, me)
    attention = needs and not entry.get("parked") and ack is None and not reviewed
    can_merge = code == "merge" and not alert["conflicts"]
    can_act = actions and host == "github"
    checks = seen.get("checks") or {}
    ci = ci_summary(checks)
    parked = entry.get("parked")
    if attention:
        tone = "attention"
    elif code in FINAL or parked:
        tone = "quiet"
    elif can_merge or reviewed:
        tone = "ok"
    else:
        tone = "pending"
    return {
        "id": cached.id,
        "space": space_of("pr", entry, (), pro_kinds=pro_kinds, **(confidential or {})),
        "host": host or "github",
        "url": url,
        "repo": match["repo"] if match else "",
        "number": int(match["n"]) if match else 0,
        "title": seen.get("title") or "",
        "description": (seen.get("description") or "")[:DESCRIPTION],
        "status": seen.get("status") or "open",
        "source": seen.get("source") or "",
        "target": seen.get("target") or "",
        "after": None,
        "conflicts": alert["conflicts"],
        "waiting": waiting,
        "waiting_code": code,
        "waiting_for": None,
        "ci": ci,
        "ci_state": "none" if ci == "no CI" else ci.split(" ")[1],
        "checks": [
            {
                "name": name,
                "state": check.get("state"),
                "required": check.get("required") is not False,
                "link": check.get("link"),
                "can_rerun": can_act and check.get("state") in FAILED and can_rerun(check),
            }
            for name, check in sorted(
                checks.items(), key=lambda c: (c[1].get("required") is False, c[0].lower())
            )
        ],
        "votes": [{"reviewer": r, "vote": v} for r, v in (seen.get("votes") or {}).items()],
        "changes": changes,
        "unread": len(unread),
        "note": entry.get("note") or None,
        "auto": entry.get("auto") or None,
        "reviewed": reviewed,
        "parked": {"at": instant(parked), "why": entry.get("parkedWhy") or ""} if parked else None,
        "ack": ack,
        "attention": attention,
        "tone": tone,
        "can_merge": can_merge,
        "host_actions": can_act,
        "updated": instant(seen.get("updated")),
        "checked": instant(entry.get("checked")),
    }


def build_view(
    row: dict[str, Any],
    has_steps: bool,
    pro_kinds: Iterable[str] = (),
    confidential: Mapping[str, Iterable[str]] | None = None,
) -> dict:
    status = row.get("status") or "failed"
    attention = status == "failed" and not row.get("stale")
    return {
        "id": build_id(row["url"]),
        "space": space_of("build", row, (), pro_kinds=pro_kinds, **(confidential or {})),
        "host": host_of(row["url"]) or "github",
        "url": row["url"],
        "repo": row.get("repo") or "",
        "pipeline": row.get("pipeline") or "",
        "number": str(row.get("number") or ""),
        "branch": row.get("branch") or "",
        "status": status,
        "requested_by": row.get("requestedBy") or "",
        "trigger": row.get("trigger") or "push",
        "commit": row.get("commit") or "",
        "queued": instant(row.get("queued")),
        "started": instant(row.get("started")),
        "ended": instant(row.get("ended")),
        "stale": bool(row.get("stale")),
        "ack": None,
        "attention": attention,
        "tone": "attention"
        if attention
        else "pending"
        if status in ("queued", "running")
        else "ok",
        "has_steps": has_steps,
    }


# --- Routes ----------------------------------------------------------------------------------

router = APIRouter(prefix=ROUTE, include_in_schema=False)


def github_of(request: Request) -> HubGitHub:
    found: HubGitHub | None = getattr(request.app.state, "hub_github", None)
    if found is None:
        raise not_found("No notes repository is set up for the hub.")
    return found


def _today(request: Request, github: HubGitHub) -> str:
    """The user's day, which an ack's ``until`` counts in."""
    zone = getattr(getattr(request.app.state, "settings", None), "timezone", None)
    try:
        where = ZoneInfo(zone) if isinstance(zone, str) else UTC
    except (KeyError, ValueError):
        where = UTC
    return github.now().astimezone(where).strftime("%Y-%m-%d")


def _present_pr(request: Request, github: HubGitHub, path: str, fallback: CachedFile) -> dict:
    """The PR once an action is done on GitHub. The action stands, so no view failure may
    hide it: ``fallback``, the record as the route knew it, is shown when nothing better
    can be."""
    custom = getattr(request.app.state, "hub_pr_view", None)
    cached = github.cache.file(path)
    if custom is not None and cached is not None:
        try:
            return custom(request, path)
        except Exception:
            log.exception("Hub: the PR view of %s failed after the action", path)
    acks_file = github.cache.file(f"{WATCH}/acks.json")
    acks = acks_file.data if acks_file and isinstance(acks_file.data, dict) else {}
    kinds = _pro_kinds(request)
    for candidate in (cached, fallback):
        if candidate is None or not is_record(candidate):
            continue
        try:
            today = _today(request, github)
            return pr_view(
                candidate,
                acks,
                github.actions,
                today,
                kinds,
                github.host.login,
                _confidential(request),
            )
        except Exception:
            log.exception("Hub: the PR view of %s failed after the action", candidate.path)
    raise not_found("This PR is no longer tracked.")


def _present_build(request: Request, github: HubGitHub, row: dict[str, Any]) -> dict:
    custom = getattr(request.app.state, "hub_build_view", None)
    if custom is not None:
        try:
            return custom(request, row)
        except Exception:
            log.exception("Hub: the run view of %s failed after the rerun", row["url"])
    has_steps = github.cache.file(steps_path(row["url"])) is not None
    return build_view(row, has_steps, _pro_kinds(request), _confidential(request))


def _pro_kinds(request: Request) -> list[str]:
    """The kinds the user made Pro (API §3), for the views made from a record alone."""
    space = getattr(request.app.state, "hub_space", None)
    return space.pro_kinds() if space is not None else []


def _confidential(request: Request) -> dict[str, list[str]]:
    """The confidential hosts, repositories and computers (API §3)."""
    space = getattr(request.app.state, "hub_space", None)
    return space.confidential() if space is not None else {}


def _check_id(item_id: str) -> None:
    if not _ID.fullmatch(item_id) or item_id.strip(".") == "":
        raise not_found("No such PR.")


def _tracked(github: HubGitHub, pr_id: str) -> CachedFile | None:
    cached = github.cache.file(f"{WATCH}/{pr_id}.json")
    return cached if cached is not None and is_record(cached) else None


def _reviews(github: HubGitHub) -> list[dict[str, Any]]:
    cached = github.cache.file(f"{WATCH}/reviews.json")
    rows = cached.data.get("reviews") if cached and isinstance(cached.data, dict) else None
    return (
        [r for r in rows if isinstance(r, dict) and isinstance(r.get("url"), str)] if rows else []
    )


def _ready_to_act(github: HubGitHub, url: str) -> PullRef:
    """The order of API §7.3: an Azure DevOps item is unreachable whatever the setting, then
    the setting, then a URL the hub can turn into an API call."""
    if host_of(url) == "ado":
        raise HubError(409, "host_unreachable", ADO_UNREACHABLE)
    if not github.actions:
        raise HubError(503, "disabled", "Host actions are off (HUB_GITHUB_ACTIONS).")
    ref = pull_ref(url)
    if ref is None:
        raise HubError(409, "host_unreachable", "Not a GitHub pull request the hub can reach.")
    return ref


def _host_error(exc: HostDown | HostRefused) -> HubError:
    if isinstance(exc, HostDown):
        return HubError(502, "upstream", str(exc))
    return HubError(409, "host_refused", str(exc))


async def _after_action(
    github: HubGitHub,
    path: str,
    ref: PullRef,
    *,
    extra: dict[str, Any] | None = None,
    create: dict[str, Any] | None = None,
    own_vote: str | None = None,
) -> str:
    """The record brought up to date once the action is done; the action stands even when
    this fails, so a failure is only logged. ``own_vote``: the vote just cast, no news."""
    try:
        ignore, bots = await github.ignored()
        me = await github.host.me()
        quiet = frozenset({f"{me} voted {own_vote}"} if me and own_vote else ())
        rev: str | None = None
        for attempt in (1, 2):
            since = github.asked(path, rev)
            now = await github.host.snapshot(ref)
            try:
                found = await github.record(path, now, ignore, bots, extra, create, quiet, since)
                return found or path
            except StaleSnapshot as exc:
                # The record was written while GitHub was asked: ask again, over that version.
                if attempt == 2:
                    raise
                rev = exc.sha
        return path
    except Exception as exc:
        level = logging.WARNING if isinstance(exc, _EXPECTED) else logging.ERROR
        log.log(level, "Hub: %s done, but its record was not updated: %r", ref.label, exc)
        if extra and create is None:
            try:
                await github.mark(
                    path, lambda data: {**data, **extra} if isinstance(data, dict) else None
                )
            except Exception as again:
                log.warning("Hub: %s record not marked either: %r", ref.label, again)
        return path


_EXPECTED = (HostDown, HostRefused, ToolError, StaleSnapshot)


def _with(cached: CachedFile, **changes: Any) -> CachedFile:
    entry = {**cached.data, **changes}
    return CachedFile(cached.path, cached.rev, _dump(entry))


@router.post("/dev/prs/{pr_id}/approve")
async def approve(pr_id: str, request: Request, me: AppDevice) -> Response:
    github = github_of(request)
    await read_json(request)
    _check_id(pr_id)
    tracked = _tracked(github, pr_id)
    row: dict[str, Any] | None = None
    if tracked is not None:
        url, path, create = tracked.data["url"], tracked.path, None
    else:
        rows = [r for r in _reviews(github) if review_id(r["url"]) == pr_id]
        if not rows:
            raise not_found("No such PR or review request.")
        if len({r["url"] for r in rows}) > 1:
            # owner-repo-number is ambiguous with dashes: never approve a guess.
            raise not_found("Several review requests have this id: approve it on GitHub.")
        row = rows[0]
        url, path = row["url"], f"{WATCH}/{record_name(row['url'])}"
        create = {"url": url, "note": "", "added": stamp(github.now())}
    ref = _ready_to_act(github, url)
    try:
        await github.host.approve(ref)
    except (HostDown, HostRefused) as exc:
        raise _host_error(exc) from exc
    log.info("Hub: %s approved on GitHub from device %s", ref.label, me.id)
    path = await _after_action(
        github, path, ref, extra={"reviewed": True}, create=create, own_vote="approved"
    )

    def without(data: Any) -> Any:
        if not isinstance(data, dict) or not isinstance(data.get("reviews"), list):
            return None
        rows = [r for r in data["reviews"] if not (isinstance(r, dict) and r.get("url") == url)]
        return {**data, "reviews": rows}

    try:
        await github.mark(f"{WATCH}/reviews.json", without)
    except Exception as exc:
        log.warning("Hub: %s approved, but reviews.json still lists it: %r", ref.label, exc)
    if github.on_approved is not None:
        github.on_approved(url)
    if tracked is not None:
        fallback = _with(tracked, reviewed=True)
    else:
        # The new record may not have been written: the PR as the review request knew it.
        title = row.get("title") if row is not None else None
        seen = {
            "title": title if isinstance(title, str) else "",
            "status": "open",
            "votes": {},
            "comments": {},
        }
        entry = {**(create or {}), "reviewed": True, "checked": stamp(github.now()), "seen": seen}
        fallback = CachedFile(path, None, _dump(entry))
    return respond(request, {"pr": _present_pr(request, github, path, fallback)})


@router.post("/dev/prs/{pr_id}/merge")
async def merge(pr_id: str, request: Request, me: AppDevice) -> Response:
    github = github_of(request)
    body = await read_json(request)
    _check_id(pr_id)
    tracked = _tracked(github, pr_id)
    if tracked is None:
        raise not_found("No such PR.")
    ref = _ready_to_act(github, tracked.data["url"])
    method = body.get("method")
    if method is not None and method not in METHODS:
        raise invalid("method", f"method must be one of: {', '.join(METHODS)}.")
    try:
        # As GitHub shows it now, and only the head looked at: a token that may bypass branch
        # protection must not merge failing CI or commits pushed since.
        now, head = await github.host.look(ref, whole=True)
        status = now.get("status")
        if status in FINAL:
            # Merged a moment ago (a retry, or on github.com): the record moves to done/.
            path = await _after_action(github, tracked.path, ref)
            if status != "merged":
                raise HubError(409, "host_refused", f"Already {status} on GitHub: not merged.")
            log.info("Hub: %s was already merged on GitHub (device %s)", ref.label, me.id)
            fallback = _with(tracked, seen={**tracked.data["seen"], "status": status})
            return respond(request, {"pr": _present_pr(request, github, path, fallback)})
        waiting = waiting_for(now)
        if waiting_code(waiting) != "merge" or now.get("conflicts"):
            raise HostRefused(409, f"Not ready to merge: GitHub shows it waiting for {waiting}.")
        used = await github.host.merge(ref, method, head)
    except (HostDown, HostRefused) as exc:
        raise _host_error(exc) from exc
    log.info("Hub: %s merged (%s) on GitHub from device %s", ref.label, used, me.id)
    # The user's own merge is no news (no push, nothing unread).
    path = await _after_action(github, tracked.path, ref, extra={ENDED_BY_USER: True})
    fallback = _with(tracked, seen={**tracked.data["seen"], "status": "merged"})
    return respond(request, {"pr": _present_pr(request, github, path, fallback)})


@router.post("/dev/prs/{pr_id}/checks/rerun")
async def rerun_check(pr_id: str, request: Request, me: AppDevice) -> Response:
    github = github_of(request)
    body = await read_json(request)
    _check_id(pr_id)
    tracked = _tracked(github, pr_id)
    if tracked is None:
        raise not_found("No such PR.")
    ref = _ready_to_act(github, tracked.data["url"])
    name = body.get("name")
    if not isinstance(name, str) or not name.strip():
        raise invalid("name", "name is the check to run again.")
    try:
        seen, head = await github.host.look(ref)
        check = seen["checks"].get(name)
        if check is None:
            raise invalid("name", f"No check named {name!r} on this PR now.")
        if not can_rerun(check):
            raise invalid("name", "A commit status is set by an outside service: rerun it there.")
        if check.get("state") not in FAILED:
            raise invalid("name", f"The check {name!r} has not failed: nothing to run again.")
        await github.host.rerun_check(ref, check, head)
    except (HostDown, HostRefused) as exc:
        raise _host_error(exc) from exc
    log.info("Hub: check %r of %s rerun on GitHub from device %s", name, ref.label, me.id)
    path = await _after_action(github, tracked.path, ref)
    return respond(request, {"pr": _present_pr(request, github, path, tracked)}, 202)


def _builds(github: HubGitHub) -> list[dict[str, Any]]:
    cached = github.cache.file(f"{WATCH}/builds.json")
    rows = cached.data.get("builds") if cached and isinstance(cached.data, dict) else None
    return (
        [r for r in rows if isinstance(r, dict) and isinstance(r.get("url"), str)] if rows else []
    )


@router.post("/dev/builds/{build}/rerun")
async def rerun_build(build: str, request: Request, me: AppDevice) -> Response:
    github = github_of(request)
    await read_json(request)
    if not _BUILD_ID.fullmatch(build):
        raise not_found("No such run.")
    row = next((r for r in _builds(github) if build_id(r["url"]) == build), None)
    if row is None:
        raise not_found("No such run.")
    url = row["url"]
    if host_of(url) == "ado":
        raise HubError(409, "host_unreachable", ADO_UNREACHABLE)
    if not github.actions:
        raise HubError(503, "disabled", "Host actions are off (HUB_GITHUB_ACTIONS).")
    ref = run_ref(url)
    if ref is None:
        raise HubError(409, "host_unreachable", "Not a GitHub Actions run the hub can reach.")
    try:
        await github.host.rerun_run(ref)
    except (HostDown, HostRefused) as exc:
        raise _host_error(exc) from exc
    log.info("Hub: run %s of %s/%s rerun from device %s", ref.run, ref.owner, ref.repo, me.id)
    # `requeued` lets the dev view keep this row over an older snapshot that lists the run.
    requeued_at = github.now().astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    queued = {
        **row,
        "status": "queued",
        "started": "",
        "ended": "",
        "stale": False,
        "requeued": requeued_at,
    }

    def requeued(data: Any) -> Any:
        if not isinstance(data, dict) or not isinstance(data.get("builds"), list):
            return None
        rows = [
            queued if isinstance(r, dict) and r.get("url") == url else r for r in data["builds"]
        ]
        return {**data, "builds": rows}

    await github.requeue(url, requeued)
    return respond(request, {"build": _present_build(request, github, queued)}, 202)


def github_source(request: Request) -> dict[str, Any] | None:
    """The server's own ``sources.github`` entry, for a route's ``sources``; the route keeps
    the newer of it and the computers' share (API §4)."""
    found: HubGitHub | None = getattr(request.app.state, "hub_github", None)
    return found.freshness() if found is not None else None


def newest(*entries: dict[str, Any] | None) -> dict[str, Any] | None:
    """Of several ``sources.github`` entries, the one refreshed last."""
    known = [e for e in entries if e is not None]
    dated = [(moment, e) for e in known if (moment := _moment(e.get("refreshed_at")))]
    if not dated:
        return known[0] if known else None
    return max(dated, key=lambda pair: pair[0])[1]


def open_github(
    app: FastAPI,
    http: httpx.AsyncClient,
    token: str | None,
    cache: HubCache | None,
    writer: NotesRepo | None,
    hub_dir: str,
    actions: bool,
) -> HubGitHub | None:
    """The hub's GitHub, on with the hub's cache (notes repository, token, git-crypt key)."""
    app.state.hub_github = None
    if cache is None or writer is None or not token:
        return None
    github = HubGitHub(GitHubHost(http, token), cache, writer, Path(hub_dir) / STATE_FILE, actions)
    github.load()
    app.state.hub_github = github
    # POST /refresh asks GitHub live through it (hub_cache.refreshers).
    refreshers = getattr(app.state, "hub_refreshers", None)
    app.state.hub_refreshers = {**(refreshers or {}), "github": github}
    return github
