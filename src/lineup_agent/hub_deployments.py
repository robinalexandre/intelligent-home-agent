"""GitHub Actions deployments waiting for a review on a protected environment
(docs/hub-api.md §7.5): listed for the repositories the dev activity follows, approved or
rejected from the app, and pushed when one waits for the user.

The rules of the host actions (§7.3, §7.4): ``HUB_GITHUB_ACTIONS``, an explicit tap and a
confirmation in the app, and the run's head commit sent back so a push in between makes the
server refuse. Only the reviewers an environment names may review it: GitHub says which ones
the token's user is (``current_user_can_approve``), and the server refuses the others before
asking GitHub. Azure DevOps approvals are not read: GitHub only.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, FastAPI, Request, Response

from lineup_agent import hub_dev, hub_features, hub_prs, redaction
from lineup_agent.hub import ROUTE, AppDevice, HubError, invalid, not_found, read_json, respond
from lineup_agent.hub_github import (
    DONE,
    WATCH,
    HostDown,
    HostRefused,
    HubGitHub,
    _config,
    github_of,
    host_stamp,
    instant,
)
from lineup_agent.hub_push import Event
from lineup_agent.hub_store import iso
from lineup_agent.i18n import strings

log = logging.getLogger(__name__)

router = APIRouter(prefix=ROUTE, include_in_schema=False)

REPOS = 40
RUNS_PER_REPO = 20
KEPT = timedelta(seconds=30)
CONCURRENCY = 6
COMMENT_CHARS = 1000
STATES = ("approved", "rejected")
NAME_CHARS = 80
HEAD = re.compile(r"[0-9a-f]{7,64}")
_REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
_RUN_LINK = re.compile(
    r"https://github\.com/(?P<repo>[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/actions/runs/\d+"
)
_ENV_LINK = re.compile(r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/deployments/.*")
_ID = re.compile(r"d_[0-9a-f]{8}")


def deployment_id(url: str) -> str:
    return "d_" + hashlib.sha1(url.encode(), usedforsecurity=False).hexdigest()[:8]


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _reviewer(item: Any) -> str | None:
    if not isinstance(item, dict) or not isinstance(item.get("reviewer"), dict):
        return None
    who = item["reviewer"]
    if item.get("type") == "Team":
        name = who.get("slug") or who.get("name")
        return f"team:{hub_prs.plain(name, NAME_CHARS)}" if isinstance(name, str) else None
    login = who.get("login")
    return hub_prs.plain(login, NAME_CHARS) if isinstance(login, str) else None


def environment_of(item: Any) -> dict[str, Any] | None:
    """A pending deployment's environment, as GitHub's ``pending_deployments`` lists it."""
    env = item.get("environment") if isinstance(item, dict) else None
    if not isinstance(env, dict) or _int(env.get("id")) is None:
        return None
    link = env.get("html_url")
    reviewers = item.get("reviewers") if isinstance(item.get("reviewers"), list) else []
    return {
        "id": env["id"],
        "name": hub_prs.plain(env.get("name"), NAME_CHARS) or str(env["id"]),
        "url": link if isinstance(link, str) and _ENV_LINK.fullmatch(link) else None,
        "can_approve": item.get("current_user_can_approve") is True,
        "wait_timer": _int(item.get("wait_timer")) or 0,
        "reviewers": [name for r in reviewers if (name := _reviewer(r))],
    }


def deployment_of(run: Any, pending: Any) -> dict[str, Any] | None:
    """A waiting run and its environments, as the app shows it (without its space)."""
    if not isinstance(run, dict) or not isinstance(run.get("html_url"), str):
        return None
    link = _RUN_LINK.fullmatch(run["html_url"])
    head = run.get("head_sha")
    if link is None or not isinstance(head, str) or not HEAD.fullmatch(head):
        return None
    envs = [
        env
        for item in (pending if isinstance(pending, list) else [])
        if (env := environment_of(item))
    ]
    if not envs:
        return None
    owner, _, repo = link["repo"].partition("/")
    commit = (run.get("head_commit") or {}).get("message") or run.get("display_title") or ""
    actor = run.get("actor") if isinstance(run.get("actor"), dict) else {}
    return {
        "id": deployment_id(run["html_url"]),
        "url": run["html_url"],
        "owner": owner,
        "repo": repo,
        "run": _int(run.get("id")) or 0,
        "workflow": hub_prs.plain(run.get("name") or run.get("path") or "workflow", NAME_CHARS),
        "number": _int(run.get("run_number")),
        "branch": hub_prs.plain(run.get("head_branch"), 200) or None,
        "commit": hub_prs.plain(str(commit).strip().split("\n")[0], 200),
        "head": head,
        "actor": hub_prs.plain(actor.get("login"), NAME_CHARS) or None,
        "event": hub_prs.plain(run.get("event"), 40) or None,
        "created": instant(host_stamp(run.get("created_at"))),
        "environments": envs,
        "can_approve": any(env["can_approve"] for env in envs),
    }


@dataclass
class Listing:
    deployments: list[dict[str, Any]]
    repos: int
    errors: list[str]
    fetched: str
    by_id: dict[str, dict[str, Any]] = field(default_factory=dict)


class Deployments:
    """The waiting deployments of the followed GitHub repositories, read on request (kept
    ``KEPT``) and by ``run_forever``, which pushes each one the user may review once."""

    def __init__(self, github: HubGitHub, followed: Callable[[], Any] = lambda: None) -> None:
        self.github = github
        self.followed = followed
        self._kept: tuple[datetime, Listing] | None = None
        self._lock = asyncio.Lock()

    def repos(self) -> list[str]:
        """``owner/name`` of the GitHub repositories the dev activity follows for CI."""
        found: set[str] = {r for r in _names(_config(self.github.cache).get("githubRepos"))}
        for folder in (WATCH, DONE):
            for cached in self.github.cache.folder(folder):
                url = cached.data.get("url") if isinstance(cached.data, dict) else None
                if isinstance(url, str) and (match := hub_prs.GITHUB_URL.match(url)):
                    found.add(f"{match['owner']}/{match['repo']}")
        builds = self.github.cache.file(f"{WATCH}/builds.json")
        rows = builds.data.get("builds") if builds and isinstance(builds.data, dict) else None
        for row in rows if isinstance(rows, list) else []:
            url = row.get("url") if isinstance(row, dict) else None
            if isinstance(url, str) and (match := _RUN_LINK.match(url)):
                found.add(match["repo"])
        store = self.followed()
        if store is not None:
            account = store.account_for("github")
            if account is not None:
                found |= {p for p, kinds in store.followed(account["id"]).items() if "ci" in kinds}
            found = {r for r in found if store.allows(f"https://github.com/{r}", "ci")}
        by_name = {r.lower(): r for r in sorted(found) if _REPO.fullmatch(r)}
        return sorted(by_name.values())[:REPOS]

    def forget(self) -> None:
        self._kept = None

    async def listing(self, fresh: bool = False) -> Listing:
        now = self.github.now()
        async with self._lock:
            if not fresh and self._kept is not None and now < self._kept[0]:
                return self._kept[1]
            repos = self.repos()
            gate = asyncio.Semaphore(CONCURRENCY)
            found = await asyncio.gather(
                *(self._repo(r, gate) for r in repos), return_exceptions=True
            )
            items: list[dict[str, Any]] = []
            errors: list[str] = []
            for repo, result in zip(repos, found, strict=True):
                if isinstance(result, HostDown | HostRefused):
                    errors.append(f"{repo}: {result}")
                elif isinstance(result, BaseException):
                    raise result
                else:
                    items += result
            items.sort(key=lambda d: d["created"] or "", reverse=True)
            listing = Listing(items, len(repos), errors, iso(now), {d["id"]: d for d in items})
            self._kept = (now + KEPT, listing)
            return listing

    async def _repo(self, repo: str, gate: asyncio.Semaphore) -> list[dict[str, Any]]:
        async with gate:
            found = await self.github.host.call(
                "GET", f"repos/{repo}/actions/runs?status=waiting&per_page={RUNS_PER_REPO}"
            )
        runs = found.get("workflow_runs") if isinstance(found, dict) else None
        items = []
        for run in runs if isinstance(runs, list) else []:
            run_id = _int(run.get("id")) if isinstance(run, dict) else None
            if run_id is None:
                continue
            async with gate:
                pending = await self.github.host.call(
                    "GET", f"repos/{repo}/actions/runs/{run_id}/pending_deployments"
                )
            if (item := deployment_of(run, pending)) is not None:
                items.append(item)
        return items

    async def announce(self, push: Any, language: str) -> int:
        """Pushes each waiting deployment the user may review, once per run and environment."""
        listing = await self.listing(fresh=True)
        words = strings(language)
        world = push.world()

        def space(item: dict[str, Any]) -> str:
            return world.space("build", {"url": item["url"], "repo": item["repo"]})

        sent = 0
        for item in listing.deployments:
            mine = [env for env in item["environments"] if env["can_approve"]]
            if not mine:
                continue
            names = ", ".join(env["name"] for env in mine)
            once = f"{item['run']}:" + ",".join(str(env["id"]) for env in mine)
            event = _event(item, names, words.hub_push_deploy_waiting, space(item), once)
            if push.notify(event) is not None:
                sent += 1
        return sent

    async def run_forever(self, app: FastAPI, interval: float, language: str) -> None:
        dev = next(f for f in hub_features.FEATURES if f.name == "dev")
        while True:
            await asyncio.sleep(interval)
            push = getattr(app.state, "hub_push", None)
            if push is None or not push.enabled or hub_features.is_off(app, dev):
                continue
            try:
                await self.announce(push, language)
            except (HostDown, HostRefused) as exc:
                log.info("Hub: waiting deployments not read: %s", exc)
            except Exception:
                log.exception("Hub: waiting deployments failed")


def _event(item: dict[str, Any], envs: str, title: str, space: str, once: str) -> Event:
    parts = (item["repo"], item["workflow"], envs)
    return Event(
        kind="deploy.waiting",
        item_id=item["id"],
        space=space,
        title=title,
        body=" · ".join(p for p in parts if p),
        thread=f"repo:{item['repo']}",
        url=f"hub://deployment/{item['id']}",
        occurrence=once,
    )


def _names(value: Any) -> set[str]:
    return {v for v in value if isinstance(v, str)} if isinstance(value, list) else set()


def deployments_of(request: Request) -> Deployments:
    found = getattr(request.app.state, "hub_deployments", None)
    if not isinstance(found, Deployments):
        raise not_found("This server reads no GitHub deployments.")
    return found


def _with_space(item: dict[str, Any], ctx: hub_dev.Context) -> dict[str, Any]:
    return {**item, "space": ctx.space("build", {"url": item["url"], "repo": item["repo"]})}


def _host_error(exc: HostDown | HostRefused) -> HubError:
    if isinstance(exc, HostDown):
        return HubError(502, "upstream", str(exc))
    return HubError(409, "host_refused", str(exc))


@router.get("/dev/deployments")
async def get_deployments(request: Request, me: AppDevice) -> Response:
    """The deployments waiting for a review in the followed GitHub repositories."""
    deployments = deployments_of(request)
    try:
        listing = await deployments.listing()
    except (HostDown, HostRefused) as exc:
        raise _host_error(exc) from exc
    ctx = hub_dev.context_of(request)
    content = {
        "deployments": [_with_space(d, ctx) for d in listing.deployments],
        "can_act": deployments.github.actions,
        "repos": listing.repos,
        "errors": listing.errors,
        "fetched": listing.fetched,
    }
    return respond(request, content)


@router.post("/dev/deployments/{deployment_id}/review")
async def review_deployment(deployment_id: str, request: Request, me: AppDevice) -> Response:
    """Approve or reject a waiting deployment's environments, at the head commit shown."""
    body = await read_json(request)
    deployments = deployments_of(request)
    github = github_of(request)
    if not _ID.fullmatch(deployment_id):
        raise not_found("No such waiting deployment.")
    try:
        item = (await deployments.listing()).by_id.get(deployment_id)
        if item is None:
            item = (await deployments.listing(fresh=True)).by_id.get(deployment_id)
    except (HostDown, HostRefused) as exc:
        raise _host_error(exc) from exc
    if item is None:
        raise not_found("No such waiting deployment: it may have been reviewed or have ended.")
    if not github.actions:
        raise HubError(503, "disabled", "Host actions are off (HUB_GITHUB_ACTIONS).")
    head, state, comment, wanted = _review_body(body)
    place = f"repos/{item['owner']}/{item['repo']}/actions/runs/{item['run']}"
    try:
        run = await github.host.call("GET", place)
        if not isinstance(run, dict) or run.get("head_sha") != head:
            raise HubError(
                409, "head_moved", "The run is not at the commit the app showed: nothing was done."
            )
        if run.get("status") != "waiting":
            raise HubError(409, "not_waiting", "The run no longer waits for a review.")
        pending = await github.host.call("GET", f"{place}/pending_deployments")
        envs = [
            env
            for p in (pending if isinstance(pending, list) else [])
            if (env := environment_of(p))
        ]
        chosen = [env for env in envs if wanted is None or env["id"] in wanted]
        if wanted is not None and len(chosen) != len(set(wanted)):
            raise invalid("environments", "An environment that does not wait on this run.")
        refused = [env for env in chosen if not env["can_approve"]]
        if refused or not chosen:
            raise HubError(409, "not_reviewer", _not_reviewer(refused or envs))
        await github.host.call(
            "POST",
            f"{place}/pending_deployments",
            {"environment_ids": [env["id"] for env in chosen], "state": state, "comment": comment},
        )
    except (HostDown, HostRefused) as exc:
        raise _host_error(exc) from exc
    deployments.forget()
    names = ", ".join(env["name"] for env in chosen)
    log.info(
        "Hub: deployment of %s run %s %s (%s) from device %s",
        item["repo"],
        item["run"],
        state,
        names,
        me.id,
    )
    return respond(request, {"state": state, "environments": [env["id"] for env in chosen]})


def _review_body(body: dict[str, Any]) -> tuple[str, str, str, list[int] | None]:
    head = body.get("head")
    if not isinstance(head, str) or not HEAD.fullmatch(head):
        raise invalid("head", "head is the run's head commit the app showed.")
    state = body.get("state")
    if state not in STATES:
        raise invalid("state", "state is approved or rejected.")
    comment = body.get("comment", "")
    if not isinstance(comment, str) or len(comment) > COMMENT_CHARS:
        raise invalid("comment", f"comment is at most {COMMENT_CHARS} characters.")
    if redaction.holds_secret(comment):
        raise invalid("comment", "This looks like a key or a token: nothing was sent.")
    wanted = body.get("environments")
    if wanted is not None and (
        not isinstance(wanted, list) or not wanted or any(_int(e) is None for e in wanted)
    ):
        raise invalid("environments", "environments is a list of environment ids.")
    return head, state, comment.strip(), wanted


def _not_reviewer(envs: list[dict[str, Any]]) -> str:
    named = "; ".join(
        f"{env['name']}: {', '.join(env['reviewers']) or 'its reviewers'}" for env in envs
    )
    return f"Only the reviewers these environments name may review them ({named})."


def open_deployments(app: FastAPI, github: HubGitHub | None) -> Deployments | None:
    app.state.hub_deployments = None
    if github is None:
        return None
    found = Deployments(github, lambda: getattr(app.state, "followed_repos", None))
    app.state.hub_deployments = found
    return found
