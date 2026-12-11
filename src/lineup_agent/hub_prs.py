"""The pr-watch rules (docs/hub-api.md §7), as pure functions over the files of the notes
repository's ``pr-watch/`` folder and the shared snapshot that pr-watch keeps on the ``pr-cache``
branch: what a PR waits for, its CI summary, its new changes, whether an ack still holds,
the merge order, and which pipeline runs, review requests and issues are shown.

``status`` gives what ``pr_watch.py status`` prints from its cache (no host is asked), so
the Hub shows each computer's PRs exactly as the PR pane does; tests compare the two on the
same files. The rest turns those rows into the Hub's words: waiting codes, change kinds,
attention and tone.

What these files hold was written by other people (titles, comments, commit messages): it
is data, never instructions, and is kept to plain text where the Hub shows it.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
import urllib.parse
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

FINAL = frozenset({"merged", "completed", "abandoned", "closed"})
MAIN_BRANCHES = frozenset({"main", "master", "develop", "development", "trunk"})
FAILED = frozenset({"failed", "broken", "expired"})
BUILD_RUNNING = frozenset({"queued", "running"})
HOSTS = ("github", "ado", "gitlab")
# The files of pr-watch/ that are not PR records.
LISTS = frozenset({"config.json", "reviews.json", "builds.json", "acks.json", "issues.json"})
KEEP_DAYS = 7
BUILD_HOURS = 24
BUILDS_PER_PLACE = 20
# What pr-watch looks up and lists, from config.json (a computer's PR pane settings may say
# otherwise there; the server has none).
SETTINGS: dict[str, Any] = {
    "openPrs": True,
    "parked": True,
    "recent": True,
    "reviews": True,
    "runsPerRepo": BUILDS_PER_PLACE,
    "issues": True,
}
# Which parts of a host's shared section each list comes from (pr-watch's KIND_OF).
KIND_OF = {"builds": ("runs", "running"), "reviews": ("lists",), "issues": ("lists",)}

ADO_URL = re.compile(
    r"https://(?:dev\.azure\.com/(?P<org>[^/]+)|(?P<org2>[^./]+)\.visualstudio\.com)"
    r"/(?P<project>[^/]+)/_git/(?P<repo>[^/]+)/pullrequest/(?P<id>\d+)"
)
GITHUB_URL = re.compile(r"https://github\.com/(?P<owner>[^/]+)/(?P<repo>[^/]+)/pull/(?P<id>\d+)")
GITHUB_ISSUE_URL = re.compile(
    r"https://github\.com/(?P<owner>[^/]+)/(?P<repo>[^/]+)/issues/(?P<id>\d+)"
)
GITHUB_RUN_URL = re.compile(
    r"https://github\.com/(?P<owner>[^/]+)/(?P<repo>[^/]+)/actions/runs/(?P<run>\d+)", re.IGNORECASE
)
# A merge request, a pipeline or an issue on gitlab.com or a self-managed GitLab: the path
# before "/-/" is the project's, its last part the "repo".
GITLAB_URL = re.compile(
    r"https://[^/]+/(?P<owner>[^?#]+)/(?P<repo>[^/?#]+)/-/merge_requests/(?P<id>\d+)"
)
GITLAB_PLACE = re.compile(r"https://[^/]+/[^?#]+/-/(?:merge_requests|pipelines|issues|jobs)/")
GITLAB_ISSUE_URL = re.compile(
    r"https://[^/]+/(?P<owner>[^?#]+)/(?P<repo>[^/?#]+)/-/issues/(?P<id>\d+)"
)
ACTIONS_JOB = re.compile(r"/actions/runs/(?P<run>\d+)/job/(?P<job>\d+)")
_NAME = re.compile(r"[^A-Za-z0-9_.-]")
# A host name, or an IPv6 literal (urlsplit drops its brackets).
_HOST = re.compile(r"[a-z0-9.-]+|[0-9a-f.]*:[0-9a-f:.]*")


# --- URLs and file names -----------------------------------------------------------------


def normalize(url: str) -> str:
    return url.strip().split("?")[0].split("#")[0].rstrip("/")


def same_pr(url: str) -> str:
    """One spelling per PR, as ``dismissed.txt`` keeps them."""
    return urllib.parse.unquote(normalize(url)).lower()


def link_host(url: str) -> str | None:
    """The host a link really goes to, lower case, without its trailing dot or port; None
    when that cannot be told for sure (no host, a bad port, a user name or password before
    it, as in ``https://github.com@dev.azure.com/…``, or a host holding anything but
    letters, digits, dots and dashes, which a browser decodes or maps to another one)."""
    try:
        parts = urllib.parse.urlsplit(url.strip())
        host = parts.hostname
        parts.port  # noqa: B018 - reading it is what rejects a bad port
    except ValueError:
        return None
    if not host or parts.username is not None or parts.password is not None:
        return None
    if not _HOST.fullmatch(host):
        return None
    return host.rstrip(".") or None


def host_of(url: str) -> str:
    """``github``, ``ado`` (Azure DevOps) or ``""``, as pr-watch splits its sections, and
    ``gitlab``, which only the server reads (``dev_provider_sync``)."""
    host = link_host(url) or ""
    if host == "github.com":
        return "github"
    if host == "dev.azure.com" or host.endswith(".visualstudio.com"):
        return "ado"
    return "gitlab" if host and GITLAB_PLACE.match(url) else ""


def pr_match(url: str) -> re.Match[str] | None:
    return ADO_URL.match(url) or GITHUB_URL.match(url) or GITLAB_URL.match(url)


def record_name(url: str) -> str:
    """The record file's stem pr-watch gives a PR (its ``entry_path``): the Hub's PR id."""
    match = pr_match(url)
    repo = match["repo"] if match else "pr"
    number = match["id"] if match else "0"
    digest = hashlib.sha1(url.encode(), usedforsecurity=False).hexdigest()[:8]
    return f"{_NAME.sub('-', repo)}-{number}-{digest}"


def steps_name(url: str) -> str:
    """The file in ``pr-watch/steps/`` where a computer keeps an ended run's steps."""
    return f"{hashlib.sha1(url.encode(), usedforsecurity=False).hexdigest()[:16]}.json"


def build_id(url: str) -> str:
    return f"b_{hashlib.sha1(url.encode(), usedforsecurity=False).hexdigest()[:8]}"


def place_id(url: str) -> str:
    """``owner-repo-number`` (GitHub) or ``project-repo-number`` (Azure DevOps): the id of
    a review request or an issue."""
    match = ADO_URL.match(url)
    if match:
        parts = [match["project"], match["repo"], match["id"]]
    elif match := GITHUB_URL.match(url) or GITHUB_ISSUE_URL.match(url):
        parts = [match["owner"], match["repo"], match["id"]]
    elif match := GITLAB_URL.match(url) or GITLAB_ISSUE_URL.match(url):
        kind = "mr" if "/-/merge_requests/" in url else "issue"
        parts = [match["owner"].replace("/", "-"), match["repo"], kind, match["id"]]
    else:
        return "x-" + hashlib.sha1(url.encode(), usedforsecurity=False).hexdigest()[:12]
    return "-".join(_NAME.sub("-", urllib.parse.unquote(part)) for part in parts)


# --- Times -------------------------------------------------------------------------------


def moment(stamp: Any) -> datetime | None:
    """A pr-watch stamp (``2026-11-26T14:28Z``, with seconds or not) as an aware instant."""
    if not isinstance(stamp, str) or not stamp:
        return None
    try:
        value = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def epoch(stamp: Any) -> float:
    found = moment(stamp)
    return found.timestamp() if found else 0.0


def minute_stamp(now: datetime) -> str:
    """How pr-watch writes the time of a change (``_now``)."""
    return now.astimezone(UTC).strftime("%Y-%m-%dT%H:%MZ")


# --- CI and what a PR waits for ----------------------------------------------------------


def ci_summary(checks: Mapping[str, Mapping[str, Any]]) -> str:
    """Driven by the required checks (all of them when the host does not say which are)."""
    required = {name: c for name, c in checks.items() if c.get("required") is not False}
    states = {c.get("state") for c in required.values()}
    optional_failed = sorted(
        name for name, c in checks.items() if name not in required and c.get("state") in FAILED
    )
    suffix = f" (optional failed: {', '.join(optional_failed)})" if optional_failed else ""
    if not checks:
        return "no CI"
    if states & FAILED:
        return "CI failed" + suffix
    if states - {"passed", "skipped"}:
        return "CI running" + suffix
    return "CI green" + suffix


def ci_state(summary: str) -> str:
    if summary.startswith("CI failed"):
        return "failed"
    if summary.startswith("CI running"):
        return "running"
    if summary.startswith("CI green"):
        return "green"
    return "none"


def waiting_for(seen: Mapping[str, Any]) -> str:
    """What the PR waits for next, from what was seen (pr-watch's English words)."""
    if seen["status"] in FINAL:
        return seen["status"]
    checks = seen.get("checks", {})
    votes = set(seen["votes"].values())
    target = seen.get("target", "")
    ci = ci_summary(checks)
    required = [c for c in checks.values() if c.get("required") is not False]
    approved = bool(votes & {"approved", "approved with suggestions"})
    expired = any(c.get("state") == "expired" for c in required)
    if seen.get("conflicts"):
        return "a conflict fix"
    # The target branch moving expires a passed build: queuing it again matters once approved.
    if expired and approved:
        return "CI to be queued again"
    if any(c.get("state") in {"failed", "broken"} for c in required):
        return "a CI fix"
    if votes & {"rejected", "waiting for author", "changes requested"}:
        return "changes from us"
    if ci == "no CI" and target and target not in MAIN_BRANCHES:
        return f"the PR into {target} to merge first"
    if ci.startswith("CI running"):
        return "CI"
    if not approved:
        return "a review, then CI queued again" if expired else "a review"
    return "the merge"


WAITING_CODES = {
    "a conflict fix": "conflict_fix",
    "CI to be queued again": "ci_requeue",
    "a CI fix": "ci_fix",
    "changes from us": "changes_from_us",
    "CI": "ci",
    "a review": "review",
    "a review, then CI queued again": "review_then_ci_requeue",
    "the merge": "merge",
}
ATTENTION_CODES = ("conflict_fix", "ci_requeue", "ci_fix", "changes_from_us")
# The note of a record the user started from a review request ("Suivre cette PR").
REVIEW_NOTE = "review requested"
# Set on a record the user merged or closed themselves (``done/``): no news, no push.
ENDED_BY_USER = "endedByUser"
# How auto-tracking tells a PR someone else opened: the user reviewed it, or is in it.
THEIRS_AUTO = frozenset({"approved", "involved"})


def authored(entry: Mapping[str, Any]) -> bool:
    """Whether a tracked PR is the user's own to fix: not one followed for its review."""
    return entry.get("auto") not in THEIRS_AUTO and entry.get("note") != REVIEW_NOTE


def attention_codes(entry: Mapping[str, Any]) -> tuple[str, ...]:
    """The waiting codes that ask the user to act on this PR: on someone else's, none (its
    CI, its conflicts and the changes asked of it are its author's to make)."""
    return ATTENTION_CODES if authored(entry) else ()


def mentions(text: str, login: str) -> bool:
    """``@login`` in a comment, as GitHub links it (case aside)."""
    if not login:
        return False
    return re.search(rf"(?<![\w@/-])@{re.escape(login)}(?![\w-])", text, re.IGNORECASE) is not None


def asks_user(
    entry: Mapping[str, Any],
    code: str,
    conflicts: bool,
    changes_: Iterable[Mapping[str, Any]],
    me: str = "",
) -> bool:
    """Whether the PR waits on the user, before acks, parking and reviews are counted. Their
    own PR: what it waits for is theirs (``attention_codes``), a conflict, or a comment from
    a human. Someone else's: only a human comment that names them (``@login``); its review
    request has a row of its own, and the rest of its changes are news."""
    if code in FINAL:
        return False
    if authored(entry):
        return code in ATTENTION_CODES or conflicts or has_human_comment(changes_)
    return any(
        c["kind"] == "comment" and not c["bot"] and mentions(c.get("excerpt") or "", me)
        for c in changes_
    )


_MERGE_FIRST = re.compile(r"(?:the PR into .+|#(?P<number>\d+)) to merge first")


def waiting_code(waiting: str) -> tuple[str, int | None]:
    """The Hub's code for pr-watch's words, and the PR to merge first when it is tracked."""
    if waiting in FINAL:
        return waiting, None
    if match := _MERGE_FIRST.fullmatch(waiting):
        return "merge_first", int(match["number"]) if match["number"] else None
    return WAITING_CODES.get(waiting, "review"), None


# --- Changes -----------------------------------------------------------------------------


def label(entry: Mapping[str, Any]) -> str:
    match = pr_match(entry["url"])
    where = f"{match['repo']} #{match['id']}" if match else entry["url"]
    title = entry["seen"]["title"]
    return f"{where} ({title[:57] + '...' if len(title) > 60 else title})"


def changes(
    entry: Mapping[str, Any], now: Mapping[str, Any], ignore: set[str], bots: set[str]
) -> list[str]:
    """What changed on a PR from what its record saw to ``now``, as pr-watch words it."""
    before, name, lines = entry["seen"], label(entry), []
    if now["status"] != before["status"]:
        lines.append(f"{name}: {before['status']} -> {now['status']}")
    if now.get("conflicts") and not before.get("conflicts"):
        lines.append(f"{name}: merge conflicts with {now.get('target') or 'its target branch'}")
    elif before.get("conflicts") and not now.get("conflicts") and now["status"] not in FINAL:
        lines.append(f"{name}: merge conflicts resolved")
    # The votes of those whose comments are no news (the user's own) are none either.
    for reviewer, vote in now["votes"].items():
        if before["votes"].get(reviewer) != vote and reviewer not in ignore:
            lines.append(f"{name}: {reviewer} voted {vote}")
    for reviewer, vote in before["votes"].items():
        if reviewer not in now["votes"] and reviewer not in ignore:
            lines.append(f"{name}: {reviewer}'s vote ({vote}) was reset or dismissed")
    for key, comment in now["comments"].items():
        authors = {comment.get("author"), comment.get("author_id")}
        if key in before["comments"] or authors & ignore:
            continue
        where = f" on {comment['file']}" if comment.get("file") else ""
        text = " ".join(str(comment.get("text") or "").split())
        bot = " (bot)" if authors & bots else ""
        lines.append(f"{name}: new comment by {comment.get('author')}{bot}{where}: {text}")
    if "checks" in before:
        for check, now_check in now.get("checks", {}).items():
            old = before["checks"].get(check, {}).get("state")
            if old != now_check.get("state"):
                shown = now_check.get("link") if now_check.get("state") != "passed" else None
                link = f" {shown}" if shown else ""
                lines.append(f"{name}: {check} {old or 'started'} -> {now_check['state']}{link}")
        summary = ci_summary(now.get("checks", {}))
        if summary != ci_summary(before["checks"]) and summary.startswith(
            ("CI green", "CI failed")
        ):
            lines.append(f"{name}: {summary}")
    return lines


def acted(before: Mapping[str, Any], now: Mapping[str, Any], me: str) -> bool:
    """The user commented, reviewed or voted on the PR between the two looks: what was unread
    before was read on the host."""
    if not me:
        return False
    mine = me.lower()
    old = _mapping(before.get("comments"))
    for key, comment in _mapping(now.get("comments")).items():
        authors = {str(comment.get(field) or "").lower() for field in ("author", "author_id")}
        if key not in old and mine in authors:
            return True
    votes, was = _mapping(now.get("votes")), _mapping(before.get("votes"))
    return any(who.lower() == mine and was.get(who) != vote for who, vote in votes.items())


def issue_seen(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "state": row["state"],
        "reason": row["reason"],
        "labels": row["labels"],
        "comments": row["comments"],
        "at": row["at"],
    }


def issue_changes(
    before: Mapping[str, Any], row: Mapping[str, Any], ignore: set[str], bots: set[str]
) -> list[str]:
    """What changed on an issue since the user last saw it; nothing for one never seen."""
    if not before or not isinstance(before, Mapping):
        return []
    was_labels = before.get("labels") if isinstance(before.get("labels"), list) else []
    was_at = before.get("at") if isinstance(before.get("at"), str) else ""
    lines = []
    if row["state"] != before.get("state"):
        lines.append(
            "reopened" if row["state"] == "open" else f"closed ({row['reason'] or 'completed'})"
        )
    lines += [f"labeled {name}" for name in row["labels"] if name not in was_labels]
    lines += [f"unlabeled {name}" for name in was_labels if name not in row["labels"]]
    for comment in row.get("newComments", []):
        if comment["at"] <= was_at or comment["author"] in ignore:
            continue
        bot = " (bot)" if comment["author"] in bots else ""
        lines.append(
            f"new comment by {comment['author']}{bot}: {' '.join(comment['text'].split())}"
        )
    return lines


# --- Acks --------------------------------------------------------------------------------


def pr_alert(seen: Mapping[str, Any], news: Iterable[str]) -> dict[str, Any]:
    """What makes a PR need the user, as an ack compares it."""
    return {
        "waiting": waiting_for(seen),
        "conflicts": bool(seen.get("conflicts")),
        "comments": sorted(line for line in news if line.startswith("new comment")),
    }


def build_alert(build: Mapping[str, Any]) -> dict[str, Any]:
    return {"status": build.get("status", ""), "ended": build.get("ended", "")}


def ack_of(
    url: str, alert: Mapping[str, Any], acks: Mapping[str, Any], today: str
) -> dict[str, Any] | None:
    """The user's ack of this alert while it holds: the same state (a PR's comments read
    since are fine, a new one is not), and ``until`` (a local day) not passed."""
    ack = acks.get(url)
    if not isinstance(ack, dict) or not ack:
        return None
    until, note, at = (_text(ack.get(key)) for key in ("until", "note", "at"))
    if until and today > until:
        return None
    was = ack.get("alert") if isinstance(ack.get("alert"), dict) else {}
    if "comments" in alert:
        comments = was.get("comments") if isinstance(was.get("comments"), list) else []
        same = (was.get("waiting"), was.get("conflicts")) == (
            alert["waiting"],
            alert["conflicts"],
        ) and set(alert["comments"]) <= {line for line in comments if isinstance(line, str)}
    else:
        same = was == alert
    if not same:
        return None
    return {"until": until, "note": note, "at": at}


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _listed(value: Any) -> list[str]:
    """The strings of a list pr-watch keeps (unread lines, dismissed URLs)."""
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


# --- Order -------------------------------------------------------------------------------


def merge_order(prs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Grouped by repo; in a repo, each PR before the PRs stacked on it (whose target is its
    branch). Sets ``after`` to the number of the tracked PR a PR is stacked on."""
    ordered: list[dict[str, Any]] = []
    by_repo: dict[str, list[dict[str, Any]]] = {}
    for pr in prs:
        by_repo.setdefault(pr["repo"], []).append(pr)
    for repo in sorted(by_repo, key=str.lower):
        group = by_repo[repo]
        by_source = {pr["source"]: pr for pr in group if pr["source"]}
        stacked_on: dict[str, list[dict[str, Any]]] = {}
        for pr in group:
            parent = by_source.get(pr["target"])
            pr["after"] = parent["number"] if parent is not None and parent is not pr else ""
            if pr["after"] and pr["waiting"].startswith("the PR into "):
                pr["waiting"] = f"#{pr['after']} to merge first"
            stacked_on.setdefault(pr["after"], []).append(pr)
        _walk(stacked_on, "", ordered, set())
        placed = {id(pr) for pr in ordered}
        ordered += [pr for pr in group if id(pr) not in placed]
    return ordered


def _walk(
    stacked_on: dict[str, list[dict[str, Any]]],
    number: str,
    ordered: list[dict[str, Any]],
    seen: set[int],
) -> None:
    """Each PR stacked on ``number``, by number, then those stacked on it; a PR met twice
    (branches targeting each other) is placed once."""
    for pr in sorted(stacked_on.get(number, []), key=lambda p: int(p["number"] or 0)):
        if id(pr) in seen:
            continue
        seen.add(id(pr))
        ordered.append(pr)
        _walk(stacked_on, pr["number"], ordered, seen)


def recent_enough(stamp: str, now: datetime) -> bool:
    ended = moment(stamp)
    return ended is not None and (now - ended).total_seconds() <= BUILD_HOURS * 3600


def run_key(url: str) -> str:
    """What tells a pipeline run from another: on GitHub its id, the same under each name its
    repo had (a rename, another case); elsewhere its link."""
    match = GITHUB_RUN_URL.match(url)
    return f"github/{match['run']}" if match else url


def unique_builds(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each run once, as its first row has it."""
    found: dict[str, dict[str, Any]] = {}
    for row in rows:
        found.setdefault(run_key(row["url"]), row)
    return list(found.values())


def order_builds(rows: list[dict[str, Any]], now: datetime) -> list[dict[str, Any]]:
    """Running ones first (newest queued first), then those ended in the last 24 hours."""
    running = sorted(
        (row for row in rows if row["status"] in BUILD_RUNNING),
        key=lambda row: row["queued"],
        reverse=True,
    )
    ended = sorted(
        (
            row
            for row in rows
            if row["status"] not in BUILD_RUNNING and recent_enough(row["ended"], now)
        ),
        key=lambda row: row["ended"],
        reverse=True,
    )
    return running + ended


# --- The folder and the snapshot ---------------------------------------------------------


@dataclass
class Watch:
    """What the server holds of pr-watch: the config repo's files (records by file stem) and
    the shared snapshot's sections (``{host: section}``)."""

    records: dict[str, dict[str, Any]] = field(default_factory=dict)
    done: dict[str, dict[str, Any]] = field(default_factory=dict)
    config: dict[str, Any] = field(default_factory=dict)
    reviews: dict[str, Any] = field(default_factory=dict)
    builds: dict[str, Any] = field(default_factory=dict)
    issues: dict[str, Any] = field(default_factory=dict)
    acks: dict[str, Any] = field(default_factory=dict)
    steps: frozenset[str] = frozenset()
    sections: dict[str, dict[str, Any]] = field(default_factory=dict)
    # The hosts whose section the server fetched itself (hub_github_sync): its lists are
    # shown whatever a computer recorded since.
    owned: frozenset[str] = frozenset()
    # The login of the server's GitHub token (the user), "" when unknown: a comment naming
    # it asks the user on someone else's PR.
    me: str = ""

    def setting(self, key: str) -> Any:
        return self.config.get(key, SETTINGS[key])

    def names(self, key: str) -> set[str]:
        value = self.config.get(key, [])
        return (
            {item for item in value if isinstance(item, str)} if isinstance(value, list) else set()
        )

    def runs_per_repo(self) -> int:
        try:
            return max(0, min(int(self.setting("runsPerRepo")), BUILDS_PER_PLACE))
        except (TypeError, ValueError, OverflowError):
            return BUILDS_PER_PLACE

    def turned_off(self) -> set[str]:
        on = {
            "reviews": bool(self.setting("reviews")),
            "builds": self.runs_per_repo() > 0,
            "issues": bool(self.setting("issues")),
        }
        return {name for name, is_on in on.items() if not is_on}

    def watched(self) -> dict[str, dict[str, Any]]:
        """The tracked PRs the user wants: the open ones and the parked ones."""
        wanted = {False: bool(self.setting("openPrs")), True: bool(self.setting("parked"))}
        return {
            name: entry
            for name, entry in sorted(self.records.items())
            if wanted[bool(entry.get("parked"))]
        }

    def shared_rows(self, name: str, stored: Mapping[str, Any]) -> list[dict[str, Any]]:
        """Per host, the newer of what a computer recorded (``stored``, with its ``checked``)
        and what the shared snapshot holds; a stored row the server re-ran after the
        snapshot was fetched (``requeued``) stays over the snapshot's row of that run."""

        def dicts(value: Any) -> list[dict[str, Any]]:
            return (
                [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []
            )

        rows: list[dict[str, Any]] = []
        mine = dicts(stored.get(name))
        for host in HOSTS:
            section = self.sections.get(host)
            fetched = epoch(fetched_at(section, KIND_OF[name])) if section else 0.0
            if section and (host in self.owned or fetched > epoch(stored.get("checked", ""))):
                newer = {
                    row.get("url"): row for row in mine if epoch(row.get("requeued")) > fetched
                }
                rows += [newer.get(row.get("url"), row) for row in dicts(section.get(name))]
            else:
                rows += [row for row in mine if host_of(str(row.get("url", ""))) == host]
        return rows + [row for row in mine if host_of(str(row.get("url", ""))) not in HOSTS]


def fetched_at(section: Mapping[str, Any], kinds: tuple[str, ...]) -> str:
    """When one of these parts of a host's share was last fetched (the latest)."""
    found = section.get("kinds")
    known = found if isinstance(found, Mapping) else {}
    stamps = [_text(known.get(kind)) or _text(section.get("at")) for kind in kinds]
    return max(stamps, key=epoch)


def _https(row: Any) -> bool:
    """The row's link is one the app may open: a plain https URL."""
    url = row.get("url")
    return isinstance(url, str) and url.startswith("https://") and not re.search(r"\s", url)


def _strings(item: Mapping[str, Any], *keys: str) -> bool:
    """Each of ``keys`` is missing or a string."""
    return all(isinstance(item.get(key, ""), str) for key in keys)


def is_record(entry: Any) -> bool:
    """A PR record pr-watch can read: a URL, its unread lines and what was seen of the PR.
    The server's GitHub refresh (hub_github) skips any other record too."""
    unread = entry.get("unread", []) if isinstance(entry, dict) else None
    return (
        isinstance(entry, dict)
        and _https(entry)
        and _strings(entry, "note", "auto", "parkedWhy", "checked", "ended", "added")
        and isinstance(unread, list)
        and all(isinstance(line, str) for line in unread)
        and is_seen(entry.get("seen"))
    )


def _is_comment(comment: Any) -> bool:
    return (
        isinstance(comment, dict)
        and isinstance(comment.get("author"), str | None)
        and isinstance(comment.get("author_id"), str | int | None)
        and isinstance(comment.get("file"), str | None)
    )


def is_seen(seen: Any) -> bool:
    return (
        isinstance(seen, dict)
        and isinstance(seen.get("title"), str)
        and isinstance(seen.get("status"), str)
        and _strings(seen, "description", "target", "source", "updated")
        and isinstance(seen.get("votes"), dict)
        and all(isinstance(vote, str) for vote in seen["votes"].values())
        and isinstance(seen.get("comments"), dict)
        and all(_is_comment(c) for c in seen["comments"].values())
        and isinstance(seen.get("checks", {}), dict)
        and all(
            isinstance(c, dict) and isinstance(c.get("state"), str) and _strings(c, "name")
            for c in seen.get("checks", {}).values()
        )
    )


def is_shared_pr(value: Any) -> bool:
    """A PR as the snapshot shares it: what was seen, when, and who asked."""
    return isinstance(value, dict) and _strings(value, "at", "me") and is_seen(value.get("seen"))


SECTION_LISTS = ("builds", "reviews", "issues")


def section_of(section: Any) -> dict[str, Any] | None:
    """A host's section of the snapshot, with what pr-watch would not read left out (as a
    malformed row is); None when it is not a section at all."""
    if not isinstance(section, dict):
        return None
    kinds, prs = section.get("kinds"), section.get("prs")
    kept: dict[str, Any] = {
        "at": _text(section.get("at")),
        "by": _text(section.get("by")),
        "kinds": (
            {kind: at for kind, at in kinds.items() if isinstance(at, str)}
            if isinstance(kinds, dict)
            else {}
        ),
        "prs": (
            {url: pr for url, pr in prs.items() if is_shared_pr(pr)}
            if isinstance(prs, dict)
            else {}
        ),
    }
    for name in SECTION_LISTS:
        rows = section.get(name)
        kept[name] = (
            [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
        )
    return kept


def is_build(row: Any) -> bool:
    keys = ("url", "repo", "pipeline", "number", "status", "queued", "ended")
    return (
        isinstance(row, dict) and all(isinstance(row.get(key), str) for key in keys) and _https(row)
    )


def is_review(row: Any) -> bool:
    keys = ("url", "repo", "number", "title", "author", "updated")
    return (
        isinstance(row, dict) and all(isinstance(row.get(key), str) for key in keys) and _https(row)
    )


def is_issue(row: Any) -> bool:
    keys = ("url", "repo", "number", "title", "state", "reason", "at")
    return (
        isinstance(row, dict)
        and _https(row)
        and all(isinstance(row.get(key), str) for key in keys)
        and isinstance(row.get("labels"), list)
        and isinstance(row.get("comments"), int)
        and isinstance(row.get("newComments", []), list)
        and all(
            isinstance(c, dict) and all(isinstance(c.get(k), str) for k in ("at", "author", "text"))
            for c in row.get("newComments", [])
        )
    )


# --- What ``status`` prints ----------------------------------------------------------------


@dataclass
class PrState:
    """One tracked PR as ``status`` shows it, with what the Hub needs besides."""

    id: str
    entry: dict[str, Any]
    seen: dict[str, Any]
    # The seen state from the snapshot, when it is newer than the record's.
    shared: dict[str, Any] | None
    news: list[str]
    row: dict[str, Any]


def pr_state(
    name: str, entry: dict[str, Any], watch: Watch, ignore: set[str], bots: set[str], today: str
) -> PrState:
    section = watch.sections.get(host_of(entry["url"])) or {}
    shared = _mapping(section.get("prs")).get(entry["url"])
    if not is_shared_pr(shared):
        shared = None
    read_at = _text((shared or {}).get("at")) or _text(section.get("at"))
    is_newer = shared is not None and epoch(read_at) > epoch(entry.get("checked", ""))
    now, me = (shared["seen"], shared.get("me", "")) if shared and is_newer else (None, "")
    seen = now or entry["seen"]
    match = pr_match(entry["url"])
    prefix = f"{label(entry)}: "
    news = (
        [line.removeprefix(prefix) for line in changes(entry, now, ignore | {me} - {""}, bots)]
        if now
        else []
    )
    unread = _listed(entry.get("unread"))
    news = [] if entry.get("parked") else list(dict.fromkeys(unread + news))
    row = {
        "url": entry["url"],
        "repo": match["repo"] if match else "",
        "number": match["id"] if match else "",
        "title": seen["title"],
        "description": seen.get("description", ""),
        "status": seen["status"],
        "target": seen.get("target", ""),
        "source": seen.get("source", ""),
        "conflicts": bool(seen.get("conflicts")),
        "ci": ci_summary(seen.get("checks", {})),
        "checks": sorted(
            ({"name": check, **data} for check, data in seen.get("checks", {}).items()),
            key=lambda c: (c.get("required") is False, c["name"].lower()),
        ),
        "votes": seen["votes"],
        "waiting": waiting_for(seen),
        "note": entry.get("note", ""),
        "reviewed": bool(entry.get("reviewed")),
        "parked": bool(entry.get("parked")),
        "parkedWhy": entry.get("parkedWhy", ""),
        "ack": ack_of(entry["url"], pr_alert(seen, news), watch.acks, today),
        "changes": news,
        "updated": seen.get("updated", ""),
        "checked": read_at[:16] + "Z" if now else entry.get("checked", ""),
    }
    return PrState(name, entry, seen, now, news, row)


def status(watch: Watch, now: datetime, today: str) -> dict[str, Any]:
    """``pr_watch.py status`` from its cache: the PRs (``id`` added), review requests, runs
    (``stepsFile`` is the name of the kept steps), followed issues and recent PRs.
    ``today`` is the local day an ack's ``until`` is compared with."""
    off = watch.turned_off()
    ignore, bots = watch.names("ignoreAuthors"), watch.names("bots")
    reviews = (
        []
        if "reviews" in off
        else sorted(
            (row for row in watch.shared_rows("reviews", watch.reviews) if is_review(row)),
            key=lambda row: row["updated"],
            reverse=True,
        )
    )
    builds: list[dict[str, Any]] = []
    if "builds" not in off:
        rows = [row for row in watch.shared_rows("builds", watch.builds) if is_build(row)]
        limit, count = watch.runs_per_repo(), {}
        for row in order_builds(unique_builds(rows), now):
            count[row["repo"]] = count.get(row["repo"], 0) + 1
            if count[row["repo"]] <= limit:
                kept = steps_name(row["url"])
                builds.append(
                    {
                        **row,
                        "ack": ack_of(row["url"], build_alert(row), watch.acks, today),
                        **({"stepsFile": kept} if kept in watch.steps else {}),
                    }
                )
    states = [
        pr_state(name, entry, watch, ignore, bots, today) for name, entry in watch.watched().items()
    ]
    by_row = {id(state.row): state for state in states}
    prs = [{"id": by_row[id(row)].id, **row} for row in merge_order([s.row for s in states])]
    recent = []
    if watch.setting("recent"):
        ended = sorted(watch.done.items(), key=lambda item: item[1].get("ended", ""), reverse=True)
        for name, entry in ended:
            match = pr_match(entry["url"])
            recent.append(
                {
                    "id": name,
                    "url": entry["url"],
                    "repo": match["repo"] if match else "",
                    "number": match["id"] if match else "",
                    "title": entry["seen"]["title"],
                    "status": entry["seen"]["status"],
                    "target": entry["seen"].get("target", ""),
                    "reviewed": bool(entry.get("reviewed")),
                    "ended": entry.get("ended", ""),
                }
            )
    issues = []
    if "issues" not in off:
        gone = set(_listed(watch.issues.get("dismissed")))
        rows = [
            row
            for row in watch.shared_rows("issues", watch.issues)
            if is_issue(row) and row["url"] not in gone
        ]
        seen, unread = (_mapping(watch.issues.get(key)) for key in ("seen", "unread"))
        for row in sorted(rows, key=lambda row: row.get("at", ""), reverse=True):
            news = issue_changes(_mapping(seen.get(row["url"])), row, ignore, bots)
            kept = _listed(unread.get(row["url"]))
            issues.append(
                {
                    **{k: v for k, v in row.items() if k not in ("newComments", "at", "owner")},
                    "changes": list(dict.fromkeys(kept + news)),
                }
            )
    shares = {
        host: {"at": section.get("at", ""), "by": section.get("by", "")}
        for host, section in watch.sections.items()
    }
    return {
        "sections": shares,
        "prs": prs,
        "reviews": reviews,
        "builds": builds,
        "issues": issues,
        "recent": recent,
        "states": {state.id: state for state in states},
    }


# --- The Hub's words ---------------------------------------------------------------------


EXCERPT = 400
CHANGE_TEXT = 500
_STATUS_WORDS = "|".join(sorted({"open", "active", *FINAL}))
_STATUS_LINE = re.compile(rf"(?P<old>{_STATUS_WORDS}) -> (?P<new>{_STATUS_WORDS})")
_CHECK_LINE = re.compile(r"(?P<name>.+) (?P<old>\S+) -> (?P<new>\S+)(?: (?P<link>https?://\S+))?")
_VOTE_LINE = re.compile(r"(?P<who>.+) voted (?P<vote>.+)")
_UNVOTE_LINE = re.compile(r"(?P<who>.+)'s vote \((?P<vote>.+)\) was reset or dismissed")
_COMMENT_LINE = re.compile(
    r"new comment by (?P<author>.+?)(?P<bot> \(bot\))?(?: on (?P<file>[^:]+?))?: (?P<text>.*)",
    re.DOTALL,
)
_ISSUE_COMMENT = re.compile(
    r"new comment by (?P<author>.+?)(?P<bot> \(bot\))?: (?P<text>.*)", re.DOTALL
)


def plain(text: Any, limit: int) -> str:
    """Third-party text on one line: control and format characters out, cut at ``limit``."""
    shown = "".join(
        " " if unicodedata.category(ch) in ("Cc", "Cf", "Cs", "Zl", "Zp") else ch
        for ch in str(text or "")
    )
    shown = " ".join(shown.split())
    return _cut(shown, limit)


def plain_lines(text: Any, limit: int) -> str:
    """Third-party text that keeps its lines (a PR description): control and format
    characters out but the line breaks, cut at ``limit``."""
    shown = []
    for ch in str(text or "").replace("\r\n", "\n"):
        kind = unicodedata.category(ch)
        if ch == "\n" or kind in ("Zl", "Zp"):
            shown.append("\n")
        elif ch == "\t":
            shown.append(" ")
        elif kind not in ("Cc", "Cf", "Cs"):
            shown.append(ch)
    return _cut("".join(shown).strip(), limit)


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _change(kind: str, line: str, **found: Any) -> dict[str, Any]:
    return {
        "kind": kind,
        "text": plain(line, CHANGE_TEXT),
        "author": plain(found["author"], 80) if found.get("author") else None,
        "bot": bool(found.get("bot")),
        "file": plain(found["file"], 300) if found.get("file") else None,
        "excerpt": plain(found["excerpt"], EXCERPT) if found.get("excerpt") else None,
    }


def pr_change(line: str) -> dict[str, Any]:
    """One of a PR's change lines (pr-watch's English) as a Hub ``Change``."""
    if match := _COMMENT_LINE.fullmatch(line):
        return _change(
            "comment",
            line,
            author=match["author"],
            bot=match["bot"],
            file=match["file"],
            excerpt=match["text"],
        )
    if line.startswith("merge conflicts"):
        return _change("conflict", line)
    if line.startswith("CI green"):
        return _change("ci_green", line)
    if line.startswith("CI failed"):
        return _change("check", line)
    if _STATUS_LINE.fullmatch(line):
        return _change("status", line)
    if match := _UNVOTE_LINE.fullmatch(line):
        return _change("vote", line, author=match["who"])
    if match := _VOTE_LINE.fullmatch(line):
        return _change("vote", line, author=match["who"])
    if _CHECK_LINE.fullmatch(line):
        return _change("check", line)
    return _change("status", line)


def issue_change(line: str) -> dict[str, Any]:
    if match := _ISSUE_COMMENT.fullmatch(line):
        return _change(
            "comment", line, author=match["author"], bot=match["bot"], excerpt=match["text"]
        )
    return _change("status", line)


def has_human_comment(changes_: Iterable[Mapping[str, Any]]) -> bool:
    return any(c["kind"] == "comment" and not c["bot"] for c in changes_)


def needs_attention(
    row: Mapping[str, Any],
    code: str,
    changes_: list[dict[str, Any]],
    entry: Mapping[str, Any],
    me: str = "",
) -> bool:
    """The PR waits on the user (``asks_user``), and it is neither parked, nor acknowledged,
    nor one the user already reviewed. A merged or closed PR never needs the user: what
    changed on it is news."""
    wanted = asks_user(entry, code, row["conflicts"], changes_, me)
    return wanted and not (row["parked"] or row["ack"] or row["reviewed"])


TONES = {
    "conflict_fix": "attention",
    "ci_requeue": "attention",
    "ci_fix": "attention",
    "changes_from_us": "attention",
    "ci": "pending",
    "merge": "ok",
}


def pr_tone(row: Mapping[str, Any], code: str, attention: bool) -> str:
    if attention:
        return "attention"
    if row["parked"] or row["ack"]:
        return "quiet"
    tone = TONES.get(code, "quiet")
    # What waits for the user but was acknowledged or reviewed already is no alarm.
    return "quiet" if tone == "attention" else tone


def can_merge(row: Mapping[str, Any], code: str) -> bool:
    return code == "merge" and not row["conflicts"]


def build_needs_attention(row: Mapping[str, Any]) -> bool:
    return row["status"] == "failed" and not row["ack"]


def build_tone(row: Mapping[str, Any]) -> str:
    if build_needs_attention(row):
        return "attention"
    if row["status"] in BUILD_RUNNING:
        return "pending"
    if row["status"] in ("succeeded", "partially succeeded"):
        return "ok"
    return "quiet"


def is_recent(stamp: str, now: datetime, days: float = KEEP_DAYS) -> bool:
    ended = moment(stamp)
    return ended is not None and now - ended <= timedelta(days=days)
