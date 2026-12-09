"""Standing approvals: a few reversible writes the user keeps approving run without a go.

A request that read others' content (an email, a page) parks its writes for the user's go,
as that content could be steering the model. For a handful of writes that are reversible,
send nothing out and stay inside the user's own accounts (``ELIGIBLE``), the user may give
a standing approval instead: a grant fixes the parts of the call that matter (its pattern:
the folder an email goes to, the list of a reminder), while the item it acts on varies.

- Counting: run_proposals counts every write of ``ELIGIBLE`` the user approved as shown,
  under its pattern; a decline (cancel, drop, expiry) resets that pattern's count. At the
  threshold the code, never the model, asks once in a chat choice whose words it writes.
- Granting: only the user's own tap in that choice, or their own message through
  grant_standing_approval, which always waits for their go as allow_task_jobs does. "No"
  means the pattern is never asked about again.
- Applying (ToolRegistry.run): only where the request's reads alone would park the call,
  never after a page or a result that spoke to an assistant, never for a write that only
  the user's own message may ask for in a scheduled task, never beyond the exact pattern.

The model never writes a grant's pattern: it comes from the call's arguments as the tool
reads them (``Tool.pattern``), compared exactly. A grant may also fix one of the tool's
optional keys (the sender of an email filed): it then covers only the calls the code read
the same value for, a narrower rule than one without it.

- Offering a narrower rule: a folder suggestion the user accepted twice for one sender
  (mail_folders.py) makes the code offer, once, to file that sender's emails there without
  asking; the same tap or the app grants it, as above.
- Activity: each write done under a grant is kept 30 days with what the user was shown of
  the item (an email's subject and sender), so the app lists them and can undo some
  (mail_automations.py). A grant can be paused without losing it.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import secrets
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from lineup_agent.chat import same_message
from lineup_agent.i18n import Strings, strings

log = logging.getLogger(__name__)

DEFAULT_THRESHOLD = 3
MIN_THRESHOLD, MAX_THRESHOLD = 2, 10
# Folder and list names are the user's, but shown as data: quoted and cut.
SHOWN_CHARS = 60
VALUE_LIMIT = 200
MAX_GRANTS = 50
MAX_COUNTED = 200
MAX_ASKS = 20
# Who gave a grant: a tap in the code's question, the user's message, the Lineup app.
SOURCES = ("vote", "message", "app")
# What the code's question may hold, whatever the chat.
MAX_QUESTION_CHARS = 250
# A folder suggestion accepted this many times for one sender offers its rule.
OFFER_AFTER = 2
# The writes done under a grant, kept for the app's activity list.
ACTIVITY_DAYS = 30
MAX_ACTIVITY = 500

Pattern = dict[str, str]


def shown(value: str) -> str:
    """A name of the user's, on one line, without what could pass for the code's quotes."""
    text = "".join(c for c in " ".join(value.split()) if c.isprintable() and c not in '«»“”"[]')
    return text if len(text) <= SHOWN_CHARS else text[: SHOWN_CHARS - 1] + "…"


@dataclass(frozen=True)
class Eligible:
    # The arguments a grant fixes; the others (the email, the reminder) vary.
    keys: tuple[str, ...]
    # The rule in the user's words.
    rule: Callable[[Strings, Pattern], str]
    # What a grant may fix besides, read by the code from the item itself (an email's
    # sender, its domain): such a grant covers fewer calls, never more.
    optional: tuple[str, ...] = ()


def _move_rule(s: Strings, p: Pattern) -> str:
    folder, to_account = shown(p["folder"]), shown(p["to_account"])
    if "sender" in p:
        rule = s.autonomy_rule_move_sender.format(
            sender=shown(p["sender"]), folder=folder, to_account=to_account
        )
    elif "domain" in p:
        rule = s.autonomy_rule_move_sender.format(
            sender=shown(p["domain"]), folder=folder, to_account=to_account
        )
    else:
        rule = s.autonomy_rule_move.format(folder=folder, to_account=to_account)
    if p["account"] != p["to_account"]:
        rule += s.autonomy_rule_move_from.format(account=shown(p["account"]))
    return rule


# Reversible, nothing sent, inside the user's own accounts. Never drafts, sending,
# deleting, paying, connectors, drives, memory, tasks, home devices or coding jobs.
# Adding one is a deliberate change: tests/test_autonomy.py freezes this list.
ELIGIBLE: dict[str, Eligible] = {
    "move_email": Eligible(
        ("account", "folder", "to_account"), _move_rule, optional=("sender", "domain")
    ),
    "flag_email": Eligible(
        ("account",), lambda s, p: s.autonomy_rule_flag.format(account=shown(p["account"]))
    ),
    "complete_reminder": Eligible(
        ("list",), lambda s, p: s.autonomy_rule_complete.format(list=shown(p["list"]))
    ),
}


_REGISTERED: dict[str, Eligible] = {}
_ORGANISATIONS: dict[str, str] = {}


def counterparty_key(name: str) -> str:
    """A payment's counterparty as a grant fixes it: one spelling whatever its case,
    accents and spaces (“FREE  Mobile”, “Free mobile”), cut to SHOWN_CHARS."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))
    folded = " ".join("".join(c if c.isprintable() else " " for c in plain).split())
    return folded.casefold()[:SHOWN_CHARS].strip()


def register_attach_file(tool: str, organisation: str) -> None:
    """A bank connector's attach_file, named after its organisation (``qonto_attach_file``,
    ``bank_attach_file``): eligible per counterparty once that connector may write."""
    _ORGANISATIONS[tool] = organisation
    _REGISTERED[tool] = Eligible(
        ("counterparty",),
        lambda s, p: s.autonomy_rule_attach.format(
            counterparty=shown(p["counterparty"]), org=organisation
        ),
    )


def eligible() -> dict[str, Eligible]:
    """The fixed writes and the attach_file of each bank connector set up here."""
    return {**ELIGIBLE, **_REGISTERED}


def address_part(key: str, value: str) -> str | None:
    """A sender (one address) or a domain, in lower case; None when it is not one."""
    value = value.strip().casefold()
    if any(c.isspace() or c in "<>,;\"'" for c in value):
        return None
    if key == "sender":
        local, at, domain = value.rpartition("@")
        return value if at and local and "." in domain else None
    return value if "@" not in value and "." in value.strip(".") else None


def normalized(tool: str, pattern: Any) -> Pattern | None:
    """The pattern as kept and compared: exactly the tool's keys, and any of its optional
    ones, each a visible, non-empty string (NFC; a sender or a domain in lower case); None
    for a tool that is not eligible or a pattern of another shape."""
    spec = eligible().get(tool)
    if spec is None or not isinstance(pattern, dict):
        return None
    if not set(spec.keys) <= set(pattern) <= set(spec.keys) | set(spec.optional):
        return None
    out: Pattern = {}
    for key in (*spec.keys, *(k for k in spec.optional if k in pattern)):
        value = pattern[key]
        if not isinstance(value, str):
            return None
        value = unicodedata.normalize("NFC", value)
        if not value.strip() or len(value) > VALUE_LIMIT or not value.isprintable():
            return None
        if key in spec.optional:
            found = address_part(key, value)
            if found is None:
                return None
            value = found
        out[key] = value
    return out


def base(tool: str, pattern: Pattern) -> Pattern:
    """The pattern without the optional keys: what a grant of the whole kind fixes."""
    spec = eligible()[tool]
    return {key: pattern[key] for key in spec.keys}


def covers(grant: Pattern, call: Pattern) -> bool:
    """Whether a grant's pattern covers a call's: every value it fixes is the call's."""
    return all(call.get(key) == value for key, value in grant.items())


def offer_id(tool: str, pattern: Pattern) -> str:
    """A rule offered to the user, named the same way on every device."""
    key = json.dumps([tool, sorted(pattern.items())], ensure_ascii=False)
    return "o_" + hashlib.sha256(key.encode()).hexdigest()[:12]


def _now(clock: Callable[[], datetime]) -> str:
    return clock().astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class Autonomy:
    """The grants, the patterns being counted and those the user said no to, in one file.
    It is the registry's ``Standing`` (tools/base.py)."""

    def __init__(
        self,
        file: Path,
        language: str = "en",
        threshold: int = DEFAULT_THRESHOLD,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        if not MIN_THRESHOLD <= threshold <= MAX_THRESHOLD:
            raise ValueError(f"threshold must be {MIN_THRESHOLD} to {MAX_THRESHOLD}")
        self._file = file
        self._s = strings(language)
        self._clock = clock
        # The app's switch and threshold, once it wrote them; until then, on and the
        # setting's threshold (STANDING_APPROVALS_THRESHOLD).
        self._seed_threshold = threshold
        self.state: dict[str, Any] = {
            "settings": {},
            "grants": [],
            "counts": [],
            "declined": [],
            "asks": [],
            "activity": [],
        }
        try:
            saved = json.loads(file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            saved = None
        except (OSError, ValueError) as exc:
            log.warning("Standing approvals unreadable, starting empty: %s", exc)
            saved = None
        if isinstance(saved, dict):
            for key, value in saved.items():
                if key in self.state and isinstance(value, type(self.state[key])):
                    self.state[key] = value

    # --- Settings -----------------------------------------------------------------------

    @property
    def enabled(self) -> bool:
        """Off: no grant applies and nothing is counted or asked; the grants are kept."""
        return self.state["settings"].get("enabled", True) is not False

    @property
    def threshold(self) -> int:
        value = self.state["settings"].get("threshold", self._seed_threshold)
        if isinstance(value, bool) or not isinstance(value, int):
            return self._seed_threshold
        return min(max(value, MIN_THRESHOLD), MAX_THRESHOLD)

    def settings(self) -> dict[str, Any]:
        return {"enabled": self.enabled, "threshold": self.threshold}

    def set_settings(self, enabled: bool | None = None, threshold: int | None = None) -> None:
        if threshold is not None and not MIN_THRESHOLD <= threshold <= MAX_THRESHOLD:
            raise ValueError(f"threshold must be {MIN_THRESHOLD} to {MAX_THRESHOLD}")
        if enabled is not None:
            self.state["settings"]["enabled"] = enabled
        if threshold is not None:
            self.state["settings"]["threshold"] = threshold
        self.save()

    def save(self) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._file.with_name(self._file.name + ".tmp")
        tmp.write_text(json.dumps(self.state, ensure_ascii=False), encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(self._file)

    def rule(self, tool: str, pattern: Pattern) -> str:
        return eligible()[tool].rule(self._s, pattern)

    def label(self, tool: str) -> str:
        if tool in _ORGANISATIONS:
            return self._s.autonomy_label_attach.format(org=_ORGANISATIONS[tool])
        return self._s.autonomy_labels.get(tool, tool)

    # --- Grants -------------------------------------------------------------------------

    @staticmethod
    def _is(entry: dict[str, Any], tool: str, pattern: Pattern) -> bool:
        return entry.get("tool") == tool and entry.get("pattern") == pattern

    def grants(self) -> list[dict[str, Any]]:
        return [g for g in self.state["grants"] if normalized(g.get("tool"), g.get("pattern"))]

    def granted(self, tool: str, pattern: Pattern) -> dict[str, Any] | None:
        return next((g for g in self.grants() if self._is(g, tool, pattern)), None)

    def covering(self, tool: str, pattern: Pattern) -> list[dict[str, Any]]:
        """The grants, paused ones too, whose pattern covers this call's; the narrowest
        first."""
        found = [g for g in self.grants() if g["tool"] == tool and covers(g["pattern"], pattern)]
        return sorted(found, key=lambda g: -len(g["pattern"]))

    def grant_for(self, tool: str, pattern: Pattern) -> dict[str, Any] | None:
        """The grant that lets this call run without a go now, if any: one not paused whose
        pattern the call's covers exactly (a sender's grant only for that sender)."""
        if not self.enabled or normalized(tool, pattern) != pattern:
            return None
        return next((g for g in self.covering(tool, pattern) if g.get("enabled", True)), None)

    def set_enabled(self, grant_id: str, on: bool) -> dict[str, Any] | None:
        """Paused, a grant is kept and listed but applies to nothing until resumed."""
        found = next((g for g in self.grants() if g["id"] == grant_id), None)
        if found is not None and found.get("enabled", True) != on:
            found["enabled"] = on
            log.info("Standing approval %s %s", grant_id, "resumed" if on else "paused")
            self.save()
        return found

    def grant(self, tool: str, pattern: Pattern, source: str, poll: str = "") -> dict[str, Any]:
        """Only ever called on the user's own answer: their tap, their message's go. A
        grant already there is returned as it is."""
        if normalized(tool, pattern) != pattern or source not in SOURCES:
            raise ValueError("not an eligible tool and pattern")
        if (found := self.granted(tool, pattern)) is not None:
            return found
        if len(self.state["grants"]) >= MAX_GRANTS:
            raise ValueError(f"{MAX_GRANTS} standing approvals at most")
        grant = {
            "id": f"g_{secrets.token_hex(4)}",
            "tool": tool,
            "pattern": pattern,
            "created": _now(self._clock),
            "source": source,
            "poll": poll,
            "uses": 0,
            "last_used": None,
            "enabled": True,
        }
        self.state["grants"].append(grant)
        self._forget(tool, pattern, "counts", "declined")
        for ask in self.state["asks"]:
            if self._is(ask, tool, pattern) and not ask.get("answer"):
                ask["answer"] = "yes"
        log.info("Standing approval %s granted (%s): %s", grant["id"], source, tool)
        self.save()
        return grant

    def used(self, grant: dict[str, Any], done: dict[str, Any] | None = None) -> None:
        """One more write under this grant; ``done`` (the call's arguments, what the user
        was shown of its item, its outcome) joins the activity."""
        grant["uses"] = int(grant.get("uses") or 0) + 1
        grant["last_used"] = _now(self._clock)
        if done is not None:
            self.state["activity"].append(
                {
                    **done,
                    "id": f"a_{secrets.token_hex(5)}",
                    "grant": grant["id"],
                    "tool": grant["tool"],
                    "at": grant["last_used"],
                    "undone_at": None,
                }
            )
            self._prune_activity()
        self.save()

    # --- Activity -----------------------------------------------------------------------

    def _prune_activity(self) -> None:
        since = _now(lambda: self._clock() - timedelta(days=ACTIVITY_DAYS))
        kept = [a for a in self.state["activity"] if str(a.get("at") or "") >= since]
        self.state["activity"] = kept[-MAX_ACTIVITY:]

    def activity(self) -> list[dict[str, Any]]:
        """The writes done under a grant in the last 30 days, newest first."""
        self._prune_activity()
        return list(reversed(self.state["activity"]))

    def undone(self, action_id: str) -> dict[str, Any] | None:
        """Marks a write of the activity undone; None when there is no such one."""
        found = next((a for a in self.state["activity"] if a.get("id") == action_id), None)
        if found is not None and not found.get("undone_at"):
            found["undone_at"] = _now(self._clock)
            self.save()
        return found

    def done_line(self, summary: str, grant: dict[str, Any]) -> str:
        """How a write done under a grant is listed under the reply."""
        return self._s.autonomy_done.format(
            summary=summary, rule=self.rule(grant["tool"], grant["pattern"])
        )

    def revoke(self, grant_id: str) -> dict[str, Any] | None:
        """Taken back: the pattern is not asked about again."""
        found = next((g for g in self.state["grants"] if g.get("id") == grant_id), None)
        if found is None:
            return None
        self.state["grants"].remove(found)
        if normalized(found.get("tool"), found.get("pattern")):
            self._decline(found["tool"], found["pattern"])
        log.info("Standing approval %s revoked", grant_id)
        self.save()
        return found

    def matching(self, words: str) -> list[dict[str, Any]]:
        """The grants whose id, rule or kind holds these words."""
        wanted = " ".join(words.split()).casefold()
        if not wanted:
            return []
        return [
            g
            for g in self.grants()
            if wanted == g["id"].casefold()
            or wanted in self.rule(g["tool"], g["pattern"]).casefold()
            or wanted in self.label(g["tool"]).casefold()
        ]

    # --- Counting -----------------------------------------------------------------------

    def _forget(self, tool: str, pattern: Pattern, *lists: str) -> None:
        for name in lists:
            self.state[name] = [e for e in self.state[name] if not self._is(e, tool, pattern)]

    def _decline(self, tool: str, pattern: Pattern) -> None:
        self._forget(tool, pattern, "counts", "declined")
        self.state["declined"].append({"tool": tool, "pattern": pattern, "at": _now(self._clock)})

    def declined(self, tool: str, pattern: Pattern) -> bool:
        return any(self._is(e, tool, pattern) for e in self.state["declined"])

    def _asking(self, tool: str, pattern: Pattern) -> bool:
        return any(self._is(a, tool, pattern) and not a.get("answer") for a in self.state["asks"])

    def approved(self, tool: str, pattern: Pattern | None) -> None:
        """The user approved this write as shown and it ran: one more toward asking, for
        the whole kind (a sender the code read is no part of this count)."""
        if not self.enabled or pattern is None or normalized(tool, pattern) != pattern:
            return
        pattern = base(tool, pattern)
        if self.granted(tool, pattern) or self.declined(tool, pattern):
            return
        entry = next((c for c in self.state["counts"] if self._is(c, tool, pattern)), None)
        if entry is None:
            entry = {"tool": tool, "pattern": pattern, "count": 0}
            self.state["counts"].append(entry)
            self.state["counts"] = self.state["counts"][-MAX_COUNTED:]
        entry["count"] = int(entry.get("count") or 0) + 1
        entry["last"] = _now(self._clock)
        if entry["count"] >= self.threshold and not self._asking(tool, pattern):
            self.state["asks"].append(
                {"tool": tool, "pattern": pattern, "count": entry["count"], "poll_id": ""}
            )
            self.state["asks"] = self.state["asks"][-MAX_ASKS:]
        self.save()

    def reset(self, proposals: Iterable[Any]) -> None:
        """Writes the user turned down or let expire: their patterns count from zero."""
        changed = False
        for proposal in proposals:
            pattern = getattr(proposal, "pattern", None)
            if pattern is None or normalized(proposal.tool, pattern) != pattern:
                continue
            before = len(self.state["counts"])
            self._forget(proposal.tool, pattern, "counts")
            self._forget(proposal.tool, base(proposal.tool, pattern), "counts")
            changed = changed or len(self.state["counts"]) != before
        if changed:
            self.save()

    # --- A narrower rule, offered -------------------------------------------------------

    def accepted_suggestion(self, pattern: Pattern) -> dict[str, Any] | None:
        """A folder suggestion the user accepted as shown, ``pattern`` holding the sender
        the code read: at the second for the same sender and folder, the code offers to
        file that sender's emails there without asking. The offer when it is due now."""
        tool = "move_email"
        if not self.enabled or "sender" not in pattern or normalized(tool, pattern) != pattern:
            return None
        if self.covering(tool, pattern) or self.declined(tool, pattern):
            return None
        entry = next((c for c in self.state["counts"] if self._is(c, tool, pattern)), None)
        if entry is None:
            entry = {"tool": tool, "pattern": pattern, "count": 0}
            self.state["counts"].append(entry)
            self.state["counts"] = self.state["counts"][-MAX_COUNTED:]
        entry["count"] = int(entry.get("count") or 0) + 1
        entry["last"] = _now(self._clock)
        due = None
        if entry["count"] >= OFFER_AFTER and not self._asking(tool, pattern):
            due = {"tool": tool, "pattern": pattern, "count": entry["count"], "poll_id": ""}
            self.state["asks"].append(due)
            self.state["asks"] = self.state["asks"][-MAX_ASKS:]
        self.save()
        return due

    def offers(self) -> list[dict[str, Any]]:
        """The narrower rules offered and not answered yet (asked in the chat or not)."""
        if not self.enabled:
            return []
        return [
            a
            for a in self.state["asks"]
            if not a.get("answer")
            and normalized(a.get("tool"), a.get("pattern"))
            and set(a["pattern"]) - set(eligible()[a["tool"]].keys)
        ]

    def settle_offer(self, ident: str, yes: bool, source: str = "app") -> dict[str, Any] | None:
        """The user's answer to an offer from the app: yes grants (the grant already there
        when it was given), no declines it for good. The grant or the offer declined; None
        when the code never made such an offer."""
        ask = next(
            (
                a
                for a in reversed(self.state["asks"])
                if normalized(a.get("tool"), a.get("pattern")) == a.get("pattern")
                and offer_id(a["tool"], a["pattern"]) == ident
            ),
            None,
        )
        if ask is None:
            return None
        tool, pattern = ask["tool"], ask["pattern"]
        if yes:
            return self.grant(tool, pattern, source)
        ask["answer"] = "no"
        self.state["grants"] = [g for g in self.state["grants"] if not self._is(g, tool, pattern)]
        self._decline(tool, pattern)
        self.save()
        return ask

    # --- The question -------------------------------------------------------------------

    def pending_asks(self) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        return [a for a in self.state["asks"] if not a.get("asked") and not a.get("answer")]

    def question(self, ask: dict[str, Any], s: Strings | None = None) -> str:
        s = s or self._s
        pattern = ask["pattern"]
        if who := pattern.get("sender") or pattern.get("domain"):
            text = s.autonomy_question_sender.format(
                sender=shown(who), folder=shown(pattern["folder"])
            )
            return text[:MAX_QUESTION_CHARS]
        rule = eligible()[ask["tool"]].rule(s, pattern)
        return s.autonomy_question.format(count=ask["count"], rule=rule)[:MAX_QUESTION_CHARS]

    def options(self) -> list[str]:
        return [self._s.autonomy_yes, self._s.autonomy_no]

    def asked(self, ask: dict[str, Any], poll_id: str) -> None:
        ask["poll_id"], ask["asked"] = poll_id, _now(self._clock)
        self.save()

    def answer(self, poll_id: str, selected: list[str]) -> str | None:
        """The user's tap in one of the code's questions: the reply, "" for nothing to say,
        None when the choice is not one. Their latest tap wins."""
        s = self._s
        ask = next(
            (a for a in self.state["asks"] if same_message(a.get("poll_id", ""), poll_id)), None
        )
        if ask is None or normalized(ask.get("tool"), ask.get("pattern")) is None:
            return None
        tool, pattern = ask["tool"], ask["pattern"]
        rule = self.rule(tool, pattern)
        if s.autonomy_yes in selected and ask.get("answer") != "yes":
            try:
                self.grant(tool, pattern, "vote", ask["poll_id"])
            except ValueError:
                return s.autonomy_too_many.format(max=MAX_GRANTS)
            ask["answer"] = "yes"
            self.save()
            return s.autonomy_granted.format(rule=rule)
        if s.autonomy_no in selected and ask.get("answer") != "no":
            ask["answer"] = "no"
            self.state["grants"] = [
                g
                for g in self.state["grants"]
                if not (self._is(g, tool, pattern) and same_message(g.get("poll", ""), poll_id))
            ]
            if self.granted(tool, pattern) is None:
                self._decline(tool, pattern)
            self.save()
            return s.autonomy_kept_asking
        return ""

    # --- What the user is shown ---------------------------------------------------------

    @staticmethod
    def _whole_kinds(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The counts toward the threshold; a sender's accepted suggestions count apart,
        toward an offer (``offers``)."""
        return [e for e in entries if e["pattern"] == base(e["tool"], e["pattern"])]

    def overview(self) -> dict[str, Any]:
        def valid(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
            return [e for e in entries if normalized(e.get("tool"), e.get("pattern"))]

        return {
            "threshold": self.threshold,
            "grants": [
                {
                    "id": g["id"],
                    "rule": self.rule(g["tool"], g["pattern"]),
                    "uses": int(g.get("uses") or 0),
                    "since": g.get("created"),
                }
                for g in self.grants()
            ],
            "counting": [
                {"rule": self.rule(c["tool"], c["pattern"]), "approved": int(c.get("count") or 0)}
                for c in self._whole_kinds(valid(self.state["counts"]))
            ],
            "never_asked_again": [
                self.rule(d["tool"], d["pattern"]) for d in valid(self.state["declined"])
            ],
        }

    # --- What the Lineup app shows (hub_autonomy.py) ------------------------------------

    def grant_json(self, grant: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": grant["id"],
            "tool": grant["tool"],
            "label": self.label(grant["tool"]),
            "pattern": grant["pattern"],
            "rule": self.rule(grant["tool"], grant["pattern"]),
            "source": grant.get("source") or "vote",
            "created_at": grant.get("created"),
            "uses": int(grant.get("uses") or 0),
            "last_used_at": grant.get("last_used"),
            "enabled": grant.get("enabled", True) is not False,
        }

    def as_json(self, available: Callable[[str], bool] = lambda _tool: True) -> dict[str, Any]:
        def valid(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
            return [e for e in entries if normalized(e.get("tool"), e.get("pattern"))]

        return {
            "settings": self.settings(),
            "grants": [self.grant_json(g) for g in self.grants()],
            "counting": [
                {
                    "tool": c["tool"],
                    "pattern": c["pattern"],
                    "rule": self.rule(c["tool"], c["pattern"]),
                    "count": int(c.get("count") or 0),
                    "last_at": c.get("last"),
                    "asked": self._asking(c["tool"], c["pattern"]),
                }
                for c in self._whole_kinds(valid(self.state["counts"]))
            ],
            "declined": [
                {
                    "tool": d["tool"],
                    "pattern": d["pattern"],
                    "rule": self.rule(d["tool"], d["pattern"]),
                    "declined_at": d.get("at"),
                }
                for d in valid(self.state["declined"])
            ],
            "eligible": [
                {
                    "tool": name,
                    "label": self.label(name),
                    "pattern_keys": list(spec.keys),
                    "available": available(name),
                }
                for name, spec in eligible().items()
            ],
        }
