"""Push notifications (docs/hub-api.md §11): device registration, the events of §11.3, the
payloads of §11.2, the reminder-due minute check, silent refreshes and
``GET /notifications/{n}``.

Events come from diffs of the notes repository's copy (``HubCache.subscribe``: a poll, a
webhook, a pull to refresh or one of the server's own writes) and from the server itself
(a reminder's minute, the day an ack ends). Each side of a diff is read as a ``World``: the
PRs, review requests, runs and issues of pr-watch's folder (with its rules applied:
``waiting``, attention, acks), the handoffs and the reminders the files describe. Comparing
the two worlds gives the events to send and the items handled since, whose notifications a
silent push clears on every device.

Pushes leave through one of two transports (``HUB_PUSH``): ``direct``, to Apple with the
operator's own APNs key (``hub_apns.py``), or ``relay``, through the relay of the published
app (``hub_relay.py``), which only ever gets a generic text and an opaque reference.

A push failure never fails the request or the refresh that caused it: sends are queued and
done by background workers.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import re
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING, Any, Protocol
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request, Response

from lineup_agent.hub import (
    APP_AUTHOR,
    ROUTE,
    AppDevice,
    HubError,
    choice_field,
    folded,
    hub_store,
    invalid,
    no_content,
    not_found,
    read_json,
    respond,
    text_field,
)
from lineup_agent.hub_apns import MAX_PAYLOAD_BYTES, ApnsResult, Push
from lineup_agent.hub_cache import PR_WATCH, CachedFile, Change, HubCache
from lineup_agent.hub_notes import AUTO_CLOSED
from lineup_agent.hub_prs import (
    ADO_URL,
    ENDED_BY_USER,
    GITHUB_ISSUE_URL,
    GITHUB_URL,
    asks_user,
    authored,
    build_id,
    place_id,
    pr_change,
)
from lineup_agent.hub_relay import RelayClient, relay_payload
from lineup_agent.hub_store import HubStore, PushTarget
from lineup_agent.i18n import Strings, strings
from lineup_agent.tools.assistant_reminders import DEFAULT_AT, is_due, runs_on, times_of

if TYPE_CHECKING:
    from lineup_agent.meals import MealStore

log = logging.getLogger(__name__)

# --- The event table (API §11.3) ---------------------------------------------------------

# The category each kind of push belongs to, and its default when a device leaves it out.
CATEGORIES: dict[str, bool] = {
    "pr_attention": True,
    "pr_comment": True,
    "pr_ready": True,
    "pr_final": True,
    "review_requested": True,
    "run_failed": True,
    "deploy_waiting": True,
    "issue_updated": True,
    "handoff_new": True,
    "handoff_needs_you": True,
    "handoff_done": True,
    "reminder_due": True,
    "meal_estimated": False,
    "chat_reply": True,
    "chat_proposal": True,
    "session_prompt": True,
}
LEVELS = {
    "pr.attention": "active",
    "pr.comment": "active",
    "pr.ready": "passive",
    "pr.final": "passive",
    "review.requested": "active",
    "run.failed": "active",
    "deploy.waiting": "time-sensitive",
    "issue.updated": "passive",
    "handoff.new": "active",
    "handoff.needs_you": "time-sensitive",
    "handoff.done": "passive",
    "reminder.due": "active",
    "meal.estimated": "passive",
    "chat.reply": "active",
    "chat.proposal": "time-sensitive",
    "session.prompt": "time-sensitive",
}
# The kind of item (hub_space.KINDS) each family of events is about.
EVENT_KINDS = {
    "pr": "pr",
    "review": "review",
    "run": "build",
    "deploy": "build",
    "issue": "issue",
    "handoff": "handoff",
    "reminder": "reminder",
    "meal": "meal",
    "chat": "chat",
    "session": "session",
}
BADGES = ("pro", "all", "none")
ENVIRONMENTS = ("sandbox", "production")
MODES = ("off", "direct", "relay")
# The thread every push without its text is grouped in.
HIDDEN_THREAD = "hub"
# A reminder's moment: a day, or a day and a time.
MOMENT = re.compile(r"\A\d{4}-\d{2}-\d{2}(?: \d{2}:\d{2})?\Z")
_HHMM = re.compile(r"\A([01]\d|2[0-3]):[0-5]\d\Z")
# The sub-folders a closed note moves to: the handoff skill's done/, the reminders' past/.
CLOSED_FOLDERS = ("done", "past")

TITLE_LIMIT = 120
BODY_LIMIT = 300
EXCERPT_LIMIT = 140


def _plain(value: Any, limit: int) -> str:
    """Text on one line, its control and format characters out (API §1), cut at ``limit``
    characters."""
    text = folded(value) if isinstance(value, str) else ""
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _str(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


# --- pr-watch's rules (its pr_watch.py, as `status` applies them) --------------------------

FINAL = frozenset({"merged", "completed", "abandoned", "closed"})
MAIN_BRANCHES = frozenset({"main", "master", "develop", "development", "trunk"})
# Runs ended longer ago than this are no longer listed (PR_WATCH_BUILD_HOURS' default).
BUILD_HOURS = 24
FAILED_STATES = frozenset({"failed", "broken"})
APPROVED_VOTES = frozenset({"approved", "approved with suggestions"})
CHANGES_VOTES = frozenset({"rejected", "waiting for author", "changes requested"})
# The shared files of pr-watch/, beside one record per tracked PR.
WATCH_FILES = frozenset(
    {"config.json", "reviews.json", "builds.json", "acks.json", "issues.json", "snapshot.json"}
)
# "new comment by Jane Doe (bot) on /src/a.py: the text", as pr-watch writes its lines.
_COMMENT_LINE = re.compile(
    r"\Anew comment by (?P<author>.+?)(?P<bot> \(bot\))?(?: on (?P<file>[^:]+?))?: (?P<text>.*)\Z",
    re.DOTALL,
)
# The acks that end with a day turn a PR to attention or ready again, no file changing.
DAY_EVENTS = frozenset({"pr.attention", "pr.ready"})


def _ci(checks: dict[str, Any]) -> str:
    """``none``, ``failed``, ``running`` or ``green``, from the required checks (all of them
    when the host does not say which are)."""
    if not checks:
        return "none"
    states = {
        _str(_dict(c).get("state"))
        for c in checks.values()
        if _dict(c).get("required") is not False
    }
    if states & {"failed", "broken", "expired"}:
        return "failed"
    if states - {"passed", "skipped"}:
        return "running"
    return "green"


def waiting(seen: dict[str, Any]) -> tuple[str, str]:
    """What the PR waits for next: pr-watch's English text (acks compare it) and its code
    (API §7.1)."""
    status = _str(seen.get("status"))
    if status in FINAL:
        return status, status
    checks = _dict(seen.get("checks"))
    votes = {v for v in _dict(seen.get("votes")).values() if isinstance(v, str)}
    target = _str(seen.get("target"))
    required = [_dict(c) for c in checks.values() if _dict(c).get("required") is not False]
    approved = bool(votes & APPROVED_VOTES)
    expired = any(c.get("state") == "expired" for c in required)
    ci = _ci(checks)
    if seen.get("conflicts"):
        return "a conflict fix", "conflict_fix"
    if expired and approved:
        return "CI to be queued again", "ci_requeue"
    if any(c.get("state") in FAILED_STATES for c in required):
        return "a CI fix", "ci_fix"
    if votes & CHANGES_VOTES:
        return "changes from us", "changes_from_us"
    if ci == "none" and target and target not in MAIN_BRANCHES:
        return f"the PR into {target} to merge first", "merge_first"
    if ci == "running":
        return "CI", "ci"
    if not approved:
        if expired:
            return "a review, then CI queued again", "review_then_ci_requeue"
        return "a review", "review"
    return "the merge", "merge"


def _comment(line: str) -> re.Match[str] | None:
    return _COMMENT_LINE.match(line)


def _human_comments(lines: Iterable[str]) -> list[str]:
    return [line for line in lines if (m := _comment(line)) is not None and not m["bot"]]


def _ack_holds(ack: Any, today: str) -> bool:
    return isinstance(ack, dict) and not (
        isinstance(ack.get("until"), str) and ack["until"] and today > ack["until"]
    )


def pr_acked(ack: Any, waiting_text: str, conflicts: bool, unread: list[str], today: str) -> bool:
    """The user's ack still holds: same waiting and conflicts, no comment unread since it
    was given, its day not passed (pr-watch's ``ack_of``)."""
    if not _ack_holds(ack, today):
        return False
    was = _dict(ack.get("alert"))
    comments = {line for line in unread if line.startswith("new comment")}
    known = {line for line in _list(was.get("comments")) if isinstance(line, str)}
    return (was.get("waiting"), bool(was.get("conflicts"))) == (
        waiting_text,
        conflicts,
    ) and comments <= known


# --- Reading one side of a diff ----------------------------------------------------------


@dataclass(frozen=True)
class PrView:
    id: str
    url: str
    repo: str
    number: str
    title: str
    status: str
    code: str
    conflicts: bool
    failed_checks: tuple[str, ...]
    asked_changes: tuple[str, ...]
    unread: tuple[str, ...]
    parked: bool
    acked: bool
    attention: bool
    space: str
    # False for a PR followed for its review: its failed CI is its author's to fix.
    authored: bool = True
    # The user merged or closed it themselves: no news of its end.
    ended_by_user: bool = False

    @property
    def ref(self) -> str:
        return f"{self.repo} #{self.number}"

    @property
    def ready(self) -> bool:
        return self.code == "merge" and not self.conflicts and not self.parked and not self.acked

    @property
    def comments(self) -> list[str]:
        return _human_comments(self.unread)


@dataclass(frozen=True)
class RunView:
    id: str
    url: str
    repo: str
    pipeline: str
    branch: str
    failed: bool
    ended: str
    recent: bool
    acked: bool

    @property
    def alerting(self) -> bool:
        return self.failed and self.recent and not self.acked


@dataclass(frozen=True)
class IssueView:
    id: str
    url: str
    repo: str
    number: str
    title: str
    unread: tuple[str, ...]


@dataclass(frozen=True)
class HandoffView:
    id: str
    title: str
    author: str
    open: bool
    run: bool
    status: str
    run_by: str
    space: str
    closed_itself: bool = False


@dataclass(frozen=True)
class ReminderView:
    id: str
    title: str
    details: str
    space: str
    due: bool


@dataclass
class World:
    """What one copy of the notes repository says, as the events need it. ``reviews``,
    ``runs`` and ``issues`` are None while their pr-watch file does not exist: its first
    version is a baseline, not news."""

    prs: dict[str, PrView] = field(default_factory=dict)
    done: dict[str, PrView] = field(default_factory=dict)
    reviews: dict[str, dict[str, Any]] | None = None
    runs: dict[str, RunView] | None = None
    issues: dict[str, IssueView] | None = None
    handoffs: dict[str, HandoffView] = field(default_factory=dict)
    reminders: dict[str, ReminderView] = field(default_factory=dict)
    # The space of review requests, runs and issues, by kind (``review``, ``build``,
    # ``issue``): the rule set gives one per kind.
    spaces: dict[str, str] = field(default_factory=dict)
    # The rule itself, for one row: a row that names a confidential host or repository is
    # Pro whatever its kind's space.
    rule: SpaceRule | None = None

    def space(self, kind: str, item: Mapping[str, Any] | None = None) -> str:
        if item is not None and self.rule is not None:
            return self.rule(kind, item)
        return self.spaces.get(kind, "perso")


SpaceRule = Callable[[str, Mapping[str, Any]], str]


def _url_parts(url: str) -> tuple[str, str]:
    match = GITHUB_URL.match(url) or ADO_URL.match(url)
    return (match["repo"], match["id"]) if match else ("", "")


def _pr(cached: CachedFile, acks: dict[str, Any], today: str, space: SpaceRule) -> PrView | None:
    entry = cached.data
    if not isinstance(entry, dict) or not isinstance(entry.get("url"), str):
        return None
    seen = _dict(entry.get("seen"))
    url = entry["url"]
    repo, number = _url_parts(url)
    text, code = waiting(seen)
    conflicts = bool(seen.get("conflicts"))
    unread = tuple(line for line in _list(entry.get("unread")) if isinstance(line, str))
    parked = bool(entry.get("parked"))
    checks = _dict(seen.get("checks"))
    failed = tuple(
        sorted(
            name
            for name, check in checks.items()
            if _dict(check).get("required") is not False
            and _dict(check).get("state") in FAILED_STATES
        )
    )
    asked = tuple(sorted(r for r, v in _dict(seen.get("votes")).items() if v in CHANGES_VOTES))
    acked = pr_acked(acks.get(url), text, conflicts, list(unread), today)
    needs = asks_user(entry, code, conflicts, [pr_change(line) for line in unread])
    attention = needs and not parked and not acked and not entry.get("reviewed")
    return PrView(
        id=cached.id,
        url=url,
        repo=repo,
        number=number,
        title=_plain(seen.get("title"), 200),
        status=_str(seen.get("status")),
        code=code,
        conflicts=conflicts,
        failed_checks=failed,
        asked_changes=asked,
        unread=unread,
        parked=parked,
        acked=acked,
        attention=attention,
        space=space("pr", entry),
        authored=authored(entry),
        ended_by_user=entry.get(ENDED_BY_USER) is True,
    )


def ended_lately(ended: str, now: datetime) -> bool:
    """The run ended in the last ``BUILD_HOURS``, as pr-watch lists it (``_recent_enough``):
    ``builds.json`` is written only when a computer checks, so its rows can be days old."""
    try:
        moment = datetime.strptime(ended, "%Y-%m-%dT%H:%MZ").replace(tzinfo=UTC)
    except ValueError:
        return False
    return (now - moment).total_seconds() <= BUILD_HOURS * 3600


def _runs(data: Any, acks: dict[str, Any], today: str, now: datetime) -> dict[str, RunView]:
    runs: dict[str, RunView] = {}
    for row in _list(_dict(data).get("builds")):
        row = _dict(row)
        url = _str(row.get("url"))
        if not url:
            continue
        status, ended = _str(row.get("status")), _str(row.get("ended"))
        ack = acks.get(url)
        acked = _ack_holds(ack, today) and _dict(_dict(ack).get("alert")) == {
            "status": status,
            "ended": ended,
        }
        runs[url] = RunView(
            id=build_id(url),
            url=url,
            repo=_plain(row.get("repo"), 80),
            pipeline=_plain(row.get("pipeline"), 80),
            branch=_plain(row.get("branch"), 120),
            failed=status == "failed",
            ended=ended,
            recent=ended_lately(ended, now),
            acked=acked,
        )
    return runs


def _issues(data: Any) -> dict[str, IssueView]:
    stored = _dict(data)
    gone = {u for u in _list(stored.get("dismissed")) if isinstance(u, str)}
    rows = {_str(_dict(r).get("url")): _dict(r) for r in _list(stored.get("issues"))}
    issues: dict[str, IssueView] = {}
    for url, lines in _dict(stored.get("unread")).items():
        if not url or url in gone:
            continue
        row = rows.get(url, {})
        match = GITHUB_ISSUE_URL.match(url)
        issues[url] = IssueView(
            id=place_id(url),
            url=url,
            repo=_plain(row.get("repo") or (match["repo"] if match else ""), 80),
            number=_str(row.get("number")) or (match["id"] if match else ""),
            title=_plain(row.get("title"), 200),
            unread=tuple(line for line in _list(lines) if isinstance(line, str)),
        )
    return issues


def _handoff(cached: CachedFile, done: bool, space: SpaceRule) -> HandoffView:
    meta, body = cached.note
    return HandoffView(
        id=cached.id,
        title=_plain(meta.get("title") or cached.id, 200),
        author=meta.get("from", "").strip().lower(),
        open=not done,
        run=bool(meta.get("run")),
        status=meta.get("status", "").strip().lower(),
        run_by=meta.get("run_by", "").strip() or meta.get("for", "").strip(),
        space=space("handoff", {**meta, "body": body}),
        closed_itself=done and meta.get(AUTO_CLOSED, "").strip().lower() == "yes",
    )


def _reminder(cached: CachedFile, now: datetime, space: SpaceRule) -> ReminderView:
    meta, details = cached.note
    expired = bool(meta.get("until")) and meta["until"] < f"{now:%Y-%m-%d}"
    return ReminderView(
        id=cached.id,
        title=_plain(meta.get("title") or cached.id, 200),
        details=details,
        space=space("reminder", {**meta, "body": details}),
        due=bool(meta) and not expired and is_due(meta, now),
    )


def read_world(
    files: Mapping[str, CachedFile],
    at: datetime,
    space: SpaceRule,
    reminders: str = "reminders",
    handoffs: str = "handoffs",
) -> World:
    """``at`` is an aware time in the server's zone: acks end and reminders fall due on its
    local days, runs age by its instant."""
    now = at.replace(tzinfo=None)
    today = f"{now:%Y-%m-%d}"
    acks_file = files.get(f"{PR_WATCH}/acks.json")
    acks = _dict(acks_file.data) if acks_file else {}
    world = World(
        spaces={kind: space(kind, {}) for kind in ("review", "build", "issue")}, rule=space
    )
    for path, cached in files.items():
        try:
            if path.startswith(f"{PR_WATCH}/") and path.endswith(".json"):
                rest = path.removeprefix(f"{PR_WATCH}/")
                if "/" not in rest and rest not in WATCH_FILES:
                    if (pr := _pr(cached, acks, today, space)) is not None:
                        world.prs[pr.id] = pr
                elif rest.startswith("done/") and rest.count("/") == 1:
                    if (pr := _pr(cached, acks, today, space)) is not None:
                        world.done[pr.id] = pr
            elif path.startswith(f"{handoffs}/") and path.endswith(".md"):
                rest = path.removeprefix(f"{handoffs}/")
                folder, _, _ = rest.rpartition("/")
                if folder == "" or folder in CLOSED_FOLDERS:
                    handoff = _handoff(cached, folder != "", space)
                    # A note both open and closed (a sync race) counts as open.
                    if handoff.open or handoff.id not in world.handoffs:
                        world.handoffs[handoff.id] = handoff
            elif path.startswith(f"{reminders}/") and path.endswith(".md"):
                if "/" not in path.removeprefix(f"{reminders}/"):
                    reminder = _reminder(cached, now, space)
                    world.reminders[reminder.id] = reminder
        except (KeyError, TypeError, AttributeError, ValueError):
            log.warning("the hub's push events skipped %s: unexpected content", path)
    if (reviews := files.get(f"{PR_WATCH}/reviews.json")) is not None:
        rows = _list(_dict(reviews.data).get("reviews"))
        world.reviews = {_str(_dict(r).get("url")): _dict(r) for r in rows if _dict(r).get("url")}
    if (builds := files.get(f"{PR_WATCH}/builds.json")) is not None:
        world.runs = _runs(builds.data, acks, today, at)
    if (issues := files.get(f"{PR_WATCH}/issues.json")) is not None:
        world.issues = _issues(issues.data)
    return world


def followed_only(world: World, allows: Callable[[str, str, dict[str, Any] | None], bool]) -> World:
    """Only what the followed repositories (followed_repos) are followed for: a repository
    not followed, or paused, pushes nothing."""
    world.prs = {k: v for k, v in world.prs.items() if allows(v.url, "prs", None)}
    world.done = {k: v for k, v in world.done.items() if allows(v.url, "prs", None)}
    if world.reviews is not None:
        world.reviews = {k: v for k, v in world.reviews.items() if allows(k, "prs", v)}
    if world.runs is not None:
        world.runs = {k: v for k, v in world.runs.items() if allows(v.url, "ci", {"repo": v.repo})}
    if world.issues is not None:
        world.issues = {k: v for k, v in world.issues.items() if allows(v.url, "issues", None)}
    return world


# --- Events ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Event:
    kind: str
    item_id: str
    space: str
    title: str
    body: str = ""
    subtitle: str = ""
    thread: str = ""
    url: str | None = None
    level: str = ""
    # handoff.new: not sent to the devices of the machine that wrote it.
    skip_machine: str | None = None
    # Set for the kinds sent once per item and occurrence: not sent again while the
    # notifications of the last 7 days hold it (a row leaving a list and coming back).
    occurrence: str | None = None

    @property
    def family(self) -> str:
        return self.kind.partition(".")[0]

    @property
    def category(self) -> str:
        return self.kind.replace(".", "_")

    @property
    def interruption(self) -> str:
        return self.level or LEVELS.get(self.kind, "active")


def _checks_failed(names: tuple[str, ...], s: Strings) -> str:
    if not names:
        return s.hub_push_ci_fix
    shown = ", ".join(names[:2])
    if len(names) > 2:
        shown = s.hub_push_and_others.format(shown=shown, n=len(names) - 2)
    return s.hub_push_ci_failed.format(checks=shown)


def _comment_text(line: str, s: Strings) -> str:
    match = _comment(line)
    if match is None:
        return _plain(line, BODY_LIMIT)
    author, text = _plain(match["author"], 60), _plain(match["text"], EXCERPT_LIMIT)
    return s.hub_push_comment.format(author=author, text=text)


def _attention_reason(pr: PrView, new_comments: list[str], s: Strings) -> str:
    if pr.conflicts or pr.code == "conflict_fix":
        return s.hub_push_conflict
    if pr.code == "ci_fix" and pr.authored:
        return _checks_failed(pr.failed_checks, s)
    if pr.code == "ci_requeue":
        return s.hub_push_ci_requeue
    if pr.code == "changes_from_us":
        who = ", ".join(_plain(r, 40) for r in pr.asked_changes[:2])
        return s.hub_push_changes_by.format(who=who) if who else s.hub_push_changes
    comments = new_comments or pr.comments
    return _comment_text(comments[-1], s) if comments else s.hub_push_needs_attention


def _pr_event(
    kind: str,
    pr: PrView,
    title: str,
    body: str,
    subtitle: str = "",
    occurrence: str | None = None,
) -> Event:
    return Event(
        kind=kind,
        item_id=pr.id,
        space=pr.space,
        title=title,
        body=body,
        subtitle=subtitle,
        thread=f"repo:{pr.repo}",
        url=f"hub://pr/{pr.id}",
        occurrence=occurrence,
    )


def _pr_events(before: World, after: World, s: Strings) -> list[Event]:
    events: list[Event] = []
    for pr_id, pr in after.prs.items():
        old = before.prs.get(pr_id)
        new_comments = [c for c in pr.comments if old is None or c not in old.unread]
        if pr.attention and (old is None or not old.attention):
            reason = _attention_reason(pr, new_comments, s)
            events.append(_pr_event("pr.attention", pr, pr.ref, reason, pr.title))
        elif new_comments and not pr.parked and not pr.acked:
            body = _comment_text(new_comments[-1], s)
            if len(new_comments) > 1:
                body += f" · +{len(new_comments) - 1}"
            events.append(_pr_event("pr.comment", pr, pr.ref, body, pr.title))
        elif pr.ready and (old is None or not old.ready):
            title = s.hub_push_pr_ready.format(ref=pr.ref)
            events.append(_pr_event("pr.ready", pr, title, pr.title))
    for pr_id, pr in after.done.items():
        if pr_id in before.done or pr.status not in FINAL or pr.ended_by_user:
            continue
        title = s.hub_push_pr_final[pr.status].format(ref=pr.ref)
        events.append(_pr_event("pr.final", pr, title, pr.title, occurrence=""))
    return events


def _review_events(before: World, after: World, s: Strings) -> list[Event]:
    if before.reviews is None or after.reviews is None:
        return []
    events = []
    for url, row in after.reviews.items():
        if url in before.reviews:
            continue
        repo = _plain(row.get("repo"), 80)
        ref = f"{repo} #{_plain(row.get('number'), 12)}"
        author = _plain(row.get("author"), 60)
        events.append(
            Event(
                kind="review.requested",
                item_id=place_id(url),
                space=after.space("review", row),
                title=s.hub_push_review_requested,
                body=f"{author} · {ref}" if author else ref,
                subtitle=_plain(row.get("title"), TITLE_LIMIT),
                thread=f"repo:{repo}",
                url=f"hub://review/{place_id(url)}",
                occurrence="",
            )
        )
    return events


def _run_events(before: World, after: World, s: Strings) -> list[Event]:
    if before.runs is None or after.runs is None:
        return []
    events = []
    for url, run in after.runs.items():
        old = before.runs.get(url)
        if not run.alerting or (old is not None and old.failed):
            continue
        events.append(
            Event(
                kind="run.failed",
                item_id=run.id,
                space=after.space("build", {"url": run.url, "repo": run.repo}),
                title=s.hub_push_run_failed,
                body=" · ".join(p for p in (run.repo, run.pipeline, run.branch) if p),
                thread=f"repo:{run.repo}",
                url=f"hub://run/{run.id}",
                # A run run again ends again: a new failure, not the same one listed anew.
                occurrence=run.ended,
            )
        )
    return events


def issue_line(line: str, s: Strings) -> str:
    """One of pr-watch's English change lines, in the user's language."""
    if match := re.match(r"\Anew comment by (?P<author>.+?)(?P<bot> \(bot\))?: ", line):
        bot = " (bot)" if match["bot"] else ""
        return s.hub_push_issue_comment.format(author=_plain(match["author"], 60) + bot)
    if line == "reopened":
        return s.hub_push_issue_reopened
    if match := re.match(r"\Aclosed \((?P<reason>.*)\)\Z", line):
        reason = s.hub_push_issue_reasons.get(match["reason"], _plain(match["reason"], 40))
        return s.hub_push_issue_closed.format(reason=reason)
    if line.startswith("unlabeled "):
        label = _plain(line.removeprefix("unlabeled "), 50)
        return s.hub_push_issue_unlabeled.format(label=label)
    if line.startswith("labeled "):
        return s.hub_push_issue_labeled.format(label=_plain(line.removeprefix("labeled "), 50))
    if line.startswith("now followed"):
        return s.hub_push_issue_followed
    return _plain(line, BODY_LIMIT)


def _issue_events(before: World, after: World, s: Strings) -> list[Event]:
    if before.issues is None or after.issues is None:
        return []
    events = []
    for url, issue in after.issues.items():
        old = before.issues.get(url)
        fresh = [line for line in issue.unread if old is None or line not in old.unread]
        if not fresh:
            continue
        body = issue_line(fresh[-1], s) + (f" · +{len(fresh) - 1}" if len(fresh) > 1 else "")
        events.append(
            Event(
                kind="issue.updated",
                item_id=issue.id,
                space=after.space("issue", {"url": url, "repo": issue.repo}),
                title=f"{issue.repo} #{issue.number}",
                body=body,
                subtitle=issue.title,
                thread=f"repo:{issue.repo}",
                url=f"hub://issue/{issue.id}",
            )
        )
    return events


def machine_name(machine: str, s: Strings) -> str:
    return s.hub_push_the_phone if machine == APP_AUTHOR else machine


def _handoff_events(before: World, after: World, s: Strings) -> list[Event]:
    events = []
    for handoff_id, note in after.handoffs.items():
        old = before.handoffs.get(handoff_id)
        common = {
            "item_id": handoff_id,
            "space": note.space,
            "body": note.title,
            "thread": "handoffs",
            "url": f"hub://handoff/{handoff_id}",
        }
        if old is None:
            if note.open:
                author = machine_name(note.author, s) if note.author else s.hub_push_another_device
                events.append(
                    Event(
                        kind="handoff.new",
                        title=s.hub_push_handoff_new.format(author=author),
                        skip_machine=note.author or None,
                        **common,
                    )
                )
            continue
        if not note.run or note.status == old.status:
            continue
        where = note.run_by or note.author or s.hub_push_other_computer
        if note.status == "needs-you":
            title = s.hub_push_handoff_needs_you.format(where=where)
            events.append(Event(kind="handoff.needs_you", title=title, **common))
        elif note.status == "failed":
            title = s.hub_push_handoff_failed.format(where=where)
            events.append(Event(kind="handoff.needs_you", title=title, **common))
        elif note.status == "done":
            title = s.hub_push_handoff_done.format(where=where)
            events.append(Event(kind="handoff.done", title=title, **common))
    return events


def events_between(before: World, after: World, s: Strings) -> list[Event]:
    return [
        *_pr_events(before, after, s),
        *_review_events(before, after, s),
        *_run_events(before, after, s),
        *_issue_events(before, after, s),
        *_handoff_events(before, after, s),
    ]


def handled_between(before: World, after: World) -> set[tuple[str, str]]:
    """The items whose notifications are stale now: read, acknowledged, parked, done or
    gone, here or on another device. As ``(family, item id)``."""
    handled: set[tuple[str, str]] = set()

    def pr_alerting(pr: PrView | None) -> bool:
        return (
            pr is not None
            and (pr.attention or pr.ready or bool(pr.comments))
            and not (pr.parked or pr.acked)
        )

    for pr_id, pr in before.prs.items():
        if pr_alerting(pr) and not pr_alerting(after.prs.get(pr_id)):
            handled.add(("pr", pr_id))
    for url in (before.reviews or {}).keys() - (after.reviews or {}).keys():
        if after.reviews is not None:
            handled.add(("review", place_id(url)))
    for url, run in (before.runs or {}).items():
        new = (after.runs or {}).get(url)
        if run.alerting and (new is None or not new.alerting) and after.runs is not None:
            handled.add(("run", run.id))
    for url, issue in (before.issues or {}).items():
        new = (after.issues or {}).get(url)
        if issue.unread and (new is None or not new.unread) and after.issues is not None:
            handled.add(("issue", issue.id))
    for handoff_id, note in before.handoffs.items():
        new = after.handoffs.get(handoff_id)
        waiting_on_you = note.status in ("needs-you", "failed")
        if note.open and new is not None and new.closed_itself:
            # Closed by the hub, not read by the user: the news of its report stays.
            if waiting_on_you:
                handled.add(("handoff", handoff_id))
        elif note.open and (new is None or not new.open):
            handled.add(("handoff", handoff_id))
        elif waiting_on_you and (new is None or new.status not in ("needs-you", "failed")):
            handled.add(("handoff", handoff_id))
    for reminder_id, reminder in before.reminders.items():
        new = after.reminders.get(reminder_id)
        if reminder.due and (new is None or not new.due):
            handled.add(("reminder", reminder_id))
    return handled


def changed_resources(
    paths: Iterable[str], task_folders: Iterable[str], reminders: str, handoffs: str
) -> set[str]:
    """What a silent push tells the app to reload (API §11.2)."""
    folders = tuple(f"{f}/" for f in task_folders)
    changed: set[str] = set()
    for path in paths:
        if path.startswith(f"{PR_WATCH}/"):
            changed.add("dev")
        elif path.endswith("agents.json"):
            changed.add("tasks")
        elif path.startswith(f"{reminders}/"):
            changed.add("reminders")
        elif path.startswith(f"{handoffs}/"):
            changed.add("handoffs")
        elif path.startswith(folders):
            changed.add("tasks")
    return changed


def attention_count(world: World, scope: str, machine: str | None) -> int:
    """The count of a device's badge (API §5): PRs needing attention, runs failed in the
    last day, review requests, due reminders, run notes waiting or failed and handoffs open
    from another machine, in ``scope`` (``pro`` or ``all``)."""

    def counted(space: str) -> bool:
        return scope == "all" or space == "pro"

    count = sum(1 for pr in world.prs.values() if pr.attention and counted(pr.space))
    if counted(world.space("build")):
        count += sum(1 for run in (world.runs or {}).values() if run.alerting)
    if counted(world.space("review")):
        count += len(world.reviews or {})
    count += sum(1 for r in world.reminders.values() if r.due and counted(r.space))
    for note in world.handoffs.values():
        if not note.open or not counted(note.space):
            continue
        if note.run:
            count += note.status in ("needs-you", "failed")
        else:
            count += note.author != (machine or APP_AUTHOR)
    return count


# --- Reminders falling due ---------------------------------------------------------------


def reminder_moments(meta: dict[str, str], day: date) -> list[tuple[str, bool]]:
    """When the reminder falls due on ``day``: ``HH:MM`` times, each with whether the note
    gave it (a bare date comes at 09:00, as the reminders skill shows it in the morning)."""
    today = day.isoformat()
    until = meta.get("until", "")
    if until and until < today:
        return []
    on = meta.get("on", "")
    if meta.get("every"):
        try:
            first = date.fromisoformat(on[:10]) if on else None
        except ValueError:
            return []
        if (first is not None and first > day) or meta.get("done") == today:
            return []
        if not runs_on(meta["every"], first, day):
            return []
        timed = bool(meta.get("times", "").strip()) or len(on) > 10
        return [(t, timed) for t in times_of(meta) if _HHMM.match(t)]
    if not MOMENT.match(on) or on[:10] != today:
        return []
    if len(on) > 10:
        return [(on[11:16], True)] if _HHMM.match(on[11:16]) else []
    return [(DEFAULT_AT, False)]


def _first_line(text: str) -> str:
    for line in text.splitlines():
        line = line.strip().lstrip("-*# ").strip()
        if line:
            return _plain(line, EXCERPT_LIMIT)
    return ""


def reminder_events(
    files: Iterable[CachedFile], start: datetime, end: datetime, zone: ZoneInfo, space: SpaceRule
) -> list[Event]:
    """The reminders whose moment falls in ``(start, end]``, that moment as their
    occurrence."""
    found: list[Event] = []
    local_start, local_end = start.astimezone(zone), end.astimezone(zone)
    days = [local_start.date() + timedelta(days=i) for i in range(2)]
    days = [d for d in days if d <= local_end.date()]
    for cached in files:
        meta, details = cached.note
        if not meta:
            continue
        for day in days:
            for at, timed in reminder_moments(meta, day):
                hour, minute = int(at[:2]), int(at[3:])
                moment = datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone)
                if not local_start < moment <= local_end:
                    continue
                found.append(
                    Event(
                        kind="reminder.due",
                        item_id=cached.id,
                        space=space("reminder", {**meta, "body": details}),
                        title=_plain(meta.get("title") or cached.id, TITLE_LIMIT),
                        body=_first_line(details),
                        thread="reminders",
                        url=f"hub://reminder/{cached.id}",
                        level="time-sensitive" if timed else "active",
                        occurrence=moment.isoformat(),
                    )
                )
    return found


# --- Device preferences and payloads -----------------------------------------------------


@dataclass(frozen=True)
class Prefs:
    categories: dict[str, bool]
    # No text of any item on the lock screen: the push says only that something is new.
    hide_titles: bool
    badge: str
    bundle_id: str | None = None
    locale: str | None = None
    # A Pro item's text never travels in the push itself; with this off, the app fetches
    # it to show it (its notification service extension), else the generic text stays.
    hide_work_titles: bool = True

    @classmethod
    def of(cls, stored: dict[str, Any]) -> Prefs:
        categories = dict(CATEGORIES)
        raw = stored.get("categories")
        for key, value in (raw if isinstance(raw, dict) else {}).items():
            if key in categories and isinstance(value, bool):
                categories[key] = value
        badge = stored.get("badge")
        hide = stored.get("hide_titles")
        work = stored.get("hide_work_titles")
        return cls(
            categories,
            hide if isinstance(hide, bool) else False,
            badge if badge in BADGES else "all",
            stored.get("bundle_id") if isinstance(stored.get("bundle_id"), str) else None,
            stored.get("locale") if isinstance(stored.get("locale"), str) else None,
            work if isinstance(work, bool) else True,
        )

    def as_json(self) -> dict[str, Any]:
        return {
            "categories": self.categories,
            "hide_titles": self.hide_titles,
            "hide_work_titles": self.hide_work_titles,
            "badge": self.badge,
            "bundle_id": self.bundle_id,
            "locale": self.locale,
        }

    def withholds(self, event: Event, relayed: bool) -> bool:
        """The push carries a generic text instead of the item's: relayed, a device that
        hides every title, or a Pro item."""
        return relayed or self.hide_titles or event.space == "pro"

    def fetches(self, event: Event) -> bool:
        """The app may fetch the withheld text to show it (``mutable-content``)."""
        return not self.hide_titles and not (event.space == "pro" and self.hide_work_titles)


def collapse_id(family: str, item: str) -> str:
    """``<family>:<item id>``; Apple allows 64 bytes, so a long id is hashed."""
    value = f"{family}:{item}"
    if len(value.encode()) <= 64:
        return value
    return f"{family}:{hashlib.sha256(item.encode()).hexdigest()[:32]}"


def alert_payload(
    event: Event,
    notification_id: str,
    prefs: Prefs,
    badge: int | None,
    s: Strings,
    relayed: bool = False,
) -> dict[str, Any]:
    """The push for one device. Relayed, for a device that hides titles, or for a Pro
    item, it carries a generic text and the notification's id only: the app asks the hub
    for the real text (``mutable-content``, its notification service extension) when the
    device lets it (``Prefs.fetches``), else the generic text stays on the lock screen."""
    level = event.interruption
    hidden = prefs.withholds(event, relayed)
    aps: dict[str, Any] = {"interruption-level": level}
    if hidden:
        aps["alert"] = {"title": s.hub_push_hidden_title, "body": s.hub_push_hidden_body}
        aps["thread-id"] = HIDDEN_THREAD
        if prefs.fetches(event):
            aps["mutable-content"] = 1
        if relayed:
            aps["category"] = event.kind
    else:
        alert = {"title": _plain(event.title, TITLE_LIMIT)}
        if event.subtitle:
            alert["subtitle"] = _plain(event.subtitle, TITLE_LIMIT)
        if event.body:
            alert["body"] = _plain(event.body, BODY_LIMIT)
        aps["alert"] = alert
        aps["category"] = event.kind
        aps["thread-id"] = event.thread or event.family
    if badge is not None:
        aps["badge"] = badge
    if level != "passive":
        aps["sound"] = "default"
    if relayed:
        return relay_payload({"aps": aps, "ref": notification_id})
    hub: dict[str, Any] = {"n": notification_id}
    if not hidden:
        hub.update({"kind": event.kind, "space": event.space, "id": event.item_id})
        if event.url:
            hub["url"] = event.url
    return {"aps": aps, "hub": hub}


def alert_push(
    event: Event,
    notification_id: str,
    target: PushTarget,
    badge: int | None,
    now: float,
    s: Strings,
    relayed: bool = False,
) -> Push:
    prefs = Prefs.of(target.prefs)
    payload = alert_payload(event, notification_id, prefs, badge, s, relayed)
    hidden = prefs.withholds(event, relayed)
    item = hashlib.sha256(event.item_id.encode()).hexdigest()[:32] if hidden else event.item_id
    return Push(
        token=target.token,
        environment=target.environment,
        payload=payload,
        push_type="alert",
        priority=5 if event.interruption == "passive" else 10,
        collapse_id=collapse_id("hub" if hidden else event.family, item),
        expiration=int(now) + 24 * 3600,
    )


def badge_push(target: PushTarget, badge: int, now: float) -> Push:
    """Only the app icon's count: no banner, no sound, nothing to wake the app for. Unlike a
    silent push, the system applies it at once and does not hold it back."""
    return Push(
        token=target.token,
        environment=target.environment,
        payload={"aps": {"badge": badge}},
        push_type="alert",
        priority=5,
        collapse_id="badge",
        expiration=int(now) + 3600,
    )


def silent_payload(changed: Iterable[str], cleared: Iterable[str]) -> dict[str, Any]:
    return {
        "aps": {"content-available": 1},
        "hub": {"changed": sorted(set(changed)), "cleared": list(dict.fromkeys(cleared))},
    }


def locate_payload(request_id: str, relayed: bool) -> dict[str, Any]:
    """A silent push asking for a fresh position (hub_locate.py). The relay lets only
    ``aps`` and ``ref`` through, so the request id rides as ``ref`` there; straight to Apple
    it is ``hub.locate``, and ``changed: ["location"]`` gets an older app to send a fresh
    position all the same (without the id)."""
    if relayed:
        return relay_payload({"aps": {"content-available": 1}, "ref": request_id})
    return {
        "aps": {"content-available": 1},
        "hub": {"changed": ["location"], "cleared": [], "locate": request_id},
    }


# --- The push center ---------------------------------------------------------------------


class Transport(Protocol):
    """Where pushes leave: Apple directly (``ApnsClient``) or the relay (``RelayClient``)."""

    @property
    def topic(self) -> str | None: ...

    async def send(self, push: Push) -> ApnsResult: ...

    async def aclose(self) -> None: ...


SEND_WORKERS = 2
SILENT_DELAY_SECONDS = 5.0
# Ids a silent push carries at most: Apple refuses a payload over 4 KB.
MAX_CLEARED = 100
# After a gap (a restart, the server asleep, a long pause), reminders are sent for this
# long back.
REMINDER_CATCH_UP = timedelta(minutes=15)
REMINDERS_CHECKED = "push.reminders_checked"
# How long a shutdown waits for the pushes still queued.
FLUSH_TIMEOUT_SECONDS = 5.0


def _perso(kind: str, item: Mapping[str, Any]) -> str:
    return "perso"


class PushCenter:
    """Turns events into pushes for every registered device and sends them in the
    background. Without a transport (``HUB_PUSH=off``) nothing is computed or sent."""

    def __init__(
        self,
        store: HubStore,
        transport: Transport | None,
        timezone: str,
        space: SpaceRule = _perso,
        cache: HubCache | None = None,
        language: str = "en",
        relayed: bool = False,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.store = store
        self.transport = transport
        self.zone = ZoneInfo(timezone)
        self.space = space
        self.cache = cache
        self.strings = strings(language)
        self.relayed = relayed
        self._clock = clock
        self._queue: asyncio.Queue[tuple[str, Push]] = asyncio.Queue()
        self._changed: set[str] = set()
        # The last count each device's icon was sent, so a badge push goes only on a change.
        self._badges: dict[str, int] = {}
        self._cleared: list[str] = []
        self._silent_wake = asyncio.Event()
        self._tasks: list[asyncio.Task[None]] = []
        self._was_ready = cache.ready if cache is not None else False
        self._reminders_checked = clock()
        # The food journal, once serve_meals hands it over (watch_meals).
        self.meals: MealStore | None = None
        # The followed repositories (followed_repos), once the dev activity hands them over.
        self.followed: Any = None
        if self.enabled and cache is not None:
            cache.subscribe(self.on_changes)

    @property
    def enabled(self) -> bool:
        return self.transport is not None

    def _now_local(self) -> datetime:
        return self._clock().astimezone(self.zone)

    def _files(self) -> dict[str, CachedFile]:
        if self.cache is None:
            return {}
        return {c.path: c for c in self.cache.folder("", recursive=True)}

    def _read(self, files: Mapping[str, CachedFile], at: datetime) -> World:
        if self.cache is None:
            return World()
        world = read_world(files, at, self.space, self.cache.reminders, self.cache.handoffs)
        if self.followed is not None:
            return followed_only(world, self.followed.allows)
        return world

    def world(self, files: Mapping[str, CachedFile] | None = None) -> World:
        return self._read(self._files() if files is None else files, self._now_local())

    # --- Inputs ------------------------------------------------------------------------

    async def on_changes(self, changes: list[Change], why: str) -> None:
        """A cache listener: the diff's events and the items handled since. A copy that
        was never listed whole before (an empty start) is a baseline, not news."""
        ready_before, self._was_ready = self._was_ready, self.cache is not None and self.cache.ready
        if not changes or not ready_before or self.cache is None:
            return
        after_files = self._files()
        before_files = dict(after_files)
        for change in changes:
            if change.old is None:
                before_files.pop(change.path, None)
            else:
                before_files[change.path] = change.old
        now = self._now_local()
        before, after = self._read(before_files, now), self._read(after_files, now)
        cleared = self.store.clear_notifications(sorted(handled_between(before, after)))
        for event in events_between(before, after, self.strings):
            self.notify(event, after)
        changed = changed_resources(
            [c.path for c in changes],
            self.cache.task_folders(),
            self.cache.reminders,
            self.cache.handoffs,
        )
        self.refresh_devices(changed, cleared)
        log.info("Hub push: %s change of %d files", why, len(changes))

    def watch_meals(self, store: MealStore) -> None:
        """Pushes for the food journal: a silent refresh on each background estimate or
        advice, and ``meal.estimated`` once a day's estimates land. The store may tell from
        another thread, so its news reaches this loop through ``call_soon_threadsafe``; whether
        the day is settled is read when the store tells, as later another estimate may have
        ended too and both would announce the day."""
        self.meals = store
        loop = asyncio.get_running_loop()

        def estimated(meal: dict[str, Any]) -> None:
            settled = store.settled(_str(meal.get("date")), but=_str(meal.get("id")))
            loop.call_soon_threadsafe(self.on_meal_estimated, meal, settled)

        store.on_estimated.append(estimated)
        store.on_advised.append(
            lambda day, advice, landed: loop.call_soon_threadsafe(
                self.on_meal_advised, day, advice, landed
            )
        )

    def on_meal_estimated(self, meal: dict[str, Any], settled: bool | None = None) -> None:
        """A meal the background estimate filled in. Once no other meal of that day is
        still being estimated (``settled``, read now when not given), the day's estimates
        are announced, after the day's advice when there is an adviser (``on_meal_advised``)."""
        if self.meals is None or not isinstance(meal.get("date"), str):
            return
        day = meal["date"]
        if settled is None:
            settled = self.meals.settled(day, but=_str(meal.get("id")))
        if settled and self.meals.adviser is None:
            self._announce_meals(day, None)
            return
        self.refresh_devices({"meals"}, [])

    def on_meal_advised(self, day: str, advice: dict[str, Any] | None, landed: bool) -> None:
        """The day's advice was made (None: it failed). When the day's estimates just
        landed, they are announced with its verdict; the apps refresh either way."""
        if self.meals is None:
            return
        if landed:
            self._announce_meals(day, advice)
            return
        self.refresh_devices({"meals"}, [])

    def _announce_meals(self, day: str, advice: dict[str, Any] | None) -> None:
        """``meal.estimated`` for the day (off by default on every device, API §11.3); its
        text follows the rules of every push: generic when relayed, hidden for a device
        that hides titles or when the user made meals Pro."""
        assert self.meals is not None
        totals = self.meals.day(day)["totals"]
        count = totals.get("estimated") or 0
        if count:
            s = self.strings
            body = s.hub_push_meals_body.format(
                count=count, protein=round(totals.get("protein_g") or 0)
            )
            headline = _str((advice or {}).get("headline")).strip()
            self.notify(
                Event(
                    kind="meal.estimated",
                    item_id=day,
                    space=self.space("meal", {}),
                    title=s.hub_push_meals_title,
                    body=f"{body} · {headline}" if headline else body,
                    thread="meals",
                    url=f"hub://meals/{day}",
                )
            )
        self.refresh_devices({"meals"}, [])

    def check_reminders(self, start: datetime, end: datetime) -> int:
        """Sends the reminders falling due in ``(start, end]``; answers how many."""
        if self.cache is None:
            return 0
        files = self.cache.folder(self.cache.reminders)
        found = reminder_events(files, start, end, self.zone, self.space)
        world: World | None = None
        sent = 0
        for event in found:
            world = world or self.world()
            sent += self.notify(event, world) is not None
        return sent

    def _last_check(self) -> datetime:
        """When the reminders were last checked, by this process or the one before it."""
        stored = self.store.state(REMINDERS_CHECKED)
        try:
            checked = datetime.fromisoformat(stored) if stored else None
        except ValueError:
            checked = None
        now = self._clock()
        if checked is None or checked.tzinfo is None or checked > now:
            return now
        return checked

    def check_day(self, start: datetime, end: datetime) -> int:
        """When the server's day changes in ``(start, end]``, the PRs an ack ending with
        the day turns to attention or ready again, no file changing: once per PR and day.
        Answers how many were sent."""
        if self.cache is None:
            return 0
        before_at, after_at = start.astimezone(self.zone), end.astimezone(self.zone)
        if before_at.date() == after_at.date():
            return 0
        files = self._files()
        before, after = self._read(files, before_at), self._read(files, after_at)
        day = after_at.date().isoformat()
        sent = 0
        for event in events_between(before, after, self.strings):
            if event.kind in DAY_EVENTS:
                sent += self.notify(replace(event, occurrence=day), after) is not None
        return sent

    def check_minute(self) -> None:
        """Sends what fell due since the last check (reminders 15 minutes back at most, the
        acks that ended with a day), and remembers the check in hub.sqlite so a restart
        catches up what it missed."""
        now = self._clock()
        last = self._reminders_checked
        self.check_reminders(max(last, now - REMINDER_CATCH_UP), now)
        self.check_day(last, now)
        self._reminders_checked = now
        self.store.set_state(REMINDERS_CHECKED, now.isoformat())

    # --- Fan-out -----------------------------------------------------------------------

    def checked(self, event: Event) -> Event:
        """The event Pro when its own words (title, subtitle, body, link) name confidential
        work, whatever the item it came from was judged: a branch, a pipeline or a comment
        line may name what the item's address did not."""
        if event.space == "pro":
            return event
        kind = EVENT_KINDS.get(event.family)
        if kind is None:
            return event
        words = {
            "title": event.title,
            "subtitle": event.subtitle,
            "body": event.body,
            "url": event.url or "",
        }
        try:
            pro = self.space(kind, words) == "pro"
        except Exception:
            # An event the rule cannot judge is kept off the lock screen.
            log.exception("Hub push %s: the space rule failed, sent as Pro", event.kind)
            pro = True
        return replace(event, space="pro") if pro else event

    def notify(self, event: Event, world: World | None = None) -> str | None:
        """Queues the event for every device that wants it; answers the notification id,
        None when no device does or it was sent already."""
        if not self.enabled:
            return None
        event = self.checked(event)
        if event.occurrence is not None and self.store.notified(
            event.kind, event.item_id, event.occurrence
        ):
            log.info("Hub push %s skipped: sent already", event.kind)
            return None
        wanted = []
        for target in self.store.push_targets():
            prefs = Prefs.of(target.prefs)
            if not prefs.categories.get(event.category, False):
                continue
            if event.skip_machine and (target.machine or APP_AUTHOR) == event.skip_machine:
                continue
            wanted.append((target, prefs))
        if not wanted:
            return None
        notification = self.store.add_notification(
            event.kind,
            event.item_id,
            event.space,
            event.title,
            event.subtitle,
            event.body,
            event.occurrence or "",
        )
        world = world if world is not None else self.world()
        now = time.time()
        for target, prefs in wanted:
            badge = (
                None
                if prefs.badge == "none"
                else attention_count(world, prefs.badge, target.machine)
            )
            if badge is not None:
                self._badges[target.device_id] = badge
            push = alert_push(
                event, notification.id, target, badge, now, self.strings, self.relayed
            )
            self._queue.put_nowait((target.device_id, push))
        log.info("Hub push %s queued for %d devices", event.kind, len(wanted))
        return notification.id

    def refresh_devices(self, changed: Iterable[str], cleared: Iterable[str]) -> None:
        """A silent push soon, gathering what changes meanwhile."""
        if not self.enabled:
            return
        changed, cleared = set(changed), list(cleared)
        if not changed and not cleared:
            return
        self._changed |= changed
        self._cleared += [n for n in cleared if n not in self._cleared]
        self._silent_wake.set()

    async def locate(self, device_ids: Iterable[str], request_id: str, wait_seconds: float) -> int:
        """Asks these devices, silently, for a fresh position; back, how many pushes Apple
        (or the relay) took. Sent at once, not queued: the caller waits for the answer."""
        if not self.enabled:
            return 0
        wanted = set(device_ids)
        payload = locate_payload(request_id, self.relayed)
        expires = int(time.time() + wait_seconds)
        taken = 0
        for target in self.store.push_targets():
            if target.device_id not in wanted:
                continue
            push = Push(target.token, target.environment, payload, "background", 5, None, expires)
            result = await self._send(target.device_id, push)
            taken += result is not None and result.ok
        return taken

    def _silent_pushes(self) -> list[tuple[str, Push]]:
        changed, cleared = self._changed, self._cleared[-MAX_CLEARED:]
        self._changed, self._cleared = set(), []
        self._silent_wake.clear()
        if not changed and not cleared:
            return []
        payload = silent_payload(changed, cleared)
        now = time.time()
        expires = int(now) + 3600
        targets = self.store.push_targets()
        pushes = [
            (
                target.device_id,
                Push(target.token, target.environment, payload, "background", 5, None, expires),
            )
            for target in targets
        ]
        return pushes + self._badge_pushes(targets, now)

    def _badge_pushes(self, targets: list[PushTarget], now: float) -> list[tuple[str, Push]]:
        """A badge-only push to each device whose count moved since the last one it got: a
        silent push may never wake the app, so the icon would keep an old count."""
        wanting = [(t, Prefs.of(t.prefs)) for t in targets]
        wanting = [(t, p) for t, p in wanting if p.badge != "none"]
        if not wanting:
            return []
        try:
            world = self.world()
        except Exception:
            log.exception("Hub push: the badge counts could not be computed")
            return []
        pushes = []
        for target, prefs in wanting:
            badge = attention_count(world, prefs.badge, target.machine)
            if self._badges.get(target.device_id) == badge:
                continue
            self._badges[target.device_id] = badge
            pushes.append((target.device_id, badge_push(target, badge, now)))
        return pushes

    # --- Sending -----------------------------------------------------------------------

    async def _send(self, device_id: str, push: Push) -> ApnsResult | None:
        assert self.transport is not None
        size = len(json.dumps(push.payload, ensure_ascii=False, separators=(",", ":")).encode())
        if size > MAX_PAYLOAD_BYTES:
            log.warning("Hub push to %s dropped: its payload is %d bytes", device_id, size)
            return None
        try:
            result = await self.transport.send(push)
            if result.gone:
                self.store.forget_apns_token(push.token)
                log.info(
                    "Hub push: %s's APNs token is gone (%s), cleared", device_id, result.reason
                )
            elif not result.ok:
                log.warning(
                    "Hub push to %s refused: %s %s", device_id, result.status, result.reason or ""
                )
        except Exception:
            log.exception("Hub push to %s failed", device_id)
            return None
        return result

    async def flush(self) -> list[ApnsResult | None]:
        """Sends everything queued now, the silent push included (tests, shutdown)."""
        results = []
        while not self._queue.empty():
            results.append(await self._send(*self._queue.get_nowait()))
        for device_id, push in self._silent_pushes():
            results.append(await self._send(device_id, push))
        return results

    async def _sender(self) -> None:
        while True:
            device_id, push = await self._queue.get()
            try:
                await self._send(device_id, push)
            except Exception:
                log.exception("the hub's push sender failed")

    async def _silent(self) -> None:
        while True:
            await self._silent_wake.wait()
            await asyncio.sleep(SILENT_DELAY_SECONDS)
            try:
                for device_id, push in self._silent_pushes():
                    await self._send(device_id, push)
            except Exception:
                log.exception("the hub's silent push failed")

    async def _minutes(self) -> None:
        while True:
            now = self._clock()
            await asyncio.sleep(60.5 - now.second - now.microsecond / 1e6)
            try:
                self.check_minute()
            except Exception:
                log.exception("the hub's reminder check failed")

    def start(self) -> None:
        """The background workers; nothing to start without a transport."""
        if not self.enabled or self._tasks:
            return
        try:
            self._reminders_checked = self._last_check()
        except Exception:
            log.exception("the hub's last reminder check could not be read")
            self._reminders_checked = self._clock()
        self._tasks = [asyncio.create_task(self._sender()) for _ in range(SEND_WORKERS)]
        self._tasks.append(asyncio.create_task(self._silent()))
        self._tasks.append(asyncio.create_task(self._minutes()))
        if isinstance(self.transport, RelayClient) and self._relay_wanted(self.transport):
            self._tasks.append(asyncio.create_task(self._register_with_relay(self.transport)))

    def _relay_wanted(self, relay: RelayClient) -> bool:
        """Registered at start only when a device already asked for pushes and the
        registration was lost: a hub no phone wants pushes from (a test run, a demo, a server
        just installed) never registers with the relay. The first device's push
        registration (``PUT /devices/me/push``) registers the hub otherwise."""
        if relay.hub_id is not None:
            return False
        try:
            return bool(self.store.push_targets())
        except Exception:
            log.exception("the hub's push devices could not be read")
            return False

    @staticmethod
    async def _register_with_relay(relay: RelayClient) -> None:
        try:
            await relay.register()
        except Exception:
            log.exception("the hub's registration with the push relay failed")

    async def aclose(self) -> None:
        """Sends what is still queued, for a few seconds at most, then stops."""
        if self._tasks:
            try:
                await asyncio.wait_for(self.flush(), FLUSH_TIMEOUT_SECONDS)
            except TimeoutError:
                log.warning("Hub push: shutdown left queued pushes unsent")
            except Exception:
                log.exception("the hub's last pushes failed")
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task
        self._tasks = []
        if self.transport is not None:
            await self.transport.aclose()


# --- Routes ------------------------------------------------------------------------------

router = APIRouter(prefix=ROUTE, include_in_schema=False)
_APNS_TOKEN = re.compile(r"(?:[0-9a-f]{2}){16,100}")
_NOTIFICATION_ID = re.compile(r"n_[0-9a-f]{24}")
_LOCALE = re.compile(r"[A-Za-z]{2,8}(?:[-_][A-Za-z0-9]{1,8}){0,4}")


def push_center(request: Request) -> PushCenter:
    """The push center, for the push routes; 503 when pushes are off (API §11.3)."""
    center: PushCenter | None = getattr(request.app.state, "hub_push", None)
    if center is None or not center.enabled:
        raise HubError(503, "disabled", "Push notifications are not set up on this server.")
    return center


def _registration(body: dict[str, Any], bundle_id: str | None) -> tuple[str, str, dict[str, Any]]:
    token = body.get("apns_token")
    if not isinstance(token, str) or not _APNS_TOKEN.fullmatch(token.strip().lower()):
        raise invalid("apns_token", "apns_token is the device token in hexadecimal.")
    environment = choice_field(body, "environment", ENVIRONMENTS)
    sent_bundle = text_field(body, "bundle_id", 155)
    if bundle_id is not None and sent_bundle is not None and sent_bundle != bundle_id:
        raise invalid("bundle_id", f"This server sends to {bundle_id} only.")
    locale = text_field(body, "locale", 35)
    if locale is not None and not _LOCALE.fullmatch(locale):
        raise invalid("locale", "locale is a language tag such as en-US.")
    categories = body.get("categories", {})
    if not isinstance(categories, dict):
        raise invalid("categories", "categories maps each category to true or false.")
    for key, value in categories.items():
        if key in CATEGORIES and not isinstance(value, bool):
            raise invalid("categories", f"categories.{key} must be true or false.")
    hide = body.get("hide_titles", False)
    if not isinstance(hide, bool):
        raise invalid("hide_titles", "hide_titles must be true or false.")
    work = body.get("hide_work_titles", True)
    if not isinstance(work, bool):
        raise invalid("hide_work_titles", "hide_work_titles must be true or false.")
    badge = body.get("badge", "all")
    if badge not in BADGES:
        raise invalid("badge", f"badge must be one of: {', '.join(BADGES)}.")
    prefs = Prefs.of(
        {
            "categories": categories,
            "hide_titles": hide,
            "hide_work_titles": work,
            "badge": badge,
            "bundle_id": bundle_id or sent_bundle,
            "locale": locale,
        }
    )
    return token.strip().lower(), environment, prefs.as_json()


@router.put("/devices/me/push")
async def register_push(request: Request, me: AppDevice) -> Response:
    center = push_center(request)
    assert center.transport is not None
    body = await read_json(request)
    token, environment, prefs = _registration(body, center.transport.topic)
    device = hub_store(request).set_push(me.id, token, environment, prefs)
    if device is None:
        raise not_found("No such device.")
    log.info("Hub device %s registered for %s pushes", me.id, environment)
    content: dict[str, Any] = {"device": device.as_json(me=me.id)}
    relay = center.transport if isinstance(center.transport, RelayClient) else None
    if relay is not None:
        # Never fails the registration: a token the relay missed is registered again when a
        # push to it is refused.
        await relay.add_device(token)
        if relay.hub_id:
            content["relay_hub"] = relay.hub_id
    return respond(request, content)


@router.delete("/devices/me/push")
async def unregister_push(request: Request, me: AppDevice) -> Response:
    center = push_center(request)
    if isinstance(center.transport, RelayClient):
        token = next(
            (t.token for t in hub_store(request).push_targets() if t.device_id == me.id), None
        )
        if token:
            await center.transport.remove_device(token)
    hub_store(request).clear_push(me.id)
    log.info("Hub device %s unregistered from pushes", me.id)
    return no_content()


@router.get("/notifications/{notification_id}")
async def read_notification(notification_id: str, request: Request, me: AppDevice) -> Response:
    push_center(request)
    found = (
        hub_store(request).notification(notification_id)
        if _NOTIFICATION_ID.fullmatch(notification_id)
        else None
    )
    if found is None:
        raise not_found("No such notification, or it is older than 7 days.")
    content = {
        "title": found.title,
        "subtitle": found.subtitle,
        "body": found.body,
        "kind": found.kind,
        "id": found.item_id,
        "space": found.space,
    }
    return respond(request, content)
