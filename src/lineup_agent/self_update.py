"""The server updates itself, on the user's say-so (docs/updates.md).

Once a day, during the day, the agent looks for a newer release of the project on GitHub (the
public releases API, no token), in the same major version. A release carries notes for the
people who use it (release-notes/<version>.json, release_notes.py). Then, by the user's
choice (``GET``/``PUT /hub/v1/updates``, kept in ``DATA_DIR/self-update.json``, ``SELF_UPDATE``
before any):

- ``ask`` (the default): the notes and two buttons, Install and Not now, in the main chats,
  once per release. A tap on Install, or the app's Install (``POST /hub/v1/updates/install``),
  asks the server's root side to install it.
- ``auto``: the same, said in the chats, installed at once.
- ``never``: nothing is looked for.

The agent never installs anything itself: it leaves a request, ``v<version>`` and nothing
else, in a file the server's root side reads as hostile (``SELF_UPDATE_REQUESTS``):
deploy/self_update.py on a server installed by deploy/install.sh, the warden and the updater
on the Hostinger path (deploy/hostinger.yml). That side checks the version against the
project's releases itself, installs it, checks the agent answers and goes back to the
version before when it does not, and writes how it went in ``SELF_UPDATE_STATUS``. The agent
reads it (after its own restart) and tells the user once.

A server with neither setting (installed by hand, docs/setup.md) is told about a release once,
with how to update it by hand.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import tempfile
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, Request, Response

from lineup_agent import release_notes
from lineup_agent.hub import ROUTE, AppDevice, HubError, invalid, not_found, read_json, respond
from lineup_agent.i18n import LANGUAGES, strings

log = logging.getLogger(__name__)

REPOSITORY = "robinalexandre/lineup"
RELEASES_URL = "https://api.github.com/repos/{repository}/releases?per_page=30"
NOTES_URL = "https://raw.githubusercontent.com/{repository}/{tag}/release-notes/{version}.json"
DOCS_URL = "https://lineup-agent.tech/docs/updates/"
DOCS_URL_FR = "https://lineup-agent.tech/fr/docs/updates/"
MODES = ("ask", "auto", "never")
STATE_FILE = "self-update.json"
REQUEST_FILE = "update"
CHECK_EVERY = 24 * 3600
LOOK_EVERY_AT_MOST = 15 * 60
# Local hours when a release is looked for, proposed or installed by itself: never at night.
HOURS = (9, 20)
LOOK_EVERY = 10 * 60
FIRST_LOOK = 5 * 60
# What the root side writes in its status, and the words it gives for a failure.
STATES = ("fetching", "restarting", "checking", "done", "rolled_back", "failed", "broken")
FINAL = ("done", "rolled_back", "failed", "broken")
REASONS = ("download", "unhealthy", "refused", "busy")
# A request the root side never answered is forgotten after this long.
REQUEST_TIMEOUT = 3 * 3600
_VERSION = re.compile(r"(\d{1,4})\.(\d{1,4})\.(\d{1,4})")
_TAG = re.compile(r"v(\d{1,4}\.\d{1,4}\.\d{1,4})")


def parse_version(text: Any) -> tuple[int, int, int] | None:
    if not isinstance(text, str) or not (found := _VERSION.fullmatch(text)):
        return None
    return int(found.group(1)), int(found.group(2)), int(found.group(3))


def newer(candidate: str, current: str) -> bool:
    """A later release of the same major version: a new major is installed by hand."""
    new, now = parse_version(candidate), parse_version(current)
    return new is not None and now is not None and new[0] == now[0] and new > now


@dataclass
class Release:
    version: str
    published_at: str
    # None: the release carries no notes (1.0.0), or they could not be read.
    notes: dict[str, list[str]] | None

    @property
    def tag(self) -> str:
        return f"v{self.version}"

    def as_json(self) -> dict[str, Any]:
        return {"version": self.version, "published_at": self.published_at, "notes": self.notes}

    @classmethod
    def of(cls, data: Any) -> Release | None:
        if not isinstance(data, dict) or parse_version(data.get("version")) is None:
            return None
        notes = data.get("notes")
        if notes is not None and release_notes.problems(
            {"version": data["version"], "notes": notes}
        ):
            notes = None
        return cls(data["version"], str(data.get("published_at") or "")[:40], notes)


class ReleaseFeed:
    """The project's releases on GitHub: the newest one of the same major version."""

    def __init__(self, http: httpx.AsyncClient, repository: str = REPOSITORY) -> None:
        self.http = http
        self.repository = repository

    async def newest(self, current: str) -> Release | None:
        answer = await self.http.get(
            RELEASES_URL.format(repository=self.repository),
            headers={"Accept": "application/vnd.github+json"},
            timeout=20,
        )
        answer.raise_for_status()
        listed = answer.json()
        found: list[tuple[tuple[int, int, int], str, str]] = []
        for release in listed if isinstance(listed, list) else []:
            if not isinstance(release, dict) or release.get("draft") or release.get("prerelease"):
                continue
            tag = _TAG.fullmatch(str(release.get("tag_name") or ""))
            if tag and newer(tag.group(1), current):
                version = tag.group(1)
                published = str(release.get("published_at") or "")[:40]
                found.append((parse_version(version) or (0, 0, 0), version, published))
        if not found:
            return None
        _, version, published = max(found)
        return Release(version, published, await self.notes(version))

    async def notes(self, version: str) -> dict[str, list[str]] | None:
        url = NOTES_URL.format(repository=self.repository, tag=f"v{version}", version=version)
        try:
            answer = await self.http.get(url, timeout=20)
            answer.raise_for_status()
            return release_notes.parse(answer.text, version)
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("The notes of %s could not be read: %s", version, exc)
            return None


class RootSide:
    """Where the agent asks the server's root side for an update, and reads how it went."""

    def __init__(self, requests: Path | None, status: Path | None) -> None:
        self.requests = requests
        self.status_file = status

    @property
    def installable(self) -> bool:
        return self.requests is not None

    def request(self, version: str) -> None:
        """``v<version>`` in the request file: written under a dotted name, then renamed, so
        the root side never reads half of it."""
        if self.requests is None or parse_version(version) is None:
            raise ValueError("nothing to ask")
        temporary = self.requests / f".{REQUEST_FILE}.new"
        temporary.write_text(f"v{version}\n", encoding="utf-8")
        os.replace(temporary, self.requests / REQUEST_FILE)
        log.info("Asked the server's root side to install %s", version)

    def status(self) -> dict[str, Any] | None:
        """How the last update went, as the root side wrote it; None when unreadable."""
        if self.status_file is None:
            return None
        try:
            data = json.loads(self.status_file.read_text(encoding="utf-8")[:4096])
        except (OSError, ValueError):
            return None
        if not isinstance(data, dict) or data.get("state") not in STATES:
            return None
        version = data.get("version")
        previous = data.get("from")
        reason = data.get("reason")
        return {
            "state": data["state"],
            "version": version if parse_version(version) else None,
            "from": previous if parse_version(previous) else None,
            "reason": reason if reason in REASONS else None,
            "at": str(data.get("at") or "")[:40],
        }


def _write_json(path: Path, content: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.stem}-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            json.dump(content, file, ensure_ascii=False, indent=2)
            file.write("\n")
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


class Refused(Exception):
    """An install that cannot be asked for: ``code`` for the app, the message for the log."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code


# A question to the main chats: (text, options) -> its id, or None when no chat took it.
Ask = Callable[[str, list[str]], Awaitable[str | None]]
Tell = Callable[[str], Awaitable[None]]


class SelfUpdate:
    def __init__(
        self,
        *,
        current: str,
        default_mode: str,
        feed: ReleaseFeed,
        root: RootSide,
        state_file: Path,
        timezone: str,
        language: str,
        ask: Ask,
        tell: Tell,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.current = current
        self.default_mode = default_mode if default_mode in MODES else "ask"
        self.feed = feed
        self.root = root
        self.state_file = state_file
        try:
            self.zone = ZoneInfo(timezone)
        except (ValueError, KeyError):
            self.zone = ZoneInfo("UTC")
        self.language = language
        self.s = strings(language)
        self.ask_chats = ask
        self.tell = tell
        self.clock = clock
        self.state = self._read()
        self._looked_at = 0.0

    # --- What is kept ------------------------------------------------------------------

    def _read(self) -> dict[str, Any]:
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            data = {}
        except (OSError, ValueError) as exc:
            log.warning("%s unreadable (%s): starting afresh", self.state_file, exc)
            data = {}
        if not isinstance(data, dict):
            data = {}
        proposed = data.get("proposed")
        return {
            "mode": data.get("mode") if data.get("mode") in MODES else None,
            "checked_at": float(data.get("checked_at") or 0),
            "latest": data.get("latest") if Release.of(data.get("latest")) else None,
            "proposed": proposed if isinstance(proposed, dict) else {},
            "declined": [v for v in data.get("declined") or [] if parse_version(v)],
            "failed": [v for v in data.get("failed") or [] if parse_version(v)],
            "requested": data.get("requested") if isinstance(data.get("requested"), dict) else None,
            "told": str(data.get("told") or ""),
        }

    def _save(self) -> None:
        try:
            _write_json(self.state_file, self.state)
        except OSError as exc:
            log.warning("The update's state not kept: %s", exc)

    @property
    def mode(self) -> str:
        return self.state["mode"] or self.default_mode

    def set_mode(self, mode: str) -> None:
        if mode not in MODES:
            raise ValueError(mode)
        self.state["mode"] = mode
        self._save()

    @property
    def latest(self) -> Release | None:
        release = Release.of(self.state["latest"])
        return release if release and newer(release.version, self.current) else None

    # --- Words -------------------------------------------------------------------------

    def _notes(self, release: Release) -> str:
        lines = release_notes.lines(release.notes, self.language) if release.notes else []
        return "\n".join(f"• {line}" for line in lines) or "•"

    def _link(self) -> str:
        return DOCS_URL_FR if self.language == "fr" else DOCS_URL

    def options(self) -> list[str]:
        return [self.s.update_install, self.s.update_later]

    def _reason(self, code: str | None) -> str:
        return getattr(self.s, f"update_reason_{code}", None) or self.s.update_reason_unknown

    # --- Looking and proposing -----------------------------------------------------------

    def daytime(self) -> bool:
        hour = datetime.fromtimestamp(self.clock(), self.zone).hour
        return HOURS[0] <= hour < HOURS[1]

    def busy(self) -> bool:
        requested = self.state["requested"]
        return bool(requested) and self.clock() - float(requested.get("at", 0)) < REQUEST_TIMEOUT

    async def check(self, *, force: bool = False) -> Release | None:
        """Looks for a newer release once a day (``force``: now), then acts on it."""
        if self.mode == "never" and not force:
            return None
        if not force and self.clock() - self.state["checked_at"] < CHECK_EVERY:
            return self.latest
        try:
            found = await self.feed.newest(self.current)
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("Could not look for a newer release: %s", exc)
            return self.latest
        self.state["checked_at"] = self.clock()
        self.state["latest"] = found.as_json() if found else None
        self._save()
        if found is not None and not force:
            await self.act(found)
        return found

    async def look(self) -> None:
        """The app's "check now": looks for a release unless one was looked for in the last
        15 minutes, in which case what was found stays."""
        last = max(self.state["checked_at"], self._looked_at)
        if self.clock() - last < LOOK_EVERY_AT_MOST:
            return
        self._looked_at = self.clock()
        await self.check(force=True)

    async def act(self, release: Release) -> None:
        """Once per release: proposed, installed (``auto``) or told how to install by hand."""
        version = release.version
        if self.mode == "never" or version in self.state["proposed"] or self.busy():
            return
        notes = self._notes(release)
        if not self.root.installable:
            await self.tell(
                self.s.update_by_hand.format(version=version, notes=notes, link=self._link())
            )
            self.state["proposed"][version] = ""
        elif self.mode == "auto" and version not in self.state["failed"]:
            await self.tell(self.s.update_auto.format(version=version, notes=notes))
            self.state["proposed"][version] = ""
            self._save()
            try:
                self.install(version)
            except Refused as exc:
                log.warning("The update to %s was not asked for: %s", version, exc)
        else:
            question = self.s.update_proposal.format(version=version, notes=notes)
            asked = await self.ask_chats(question, self.options())
            if asked is None:
                # No chat took it: asked again at the next look.
                return
            self.state["proposed"][version] = asked
        self._save()

    async def answer(self, question_id: str, selected: list[str]) -> str | None:
        """A tap on a proposal in a chat: the words to say under it, None when the question
        is not one of ours."""
        version = next(
            (v for v, asked in self.state["proposed"].items() if asked and asked == question_id),
            None,
        )
        if version is None:
            return None
        if self.s.update_install in selected:
            try:
                return self.install(version)
            except Refused as exc:
                if exc.code == "not_latest":
                    return self.s.update_gone.format(version=version)
                return self.s.update_failed.format(version=version, reason=self._reason(exc.code))
        if self.s.update_later in selected:
            if version not in self.state["declined"]:
                self.state["declined"].append(version)
                self._save()
            return self.s.update_declined.format(current=self.current)
        return None

    def install(self, version: str) -> str:
        """Asks the root side for ``version``: only the newest release found, newer than this
        one, one at a time. The words that say it started."""
        latest = self.latest
        if latest is None or latest.version != version:
            raise Refused("not_latest", f"{version} is not the release to install")
        if not self.root.installable:
            raise Refused("not_set_up", "this server is updated by hand")
        if self.busy():
            raise Refused("busy", "an update is already under way")
        try:
            self.root.request(version)
        except (OSError, ValueError) as exc:
            raise Refused("refused", f"the request could not be written: {exc}") from exc
        self.state["requested"] = {"version": version, "at": self.clock()}
        self._save()
        return self.s.update_installing.format(version=version)

    # --- How it went ---------------------------------------------------------------------

    def _finished(self, status: dict[str, Any]) -> str:
        version = status["version"] or "?"
        state = status["state"]
        if state == "done":
            return self.s.update_done.format(version=version)
        if state == "broken":
            return self.s.update_broken.format(version=version, link=self._link())
        reason = self._reason(status["reason"])
        if state == "rolled_back":
            previous = status["from"] or self.current
            return self.s.update_rolled_back.format(
                version=version, previous=previous, reason=reason
            )
        return self.s.update_failed.format(version=version, reason=reason)

    async def follow(self) -> None:
        """Tells the user once how the last update went, as the root side wrote it."""
        status = self.root.status()
        if status is None or status["state"] not in FINAL or status["at"] == self.state["told"]:
            if self.state["requested"] and not self.busy():
                log.warning("The update asked for got no answer: forgotten")
                self.state["requested"] = None
                self._save()
            return
        if status["state"] != "done" and status["version"]:
            if status["version"] not in self.state["failed"]:
                self.state["failed"].append(status["version"])
        try:
            await self.tell(self._finished(status))
        except Exception as exc:
            log.warning("Could not say how the update went: %s", exc)
            return
        self.state["told"] = status["at"]
        self.state["requested"] = None
        self._save()

    async def run(self, every: float = LOOK_EVERY, first: float = FIRST_LOOK) -> None:
        """How the last update went, told at once; a release looked for ``first`` seconds
        after the start (a server starting again and again never asks GitHub each time),
        then every ``every``, once a day, during the day."""
        started = self.clock()
        while True:
            try:
                await self.follow()
                if self.clock() - started >= first and self.daytime():
                    await self.check()
            except Exception:
                log.exception("The look for a newer release failed")
            await asyncio.sleep(every)

    # --- For the app -------------------------------------------------------------------

    def as_json(self, language: str) -> dict[str, Any]:
        latest = self.latest
        status = self.root.status()
        return {
            "mode": self.mode,
            "default_mode": self.default_mode,
            "current": self.current,
            "latest": {
                "version": latest.version,
                "published_at": latest.published_at or None,
                "notes": release_notes.lines(latest.notes, language) if latest.notes else [],
            }
            if latest
            else None,
            "installable": self.root.installable,
            "installing": self.busy(),
            "status": status,
            "checked_at": _iso(self.state["checked_at"]) if self.state["checked_at"] else None,
        }


def _iso(timestamp: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(timestamp))


def open_self_update(
    settings: Any,
    http: httpx.AsyncClient,
    ask: Ask,
    tell: Tell,
    *,
    current: str,
) -> SelfUpdate:
    requests = Path(settings.self_update_requests) if settings.self_update_requests else None
    status = Path(settings.self_update_status) if settings.self_update_status else None
    return SelfUpdate(
        current=current,
        default_mode=settings.self_update,
        feed=ReleaseFeed(http),
        root=RootSide(requests, status),
        state_file=Path(settings.data_dir) / STATE_FILE,
        timezone=settings.timezone,
        language=settings.language,
        ask=ask,
        tell=tell,
    )


# --- Routes (docs/hub-api.md §24) -----------------------------------------------------------

router = APIRouter(prefix=ROUTE, include_in_schema=False)


def _updates(request: Request) -> SelfUpdate:
    found = getattr(request.app.state, "self_update", None)
    if getattr(request.app.state, "hub", None) is None or not isinstance(found, SelfUpdate):
        raise not_found("Updates are not followed on this server.")
    return found


def _language(request: Request) -> str:
    asked = request.query_params.get("lang", "").strip()
    if asked in release_notes.LANGUAGES or asked in LANGUAGES:
        return asked
    return request.app.state.settings.language


@router.get("/updates")
async def get_updates(request: Request, me: AppDevice) -> Response:
    return respond(request, _updates(request).as_json(_language(request)))


@router.post("/updates/check")
async def check_updates(request: Request, me: AppDevice) -> Response:
    """Looks for a release now, at most every 15 minutes: the app's Check for updates."""
    updates = _updates(request)
    await updates.look()
    return respond(request, updates.as_json(_language(request)))


@router.put("/updates")
async def set_updates(request: Request, me: AppDevice) -> Response:
    """Ask each time, install by itself, or never look: only a paired app may choose."""
    updates = _updates(request)
    body = await read_json(request)
    mode = body.get("mode")
    if mode not in MODES:
        raise invalid("mode", "mode is ask, auto or never.")
    if mode != updates.mode:
        log.info("Updates: %s, chosen by %s", mode, me.id)
    updates.set_mode(mode)
    return respond(request, updates.as_json(_language(request)))


@router.post("/updates/install")
async def install_update(request: Request, me: AppDevice) -> Response:
    """The newest release found, installed now: the app's Install button."""
    updates = _updates(request)
    body = await read_json(request)
    version = body.get("version")
    if parse_version(version) is None:
        raise invalid("version", "version is MAJOR.MINOR.PATCH.")
    try:
        updates.install(version)
    except Refused as exc:
        raise HubError(409, exc.code, str(exc)) from exc
    log.info("Update to %s asked for by %s", version, me.id)
    return respond(request, updates.as_json(_language(request)), 202)
