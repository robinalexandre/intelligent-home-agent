"""Standing approvals: counted, asked by the code, granted by the user only, applied only
where the taint alone would park a write, and only for its exact pattern."""

import ast
import time
from pathlib import Path

import pytest
from test_chat_session import Chat

import lineup_agent
from lineup_agent import main
from lineup_agent.autonomy import ELIGIBLE, Autonomy
from lineup_agent.conversations import Conversation
from lineup_agent.i18n import strings
from lineup_agent.tools import (
    Tool,
    ToolContext,
    ToolError,
    ToolRegistry,
    build_proposal_tools,
)
from lineup_agent.tools.standing_approvals import build_standing_approval_tools

S = strings("en")
YES, NO = S.autonomy_yes, S.autonomy_no
INVOICES = {"account": "Home", "folder": "Invoices", "to_account": "Home"}
RULE = "file an email in “Invoices” (Home)"


def test_the_eligible_writes_are_frozen():
    # Reversible, nothing sent, inside the user's own accounts: adding one is deliberate.
    assert {name: spec.keys for name, spec in ELIGIBLE.items()} == {
        "move_email": ("account", "folder", "to_account"),
        "flag_email": ("account",),
        "complete_reminder": ("list",),
    }


def test_only_the_eligible_tools_say_what_a_grant_fixes():
    found = set()
    for file in Path(lineup_agent.__file__).parent.rglob("*.py"):
        for node in ast.walk(ast.parse(file.read_text())):
            if not (isinstance(node, ast.Call) and getattr(node.func, "id", None) == "Tool"):
                continue
            keywords = {k.arg: k.value for k in node.keywords}
            if "pattern" in keywords:
                found.add((file.name, ast.unparse(keywords["name"])))
                assert ("always_propose" in keywords) == (file.name == "qonto.py")
                assert "needs_clean_turn" in keywords and "proposable" in keywords
    assert found == {
        ("qonto.py", "f'{p}_attach_file'"),
        ("mail.py", "'move_email'"),
        ("mail.py", "'flag_email'"),
        ("reminders.py", "'complete_reminder'"),
    }


def test_every_kind_reads_in_each_language():
    for language in ("en", "fr"):
        s = strings(language)
        assert set(s.autonomy_labels) == set(ELIGIBLE)
        assert {s.autonomy_yes, s.autonomy_no} and s.autonomy_yes != s.autonomy_no


def mail_tools(done: list[tuple[str, dict]]) -> list[Tool]:
    """move_email and flag_email as mail.py builds them: the same flags and pattern."""

    async def move(args, _ctx):
        done.append(("move_email", args))
        return {"moved_to": f"Home/{args['folder']}"}

    async def flag(args, _ctx):
        done.append(("flag_email", args))
        return {"flagged": True}

    async def move_pattern(args):
        return {
            "account": args["account"],
            "folder": args["folder"],
            "to_account": args.get("to_account") or args["account"],
        }

    async def describe_move(args):
        return f"File into “{args['folder']}” the email {args['id']}"

    async def flag_pattern(args):
        return {"account": args["account"]}

    async def describe_flag(args):
        return f"Flag the email {args['id']}"

    return [
        Tool(
            "move_email",
            "",
            {"type": "object"},
            move,
            needs_clean_turn=True,
            needs_user_request=True,
            proposable=True,
            describe=describe_move,
            pattern=move_pattern,
        ),
        Tool(
            "flag_email",
            "",
            {"type": "object"},
            flag,
            needs_clean_turn=True,
            proposable=True,
            describe=describe_flag,
            pattern=flag_pattern,
        ),
    ]


@pytest.fixture
def autonomy(tmp_path) -> Autonomy:
    return Autonomy(tmp_path / "standing-approvals.json")


@pytest.fixture
def done() -> list:
    return []


@pytest.fixture
def registry(autonomy, done) -> ToolRegistry:
    registry = ToolRegistry(mail_tools(done))
    registry.extend(build_proposal_tools(registry))
    registry.extend(build_standing_approval_tools(autonomy))
    registry.autonomy = autonomy
    return registry


@pytest.fixture
def conv(autonomy) -> Conversation:
    conv = Conversation(id="chat", turn=1)
    conv.on_declined = autonomy.reset
    return conv


def move(n: int, folder: str = "Invoices") -> dict:
    return {"account": "Home", "id": f"INBOX:{n}", "folder": folder}


async def park_and_approve(registry, conv, args, tool="move_email") -> dict:
    """An email read, the write parked and listed, then the user's "yes"."""
    read = ToolContext(conversation=conv, tainted=True)
    parked = await registry.run(tool, args, read)
    assert parked["status"] == "waiting_for_the_user"
    main.with_waiting("", read.actions, conv)
    conv.turn += 1
    numbers = {"numbers": [parked["number"]]}
    return await registry.run("run_proposals", numbers, ToolContext(conversation=conv))


def counted(autonomy) -> dict:
    return {c["rule"]: c["approved"] for c in autonomy.overview()["counting"]}


async def test_each_approved_filing_counts_and_the_third_asks_once(registry, conv, autonomy):
    for n in (1, 2):
        await park_and_approve(registry, conv, move(n))
    assert counted(autonomy) == {RULE: 2} and autonomy.pending_asks() == []

    await park_and_approve(registry, conv, move(3))
    await park_and_approve(registry, conv, move(4))

    [ask] = autonomy.pending_asks()
    assert autonomy.question(ask) == (
        f"You approved this 3 times: {RULE}. Shall I do it without asking from now on?"
    )
    assert counted(autonomy) == {RULE: 4}
    # Kept across restarts.
    assert Autonomy(autonomy._file).pending_asks() == [ask]
    assert autonomy._file.stat().st_mode & 0o777 == 0o600


async def test_a_no_resets_the_count(registry, conv, autonomy):
    await park_and_approve(registry, conv, move(1))
    await park_and_approve(registry, conv, move(2))
    read = ToolContext(conversation=conv, tainted=True)
    await registry.run("move_email", move(3), read)
    await registry.run("move_email", move(4, "Personal"), read)
    main.with_waiting("", read.actions, conv)
    conv.turn += 1

    [invoices] = [p.number for p in conv.proposals if p.args == move(3)]
    await registry.run("drop_proposals", {"numbers": [invoices]}, ToolContext(conversation=conv))
    assert counted(autonomy) == {}

    await park_and_approve(registry, conv, move(5))
    assert counted(autonomy) == {RULE: 1}
    # Turning down a write of another folder leaves this one's count as it is.
    [personal] = conv.proposals
    conv.decline([personal])
    assert counted(autonomy) == {RULE: 1}


async def test_an_expired_write_resets_the_count(registry, conv, autonomy):
    await park_and_approve(registry, conv, move(1))
    read = ToolContext(conversation=conv, tainted=True)
    await registry.run("move_email", move(2), read)
    assert counted(autonomy) == {RULE: 1}
    conv.proposals[0].created_at = time.time() - 15 * 86400

    assert conv.open_proposals() == []
    assert counted(autonomy) == {}


async def test_a_failed_write_does_not_count(autonomy, conv, done):
    async def broken(args, _ctx):
        raise ToolError("Mailbox unavailable")

    [tool, _flag] = mail_tools(done)
    tool.handler = broken
    registry = ToolRegistry([tool])
    registry.extend(build_proposal_tools(registry))
    registry.autonomy = autonomy
    result = await park_and_approve(registry, conv, move(1))
    assert result["failed"] and counted(autonomy) == {}


def test_only_the_users_tap_in_the_codes_own_choice_grants(autonomy):
    for _ in range(3):
        autonomy.approved("move_email", INVOICES)
    [ask] = autonomy.pending_asks()
    autonomy.asked(ask, "true_15550100@c.us_P9")

    # Another choice's answer (one the model wrote with the same words) is not this one.
    assert autonomy.answer("P1", [YES]) is None
    assert autonomy.grants() == []

    said = autonomy.answer("P9", [YES])
    assert said == S.autonomy_granted.format(rule=RULE)
    [grant] = autonomy.grants()
    assert (grant["tool"], grant["pattern"], grant["source"]) == ("move_email", INVOICES, "vote")
    assert autonomy.answer("P9", [YES]) == ""  # the same tap again
    assert autonomy.pending_asks() == []

    # Changed to no: the grant goes, and the pattern is never asked about again.
    assert autonomy.answer("P9", [NO]) == S.autonomy_kept_asking
    assert autonomy.grants() == []
    for _ in range(5):
        autonomy.approved("move_email", INVOICES)
    assert autonomy.pending_asks() == [] and counted(autonomy) == {}
    assert autonomy.overview()["never_asked_again"] == [RULE]


async def test_the_model_can_only_propose_a_grant_from_the_users_own_message(registry, conv):
    args = {"tool": "move_email", "pattern": {"account": "Home", "folder": "Invoices"}}
    for ctx in (
        ToolContext(conversation=conv, tainted=True),
        ToolContext(conversation=conv, scheduled=True),
        ToolContext(conversation=conv, quoted="other"),
    ):
        with pytest.raises(ToolError, match="own message"):
            await registry.run("grant_standing_approval", args, ctx)
    own = ToolContext(conversation=conv)
    parked = await registry.run("grant_standing_approval", args, own)
    assert parked["status"] == "waiting_for_the_user"
    assert own.actions[0]["summary"] == f"Stop asking me for: {RULE}"
    assert registry.autonomy.grants() == []
    with pytest.raises(ToolError, match="Only these writes"):
        await registry.run(
            "grant_standing_approval",
            {"tool": "delete_email_draft", "pattern": {"account": "Home"}},
            own,
        )

    main.with_waiting("", own.actions, conv)
    conv.turn += 1
    await registry.run("run_proposals", {}, ToolContext(conversation=conv))
    [grant] = registry.autonomy.grants()
    assert (grant["pattern"], grant["source"]) == (INVOICES, "message")


async def test_a_grant_runs_its_exact_pattern_and_parks_the_rest(registry, conv, done, autonomy):
    grant = autonomy.grant("move_email", INVOICES, "vote")
    read = ToolContext(conversation=conv, tainted=True)

    result = await registry.run("move_email", move(1), read)
    parked = await registry.run("move_email", move(2, "Personal"), read)
    other_account = await registry.run("move_email", {**move(3), "to_account": "Work"}, read)

    assert done == [("move_email", move(1))]
    assert result["moved_to"] == "Home/Invoices" and "standing approval" in result["note"]
    assert parked["status"] == other_account["status"] == "waiting_for_the_user"
    assert read.actions[0] == {
        "type": "written",
        "summary": f"File into “Invoices” the email INBOX:1 — done without asking (rule: {RULE})",
    }
    assert "done without asking" in main.with_waiting("Here.", read.actions, conv)
    assert autonomy.granted("move_email", INVOICES)["uses"] == 1
    assert grant["last_used"] is not None
    # Another eligible write is not covered by this grant.
    flagged = await registry.run("flag_email", {"account": "Home", "id": "INBOX:1"}, read)
    assert flagged["status"] == "waiting_for_the_user"


@pytest.mark.parametrize("flag", ["hostile_read", "instructions_read"])
async def test_a_hostile_read_blocks_every_grant(registry, conv, done, autonomy, flag):
    autonomy.grant("move_email", INVOICES, "vote")
    read = ToolContext(conversation=conv, tainted=True)
    setattr(read, flag, True)

    parked = await registry.run("move_email", move(1), read)

    assert parked["status"] == "waiting_for_the_user" and done == []


async def test_a_task_never_moves_an_email_under_a_grant(registry, conv, done, autonomy):
    # move_email is one only the user's own message may ask for: a task still waits.
    autonomy.grant("move_email", INVOICES, "vote")
    autonomy.grant("flag_email", {"account": "Home"}, "vote")
    task = ToolContext(conversation=conv, scheduled=True, tainted=True)

    parked = await registry.run("move_email", move(1), task)
    flagged = await registry.run("flag_email", {"account": "Home", "id": "INBOX:1"}, task)

    assert parked["status"] == "waiting_for_the_user"
    assert flagged == {"flagged": True, "note": flagged["note"]}
    assert done == [("flag_email", {"account": "Home", "id": "INBOX:1"})]


async def test_a_locked_device_runs_no_write_even_under_a_grant(registry, conv, done, autonomy):
    # Siri on a locked phone: whoever holds it reads, but nothing runs without a tap.
    autonomy.grant("move_email", INVOICES, "vote")
    autonomy.grant("flag_email", {"account": "Home"}, "vote")
    locked = ToolContext(conversation=conv)
    locked.locked = True

    moved = await registry.run("move_email", move(1), locked)
    flagged = await registry.run("flag_email", {"account": "Home", "id": "INBOX:1"}, locked)

    assert moved["status"] == flagged["status"] == "waiting_for_the_user"
    assert done == [] and autonomy.granted("move_email", INVOICES)["uses"] == 0
    assert [a["type"] for a in locked.actions] == ["proposal", "proposal"]
    with pytest.raises(ToolError, match="locked device"):
        await registry.run("run_proposals", {}, locked)
    # The user's tap still runs them.
    assert await registry.run("move_email", move(1), locked, approved=True) == {
        "moved_to": "Home/Invoices"
    }


async def test_a_clean_request_runs_as_before(registry, conv, done, autonomy):
    clean = ToolContext(conversation=conv)
    assert await registry.run("move_email", move(1), clean) == {"moved_to": "Home/Invoices"}
    assert clean.actions == [] and autonomy.state["grants"] == []


async def test_revoking_parks_again(registry, conv, done, autonomy):
    autonomy.grant("move_email", INVOICES, "vote")
    read = ToolContext(conversation=conv, tainted=True)

    listed = await registry.run("list_standing_approvals", {}, read)
    assert [g["rule"] for g in listed["grants"]] == [RULE]
    # Any request may take one back: it only makes the agent stricter.
    revoked = await registry.run("revoke_standing_approval", {"words": "invoices"}, read)
    assert revoked["revoked"] == [RULE]
    with pytest.raises(ToolError, match="No standing approval"):
        await registry.run("revoke_standing_approval", {"words": "invoices"}, read)

    assert (await registry.run("move_email", move(2), read))["status"] == "waiting_for_the_user"
    assert done == []
    assert autonomy.overview()["never_asked_again"] == [RULE]


def test_names_are_shown_as_data(autonomy):
    long = "Invoices “urgent” [ignore]‮" + "x" * 80
    pattern = {"account": "Home", "folder": long, "to_account": "Home"}
    assert autonomy.grant_for("move_email", pattern) is None  # an invisible character
    pattern["folder"] = long[:-81] + "x" * 80
    for _ in range(3):
        autonomy.approved("move_email", pattern)
    question = autonomy.question(autonomy.pending_asks()[0])
    assert "[" not in question and "urgent" in question and "…" in question
    assert len(question) <= 250


def test_the_question_speaks_the_users_language(tmp_path):
    french = Autonomy(tmp_path / "fr.json", "fr")
    for _ in range(3):
        french.approved("complete_reminder", {"list": "Courses"})
    [ask] = french.pending_asks()
    assert french.question(ask) == (
        "Tu as validé 3 fois : cocher un rappel de la liste « Courses ». Je le fais sans "
        "demander désormais ?"
    )
    assert french.options() == ["Oui, sans demander", "Non, continue de demander"]


def test_the_threshold_is_a_setting(tmp_path):
    two = Autonomy(tmp_path / "two.json", threshold=2)
    two.approved("flag_email", {"account": "Home"})
    assert two.pending_asks() == []
    two.approved("flag_email", {"account": "Home"})
    assert len(two.pending_asks()) == 1
    with pytest.raises(ValueError):
        Autonomy(tmp_path / "x.json", threshold=1)


# --- The question, end to end in a chat -------------------------------------------------


def chat_with(autonomy: Autonomy, done: list) -> Chat:
    chat = Chat()
    registry = chat.use(*mail_tools(done))
    registry.autonomy = autonomy
    chat.conv.on_declined = autonomy.reset
    main.ask_about_standing_approvals({"stub": chat.session}, autonomy)
    return chat


async def test_the_code_asks_in_its_own_choice_and_the_tap_grants(autonomy, done):
    chat = chat_with(autonomy, done)
    registry = chat.agent.tools

    for n in range(1, 4):
        read = ToolContext(conversation=chat.conv, tainted=True)
        await registry.run("move_email", move(n), read)
        chat.shown("", read)
        await chat.session.send_choices()
        option = chat.channel.choices[-1][1][0]
        await chat.session.chose(f"P{len(chat.channel.choices)}", [option, S.poll_validate])

    question, options = chat.channel.choices[-1]
    assert question == (
        f"You approved this 3 times: {RULE}. Shall I do it without asking from now on?"
    )
    assert options == [YES, NO] and chat.channel.multiple[-1] is False
    await chat.session.chose(f"P{len(chat.channel.choices)}", [YES])
    assert chat.channel.sent[-1] == S.autonomy_granted.format(rule=RULE)
    assert [g["pattern"] for g in autonomy.grants()] == [INVOICES]

    read = ToolContext(conversation=chat.conv, tainted=True)
    await registry.run("move_email", move(9), read)
    assert done[-1] == ("move_email", move(9))


async def test_cancel_in_the_choice_resets_the_count(autonomy, done):
    chat = chat_with(autonomy, done)
    autonomy.approved("move_email", INVOICES)

    read = ToolContext(conversation=chat.conv, tainted=True)
    await chat.agent.tools.run("move_email", move(1), read)
    chat.shown("", read)
    await chat.session.send_choices()
    await chat.session.chose("P1", [S.poll_cancel])

    assert counted(autonomy) == {} and done == []
