"""The repositories the dev activity follows, and the provider accounts that reach them
(docs/dev-activity.md, docs/hub-api.md §29).

Two files in ``HUB_DIR``, both readable by the agent's user only:

- ``dev-repos.json``: the accounts (a provider, its host, how it signs in, paused, actions
  allowed) and the repositories followed on each, with what each is followed for. Served to
  the apps as it is.
- ``dev-tokens.json``: the tokens a sign-in gave and the device flows waiting for the user.
  Never served: a client only ever learns whether an account has a token.

The list is a filter over what the dev activity reads and shows. A host with no account is
not filtered (an older setup keeps working as it did). An account with ``everything`` follows
every repository it reaches as before, except the ones listed with their own choices: that is
what the migration of an older setup makes, so nothing it showed disappears. A new account
follows only what the user ticks.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from lineup_agent import dev_providers, hub_prs
from lineup_agent.hub_cache import write_atomically

log = logging.getLogger(__name__)

LIST_FILE = "dev-repos.json"
TOKENS_FILE = "dev-tokens.json"
VERSION = 1
FOLLOW = dev_providers.FOLLOW
# What a newly ticked repository is followed for: what to read, not what may act on it.
DEFAULT_FOLLOW = ("prs", "ci", "issues")
AUTH = ("server", "device", "token", "computers")
REPOS_KEPT = 500
ACCOUNTS_KEPT = 20
_ID = re.compile(r"[^a-z0-9.-]+")


def utcnow() -> datetime:
    return datetime.now(UTC)


def account_id(kind: str, host: str, org: str = "") -> str:
    """One account per provider, host and organization: its id says which."""
    return _ID.sub("-", f"{kind}-{org or host}".lower()).strip("-")[:80]


def repo_id(account: str, path: str) -> str:
    digest = hashlib.sha1(f"{account}/{path.lower()}".encode(), usedforsecurity=False)
    return f"r_{digest.hexdigest()[:10]}"


@dataclass(frozen=True)
class Rule:
    """What a link's repository is followed for; ``managed`` is false for a host no
    account covers, which the list leaves alone."""

    kinds: frozenset[str]
    managed: bool = True

    def allows(self, kind: str) -> bool:
        return not self.managed or kind in self.kinds


OPEN = Rule(frozenset(FOLLOW), managed=False)
CLOSED = Rule(frozenset())


class FollowedRepos:
    def __init__(self, folder: Path | str, clock: Callable[[], datetime] = utcnow) -> None:
        self.folder = Path(folder)
        self._clock = clock
        self._lock = threading.RLock()
        self.accounts: list[dict[str, Any]] = []
        self.repos: list[dict[str, Any]] = []
        self.migrated = ""
        self.seeded = ""
        # The accounts the user removed: their host stays unfollowed, not back to unfiltered.
        self.removed: list[str] = []
        self._tokens: dict[str, dict[str, Any]] = {}
        self._devices: dict[str, dict[str, Any]] = {}
        # Called after every change (the hub's GitHub takes its token and actions from it).
        self.on_change: list[Callable[[], None]] = []
        self._providers: dict[str, dev_providers.Provider] = {}

    # --- Files -----------------------------------------------------------------------------

    def load(self) -> None:
        listed = _read(self.folder / LIST_FILE)
        if listed.get("version") == VERSION:
            self.accounts = [a for a in listed.get("accounts", []) if _is_account(a)]
            known = {a["id"] for a in self.accounts}
            self.repos = [
                r for r in listed.get("repos", []) if _is_repo(r) and r["account"] in known
            ]
            self.migrated = str(listed.get("migrated") or "")
            self.seeded = str(listed.get("seeded") or "")
            removed = listed.get("removed")
            self.removed = (
                [r for r in removed if isinstance(r, str)] if isinstance(removed, list) else []
            )
        tokens = _read(self.folder / TOKENS_FILE)
        found = tokens.get("tokens")
        self._tokens = (
            {k: v for k, v in found.items() if isinstance(v, dict) and _is_token(v)}
            if isinstance(found, dict)
            else {}
        )
        devices = tokens.get("devices")
        self._devices = (
            {k: v for k, v in devices.items() if isinstance(v, dict)}
            if isinstance(devices, dict)
            else {}
        )
        self._providers = {}

    def save(self) -> None:
        with self._lock:
            write_atomically(
                self.folder / LIST_FILE,
                {
                    "version": VERSION,
                    "migrated": self.migrated,
                    "seeded": self.seeded,
                    "accounts": self.accounts,
                    "repos": self.repos,
                    "removed": self.removed,
                },
            )
            write_atomically(
                self.folder / TOKENS_FILE,
                {"version": VERSION, "tokens": self._tokens, "devices": self._devices},
            )
            self._providers = {}
        for listener in list(self.on_change):
            try:
                listener()
            except Exception:
                log.exception("a listener of the followed repositories failed")

    # --- Accounts --------------------------------------------------------------------------

    def account(self, ident: str) -> dict[str, Any] | None:
        return next((a for a in self.accounts if a["id"] == ident), None)

    def account_for(self, kind: str, host: str = "") -> dict[str, Any] | None:
        host = host or dev_providers.PROVIDERS[kind].default_host
        return next((a for a in self.accounts if a["provider"] == kind and a["host"] == host), None)

    def add_account(
        self,
        kind: str,
        *,
        host: str = "",
        org: str = "",
        auth: str = "token",
        everything: bool = False,
        write: bool = False,
        login: str = "",
        port: int = dev_providers.HTTPS_PORT,
        local_network: bool = False,
    ) -> dict[str, Any]:
        cls = dev_providers.PROVIDERS[kind]
        host = host or cls.default_host
        ident = account_id(kind, host, org)
        with self._lock:
            if self.account(ident) is not None:
                raise KeyError(ident)
            if len(self.accounts) >= ACCOUNTS_KEPT:
                raise OverflowError(f"{ACCOUNTS_KEPT} accounts at most")
            self.removed = [r for r in self.removed if r != ident]
            entry = {
                "id": ident,
                "provider": kind,
                "host": host,
                "org": org,
                "label": cls.label if host == cls.default_host else f"{cls.label} ({host})",
                "auth": auth,
                "login": login,
                "write": write,
                "paused": False,
                "everything": everything,
                "scopes": [],
                "added": hub_prs.minute_stamp(self._clock()),
                "error": "",
                "port": port,
                # Only the user turns it on: a private address is refused otherwise.
                "local_network": local_network,
            }
            self.accounts.append(entry)
            self.save()
            return entry

    def update_account(self, ident: str, **changes: Any) -> dict[str, Any]:
        with self._lock:
            entry = self.account(ident)
            if entry is None:
                raise KeyError(ident)
            entry.update({k: v for k, v in changes.items() if v is not None})
            self.save()
            return entry

    def remove_account(self, ident: str) -> None:
        with self._lock:
            if self.account(ident) is None:
                raise KeyError(ident)
            self.accounts = [a for a in self.accounts if a["id"] != ident]
            self.repos = [r for r in self.repos if r["account"] != ident]
            self._tokens.pop(ident, None)
            self._devices.pop(ident, None)
            if ident not in self.removed:
                self.removed.append(ident)
            self.save()

    # --- Tokens (never served) -------------------------------------------------------------

    def token(self, ident: str) -> str:
        found = self._tokens.get(ident)
        return found["token"] if found else ""

    def has_token(self, ident: str) -> bool:
        return bool(self.token(ident))

    def refresh_token(self, ident: str) -> tuple[str, str]:
        found = self._tokens.get(ident) or {}
        return str(found.get("refresh") or ""), str(found.get("expires_at") or "")

    def set_token(self, ident: str, granted: dev_providers.Granted | str) -> None:
        if isinstance(granted, str):
            granted = dev_providers.Granted(granted)
        with self._lock:
            self._tokens[ident] = {
                "token": granted.token,
                "refresh": granted.refresh,
                "expires_at": granted.expires_at,
            }
            entry = self.account(ident)
            if entry is not None and granted.scopes:
                entry["scopes"] = list(granted.scopes)
            self.save()

    def device(self, ident: str) -> dict[str, Any] | None:
        return self._devices.get(ident)

    def set_device(self, ident: str, flow: dict[str, Any] | None) -> None:
        with self._lock:
            if flow is None:
                self._devices.pop(ident, None)
            else:
                self._devices[ident] = flow
            self.save()

    def secrets(self) -> list[str]:
        """Every token held, for a check that none is ever served."""
        return [t["token"] for t in self._tokens.values()] + [
            str(d.get("device_code") or "") for d in self._devices.values()
        ]

    # --- Repositories ----------------------------------------------------------------------

    def repo(self, ident: str) -> dict[str, Any] | None:
        return next((r for r in self.repos if r["id"] == ident), None)

    def follow(
        self,
        account: str,
        path: str,
        url: str,
        follow: Iterable[str] | None = None,
        paused: bool | None = None,
    ) -> dict[str, Any]:
        """Adds the repository, or changes what it is followed for."""
        with self._lock:
            if self.account(account) is None:
                raise KeyError(account)
            ident = repo_id(account, path)
            entry = self.repo(ident)
            kinds = sorted(set(DEFAULT_FOLLOW if follow is None else follow) & set(FOLLOW))
            if entry is None:
                if len(self.repos) >= REPOS_KEPT:
                    raise OverflowError(f"{REPOS_KEPT} repositories at most")
                entry = {
                    "id": ident,
                    "account": account,
                    "path": path,
                    "url": url,
                    "follow": kinds,
                    "paused": bool(paused),
                    "added": hub_prs.minute_stamp(self._clock()),
                }
                self.repos.append(entry)
            else:
                if follow is not None:
                    entry["follow"] = kinds
                if paused is not None:
                    entry["paused"] = paused
                if url:
                    entry["url"] = url
            self.save()
            return entry

    def update_repo(
        self, ident: str, follow: Iterable[str] | None = None, paused: bool | None = None
    ) -> dict[str, Any]:
        entry = self.repo(ident)
        if entry is None:
            raise KeyError(ident)
        return self.follow(entry["account"], entry["path"], entry["url"], follow, paused)

    def remove_repo(self, ident: str) -> None:
        with self._lock:
            if self.repo(ident) is None:
                raise KeyError(ident)
            self.repos = [r for r in self.repos if r["id"] != ident]
            self.save()

    # --- The filter ------------------------------------------------------------------------

    def provider_of(self, account: dict[str, Any]) -> dev_providers.Provider:
        found = self._providers.get(account["id"])
        if found is None:
            found = dev_providers.provider(
                account["provider"],
                None,
                account["host"],
                "",
                account.get("org", ""),  # type: ignore[arg-type]
            )
            self._providers[account["id"]] = found
        return found

    def rule(self, url: str, row: dict[str, Any] | None = None) -> Rule:
        """What the repository of a PR, run or issue link is followed for."""
        for account in self.accounts:
            path = self.provider_of(account).path_of(url, row)
            if path is None:
                continue
            org = account.get("org") or ""
            if org and not path.lower().startswith(f"{org.lower()}/"):
                continue
            return self.rule_of(account, path)
        return CLOSED if self._removed_host(url) else OPEN

    def _removed_host(self, url: str) -> bool:
        """The link's host had an account the user removed."""
        if not self.removed:
            return False
        host = hub_prs.host_of(url)
        if host == "ado":
            path = dev_providers.ado_path(url, {"repo": "x"})
            ident = account_id("ado", "dev.azure.com", path.split("/")[0]) if path else ""
        else:
            kind = {"github": "github", "gitlab": "gitlab"}.get(host, "")
            ident = account_id(kind, hub_prs.link_host(url) or "") if kind else ""
        return bool(ident) and ident in self.removed

    def rule_of(self, account: dict[str, Any], path: str) -> Rule:
        if account.get("paused"):
            return CLOSED
        entry = self.repo(repo_id(account["id"], path))
        if entry is not None:
            return CLOSED if entry["paused"] else Rule(frozenset(entry["follow"]))
        return Rule(frozenset(FOLLOW)) if account.get("everything") else CLOSED

    def allows(self, url: str, kind: str, row: dict[str, Any] | None = None) -> bool:
        return self.rule(url, row).allows(kind)

    def allows_github(self, repo: str, kind: str) -> bool:
        """For a GitHub ``owner/name`` (coding jobs, the security watch)."""
        return self.allows(f"https://github.com/{repo}", kind)

    def followed(self, account: str) -> dict[str, set[str]]:
        """The repositories an account follows and for what, paused ones left out."""
        entry = self.account(account)
        if entry is None or entry.get("paused"):
            return {}
        return {
            r["path"]: set(r["follow"])
            for r in self.repos
            if r["account"] == account and not r["paused"] and r["follow"]
        }

    def managed(self, kind: str, host: str = "") -> bool:
        return self.account_for(kind, host) is not None

    # --- What the apps see -----------------------------------------------------------------

    def account_json(self, entry: dict[str, Any]) -> dict[str, Any]:
        flow = self._devices.get(entry["id"])
        repos = [r for r in self.repos if r["account"] == entry["id"]]
        return {
            "id": entry["id"],
            "provider": entry["provider"],
            "host": entry["host"],
            "org": entry.get("org") or None,
            "label": entry["label"],
            "auth": entry["auth"],
            "login": entry.get("login") or None,
            "has_token": self.has_token(entry["id"]) or entry["auth"] == "server",
            "signing_in": flow is not None,
            "write": bool(entry.get("write")),
            "paused": bool(entry.get("paused")),
            "everything": bool(entry.get("everything")),
            "port": int(entry.get("port") or dev_providers.HTTPS_PORT),
            "local_network": bool(entry.get("local_network")),
            "scopes": list(entry.get("scopes") or []),
            "followed": sum(1 for r in repos if r["follow"] and not r["paused"]),
            "error": entry.get("error") or None,
            "added": entry.get("added") or None,
        }

    def repo_json(self, entry: dict[str, Any]) -> dict[str, Any]:
        account = self.account(entry["account"]) or {}
        return {
            "id": entry["id"],
            "account": entry["account"],
            "provider": account.get("provider", ""),
            "path": entry["path"],
            "name": entry["path"].rpartition("/")[2],
            "url": entry["url"],
            "follow": {kind: kind in entry["follow"] for kind in FOLLOW},
            "paused": bool(entry["paused"]) or bool(account.get("paused")),
            "added": entry.get("added") or None,
        }

    # --- Migration of an older setup ---------------------------------------------------------

    def migrate(self, github_token: bool, github_actions: bool, ado_orgs: Iterable[str]) -> bool:
        """Once, on a server that never had the list: the GitHub token of ``.env`` and the
        Azure DevOps organizations pr-watch names become accounts that follow everything, as
        the dev activity did. True when it ran."""
        if self.migrated:
            return False
        with self._lock:
            if github_token and self.account_for("github") is None:
                self.add_account("github", auth="server", everything=True, write=github_actions)
            for org in sorted(set(ado_orgs)):
                try:
                    org = dev_providers.valid_org(org)
                except ValueError:
                    continue
                if self.account(account_id("ado", "dev.azure.com", org)) is None:
                    self.add_account("ado", org=org, auth="computers", everything=True)
            self.migrated = hub_prs.minute_stamp(self._clock())
            self.save()
        return True

    def seed(self, urls: Iterable[tuple[str, dict[str, Any] | None]]) -> int:
        """Once the notes repository was read: the repositories of pr-watch's records, runs
        and issues listed on the accounts that follow everything, followed for everything, so
        the user sees them ticked. The number added."""
        if self.seeded:
            return 0
        added = 0
        with self._lock:
            for url, row in urls:
                for account in self.accounts:
                    if not account.get("everything"):
                        continue
                    path = self.provider_of(account).path_of(url, row)
                    if path is None or self.repo(repo_id(account["id"], path)) is not None:
                        continue
                    if len(self.repos) >= REPOS_KEPT:
                        break
                    self.repos.append(
                        {
                            "id": repo_id(account["id"], path),
                            "account": account["id"],
                            "path": path,
                            "url": repo_url(account, path),
                            "follow": list(FOLLOW),
                            "paused": False,
                            "added": hub_prs.minute_stamp(self._clock()),
                        }
                    )
                    added += 1
            self.seeded = hub_prs.minute_stamp(self._clock())
            self.save()
        return added


def repo_url(account: dict[str, Any], path: str) -> str:
    if account["provider"] == "ado":
        org, project, name = (path.split("/") + ["", "", ""])[:3]
        return f"https://dev.azure.com/{org}/{project}/_git/{name}"
    return f"https://{account['host']}/{path}"


def _read(file: Path) -> dict[str, Any]:
    try:
        found = json.loads(file.read_text())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        log.warning("the hub's %s is unreadable (%s): starting empty", file.name, exc)
        return {}
    return found if isinstance(found, dict) else {}


def _is_token(entry: dict[str, Any]) -> bool:
    return isinstance(entry.get("token"), str)


def _is_account(entry: Any) -> bool:
    return (
        isinstance(entry, dict)
        and all(isinstance(entry.get(k), str) for k in ("id", "provider", "host", "label", "auth"))
        and entry["provider"] in dev_providers.PROVIDERS
        and entry["auth"] in AUTH
    )


def _is_repo(entry: Any) -> bool:
    return (
        isinstance(entry, dict)
        and all(isinstance(entry.get(k), str) for k in ("id", "account", "path", "url"))
        and isinstance(entry.get("follow"), list)
        and all(kind in FOLLOW for kind in entry["follow"])
        and isinstance(entry.get("paused"), bool)
    )


def ado_orgs(urls: Iterable[str], config: dict[str, Any]) -> set[str]:
    """The Azure DevOps organizations pr-watch's records and config name."""
    found = set()
    for url in urls:
        path = dev_providers.ado_path(url, {"repo": "x"})
        if path:
            found.add(path.split("/")[0])
    for key in ("azureOrgs",):
        value = config.get(key)
        if isinstance(value, list):
            found |= {v for v in value if isinstance(v, str)}
    return found
