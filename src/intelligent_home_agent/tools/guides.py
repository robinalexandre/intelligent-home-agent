"""The agent's side of the guides app (intelligent_home_agent.guides, docs/guides.md): it
writes workout programmes, recipes and step-by-step guides there, lists them, reads them
back to change them, notes the sessions the user tells about in the chat, and reads the
sessions logged to adjust the next ones."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from intelligent_home_agent.guides import (
    IMAGE_EXTENSIONS,
    GuideError,
    GuideStore,
    app_url,
    check_date,
    images_of,
    summary,
    validate_guide,
    validate_log,
)
from intelligent_home_agent.i18n import strings
from intelligent_home_agent.tools.base import Tool, ToolContext, ToolError

MAX_HISTORY = 50
# Two sessions of the same guide this close on the same day are taken for the same one.
SAME_SESSION_MINUTES = 120
_TIME = re.compile(r"^([01]?\d|2[0-3])[:h]([0-5]\d)$")
# The argument a write of the journal takes to add what looks like a session or a meal
# already there, once the user said it really is another one.
EVEN_IF_DONE = "even_if_done"
EVEN_IF_DONE_SCHEMA = {
    "type": "boolean",
    "description": "Only when the user, told what is already there, still wants it.",
}

EXERCISE_SCHEMA = {
    "type": "object",
    "properties": {
        "name": {"type": "string"},
        "reps": {
            "type": "string",
            "description": 'Repetitions, e.g. "12" or "10 each side". Give reps or duration.',
        },
        "duration": {"type": "integer", "description": "Seconds of work, counted down."},
        "load": {"type": "string", "description": 'e.g. "5 kg dumbbells", "bodyweight".'},
        "instructions": {"type": "string", "description": "Form cues, breathing, easier option."},
        "image": {
            "type": "string",
            "description": "File name of a kept image (draw_image, save_exercise_photos...).",
        },
        "rest": {
            "type": "integer",
            "description": "Seconds of rest after this one, instead of the circuit's.",
        },
    },
    "required": ["name"],
}
STEP_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "text": {"type": "string"},
        "timer": {"type": "integer", "description": "Seconds, when the step waits on a clock."},
        "timer_label": {"type": "string", "description": 'e.g. "Rice", "Chicken in the oven".'},
        "image": {"type": "string", "description": "File name of a kept image."},
    },
    "required": ["text"],
}
GUIDE_SCHEMA = {
    "type": "object",
    "properties": {
        "id": {
            "type": "string",
            "description": "Same id to replace a guide; left out, made from the title.",
        },
        "kind": {"type": "string", "enum": ["workout", "recipe", "guide"]},
        "title": {"type": "string"},
        "description": {"type": "string"},
        "equipment": {"type": "string", "description": "workout: what to have at hand."},
        "sessions": {
            "type": "array",
            "description": "workout: the sessions (e.g. session A, session B).",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "notes": {"type": "string"},
                    "circuits": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                                "rounds": {"type": "integer"},
                                "rest_between_exercises": {
                                    "type": "integer",
                                    "description": "Seconds.",
                                },
                                "rest_between_rounds": {
                                    "type": "integer",
                                    "description": "Seconds.",
                                },
                                "rest_after": {
                                    "type": "integer",
                                    "description": (
                                        "Seconds before the next circuit; default "
                                        "rest_between_rounds."
                                    ),
                                },
                                "notes": {"type": "string"},
                                "exercises": {"type": "array", "items": EXERCISE_SCHEMA},
                            },
                            "required": ["exercises"],
                        },
                    },
                },
                "required": ["circuits"],
            },
        },
        "servings": {"type": "string", "description": 'recipe: e.g. "4 servings".'},
        "duration_minutes": {"type": "integer"},
        "ingredients": {
            "type": "array",
            "description": "recipe (or a guide's material): ticked off in the app.",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "quantity": {"type": "string"},
                    "group": {"type": "string", "description": 'e.g. "Sauce", "Batch chicken".'},
                },
                "required": ["name"],
            },
        },
        "steps": {"type": "array", "description": "recipe or guide.", "items": STEP_SCHEMA},
    },
    "required": ["kind", "title"],
}


def _resolve_images(guide: dict[str, Any], store: GuideStore, ctx: ToolContext) -> None:
    """Swaps each image's kept file name for the copy the app serves; the app shows no
    image from elsewhere, so a web address is refused."""
    for part in images_of(guide):
        name = part.get("image")
        if not name:
            continue
        file = ctx.conversation.files.get(name)
        if file is None or file.mimetype not in IMAGE_EXTENSIONS:
            kept = [n for n, f in ctx.conversation.files.items() if f.mimetype in IMAGE_EXTENSIONS]
            raise ToolError(
                f"No kept image named {name!r}: give the file name of a kept PNG, JPEG, GIF "
                f"or WebP (draw_image, save_exercise_photos, a photo sent). Kept: {kept[:20]}"
            )
        part["image"] = store.keep_image(file.data, file.mimetype)


def _pick(items: list[dict[str, Any]], wanted: Any, what: str) -> int:
    """The index of the item named or numbered (from 1) as the user said it: the exact
    name, a name starting with it ("Circuit A" for "Circuit A - upper body"), or the only
    name holding it."""
    names = [str(item["name"]) for item in items]
    if isinstance(wanted, int) and not isinstance(wanted, bool):
        if 1 <= wanted <= len(items):
            return wanted - 1
    else:
        text = str(wanted or "").strip().casefold()
        if text.isdigit() and 1 <= int(text) <= len(items):
            return int(text) - 1
        folded = [n.casefold() for n in names]
        for test in (
            lambda n: n == text,
            lambda n: n.startswith(text),
            lambda n: n.endswith(f" {text}") or f" {text} " in f" {n} ",
            lambda n: text in n,
        ):
            found = [i for i, n in enumerate(folded) if text and test(n)]
            if len(found) == 1:
                return found[0]
    raise ToolError(f"No {what} {wanted!r}: give one of {names} (or its number from 1).")


def _when(day: str, time: Any, timezone: str) -> datetime:
    match = _TIME.match(str(time or "").strip())
    if not match:
        raise ToolError("time must be HH:MM, when the session started.")
    hours, minutes = int(match[1]), int(match[2])
    return datetime.fromisoformat(f"{day}T{hours:02d}:{minutes:02d}").replace(
        tzinfo=ZoneInfo(timezone)
    )


def chat_log(guide: dict[str, Any], args: dict[str, Any], timezone: str) -> dict[str, Any]:
    """A session the user told about, as the app logs one: started at the day and time
    given, each circuit's rounds done (none for a circuit left out of a list, all of them
    when there is no list), reps and loads from the plan unless said otherwise."""
    if guide["kind"] != "workout":
        raise ToolError(f"{guide['id']!r} is a {guide['kind']}, not a workout.")
    sessions = guide["sessions"]
    if args.get("session") in (None, "") and len(sessions) > 1:
        names = [s["name"] for s in sessions]
        raise ToolError(f"Which session? The guide has {names}.")
    session = sessions[_pick(sessions, args.get("session") or 1, "session")]
    try:
        day = check_date(args.get("date"))
    except GuideError as exc:
        raise ToolError(str(exc)) from exc
    start = _when(day, args.get("time"), timezone)
    minutes = args.get("duration_minutes")
    if minutes not in (None, "") and (
        isinstance(minutes, bool) or not isinstance(minutes, int | float) or not 0 < minutes <= 600
    ):
        raise ToolError("duration_minutes must be a number of minutes, at most 600.")

    told: dict[int, dict[str, Any]] = {}
    for given in args.get("circuits") or []:
        if not isinstance(given, dict):
            raise ToolError("Each circuit must be an object.")
        told[_pick(session["circuits"], given.get("circuit"), "circuit")] = given
    circuits = []
    for c, circuit in enumerate(session["circuits"]):
        given = told.get(c)
        rounds = circuit["rounds"] if not told else 0
        if given is not None:
            rounds = given.get("rounds_done")
            if isinstance(rounds, bool) or not isinstance(rounds, int) or rounds < 0:
                raise ToolError(f"{circuit['name']}: rounds_done must be a whole number.")
            if rounds > circuit["rounds"]:
                raise ToolError(f"{circuit['name']} has {circuit['rounds']} rounds planned.")
        exercises = [
            {
                "name": e["name"],
                "reps": e["reps"] or (f"{e['duration']} s" if e["duration"] else ""),
                "load": e["load"],
                "done": rounds > 0,
                "efforts": [],
            }
            for e in circuit["exercises"]
        ]
        for said in (given or {}).get("exercises") or []:
            if not isinstance(said, dict):
                raise ToolError("Each exercise must be an object.")
            exercise = exercises[_pick(exercises, said.get("name"), "exercise")]
            for field in ("reps", "load", "efforts"):
                if said.get(field) not in (None, ""):
                    exercise[field] = said[field]
        circuits.append(
            {
                "name": circuit["name"],
                "rounds_planned": circuit["rounds"],
                "rounds_done": rounds,
                "exercises": exercises,
            }
        )
    raw = {
        "source": "chat",
        "session": session["name"],
        "started_at": start.isoformat(),
        "finished_at": (start + timedelta(minutes=minutes)).isoformat() if minutes else "",
        "duration_seconds": round(minutes * 60) if minutes else None,
        "completed": all(c["rounds_done"] == c["rounds_planned"] for c in circuits),
        "feeling": args.get("feeling"),
        "notes": args.get("notes"),
        "circuits": circuits,
    }
    try:
        return validate_log(raw, guide)
    except GuideError as exc:
        raise ToolError(str(exc)) from exc


def _brief(log: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": log["id"],
        "guide": log.get("guide_title", ""),
        "session": log.get("session", ""),
        "day": log["day"],
        "time": log["time"],
        "duration_seconds": log.get("duration_seconds"),
        "rounds": {c["name"]: f"{c['rounds_done']}/{c['rounds_planned']}" for c in log["circuits"]},
        "feeling": log.get("feeling"),
        "notes": log.get("notes", ""),
    }


def build_guide_tools(
    store: GuideStore | None, public_url: str | None, language: str = "en"
) -> list[Tool]:
    """The guides app's tools; [] when it is off (GUIDES_ENABLED). public_url: the address
    the user's phone opens the agent at (GUIDES_URL or PUBLIC_URL)."""
    if store is None:
        return []
    s = strings(language)

    def link(guide_id: str | None = None) -> str:
        return app_url(public_url, store.token(), guide_id)

    def no_address() -> dict[str, str]:
        if public_url:
            return {}
        return {
            "address_note": "The links are paths only: GUIDES_URL (or PUBLIC_URL) is not set, "
            "so tell the user to open them at the address they reach the agent at."
        }

    async def save_guide(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        try:
            guide = validate_guide(args.get("guide"), language)
            _resolve_images(guide, store, ctx)
            replaced = store.save(guide)
        except GuideError as exc:
            raise ToolError(str(exc)) from exc
        return {
            "result": "updated" if replaced else "created",
            "id": guide["id"],
            "url": link(guide["id"]),
            **no_address(),
        }

    async def list_guides(_args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
        guides = sorted(
            store.guides().values(), key=lambda g: g.get("updated_at", ""), reverse=True
        )
        return {
            "app_url": link(),
            "guides": [{**summary(g), "url": link(g["id"])} for g in guides],
            **no_address(),
        }

    async def get_guide(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
        guide_id = str(args.get("id") or "")
        guide = store.get(guide_id)
        if guide is None:
            raise ToolError(f"No guide {guide_id!r}: see list_guides.")
        return {"guide": guide, "url": link(guide_id)}

    async def get_guide_history(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
        guide_id = str(args.get("id") or "") or None
        if guide_id and store.get(guide_id) is None:
            raise ToolError(f"No guide {guide_id!r}: see list_guides.")
        limit = args.get("limit") or 10
        if not isinstance(limit, int) or isinstance(limit, bool):
            limit = 10
        logs = store.logs(guide_id, max(1, min(limit, MAX_HISTORY)))
        return {"sessions": logs} if logs else {"sessions": [], "note": "Nothing logged yet."}

    def today() -> str:
        return datetime.now(ZoneInfo(store.timezone)).date().isoformat()

    def told_session(args: dict[str, Any]) -> dict[str, Any]:
        guide_id = str(args.get("guide") or "")
        guide = store.get(guide_id)
        if guide is None:
            workouts = [g["id"] for g in store.guides().values() if g["kind"] == "workout"]
            raise ToolError(f"No guide {guide_id!r}: give one of {workouts}.")
        return chat_log(guide, {**args, "date": args.get("date") or today()}, store.timezone)

    def already_logged(log: dict[str, Any]) -> dict[str, Any] | None:
        start = store.started(log)
        for other in store.logs(log["guide_id"], MAX_HISTORY):
            if abs(store.started(other) - start) <= timedelta(minutes=SAME_SESSION_MINUTES):
                return {
                    "status": "already_in_history",
                    "session": _brief(other),
                    "url": link() + f"#/log/{other['id']}",
                    "note": (
                        "This session is already in the history (logged in the app, or added "
                        "before): nothing added. The user completes it in the app (url). Only "
                        f"if it really is another session that day: {EVEN_IF_DONE}: true."
                    ),
                }
        return None

    async def add_workout_session(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
        log = told_session(args)
        if not args.get(EVEN_IF_DONE) and (found := already_logged(log)) is not None:
            return found
        saved = store.add_log(log)
        return {
            "result": "added",
            "session": _brief(saved),
            "url": link() + f"#/log/{saved['id']}",
        }

    def vet_guide(args: dict[str, Any], _ctx: ToolContext) -> None:
        try:
            validate_guide(args.get("guide"), language)
        except GuideError as exc:
            raise ToolError(str(exc)) from exc

    def vet_session(args: dict[str, Any], _ctx: ToolContext) -> None:
        told_session(args)

    async def describe_guide(args: dict[str, Any]) -> str:
        guide = args.get("guide") if isinstance(args.get("guide"), dict) else {}
        return s.guide_save_summary.format(title=" ".join(str(guide.get("title") or "").split()))

    async def describe_session(args: dict[str, Any]) -> str:
        guide = store.get(str(args.get("guide") or ""))
        return s.workout_session_summary.format(
            guide=guide["title"] if guide else str(args.get("guide") or ""),
            session=str(args.get("session") or "1"),
            day=str(args.get("date") or today()),
            time=str(args.get("time") or ""),
        )

    return [
        Tool(
            name="save_guide",
            description=(
                "Create or replace a guide in the user's guides app (an iPhone web app with "
                "timers): a workout programme (kind workout: sessions > circuits > exercises, "
                "with rounds and rests in seconds; each exercise has reps or a duration in "
                "seconds, and a load, cues and a kept image if useful), a recipe (kind "
                "recipe: ingredients ticked off, then steps one at a time, a step that waits "
                "on a clock gets a timer in seconds; several run at once for batch cooking) "
                "or any other step-by-step guide (kind guide, same shape as a recipe). To "
                "change one, get_guide it and save it whole with the same id. Returns the "
                "guide's link to give the user."
            ),
            input_schema={
                "type": "object",
                "properties": {"guide": GUIDE_SCHEMA},
                "required": ["guide"],
            },
            handler=save_guide,
            # Writes into the user's own app: after a read of others' content (a recipe
            # from a page), it waits for their go.
            needs_clean_turn=True,
            describe=describe_guide,
            vet=vet_guide,
        ),
        Tool(
            name="list_guides",
            description=(
                "The guides in the user's guides app (workouts, recipes, guides) with their "
                "links, and the app's own link (to add it to the iPhone's home screen)."
            ),
            input_schema={"type": "object", "properties": {}},
            handler=list_guides,
        ),
        Tool(
            name="get_guide",
            description="A guide of the guides app whole, to read it or change it.",
            input_schema={
                "type": "object",
                "properties": {"id": {"type": "string"}},
                "required": ["id"],
            },
            handler=get_guide,
        ),
        Tool(
            name="get_guide_history",
            description=(
                "The workout sessions in the user's history (the guides app), latest first: "
                "day and time done, time taken, rounds done of those planned, reps and loads "
                "actually done, how it was logged (source: timer in the app, later in the "
                "app, chat with add_workout_session), "
                "the whole session's feeling (1 very hard to 5 easy) and their notes. Each "
                "exercise also has its efforts: after each round, the effort felt (rpe, 1 to "
                "10: 1-2 very easy, 3-4 easy, 5-6 moderate, 7-8 hard, 9 very hard, 10 all "
                "out) and a short note ('strain', 'elbow pain'); a round skipped has "
                "none. Read it before writing or adjusting a programme, to make it progress."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "id": {"type": "string", "description": "One guide; left out, all."},
                    "limit": {"type": "integer", "description": "Default 10, at most 50."},
                },
            },
            handler=get_guide_history,
        ),
        Tool(
            name="add_workout_session",
            description=(
                "Note in the user's workout history (the guides app) a session they did and "
                "told about in the chat: the guide's id (list_guides), the session (its name "
                "or number; needed when the guide has several), the day (YYYY-MM-DD, default "
                "today) and the time it started (HH:MM), its length in minutes if known, and "
                "the rounds done of each circuit they mention (by name, 'Circuit A', or "
                "number): a circuit left out of the list counts as not done; no list at all "
                "means the whole session as planned. Reps and loads come from the plan; give "
                "an exercise's only when they said otherwise, and its efforts (round, rpe 1 "
                "to 10, short note) only when they gave them. The overall feeling (1 very "
                "hard to 5 easy) and notes in their words, if they said. A session of the "
                "same guide already there that day within two hours is not added again. "
                "Returns the session's link in the app, where they add or change how it felt."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "guide": {"type": "string", "description": "The workout guide's id."},
                    "session": {"type": "string", "description": "Its name, or number from 1."},
                    "date": {"type": "string", "description": "YYYY-MM-DD; default today."},
                    "time": {"type": "string", "description": "HH:MM, 24 h, when it started."},
                    "duration_minutes": {"type": "integer"},
                    "circuits": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "circuit": {
                                    "type": "string",
                                    "description": "Its name, or number from 1.",
                                },
                                "rounds_done": {"type": "integer"},
                                "exercises": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "properties": {
                                            "name": {"type": "string"},
                                            "reps": {"type": "string"},
                                            "load": {"type": "string"},
                                            "efforts": {
                                                "type": "array",
                                                "items": {
                                                    "type": "object",
                                                    "properties": {
                                                        "round": {"type": "integer"},
                                                        "rpe": {"type": "integer"},
                                                        "note": {"type": "string"},
                                                    },
                                                },
                                            },
                                        },
                                        "required": ["name"],
                                    },
                                },
                            },
                            "required": ["circuit", "rounds_done"],
                        },
                    },
                    "feeling": {"type": "integer", "description": "1 very hard to 5 easy."},
                    "notes": {"type": "string"},
                    EVEN_IF_DONE: EVEN_IF_DONE_SCHEMA,
                },
                "required": ["guide", "time"],
            },
            handler=add_workout_session,
            needs_clean_turn=True,
            describe=describe_session,
            vet=vet_session,
        ),
    ]
