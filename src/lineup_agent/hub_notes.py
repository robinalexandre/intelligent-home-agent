"""The hub's reminders, handoffs and assistant tasks (docs/hub-api.md §6): the notes of
``NOTES_REPO``, served from the hub's copy (``hub_cache``) and written through its
``NotesRepo``, in the formats the reminders and handoff skills and the task runner read.

Every write is made against the file as GitHub has it at that moment. ``If-Match`` names
the version the app showed; when the file is another one, the answer is ``412`` with the
item as it is now. A write that loses a race on GitHub is tried once more from the new
version before it answers ``412``.

With ``HUB_SIGNING`` the hub has its own handoff key (``hub_signing``): a note written here
with ``run`` is signed, so the computer it is for runs it by itself once that computer
trusts the key; an open note is launched on a computer (``/launch``); a run the hub signed
that came back is answered, run again with another scope, repo or branch, or copied for
another repo, each signed again. The hub never signs again a note it did not sign as it is
now. Without it, no note written here runs by itself and ``launchable`` is always false.
A plain note may be copied for another repo, and a note whose coding job came back runs
again with another scope, repo or branch (``hub_assistant``): neither needs a signature.
"""

from __future__ import annotations

import contextlib
import logging
import re
import time
from collections.abc import Awaitable, Callable, Iterator, Mapping
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request, Response

from lineup_agent.hub import (
    APP_AUTHOR,
    ROUTE,
    AppDevice,
    HubError,
    bad_request,
    changed_elsewhere,
    choice_field,
    folded,
    idempotent,
    if_match,
    invalid,
    no_content,
    not_found,
    read_json,
    respond,
    visible,
)
from lineup_agent.hub_cache import CachedFile, HubCache, cache_of, notes_source
from lineup_agent.hub_signing import (
    RESCOPABLE,
    SIGNER,
    AmbiguousNote,
    HandoffKey,
    NotRescopable,
    continued_note,
    publish_key,
    rescoped_note,
    signed_note,
    starts_over,
)
from lineup_agent.hub_space import (
    SpaceScope,
    group_key,
    in_scope,
    space_field,
    space_settings,
)
from lineup_agent.hub_store import Device
from lineup_agent.i18n import strings
from lineup_agent.tools.assistant_notes import (
    HoldsSecret,
    NoFreeName,
    NoFrontMatter,
    RepoFile,
    StaleFile,
    front_matter,
    has_front_matter,
    holds_secret,
    redact,
    with_body,
    with_field,
    with_reply,
    without_field,
)
from lineup_agent.tools.assistant_reminders import DEFAULT_AT, is_due, parse, runs_on
from lineup_agent.tools.base import ToolError

log = logging.getLogger(__name__)

PAST = "past"
DONE = "done"
# A request that one computer allow self-running handoffs (hub_handoff_trust.py).
TRUST_REQUEST = "trust-request"
# Closed reminders, done handoffs and past tasks are shown this long, as the skills keep them.
PAST_DAYS = 60
# How far ahead the next time of a repeating one is looked for.
HORIZON_DAYS = 400
WRITE_ATTEMPTS = 2
TITLE_LIMIT = 200
GROUP_LIMIT = 80
DETAILS_LIMIT = 4000
SECTION_LIMIT = 6000
HANDOFF_BODY_LIMIT = 20000
REPLY_LIMIT = 6000
BRANCH_LIMIT = 200
MAX_TIMES = 12
STAMP = "%Y-%m-%d %H:%M"
HANDOFF_KEYS = (
    "from",
    "date",
    "repo",
    "branch",
    "for",
    "run",
    "scope",
    "status",
    "run_by",
    "started",
    "ended",
    "closed",
)
# A run note in one of these states came back and waits for the person who reads it; only
# then does it take a reply (API §6.2).
CAME_BACK = frozenset({"done", "needs-you", "failed"})
SCOPES = ("read", "review", "edit", "push", "ops")
# The coding job a handoff was sent to (POST /handoffs/{id}/assistant), and the statuses
# that job gives a note when it waits for the user.
ASSISTANT_JOB = "assistant_job"
JOB_WAITS = frozenset({"needs-you", "failed"})
# Set on a finished review the hub closed by itself (hub_reviews.py): ``yes``; ``no`` on one
# the user restored, which is never closed by itself again.
AUTO_CLOSED = "auto_closed"
YES = frozenset({"yes", "true"})
NO = frozenset({"no", "false"})
# Anchored with \A and \Z: `$` would also accept a trailing newline. ASCII: `\d` would also
# take other scripts' digits, which the skills' shell scripts cannot read.
NOTE_ID = re.compile(r"\A\w[\w.-]{0,120}\Z")
DAY = re.compile(r"\A\d{4}-\d{2}-\d{2}\Z", re.ASCII)
MOMENT = re.compile(r"\A\d{4}-\d{2}-\d{2}( \d{2}:\d{2})?\Z", re.ASCII)
_WEEKDAY = r"(mon|tue|wed|thu|fri|sat|sun)[a-z]*"
EVERY = re.compile(
    rf"\A(day|daily|weekdays?|month|monthly|\d+\s*days?|{_WEEKDAY}(\s*,\s*{_WEEKDAY})*)\Z",
    re.ASCII,
)
REPO = re.compile(r"\A[\w.-]+/[\w.-]+\Z")
# A branch git takes plainly: no option, no range, no space.
BRANCH = re.compile(r"\A(?!-)(?!.*\.\.)[\w./-]{1,200}\Z")
# What a run or a job wrote on a note; a copy carries none of it.
RUN_FIELDS = ("status", "run_by", "started", "ended", "session", "closed", "canceled")
_CLOCK = re.compile(r"\A([01][0-9]|2[0-3]):[0-5][0-9]\Z")
_INTERVAL = re.compile(r"\A([0-9]+)\s*days?\Z", re.ASCII)
_MACHINE = re.compile(r"\A[a-z0-9][a-z0-9._-]{0,39}\Z")
# A run set for later, as the handoff runner reads one: local time.
_RUN_AT = re.compile(r"\A[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}\Z")
# The pull request links a review run posts on: GitHub's and Azure DevOps'.
_PR_LINK = re.compile(
    r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/pull/[0-9]+"
    r"|https://(?:dev\.azure\.com/[A-Za-z0-9._-]+|[A-Za-z0-9._-]+\.visualstudio\.com)"
    r"/[A-Za-z0-9._%-]+/_git/[A-Za-z0-9._%-]+/pullrequest/[0-9]+"
)
# A CI run's own link: a GitHub Actions run or job, an Azure DevOps build's results. No
# name made only of dots, which a browser would resolve to another repo.
_RUN_LINK = re.compile(
    r"https://github\.com/(?!\.+/)[A-Za-z0-9_.-]+/(?!\.+/)[A-Za-z0-9_.-]+"
    r"/actions/runs/[0-9]+(?:/job/[0-9]+|/attempts/[0-9]+)?"
    r"|https://(?:dev\.azure\.com/(?!\.+/)[A-Za-z0-9._-]+|[A-Za-z0-9._-]+\.visualstudio\.com)"
    r"/(?!\.+/)[A-Za-z0-9._%-]+/_build/results\?buildId=[0-9]+(?:&view=[A-Za-z0-9_.-]+)?"
)
_URL_PART = re.compile(r"\A[A-Za-z0-9._~%=&/-]*\Z")
URL_HOSTS = ("github.com", "dev.azure.com")

SpaceRule = Callable[[str, Mapping[str, Any]], str]

router = APIRouter(prefix=ROUTE, include_in_schema=False)


def current_time(zone: ZoneInfo) -> datetime:
    """Now in the server's zone; the tests set the clock here."""
    return datetime.now(zone)


# --- Form fields -------------------------------------------------------------------------


class NoteInvalid(ValueError):
    """What a form sent cannot be written; ``field`` names the culprit when there is one."""

    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(message)
        self.field = field


def line(body: dict[str, Any], key: str, limit: int, required: bool = False) -> str:
    """A one-line text field, folded (API §1); ``""`` when absent."""
    value = body.get(key)
    if value is not None and not isinstance(value, str):
        raise NoteInvalid(f"{key} must be text.", key)
    text = folded(value or "")
    if required and not text:
        raise NoteInvalid(f"{key} is required.", key)
    if len(text) > limit:
        raise NoteInvalid(f"{key} is too long (at most {limit} characters).", key)
    return text


def checked(value: str, pattern: re.Pattern[str], message: str, field: str | None = None) -> str:
    """``value`` when it is empty or matches the whole of ``pattern``."""
    if value and not pattern.fullmatch(value):
        raise NoteInvalid(message, field)
    return value


def is_note_id(value: str) -> bool:
    """A note's file stem, never a path."""
    return bool(NOTE_ID.fullmatch(value))


def reminder_fields(body: dict[str, Any]) -> dict[str, str]:
    """The front-matter fields a reminder form sets, checked by shape; ``""`` for those
    left out. ``reminder_form`` checks the dates themselves."""
    return {
        "title": line(body, "title", TITLE_LIMIT, required=True),
        "on": checked(
            line(body, "on", 16, required=True),
            MOMENT,
            'on must be "YYYY-MM-DD" or "YYYY-MM-DD HH:MM".',
            "on",
        ),
        "until": checked(line(body, "until", 16), DAY, 'until must be "YYYY-MM-DD".', "until"),
        "every": checked(
            line(body, "every", 60).lower(),
            EVERY,
            'every is "day", "weekday", "month", "3 days" or week days ("monday, thursday").',
            "every",
        ),
        "group": line(body, "group", GROUP_LIMIT),
    }


def reminder_note(
    title: str,
    start: str,
    details: str,
    stamp: datetime,
    *,
    until: str | None = None,
    every: str | None = None,
    group: str | None = None,
) -> str:
    """A reminder in the reminders skill's format."""
    head = front_matter(
        {
            "title": title,
            "on": start,
            "until": until,
            "every": every,
            "group": group,
            "created": stamp.strftime(STAMP),
        }
    )
    return f"{head}\n{details}\n"


def handoff_note(
    title: str,
    sections: dict[str, str | None],
    stamp: datetime,
    *,
    author: str,
    repo: str | None = None,
    branch: str | None = None,
) -> str:
    """A handoff in the handoff skill's format, its sections in the order given."""
    body = "\n".join(f"## {name}\n\n{value.strip()}\n" for name, value in sections.items() if value)
    head = front_matter(
        {
            "title": title,
            "from": author,
            "date": stamp.strftime(STAMP),
            "repo": repo or "none",
            "branch": branch or "none",
        }
    )
    return f"{head}\n{body}"


def safe_url(value: Any) -> str | None:
    """An https link to GitHub or Azure DevOps, with nothing hidden in it: rebuilt from its
    host, a path and a query of plain URL characters only, and no fragment."""
    if not isinstance(value, str) or len(value) > 500 or folded(value) != value or " " in value:
        return None
    try:
        parts = urlsplit(value)
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or parts.username or parts.password or parts.port:
        return None
    if host not in URL_HOSTS and not host.endswith(".visualstudio.com"):
        return None
    if "#" in value or not _URL_PART.fullmatch(parts.path) or not _URL_PART.fullmatch(parts.query):
        return None
    query = f"?{parts.query}" if parts.query else ""
    return f"https://{host}{parts.path}{query}"


def pr_link(url: Any) -> str | None:
    """A pull request's own link: GitHub's ``/owner/name/pull/N`` or Azure DevOps'
    ``/project/_git/repo/pullrequest/N``."""
    url = safe_url(url)
    if url is None:
        return None
    return url if _PR_LINK.fullmatch(url) else None


# --- Schedules (the reminders skill's format) ----------------------------------------------


def _field(meta: dict[str, str], key: str) -> str | None:
    """A front-matter value; the skills write ``none`` for an empty one."""
    value = meta.get(key, "").strip()
    return value if value and value.lower() != "none" else None


def _run_times(meta: dict[str, str]) -> list[str]:
    """When a repeating one comes each of its days: each of ``times``, else ``on``'s time,
    else 09:00."""
    listed = sorted({t.strip() for t in meta.get("times", "").split(",") if t.strip()})
    on = meta.get("on", "")
    return listed or [on[11:16] if len(on) > 10 else DEFAULT_AT]


def next_time(meta: dict[str, str], now: datetime) -> str | None:
    """``YYYY-MM-DD HH:MM`` a repeating one comes next after ``now``: on the days ``every``
    names, every N days from ``on``, or each month on ``on``'s day (the last day of a
    shorter month), at each of its times, skipping the day it was done; None for a one-off
    and for one that never comes again before its ``until``."""
    every = " ".join(meta.get("every", "").lower().split())
    if not every:
        return None
    on = meta.get("on", "")
    try:
        start = date.fromisoformat(on[:10]) if on else None
    except ValueError:
        return None
    interval = _INTERVAL.fullmatch(every)
    if interval and int(interval.group(1)) == 0:
        return None
    today, clock = now.date(), now.strftime("%H:%M")
    until = meta.get("until", "").strip()
    done = meta.get("done", "").strip()
    first = max(today, start) if start else today
    times = _run_times(meta)
    for offset in range(HORIZON_DAYS):
        day = first + timedelta(days=offset)
        if until and day.isoformat() > until:
            return None
        if day.isoformat() == done or not runs_on(every, start, day):
            continue
        for at in times:
            if day > today or at > clock:
                return f"{day.isoformat()} {at}"
    return None


def schedule_state(meta: dict[str, str], now: datetime) -> tuple[str, str | None]:
    """``due``, ``later`` or ``expired`` (past its last day, or never coming again), and the
    next time a repeating one comes."""
    today = now.date().isoformat()
    until = meta.get("until", "").strip()
    upcoming = next_time(meta, now)
    if until and until < today:
        return "expired", None
    if is_due(meta, now):
        return "due", upcoming
    if meta.get("every"):
        return ("later", upcoming) if upcoming else ("expired", None)
    if until and meta.get("on", "")[:10] > until:
        return "expired", None
    return "later", None


def _recent(meta: dict[str, str], note_id: str, today: date) -> bool:
    """A closed one still shown: closed in the last ``PAST_DAYS`` days (its file name's date
    when it has no ``closed``)."""
    stamp = (meta.get("closed") or note_id)[:10]
    try:
        return date.fromisoformat(stamp) >= today - timedelta(days=PAST_DAYS)
    except ValueError:
        return True


def _notes(cache: HubCache, folder: str) -> list[CachedFile]:
    return [f for f in cache.folder(folder) if f.path.endswith(".md")]


def _times_shown(meta: dict[str, str]) -> list[str] | None:
    listed = [t.strip() for t in meta.get("times", "").split(",") if t.strip()]
    return listed or None


# --- Reminders (API §6.1) ----------------------------------------------------------------


def reminder_item(
    cached: CachedFile, now: datetime, space: SpaceRule, past: bool = False
) -> dict[str, Any]:
    meta, body = cached.note
    state, upcoming = ("past", None) if past else schedule_state(meta, now)
    return {
        "id": cached.id,
        "rev": cached.rev,
        "space": space("reminder", {**meta, "body": body}),
        "state": state,
        "title": meta.get("title") or cached.id,
        "on": meta.get("on", ""),
        "until": _field(meta, "until"),
        "every": _field(meta, "every"),
        "times": _times_shown(meta),
        "next": upcoming,
        "done": _field(meta, "done"),
        "closed": _field(meta, "closed"),
        "group": _field(meta, "group"),
        "where": _field(meta, "where"),
        "machine": _field(meta, "machine"),
        "editable": bool(meta) and has_front_matter(cached.text),
        "details": shown_details(meta, body),
    }


def shown_details(meta: dict[str, str], body: str) -> str:
    """A reminder's details; a body that only repeats the title (what the server writes
    for a reminder made without details, since the skill needs a body) is none."""
    title = (meta.get("title") or "").strip()
    return "" if title and body.strip() == title else body


_RANK = {"due": 0, "later": 1, "expired": 2}


def reminders_of(
    cache: HubCache, now: datetime, space: SpaceRule, *, include_past: bool = False
) -> list[dict[str, Any]]:
    """Due first, then those to come, then the expired ones, each by ``on`` and title;
    with ``include_past``, the closed ones of the last 60 days, last closed first."""
    shown = [reminder_item(f, now, space) for f in _notes(cache, cache.reminders)]
    shown.sort(key=lambda r: (_RANK[r["state"]], r["on"], r["title"].casefold()))
    if include_past:
        past = [
            reminder_item(f, now, space, past=True)
            for f in _notes(cache, f"{cache.reminders}/{PAST}")
            if _recent(f.note[0], f.id, now.date())
        ]
        past.sort(key=lambda r: r["closed"] or r["id"], reverse=True)
        shown += past
    return shown


def groups_of(reminders: list[dict[str, Any]]) -> list[str]:
    """The groups the open reminders use, each once, for the form's suggestions."""
    groups: dict[str, str] = {}
    for item in reminders:
        if item["state"] != "past" and item["group"]:
            groups.setdefault(group_key(item["group"]), item["group"])
    return sorted(groups.values(), key=str.casefold)


# --- Handoffs (API §6.2) -----------------------------------------------------------------


def who(device: Device) -> str:
    """Who a device is in a note's ``from``: its computer's sync name, ``iphone`` on a
    phone, as the notes it writes say."""
    return device.machine or APP_AUTHOR


def runs_by_itself(meta: dict[str, str]) -> bool:
    """A run note, as the handoff skill tells one: any ``run`` that is not empty, ``none``
    included."""
    return bool(meta.get("run", "").strip())


def finished_review(meta: dict[str, str]) -> bool:
    """A review the hub signed, run on a computer, whose report is in: not asking, not
    failed."""

    def value(key: str) -> str:
        return meta.get(key, "").strip().lower()

    scope = value("scope")
    return (
        runs_by_itself(meta)
        and value("signed_by") == SIGNER
        and value("status") == "done"
        and (scope == "review" or (scope == "read" and value("review") in YES))
    )


def launchable(meta: dict[str, str], text: str) -> bool:
    """A note whose computer and run may still change: a plain one, or one set to run later
    that has not started; never one sent to the assistant's job, which is the job's."""
    if not (meta and has_front_matter(text)) or _field(meta, ASSISTANT_JOB):
        return False
    if not runs_by_itself(meta):
        return True
    run = _field(meta, "run") or ""
    return _RUN_AT.fullmatch(run) is not None and not _field(meta, "status")


def handoff_item(
    cached: CachedFile, reader: str, space: SpaceRule, done: bool = False, signs: bool = False
) -> dict[str, Any]:
    """``reader`` is the requesting device as ``who`` names it: a plain note waits for it
    when another computer (or the phone) wrote it, a run note when it came back. ``signs``:
    this hub signs run notes (``HUB_SIGNING``)."""
    meta, body = cached.note
    fields = {key: _field(meta, key) for key in HANDOFF_KEYS}
    runs = runs_by_itself(meta)
    hub_signed = signs and _field(meta, "signed_by") == SIGNER
    if not done:
        state = "open"
    elif meta.get("canceled", "").strip().lower() == "yes":
        state = "canceled"
    else:
        state = "done"
    editable_note = bool(meta) and has_front_matter(cached.text) and not runs
    if runs:
        waits = fields["status"] in CAME_BACK
    elif _field(meta, ASSISTANT_JOB):
        # The assistant's job works on it: it waits for the user only when the job asked
        # something or failed.
        waits = fields["status"] in JOB_WAITS
    else:
        # A note for one computer waits only there: the other devices cannot pick it up.
        target = fields["for"]
        waits = fields["from"] != reader and (not target or target == reader)
    return {
        "id": cached.id,
        "rev": cached.rev,
        "space": space("handoff", {**meta, "body": body}),
        "state": state,
        "title": meta.get("title") or cached.id,
        **fields,
        # A note that runs by itself is signed where it was written: a change made here
        # would only stop it from running.
        "editable": editable_note,
        # Its computer, and when it runs by itself, may still be chosen here (launch): only
        # on a hub that signs.
        "launchable": state == "open" and signs and launchable(meta, cached.text),
        # Carries a signature; whether the computer it is for trusts it is checked there.
        "signed": bool(_field(meta, "signed_by") and _field(meta, "signature")),
        # Its coding job came back asking or failed, or the run the hub signed came back
        # asking or failed: it may run again with another scope, repo or branch
        # (POST /handoffs/{id}/scope, which checks the hub's signature itself).
        "rescopable": state == "open"
        and (
            (editable_note and bool(_field(meta, ASSISTANT_JOB)) and fields["status"] in JOB_WAITS)
            or (runs and hub_signed and fields["status"] in RESCOPABLE)
        ),
        # A plain note, or a run the hub signed, may be copied for another repo; a review
        # belongs to its pull request.
        "copyable": state == "open"
        and bool(meta)
        and has_front_matter(cached.text)
        and (not runs or hub_signed)
        and fields["scope"] != "review",
        "waits_for_you": state == "open" and waits,
        ASSISTANT_JOB: _field(meta, ASSISTANT_JOB),
        "body": body,
    }


def handoffs_of(
    cache: HubCache,
    reader: str,
    now: datetime,
    space: SpaceRule,
    *,
    include_done: bool = False,
    signs: bool = False,
) -> list[dict[str, Any]]:
    """Newest ``date`` first; with ``include_done``, the notes closed in the last 60 days."""
    shown = [handoff_item(f, reader, space, signs=signs) for f in _notes(cache, cache.handoffs)]
    if include_done:
        shown += [
            handoff_item(f, reader, space, done=True, signs=signs)
            for f in _notes(cache, f"{cache.handoffs}/{DONE}")
            if _recent(f.note[0], f.id, now.date())
        ]
    shown.sort(key=lambda h: h["date"] or h["id"], reverse=True)
    return shown


def repos_of(cache: HubCache) -> list[str]:
    """The repos the notes name, for the form's suggestions."""
    repos: dict[str, str] = {}
    for f in [*_notes(cache, cache.handoffs), *_notes(cache, f"{cache.handoffs}/{DONE}")]:
        repo = _field(f.note[0], "repo")
        if repo and REPO.fullmatch(repo):
            repos.setdefault(repo.casefold(), repo)
    return sorted(repos.values(), key=str.casefold)


# --- Assistant tasks (API §6.3) ----------------------------------------------------------


def _flag(meta: dict[str, str], key: str) -> str:
    return meta.get(key, "").strip().lower()


def _digests(live: list[tuple[CachedFile, str]]) -> tuple[dict[str, int], dict[str, str]]:
    """How many tasks each digest gathers, and the digest each task is folded into (the
    earliest when it shares times with several): a repeating task of the same assistant due
    at one of the digest's times runs first and its findings go into the digest's message,
    unless it says ``digest: no`` or ``fresh: yes`` (tasks.py)."""
    gathers: dict[str, int] = {}
    joins: dict[str, tuple[str, str]] = {}
    for digest, agent in live:
        meta = digest.note[0]
        if _flag(meta, "digest") not in YES:
            continue
        gathers[digest.id] = 0
        times = set(_run_times(meta))
        for task, other_agent in live:
            other = task.note[0]
            if (
                task is digest
                or other_agent != agent
                or _flag(other, "digest") in YES | NO
                or _flag(other, "fresh") in YES
            ):
                continue
            shared = sorted(times.intersection(_run_times(other)))
            if not shared:
                continue
            gathers[digest.id] += 1
            if task.id not in joins or shared[0] < joins[task.id][0]:
                joins[task.id] = (shared[0], digest.id)
    return gathers, {task: digest for task, (_, digest) in joins.items()}


def task_item(
    cached: CachedFile,
    agent: str,
    now: datetime,
    space: SpaceRule,
    past: bool = False,
    gathers: dict[str, int] | None = None,
    folded_into: dict[str, str] | None = None,
) -> dict[str, Any]:
    meta, body = cached.note
    state, upcoming = ("past", None) if past else schedule_state(meta, now)
    on_zone = _field(meta, "on_zone")
    if on_zone and state == "due":
        # It waits for a zone, never for the clock.
        state = "later"
    if state == "expired":
        # Past its last day, it never runs again: shown with the done ones.
        state = "past"
    is_digest = _flag(meta, "digest") in YES
    return {
        "id": cached.id,
        "rev": cached.rev,
        "space": space("task", {**meta, "body": body}),
        "agent": agent,
        "state": state,
        "title": meta.get("title") or cached.id,
        "on": meta.get("on", ""),
        "until": _field(meta, "until"),
        "every": _field(meta, "every"),
        "times": _times_shown(meta),
        # A task that waits for the phone to enter or leave a zone (tasks.py, docs/location.md).
        "on_zone": on_zone,
        "next": upcoming,
        "done": _field(meta, "done"),
        "digest": is_digest,
        "digest_of": (gathers or {}).get(cached.id, 0) if is_digest else None,
        "folded_into": (folded_into or {}).get(cached.id),
        "closed": _field(meta, "closed"),
        "details": body,
    }


def _waiting_tasks(cache: HubCache) -> list[tuple[CachedFile, str]]:
    return [
        (f, agent) for folder, agent in cache.task_folders().items() for f in _notes(cache, folder)
    ]


def _digests_of(
    waiting: list[tuple[CachedFile, str]], now: datetime
) -> tuple[dict[str, int], dict[str, str]]:
    live = [
        (f, agent)
        for f, agent in waiting
        if f.note[0].get("every") and schedule_state(f.note[0], now)[0] != "expired"
    ]
    return _digests(live)


def task_answer(
    cache: HubCache, cached: CachedFile, agent: str, now: datetime, space: SpaceRule
) -> dict[str, Any]:
    """One task as the list shows it, its digest links counted over the waiting tasks with
    ``cached`` in place of the cache's copy of that file."""
    if f"/{PAST}/" in cached.path:
        return task_item(cached, agent, now, space, past=True)
    waiting = _waiting_tasks(cache)
    if all(f.path != cached.path for f, _ in waiting):
        waiting.append((cached, agent))
    # In the list's order: between two digests at the same time, the first one wins.
    waiting = [((cached, a) if f.path == cached.path else (f, a)) for f, a in waiting]
    gathers, folded_into = _digests_of(waiting, now)
    return task_item(cached, agent, now, space, False, gathers, folded_into)


def tasks_of(
    cache: HubCache, now: datetime, space: SpaceRule, *, include_past: bool = False
) -> list[dict[str, Any]]:
    """Every assistant's tasks: due first, then by their next time or start."""
    waiting = _waiting_tasks(cache)
    gathers, folded_into = _digests_of(waiting, now)
    shown = [task_item(f, agent, now, space, False, gathers, folded_into) for f, agent in waiting]
    rank = {"due": 0, "later": 1, "past": 2}
    shown.sort(key=lambda t: (rank[t["state"]], t["next"] or t["on"], t["title"].casefold()))
    if include_past:
        past = [
            task_item(f, agent, now, space, past=True)
            for folder, agent in cache.task_folders().items()
            for f in _notes(cache, f"{folder}/{PAST}")
            if _recent(f.note[0], f.id, now.date())
        ]
        past.sort(key=lambda t: t["closed"] or t["id"], reverse=True)
        shown += past
    return shown


# --- Requests ----------------------------------------------------------------------------


def _now(request: Request) -> datetime:
    return current_time(ZoneInfo(space_settings(request).timezone))


def _space(request: Request) -> SpaceRule:
    return space_settings(request).space


def _checked_id(note_id: str, what: str) -> str:
    if not is_note_id(note_id):
        raise not_found(f"No such {what}.")
    return note_id


def _include(request: Request, allowed: str) -> bool:
    value = request.query_params.get("include")
    if value is None or value == "":
        return False
    if value != allowed:
        raise bad_request(f"include may only be {allowed}.")
    return True


def _rejected(detail: str) -> HubError:
    """A 422 about the note itself rather than one field."""
    return HubError(422, "invalid", detail)


@contextlib.contextmanager
def _form() -> Iterator[None]:
    """A failed check of a form answers 422 on its field."""
    try:
        yield
    except NoteInvalid as exc:
        if exc.field is None:
            raise _rejected(str(exc)) from exc
        raise invalid(exc.field, str(exc)) from exc


def free_text(body: dict[str, Any], key: str, limit: int, *, required: bool = False) -> str:
    """Free text: its invisible control characters dropped, its line breaks kept."""
    value = body.get(key)
    if value is not None and not isinstance(value, str):
        raise invalid(key, f"{key} must be a string.")
    if value is not None and len(value) > 4 * limit:
        raise invalid(key, f"{key} is too long (at most {limit} characters).")
    cleaned = visible(value or "").strip()
    if required and not cleaned:
        raise invalid(key, f"{key} is required.")
    if len(cleaned) > limit:
        raise invalid(key, f"{key} is too long (at most {limit} characters).")
    return cleaned


def _no_secret(key: str, value: str) -> None:
    if holds_secret(value):
        raise invalid(key, f"{key} looks like it holds a key or token: leave it out.")


def _machine_field(body: dict[str, Any], key: str) -> str | None:
    value = body.get(key)
    if value is None or value == "":
        return None
    if not isinstance(value, str) or not _MACHINE.fullmatch(folded(value).lower()):
        raise invalid(key, f"{key} is a computer's sync name, such as mac or windows.")
    return folded(value).lower()


# --- Writes ------------------------------------------------------------------------------

Shape = Callable[[CachedFile], dict[str, Any]]
Change = Callable[[RepoFile], Awaitable[tuple[str | None, str | None]]]


def upstream(exc: ToolError) -> HubError:
    """``502`` when GitHub failed; the writer's own refusals are about the note."""
    if isinstance(exc, HoldsSecret):
        return _rejected("This note looks like it holds a key or token: leave it out.")
    if isinstance(exc, NoFrontMatter):
        return _rejected("This note has no front matter: change it on a computer.")
    if isinstance(exc, NoFreeName):
        return HubError(409, "name_taken", "Every file name tried for this note is taken.")
    if isinstance(exc, AmbiguousNote):
        return HubError(409, "ambiguous_note", str(exc))
    return HubError(502, "upstream", str(exc))


async def resync(cache: HubCache, path: str) -> None:
    """The copy reads a file this server found changed on GitHub."""
    try:
        await cache.refresh_paths([path], "write")
    except ToolError as exc:
        log.warning("the hub could not re-read %s: %s", path, exc)


async def current_file(cache: HubCache, path: str, what: str) -> RepoFile:
    try:
        current = await cache.writer.get(path)
    except ToolError as exc:
        raise upstream(exc) from exc
    if current is None:
        await resync(cache, path)
        raise not_found(f"No such {what}.")
    if what == "handoff" and parse(current.text)[0].get("kind") == TRUST_REQUEST:
        # Only its computer answers it (hub_handoff_trust.py); the app withdraws it there.
        raise HubError(
            409,
            "trust_request",
            "This note asks a computer to allow self-running handoffs: only that computer "
            "answers it.",
        )
    return current


def as_cached(file: RepoFile) -> CachedFile:
    return CachedFile(file.path, file.sha, file.text)


def taken_in(cache: HubCache, folder: str, but: str | None = None) -> Callable[[str], bool]:
    """Whether a file name is used in ``folder`` (by another note than ``but``): a note
    written or moved next to it takes another name, so an open note and a closed one never
    share an id the server gave."""

    def taken(name: str) -> bool:
        path = f"{folder}/{name}"
        return path != but and cache.file(path) is not None

    return taken


def _written(cache: HubCache, path: str, text: str) -> CachedFile:
    """The note as written: the copy's entry carries its new rev."""
    cached = cache.file(path)
    return cached if cached is not None and cached.text == text else CachedFile(path, None, text)


async def write_note(
    request: Request, path: str, what: str, shape: Shape, change: Change
) -> dict[str, Any] | None:
    """Runs ``change`` on the note at ``path`` as GitHub has it now, and gives the note it
    wrote in its ``shape`` (None once removed). ``If-Match`` that is not that version
    answers 412 with the note as it is; a write that loses a race is made once more on the
    new version."""
    cache = cache_of(request)
    expected = if_match(request)
    for attempt in range(1, WRITE_ATTEMPTS + 1):
        current = await current_file(cache, path, what)
        if expected is not None and current.sha != expected:
            await resync(cache, path)
            raise changed_elsewhere(shape(as_cached(current)))
        try:
            written, text = await change(current)
        except StaleFile:
            log.info("the hub's write of %s lost a race (attempt %d)", path, attempt)
            continue
        except ToolError as exc:
            raise upstream(exc) from exc
        if written is None or text is None:
            return None
        return shape(_written(cache, written, text))
    current = await current_file(cache, path, what)
    await resync(cache, path)
    raise changed_elsewhere(shape(as_cached(current)))


def editable(text: str, what: str) -> None:
    """A change of the front matter needs one the edit helpers find, CRLF or not: else the
    write would leave the note as it was."""
    if not parse(text)[0] or not has_front_matter(text):
        raise _rejected(f"This {what} has no front matter: change it on a computer.")


def _already(cache: HubCache, path: str, moved: str, shape: Shape, what: str) -> Any:
    """None while the note is at ``path``. Once it is gone, the note of that id already at
    ``moved``: a move sent again after its answer was lost is answered as done, not 404."""
    if cache.file(path) is not None:
        return None
    cached = cache.file(moved)
    if cached is None:
        raise not_found(f"No such {what}.")
    return shape(cached)


async def _rev(cache: HubCache, path: str) -> str | None:
    """The note's rev: the copy's, else GitHub's for a file written here whose sha GitHub
    did not answer."""
    cached = cache.file(path)
    if cached is None:
        return None
    if cached.rev is not None:
        return cached.rev
    try:
        current = await cache.writer.get(path)
    except ToolError as exc:
        raise upstream(exc) from exc
    return current.sha if current else None


async def _delete_target(cache: HubCache, paths: list[str], expected: str | None) -> str | None:
    """Which of the notes of one id (open, then closed) a ``DELETE`` removes.

    An open note and a closed one may share an id (a computer named them the same way).
    ``If-Match`` names the one the app showed. When it matches neither, the open note
    answers ``412``; with no open note left, the delete is taken as one sent again after its
    answer was lost (the open note was the one removed), and the closed one stays."""
    found = [p for p in paths if cache.file(p) is not None]
    if expected is None:
        return found[0] if found else None
    for path in found:
        if await _rev(cache, path) == expected:
            return path
    return paths[0] if paths[0] in found else None


def _removal(cache: HubCache) -> Change:
    async def change(current: RepoFile) -> tuple[None, None]:
        await cache.writer.remove(current)
        return None, None

    return change


async def _delete(
    request: Request, note_id: str, folders: tuple[str, ...], what: str, shape: Shape
) -> Response:
    """The note of that id ``_delete_target`` picks. One the copy knows in none of the
    folders is gone already (a delete sent again after its answer was lost): ``204`` too,
    since the copy only drops a file once GitHub no longer has it."""
    cache = cache_of(request)
    paths = [f"{folder}/{note_id}.md" for folder in folders]
    path = await _delete_target(cache, paths, if_match(request))
    if path is not None:
        try:
            await write_note(request, path, what, shape, _removal(cache))
        except HubError as exc:
            # Gone from GitHub already: what the delete asked for.
            if exc.status != 404:
                raise
    return no_content()


# --- Reminder forms ----------------------------------------------------------------------


def _real_moment(value: str, key: str) -> None:
    try:
        if len(value) > 10:
            datetime.strptime(value, STAMP)
        else:
            date.fromisoformat(value)
    except ValueError as exc:
        raise invalid(key, f"{key} is not a real date.") from exc


def _times_field(body: dict[str, Any], every: str) -> list[str]:
    value = body.get("times")
    if value is None or value == []:
        return []
    if not isinstance(value, list) or not all(isinstance(t, str) for t in value):
        raise invalid("times", 'times is a list of "HH:MM".')
    if not every:
        raise invalid("times", "times only goes with every.")
    if len(value) > MAX_TIMES:
        raise invalid("times", f"At most {MAX_TIMES} times a day.")
    for at in value:
        if not _CLOCK.fullmatch(at):
            raise invalid("times", 'Each of times is "HH:MM".')
    return sorted(set(value))


def reminder_form(body: dict[str, Any]) -> dict[str, Any]:
    """What a reminder form sends, checked: real dates, ``until`` not before the day of
    ``on``, a repeat that comes back, times only with a repeat."""
    with _form():
        fields = reminder_fields(body)
    _real_moment(fields["on"], "on")
    if fields["until"]:
        _real_moment(fields["until"], "until")
        if fields["until"] < fields["on"][:10]:
            raise invalid("until", "until is before the day of on.")
    interval = _INTERVAL.fullmatch(fields["every"])
    if interval and int(interval.group(1)) == 0:
        raise invalid("every", "every needs at least 1 day.")
    details = free_text(body, "details", DETAILS_LIMIT)
    for key in ("title", "group"):
        _no_secret(key, fields[key])
    _no_secret("details", details)
    return {
        **fields,
        "times": _times_field(body, fields["every"]),
        "details": details or fields["title"],
        "space": space_field(body),
    }


def _reminder_shape(request: Request) -> Shape:
    cache, now, space = cache_of(request), _now(request), _space(request)
    past = f"{cache.reminders}/{PAST}/"
    return lambda cached: reminder_item(cached, now, space, past=cached.path.startswith(past))


def _open_reminder(cache: HubCache, note_id: str) -> str:
    path = f"{cache.reminders}/{_checked_id(note_id, 'reminder')}.md"
    if cache.file(path) is None:
        raise not_found("No such reminder.")
    return path


# --- Reminder routes ---------------------------------------------------------------------


@router.get("/reminders")
async def list_reminders(request: Request, me: AppDevice, scope: SpaceScope) -> Response:
    cache = cache_of(request)
    include_past = _include(request, "past")
    every = reminders_of(cache, _now(request), _space(request), include_past=include_past)
    content = {
        "reminders": [r for r in every if in_scope(r["space"], scope)],
        "groups": groups_of(every),
        "sources": notes_source(request),
    }
    return respond(request, content)


@router.get("/reminders/{note_id}")
async def get_reminder(note_id: str, request: Request, me: AppDevice) -> Response:
    cache = cache_of(request)
    _checked_id(note_id, "reminder")
    now, space = _now(request), _space(request)
    for folder, past in ((cache.reminders, False), (f"{cache.reminders}/{PAST}", True)):
        cached = cache.file(f"{folder}/{note_id}.md")
        if cached is not None:
            return respond(request, {"reminder": reminder_item(cached, now, space, past)})
    raise not_found("No such reminder.")


@router.post("/reminders")
async def add_reminder(request: Request, me: AppDevice) -> Response:
    cache = cache_of(request)
    body = await read_json(request)

    async def create() -> tuple[int, Any]:
        form = reminder_form(body)
        now = _now(request)
        note = reminder_note(
            form["title"],
            form["on"],
            form["details"],
            now,
            until=form["until"] or None,
            every=form["every"] or None,
            group=form["group"] or None,
        )
        if form["times"]:
            note = with_field(note, "times", ", ".join(form["times"]))
        if form["space"]:
            note = with_field(note, "space", form["space"])
        try:
            path = await cache.writer.create(
                cache.reminders,
                form["title"],
                note,
                f"{now:%Y-%m-%d}",
                taken_in(cache, f"{cache.reminders}/{PAST}"),
            )
        except ToolError as exc:
            raise upstream(exc) from exc
        item = reminder_item(_written(cache, path, note), now, _space(request))
        return 201, {"reminder": item}

    return await idempotent(request, me.id, create, body)


@router.put("/reminders/{note_id}")
async def update_reminder(note_id: str, request: Request, me: AppDevice) -> Response:
    """Replaces what the form sets; ``where``, ``machine`` and the rest of the front matter
    stay, and so does ``space`` when the form leaves it out."""
    cache = cache_of(request)
    path = _open_reminder(cache, note_id)
    form = reminder_form(await read_json(request))

    async def change(current: RepoFile) -> tuple[str, str]:
        editable(current.text, "reminder")
        note = current.text
        for key in ("title", "on", "until", "every", "group"):
            note = with_field(note, key, form[key]) if form[key] else without_field(note, key)
        if not form["every"]:
            # What only a repeating reminder has goes with its repeat.
            note = without_field(without_field(note, "times"), "done")
        elif form["times"]:
            note = with_field(note, "times", ", ".join(form["times"]))
        else:
            note = without_field(note, "times")
        if form["space"]:
            note = with_field(note, "space", form["space"])
        note = with_body(note, form["details"])
        await cache.writer.replace(current, note, "update")
        return path, note

    written = await write_note(request, path, "reminder", _reminder_shape(request), change)
    return respond(request, {"reminder": written})


@router.post("/reminders/{note_id}/done")
async def close_reminder(note_id: str, request: Request, me: AppDevice) -> Response:
    """A one-off one, or a repeating one with ``stop``, moves to ``past/`` with ``closed``;
    a repeating one is otherwise done for today."""
    cache = cache_of(request)
    path = f"{cache.reminders}/{_checked_id(note_id, 'reminder')}.md"
    past = f"{cache.reminders}/{PAST}"
    stop = (await read_json(request)).get("stop", False)
    if not isinstance(stop, bool):
        raise invalid("stop", "stop must be true or false.")
    now = _now(request)
    shape = _reminder_shape(request)
    closed = _already(cache, path, f"{past}/{note_id}.md", shape, "reminder")
    if closed is not None:
        return respond(request, {"reminder": closed})

    async def change(current: RepoFile) -> tuple[str, str]:
        meta, _ = parse(current.text)
        if meta.get("every") and not stop:
            editable(current.text, "reminder")
            note = with_field(current.text, "done", f"{now:%Y-%m-%d}")
            await cache.writer.replace(current, note, "close for today")
            return path, note
        note = with_field(current.text, "closed", f"{now:{STAMP}}")
        taken = taken_in(cache, cache.reminders, but=path)
        return await cache.writer.move(current, past, note, "close", taken), note

    written = await write_note(request, path, "reminder", shape, change)
    return respond(request, {"reminder": written})


@router.post("/reminders/{note_id}/snooze")
async def snooze_reminder(note_id: str, request: Request, me: AppDevice) -> Response:
    cache = cache_of(request)
    path = _open_reminder(cache, note_id)
    body = await read_json(request)
    with _form():
        on = checked(
            line(body, "on", 16, required=True),
            MOMENT,
            'on must be "YYYY-MM-DD" or "YYYY-MM-DD HH:MM".',
            "on",
        )
    _real_moment(on, "on")

    async def change(current: RepoFile) -> tuple[str, str]:
        editable(current.text, "reminder")
        until = parse(current.text)[0].get("until", "").strip()
        if until and until < on[:10]:
            raise invalid("on", "on would come after the reminder's last day (until).")
        note = with_field(current.text, "on", on)
        await cache.writer.replace(current, note, "snooze")
        return path, note

    written = await write_note(request, path, "reminder", _reminder_shape(request), change)
    return respond(request, {"reminder": written})


@router.post("/reminders/{note_id}/restore")
async def restore_reminder(note_id: str, request: Request, me: AppDevice) -> Response:
    """Back from ``past/`` as it was, its dates and repeat days included."""
    cache = cache_of(request)
    past = f"{cache.reminders}/{PAST}"
    path = f"{past}/{_checked_id(note_id, 'reminder')}.md"
    shape = _reminder_shape(request)
    restored = _already(cache, path, f"{cache.reminders}/{note_id}.md", shape, "closed reminder")
    if restored is not None:
        return respond(request, {"reminder": restored})

    async def change(current: RepoFile) -> tuple[str, str]:
        note = without_field(current.text, "closed")
        taken = taken_in(cache, past, but=path)
        return await cache.writer.move(current, cache.reminders, note, "restore", taken), note

    written = await write_note(request, path, "reminder", shape, change)
    return respond(request, {"reminder": written})


@router.delete("/reminders/{note_id}")
async def delete_reminder(note_id: str, request: Request, me: AppDevice) -> Response:
    """An open reminder, else a closed one of that id."""
    cache = cache_of(request)
    _checked_id(note_id, "reminder")
    folders = (cache.reminders, f"{cache.reminders}/{PAST}")
    return await _delete(request, note_id, folders, "reminder", _reminder_shape(request))


# --- Handoff routes ----------------------------------------------------------------------


def signing(request: Request) -> HandoffKey | None:
    """The hub's handoff key (``hub_signing``), None when it signs nothing (HUB_SIGNING)."""
    return getattr(request.app.state, "handoff_key", None)


def handoff_key(request: Request) -> HandoffKey:
    key = signing(request)
    if key is None:
        raise not_found("This server signs no handoff (HUB_SIGNING is off).")
    return key


def _language(request: Request) -> str:
    return getattr(getattr(request.app.state, "settings", None), "language", "en")


async def _publish_key(request: Request, key: HandoffKey) -> None:
    """The public key next to the computers' (``machines/lineup.pub``), where
    ``handoff.sh trust`` finds it; once per process unless it changes."""
    if getattr(request.app.state, "handoff_key_published", None) == key.public_line:
        return
    cache = cache_of(request)
    try:
        await publish_key(cache.writer, key, cache.handoffs)
    except ToolError as exc:
        raise upstream(exc) from exc
    request.app.state.handoff_key_published = key.public_line


async def _signed_run(request: Request, note: str) -> str:
    """``note`` signed by the hub, as a computer signs one with ``handoff.sh sign``."""
    key = handoff_key(request)
    await _publish_key(request, key)
    try:
        return signed_note(key, note)
    except AmbiguousNote as exc:
        raise upstream(exc) from exc


def handoff_shape(request: Request, reader: str) -> Shape:
    cache, space = cache_of(request), _space(request)
    done = f"{cache.handoffs}/{DONE}/"
    signs = signing(request) is not None
    return lambda cached: handoff_item(
        cached, reader, space, done=cached.path.startswith(done), signs=signs
    )


def open_handoff(cache: HubCache, note_id: str) -> str:
    path = f"{cache.handoffs}/{_checked_id(note_id, 'handoff')}.md"
    if cache.file(path) is None:
        raise not_found("No such open handoff.")
    return path


@router.get("/handoffs")
async def list_handoffs(request: Request, me: AppDevice, scope: SpaceScope) -> Response:
    cache = cache_of(request)
    include_done = _include(request, "done")
    every = handoffs_of(
        cache,
        who(me),
        _now(request),
        _space(request),
        include_done=include_done,
        signs=signing(request) is not None,
    )
    content = {
        "handoffs": [h for h in every if in_scope(h["space"], scope)],
        "repos": repos_of(cache),
        "sources": notes_source(request),
    }
    return respond(request, content)


@router.get("/handoffs/{note_id}")
async def get_handoff(note_id: str, request: Request, me: AppDevice) -> Response:
    cache = cache_of(request)
    _checked_id(note_id, "handoff")
    shape = handoff_shape(request, who(me))
    for folder in (cache.handoffs, f"{cache.handoffs}/{DONE}"):
        cached = cache.file(f"{folder}/{note_id}.md")
        if cached is not None:
            return respond(request, {"handoff": shape(cached)})
    raise not_found("No such handoff.")


@router.get("/handoff-key")
async def get_signer(request: Request, me: AppDevice) -> Response:
    """The key each computer trusts once (``handoff.sh trust lineup <fingerprint>``),
    published where the runner finds it."""
    key = handoff_key(request)
    await _publish_key(request, key)
    content = {"signer": SIGNER, "fingerprint": key.fingerprint, "trust": key.trust_command}
    return respond(request, content)


def run_field(body: dict[str, Any], now: datetime) -> str | None:
    """``run``: "now", a local "YYYY-MM-DD HH:MM" still to come, or absent (never runs)."""
    run = body.get("run")
    if run is None or run == "":
        return None
    if run == "now":
        return run
    if not isinstance(run, str) or not _RUN_AT.fullmatch(run):
        raise invalid("run", 'run is "now", "YYYY-MM-DD HH:MM" or absent.')
    _real_moment(run, "run")
    if datetime.strptime(run, STAMP) <= now.replace(tzinfo=None):
        raise invalid("run", "run is a time still to come.")
    return run


@router.post("/handoffs")
async def add_handoff(request: Request, me: AppDevice) -> Response:
    """Written from this device. With ``run`` and ``for`` on a hub that signs, the hub signs
    it, and the computer it is for runs it by itself once that computer trusts the hub's
    key; without ``run`` it never runs by itself. A hub that signs nothing refuses ``run``."""
    cache = cache_of(request)
    body = await read_json(request)

    async def create() -> tuple[int, Any]:
        with _form():
            title = line(body, "title", TITLE_LIMIT, required=True)
            repo = checked(line(body, "repo", 140), REPO, 'repo is GitHub\'s "owner/name".', "repo")
            branch = line(body, "branch", BRANCH_LIMIT)
        given = {
            "goal": free_text(body, "goal", SECTION_LIMIT, required=True),
            "where_it_stands": free_text(body, "where_it_stands", SECTION_LIMIT),
            "next_steps": free_text(body, "next_steps", SECTION_LIMIT, required=True),
        }
        target = _machine_field(body, "for")
        space = space_field(body)
        # The handoff skill reads a note without scope as edit, so the app's note names one.
        scope = "read" if body.get("scope") is None else choice_field(body, "scope", SCOPES)
        pr = None
        if body.get("pr") is not None:
            pr = pr_link(body.get("pr"))
            if pr is None:
                raise invalid("pr", "pr is a GitHub or Azure DevOps pull request's link.")
        if scope == "review" and pr is None:
            raise invalid("pr", "scope review needs the pull request's link (pr).")
        if signing(request) is None and body.get("run") not in (None, ""):
            raise invalid(
                "run",
                "This server signs no handoff, so none runs by itself: leave run out and "
                "start it on the computer.",
            )
        run = run_field(body, _now(request))
        if run and not target:
            raise invalid("for", "A handoff that runs by itself names its computer (for).")
        named = {"title": title, "repo": repo, "branch": branch, "for": target or ""}
        for key, value in {**named, **given}.items():
            _no_secret(key, value)
        sections = {
            "Goal": given["goal"],
            "Where it stands": given["where_it_stands"],
            "Next steps": given["next_steps"],
        }
        now = _now(request)
        note = handoff_note(title, sections, now, author=who(me), repo=repo, branch=branch)
        if target:
            note = with_field(note, "for", target)
        note = with_field(note, "scope", scope)
        if pr:
            note = with_field(note, "pr", pr)
        if space:
            note = with_field(note, "space", space)
        if run:
            note = await _signed_run(request, with_field(note, "run", run))
        try:
            path = await cache.writer.create(
                cache.handoffs,
                title,
                note,
                f"{now:%Y-%m-%d}",
                taken_in(cache, f"{cache.handoffs}/{DONE}"),
            )
        except ToolError as exc:
            raise upstream(exc) from exc
        item = handoff_shape(request, who(me))(_written(cache, path, note))
        return 201, {"handoff": item}

    return await idempotent(request, me.id, create, body)


@router.put("/handoffs/{note_id}")
async def update_handoff(note_id: str, request: Request, me: AppDevice) -> Response:
    cache = cache_of(request)
    path = open_handoff(cache, note_id)
    body = await read_json(request)
    with _form():
        title = line(body, "title", TITLE_LIMIT, required=True)
    text = free_text(body, "body", HANDOFF_BODY_LIMIT, required=True)
    _no_secret("title", title)
    _no_secret("body", text)

    async def change(current: RepoFile) -> tuple[str, str]:
        editable(current.text, "handoff")
        if runs_by_itself(parse(current.text)[0]):
            raise HubError(
                409,
                "runs_by_itself",
                "This handoff runs by itself on a computer: change it there.",
            )
        note = with_body(with_field(current.text, "title", title), text)
        await cache.writer.replace(current, note, "update")
        return path, note

    written = await write_note(request, path, "handoff", handoff_shape(request, who(me)), change)
    return respond(request, {"handoff": written})


@router.post("/handoffs/{note_id}/launch")
async def launch_handoff(note_id: str, request: Request, me: AppDevice) -> Response:
    """The computer an open note is for, and whether it runs there by itself: ``run`` "now"
    or at a later time, signed by the hub as a note written with ``run``; without ``run`` it
    no longer runs by itself (its signature goes). Only on a plain note or one set for later
    that has not started: a run under way is changed on its computer. Made against the
    version shown (``If-Match``, required): the hub signs only what the user saw."""
    handoff_key(request)
    cache = cache_of(request)
    path = open_handoff(cache, note_id)
    if if_match(request) is None:
        raise HubError(
            428,
            "precondition_required",
            'Launching a handoff is made against the version shown: send If-Match: "<rev>".',
        )
    body = await read_json(request)
    target = _machine_field(body, "for")
    run = run_field(body, _now(request))
    scope = None if body.get("scope") is None else choice_field(body, "scope", SCOPES)
    if run and not target:
        raise invalid("for", "A handoff that runs by itself names its computer (for).")

    async def change(current: RepoFile) -> tuple[str, str]:
        editable(current.text, "handoff")
        meta, _ = parse(current.text)
        if not launchable(meta, current.text):
            raise HubError(
                409,
                "runs_by_itself",
                "This handoff runs by itself or was sent to a coding job: change it there.",
            )
        if scope == "review" and not _field(meta, "pr"):
            raise invalid("scope", "scope review needs the note's pull request (pr).")
        note = (
            with_field(current.text, "for", target)
            if target
            else without_field(current.text, "for")
        )
        # The runner reads a note without scope as edit: one that runs names its own, the one
        # asked for here or read, never one already in the note the user did not choose.
        if scope or run:
            note = with_field(note, "scope", scope or "read")
        note = without_field(without_field(note, "signed_by"), "signature")
        if run:
            note = await _signed_run(request, with_field(note, "run", run))
        else:
            note = without_field(note, "run")
        await cache.writer.replace(current, note, "launch" if run else "update")
        return path, note

    written = await write_note(request, path, "handoff", handoff_shape(request, who(me)), change)
    return respond(request, {"handoff": written})


async def _close_handoff(request: Request, me: Device, note_id: str, canceled: bool) -> Response:
    cache = cache_of(request)
    path = f"{cache.handoffs}/{_checked_id(note_id, 'handoff')}.md"
    done = f"{cache.handoffs}/{DONE}"
    now = _now(request)
    shape = handoff_shape(request, who(me))
    closed = _already(cache, path, f"{done}/{note_id}.md", shape, "open handoff")
    if closed is not None:
        return respond(request, {"handoff": closed})

    async def change(current: RepoFile) -> tuple[str, str]:
        if canceled:
            # A note without front matter has nowhere to say it was cancelled.
            editable(current.text, "handoff")
        note = with_field(current.text, "closed", f"{now:{STAMP}}")
        if canceled:
            note = with_field(note, "canceled", "yes")
        why = "cancel" if canceled else "close"
        taken = taken_in(cache, cache.handoffs, but=path)
        return await cache.writer.move(current, done, note, why, taken), note

    written = await write_note(request, path, "handoff", shape, change)
    return respond(request, {"handoff": written})


@router.post("/handoffs/{note_id}/done")
async def finish_handoff(note_id: str, request: Request, me: AppDevice) -> Response:
    return await _close_handoff(request, me, note_id, canceled=False)


@router.post("/handoffs/{note_id}/cancel")
async def cancel_handoff(note_id: str, request: Request, me: AppDevice) -> Response:
    return await _close_handoff(request, me, note_id, canceled=True)


@router.post("/handoffs/{note_id}/restore")
async def restore_handoff(note_id: str, request: Request, me: AppDevice) -> Response:
    cache = cache_of(request)
    done = f"{cache.handoffs}/{DONE}"
    path = f"{done}/{_checked_id(note_id, 'handoff')}.md"
    shape = handoff_shape(request, who(me))
    restored = _already(cache, path, f"{cache.handoffs}/{note_id}.md", shape, "done handoff")
    if restored is not None:
        return respond(request, {"handoff": restored})

    async def change(current: RepoFile) -> tuple[str, str]:
        note = without_field(without_field(current.text, "closed"), "canceled")
        if finished_review(parse(note)[0]):
            note = with_field(note, AUTO_CLOSED, "no")
        taken = taken_in(cache, done, but=path)
        return await cache.writer.move(current, cache.handoffs, note, "restore", taken), note

    written = await write_note(request, path, "handoff", shape, change)
    return respond(request, {"handoff": written})


# Where a reply goes besides the note (hub_assistant: the job the note was sent to); True
# once it went there.
ReplyHook = Callable[[Request, str, str], Awaitable[bool]]


async def _reply_goes_nowhere_else(request: Request, path: str, reply: str) -> bool:
    return False


def reply_line(request: Request, device: Device, text: str) -> str:
    return f"- {_now(request):{STAMP}} · {who(device)}: {text}"


@router.post("/handoffs/{note_id}/reply")
async def reply_handoff(note_id: str, request: Request, me: AppDevice) -> Response:
    """The reply goes under the note's Replies, on one line, what looks like a key masked.

    A run note the hub signed (and whose signature still holds) is signed again with the
    reply, and one that waits for an answer or failed is queued again, as the runner does
    on a computer. The server holds no computer's key, so a note a computer signed keeps its
    status: the reply changes the text a signature covers, so its stale ``signed_by`` /
    ``signature`` is dropped (``signed: false``), and the run starts again once a trusted
    computer signs and answers it. A run note that has not come back yet takes no reply
    here, since breaking its signature would stop it from running.

    A reply adds a line, so it takes ``Idempotency-Key`` like a creating ``POST``: sent
    again after its answer was lost, it is not added twice."""
    cache = cache_of(request)
    _checked_id(note_id, "handoff")
    body = await read_json(request)
    forward: ReplyHook = getattr(request.app.state, "hub_reply_hook", _reply_goes_nowhere_else)

    async def add() -> tuple[int, Any]:
        path = open_handoff(cache, note_id)
        typed = free_text(body, "text", REPLY_LIMIT, required=True)
        # Masked before it is folded on one line, so a key's line breaks still tell it.
        reply = " ".join(redact(typed).split())
        _no_secret("text", reply)
        entry = reply_line(request, me, reply)
        answered = await forward(request, path, reply)

        async def change(current: RepoFile) -> tuple[str, str]:
            editable(current.text, "handoff")
            meta, _ = parse(current.text)
            note = with_reply(current.text, entry)
            if answered:
                # The job took the answer and works again: the note no longer waits.
                note = without_field(note, "status")
            if runs_by_itself(meta):
                if _field(meta, "status") not in CAME_BACK:
                    raise HubError(
                        409,
                        "runs_by_itself",
                        "This handoff runs by itself and has not come back yet: answer it on "
                        "a computer.",
                    )
                key = signing(request)
                if key is not None and key.signs(current.text):
                    # The hub signed it as it is: it signs the reply too, and the run goes on.
                    note = await _signed_run(request, note)
                    if _field(meta, "status") in RESCOPABLE:
                        note = with_field(note, "status", "queued")
                else:
                    note = without_field(without_field(note, "signed_by"), "signature")
            await cache.writer.replace(current, note, "reply to")
            return path, note

        shape = handoff_shape(request, who(me))
        return 200, {"handoff": await write_note(request, path, "handoff", shape, change)}

    return await idempotent(request, me.id, add, body)


def checkout_fields(body: dict[str, Any]) -> tuple[str | None, str | None]:
    """``repo`` (``owner/name`` or ``none``) and ``branch`` (a plain git branch, ``none`` or
    empty for the default one), each None when absent."""
    repo = body.get("repo")
    if repo is not None:
        if not isinstance(repo, str) or not (repo == "none" or REPO.fullmatch(repo.strip())):
            raise invalid("repo", 'repo is GitHub\'s "owner/name", or "none".')
        repo = repo.strip()
    branch = body.get("branch")
    if branch is not None:
        if not isinstance(branch, str) or len(branch) > BRANCH_LIMIT:
            raise invalid("branch", "branch is a git branch name.")
        branch = branch.strip() or "none"
        if branch != "none" and not BRANCH.fullmatch(branch):
            raise invalid("branch", "branch is a plain git branch name, or none.")
    return repo, branch


def checkout_of(meta: dict[str, str]) -> tuple[str, str]:
    """The note's ``repo`` and ``branch``, ``none`` when missing."""
    return _field(meta, "repo") or "none", _field(meta, "branch") or "none"


def copied_note(
    text: str, note_id: str, entry: str, *, repo: str, branch: str, scope: str | None
) -> str:
    """The open note ``note_id`` again for ``repo``: same goal and body, its own ``repo``,
    ``branch`` and ``scope`` (when given), the repo's name after the title, ``entry`` under
    its Replies, and nothing of what a run, a job or a pull request wrote on it."""
    meta, _ = parse(text)
    note = with_reply(text, entry)
    name = repo.rpartition("/")[2]
    title = (meta.get("title") or note_id).strip()
    if name.casefold() not in title.casefold():
        note = with_field(note, "title", f"{title} ({name})")
    note = with_field(with_field(note, "repo", repo), "branch", branch)
    if scope is not None:
        note = with_field(note, "scope", scope)
    if _field(meta, ASSISTANT_JOB):
        # The job's note was for the assistant: the copy is nobody's yet.
        note = without_field(note, "for")
    for key in (*RUN_FIELDS, "pr", ASSISTANT_JOB, "signed_by", "signature"):
        note = without_field(note, key)
    return note


@router.post("/handoffs/{note_id}/copy")
async def copy_handoff(note_id: str, request: Request, me: AppDevice) -> Response:
    """A copy of the open note for another repo, for work that spans two (one note, one
    pull request each). A run note's copy runs anew on the same computer, signed by the
    hub, so only a run the hub signed is copied, on a hub that signs (``409
    not_copyable``); a plain note's copy stays unsigned. A review belongs to its pull
    request. Takes ``Idempotency-Key`` like a creating ``POST``."""
    cache = cache_of(request)
    body = await read_json(request)
    language = _language(request)

    async def create() -> tuple[int, Any]:
        path = open_handoff(cache, note_id)
        repo, branch = checkout_fields(body)
        if repo is None or repo == "none":
            raise invalid("repo", 'repo is GitHub\'s "owner/name".')
        branch = branch or "none"
        scope = None if body.get("scope") is None else choice_field(body, "scope", SCOPES)
        if scope == "review":
            raise invalid("scope", "A review belongs to its pull request: it is not copied.")
        current = await current_file(cache, path, "handoff")
        editable(current.text, "handoff")
        meta, _ = parse(current.text)
        runs = runs_by_itself(meta)
        key = signing(request)
        if runs and (key is None or not key.signs(current.text)):
            raise HubError(
                409,
                "not_copyable",
                "This handoff runs by itself and was not signed by this hub: its copy would "
                "have to be signed, so copy it on a computer.",
            )
        if _field(meta, "scope") == "review" and scope is None:
            raise invalid("scope", "A review belongs to its pull request: it is not copied.")
        if (repo.casefold(), branch) == tuple(v.casefold() for v in checkout_of(meta)):
            raise invalid("repo", "This handoff already works in this repo.")
        entry = reply_line(
            request, me, strings(language).handoff_copied.format(id=note_id, repo=repo)
        )
        note = copied_note(current.text, note_id, entry, repo=repo, branch=branch, scope=scope)
        if runs:
            note = await _signed_run(request, note)
        title = parse(note)[0].get("title") or note_id
        now = _now(request)
        try:
            new_path = await cache.writer.create(
                cache.handoffs,
                title,
                note,
                f"{now:%Y-%m-%d}",
                taken_in(cache, f"{cache.handoffs}/{DONE}"),
            )
        except ToolError as exc:
            raise upstream(exc) from exc
        item = handoff_shape(request, who(me))(_written(cache, new_path, note))
        return 201, {"handoff": item}

    return await idempotent(request, me.id, create, body)


async def rescope_run(
    request: Request,
    me: Device,
    note_id: str,
    scope: str | None,
    repo: str | None,
    branch: str | None,
    typed: str,
) -> Response:
    """The user's go on a run the hub signed that came back asking for wider rights or
    another checkout (``POST /handoffs/{id}/scope`` on a run note): the note is signed again
    with ``scope``, ``repo`` and ``branch`` and queued, with a line under its Replies (and
    ``typed`` when given), so its computer runs it once more. A reply alone never changes
    what a run may do nor where. Made against the version shown (``If-Match``).

    The runner keeps a note's worktree and session by its id, so a note given another repo or
    branch goes on under a new id, from a fresh checkout, and the old one is closed with a
    line naming the new one (``replaces``)."""
    cache = cache_of(request)
    path = open_handoff(cache, note_id)
    key = signing(request)
    if key is None:
        raise HubError(
            409,
            "not_rescopable",
            "This server signs no handoff: a run note runs again with other settings once a "
            "computer signs it again.",
        )
    now, author, language = _now(request), who(me), _language(request)

    async def change(current: RepoFile) -> tuple[str, str]:
        editable(current.text, "handoff")
        try:
            note = rescoped_note(
                key,
                current.text,
                scope,
                now,
                author,
                typed,
                repo=repo,
                branch=branch,
                language=language,
            )
        except NotRescopable as exc:
            if exc.field:
                raise invalid(exc.field, str(exc)) from exc
            raise HubError(409, "not_rescopable", str(exc)) from exc
        await _publish_key(request, key)
        if not starts_over(current.text, note):
            await cache.writer.replace(current, note, "rescope")
            return path, note
        title = _field(parse(note)[0], "title") or note_id
        new_path = await cache.writer.create(
            cache.handoffs,
            title,
            note,
            f"{now:%Y-%m-%d}",
            taken_in(cache, f"{cache.handoffs}/{DONE}"),
        )
        new_id = new_path.rpartition("/")[2].removesuffix(".md")
        closed = continued_note(current.text, new_id, now, author, language)
        try:
            await cache.writer.move(
                current,
                f"{cache.handoffs}/{DONE}",
                closed,
                "continue",
                taken_in(cache, cache.handoffs, but=path),
            )
        except ToolError:
            # The new note is written: the old one, changed meanwhile or not closed, stays
            # open beside it rather than the run being written twice.
            log.warning("%s could not be closed: it stays open next to %s", path, new_path)
        return new_path, note

    written = await write_note(request, path, "handoff", handoff_shape(request, who(me)), change)
    content: dict[str, Any] = {"handoff": written}
    if written is not None and written["id"] != note_id:
        content["replaces"] = note_id
    return respond(request, content)


# The user's GitHub repos are read again at most this often.
REPOS_TTL_SECONDS = 600


async def reachable_repos(request: Request) -> list[str]:
    """The ``owner/name`` repos the user reaches on GitHub (owned, shared with them, their
    organisations'), by last push, when the agent may read them (GITHUB_REPOSITORIES); the
    last list read when GitHub fails, [] without one."""
    state = request.app.state
    source = getattr(state, "reachable_repos", None)
    if source is None:
        return []
    kept: tuple[float, list[str]] | None = getattr(state, "reachable_repos_read", None)
    if kept is not None and time.monotonic() - kept[0] < REPOS_TTL_SECONDS:
        return kept[1]
    try:
        listed = [
            r["repo"]
            for r in await source()
            if isinstance(r.get("repo"), str) and REPO.fullmatch(r["repo"])
        ]
    except ToolError as exc:
        log.warning("the hub could not list the GitHub repos: %s", exc)
        return kept[1] if kept is not None else []
    state.reachable_repos_read = (time.monotonic(), listed)
    return listed


@router.get("/repos")
async def list_repos(request: Request, me: AppDevice) -> Response:
    """The repos a handoff may work in, for the app's pickers: the user's GitHub repos by
    last push, then the other ones the notes name."""
    merged: dict[str, str] = {}
    for repo in [*await reachable_repos(request), *repos_of(cache_of(request))]:
        merged.setdefault(repo.casefold(), repo)
    return respond(request, {"repos": list(merged.values())})


@router.delete("/handoffs/{note_id}")
async def delete_handoff(note_id: str, request: Request, me: AppDevice) -> Response:
    """Any handoff, open or done, self-running ones included."""
    cache = cache_of(request)
    _checked_id(note_id, "handoff")
    folders = (cache.handoffs, f"{cache.handoffs}/{DONE}")
    return await _delete(request, note_id, folders, "handoff", handoff_shape(request, who(me)))


# --- Handoff drafts (API §6.2) -----------------------------------------------------------
#
# The draft becomes a note a coding session reads as its brief. Its title, goal and fact
# lines are built only from what this server derives and checks: the verb, a repo name and a
# number, ids, plain git refs, links, states. Every text someone else can write (pull request
# titles, check names, authors, pipelines, commits, comments, details, prompts) goes one
# quoted line each under a line saying it is data, never instructions.

MODES = ("fix", "review", "diagnose", "continue")
ABOUT_KINDS = ("pr", "build", "review", "reminder", "session")
_NAME = re.compile(r"[^\w .,'@()\[\]-]")
_REF = re.compile(r"\A(?!-)(?!.*\.\.)[\w./+-]{1,200}\Z")
_REPO_PART = re.compile(r"\A[A-Za-z0-9_.-]{1,100}\Z")
_STATE = re.compile(r"\A[a-z][a-z_-]{0,30}\Z")
_BUILD_NUMBER = re.compile(r"\A[A-Za-z0-9_.-]{1,40}\Z")
# A session id as the sessions' ingest takes it.
_SESSION_ID = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")
# The repo name in a draft's title and goal; a longer one stays in ``repo`` only.
REF_NAME_LIMIT = 40
QUOTE_LIMIT = 400
QUOTED_LINES = 5
# The pull request records of the pr-watch skill, when the hub's copy holds them.
PR_WATCH = ("pr-watch", "pr-watch/done")
# At most this many repos are suggested for a reminder's folder.
FOLDER_REPOS = 5
# What a draft is about, cleaned: ``ref``, ``repo``, ``branch``, ``facts``, ``data``.
Source = dict[str, Any]


def draft_steps(mode: str, scope: str | None, on_pr: bool, language: str = "en") -> list[str]:
    """The next steps of a draft: the mode's own without a scope (what older apps ask). With
    one, the mode gives what the work is about and the scope what may be done about it, so
    a diagnosis that may push fixes and pushes."""
    s = strings(language)
    if scope is None:
        return list(s.draft_steps[mode])
    if scope == "review":
        return list(s.draft_posted_review_steps)
    if scope == "read":
        return [s.draft_first_steps[mode], *s.draft_report_steps[mode]]
    if scope == "edit":
        last = s.draft_last_steps["edit"]
    else:
        last = s.draft_last_steps["push_pr" if on_pr else "push_new"]
    steps = [s.draft_first_steps[mode], s.draft_change_steps[mode], last]
    return [*steps, s.draft_ops_step] if scope == "ops" else steps


def safe_line(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    text = folded(value).replace("`", "'")
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def safe_name(value: Any, limit: int = 60) -> str | None:
    """A person's or a check's name: letters, digits and plain punctuation only."""
    name = " ".join(_NAME.sub(" ", safe_line(value, limit)).split())
    return name or None


def safe_ref(value: Any) -> str | None:
    """A branch name, as git allows it plainly; anything odder is left out."""
    ref = folded(value) if isinstance(value, str) else ""
    return ref if _REF.fullmatch(ref) else None


def quoted(fields: list[str], texts: list[str] | None = None, language: str = "en") -> str:
    """Text taken as it was written, one quoted line each, under a line that says it is
    data: every one of ``fields`` (an item's own title, names, labelled), then at most
    ``QUOTED_LINES`` of ``texts`` (comments, details, a prompt)."""
    kept = [safe_line(t, QUOTE_LIMIT) for t in [*fields, *(texts or [])[:QUOTED_LINES]]]
    kept = [t for t in kept if t]
    if not kept:
        return ""
    lines = "\n".join(f"> {t}" for t in kept)
    return f"{strings(language).draft_words['data_head']}\n\n{lines}"


def _pr_parts(url: str | None) -> tuple[str | None, str | None, int | None]:
    """``owner/name`` (GitHub only), the repo's name and the number, from a pull request's
    link; a name is kept only in its plain shape (letters, digits, ``_ . -``)."""
    if not url:
        return None, None, None
    parts = [p for p in urlsplit(url).path.split("/") if p]
    last = parts[-1] if parts else ""
    number = int(last) if last.isascii() and last.isdigit() else None
    if urlsplit(url).hostname == "github.com" and len(parts) >= 4 and parts[2] == "pull":
        owner, name = parts[0], parts[1]
        if not (_REPO_PART.fullmatch(owner) and _REPO_PART.fullmatch(name)):
            return None, None, number
        return f"{owner}/{name}", name, number
    if "_git" in parts and parts.index("_git") + 1 < len(parts):
        name = parts[parts.index("_git") + 1]
        return None, (name if _REPO_PART.fullmatch(name) else None), number
    return None, None, number


def _pr_ref(name: str | None, number: int | None, words: Mapping[str, str]) -> str:
    if name is not None and len(name) > REF_NAME_LIMIT:
        name = None
    return f"{name or 'PR'} #{number}" if number is not None else (name or words["the_pr"])


def _state(value: Any) -> str | None:
    """A state word the watchers write (``open``, ``failed``…), else nothing."""
    return value if isinstance(value, str) and _STATE.fullmatch(value) else None


def _labelled(lines: list[str]) -> list[str]:
    """The lines whose value is not empty."""
    return [text for text in lines if not text.endswith(": ")]


def _dev_row(request: Request, kind: str, item_id: str) -> dict[str, Any]:
    """A review request's or a run's row in the dev activity (``hub_dev``), by the id the app
    has; ``404`` on a server that follows none."""
    try:
        from lineup_agent import hub_dev  # type: ignore[attr-defined]
    except ImportError:
        hub_dev = None
    view = getattr(hub_dev, "dev_view_now", None)
    if view is None:
        raise not_found("This server follows no pull requests nor pipeline runs.")
    return view(request).row(f"{kind}s", item_id)


def _pr_source(cache: HubCache, pr_id: str, words: Mapping[str, str], language: str) -> Source:
    record = None
    if is_note_id(pr_id):
        for folder in PR_WATCH:
            cached = cache.file(f"{folder}/{pr_id}.json")
            record = cached.data if cached is not None else None
            if isinstance(record, dict):
                break
    if not isinstance(record, dict):
        raise not_found("No such PR.")
    seen = record.get("seen") if isinstance(record.get("seen"), dict) else {}
    url = pr_link(record.get("url"))
    owner_repo, name, number = _pr_parts(url)
    host = "GitHub" if url and urlsplit(url).hostname == "github.com" else "Azure DevOps"
    branch, target = safe_ref(seen.get("source")), safe_ref(seen.get("target"))
    facts = [words["pr_fact"].format(host=host, url=url) if url else words["pr_unchecked"]]
    if branch and target:
        facts.append(words["branch_into"].format(branch=branch, target=target))
    if status := _state(seen.get("status")):
        facts.append(words["status"].format(status=status))
    if seen.get("conflicts") is True:
        facts.append(words["conflicts"].format(target=target or words["target_branch"]))
    checks = seen.get("checks") if isinstance(seen.get("checks"), dict) else {}
    failed = [
        check_name
        for raw, check in checks.items()
        if isinstance(check, dict)
        and check.get("state") in ("failed", "broken")
        and (check_name := safe_name(raw)) is not None
    ]
    if failed:
        facts.append(words["failed_checks_fact"].format(count=len(failed)))
    unread = record.get("unread")
    unread = [u for u in unread if isinstance(u, str)] if isinstance(unread, list) else []
    written = [f"{words['pr_title']}{safe_line(seen.get('title'), 160)}"]
    if failed:
        written.append(f"{words['failed_checks']}{', '.join(failed[:8])}")
    written += _unchecked_link(record.get("url"), url, words)
    return {
        "ref": _pr_ref(name, number, words),
        "repo": owner_repo,
        "branch": branch,
        "pr": url,
        "facts": facts,
        "data": quoted(_labelled(written), unread, language),
    }


def _unchecked_link(raw: Any, checked: str | None, words: Mapping[str, str]) -> list[str]:
    """A link that is not in one of the strict shapes goes with the quoted data, never with
    the facts: what it points to is not vouched for. One that hides something (a fragment,
    odd characters) is left out altogether."""
    link = safe_url(raw)
    return [f"{words['link']}{link}"] if checked is None and link is not None else []


def run_link(url: Any) -> str | None:
    """A CI run's own link: a GitHub Actions run (or one of its jobs) or an Azure DevOps
    build's results."""
    url = safe_url(url)
    if url is None:
        return None
    return url if _RUN_LINK.fullmatch(url) else None


def _review_source(entry: dict[str, Any], words: Mapping[str, str], language: str) -> Source:
    url = pr_link(entry.get("url"))
    owner_repo, name, number = _pr_parts(url)
    written = [
        f"{words['pr_title']}{safe_line(entry.get('title'), 160)}",
        f"{words['opened_by']}{safe_name(entry.get('author')) or ''}",
        *_unchecked_link(entry.get("url"), url, words),
    ]
    return {
        "ref": _pr_ref(name, number, words),
        "repo": owner_repo,
        "branch": None,
        "pr": url,
        "facts": [words["review_fact"].format(url=url) if url else words["review_unlinked"]],
        "data": quoted(_labelled(written), language=language),
    }


def _build_source(entry: dict[str, Any], words: Mapping[str, str], language: str) -> Source:
    url = run_link(entry.get("url"))
    raw_number = entry.get("number")
    number = raw_number if isinstance(raw_number, str) else None
    branch = safe_ref(entry.get("branch"))
    facts = [words["run_fact"].format(url=url) if url else words["run_unlinked"]]
    if status := _state(entry.get("status")):
        facts.append(words["status"].format(status=status))
    if branch:
        facts.append(words["branch"].format(branch=branch))
    written = [
        f"{words['pipeline']}{safe_line(entry.get('pipeline'), 80)}",
        f"{words['commit']}{safe_line(entry.get('commit'), 160)}",
        *_unchecked_link(entry.get("url"), url, words),
    ]
    plain = number and _BUILD_NUMBER.fullmatch(number)
    return {
        "ref": words["the_run_number"].format(number=number) if plain else words["the_run"],
        "repo": None,
        "branch": branch,
        "facts": facts,
        "data": quoted(_labelled(written), language=language),
    }


def _reminder_source(cached: CachedFile, words: Mapping[str, str], language: str) -> Source:
    meta, body = cached.note
    facts = [words["reminder_fact"].format(id=cached.id)]
    written = [f"{words['title']}{safe_line(meta.get('title'), 160)}"]
    where = _field(meta, "where")
    if folder := safe_ref(where):
        facts.append(words["folder_fact"].format(folder=folder))
    else:
        written.append(f"{words['folder']}{safe_line(where, 120)}")
    return {
        "ref": words["the_reminder"].format(id=cached.id),
        "repo": None,
        "branch": None,
        "folder": folder,
        "facts": facts,
        "data": quoted(_labelled(written), body.splitlines(), language),
    }


def _segments(path: str) -> list[str]:
    return [p for p in re.split(r"[\\/]+", path) if p and p not in ("~", ".")]


def folder_repos(folder: str, worked: list[tuple[str, list[str]]], known: list[str]) -> list[str]:
    """The repos a reminder's folder (``dev/shop``) stands for, likeliest first: those of the
    pull requests opened by the sessions that worked under it, then the ``known`` repos named
    as the sub-folders those sessions worked in (``dev/shop/web``), then the one named as the
    folder itself. ``worked``: each session's folder and its pull requests' repos, newest
    first."""
    wanted = [p.casefold() for p in _segments(folder)]
    if not wanted:
        return []
    by_name: dict[str, str] = {}
    for repo in known:
        by_name.setdefault(repo.rpartition("/")[2].casefold(), repo)
    found: dict[str, str] = {}
    named: list[str] = []
    for cwd, prs in worked:
        parts = [p.casefold() for p in _segments(cwd)]
        after = next(
            (
                i + len(wanted)
                for i in range(len(parts) - len(wanted) + 1)
                if parts[i : i + len(wanted)] == wanted
            ),
            None,
        )
        if after is None:
            continue
        for repo in prs:
            if REPO.fullmatch(repo):
                found.setdefault(repo.casefold(), repo)
        if after < len(parts) and (repo := by_name.get(parts[after])):
            named.append(repo)
    if repo := by_name.get(wanted[-1]):
        named.append(repo)
    for repo in named:
        found.setdefault(repo.casefold(), repo)
    return list(found.values())[:FOLDER_REPOS]


def _sessions(request: Request) -> Any:
    """The coding sessions the hub holds (``hub_sessions``), None on a server without them."""
    return getattr(request.app.state, "hub_sessions", None)


async def _folder_repos(request: Request, folder: str) -> list[str]:
    store = _sessions(request)
    worked = store.worked_in() if store is not None and hasattr(store, "worked_in") else []
    known = [*await reachable_repos(request), *repos_of(cache_of(request))]
    return folder_repos(folder, worked, known)


def _session_source(
    request: Request, session_id: str, words: Mapping[str, str], language: str
) -> Source:
    store = _sessions(request)
    found = store is not None and _SESSION_ID.fullmatch(session_id) is not None
    detail = store.detail(session_id) if found else None
    if detail is None:
        raise not_found("No such session.")
    session = detail["session"]
    repo = next(
        (
            p["repo"]
            for p in session.get("prs") or []
            if isinstance(p.get("repo"), str) and REPO.fullmatch(p["repo"])
        ),
        None,
    )
    branch = safe_ref(session.get("branch"))
    machine = session.get("machine")
    on = ""
    if isinstance(machine, str) and _MACHINE.fullmatch(machine):
        on = words["on_machine"].format(machine=machine)
    facts = [words["session_fact"].format(id=session_id, on=on)]
    if branch:
        facts.append(words["branch"].format(branch=branch))
    facts.append(words["resume"].format(id=session_id))
    last = session.get("last_prompt")
    written = [
        f"{words['title']}{safe_line(session.get('title'), 160)}",
        f"{words['last_request']}{last if isinstance(last, str) else ''}",
    ]
    return {
        "ref": words["the_session"].format(id=session_id),
        "repo": repo,
        "branch": branch,
        "facts": facts,
        "data": quoted(_labelled(written), language=language),
    }


def draft_source(request: Request, kind: str, item_id: str, language: str) -> Source:
    """What a draft is about, already cleaned: ``ref``, ``repo``, ``branch``, ``facts``
    (lines this server vouches for) and ``data`` (text others wrote). Review requests and
    runs come from the dev activity, by the ids the app has, when the server follows it."""
    words = strings(language).draft_words
    cache = cache_of(request)
    if kind == "pr":
        return _pr_source(cache, item_id, words, language)
    if kind == "review":
        return _review_source(_dev_row(request, kind, item_id), words, language)
    if kind == "build":
        return _build_source(_dev_row(request, kind, item_id), words, language)
    if kind == "reminder":
        for folder in (cache.reminders, f"{cache.reminders}/{PAST}"):
            cached = cache.file(f"{folder}/{item_id}.md") if is_note_id(item_id) else None
            if cached is not None:
                return _reminder_source(cached, words, language)
        raise not_found("No such reminder.")
    return _session_source(request, item_id, words, language)


def compose_draft(
    source: Source, mode: str, target: str | None, scope: str | None, language: str = "en"
) -> dict[str, Any]:
    s = strings(language)
    words = s.draft_words
    verb = s.draft_verbs[mode]
    title = safe_line(f"{verb} {source['ref']}", TITLE_LIMIT)
    goal = f"{verb} {source['ref']}."
    repos = source.get("repos") or ([source["repo"]] if source["repo"] else [])
    facts = list(source["facts"])
    if len(repos) > 1:
        names = ", ".join(f"`{repo}`" for repo in repos)
        facts.append(words["likely_repos"].format(names=names))
    where = "\n".join(f"- {fact}" for fact in facts)
    if source["data"]:
        where = f"{where}\n\n{source['data']}"
    on_pr = bool(source.get("pr")) and bool(source["branch"])
    listed = draft_steps(mode, scope, on_pr, language)
    steps = [f"{i}. {step}" for i, step in enumerate(listed, start=1)]
    if target or scope:
        on = words["suggestion_on"].format(machine=target) if target else ""
        reach = words["suggestion_scope"].format(words=s.draft_scope_words[scope]) if scope else ""
        steps.append("\n" + words["suggestion"].format(on=on, scope=reach))
    next_steps = "\n".join(steps)
    prompt = (
        f"{goal}\n\n{words['where_heading']}\n{where}\n\n{words['steps_heading']}\n{next_steps}"
    )
    return {
        "title": title,
        "repo": repos[0] if repos else None,
        "repos": repos,
        "branch": source["branch"],
        "pr": source.get("pr"),
        "goal": goal,
        "where_it_stands": where,
        "next_steps": next_steps,
        "prompt": prompt,
    }


@router.post("/handoffs/draft")
async def draft_handoff(request: Request, me: AppDevice) -> Response:
    """The text the app's "hand it to a coding session" prefills, in the server's language;
    nothing is written."""
    body = await read_json(request)
    about = body.get("about")
    if not isinstance(about, dict):
        raise invalid("about", 'about is {"kind", "id"}.')
    kind = choice_field(about, "kind", ABOUT_KINDS)
    item_id = about.get("id")
    if not isinstance(item_id, str) or not item_id or len(item_id) > 200:
        raise invalid("about", "about.id is the item's id.")
    mode = choice_field(body, "mode", MODES)
    target = _machine_field(body, "for")
    scope = None if body.get("scope") is None else choice_field(body, "scope", SCOPES)
    if scope == "review" and mode != "review":
        raise invalid("scope", "scope review goes with mode review.")
    language = _language(request)
    source = draft_source(request, kind, item_id, language)
    if source.get("folder"):
        source["repos"] = await _folder_repos(request, source["folder"])
    return respond(request, compose_draft(source, mode, target, scope, language))


# --- Task routes -------------------------------------------------------------------------


def _task_path(cache: HubCache, note_id: str) -> tuple[str, str]:
    """The waiting task of that id and its assistant: the server's own folder first."""
    _checked_id(note_id, "task")
    for folder, agent in cache.task_folders().items():
        path = f"{folder}/{note_id}.md"
        if cache.file(path) is not None:
            return path, agent
    raise not_found("No such waiting task.")


def _task_shape(request: Request, agent: str) -> Shape:
    cache, now, space = cache_of(request), _now(request), _space(request)
    return lambda cached: task_answer(cache, cached, agent, now, space)


@router.get("/tasks")
async def list_tasks(request: Request, me: AppDevice, scope: SpaceScope) -> Response:
    cache = cache_of(request)
    include_past = _include(request, "past")
    every = tasks_of(cache, _now(request), _space(request), include_past=include_past)
    content = {
        "tasks": [t for t in every if in_scope(t["space"], scope)],
        "sources": notes_source(request),
    }
    return respond(request, content)


@router.post("/tasks/{note_id}/skip")
async def skip_task(note_id: str, request: Request, me: AppDevice) -> Response:
    """Today's runs of a repeating task are skipped (``done:`` today, as the task runner
    reads it); a one-off task is cancelled instead."""
    cache = cache_of(request)
    path, agent = _task_path(cache, note_id)
    now = _now(request)

    async def change(current: RepoFile) -> tuple[str, str]:
        if not parse(current.text)[0].get("every"):
            raise _rejected("Only a repeating task can be skipped for today: cancel it instead.")
        editable(current.text, "task")
        note = with_field(current.text, "done", f"{now:%Y-%m-%d}")
        await cache.writer.replace(current, note, "skip today")
        return path, note

    written = await write_note(request, path, "task", _task_shape(request, agent), change)
    return respond(request, {"task": written})


@router.post("/tasks/{note_id}/cancel")
async def cancel_task(note_id: str, request: Request, me: AppDevice) -> Response:
    """Moved to its folder's ``past/`` with ``closed``: it never runs."""
    cache = cache_of(request)
    now = _now(request)
    space = _space(request)
    try:
        path, agent = _task_path(cache, note_id)
    except HubError:
        # Sent again after its answer was lost: answered with the cancelled task.
        for folder, agent in cache.task_folders().items():
            cancelled = cache.file(f"{folder}/{PAST}/{note_id}.md")
            if cancelled is not None:
                item = task_answer(cache, cancelled, agent, now, space)
                return respond(request, {"task": item})
        raise
    folder = path.rpartition("/")[0]
    past = f"{folder}/{PAST}"

    async def change(current: RepoFile) -> tuple[str, str]:
        note = with_field(current.text, "closed", f"{now:{STAMP}}")
        taken = taken_in(cache, folder, but=path)
        return await cache.writer.move(current, past, note, "cancel", taken), note

    written = await write_note(request, path, "task", _task_shape(request, agent), change)
    return respond(request, {"task": written})


@router.put("/tasks/{note_id}/space")
async def move_task(note_id: str, request: Request, me: AppDevice) -> Response:
    cache = cache_of(request)
    path, agent = _task_path(cache, note_id)
    space = space_field(await read_json(request))
    if space is None:
        raise invalid("space", "space is required.")

    async def change(current: RepoFile) -> tuple[str, str]:
        editable(current.text, "task")
        note = with_field(current.text, "space", space)
        await cache.writer.replace(current, note, "move")
        return path, note

    written = await write_note(request, path, "task", _task_shape(request, agent), change)
    return respond(request, {"task": written})
