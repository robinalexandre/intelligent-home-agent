"""The server's own reads of GitLab and Azure DevOps for the followed repositories
(docs/dev-activity.md): every ``DEV_PROVIDER_POLL_SECONDS``, each account signed in with a
token, not paused, asks its host what the followed repositories hold for the user.

What it finds joins the dev activity the way GitHub's sync does (``hub_github_sync``): a
section per host (``gitlab``, ``ado``) with the review requests, the pipeline runs and the
issues, and the user's own open PRs as records the server keeps itself in
``<HUB_DIR>/dev-provider-sync.json``, never in the notes repository, whose pr-watch does not
read GitLab. A PR a computer's pr-watch already tracks (Azure DevOps) stays the computer's
record. Acknowledging, parking and stopping work on these records as on the others.

Nothing is asked while the dev activity is off, an account is paused or follows nothing.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from lineup_agent import dev_providers, hub_prs
from lineup_agent.dev_providers import ProviderDown, ProviderRefused
from lineup_agent.followed_repos import FollowedRepos
from lineup_agent.hub_cache import write_atomically

log = logging.getLogger(__name__)

STATE_FILE = "dev-provider-sync.json"
STATE_VERSION = 1
POLL_SECONDS = 300
UNREAD_KEPT = 20
DONE_KEPT = 50
# Refreshed this long before a GitLab token expires.
REFRESH_BEFORE = timedelta(minutes=5)
SYNCED = ("gitlab", "ado")


def utcnow() -> datetime:
    return datetime.now(UTC)


class ProviderSync:
    def __init__(
        self,
        store: FollowedRepos,
        http: httpx.AsyncClient,
        file: Path,
        every: float = POLL_SECONDS,
        client_ids: Callable[[], dict[str, str]] = dict,
        is_off: Callable[[], bool] = lambda: False,
        clock: Callable[[], datetime] = utcnow,
        sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
    ) -> None:
        self.store = store
        self.http = http
        self.every = every
        self._file = file
        self._client_ids = client_ids
        self._is_off = is_off
        self._clock = clock
        self._sleep = sleep
        # The sections by host kind (hub_prs.section_of's shape) and the records by PR id.
        self.sections: dict[str, dict[str, Any]] = {}
        self.records: dict[str, dict[str, Any]] = {}
        self.done: dict[str, dict[str, Any]] = {}
        # The PRs the user stopped following: never tracked again on their own.
        self.dismissed: set[str] = set()
        self.errors: list[str] = []
        self._lock = asyncio.Lock()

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
        sections = saved.get("sections") if isinstance(saved.get("sections"), dict) else {}
        self.sections = {
            kind: found
            for kind in SYNCED
            if (found := hub_prs.section_of(sections.get(kind))) is not None
        }
        for name in ("records", "done"):
            found = saved.get(name)
            kept = (
                {k: v for k, v in found.items() if hub_prs.is_record(v)}
                if isinstance(found, dict)
                else {}
            )
            setattr(self, name, kept)
        dismissed = saved.get("dismissed")
        self.dismissed = (
            {u for u in dismissed if isinstance(u, str)} if isinstance(dismissed, list) else set()
        )

    def save(self) -> None:
        payload = {
            "version": STATE_VERSION,
            "sections": self.sections,
            "records": self.records,
            "done": self.done,
            "dismissed": sorted(self.dismissed),
        }
        try:
            write_atomically(self._file, payload)
        except OSError as exc:
            log.warning("could not save the hub's %s: %s", self._file.name, exc)

    # --- Records the app writes to (hub_dev) ------------------------------------------------

    def holds(self, pr_id: str) -> bool:
        return pr_id in self.records

    def edit(self, pr_id: str, edit: Callable[[dict[str, Any]], None]) -> bool:
        entry = self.records.get(pr_id)
        if entry is None:
            return False
        edit(entry)
        self.save()
        return True

    def end(self, pr_id: str, stamp: str, by_user: bool = False) -> bool:
        """Read once merged or closed, or the user stops following it: kept among the
        recent ones, as pr-watch does."""
        entry = self.records.pop(pr_id, None)
        if entry is None:
            return False
        ended = {**entry, "ended": stamp, "unread": []}
        if by_user:
            self.dismissed.add(hub_prs.same_pr(entry["url"]))
        self.done[pr_id] = {**ended, hub_prs.ENDED_BY_USER: True} if by_user else ended
        self._trim_done()
        self.save()
        return True

    def _trim_done(self) -> None:
        if len(self.done) > DONE_KEPT:
            kept = sorted(self.done.items(), key=lambda kv: kv[1].get("ended", ""), reverse=True)
            self.done = dict(kept[:DONE_KEPT])

    # --- The poll --------------------------------------------------------------------------

    def accounts(self) -> list[dict[str, Any]]:
        """The accounts this sync reads: GitLab and Azure DevOps signed in with a token."""
        return [
            account
            for account in self.store.accounts
            if account["provider"] in SYNCED
            and account["auth"] in ("token", "device")
            and not account.get("paused")
            and self.store.has_token(account["id"])
        ]

    async def run_forever(self) -> None:
        while True:
            try:
                await self.run("poll")
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("the hub's GitLab and Azure DevOps poll failed")
            await self._sleep(self.every)

    async def run(self, why: str = "poll") -> bool:
        """One read of every account due; False when nothing was asked."""
        if self._is_off():
            return False
        async with self._lock:
            accounts = self.accounts()
            if not accounts:
                if self.sections or self.records:
                    # Every account gone or paused: nothing of theirs is shown any more.
                    self.sections, self.records = {}, {}
                    self.save()
                return False
            now = self._clock()
            at = hub_prs.minute_stamp(now)
            fresh: dict[str, dict[str, Any]] = {}
            seen_now: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
            errors: list[str] = []
            asked_hosts: set[str] = set()
            # A host that did not answer keeps what it showed last.
            kept: set[str] = set()
            for account in accounts:
                followed = self.store.followed(account["id"])
                if not followed:
                    continue
                provider = await self._provider(account, errors)
                if provider is None:
                    kept.add(account["provider"])
                    continue
                try:
                    me = await provider.whoami()
                except (ProviderDown, ProviderRefused) as exc:
                    errors.append(f"{account['label']}: {exc}")
                    kept.add(account["provider"])
                    if isinstance(exc, ProviderRefused):
                        self.store.update_account(account["id"], error="token_refused")
                    continue
                activity = await provider.activity(me, followed, hub_prs.BUILDS_PER_PLACE, now)
                errors += [f"{account['label']}: {line}" for line in activity.errors]
                kind = account["provider"]
                asked_hosts.add(kind)
                section = fresh.setdefault(
                    kind,
                    {
                        "at": at,
                        "by": "assistant",
                        "kinds": {"runs": at, "running": at, "lists": at},
                        "prs": {},
                        "builds": [],
                        "reviews": [],
                        "issues": [],
                    },
                )
                for name in ("builds", "reviews", "issues"):
                    section[name] += getattr(activity, name)
                for url, seen in activity.prs.items():
                    section["prs"][url] = {"at": at, "me": me, "seen": seen}
                    seen_now[url] = (account, seen)
                if account.get("error"):
                    self.store.update_account(account["id"], error="")
                await self._ended(provider, account, seen_now)
            self._records(seen_now, now)
            for kind in SYNCED:
                if kind in fresh:
                    self.sections[kind] = hub_prs.section_of(fresh[kind]) or {}
                elif kind not in asked_hosts and kind not in kept:
                    self.sections.pop(kind, None)
            self.errors = errors
            self.save()
            for line in errors[:5]:
                log.warning("the hub's provider %s: %s", why, line)
            return True

    async def _provider(
        self, account: dict[str, Any], errors: list[str]
    ) -> dev_providers.Provider | None:
        ident = account["id"]
        token = self.store.token(ident)
        provider = dev_providers.provider(
            account["provider"], self.http, account["host"], token, account.get("org") or ""
        )
        refresh, expires = self.store.refresh_token(ident)
        expires_at = hub_prs.moment(expires)
        if refresh and expires_at is not None and self._clock() >= expires_at - REFRESH_BEFORE:
            client = self._client_ids().get(account["host"], "")
            try:
                granted = await provider.refresh(client, refresh) if client else None
            except (ProviderDown, ProviderRefused) as exc:
                granted = None
                errors.append(f"{account['label']}: the sign-in could not be renewed ({exc})")
            if granted is None:
                self.store.update_account(ident, error="signed_out")
                return None
            self.store.set_token(ident, granted)
            provider.token = granted.token
        return provider

    async def _ended(
        self,
        provider: dev_providers.Provider,
        account: dict[str, Any],
        seen_now: dict[str, tuple[dict[str, Any], dict[str, Any]]],
    ) -> None:
        """The records of this account no longer open: asked once more for how they ended."""
        for entry in list(self.records.values()):
            url = entry["url"]
            if url in seen_now or self.store.rule(url).managed is False:
                continue
            if provider.path_of(url) is None:
                continue
            try:
                seen = await provider.pull(url)
            except (ProviderDown, ProviderRefused):
                continue
            if seen is not None:
                seen_now[url] = (account, seen)

    def _records(
        self, seen_now: dict[str, tuple[dict[str, Any], dict[str, Any]]], now: datetime
    ) -> None:
        stamp = hub_prs.minute_stamp(now)
        by_url = {entry["url"]: name for name, entry in self.records.items()}
        for url, (_, seen) in seen_now.items():
            name = by_url.get(url) or hub_prs.record_name(url)
            entry = self.records.get(name)
            if entry is None:
                if seen["status"] in hub_prs.FINAL or hub_prs.same_pr(url) in self.dismissed:
                    continue
                self.records[name] = {
                    "url": url,
                    "note": "opened",
                    "auto": "opened",
                    "added": stamp,
                    "checked": stamp,
                    "seen": seen,
                    "unread": [],
                }
                continue
            prefix = f"{hub_prs.label(entry)}: "
            lines = hub_prs.changes(entry, seen, set(), set())
            news = [line.removeprefix(prefix) for line in lines]
            unread = list(dict.fromkeys(entry.get("unread", []) + news))[-UNREAD_KEPT:]
            entry.update({"seen": seen, "checked": stamp, "unread": unread})
            if seen["status"] in hub_prs.FINAL:
                self.done[name] = {**self.records.pop(name), "ended": stamp}
        self._trim_done()


def open_provider_sync(
    app: Any,
    store: FollowedRepos | None,
    http: httpx.AsyncClient,
    hub_dir: str,
    every: float,
    client_ids: Callable[[], dict[str, str]],
    is_off: Callable[[], bool],
) -> ProviderSync | None:
    app.state.dev_provider_sync = None
    if store is None or every <= 0:
        return None
    sync = ProviderSync(
        store, http, Path(hub_dir) / STATE_FILE, every, client_ids=client_ids, is_off=is_off
    )
    sync.load()
    app.state.dev_provider_sync = sync
    return sync
