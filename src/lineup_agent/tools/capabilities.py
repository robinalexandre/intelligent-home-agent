"""What the agent can do, written by the code from the tools really set up.

Each tool belongs to the domain of the module its handler is defined in (a service's
builder returns no tool when the service is not configured, so a domain without tools is
not there). DOMAINS names each domain's modules; its words for the user are in i18n.py
(``capability_domains``). WATCHERS are what runs by itself, on or off as the app started
it (ToolRegistry.watching), with their words in ``capability_watchers``.
"""

from __future__ import annotations

import functools
import json
import re
import unicodedata
from typing import Any

from lineup_agent.i18n import strings
from lineup_agent.tools.base import Tool, ToolContext, ToolRegistry
from lineup_agent.tools.long_results import PART_CHARS

# Where each domain's tools are defined, under lineup_agent (tools.mail,
# activity_alerts). Every key has its words in i18n.Strings.capability_domains.
DOMAINS: dict[str, tuple[str, ...]] = {
    "home": (
        "tools.home_assistant",
        "tools.hue",
        "tools.devialet",
        "tools.apple_media",
        "tools.android_tv",
        "tools.tv_navigator",
    ),
    "locks": ("tools.nuki",),
    "cameras": ("tools.netatmo", "tools.cameras"),
    "network": ("tools.router",),
    "sentinel": ("sentinel",),
    "pets": ("tools.petkit",),
    "car": ("tools.car",),
    "health": ("tools.withings", "tools.withings_health"),
    "sport": ("tools.workouts",),
    "location": ("tools.find_my",),
    "places": ("tools.location",),
    "outdoor": (
        "tools.weather",
        "tools.outdoor",
        "tools.live_wind",
        "tools.surf",
        "activity_alerts",
    ),
    "calendar": ("tools.calendar",),
    # The iCloud login redone from the chat comes with Reminders, which iCloud always brings.
    "reminders": ("tools.reminders", "icloud_web"),
    "notes": ("tools.apple_notes",),
    "drives": ("tools.drives", "drive_content"),
    "documents": ("tools.documents", "tools.pdf_forms", "tools.pdf_pages"),
    "mail": ("tools.mail", "tools.mail_send"),
    "follow_ups": ("followups",),
    "whatsapp": ("tools.whatsapp_chats",),
    "connectors": ("tools.connectors", "tools.qonto"),
    "parcels": ("tools.deliveries",),
    "travel": ("tools.travel",),
    "web": ("tools.web", "tools.web_pages", "tools.data_gouv"),
    "browser": ("tools.browser", "tools.vault_fill"),
    "investigations": ("tools.osint",),
    "calculations": ("tools.code_runner",),
    "images": ("tools.illustrations", "tools.generation"),
    "github": ("tools.github", "tools.repos", "tools.vulnerabilities"),
    "code": ("tools.jobs", "coder_sessions", "coder_approvals"),
    "tasks": (
        "tools.scheduled_tasks",
        "tools.assistant_notes",
        "tools.assistant_reminders",
        "tools.handoff_runs",
    ),
    "wake": ("tools.wake",),
    "hosting": ("tools.hosting",),
    "investments": ("tools.trade_republic",),
    "startups": ("tools.startups",),
    "memory": (
        "tools.memory",
        "tools.procedures",
        "tools.past_conversations",
        "tools.knowledge",
        "tools.turned_down",
        "tools.foresight",
    ),
    "standing_approvals": ("tools.standing_approvals",),
    "guides": ("tools.guides",),
    "meals": ("tools.meals",),
    "goals": ("tools.goals",),
    "projects": ("tools.projects",),
    "watches": ("watches",),
    "lineup": ("tools.hub_pairing",),
    "assistant": (
        "tools.general",
        "tools.proposals",
        "tools.long_results",
        "tools.capabilities",
        "tools.server_update",
    ),
}

# Modules under lineup_agent.tools that define no tool: helpers of the others.
HELPERS = frozenset(
    {
        "tools.adb",
        "tools.aqara",
        "tools.audi",
        "tools.base",
        "tools.calendar_google",
        "tools.calendar_microsoft",
        "tools.contacts",
        "tools.drive_trash",
        "tools.home_exit",
        "tools.likeness",
        "tools.livebox",
        "tools.mcp_client",
        "tools.memory_notes",
        "tools.place_names",
        "tools.ridexp",
        "tools.tunnel",
        "tools.unlock_codes",
        "tools.vpn",
    }
)

MODULE_DOMAINS = {module: key for key, modules in DOMAINS.items() for module in modules}

# What runs by itself, by its key in ToolRegistry.watching; the words are in
# i18n.Strings.capability_watchers.
WATCHERS = (
    "activity_alerts",
    "departure",
    "pet_alerts",
    "tasks",
    "nightly_review",
    "dreams",
    "foresight",
    "standing_approvals",
    "follow_ups",
    "mail_realtime",
    "sentinel",
    "watches",
    "handoff_wakes",
)

# A watcher of a feature that may never be set up, by the registry attribute that is None
# then: without it the watcher is not listed at all, rather than listed as off.
WATCHER_NEEDS = {
    "follow_ups": "followups",
    "watches": "watches",
    "mail_realtime": "mail_told",
    "standing_approvals": "autonomy_store",
}

MAX_DOES_CHARS = 180
# Well within one part of a long result, so the answer always comes whole.
MAX_CHARS = PART_CHARS * 2 // 3
# Words of a question that say nothing of its subject ("can you handle...").
FILLERS = frozenset(
    {
        "with",
        "what",
        "when",
        "how",
        "into",
        "about",
        "make",
        "could",
        "would",
        "your",
        "avec",
        "dans",
        "pour",
        "sans",
        "quand",
        "comment",
        "faire",
        "peux",
        "peut",
        "sais",
        "sait",
        "savoir",
        "tout",
        "quoi",
    }
)


def module_of(tool: Tool) -> str:
    """Where the tool's handler is defined, under lineup_agent (tools.mail)."""
    target: Any = tool.handler
    while isinstance(target, functools.partial):
        target = target.func
    target = getattr(target, "__func__", target)
    module = str(getattr(target, "__module__", "") or "")
    return module.removeprefix("lineup_agent.")


def domain_key(module: str) -> str:
    return MODULE_DOMAINS.get(module, module.rpartition(".")[2] or "other")


def first_sentence(text: str) -> str:
    text = " ".join(text.split())
    found = re.match(r"(.+?[.!?])(\s|$)", text)
    sentence = found.group(1) if found else text
    if len(sentence) > MAX_DOES_CHARS:
        sentence = sentence[: MAX_DOES_CHARS - 1].rstrip() + "…"
    return sentence


def _folded(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _matches(topic: str, *texts: str) -> bool:
    """The whole topic, or one of its words, in the texts; accents and case ignored."""
    if not topic:
        return False
    words = [topic, *(w for w in re.split(r"\W+", topic) if len(w) >= 4 and w not in FILLERS)]
    haystack = " ".join(f"{_folded(t)} {_folded(re.sub(r'[_.]', ' ', t))}" for t in texts)
    return any(w in haystack for w in words)


def overview(
    registry: ToolRegistry,
    topic: str = "",
    language: str = "en",
    assistant: str = "Assistant",
    app: bool = False,
) -> dict[str, Any]:
    """``app``: the Lineup app can be paired, so each domain and watcher it sets up names
    its screen there."""
    s = strings(language)
    words = {
        key: (label.format(name=assistant), summary)
        for key, (label, summary) in s.capability_domains.items()
    }
    words |= registry.domain_words
    screens = (
        {key: screen.format(name=assistant) for key, screen in s.capability_screens.items()}
        if app
        else {}
    )
    grouped: dict[str, list[Tool]] = {}
    modules: dict[str, set[str]] = {}
    for tool in registry.tools():
        module = module_of(tool)
        key = registry.tool_domains.get(tool.name) or domain_key(module)
        grouped.setdefault(key, []).append(tool)
        modules.setdefault(key, set()).add(module)
    order = [k for k in DOMAINS if k in grouped] + sorted(k for k in grouped if k not in DOMAINS)
    wanted = _folded(" ".join(topic.split()))

    def entry(key: str, detail: str = "") -> dict[str, Any]:
        label, summary = words.get(key, (key, ""))
        item: dict[str, Any] = {"key": key, "label": label}
        if summary:
            item["summary"] = summary
        if key in screens:
            item["screen"] = screens[key]
        if detail == "names":
            item["tools"] = [t.name for t in grouped[key]]
        elif detail:
            item["tools"] = [
                {"name": t.name, "does": first_sentence(t.description)} for t in grouped[key]
            ]
        return item

    def matching(key: str) -> bool:
        return _matches(wanted, key, *modules[key], *words.get(key, ()))

    watcher_words = {key: s.capability_watchers[key] for key in WATCHERS}
    watcher_words |= registry.watcher_words
    watchers = [
        (
            key,
            {
                "label": label,
                "on": bool(registry.watching.get(key, False)),
                "does": does,
                **({"screen": screens[key]} if key in screens else {}),
            },
        )
        for key, (label, does) in watcher_words.items()
        if key not in WATCHER_NEEDS or getattr(registry, WATCHER_NEEDS[key], None) is not None
    ]
    everything = {"domains": [entry(k) for k in order], "watchers": [w for _, w in watchers]}
    if not wanted:
        return everything
    found = [k for k in order if matching(k)]
    if not found:
        return {
            "topic": topic,
            "note": (
                "No domain matches this topic: no tool set up does it, as far as their domains "
                "say. Here is everything, to answer from."
            ),
            **everything,
        }
    shown = [w for key, w in watchers if key in found or _matches(wanted, key, w["label"])]
    # A broad topic matches many domains: their tools' names, then only the domains.
    for detail in ("full", "names", ""):
        result = {"topic": topic, "domains": [entry(k, detail) for k in found], "watchers": shown}
        if len(compact(result)) <= MAX_CHARS:
            return result
    result["note"] = "A broad topic: ask again with a narrower one for each tool."
    return result


def compact(result: dict[str, Any]) -> str:
    return json.dumps(result, ensure_ascii=False, separators=(",", ":"))


def build_capability_tools(
    registry: ToolRegistry, language: str = "en", assistant: str = "Assistant", app: bool = False
) -> list[Tool]:
    async def what_i_can_do(args: dict[str, Any], _: ToolContext) -> str:
        topic = str(args.get("topic") or "").strip()
        return compact(overview(registry, topic, language, assistant, app))

    return [
        Tool(
            name="what_i_can_do",
            description=(
                "What you can do, written by the code from the tools really set up now: your "
                "domains with a one-line summary, and what runs by itself with whether each "
                "is on; where one is set up in the Lineup app, its screen. Call it first when "
                "the user asks what you can do, what's new, whether you can do something, or "
                "how to set something up. With topic, only the matching domains, with each "
                "tool's name and what it does."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "topic": {
                        "type": "string",
                        "description": 'Optional: a domain or a subject ("wind", "mail").',
                    }
                },
            },
            handler=what_i_can_do,
        )
    ]
