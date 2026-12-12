"""A GitHub pull request's conversation, and the actions the app takes in it
(docs/hub-api.md §7.4): reply in a review thread, add a conversation or a line comment, add
a reaction, mark it ready for review or draft, close and reopen it.

The same rules as the host actions of §7.3 (hub_github.py): ``HUB_GITHUB_ACTIONS``, an
explicit tap in the app, a confirmation where it matters, GitHub's refusal said in its own
words. Each action carries the head commit the app showed (``head``); the PR is read again
first and a push in between answers ``409 head_moved``, so nothing is done on a PR the user
did not see. Azure DevOps and GitLab are not reached for actions: ``409 host_unreachable``.
"""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, Request, Response

from lineup_agent import hub_dev, hub_prs, redaction
from lineup_agent.hub import ROUTE, AppDevice, HubError, invalid, not_found, read_json, respond
from lineup_agent.hub_cache import CachedFile
from lineup_agent.hub_github import (
    ADO_UNREACHABLE,
    DONE,
    ENDED_BY_USER,
    WATCH,
    HostDown,
    HostRefused,
    HubGitHub,
    PullRef,
    _after_action,
    _present_pr,
    _with,
    github_of,
    host_stamp,
    instant,
    pull_ref,
    record_name,
)
from lineup_agent.hub_store import iso
from lineup_agent.tools.assistant_notes import REDACTED

log = logging.getLogger(__name__)

router = APIRouter(prefix=ROUTE, include_in_schema=False)

PAGE = 100
TEXT_CHARS = 4000
WRITE_CHARS = 10_000
NAME_CHARS = 80
PATH_CHARS = 300
KEPT = timedelta(seconds=10)
KEPT_PRS = 32
REACTIONS = ("+1", "-1", "laugh", "confused", "heart", "hooray", "rocket", "eyes")
SIDES = ("LEFT", "RIGHT")
STATES = ("closed", "open")
HEAD = re.compile(r"[0-9a-f]{7,64}")
_COMMENT_ID = re.compile(r"(issue|review)/([0-9]{1,20})")
_LINK = re.compile(r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/pull/[0-9]+#[a-z_]+[0-9]+")
_READY = (
    "mutation($id: ID!) { markPullRequestReadyForReview(input: {pullRequestId: $id})"
    " { pullRequest { isDraft } } }"
)
_DRAFT = (
    "mutation($id: ID!) { convertPullRequestToDraft(input: {pullRequestId: $id})"
    " { pullRequest { isDraft } } }"
)


@dataclass(frozen=True)
class Conversation:
    """A PR as GitHub shows it now, for the app's conversation and actions."""

    head: str
    state: str
    draft: bool
    author: str
    node: str
    comments: list[dict[str, Any]]
    truncated: bool
    fetched: str


def head_moved() -> HubError:
    return HubError(
        409,
        "head_moved",
        "The PR got new commits since the app showed it: nothing was done. Look again.",
    )


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _login(user: Any) -> str:
    login = user.get("login") if isinstance(user, dict) else None
    return hub_prs.plain(login, NAME_CHARS) if isinstance(login, str) else "ghost"


def _reactions(found: Any) -> dict[str, int]:
    if not isinstance(found, dict):
        return {}
    return {name: n for name in REACTIONS if (n := _int(found.get(name))) and n > 0}


def comment_of(kind: str, item: Any, bots: set[str]) -> dict[str, Any] | None:
    """A comment as the app shows it: someone else's words, plain lines, redacted whole."""
    if not isinstance(item, dict) or _int(item.get("id")) is None:
        return None
    author = _login(item.get("user"))
    user = item.get("user") if isinstance(item.get("user"), dict) else {}
    body = hub_prs.plain_lines(item.get("body"), TEXT_CHARS)
    link = item.get("html_url")
    reply = _int(item.get("in_reply_to_id")) if kind == "review" else None
    line = _int(item.get("line")) if kind == "review" else None
    start = _int(item.get("start_line")) if kind == "review" else None
    side = item.get("side") if kind == "review" and item.get("side") in SIDES else None
    path = item.get("path") if kind == "review" else None
    return {
        "id": f"{kind}/{item['id']}",
        "kind": kind,
        "author": author,
        "bot": user.get("type") == "Bot" or author in bots,
        "text": redaction.redact(body, REDACTED),
        "at": instant(host_stamp(item.get("created_at"))),
        "url": link if isinstance(link, str) and _LINK.fullmatch(link) else None,
        "file": hub_prs.plain(path, PATH_CHARS) if isinstance(path, str) else None,
        "line": line,
        "start_line": start if start is not None and line is not None and start < line else None,
        "side": side,
        "reply_to": f"review/{reply}" if reply is not None else None,
        "outdated": kind == "review" and line is None,
        "reactions": _reactions(item.get("reactions")),
    }


class Reader:
    """Each PR's conversation read lately, kept ``KEPT``: a screen opened twice asks once."""

    def __init__(self, clock: Any) -> None:
        self._clock = clock
        self._kept: dict[tuple[str, str, int], tuple[datetime, Conversation]] = {}
        self._lock = asyncio.Lock()

    def forget(self, ref: PullRef) -> None:
        self._kept.pop((ref.owner.lower(), ref.repo.lower(), ref.number), None)

    async def read(
        self, github: HubGitHub, ref: PullRef, bots: set[str], fresh: bool
    ) -> Conversation:
        key = (ref.owner.lower(), ref.repo.lower(), ref.number)
        now = self._clock()
        async with self._lock:
            kept = self._kept.get(key)
            if kept is not None and now < kept[0] and not fresh:
                return kept[1]
        base = f"repos/{ref.owner}/{ref.repo}"
        pull, issue, review = await asyncio.gather(
            github.host.call("GET", ref.path),
            github.host.call("GET", f"{base}/issues/{ref.number}/comments?per_page={PAGE}"),
            github.host.call("GET", f"{ref.path}/comments?per_page={PAGE}"),
        )
        try:
            head = pull["head"]["sha"]
            state = "merged" if pull.get("merged_at") else pull["state"]
        except (KeyError, TypeError) as exc:
            raise HostDown("GitHub answered oddly.") from exc
        if (
            not isinstance(head, str)
            or not HEAD.fullmatch(head)
            or state not in (*STATES, "merged")
        ):
            raise HostDown("GitHub answered oddly.")
        comments = [
            shown
            for kind, items in (("issue", issue), ("review", review))
            for item in (items if isinstance(items, list) else [])
            if (shown := comment_of(kind, item, bots)) is not None
        ]
        comments.sort(key=lambda c: (c["at"] or "", c["id"]))
        found = Conversation(
            head=head,
            state=state,
            draft=pull.get("draft") is True,
            author=_login(pull.get("user")),
            node=pull["node_id"] if isinstance(pull.get("node_id"), str) else "",
            comments=comments,
            truncated=any(
                isinstance(items, list) and len(items) >= PAGE for items in (issue, review)
            ),
            fetched=iso(now),
        )
        async with self._lock:
            self._kept[key] = (now + KEPT, found)
            for stale in [k for k, (until, _) in self._kept.items() if until <= now]:
                del self._kept[stale]
            while len(self._kept) > KEPT_PRS:
                del self._kept[min(self._kept, key=lambda k: self._kept[k][0])]
        return found


def reader_of(request: Request, github: HubGitHub) -> Reader:
    state = request.app.state
    reader = getattr(state, "hub_pr_conversations", None)
    if not isinstance(reader, Reader):
        reader = Reader(github.now)
        state.hub_pr_conversations = reader
    return reader


@dataclass(frozen=True)
class Target:
    """The PR an action is about: its link, its record and the GitHub place it is at."""

    pr: dict[str, Any]
    ref: PullRef
    path: str
    cached: CachedFile | None


def _target(request: Request, view: hub_dev.DevView, ctx: hub_dev.Context, pr_id: str) -> Target:
    pr = view.pr(pr_id, ctx)
    if pr["host"] != "github":
        raise HubError(
            409,
            "host_unreachable",
            ADO_UNREACHABLE
            if pr["host"] == "ado"
            else ("The server does not act on this host: act on its own site."),
        )
    ref = pull_ref(pr["url"])
    if ref is None:
        raise HubError(409, "host_unreachable", "Not a GitHub pull request the hub can reach.")
    github = github_of(request)
    name = record_name(pr["url"])
    path, cached = f"{WATCH}/{name}", github.cache.file(f"{WATCH}/{name}")
    if cached is None and (done := github.cache.file(f"{DONE}/{name}")) is not None:
        path, cached = done.path, done
    return Target(pr, ref, path, cached)


async def _resolve(request: Request, pr_id: str, acting: bool) -> tuple[HubGitHub, Target]:
    """The order of §7.3: the PR (404), its host (409), then the actions' switch (503)."""
    github = github_of(request)
    ctx = hub_dev.context_of(request)
    target = _target(request, await hub_dev.dev_view(request, ctx), ctx, pr_id)
    if acting and not github.actions:
        raise HubError(503, "disabled", "Host actions are off (HUB_GITHUB_ACTIONS).")
    return github, target


def _host_error(exc: HostDown | HostRefused) -> HubError:
    if isinstance(exc, HostDown):
        return HubError(502, "upstream", str(exc))
    return HubError(409, "host_refused", str(exc))


async def _bots(github: HubGitHub) -> set[str]:
    return (await github.ignored())[1]


def _head(body: dict[str, Any]) -> str:
    head = body.get("head")
    if not isinstance(head, str) or not HEAD.fullmatch(head):
        raise invalid("head", "head is the PR's head commit the app showed.")
    return head


def _text(body: dict[str, Any]) -> str:
    text = body.get("text")
    if not isinstance(text, str) or not text.strip() or len(text) > WRITE_CHARS:
        raise invalid("text", f"text is the comment, 1 to {WRITE_CHARS} characters.")
    if redaction.holds_secret(text):
        raise invalid("text", "This looks like a key or a token: nothing was posted.")
    return text.strip()


async def _now(github: HubGitHub, request: Request, target: Target, head: str) -> Conversation:
    """The PR as GitHub shows it this moment, refused when its head is not ``head``."""
    found = await reader_of(request, github).read(github, target.ref, await _bots(github), True)
    if found.head != head:
        raise head_moved()
    return found


def _fallback(target: Target, **seen: Any) -> CachedFile:
    if target.cached is not None and isinstance(target.cached.data, dict):
        known = target.cached.data.get("seen") if isinstance(target.cached.data, dict) else None
        return _with(target.cached, seen={**(known or {}), **seen})
    raise not_found("This PR is no longer tracked.")


# --- Routes ------------------------------------------------------------------------------


@router.get("/dev/prs/{pr_id}/conversation")
async def get_conversation(pr_id: str, request: Request, me: AppDevice) -> Response:
    """A GitHub PR's comments, its head commit, draft and state, as GitHub shows them now."""
    github, target = await _resolve(request, pr_id, acting=False)
    try:
        found = await reader_of(request, github).read(
            github, target.ref, await _bots(github), False
        )
    except (HostDown, HostRefused) as exc:
        raise _host_error(exc) from exc
    content = {
        "head": found.head,
        "state": found.state,
        "draft": found.draft,
        "author": found.author,
        "me": github.host.login or None,
        "can_act": github.actions,
        "comments": found.comments,
        "truncated": found.truncated,
        "fetched": found.fetched,
    }
    return respond(request, content)


@router.post("/dev/prs/{pr_id}/comments")
async def post_comment(pr_id: str, request: Request, me: AppDevice) -> Response:
    """A comment: in the conversation, a reply in a review thread, or on a line of the diff."""
    body = await read_json(request, 64 * 1024)
    github, target = await _resolve(request, pr_id, acting=True)
    head, text = _head(body), _text(body)
    reply_to, path = body.get("reply_to"), body.get("path")
    if reply_to is not None and path is not None:
        raise invalid("reply_to", "A reply follows its thread's place: give reply_to or path.")
    ref = target.ref
    try:
        found = await _now(github, request, target, head)
        if reply_to is not None:
            match = _COMMENT_ID.fullmatch(reply_to) if isinstance(reply_to, str) else None
            if match is None or match[1] != "review":
                raise invalid("reply_to", "reply_to is a review comment's id (review/<n>).")
            if not any(c["id"] == reply_to for c in found.comments):
                raise not_found("No such review comment on this PR.")
            posted = await github.host.call(
                "POST", f"{ref.path}/comments/{match[2]}/replies", {"body": text}
            )
            kind = "review"
        elif path is not None:
            payload = _line_comment(body, text, head)
            posted = await github.host.call("POST", f"{ref.path}/comments", payload)
            kind = "review"
        else:
            posted = await github.host.call(
                "POST", f"repos/{ref.owner}/{ref.repo}/issues/{ref.number}/comments", {"body": text}
            )
            kind = "issue"
    except (HostDown, HostRefused) as exc:
        raise _host_error(exc) from exc
    reader_of(request, github).forget(ref)
    where = "a reply" if reply_to else "a line comment" if path else "a comment"
    log.info("Hub: %s posted on %s from device %s", where, ref.label, me.id)
    shown = comment_of(kind, posted, set())
    return respond(request, {"comment": shown}, 201)


def _line_comment(body: dict[str, Any], text: str, head: str) -> dict[str, Any]:
    path, line, side = body.get("path"), body.get("line"), body.get("side", "RIGHT")
    if not isinstance(path, str) or not path or len(path) > 1000:
        raise invalid("path", "path is the file's path, as the PR's files give it.")
    if _int(line) is None or not 0 < line < 10_000_000:
        raise invalid("line", "line is the line's number on its side of the diff.")
    if side not in SIDES:
        raise invalid("side", "side is RIGHT (the new lines) or LEFT (the old ones).")
    payload = {"body": text, "commit_id": head, "path": path, "line": line, "side": side}
    start = body.get("start_line")
    if start is not None:
        if _int(start) is None or not 0 < start < line:
            raise invalid("start_line", "start_line is a line before line, on the same side.")
        payload |= {"start_line": start, "start_side": side}
    return payload


@router.post("/dev/prs/{pr_id}/reactions")
async def post_reaction(pr_id: str, request: Request, me: AppDevice) -> Response:
    """A reaction on the PR itself or on one of its comments."""
    body = await read_json(request)
    github, target = await _resolve(request, pr_id, acting=True)
    head = _head(body)
    on, content = body.get("on"), body.get("content")
    if content not in REACTIONS:
        raise invalid("content", f"content is one of: {', '.join(REACTIONS)}.")
    match = _COMMENT_ID.fullmatch(on) if isinstance(on, str) else None
    if on != "pr" and match is None:
        raise invalid("on", "on is pr, or a comment's id (issue/<n>, review/<n>).")
    ref = target.ref
    base = f"repos/{ref.owner}/{ref.repo}"
    try:
        found = await _now(github, request, target, head)
        if match is None:
            place = f"{base}/issues/{ref.number}/reactions"
        elif not any(c["id"] == on for c in found.comments):
            raise not_found("No such comment on this PR.")
        elif match[1] == "issue":
            place = f"{base}/issues/comments/{match[2]}/reactions"
        else:
            place = f"{base}/pulls/comments/{match[2]}/reactions"
        await github.host.call("POST", place, {"content": content})
    except (HostDown, HostRefused) as exc:
        raise _host_error(exc) from exc
    reader_of(request, github).forget(ref)
    log.info("Hub: reaction %s on %s of %s from device %s", content, on, ref.label, me.id)
    return respond(request, {"reaction": {"on": on, "content": content}}, 201)


@router.post("/dev/prs/{pr_id}/ready")
async def post_ready(pr_id: str, request: Request, me: AppDevice) -> Response:
    """Ready for review (``draft: false``) or back to draft (``draft: true``)."""
    body = await read_json(request)
    github, target = await _resolve(request, pr_id, acting=True)
    head = _head(body)
    draft = body.get("draft")
    if not isinstance(draft, bool):
        raise invalid("draft", "draft is true (back to draft) or false (ready for review).")
    ref = target.ref
    try:
        found = await _now(github, request, target, head)
        if found.state != "open":
            raise HostRefused(409, f"The PR is {found.state}: only an open one changes.")
        if found.draft != draft:
            if not found.node:
                raise HostDown("GitHub answered oddly.")
            answer = await github.host.call(
                "POST",
                "graphql",
                {"query": _DRAFT if draft else _READY, "variables": {"id": found.node}},
            )
            errors = answer.get("errors") if isinstance(answer, dict) else None
            if errors:
                first = errors[0] if isinstance(errors, list) and errors else {}
                said = first.get("message") if isinstance(first, dict) else None
                raise HostRefused(422, f"GitHub: {hub_prs.plain(said, 200) or 'refused'}")
    except (HostDown, HostRefused) as exc:
        raise _host_error(exc) from exc
    reader_of(request, github).forget(ref)
    log.info("Hub: %s marked %s from device %s", ref.label, "draft" if draft else "ready", me.id)
    path = await _after_action(github, target.path, ref)
    pr = _present_pr(request, github, path, _fallback(target))
    return respond(request, {"pr": pr, "draft": draft})


@router.post("/dev/prs/{pr_id}/state")
async def post_state(pr_id: str, request: Request, me: AppDevice) -> Response:
    """Close an open PR, or reopen a closed one (never a merged one)."""
    body = await read_json(request)
    github, target = await _resolve(request, pr_id, acting=True)
    head = _head(body)
    wanted = body.get("state")
    if wanted not in STATES:
        raise invalid("state", "state is closed or open.")
    ref = target.ref
    try:
        found = await _now(github, request, target, head)
        if found.state == "merged":
            raise HostRefused(409, "The PR is merged: it can be neither closed nor reopened.")
        if found.state != wanted:
            await github.host.call("PATCH", ref.path, {"state": wanted})
    except (HostDown, HostRefused) as exc:
        raise _host_error(exc) from exc
    reader_of(request, github).forget(ref)
    log.info("Hub: %s %s on GitHub from device %s", ref.label, wanted, me.id)
    if wanted == "closed":
        # The user's own close is no news (no push, nothing unread).
        path = await _after_action(github, target.path, ref, extra={ENDED_BY_USER: True})
    else:
        path = await _reopened(github, target, ref)
    pr = _present_pr(request, github, path, _fallback(target, status=wanted))
    return respond(request, {"pr": pr})


async def _reopened(github: HubGitHub, target: Target, ref: PullRef) -> str:
    """A reopened PR followed again: its record back from ``done/``, as an open one."""
    name = target.path.rpartition("/")[2]
    entry = target.cached.data if target.cached is not None else {}
    create = {
        key: entry[key]
        for key in ("url", "note", "added", "auto")
        if isinstance(entry, dict) and key in entry
    } or {"url": target.pr["url"], "note": ""}
    path = await _after_action(github, f"{WATCH}/{name}", ref, create=create)
    if target.path.startswith(f"{DONE}/") and path == f"{WATCH}/{name}":
        try:
            async with github.write_lock:
                found = await github.writer.version(target.path)
                if found is not None:
                    await github.writer.delete(target.path, over=found)
        except Exception as exc:
            log.warning("Hub: %s reopened, its ended record kept: %r", ref.label, exc)
    return path
