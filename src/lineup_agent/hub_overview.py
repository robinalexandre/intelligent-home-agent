"""``GET /overview`` (docs/hub-api.md §5): what Today, the widgets and the menu bar show, in
one call. What needs the user comes first, by severity then age; then what runs, what is
new, what ended since yesterday, what is ready, today's reminders, tasks, meals and last
workout, and the latest sessions.

The items come from the same places as their own routes: the dev activity from
``hub_dev``, the notes (reminders, handoffs, the assistants' tasks) from the notes
repository's copy, the meals and workouts from their stores, the sessions from
``sessions.sqlite``. A source that is not set up leaves its sections empty; the rest
renders. A feature added later brings its items through ``extra_sections``.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Mapping
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request, Response

from lineup_agent import hub_notes, hub_prs
from lineup_agent.hub import APP_AUTHOR, ROUTE, AppDevice, respond
from lineup_agent.hub_cache import CachedFile, HubCache
from lineup_agent.hub_dev import Context, DevView, context_of, dev_view
from lineup_agent.hub_features import BY_NAME, is_off, switches
from lineup_agent.hub_sessions import Filters
from lineup_agent.hub_space import SpaceScope, in_scope, space_settings
from lineup_agent.hub_store import iso
from lineup_agent.tools.assistant_reminders import is_due, runs_on, times_of
from lineup_agent.workout_schedule import schedule_out

# What a later feature adds to the overview (its own needs, runs, news): a callable that
# takes the request and the context and gives lists of items by section, registered in
# ``app.state.hub_overview_extras``.
OverviewExtra = Callable[[Request, "Context"], Awaitable[dict[str, list[dict[str, Any]]]]]
# Gives the space of an item of a kind from its front matter (the user's rule set).
SpaceRule = Callable[[str, Mapping[str, Any]], str]

# The order of "Needs you" (API §5).
HANDOFF_WAITING, PR_ATTENTION, RUN_FAILED, REVIEW, REMINDER_DUE, HANDOFF_ELSEWHERE = range(1, 7)
# Items of the other lists carry no rank.
NO_RANK = 0
RECENT_SESSIONS = 3
# How far ahead a repeating reminder's next time is looked for.
LOOKAHEAD_DAYS = 400
FINISHED = ("succeeded", "partially succeeded")
# How long a run that succeeded stays in "news".
RUN_NEWS = timedelta(hours=2)
# How long a PR's or an issue's news stays there, a merged or closed one aside.
NEWS_KEPT = timedelta(hours=24)
_MERGED = ("merged", "completed")
_DEV_ERROR = {
    "refreshed_at": None,
    "refreshed_by": None,
    "stale": True,
    "low_power": False,
    "errors": ["The dev activity could not be read."],
}
# What the overview says of both hosts when the dev activity failed: the rest renders.
DEV_DOWN = {host: _DEV_ERROR for host in hub_prs.HOSTS}

log = logging.getLogger(__name__)
router = APIRouter(prefix=ROUTE, include_in_schema=False)


def _item(
    kind: str,
    item_id: str,
    space: str,
    title: str,
    reason: str,
    tone: str,
    *,
    severity: int = NO_RANK,
    ref: str | None = None,
    host: str | None = None,
    at: str | None = None,
    unread: bool = False,
    also: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "kind": kind,
        "id": item_id,
        "space": space,
        "title": title,
        "ref": ref,
        "reason": reason,
        "severity": severity,
        "tone": tone,
        "host": host,
        "at": at,
        "unread": unread,
        "also": also or [],
    }


def _local(value: str | None, zone: ZoneInfo) -> str | None:
    """A note's local ``YYYY-MM-DD[ HH:MM]`` as an instant (a bare day: its start)."""
    if not value:
        return None
    try:
        moment = datetime.strptime(value, "%Y-%m-%d %H:%M" if len(value) > 10 else "%Y-%m-%d")
    except ValueError:
        return None
    return iso(moment.replace(tzinfo=zone))


# --- Reminders and the assistants' tasks -------------------------------------------------


def next_time(meta: dict[str, str], now: datetime) -> str | None:
    """The next time a reminder or task comes after ``now`` (local, naive), as
    ``YYYY-MM-DD HH:MM`` (or the bare day of a one-off set for a day); None when none is
    left (a one-off whose time passed, a repeat past its ``until``)."""
    until = meta.get("until", "")
    today = now.date()
    if not meta.get("every"):
        start = meta.get("on", "")
        moment = start if len(start) > 10 else f"{start} 00:00"
        return start if start and moment > f"{now:%Y-%m-%d %H:%M}" else None
    try:
        first = date.fromisoformat(meta["on"][:10]) if meta.get("on") else None
    except ValueError:
        return None
    hours = sorted(times_of(meta))
    for offset in range(LOOKAHEAD_DAYS):
        day = today + timedelta(days=offset)
        if until and f"{day}" > until:
            return None
        if (first is not None and day < first) or not runs_on(meta["every"], first, day):
            continue
        for hour in hours:
            if offset == 0 and (meta.get("done") == f"{day}" or hour <= f"{now:%H:%M}"):
                continue
            return f"{day} {hour}"
    return None


def note_state(meta: dict[str, str], now: datetime) -> str:
    if is_due(meta, now):
        return "due"
    if meta.get("until") and meta["until"] < f"{now:%Y-%m-%d}":
        return "expired"
    return "later"


def _due_at(meta: dict[str, str], now: datetime, zone: ZoneInfo) -> str | None:
    """When a due reminder became due: its ``on``, or today's first time for a repeat."""
    if meta.get("every"):
        return _local(f"{now:%Y-%m-%d} {min(times_of(meta))}", zone)
    return _local(meta.get("on"), zone)


def _present(value: str | None) -> str | None:
    return value if value and value.lower() != "none" else None


def _today_time(
    meta: dict[str, str], task: dict[str, Any], today: str, now: datetime
) -> str | None:
    """When a task runs today: now when it is due, else the next time when that is today."""
    if task["state"] == "due":
        return min(times_of(meta))
    upcoming = next_time(meta, now)
    if not upcoming or upcoming[:10] != today:
        return None
    return upcoming[11:16] or "00:00"


def tasks_today(cache: HubCache, now: datetime, space: SpaceRule) -> list[dict[str, Any]]:
    """The tasks the assistants run today, by time, shaped and with their digest links
    counted as ``GET /tasks`` gives them (``hub_notes.task_item``)."""
    today = f"{now:%Y-%m-%d}"
    waiting = hub_notes._waiting_tasks(cache)
    gathers, folded_into = hub_notes._digests_of(waiting, now)
    found: list[tuple[str, dict[str, Any]]] = []
    for cached, agent in waiting:
        meta = cached.note[0]
        if not meta or note_state(meta, now) == "expired":
            continue
        task = hub_notes.task_item(cached, agent, now, space, False, gathers, folded_into)
        if task["state"] not in ("due", "later"):
            continue
        at = _today_time(meta, task, today, now)
        if at is not None:
            found.append((at, task))
    found.sort(key=lambda item: (item[0], item[1]["title"]))
    return [task for _, task in found]


# --- The sections ------------------------------------------------------------------------


def _pr_item(pr: dict[str, Any], reason: str, tone: str, severity: int = NO_RANK) -> dict:
    return _item(
        "pr",
        pr["id"],
        pr["space"],
        pr["title"],
        reason,
        tone,
        severity=severity,
        ref=f"{pr['repo']} #{pr['number']}",
        host=pr["host"],
        at=pr["updated"] or pr["checked"],
        unread=pr["unread"] > 0,
    )


def _build_item(build: dict[str, Any], reason: str, tone: str, severity: int = NO_RANK) -> dict:
    return _item(
        "build",
        build["id"],
        build["space"],
        build["pipeline"],
        reason,
        tone,
        severity=severity,
        ref=f"{build['repo']} · {build['branch']}" if build["branch"] else build["repo"],
        host=build["host"],
        at=build["ended"] or build["started"] or build["queued"],
    )


def _attention_reason(pr: dict[str, Any]) -> str:
    if pr["waiting_code"] in hub_prs.attention_codes(pr):
        return pr["waiting_code"]
    # Someone else's conflict is theirs: what asks the user there is a comment.
    return "conflict_fix" if pr["conflicts"] and hub_prs.authored(pr) else "unread_comment"


def _review_item(review: dict[str, Any]) -> dict[str, Any]:
    return _item(
        "review",
        review["id"],
        review["space"],
        review["title"],
        "review_requested",
        "pending",
        severity=REVIEW,
        ref=f"{review['repo']} #{review['number']}",
        host=review["host"],
        at=review["updated"],
    )


def _asked_pr_item(pr: dict[str, Any]) -> dict[str, Any]:
    """A followed PR whose review is requested from the user: one row for both, opening the
    PR's full detail, "review requested · CI failing"."""
    also: list[str] = []
    severity, tone = REVIEW, "pending"
    if pr["ci_state"] == "failed":
        also.append("ci_failing")
    if pr["attention"]:
        severity, tone = PR_ATTENTION, "attention"
        if (reason := _attention_reason(pr)) != "ci_fix":
            also.append(reason)
    item = _pr_item(pr, "review_requested", tone, severity)
    item["also"] = also
    return item


def _news_reason(changes: list[dict[str, Any]]) -> str | None:
    """What a PR's unread changes say, the most telling first; None for CI steps alone."""
    statuses = [c["text"].rpartition(" -> ")[2] for c in changes if c["kind"] == "status"]
    if any(s in _MERGED for s in statuses):
        return "merged"
    if any(s in hub_prs.FINAL for s in statuses):
        return "closed"
    kinds = {c["kind"] for c in changes}
    if "vote" in kinds:
        return "voted"
    if _green_again(changes):
        return "ci_green"
    return "commented" if "comment" in kinds else None


def _green_again(changes: list[dict[str, Any]]) -> bool:
    """CI's last word among the changes is green, after a failure among them: the newer one
    tells it alone, and a green with no failure before it is the PR's normal state."""
    said = [
        c["kind"]
        for c in changes
        if c["kind"] == "ci_green" or (c["kind"] == "check" and c["text"].startswith("CI failed"))
    ]
    return bool(said) and said[-1] == "ci_green" and "check" in said


def _ended(pr: dict[str, Any]) -> str | None:
    """A merged or closed PR is news whatever changed on it."""
    if pr["waiting_code"] not in hub_prs.FINAL:
        return None
    return "merged" if pr["status"] in _MERGED else "closed"


def still_news(reason: str, at: datetime | None, ctx: Context) -> bool:
    """News fades by itself: a PR or an issue merged or closed at the end of the user's day
    (``TIMEZONE``), anything else ``NEWS_KEPT`` after it came; with no time known it stays."""
    if at is None:
        return True
    if reason in ("merged", "closed"):
        return at.astimezone(ctx.zone).date() >= ctx.now.astimezone(ctx.zone).date()
    return ctx.now - at <= NEWS_KEPT


def _news_at(view: DevView, pr: dict[str, Any]) -> datetime | None:
    """When a PR's news came: when the host showed what the record has not taken in yet,
    else when its record took the last unread lines in (``newsAt``), else its last update."""
    state = view.status["states"].get(pr["id"])
    if state is None:
        return hub_prs.moment(pr["updated"])
    unread = state.entry.get("unread") if isinstance(state.entry.get("unread"), list) else []
    if any(line not in unread for line in state.news):
        return hub_prs.moment(pr["checked"])
    return hub_prs.moment(state.entry.get("newsAt")) or hub_prs.moment(pr["updated"])


def _pr_news(view: DevView, pr: dict[str, Any], ctx: Context) -> str | None:
    """A PR's news, unless the user merged or closed it themselves or it faded."""
    state = view.status["states"].get(pr["id"])
    if state is not None and state.entry.get(hub_prs.ENDED_BY_USER):
        return None
    reason = (_news_reason(pr["changes"]) or _ended(pr)) if pr["changes"] else None
    return reason if reason and still_news(reason, _news_at(view, pr), ctx) else None


def _issue_news(issue: dict[str, Any], ctx: Context) -> str | None:
    """An issue's news while it holds, by the same rules as a PR's."""
    kinds = {c["kind"] for c in issue["changes"]}
    closed = any(c["text"].startswith("closed") for c in issue["changes"])
    reason = "commented" if "comment" in kinds else "closed" if closed else "updated"
    at = hub_prs.moment(issue["updated"])
    if reason == "closed":
        at = hub_prs.moment(issue["closed"]) or at
    return reason if still_news(reason, at, ctx) else None


def dev_sections(view: DevView, ctx: Context) -> dict[str, list[dict[str, Any]]]:
    attention, running, news, since, ready = [], [], [], [], []
    followed = {hub_prs.same_pr(pr["url"]) for pr in view.prs}
    for pr in view.prs:
        if pr["review_requested"]:
            attention.append(_asked_pr_item(pr))
        elif pr["attention"]:
            attention.append(_pr_item(pr, _attention_reason(pr), "attention", PR_ATTENTION))
        elif reason := _pr_news(view, pr, ctx):
            news.append(_pr_item(pr, reason, pr["tone"]))
        if pr["can_merge"] and not pr["parked"]:
            ready.append(_pr_item(pr, "merge", "ok"))
    latest = _latest_runs(view.builds)
    for build in view.builds:
        if build["attention"]:
            attention.append(_build_item(build, "run_failed", "attention", RUN_FAILED))
        elif build["status"] in hub_prs.BUILD_RUNNING and not build["stale"]:
            running.append(_build_item(build, "running", "pending"))
        elif build["id"] in latest and _is_run_news(build, ctx):
            news.append(_build_item(build, "run_done", "ok"))
    for review in view.reviews:
        # A review request whose PR is followed has its row above (``_asked_pr_item``).
        if hub_prs.same_pr(review["url"]) not in followed:
            attention.append(_review_item(review))
    for issue in view.issues:
        if not issue["changes"] or (reason := _issue_news(issue, ctx)) is None:
            continue
        news.append(
            _item(
                "issue",
                issue["id"],
                issue["space"],
                issue["title"],
                reason,
                "pending",
                ref=f"{issue['owner']}/{issue['repo']}#{issue['number']}",
                host="github",
                at=issue["updated"],
                unread=True,
            )
        )
    yesterday = datetime.combine(
        ctx.now.astimezone(ctx.zone).date() - timedelta(days=1), time(), ctx.zone
    )
    for pr in view.recent:
        ended = hub_prs.moment(pr["ended"])
        if ended is not None and ended >= yesterday:
            reason = "merged" if pr["status"] in _MERGED else "closed"
            since.append(
                _item(
                    "pr",
                    pr["id"],
                    pr["space"],
                    pr["title"],
                    reason,
                    "quiet",
                    ref=f"{pr['repo']} #{pr['number']}",
                    host=pr["host"],
                    at=pr["ended"],
                )
            )
    return {
        "attention": attention,
        "running": running,
        "news": news,
        "since_yesterday": since,
        "ready": ready,
    }


def _latest_runs(builds: list[dict[str, Any]]) -> set[str]:
    """The newest ended run of each pipeline (host, repo, pipeline), by id."""
    newest: dict[tuple[str, str, str], dict[str, Any]] = {}
    for build in builds:
        if build["status"] in hub_prs.BUILD_RUNNING or not build["ended"]:
            continue
        key = (build["host"], build["repo"], build["pipeline"])
        if key not in newest or build["ended"] > newest[key]["ended"]:
            newest[key] = build
    return {build["id"] for build in newest.values()}


def _is_run_news(build: dict[str, Any], ctx: Context) -> bool:
    """A run that succeeded lately: news for ``RUN_NEWS`` after it ended, until it is read
    (an ack on it)."""
    ended = hub_prs.moment(build["ended"])
    return (
        build["status"] in FINISHED
        and not build["stale"]
        and not build["ack"]
        and ended is not None
        and ctx.now - ended <= RUN_NEWS
    )


def note_sections(
    cache: HubCache, ctx: Context, machine: str | None, space: SpaceRule
) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]]]:
    """The reminders and handoffs that need the user, run or are new; and the reminders
    due later today, shaped as ``GET /reminders`` gives them."""
    now = ctx.now.astimezone(ctx.zone).replace(tzinfo=None)
    attention: list[dict[str, Any]] = []
    running: list[dict[str, Any]] = []
    news: list[dict[str, Any]] = []
    later: list[tuple[str, dict[str, Any]]] = []
    for cached in cache.folder(cache.reminders):
        if not cached.path.endswith(".md"):
            continue
        meta = cached.note[0]
        reminder = hub_notes.reminder_item(cached, now, space)
        upcoming = next_time(meta, now) or ""
        if reminder["state"] == "due":
            attention.append(
                _item(
                    "reminder",
                    reminder["id"],
                    reminder["space"],
                    reminder["title"],
                    "due",
                    "attention",
                    severity=REMINDER_DUE,
                    ref=reminder["group"] or (reminder["where"] or "").rpartition("/")[2] or None,
                    at=_due_at(meta, now, ctx.zone),
                )
            )
        elif reminder["state"] == "later" and upcoming[:10] == ctx.today:
            later.append((upcoming, reminder))
    later.sort(key=lambda item: (item[0], item[1]["title"]))
    sections = {"attention": attention, "running": running, "news": news}
    # On an iPhone (no machine), the notes it wrote itself are signed ``iphone``.
    mine = (machine or APP_AUTHOR).lower()
    for cached in cache.folder(cache.handoffs):
        if not cached.path.endswith(".md"):
            continue
        meta, _ = cached.note
        found = handoff_item(cached, meta, ctx, mine, space) if meta else None
        if found is not None:
            sections[found[0]].append(found[1])
    return sections, [reminder for _, reminder in later]


# What a self-running handoff's status asks of the user: (section, reason, tone, rank).
RUN_STATUS = {
    "needs-you": ("attention", "needs_you", "attention", HANDOFF_WAITING),
    "failed": ("attention", "failed", "attention", HANDOFF_WAITING),
    "done": ("news", "run_done", "ok", NO_RANK),
    "running": ("running", "running", "pending", NO_RANK),
}


def handoff_item(
    cached: CachedFile, meta: dict[str, str], ctx: Context, mine: str, space: SpaceRule
) -> tuple[str, dict[str, Any]] | None:
    """Where an open handoff shows, for a device on computer ``mine``: a run note by its
    status, a note the assistant's coding job works on when the job asked or failed, a
    plain note when another computer wrote it; None otherwise."""
    status = (meta.get("status") or "").lower()
    if hub_notes.runs_by_itself(meta):
        if status not in RUN_STATUS:
            return None
        section, reason, tone, rank = RUN_STATUS[status]
        at = _local(meta.get("started" if status == "running" else "ended"), ctx.zone)
    elif _present(meta.get(hub_notes.ASSISTANT_JOB)):
        if status not in hub_notes.JOB_WAITS:
            return None
        section, reason, tone, rank = RUN_STATUS[status]
        at = None
    elif (meta.get("from") or "").lower() != mine and (meta.get("for") or "").lower() in ("", mine):
        # A note for one computer waits only there (the handoffs list says the same).
        section, reason, tone, rank, at = (
            "attention",
            "open_elsewhere",
            "pending",
            HANDOFF_ELSEWHERE,
            None,
        )
    else:
        return None
    repo = _present(meta.get("repo"))
    return section, _item(
        "handoff",
        cached.id,
        space("handoff", {**meta, "body": cached.note[1]}),
        meta.get("title") or cached.id,
        reason,
        tone,
        severity=rank,
        ref=repo.rpartition("/")[2] if repo else None,
        at=at or _local(meta.get("date"), ctx.zone),
    )


def _by_rank(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(items, key=lambda item: (item["severity"], item["at"] is None, item["at"] or ""))


def _newest(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(items, key=lambda item: item["at"] or "", reverse=True)


def _switched_off(request: Request, name: str) -> bool:
    """Turned off in the app while its store still runs (until the next start)."""
    return switches(request.app) is not None and is_off(request.app, BY_NAME[name])


def _meals(request: Request, ctx: Context) -> dict[str, Any] | None:
    meals = getattr(request.app.state, "meals", None)
    if meals is None or _switched_off(request, "meals"):
        return None
    day = meals.day(ctx.today)
    totals = day["totals"]
    return {
        "date": ctx.today,
        "meals": totals["meals"],
        "protein_g": totals["protein_g"],
        "kcal": totals["kcal"],
        "targets": meals.targets_json(),
    }


def _last_workout(request: Request) -> dict[str, Any] | None:
    guides = getattr(request.app.state, "guides", None)
    latest = guides.logs(limit=1) if guides is not None else []
    if not latest:
        return None
    log_ = latest[0]
    return {
        "log_id": log_.get("id"),
        "day": log_.get("day"),
        "guide_title": log_.get("guide_title") or "",
        "session": log_.get("session") or "",
    }


def _workout_schedule(request: Request, now: datetime) -> dict[str, Any] | None:
    guides = getattr(request.app.state, "guides", None)
    return schedule_out(guides, now) if guides is not None else None


def dev_served(request: Request) -> bool:
    """The dev activity is on (hub_dev): its PRs, runs and reviews join the overview."""
    return getattr(request.app.state, "hub_pr_snapshot", None) is not None


@router.get("/overview")
async def get_overview(request: Request, me: AppDevice, scope: SpaceScope) -> Response:
    ctx = context_of(request)
    cache: HubCache | None = getattr(request.app.state, "hub_cache", None)
    lists: dict[str, list[dict[str, Any]]] = {
        "attention": [],
        "running": [],
        "news": [],
        "since_yesterday": [],
        "ready": [],
    }
    later: list[dict[str, Any]] = []
    tasks: list[dict[str, Any]] = []
    sources: dict[str, Any] = {}
    space = space_settings(request).space
    if cache is not None and dev_served(request):
        try:
            view = await dev_view(request, ctx)
            dev = dev_sections(view, ctx)
        except Exception:
            log.exception("the overview could not read the dev activity")
            sources.update(DEV_DOWN)
        else:
            for key, items in dev.items():
                lists[key] += items
            sources.update(view.sources)
    if cache is not None:
        notes, later = note_sections(cache, ctx, me.machine, space)
        for key, items in notes.items():
            lists[key] += items
        tasks = tasks_today(cache, ctx.now.astimezone(ctx.zone).replace(tzinfo=None), space)
        sources["notes"] = cache.freshness()
    for extra in getattr(request.app.state, "hub_overview_extras", []):
        try:
            added = await extra(request, ctx)
        except Exception:
            log.exception("the overview could not read %s", getattr(extra, "__name__", extra))
            continue
        for key, items in added.items():
            if key in lists:
                lists[key] += items
    counts = {
        "attention": 0,
        "pro_attention": sum(1 for i in lists["attention"] if i["space"] == "pro"),
        "perso_attention": sum(1 for i in lists["attention"] if i["space"] == "perso"),
    }
    shown = {key: [i for i in items if in_scope(i["space"], scope)] for key, items in lists.items()}
    counts["attention"] = len(shown["attention"])
    sessions = getattr(request.app.state, "hub_sessions", None)
    recent: list[dict[str, Any]] = []
    if sessions is not None:
        if in_scope(sessions.space(), scope):  # type: ignore[arg-type]
            recent = sessions.summaries(Filters(kind="interactive"), RECENT_SESSIONS)[0]
        sources["sessions"] = {"machines": sessions.uploads()}
    content = {
        "space": scope,
        # To the minute, so an unchanged overview answers 304 within the minute.
        "generated_at": iso(ctx.now.replace(second=0, microsecond=0)),
        "counts": counts,
        "attention": _by_rank(shown["attention"]),
        "running": _newest(shown["running"]),
        "news": _newest(shown["news"]),
        "since_yesterday": _newest(shown["since_yesterday"]),
        "ready": shown["ready"],
        "today": {
            "reminders_later": [r for r in later if in_scope(r["space"], scope)],
            "tasks": [t for t in tasks if in_scope(t["space"], scope)],
            "meals": _meals(request, ctx) if in_scope("perso", scope) else None,
            "last_workout": _last_workout(request) if in_scope("perso", scope) else None,
            "workout_schedule": (
                _workout_schedule(request, ctx.now) if in_scope("perso", scope) else None
            ),
        },
        "recent_sessions": recent,
        "sources": sources,
    }
    return respond(request, content)
