"""The pr-watch rules of the Hub (``hub_prs``), checked against ``pr_watch.py status``.

``tests/samples/pr_watch`` holds a synthetic pr-watch folder (``repo.json``: path to text), the
shared snapshot of the ``pr-cache`` branch (``snapshot.json``), and what the real
``pr_watch.py status`` printed for them (``status.json``) with its clock frozen at
2026-11-26 14:30 UTC and ``Europe/Paris`` as the local zone. ``make_samples.py`` there
writes all three; after a change of pr-watch, run it again
(``python3 -I tests/samples/pr_watch/make_samples.py <pr_watch.py> tests/samples/pr_watch``)
and check the differences. The samples were made from pr_watch.py with sha256 starting
``SAMPLES_FROM`` (``make_samples.py`` prints it).
"""

import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from lineup_agent import hub_dev, hub_prs
from lineup_agent.hub_cache import HubCache
from lineup_agent.tools.assistant_notes import NotesRepo

DATA = Path(__file__).parent / "samples" / "pr_watch"
# The sha256 (first 12 characters) of the pr_watch.py the samples were made with.
SAMPLES_FROM = "8e4134451a6f"
NOW = datetime(2026, 11, 26, 14, 30, tzinfo=UTC)
TODAY = "2026-11-26"


def sample(name: str):
    return json.loads((DATA / name).read_text())


async def sample_watch(tmp_path: Path) -> hub_prs.Watch:
    async def nothing(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404)

    http = httpx.AsyncClient(transport=httpx.MockTransport(nothing))
    writer = NotesRepo(http, "ghp_test", "me/config")
    cache = HubCache(writer, tmp_path / "cache.json", pr_watch=True)
    for path, text in sample("repo.json").items():
        await cache.on_write(path, text, "a" * 40)
    await http.aclose()
    return hub_dev.watch_of(cache, sample("snapshot.json")["sections"])


async def test_status_is_what_pr_watch_prints(tmp_path):
    expected = sample("status.json")
    got = hub_prs.status(await sample_watch(tmp_path), NOW, TODAY)
    assert got["sections"] == expected["sections"]
    assert [{k: v for k, v in pr.items() if k != "id"} for pr in got["prs"]] == expected["prs"]
    assert got["reviews"] == expected["reviews"]
    assert got["builds"] == expected["builds"]
    assert got["issues"] == expected["issues"]
    assert [{k: v for k, v in pr.items() if k != "id"} for pr in got["recent"]] == expected[
        "recent"
    ]


async def test_each_pr_is_known_by_its_record_file(tmp_path):
    got = hub_prs.status(await sample_watch(tmp_path), NOW, TODAY)
    for pr in got["prs"]:
        assert pr["id"] == hub_prs.record_name(pr["url"])
        assert f"pr-watch/{pr['id']}.json" in sample("repo.json")
    assert {pr["id"] for pr in got["recent"]} == {
        hub_prs.record_name(pr["url"]) for pr in got["recent"]
    }


async def test_settings_in_config_json_turn_lists_off(tmp_path):
    watch = await sample_watch(tmp_path)
    watch.config = {
        **watch.config,
        "reviews": False,
        "issues": False,
        "runsPerRepo": 0,
        "parked": False,
        "recent": False,
    }
    got = hub_prs.status(watch, NOW, TODAY)
    assert got["reviews"] == got["issues"] == got["builds"] == got["recent"] == []
    assert all(not pr["parked"] for pr in got["prs"]) and got["prs"]


async def test_runs_per_repo_caps_each_repo(tmp_path):
    watch = await sample_watch(tmp_path)
    watch.config = {**watch.config, "runsPerRepo": 1}
    got = hub_prs.status(watch, NOW, TODAY)
    assert [b["repo"] for b in got["builds"]] == ["widgets", "Shop"]


async def test_malformed_files_are_left_out_rather_than_crash(tmp_path):
    watch = await sample_watch(tmp_path)
    watch.builds = {"checked": "", "builds": [{"url": 3}, "nope"]}
    watch.sections = {}
    watch.reviews = {"reviews": [{"url": "https://github.com/a/b/pull/1"}]}
    watch.issues = {"issues": [None]}
    got = hub_prs.status(watch, NOW, TODAY)
    assert got["builds"] == got["reviews"] == got["issues"] == []
    assert not hub_prs.is_record({"url": "x", "seen": {"title": "t"}})
    assert not hub_prs.is_record({"url": "x", "seen": {**_seen(), "checks": {"a": "b"}}})
    url = "https://github.com/a/b/pull/1"
    assert hub_prs.is_record({"url": url, "seen": _seen()})
    for odd in (
        {"unread": None},
        {"unread": "x"},
        {"note": 3},
        {"checked": []},
        {"seen": _seen(votes={"a": 1})},
        {"seen": _seen(target=["main"])},
        {"seen": _seen(source={})},
        {"seen": _seen(description=5)},
        {"seen": _seen(comments={"c": {"author": ["a"]}})},
    ):
        assert not hub_prs.is_record({"url": url, "seen": _seen(), **odd}), odd
    issue = {
        "url": "https://github.com/a/b/issues/1",
        "repo": "b",
        "number": "1",
        "title": "t",
        "state": "open",
        "reason": "",
        "at": "",
        "labels": [],
        "comments": 0,
    }
    assert hub_prs.is_issue(issue)
    assert not hub_prs.is_issue({**issue, "newComments": "x"})
    assert not hub_prs.is_issue({**issue, "newComments": [{"at": "", "author": "a", "text": 1}]})


async def test_malformed_issue_and_ack_lists_are_read_as_empty(tmp_path):
    watch = await sample_watch(tmp_path)
    watch.issues = {**watch.issues, "seen": [], "unread": {"x": 3}, "dismissed": "abc"}
    watch.acks = {url: {"alert": [], "until": ["x"]} for url in watch.acks}
    got = hub_prs.status(watch, NOW, TODAY)
    assert got["issues"] and all(pr["ack"] is None for pr in got["prs"])
    row = {"state": "open", "reason": "", "labels": ["bug"], "newComments": []}
    before = {"state": "open", "labels": 3, "at": []}
    assert hub_prs.issue_changes(before, row, set(), set()) == ["labeled bug"]


def test_a_snapshot_section_keeps_only_what_fits():
    seen = {"at": "2026-11-26T14:00Z", "me": "ana", "seen": _seen()}
    section = {
        "at": ["x"],
        "by": "mac",
        "kinds": "now",
        "prs": {"a": seen, "b": {**seen, "me": ["x"]}, "c": {**seen, "at": 3}, "d": "x"},
        "builds": {"a": 1},
        "reviews": [{"url": "u"}, "x"],
    }
    assert hub_prs.section_of(section) == {
        "at": "",
        "by": "mac",
        "kinds": {},
        "prs": {"a": seen},
        "builds": [],
        "reviews": [{"url": "u"}],
        "issues": [],
    }
    assert hub_prs.section_of([]) is None
    assert hub_prs.section_of({"prs": [1], "kinds": {"prs": 3, "runs": "t"}})["kinds"] == {
        "runs": "t"
    }


# --- What a PR waits for -----------------------------------------------------------------


def _seen(**fields):
    return {"title": "t", "status": "open", "votes": {}, "comments": {}, "target": "main", **fields}


def _check(state, required=None):
    return {"state": state, "required": required, "link": None}


@pytest.mark.parametrize(
    ("seen", "waiting", "code"),
    [
        (_seen(status="merged"), "merged", "merged"),
        (_seen(status="abandoned"), "abandoned", "abandoned"),
        (_seen(conflicts=True, checks={"b": _check("failed")}), "a conflict fix", "conflict_fix"),
        (
            _seen(votes={"a": "approved"}, checks={"b": _check("expired")}),
            "CI to be queued again",
            "ci_requeue",
        ),
        (_seen(checks={"b": _check("broken")}), "a CI fix", "ci_fix"),
        (_seen(votes={"a": "rejected"}), "changes from us", "changes_from_us"),
        (_seen(votes={"a": "waiting for author"}), "changes from us", "changes_from_us"),
        (_seen(target="feat/base"), "the PR into feat/base to merge first", "merge_first"),
        (_seen(checks={"b": _check("queued")}), "CI", "ci"),
        (_seen(checks={"b": _check("passed")}), "a review", "review"),
        (
            _seen(checks={"b": _check("expired")}),
            "a review, then CI queued again",
            "review_then_ci_requeue",
        ),
        (
            _seen(votes={"a": "approved with suggestions"}, checks={"b": _check("passed")}),
            "the merge",
            "merge",
        ),
        # An optional check failing does not hold the PR.
        (
            _seen(votes={"a": "approved"}, checks={"o": _check("failed", False)}),
            "the merge",
            "merge",
        ),
    ],
)
def test_waiting_for_and_its_code(seen, waiting, code):
    assert hub_prs.waiting_for(seen) == waiting
    assert hub_prs.waiting_code(waiting)[0] == code


def test_merge_first_names_the_tracked_pr_it_waits_for():
    assert hub_prs.waiting_code("#398 to merge first") == ("merge_first", 398)
    assert hub_prs.waiting_code("the PR into x to merge first") == ("merge_first", None)


@pytest.mark.parametrize(
    ("checks", "summary", "state"),
    [
        ({}, "no CI", "none"),
        ({"a": _check("passed"), "b": _check("skipped")}, "CI green", "green"),
        ({"a": _check("running")}, "CI running", "running"),
        ({"a": _check("expired", True)}, "CI failed", "failed"),
        (
            {
                "a": _check("passed", True),
                "z": _check("failed", False),
                "y": _check("broken", False),
            },
            "CI green (optional failed: y, z)",
            "green",
        ),
    ],
)
def test_ci_summary_follows_the_required_checks(checks, summary, state):
    assert hub_prs.ci_summary(checks) == summary
    assert hub_prs.ci_state(summary) == state


# --- Acks --------------------------------------------------------------------------------


ALERT = {"waiting": "a CI fix", "conflicts": False, "comments": ["new comment by a: x"]}


def test_an_ack_holds_while_the_alert_is_the_same_and_its_day_has_not_passed():
    acks = {"u": {"alert": ALERT, "until": "2026-11-26", "note": "n", "at": "2026-11-25T09:00Z"}}
    assert hub_prs.ack_of("u", ALERT, acks, "2026-11-26") == {
        "until": "2026-11-26",
        "note": "n",
        "at": "2026-11-25T09:00Z",
    }
    assert hub_prs.ack_of("u", ALERT, acks, "2026-11-27") is None
    assert hub_prs.ack_of("other", ALERT, acks, TODAY) is None


def test_comments_read_since_keep_a_pr_ack_and_a_new_one_breaks_it():
    acks = {"u": {"alert": ALERT, "until": "", "note": "", "at": ""}}
    fewer = {**ALERT, "comments": []}
    more = {**ALERT, "comments": [*ALERT["comments"], "new comment by b: y"]}
    assert hub_prs.ack_of("u", fewer, acks, TODAY) is not None
    assert hub_prs.ack_of("u", more, acks, TODAY) is None
    assert hub_prs.ack_of("u", {**ALERT, "waiting": "CI"}, acks, TODAY) is None
    assert hub_prs.ack_of("u", {**ALERT, "conflicts": True}, acks, TODAY) is None


def test_a_run_ack_needs_the_exact_alert():
    alert = {"status": "failed", "ended": "2026-11-26T10:00Z"}
    acks = {"r": {"alert": alert, "until": "", "note": "", "at": ""}}
    assert hub_prs.ack_of("r", alert, acks, TODAY) is not None
    assert hub_prs.ack_of("r", {**alert, "ended": "2026-11-26T11:00Z"}, acks, TODAY) is None
    assert hub_prs.ack_of("r", alert, {"r": "odd"}, TODAY) is None


# --- Order -------------------------------------------------------------------------------


def _row(repo, number, source, target, waiting="a review"):
    return {"repo": repo, "number": number, "source": source, "target": target, "waiting": waiting}


def test_merge_order_puts_each_pr_before_those_stacked_on_it():
    rows = [
        _row("b", "3", "c", "a"),
        _row("b", "2", "a", "main"),
        _row("A", "9", "x", "main"),
        _row("b", "4", "d", "c", "the PR into c to merge first"),
    ]
    ordered = hub_prs.merge_order(rows)
    assert [(r["repo"], r["number"], r["after"]) for r in ordered] == [
        ("A", "9", ""),
        ("b", "2", ""),
        ("b", "3", "2"),
        ("b", "4", "3"),
    ]
    assert ordered[3]["waiting"] == "#3 to merge first"


def test_merge_order_places_prs_targeting_each_other_once():
    ordered = hub_prs.merge_order([_row("r", "1", "a", "b"), _row("r", "2", "b", "a")])
    assert sorted(r["number"] for r in ordered) == ["1", "2"]


def test_runs_ended_over_a_day_ago_are_left_out():
    rows = [
        {"status": "failed", "queued": "", "ended": "2026-11-25T14:00Z"},
        {"status": "running", "queued": "2026-11-26T14:00Z", "ended": ""},
        {"status": "succeeded", "queued": "", "ended": "2026-11-25T15:00Z"},
    ]
    assert [r["status"] for r in hub_prs.order_builds(rows, NOW)] == ["running", "succeeded"]


def test_a_run_is_told_by_its_id_whatever_its_repos_name():
    github = "https://github.com/{}/actions/runs/{}".format
    other = "https://dev.azure.com/acme/Shop/_build/results?buildId=1"
    urls = [github("acme/new", 1), github("Acme/old", 1), github("acme/new", 2), other, other]
    rows = [{"url": url} for url in urls]
    assert [r["url"] for r in hub_prs.unique_builds(rows)] == [urls[0], urls[2], other]


# --- Names -------------------------------------------------------------------------------


def test_ids_of_records_runs_reviews_and_issues():
    url = "https://github.com/acme/widgets/pull/412"
    assert hub_prs.record_name(url).startswith("widgets-412-")
    assert len(hub_prs.record_name(url)) == len("widgets-412-") + 8
    assert hub_prs.place_id(url) == "acme-widgets-412"
    ado = "https://dev.azure.com/contoso/My%20Shop/_git/shop-api/pullrequest/81"
    assert hub_prs.place_id(ado) == "My-Shop-shop-api-81"
    assert hub_prs.place_id("https://github.com/acme/widgets/issues/9") == "acme-widgets-9"
    assert hub_prs.place_id("https://example.com/x").startswith("x-")
    assert hub_prs.build_id("https://x/1") != hub_prs.build_id("https://x/2")
    assert hub_prs.build_id("https://x/1").startswith("b_")
    assert (
        hub_prs.same_pr("https://github.com/Acme/W/pull/1/?x#y")
        == "https://github.com/acme/w/pull/1"
    )
    assert hub_prs.host_of("https://acme.visualstudio.com/p/_git/r/pullrequest/1") == "ado"
    assert hub_prs.host_of("https://gitlab.com/x") == ""


# --- Change lines ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("line", "kind", "author", "bot", "file", "excerpt"),
    [
        (
            "new comment by Jane Doe on /src/search.ts: One more thing",
            "comment",
            "Jane Doe",
            False,
            "/src/search.ts",
            "One more thing",
        ),
        (
            "new comment by renovate (bot): Rebased: v2",
            "comment",
            "renovate",
            True,
            None,
            "Rebased: v2",
        ),
        ("bob voted approved with suggestions", "vote", "bob", False, None, None),
        ("bob's vote (approved) was reset or dismissed", "vote", "bob", False, None, None),
        ("open -> merged", "status", None, False, None, None),
        ("build passed -> failed https://x/1", "check", None, False, None, None),
        ("build validation started -> running", "check", None, False, None, None),
        ("CI green (optional failed: lint)", "ci_green", None, False, None, None),
        ("CI failed", "check", None, False, None, None),
        ("merge conflicts with main", "conflict", None, False, None, None),
        ("something new pr-watch says", "status", None, False, None, None),
    ],
)
def test_pr_change_lines_become_changes(line, kind, author, bot, file, excerpt):
    change = hub_prs.pr_change(line)
    assert (change["kind"], change["author"], change["bot"], change["file"], change["excerpt"]) == (
        kind,
        author,
        bot,
        file,
        excerpt,
    )
    assert change["text"] == line


def test_third_party_text_is_kept_plain_and_short():
    line = "new comment by eve: " + "a‮b\x00c​ " + "x" * 600
    change = hub_prs.pr_change(line)
    assert "‮" not in change["text"] and "\x00" not in change["excerpt"]
    assert len(change["excerpt"]) == hub_prs.EXCERPT and change["excerpt"].endswith("…")
    assert len(change["text"]) == hub_prs.CHANGE_TEXT
    block = hub_prs.plain_lines("one\x00\x1b\t two\r\nthree‮ four" + "x" * 50, 30)
    assert block == "one  two\nthree\nfourxxxxxxxxxx…" and len(block) == 30


def test_issue_change_lines():
    comment = hub_prs.issue_change("new comment by erin (bot): still broken")
    assert (comment["kind"], comment["author"], comment["bot"]) == ("comment", "erin", True)
    assert hub_prs.issue_change("closed (not planned)")["kind"] == "status"
    assert hub_prs.issue_change("labeled bug")["kind"] == "status"


# --- Attention and tone ------------------------------------------------------------------


def _status_row(**fields):
    return {"conflicts": False, "parked": False, "ack": None, "reviewed": False, **fields}


HUMAN = [hub_prs.pr_change("new comment by jane: hi")]
BOT = [hub_prs.pr_change("new comment by renovate (bot): hi")]


@pytest.mark.parametrize(
    ("row", "code", "changes", "attention", "tone"),
    [
        (_status_row(), "ci_fix", [], True, "attention"),
        (_status_row(), "review", HUMAN, True, "attention"),
        (_status_row(), "review", BOT, False, "quiet"),
        (_status_row(conflicts=True), "review", [], True, "attention"),
        (_status_row(parked="2026-11-20T10:00Z"), "ci_fix", [], False, "quiet"),
        (_status_row(ack={"until": ""}), "ci_fix", [], False, "quiet"),
        (_status_row(reviewed=True), "changes_from_us", [], False, "quiet"),
        (_status_row(), "ci", [], False, "pending"),
        (_status_row(), "merge", [], False, "ok"),
        (_status_row(), "merge_first", [], False, "quiet"),
        (_status_row(), "merged", [], False, "quiet"),
        # A final PR is news, whatever changed on it.
        (_status_row(), "merged", HUMAN, False, "quiet"),
        (_status_row(conflicts=True), "abandoned", HUMAN, False, "quiet"),
    ],
)
def test_attention_and_tone(row, code, changes, attention, tone):
    assert hub_prs.needs_attention(row, code, changes, OWN) is attention
    assert hub_prs.pr_tone(row, code, attention) == tone


OWN = {"auto": "opened", "note": "opened by you"}
REPLY = [hub_prs.pr_change("new comment by jane on src/a.py: Fixed in 1a2b3c, thanks")]
NAMED = [hub_prs.pr_change("new comment by jane: @Sam could you look again?")]


@pytest.mark.parametrize(
    "theirs",
    [
        {"auto": "involved", "note": "involves you"},
        {"auto": "approved", "note": "approved by you"},
        {"note": hub_prs.REVIEW_NOTE},
    ],
)
@pytest.mark.parametrize(
    ("row", "code", "changes", "attention"),
    [
        # Its author's answer to the user's review is news, not something to do.
        (_status_row(), "review", REPLY, False),
        # Its failed CI, its conflicts and the changes asked of it are its author's.
        (_status_row(), "ci_fix", [], False),
        (_status_row(conflicts=True), "conflict_fix", [], False),
        (_status_row(), "changes_from_us", HUMAN, False),
        # A comment naming the user asks them.
        (_status_row(), "review", NAMED, True),
        (_status_row(ack={"until": ""}), "review", NAMED, False),
        (_status_row(), "merged", NAMED, False),
    ],
)
def test_someone_elses_pr_asks_the_user_only_by_name(theirs, row, code, changes, attention):
    assert hub_prs.needs_attention(row, code, changes, theirs, "sam") is attention
    assert hub_prs.attention_codes(theirs) == ()


def test_a_mention_is_the_login_alone():
    assert hub_prs.mentions("thanks @sam!", "Sam")
    assert hub_prs.mentions("@SAM: see above", "sam")
    assert not hub_prs.mentions("@samuel see above", "sam")
    assert not hub_prs.mentions("mail sam@example.com", "sam")
    assert not hub_prs.mentions("see acme/@sam-bot", "sam")
    assert not hub_prs.mentions("@sam", "")


def test_the_users_own_comment_or_vote_since_the_last_look_is_acting():
    before = {"comments": {"issue/1": {"author": "jane"}}, "votes": {"jane": "approved"}}
    own = {**before, "comments": {**before["comments"], "review/2": {"author": "Sam"}}}
    assert hub_prs.acted(before, own, "sam")
    assert hub_prs.acted(before, {**before, "votes": {**before["votes"], "sam": "approved"}}, "sam")
    assert not hub_prs.acted(before, {**before, "votes": {"jane": "changes requested"}}, "sam")
    assert not hub_prs.acted(own, own, "sam")
    assert not hub_prs.acted(before, own, "")


def test_the_users_own_votes_are_no_news():
    entry = {
        "url": "https://github.com/acme/widgets/pull/1",
        "seen": {"title": "t", "status": "open", "votes": {"sam": "changes requested"}},
    }
    now = {"status": "open", "votes": {"sam": "approved", "jane": "approved"}, "comments": {}}
    lines = hub_prs.changes(
        {**entry, "seen": {**entry["seen"], "comments": {}}}, now, {"sam"}, set()
    )
    assert [line.partition(": ")[2] for line in lines] == ["jane voted approved"]


def test_a_pr_can_be_merged_once_it_waits_for_the_merge_without_conflicts():
    assert hub_prs.can_merge(_status_row(), "merge")
    assert not hub_prs.can_merge(_status_row(conflicts=True), "merge")
    assert not hub_prs.can_merge(_status_row(), "review")


@pytest.mark.parametrize(
    ("status", "ack", "attention", "tone"),
    [
        ("failed", None, True, "attention"),
        ("failed", {"until": ""}, False, "quiet"),
        ("running", None, False, "pending"),
        ("queued", None, False, "pending"),
        ("partially succeeded", None, False, "ok"),
        ("canceled", None, False, "quiet"),
    ],
)
def test_run_attention_and_tone(status, ack, attention, tone):
    row = {"status": status, "ack": ack}
    assert hub_prs.build_needs_attention(row) is attention
    assert hub_prs.build_tone(row) == tone


def test_stamps():
    assert hub_prs.moment("2026-11-26T14:28Z") == datetime(2026, 11, 26, 14, 28, tzinfo=UTC)
    assert hub_prs.moment("2026-11-26T14:28:10") == datetime(2026, 11, 26, 14, 28, 10, tzinfo=UTC)
    assert (
        hub_prs.moment("") is None and hub_prs.moment("nope") is None and hub_prs.moment(3) is None
    )
    assert hub_prs.minute_stamp(NOW) == "2026-11-26T14:30Z"
    assert hub_prs.is_recent("2026-11-20T15:00Z", NOW) and not hub_prs.is_recent(
        "2026-11-19T14:00Z", NOW
    )


def test_only_plain_https_links_are_served():
    build = {
        "repo": "r",
        "pipeline": "p",
        "number": "1",
        "status": "failed",
        "queued": "",
        "ended": "",
    }
    assert hub_prs.is_build({**build, "url": "https://github.com/a/b/actions/runs/1"})
    assert not hub_prs.is_build({**build, "url": "javascript:alert(1)"})
    assert not hub_prs.is_build({**build, "url": "https://x/a b"})
    assert not hub_prs.is_record({"url": "http://github.com/a/b/pull/1", "seen": _seen()})
    assert hub_prs.is_record({"url": "https://github.com/a/b/pull/1", "seen": _seen()})
