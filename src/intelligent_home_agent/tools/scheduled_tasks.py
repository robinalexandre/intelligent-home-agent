"""The agent's own tools on the tasks it runs by itself (tasks.py, docs/tasks.md).

A task is one Markdown file of a folder (NoteFolder: the agent's disk, or a repository).
The agent only writes one in a request that read nothing else, so nothing it reads (an
email, a web page) can give it a task; changing or deleting one takes the user's own
message.

A task's ``jobs:`` line lets it start coding jobs by itself (tools/base.py, JobGrant). Only
the user sets it: in the file, or with allow_task_jobs, which always waits for their vote
and is refused in a task or after anything was read; schedule_task and
update_scheduled_task never write it.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from intelligent_home_agent.i18n import strings
from intelligent_home_agent.tools.assistant_notes import (
    NoteFolder,
    date_arg,
    front_matter,
    note_id,
    one_line,
    text_arg,
    with_body,
    with_field,
    without_field,
)
from intelligent_home_agent.tools.assistant_reminders import known_every, parse
from intelligent_home_agent.tools.base import (
    MAX_TASK_JOBS,
    OWN_REPOS,
    Tool,
    ToolContext,
    ToolError,
    describe_whole,
)

_TIMES = re.compile(r"^([01]\d|2[0-3]):[0-5]\d(\s*,\s*([01]\d|2[0-3]):[0-5]\d)*$")


def every_arg(args: dict[str, Any]) -> str:
    every = one_line(str(args.get("every") or "")).lower()
    if every and not known_every(every):
        raise ToolError(
            'every is "day", "weekday", week days ("monday, thursday"), "3 days" or "month".'
        )
    return every


def times_arg(args: dict[str, Any]) -> str:
    times = one_line(str(args.get("times") or ""))
    if times and not _TIMES.match(times):
        raise ToolError('times is one or several "HH:MM", e.g. "08:00, 14:00".')
    return times


def build_task_tools(
    folder: NoteFolder | None,
    timezone: str,
    language: str = "en",
    built_in: dict[str, str] | None = None,
    reaches: str = "a notification",
    owned: Callable[[], Awaitable[list[dict[str, Any]]]] | None = None,
    jobs: bool = False,
) -> list[Tool]:
    """``built_in``: the tasks that come from the settings (the briefing and the recap at
    their time), by file name: listed with the others, changed in the settings.
    ``reaches``: how a task's result reaches the user, for the model.
    ``jobs``: the coding jobs are on, so a task may be allowed to start them
    (allow_task_jobs), on the repositories ``owned`` lists."""
    if folder is None:
        return []
    s = strings(language)
    built_in = built_in or {}

    def now() -> datetime:
        return datetime.now(ZoneInfo(timezone))

    def task_name(args: dict[str, Any]) -> str:
        name = f"{note_id(args.get('id'), 'list_scheduled_tasks')}.md"
        return name

    async def stored(name: str) -> str:
        if name in built_in and name not in await folder.named_files():
            raise ToolError(
                f"{name.removesuffix('.md')} comes from the agent's settings "
                "(MORNING_BRIEFING_AT, EVENING_RECAP_AT): the user changes its time or turns "
                "it off there, or replaces it with a task file of the same name."
            )
        return await folder.text(name)

    async def schedule_task(args: dict[str, Any], _: ToolContext) -> dict[str, Any]:
        title, request = text_arg(args, "title"), text_arg(args, "request")
        stamp = now()
        text = front_matter(
            {
                "title": title,
                "on": date_arg(args, "at", required=True),
                "until": date_arg(args, "until"),
                "every": every_arg(args) or None,
                "times": times_arg(args) or None,
                "created": stamp.strftime("%Y-%m-%d %H:%M"),
            }
        )
        name = await folder.create(title, f"{text}\n{request}\n", f"{stamp:%Y-%m-%d}")
        return {"scheduled": name.removesuffix(".md")}

    async def list_scheduled_tasks(_args: dict[str, Any], _: ToolContext) -> dict[str, Any]:
        files = await folder.named_files()
        tasks = []
        for name, text in sorted(({**built_in, **files}).items()):
            meta, body = parse(text)
            task = {
                "id": name.removesuffix(".md"),
                "title": meta.get("title"),
                "at": meta.get("on"),
                "every": meta.get("every") or None,
                "times": meta.get("times") or None,
                "until": meta.get("until") or None,
                "jobs": meta.get("jobs") or None,
                "request": body,
            }
            if name not in files:
                task["from_settings"] = True
            tasks.append(task)
        return {"count": len(tasks), "tasks": tasks}

    async def update_scheduled_task(args: dict[str, Any], _: ToolContext) -> dict[str, Any]:
        name = task_name(args)
        changes = {
            "title": str(args.get("title") or "").strip(),
            "on": date_arg(args, "at"),
            "every": every_arg(args),
            "times": times_arg(args),
            "until": date_arg(args, "until"),
        }
        request = str(args.get("request") or "").strip()
        if not request and not any(changes.values()):
            raise ToolError(
                "Give at least one of title, at, every, times, until or request to change."
            )
        text = await stored(name)
        for key, value in changes.items():
            if value:
                text = with_field(text, key, one_line(value))
        if request:
            text = with_body(text, request)
        await folder.put(name, text)
        return {"updated": name.removesuffix(".md")}

    async def grant_repos(args: dict[str, Any]) -> list[str]:
        """The repositories asked for, each "own" or one of the user's, as GitHub spells it."""
        asked = [str(r).strip() for r in args.get("repos") or [] if str(r).strip()]
        if not asked:
            return []
        known = {r["repo"].casefold(): r["repo"] for r in await owned()} if owned else {}
        repos = []
        for repo in asked:
            if repo.casefold() == OWN_REPOS:
                repos.append(OWN_REPOS)
            elif repo.casefold() in known:
                repos.append(known[repo.casefold()])
            else:
                raise ToolError(f'{repo} is not one of the user\'s repositories (or "own").')
        return list(dict.fromkeys(repos))

    async def allow_task_jobs(args: dict[str, Any], _: ToolContext) -> dict[str, Any]:
        name = task_name(args)
        repos = await grant_repos(args)
        text = await stored(name)
        if not parse(text)[0]:
            raise ToolError(f"No scheduled task {args.get('id')}: see list_scheduled_tasks.")
        if repos:
            text = with_field(text, "jobs", ", ".join(repos))
        else:
            text = without_field(text, "jobs")
        await folder.put(name, text)
        return {
            "updated": name.removesuffix(".md"),
            "jobs": repos or None,
            "per_run": MAX_TASK_JOBS,
        }

    def own_message_only(_args: dict[str, Any], ctx: ToolContext) -> None:
        # Not even proposed from a task or after reading anything: only the user's own
        # message asks for it, and their vote grants it.
        if not ctx.approving and (ctx.scheduled or ctx.tainted or ctx.quoted):
            raise ToolError(
                "allow_task_jobs only follows the user's own message, before anything is read: "
                "tell them to ask for it in a new message."
            )

    async def describe_allow_jobs(args: dict[str, Any]) -> str:
        task = str(args.get("id") or "")
        try:
            title = parse(await folder.text(task_name(args)))[0].get("title")
        except ToolError:
            title = None
        label = s.note_label.format(title=title, id=task) if title else task
        repos = [str(r).strip() for r in args.get("repos") or [] if str(r).strip()]
        if not repos:
            return s.task_forbid_jobs_summary.format(label=label)
        where = ", ".join(s.task_all_repos if r.casefold() == OWN_REPOS else r for r in repos)
        return s.task_allow_jobs_summary.format(label=label, repos=where, limit=MAX_TASK_JOBS)

    async def delete_scheduled_task(args: dict[str, Any], _: ToolContext) -> dict[str, Any]:
        name = task_name(args)
        await stored(name)
        if not await folder.delete(name):
            raise ToolError(f"No scheduled task {args.get('id')}: see list_scheduled_tasks.")
        return {"deleted": name.removesuffix(".md")}

    async def describe_delete_task(args: dict[str, Any]) -> str:
        task = str(args.get("id") or "")
        try:
            title = parse(await folder.text(task_name(args)))[0].get("title")
        except ToolError:
            title = None
        label = s.note_label.format(title=title, id=task) if title else task
        return s.task_delete_summary.format(label=label)

    id_property = {"type": "string", "description": "The id list_scheduled_tasks gave."}
    every_property = {
        "type": "string",
        "description": 'To repeat: "day", "weekday", "monday, thursday", "3 days" or "month".',
    }
    allow_jobs = [
        Tool(
            name="allow_task_jobs",
            description=(
                "Let one of the scheduled tasks start coding jobs by itself, without the "
                'user\'s go at each run, on the repositories given ("own": all of '
                f"theirs), at most {MAX_TASK_JOBS} per run and only for what its own "
                "request asks; an empty repos takes the right back. Only when the user "
                "asks for it in their own words: it always waits for their go."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "id": {"type": "string", "description": "The id list_scheduled_tasks gave."},
                    "repos": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": (
                            '"owner/name" from list_repositories, or "own" for all of '
                            "the user's; empty to take the right back."
                        ),
                    },
                },
                "required": ["id", "repos"],
            },
            handler=allow_task_jobs,
            describe=describe_allow_jobs,
            vet=own_message_only,
            needs_clean_turn=True,
            needs_user_request=True,
            proposable=True,
            always_propose=True,
        )
    ]
    times_property = {
        "type": "string",
        "description": 'A repeating task, several times a day: "08:00, 14:00".',
    }
    return [
        Tool(
            name="schedule_task",
            description=(
                "Schedule something you will do by yourself later: a reminder to send at a "
                "time, a check, a piece of work. At `at` (within a minute) you get `request` "
                f"as if the user had just written it, and your reply reaches them as {reaches}. "
                "With `every`, it repeats at the time of `at` (or at each of `times`) until "
                "`until`, and stays silent when it has nothing new."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "One line, user's language."},
                    "at": {
                        "type": "string",
                        "description": 'When to start: "YYYY-MM-DD HH:MM" or "YYYY-MM-DD".',
                    },
                    "until": {
                        "type": "string",
                        "description": "Last day it may still start, if missed (optional).",
                    },
                    "every": every_property,
                    "times": times_property,
                    "request": {
                        "type": "string",
                        "description": (
                            "What to do then, written as the user's request, with every "
                            'detail needed (e.g. "Remind me to call the plumber about the '
                            'quote").'
                        ),
                    },
                },
                "required": ["title", "at", "request"],
            },
            handler=schedule_task,
            needs_clean_turn=True,
            describe=describe_whole(s.task_label),
            multiline_args=frozenset({"request"}),
        ),
        Tool(
            name="list_scheduled_tasks",
            description=(
                "The tasks you will run by yourself later, the user's and yours (briefing, "
                "recap, checks...): id, title, start, repeat days, last day and the request "
                "you get when it runs."
            ),
            input_schema={"type": "object", "properties": {}},
            handler=list_scheduled_tasks,
        ),
        Tool(
            name="update_scheduled_task",
            description=(
                "Change one of your scheduled tasks, by its id from list_scheduled_tasks, "
                "instead of scheduling a second one: only the fields given change. `request` "
                "replaces the whole text, so pass it whole with the change in it."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "id": id_property,
                    "title": {"type": "string"},
                    "at": {
                        "type": "string",
                        "description": 'New start, and time of day: "YYYY-MM-DD HH:MM".',
                    },
                    "every": every_property,
                    "times": times_property,
                    "until": {"type": "string", "description": "New last day."},
                    "request": {"type": "string", "description": "The new whole request."},
                },
                "required": ["id"],
            },
            handler=update_scheduled_task,
            needs_clean_turn=True,
            describe=describe_whole(s.task_update_label),
            multiline_args=frozenset({"request"}),
            needs_user_request=True,
        ),
        Tool(
            name="delete_scheduled_task",
            description=(
                "Delete one of your scheduled tasks for good, by its id from "
                "list_scheduled_tasks, only when the user asks to remove it. It always waits "
                "for their go: call it right away."
            ),
            input_schema={
                "type": "object",
                "properties": {"id": id_property},
                "required": ["id"],
            },
            handler=delete_scheduled_task,
            describe=describe_delete_task,
            needs_clean_turn=True,
            needs_user_request=True,
            proposable=True,
            always_propose=True,
        ),
        *(allow_jobs if jobs else []),
    ]
