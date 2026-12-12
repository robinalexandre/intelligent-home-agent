"""A pull request's changed files and their hunks, read on GitHub for the app's diff view
(docs/hub-api.md §7.1, ``GET /dev/prs/{id}/files``), and the hunk a question to the PR's
session quotes (§8.5, topic ``hunk``, hub_session_drafts.py).

Read-only, on the app's request only: no poll reads them. The files of one head commit are
kept a few minutes in memory; nothing is written. Code lines are served as GitHub gives
them, their control and invisible format characters shown as ``�``; the hunk a
message quotes is redacted whole before it leaves for a session.
"""

from __future__ import annotations

import asyncio
import logging
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, Request, Response

from lineup_agent import hub_dev
from lineup_agent.hub import ROUTE, AppDevice, HubError, respond
from lineup_agent.hub_github import HostDown, HostRefused, HubGitHub, PullRef, pull_ref
from lineup_agent.hub_prs import plain
from lineup_agent.hub_store import iso

log = logging.getLogger(__name__)

router = APIRouter(prefix=ROUTE, include_in_schema=False)

PAGE = 100
# GitHub lists 3000 files at most; the app shows the first pages of them.
PAGES = 3
LINES_PER_FILE = 1500
LINES_TOTAL = 15_000
LINE_CHARS = 500
PATH_CHARS = 300
SECTION_CHARS = 200
KEPT = timedelta(minutes=5)
KEPT_HEADS = 16
STATUSES = frozenset({"added", "removed", "modified", "renamed", "copied", "changed", "unchanged"})
HEAD = re.compile(r"[0-9a-f]{7,64}")
_HUNK = re.compile(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@ ?(.*)")
_MARKS = frozenset(" +-\\")


@dataclass(frozen=True)
class Files:
    """A PR's changed files at one head commit."""

    head: str
    base: str
    files: list[dict[str, Any]]
    changed: int
    truncated: bool
    fetched: str


def not_github() -> HubError:
    return HubError(
        409, "not_github", "Only a GitHub pull request's files are read here: open it on its host."
    )


def _shown(text: str) -> str:
    """A code line as written, but what a reader could not see: a control or invisible
    format character (a bidirectional override) is shown as one replacement mark."""
    out = []
    for ch in text:
        if ch == "\t":
            out.append(ch)
        elif unicodedata.category(ch) in ("Cc", "Cf", "Cs", "Zl", "Zp"):
            out.append("�")
        else:
            out.append(ch)
    line = "".join(out)
    return line if len(line) <= LINE_CHARS else line[: LINE_CHARS - 1] + "…"


def _int(value: str | None, default: int) -> int:
    return int(value) if value is not None else default


def hunks_of(patch: str, budget: int) -> tuple[list[dict[str, Any]], int, bool]:
    """The hunks of a unified diff as GitHub serves a file's ``patch``: each with its header's
    numbers and its lines, each line still starting with its mark (`` ``, ``+``, ``-`` or
    ``\\``). At most ``budget`` lines; answers the lines used and whether some were left out."""
    hunks: list[dict[str, Any]] = []
    used = 0
    cut = False
    for raw in patch.replace("\r\n", "\n").split("\n"):
        found = _HUNK.match(raw)
        if found is not None:
            if used >= budget:
                cut = True
                break
            hunks.append(
                {
                    "index": len(hunks),
                    "old_start": int(found[1]),
                    "old_lines": _int(found[2], 1),
                    "new_start": int(found[3]),
                    "new_lines": _int(found[4], 1),
                    "section": plain(found[5], SECTION_CHARS),
                    "lines": [],
                }
            )
            continue
        if not hunks or not raw or raw[0] not in _MARKS:
            continue
        if used >= budget:
            cut = True
            break
        hunks[-1]["lines"].append(_shown(raw))
        used += 1
    return hunks, used, cut


def file_of(item: Any, budget: int) -> tuple[dict[str, Any] | None, int]:
    if not isinstance(item, dict) or not isinstance(item.get("filename"), str):
        return None, 0
    status = item.get("status")
    previous = item.get("previous_filename")
    patch = item.get("patch")
    hunks, used, cut = hunks_of(patch, budget) if isinstance(patch, str) else ([], 0, False)
    shown = {
        "path": plain(item["filename"], PATH_CHARS),
        "previous_path": plain(previous, PATH_CHARS) if isinstance(previous, str) else None,
        "status": status if status in STATUSES else "changed",
        "additions": item["additions"] if isinstance(item.get("additions"), int) else 0,
        "deletions": item["deletions"] if isinstance(item.get("deletions"), int) else 0,
        "hunks": hunks,
        "no_patch": not isinstance(patch, str),
        "truncated": cut,
    }
    return shown, used


class FileReader:
    """The files of each PR head read lately, kept ``KEPT``: a commit's diff does not change."""

    def __init__(self, clock: Any) -> None:
        self._clock = clock
        self._kept: dict[tuple[str, str, int, str], tuple[datetime, Files]] = {}
        self._lock = asyncio.Lock()

    async def read(self, github: HubGitHub, ref: PullRef) -> Files:
        pull = await github.host.call("GET", ref.path)
        try:
            head = pull["head"]["sha"]
            base = pull["base"]["ref"]
            changed = pull.get("changed_files")
        except (KeyError, TypeError) as exc:
            raise HostDown("GitHub answered oddly.") from exc
        if not isinstance(head, str) or not HEAD.fullmatch(head):
            raise HostDown("GitHub answered oddly.")
        key = (ref.owner.lower(), ref.repo.lower(), ref.number, head)
        now = self._clock()
        async with self._lock:
            kept = self._kept.get(key)
            if kept is not None and now < kept[0]:
                return kept[1]
        found = await self._files(github, ref, head, plain(base, 200), changed, now)
        async with self._lock:
            self._kept[key] = (now + KEPT, found)
            for stale in [k for k, (until, _) in self._kept.items() if until <= now]:
                del self._kept[stale]
            while len(self._kept) > KEPT_HEADS:
                del self._kept[min(self._kept, key=lambda k: self._kept[k][0])]
        return found

    async def _files(
        self, github: HubGitHub, ref: PullRef, head: str, base: str, changed: Any, now: datetime
    ) -> Files:
        listed: list[Any] = []
        for page in range(1, PAGES + 1):
            found = await github.host.call("GET", f"{ref.path}/files?per_page={PAGE}&page={page}")
            if not isinstance(found, list):
                raise HostDown("GitHub answered oddly.")
            listed += found
            if len(found) < PAGE:
                break
        files: list[dict[str, Any]] = []
        budget = LINES_TOTAL
        for item in listed:
            shown, used = file_of(item, min(LINES_PER_FILE, budget))
            if shown is not None:
                files.append(shown)
                budget -= used
        total = changed if isinstance(changed, int) and not isinstance(changed, bool) else None
        truncated = (total is not None and total > len(files)) or (
            total is None and len(listed) >= PAGE * PAGES
        )
        return Files(head, base, files, total or len(files), truncated, iso(now))


def reader_of(request: Request, github: HubGitHub) -> FileReader:
    state = request.app.state
    reader = getattr(state, "hub_pr_files", None)
    if not isinstance(reader, FileReader):
        reader = FileReader(github.now)
        state.hub_pr_files = reader
    return reader


async def pr_files(request: Request, pr: dict[str, Any]) -> Files:
    """The files of a PR as ``GET /dev`` shows it, read on GitHub now (or a moment ago)."""
    ref = pull_ref(pr["url"]) if pr["host"] == "github" else None
    if ref is None:
        raise not_github()
    github: HubGitHub | None = getattr(request.app.state, "hub_github", None)
    if github is None:
        raise HubError(503, "disabled", "The server holds no GitHub token.")
    try:
        return await reader_of(request, github).read(github, ref)
    except HostDown as exc:
        raise HubError(502, "upstream", str(exc)) from exc
    except HostRefused as exc:
        raise HubError(409, "host_refused", str(exc)) from exc


@router.get("/dev/prs/{pr_id}/files")
async def get_files(pr_id: str, request: Request, me: AppDevice) -> Response:
    """A GitHub PR's changed files and their hunks, at its head commit now (§7.1)."""
    ctx = hub_dev.context_of(request)
    view = await hub_dev.dev_view(request, ctx)
    found = await pr_files(request, view.pr(pr_id, ctx))
    log.info("Hub: files of PR %s read from device %s", pr_id, me.id)
    content = {
        "head": found.head,
        "base": found.base,
        "files": found.files,
        "changed_files": found.changed,
        "truncated": found.truncated,
        "fetched": found.fetched,
    }
    return respond(request, content)
