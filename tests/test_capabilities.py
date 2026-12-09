import json
import pkgutil
import re
from pathlib import Path
from typing import Any

import lineup_agent
import lineup_agent.tools
from lineup_agent.autonomy import Autonomy
from lineup_agent.i18n import LANGUAGES
from lineup_agent.tools import ToolRegistry
from lineup_agent.tools.base import Tool
from lineup_agent.tools.capabilities import (
    DOMAINS,
    HELPERS,
    MAX_CHARS,
    MODULE_DOMAINS,
    WATCHERS,
    build_capability_tools,
    domain_key,
    first_sentence,
    module_of,
    overview,
)
from lineup_agent.tools.documents import build_document_tools
from lineup_agent.tools.general import build_general_tools
from lineup_agent.tools.long_results import PART_CHARS, build_long_result_tools
from lineup_agent.tools.pdf_forms import build_pdf_form_tools
from lineup_agent.tools.proposals import build_proposal_tools
from lineup_agent.tools.standing_approvals import build_standing_approval_tools

SRC = Path(lineup_agent.__file__).parent


def tool_from(module: str, name: str, description: str = "Does it. More words.") -> Tool:
    async def handler(_args: dict[str, Any], _ctx: Any) -> str:
        return ""

    handler.__module__ = f"lineup_agent.{module}"
    return Tool(name=name, description=description, input_schema={}, handler=handler)


def registry_of(*tools: Tool, language: str = "en") -> ToolRegistry:
    registry = ToolRegistry(list(tools))
    registry.extend(build_capability_tools(registry, language, "Nova"))
    return registry


async def ask(registry: ToolRegistry, ctx: Any, topic: str = "") -> dict[str, Any]:
    text = await registry.run("what_i_can_do", {"topic": topic} if topic else {}, ctx)
    assert isinstance(text, str) and '": ' not in text and '", "' not in text
    return json.loads(text)


def labels(result: dict[str, Any]) -> list[str]:
    return [d["label"] for d in result["domains"]]


def defines_tools(path: Path) -> bool:
    return path.exists() and re.search(r"\bTool\(", path.read_text()) is not None


def test_every_module_that_defines_tools_has_a_domain():
    modules = {f"tools.{m.name}" for m in pkgutil.iter_modules(lineup_agent.tools.__path__)}
    elsewhere = {f"{p.stem}" for p in SRC.glob("*.py") if defines_tools(p)}
    unlabeled = sorted(
        m for m in modules | elsewhere if m not in MODULE_DOMAINS and m not in HELPERS
    )
    assert unlabeled == [], f"Give these modules a domain in tools/capabilities.py: {unlabeled}"


def test_helpers_define_no_tool():
    defining = sorted(m for m in HELPERS if defines_tools(SRC / f"{m.replace('.', '/')}.py"))
    assert defining == [], f"These modules define tools now: give them a domain: {defining}"


def test_every_labeled_module_defines_tools():
    stale = sorted(
        m for m in MODULE_DOMAINS if not defines_tools(SRC / f"{m.replace('.', '/')}.py")
    )
    assert stale == [], f"No tool there any more: drop them from tools/capabilities.py: {stale}"
    assert MODULE_DOMAINS["tools.standing_approvals"] == "standing_approvals"


def test_every_domain_and_watcher_has_words_in_every_language():
    for language, s in LANGUAGES.items():
        assert set(s.capability_domains) == set(DOMAINS), language
        assert set(s.capability_watchers) == set(WATCHERS), language
        assert all(label and summary for label, summary in s.capability_domains.values())


def test_tools_are_grouped_by_the_module_their_handler_is_defined_in():
    registry = registry_of(
        tool_from("tools.mail", "get_recent_emails"),
        tool_from("tools.mail", "move_email"),
        tool_from("tools.weather", "get_wind_forecast"),
        tool_from("activity_alerts", "set_activity_alert"),
    )
    result = overview(registry, language="en", assistant="Nova")
    by_key = {d["key"]: d for d in result["domains"]}
    assert list(by_key) == ["outdoor", "mail", "assistant"]
    assert by_key["mail"]["label"] == "Mail"
    assert "drafts" in by_key["mail"]["summary"]
    assert "tools" not in by_key["mail"]
    assert by_key["assistant"]["label"] == "Nova itself"


def test_real_builders_land_in_labeled_domains(tmp_path):
    registry = ToolRegistry()
    registry.autonomy = autonomy = Autonomy(tmp_path / "standing-approvals.json")
    registry.autonomy_store = autonomy
    registry.extend(build_standing_approval_tools(autonomy))
    registry.extend(build_general_tools("UTC"))
    registry.extend(build_document_tools())
    registry.extend(build_pdf_form_tools())
    registry.extend(build_proposal_tools(registry))
    registry.extend(build_long_result_tools())
    registry.extend(build_capability_tools(registry))
    keys = {domain_key(module_of(tool)) for tool in registry.tools()}
    assert keys == {"assistant", "documents", "standing_approvals"}
    watchers = {w["label"] for w in overview(registry)["watchers"]}
    assert "Standing approvals" in watchers


def test_a_module_missing_from_the_table_falls_back_to_its_name():
    registry = registry_of(tool_from("tools.brand_new", "do_new_thing"))
    result = overview(registry)
    assert result["domains"][-1] == {"key": "brand_new", "label": "brand_new"}


def test_a_topic_gives_the_matching_domains_with_their_tools():
    registry = registry_of(
        tool_from("tools.mail", "read_email", "Read one email. Then more."),
        tool_from("tools.deliveries", "list_deliveries", "The parcels on their way.\nMore."),
    )
    result = overview(registry, "parcels")
    assert result["topic"] == "parcels"
    assert result["domains"] == [
        {
            "key": "parcels",
            "label": "Parcels",
            "summary": "the parcels you are waiting for",
            "tools": [{"name": "list_deliveries", "does": "The parcels on their way."}],
        }
    ]


def test_a_topic_matches_with_accents_ignored_by_key_and_in_the_users_language():
    registry = registry_of(
        tool_from("tools.weather", "get_wind_forecast"),
        tool_from("tools.mail", "move_email"),
        language="fr",
    )
    assert labels(overview(registry, "meteo", "fr")) == ["Météo et plein air"]
    assert labels(overview(registry, "MAIL", "fr")) == ["Mails"]
    assert labels(overview(registry, "tu sais gérer mes brouillons ?", "fr")) == ["Mails"]


def test_a_topic_no_domain_matches_says_so_and_gives_everything():
    registry = registry_of(tool_from("tools.mail", "move_email"))
    result = overview(registry, "fly a drone", assistant="Nova")
    assert "No domain matches" in result["note"]
    assert labels(result) == ["Mail", "Nova itself"]


def test_first_sentence():
    assert first_sentence("Read the PRs. Then more.") == "Read the PRs."
    assert first_sentence("No full stop") == "No full stop"
    assert first_sentence("e.g.\nWrap") == "e.g."
    assert len(first_sentence("x" * 500)) == 180


async def test_watchers_say_whether_each_runs(ctx):
    registry = registry_of(tool_from("tools.find_my", "find_my_devices"))
    registry.watching.update({"activity_alerts": True, "departure": True, "nightly_review": False})
    result = await ask(registry, ctx)
    watchers = {w["label"]: w for w in result["watchers"]}
    assert watchers["Activity alerts"]["on"] is True
    assert watchers["Leaving home"] == {
        "label": "Leaving home",
        "on": True,
        "does": "what is still open or on when you leave home or the car",
    }
    assert watchers["Nightly review"]["on"] is False


async def test_a_watcher_of_a_feature_never_set_up_is_not_listed(ctx):
    registry = registry_of()
    listed = {w["label"] for w in (await ask(registry, ctx))["watchers"]}
    assert "Standing approvals" not in listed
    assert "Email follow-ups" not in listed
    assert "Nightly review" in listed
    registry.autonomy_store = object()
    registry.followups = object()
    listed = {w["label"]: w for w in (await ask(registry, ctx))["watchers"]}
    # Switched off in the app, it is still set up: listed as off.
    assert listed["Standing approvals"]["on"] is False
    assert "Email follow-ups" in listed


def test_screens_are_named_only_with_the_app():
    registry = registry_of(tool_from("sentinel", "sentinel_status"))
    registry.followups = object()
    without = overview(registry, language="en", assistant="Nova")
    assert all("screen" not in d for d in without["domains"])
    assert all("screen" not in w for w in without["watchers"])
    found = overview(registry, language="fr", assistant="Nova", app=True)
    sentinel = next(d for d in found["domains"] if d["key"] == "sentinel")
    assert sentinel["screen"] == "Lineup : Réglages > Nova > Sentinelle"
    relances = next(w for w in found["watchers"] if w["label"] == "Relances de mails")
    assert relances["screen"] == "Lineup : Réglages > Nova > Relances"


def test_every_screen_names_a_domain_or_a_watcher_in_every_language():
    for language, s in LANGUAGES.items():
        assert set(s.capability_screens) <= set(DOMAINS) | set(WATCHERS), language
        assert set(s.capability_screens) == set(LANGUAGES["en"].capability_screens), language


async def test_a_topic_keeps_the_watchers_of_its_domains(ctx):
    registry = registry_of(tool_from("tools.standing_approvals", "list_standing_approvals"))
    registry.autonomy_store = object()
    registry.watching["standing_approvals"] = True
    result = await ask(registry, ctx, "standing approvals")
    assert [w["label"] for w in result["watchers"]] == ["Standing approvals"]


def full_registry() -> ToolRegistry:
    long = "Does a thing for the user, in many words that go on and on. " * 8
    tools = [
        tool_from(module, f"{module.replace('.', '_')}_{n}", long)
        for module in MODULE_DOMAINS
        for n in range(6)
    ]
    registry = registry_of(*tools)
    registry.watching.update(dict.fromkeys(WATCHERS, True))
    return registry


async def test_the_answer_stays_well_under_a_long_result_part(ctx):
    registry = full_registry()
    for topic in ("", "a", "e", "mail", "home"):
        text = await registry.run("what_i_can_do", {"topic": topic}, ctx)
        assert len(text) <= MAX_CHARS < PART_CHARS, topic


async def test_a_broad_topic_drops_the_detail_to_fit(ctx):
    result = await ask(full_registry(), ctx, "e")
    assert len(result["domains"]) > 10
    assert all("does" not in json.dumps(d) for d in result["domains"])


def test_the_tool_is_a_plain_read():
    tool = build_capability_tools(ToolRegistry())[0]
    assert not (
        tool.taints
        or tool.reads_web
        or tool.reads_pages
        or tool.needs_clean_turn
        or tool.needs_user_request
        or tool.proposable
        or tool.always_propose
    )


async def test_it_runs_in_a_tainted_request(ctx):
    ctx.tainted = True
    result = await ask(registry_of(), ctx)
    assert labels(result) == ["Nova itself"]
