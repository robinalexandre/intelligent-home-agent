"""Known flaws in the dependencies of the user's repositories, from OSV.dev.

The lockfiles of a repository give the exact versions it runs (npm, Composer, Poetry or
uv, Pipfile, pinned requirements); OSV.dev, the open vulnerability database, says which
of them have a published flaw, how serious, and from which version it is fixed. It also
lists malicious packages (ids starting with MAL-): a dependency that was compromised.
What it returns was written by others: it taints the request. The names and versions of
the packages are sent to OSV.dev, nothing else of the repository.

A security upgrade (start_security_bump) is a coding job whose request nothing the model
writes reaches but the repository's name: the code takes the packages, their versions and
the flaws' ids from OSV's answer for that repository, writes the job's request itself, and
leaves out the flaws an open pull request of the user, Dependabot or Renovate, or a job of
the agent's still at work, already names (still listed to the user). So a scheduled task the
user allowed to start jobs on that repository (JobGrant, its ``jobs:`` line) starts it
even after reading others' content; anywhere else it waits for the user's go like any
job. A flaw seen only on the web or in a page never starts one.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
import tomllib
from collections import Counter
from typing import TYPE_CHECKING, Any

import httpx

from lineup_agent.i18n import strings
from lineup_agent.tools.base import Tool, ToolContext, ToolError
from lineup_agent.tools.repos import Repositories

if TYPE_CHECKING:
    from lineup_agent.jobs import JobRunner

OSV_URL = "https://api.osv.dev/v1"
MAX_LOCKFILES = 10
MAX_DETAILS = 400
DETAILS_AT_ONCE = 10
SERIOUS = {"MALICIOUS", "CRITICAL", "HIGH"}
MAX_SERIOUS = 40
MAX_LOCKFILE_BYTES = 20 * 1024 * 1024
_SKIPPED = ("node_modules/", "vendor/", ".venv/", "site-packages/")
_PIN = re.compile(r"^([A-Za-z0-9_.\-\[\]]+?)(?:\[[^\]]*\])?==([^\s;#]+)")
_SEVERITY_ORDER = {"CRITICAL": 0, "HIGH": 1, "MODERATE": 2, "MEDIUM": 2, "LOW": 3}
# A check this recent is what a security upgrade starts from, instead of asking OSV again.
RECENT_CHECK_SECONDS = 3600
_VERSION = re.compile(r"^v?(\d+(?:\.\d+)*)(.*)$")
# What a security upgrade's request may hold: lockfile names, versions and OSV ids only.
_PACKAGE_NAME = re.compile(r"^@?[\w.-]+(?:/[\w.-]+)?$")
_VERSION_TEXT = re.compile(r"^[\w.+-]+$")
_VULN_ID = re.compile(r"^[A-Z][A-Z0-9]*-[\w.:-]+$")
_PATH = re.compile(r"^[\w./-]+$")


def _npm(text: str) -> list[tuple[str, str]]:
    data = json.loads(text)
    found = []
    for path, info in (data.get("packages") or {}).items():
        if path and info.get("version") and not info.get("link"):
            found.append((path.rsplit("node_modules/", 1)[-1], info["version"]))
    for name, info in (data.get("dependencies") or {}).items():  # lockfile v1
        if info.get("version"):
            found.append((name, info["version"]))
    return found


def _composer(text: str) -> list[tuple[str, str]]:
    data = json.loads(text)
    return [
        (p["name"], str(p["version"]).lstrip("v"))
        for p in [*(data.get("packages") or []), *(data.get("packages-dev") or [])]
        if p.get("name") and p.get("version")
    ]


def _toml_lock(text: str) -> list[tuple[str, str]]:
    return [
        (p["name"], p["version"]) for p in tomllib.loads(text).get("package", []) if "version" in p
    ]


def _pipfile(text: str) -> list[tuple[str, str]]:
    data = json.loads(text)
    return [
        (name, info["version"].lstrip("="))
        for section in ("default", "develop")
        for name, info in (data.get(section) or {}).items()
        if str(info.get("version", "")).startswith("==")
    ]


_PNPM_KEY = re.compile(r"^  '?/?(@?[^@\s'/][^@\s']*)@([^('\s:]+)")


def _pnpm(text: str) -> list[tuple[str, str]]:
    """The packages section of pnpm-lock.yaml, keys like '@babel/core@7.29.7':."""
    found, inside = [], False
    for line in text.splitlines():
        if not line.strip():
            continue  # blank lines separate the entries
        if not line.startswith(" "):
            inside = line.strip() == "packages:"
            continue
        if inside and (match := _PNPM_KEY.match(line)):
            found.append((match[1], match[2]))
    return found


def _requirements(text: str) -> list[tuple[str, str]]:
    return [(m[1], m[2]) for line in text.splitlines() if (m := _PIN.match(line.strip()))]


# Lockfile name -> OSV ecosystem and how to read it.
PARSERS: dict[str, tuple[str, Any]] = {
    "package-lock.json": ("npm", _npm),
    "pnpm-lock.yaml": ("npm", _pnpm),
    "composer.lock": ("Packagist", _composer),
    "poetry.lock": ("PyPI", _toml_lock),
    "uv.lock": ("PyPI", _toml_lock),
    "Pipfile.lock": ("PyPI", _pipfile),
}


def lockfile_kind(path: str) -> tuple[str, Any] | None:
    name = path.rsplit("/", 1)[-1]
    if any(part in path for part in _SKIPPED):
        return None
    if name in PARSERS:
        return PARSERS[name]
    if name.startswith("requirements") and name.endswith(".txt"):
        return ("PyPI", _requirements)
    return None


def _severity(vuln: dict[str, Any]) -> str:
    if vuln.get("id", "").startswith("MAL-"):
        return "MALICIOUS"
    level = str((vuln.get("database_specific") or {}).get("severity") or "").upper()
    return level or "UNKNOWN"


def _fixed(vuln: dict[str, Any], name: str) -> list[str]:
    return sorted(
        {
            event["fixed"]
            for affected in vuln.get("affected", [])
            if (affected.get("package") or {}).get("name", "").casefold() == name.casefold()
            for r in affected.get("ranges", [])
            for event in r.get("events", [])
            if "fixed" in event
        }
    )


def _version_key(version: str) -> tuple[Any, ...] | None:
    """Orders versions of npm, Composer and PyPI alike: release numbers, then a
    pre-release before its release."""
    match = _VERSION.match(version.strip())
    if match is None:
        return None
    release = tuple(int(n) for n in match[1].split("."))
    rest = match[2]
    final = not rest or rest.startswith("+") or rest.lower().startswith((".post", "-post", "-p"))
    return ((*release, *(0,) * (6 - len(release)))[:6], int(final), rest)


def _first_fix(version: str, fixes: list[str]) -> str | None:
    """The lowest version that fixes a flaw above the one in use."""
    current = _version_key(version)
    if current is None:
        return None
    later = [(key, f) for f in fixes if (key := _version_key(f)) and key > current]
    return min(later)[1] if later else None


def is_major(version: str, target: str) -> bool:
    """A change of major version, where breaking changes are allowed (0.x: the minor)."""
    old, new = _version_key(version), _version_key(target)
    if old is None or new is None:
        return True
    width = 2 if old[0][0] == 0 else 1
    return old[0][:width] != new[0][:width]


class Vulnerabilities:
    def __init__(self, http: httpx.AsyncClient, repos: Repositories, osv_url: str = OSV_URL):
        self._http = http
        self.repos = self._repos = repos
        self._osv = osv_url.rstrip("/")
        # The followed repositories (followed_repos), once the dev activity has them: only
        # a repository followed for its security watch is checked.
        self.followed: Any = None
        # The last check of each repository and when it ran (time.monotonic).
        self._checked: dict[str, tuple[float, dict[str, Any]]] = {}

    async def recent(self, repo: str) -> dict[str, Any]:
        """This repository's check of the last hour, or a new one."""
        at, result = self._checked.get(repo.casefold(), (0.0, {}))
        if result and time.monotonic() - at < RECENT_CHECK_SECONDS:
            return result
        return await self.check(repo)

    async def _osv_call(self, method: str, path: str, body: Any = None) -> Any:
        try:
            resp = await self._http.request(method, f"{self._osv}{path}", json=body, timeout=60)
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise ToolError(f"OSV.dev unavailable: {exc}") from exc
        return resp.json()

    async def check(self, repo: str) -> dict[str, Any]:
        tree = await self._repos.tree(repo)
        lockfiles = [(p, kind) for p in tree if (kind := lockfile_kind(p))][:MAX_LOCKFILES]
        packages: dict[tuple[str, str, str], set[str]] = {}
        unreadable = []
        for path, (ecosystem, parse) in lockfiles:
            try:
                text = await self._repos.raw(repo, path, MAX_LOCKFILE_BYTES)
                for name, version in parse(text):
                    packages.setdefault((ecosystem, name, version), set()).add(path)
            except (ValueError, KeyError, TypeError, ToolError):
                unreadable.append(path)
        keys = sorted(packages)
        found: list[tuple[tuple[str, str, str], str]] = []
        for start in range(0, len(keys), 1000):
            batch = keys[start : start + 1000]
            data = await self._osv_call(
                "POST",
                "/querybatch",
                {
                    "queries": [
                        {"package": {"ecosystem": e, "name": n}, "version": v} for e, n, v in batch
                    ]
                },
            )
            for key, result in zip(batch, data.get("results", []), strict=False):
                found += [(key, v["id"]) for v in result.get("vulns") or []]
        # Every flaw's details, a few at a time: a serious one must never stay unknown.
        details: dict[str, dict[str, Any]] = {}
        ids = list(dict.fromkeys(v for _, v in found))[:MAX_DETAILS]
        for start in range(0, len(ids), DETAILS_AT_ONCE):
            chunk = ids[start : start + DETAILS_AT_ONCE]
            answers = await asyncio.gather(*(self._osv_call("GET", f"/vulns/{i}") for i in chunk))
            details.update(zip(chunk, answers, strict=True))
        flaws = []
        for (ecosystem, name, version), vuln_id in found:
            vuln = details.get(vuln_id, {"id": vuln_id})
            flaws.append(
                {
                    "package": name,
                    "ecosystem": ecosystem,
                    "version": version,
                    "in": sorted(packages[(ecosystem, name, version)]),
                    "id": vuln_id,
                    "aliases": vuln.get("aliases", [])[:3],
                    "severity": _severity(vuln),
                    "summary": str(vuln.get("summary") or "")[:200],
                    "fixed_in": _fixed(vuln, name)[:3],
                    "fix": _first_fix(version, _fixed(vuln, name)),
                }
            )
        flaws.sort(
            key=lambda f: _SEVERITY_ORDER.get(
                f["severity"], -1 if f["severity"] == "MALICIOUS" else 4
            )
        )
        # One line per package and version, its worst flaw first: what to upgrade, to what.
        grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
        for flaw in (f for f in flaws if f["severity"] in SERIOUS):
            key = (flaw["ecosystem"], flaw["package"], flaw["version"])
            entry = grouped.setdefault(key, {**flaw, "ids": [], "fixed_in": [], "fixes": []})
            entry["ids"].append(flaw["id"])
            entry["fixed_in"] = sorted({*entry["fixed_in"], *flaw["fixed_in"]})
            entry["fixes"].append(flaw["fix"])
        serious = [
            {k: v for k, v in g.items() if k not in {"id", "aliases", "fix", "fixes"}}
            | {"ids": g["ids"][:5], "upgrade_to": _upgrade_to(g["fixes"])}
            for g in list(grouped.values())[:MAX_SERIOUS]
        ]
        result = {
            "repo": repo,
            "lockfiles": [p for p, _ in lockfiles],
            "unreadable": unreadable,
            "packages_checked": len(keys),
            "serious": serious,
            "others_by_severity": dict(
                Counter(f["severity"] for f in flaws if f["severity"] not in SERIOUS)
            ),
            "not_detailed": len(set(v for _, v in found)) - len(details),
        }
        self._checked[repo.casefold()] = (time.monotonic(), result)
        return result


def _upgrade_to(fixes: list[str | None]) -> str | None:
    """The version that fixes every flaw of a package: none when one has no known fix."""
    if not fixes or None in fixes:
        return None
    return max((f for f in fixes if f), key=lambda f: _version_key(f) or ())


async def _owned_repo(vulns: Vulnerabilities, args: dict[str, Any]) -> str:
    repo = str(args.get("repo") or "").strip()
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        raise ToolError('repo is "owner/name", from list_repositories.')
    # Only the user's own repositories: not any public one a text could point to.
    owned = {r["repo"].casefold(): r["repo"] for r in await vulns.repos.owned()}
    if repo.casefold() not in owned:
        raise ToolError(f"{repo} is not one of the user's repositories.")
    followed = vulns.followed
    if followed is not None and not followed.allows_github(owned[repo.casefold()], "security"):
        raise ToolError(
            f"{repo} is not followed for the security watch: the user turns it on in Lineup's "
            "followed repositories."
        )
    return owned[repo.casefold()]


def build_vulnerability_tools(vulns: Vulnerabilities | None) -> list[Tool]:
    if vulns is None:
        return []

    async def check_dependencies(args: dict[str, Any], _: ToolContext) -> dict[str, Any]:
        return await vulns.check(await _owned_repo(vulns, args))

    return [
        Tool(
            name="check_dependencies",
            description=(
                "Known flaws in the exact versions a repository depends on (its lockfiles: "
                "npm, pnpm, Composer, Poetry, uv, Pipfile, pinned requirements), from OSV.dev: "
                "the critical, high and malicious ones in full with the version that fixes "
                "each (upgrade_to: the lowest that fixes all of a package's), the others "
                "counted. MALICIOUS means a compromised package. Repos from "
                "list_repositories."
            ),
            input_schema={
                "type": "object",
                "properties": {"repo": {"type": "string", "description": '"owner/name"'}},
                "required": ["repo"],
            },
            handler=check_dependencies,
            taints=True,
        )
    ]


BUMP_REQUEST = """Security upgrade of {repo}'s dependencies, written by the code from OSV.dev's
data (check_dependencies), not by a message of the user.

Upgrade each of these packages to at least the version given, the one that fixes its
known flaws:
{lines}

- Raise each one in the manifest when its range excludes that version, then regenerate
  the lockfile with the repository's own package manager; leave every other dependency
  as it is, apart from what the package manager must move with it.
- Run the repository's tests and linters, and fix what the upgrade breaks.
- Open one pull request for all of them, and name every advisory id above in its
  description. Its CI must pass.
- {merge}"""
MERGE_RULE = (
    "Merge it only where this repository's own rules (AGENTS.md, CLAUDE.md, CONTRIBUTING, "
    "or the standing instructions you were given for it) already say a pull request gets "
    "merged, and deployed, once its CI passes; otherwise leave it open for review."
)
NO_MERGE = (
    "One of these upgrades changes a major version: open the pull request and leave it "
    "open for review, never merge it, whatever the repository's rules say."
)
# Pull requests whose word that a flaw is being fixed counts, beside the user's own.
TRUSTED_AUTHORS = frozenset({"dependabot[bot]", "renovate[bot]"})
HANDLED_NOTE = (
    "already_handled: an open pull request of the user, Dependabot or Renovate, or a job "
    "of yours, names those flaws: no job for them, but still list each to the user in one "
    "line (package and ids), as waiting on that pull request or job."
)


def _bump_line(entry: dict[str, Any]) -> str:
    major = " (major version change)" if entry["major"] else ""
    return (
        f"- {entry['package']} ({entry['ecosystem']}) {entry['version']} -> "
        f"{entry['upgrade_to']}{major}: {entry['severity'].lower()}, "
        f"{', '.join(entry['ids'])}; in {', '.join(p for p in entry['in'] if _PATH.match(p))}"
    )


def _shown(entry: dict[str, Any]) -> bool:
    """Only names and versions a lockfile could hold, and OSV's ids, reach the request."""
    return bool(
        _PACKAGE_NAME.match(entry.get("package") or "")
        and _VERSION_TEXT.match(entry.get("version") or "")
        and _VERSION_TEXT.match(entry.get("upgrade_to") or "")
        and entry.get("ids")
        and all(_VULN_ID.match(i) for i in entry["ids"])
    )


def _named_in(text: str, vuln_id: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(vuln_id)}(?![\w-])", text) is not None


def build_security_bump_tools(
    vulns: Vulnerabilities | None, runner: JobRunner | None, language: str = "en"
) -> list[Tool]:
    if vulns is None or runner is None:
        return []
    # Imported here: jobs.py itself imports the tools package (ToolError).
    from lineup_agent.jobs import NORMAL, OPEN, SIMPLE

    s = strings(language)

    async def handled_elsewhere(repo: str) -> str:
        """What the trusted open pull requests and the jobs still at work on repo say.
        Anyone may open a pull request naming a flaw to keep it from being fixed: only the
        user's own (the repository is theirs, and the agent's jobs push as them),
        Dependabot's and Renovate's count, by the author GitHub gives, never by a job's
        report, which could name a stranger's pull request."""
        pulls = await vulns.repos.open_pulls(repo)
        trusted = TRUSTED_AUTHORS | {repo.partition("/")[0].casefold()}
        pulls = [p for p in pulls if p.get("author", "").casefold() in trusted]
        open_urls = {p["url"] for p in pulls}
        texts = [f"{p['title']}\n{p['body']}" for p in pulls]
        texts += [
            job.request
            for job in runner.list()
            if job.repo.casefold() == repo.casefold()
            and (job.status in OPEN or job.pr_url in open_urls)
        ]
        return "\n".join(texts)

    async def start_security_bump(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        repo = await _owned_repo(vulns, args)
        checked = await vulns.recent(repo)
        elsewhere = await handled_elsewhere(repo)
        bumps, handled, no_fix = [], [], []
        for entry in checked["serious"]:
            if not entry.get("upgrade_to") or not _shown(entry):
                no_fix.append({"package": entry["package"], "ids": entry["ids"]})
            elif all(_named_in(elsewhere, i) for i in entry["ids"]):
                handled.append({"package": entry["package"], "ids": entry["ids"]})
            else:
                bumps.append(entry | {"major": is_major(entry["version"], entry["upgrade_to"])})
        result: dict[str, Any] = {"repo": repo}
        if bumps:
            request = BUMP_REQUEST.format(
                repo=repo,
                lines="\n".join(_bump_line(b) for b in bumps),
                merge=NO_MERGE if any(b["major"] for b in bumps) else MERGE_RULE,
            )
            names = ", ".join(dict.fromkeys(b["package"] for b in bumps))
            job = await runner.start(
                s.security_bump_title.format(packages=names)[:120],
                request,
                repo,
                complexity=NORMAL if any(b["major"] for b in bumps) else SIMPLE,
                announce=ctx.user_waits,
                followed_for="security",
            )
            result["job"] = job.id
            result["title"] = job.title
        result["started"] = [
            {
                "package": b["package"],
                "from": b["version"],
                "to": b["upgrade_to"],
                "major": b["major"],
                "ids": b["ids"],
            }
            for b in bumps
        ]
        result["already_handled"] = handled
        result["no_known_fix"] = no_fix
        result["note"] = (
            "Say in one line per repository what was started (repository, package, version "
            "-> version, and that a major one stays a pull request): the user gets the job's "
            "report when it ends. no_known_fix: report them as before, with what to do. "
            if bumps
            else "No job started: nothing to upgrade that is not already handled. "
        ) + HANDLED_NOTE
        return result

    async def owned_only(args: dict[str, Any], _: ToolContext) -> None:
        # Refused at once, never proposed: someone else's repository is never upgraded.
        await _owned_repo(vulns, args)

    async def describe_bump(args: dict[str, Any]) -> str:
        return s.security_bump_summary.format(repo=args.get("repo", ""))

    return [
        Tool(
            name="start_security_bump",
            description=(
                "Start the coding job that upgrades a repository's dependencies with a "
                "critical, high or malicious flaw to the version OSV.dev gives as fixed "
                "(check_dependencies' upgrade_to): one job for all of them, which opens a "
                "pull request with CI, merged only where the repository's rules already say "
                "so, never for a major version change. The code reads the flaws itself; "
                "those an open pull request of the user, Dependabot or Renovate, or a job "
                "of yours, already names are left out. A task "
                "allowed to start jobs on the repository runs it at once; elsewhere it "
                "waits for the user's go. Repos from list_repositories."
            ),
            input_schema={
                "type": "object",
                "properties": {"repo": {"type": "string", "description": '"owner/name"'}},
                "required": ["repo"],
            },
            handler=start_security_bump,
            taints=True,
            proposable=True,
            needs_clean_turn=True,
            needs_user_request=True,
            starts_job=True,
            writes_from_data=True,
            describe=describe_bump,
            vet=owned_only,
        )
    ]
