"""Jobs the agent hands to a coding subagent that works on its own.

A job is a coding session the user starts by asking the agent: a fix, a feature, a pull
request on one of their GitHub repositories. Off until configured (docs/jobs.md). Two
runners exist: the ``coder`` container next to the agent (compose/coder.yml), where Claude
Code through the Agent SDK works on the user's Claude subscription, or Codex on their
ChatGPT plan with JOBS_ENGINE=codex (lineup_agent.jobs_claude_code speaks to either); or a
Managed Agents session, where Anthropic
runs the agent loop and a sandbox, billed to the API (lineup_agent.jobs_managed).
Another coding agent is one more class with the same small protocol (``Backend``): start
a session, send it a message, interrupt it, and follow its events, reduced here to what
the coder said and when it stopped.

A request is never blocked by a job: ``start`` returns as soon as the session exists, and
a background task follows the session and reports each time the coder stops, with the pull
request's address once it has one, through whatever ``report`` is (main.report_job: the
channel the agent's own reports leave by, deliver.py). The user answers it through the agent
(``ask``), which queues their message in the session, and the same task brings the reply.

A stop is told apart by what the coder said, so the user hears only what they need: a
question for them, the final report (with the pull request's address), the answer to
their follow-up. A turn that ends with nothing said, or with neither a report nor a
question ("I'll wait for the CI"), is not reported: the coder is sent back to work, a
bounded number of times, as its session lives only while a turn runs and nothing else would
wake it. While a job runs the user hears nothing of its steps, unless ``progress_updates``.

Jobs are kept on the data volume, so a restart picks up the sessions still open. Nobody
watches a run: a runner that pauses for an approval refuses it and tells the coder to
explain what it needs instead.

The agent picks the coder's model per job from the request's complexity: the cheapest for
the simplest tasks, the usual one for almost everything, the strongest when it is really
complex (``MODELS`` by default, the JOBS_MODEL_* settings).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
import secrets
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import asdict, dataclass, fields
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from lineup_agent.job_reports import MAX_CHARS as MAX_REPORT_CHARS
from lineup_agent.job_reports import ReportWriter, clip, last_message
from lineup_agent.progress import Run, Tracker
from lineup_agent.tools.base import ToolError

log = logging.getLogger(__name__)

RUNNING, IDLE, DONE, FAILED, STOPPED = "running", "idle", "done", "failed", "stopped"
OPEN = frozenset({RUNNING, IDLE})
SIMPLE, NORMAL, COMPLEX = "simple", "normal", "complex"
MODELS = {SIMPLE: "claude-sonnet-5-5", NORMAL: "claude-opus-5-5", COMPLEX: "claude-fable-5-1"}
# Until the tracker has timed some: how long a job runs before its first report.
JOB_SECONDS = {SIMPLE: 10 * 60, NORMAL: 25 * 60, COMPLEX: 45 * 60, "follow_up": 10 * 60}
PR_URL = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+")
REVIEW_URL = re.compile(PR_URL.pattern + r"#pullrequestreview-\d+")
# Why the coder stopped, from what it said: it asks the user, it answers their follow-up, it
# reports its work (a pull request), it stopped without a report or a question, it said
# nothing at all.
QUESTION, REPLY, REPORT, UNFINISHED, SILENT = "question", "reply", "report", "unfinished", "silent"
# The stops that are not the user's business: the coder is sent back to work instead.
NUDGED = frozenset({UNFINISHED, SILENT})
MAX_NUDGES = 2
RECONNECT_SECONDS = 15
# What the user gets when the runner no longer knows the session (its state was lost, or
# the job was started by the other runner): the job is closed rather than polled forever.
# main passes it in the user's language (i18n.job_gone).
GONE = "⚠️ The runner no longer knows this session: job closed. Start it again if needed."
# What the coder gets when it pauses for an approval nobody is there to give.
DENIED = (
    "Not approved: nobody watches this run. Find another way, or stop and tell the user "
    "exactly what you need and why."
)
# What the coder gets when its turn ended with nothing the user can act on.
NUDGES = {
    SILENT: "Your last turn ended without a word, so nothing happened since: ",
    UNFINISHED: (
        "Your last turn ended without a final report or a question for the user, so nothing "
        "happened since: "
    ),
}
NUDGE = """{why}nobody answers a turn like that. Your session lives only while a turn runs:
a background command, a scheduled wakeup or a monitor dies with the turn, and nothing wakes
you up again. Go on with the work now. To wait for something outside (a CI run, a deploy),
wait in the foreground, in a command with a time limit, then continue. When the work is
done, give the final report: the pull request's URL, what you did, how you checked it. When
you are really blocked, ask the user one precise question."""
BRIEF = """You work for {user}, through their assistant {assistant}, which relays this
chat. Nobody watches the run live: work on your own and stop only when you are done or
really blocked, then say in a few lines what you did, how you checked it and what is left.
{user} reads {language}: write your messages to them, your final report above all, in
{language}, the outcome first (the pull request's URL, or a review's verdict), then what
they have to do.
{repo_lines}The user's request:

{request}"""
REPO_LINES = """The repository {repo} is cloned at {path}{branch}; git push on it is already
authenticated, and so is the GitHub API through the GH_TOKEN environment variable (gh, or
curl -H "Authorization: Bearer $GH_TOKEN" https://api.github.com/repos/{repo}/pulls) to
open the pull request. Commit as {git_name} <{git_email}>.
"""
RUBRIC = """# Pull request rubric
- A branch was pushed to {repo} and a pull request opened against its default branch;
  the final message gives the pull request's URL.
- The change does what the request asks, nothing more, and nothing it asked is missing.
- The tests and linters the repository defines pass on the branch; new behaviour has tests.
- Branch name, commit messages, the pull request description and the language of what is
  written follow the repository's own conventions (CLAUDE.md, AGENTS.md, CONTRIBUTING).
- The diff holds no secret, token or key.
- The final message says what was done, how it was verified, and anything left open.
"""
# What a job that changes nothing is graded on: a report, or one review posted on a PR.
REPORT_RUBRIC = """# Report rubric
- Nothing was committed, pushed or opened on {repo}: no branch, no pull request.
- The final message answers the request: what was found, where (files and lines), and how
  it was checked.
- The final message holds no secret, token or key.
"""
REVIEW_RUBRIC = """# Review rubric
- Nothing was committed or pushed to {repo} and no pull request was opened.
- Exactly one review was posted on the pull request named in the request: when there were
  blocker or major problems, a review requesting changes with one comment per problem at its
  exact line (an overall comment only for what belongs to no line); when there were none, an
  approval. Minor points and nits were left out.
- The final message gives the verdict, the problems posted (or none) and the review's URL.
- Nothing posted or said holds a secret, token or key.
"""


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class SessionGone(ToolError):
    """The backend has no such session any more."""


@dataclass
class Event:
    """What a runner's events boil down to for the chat.

    ``said``: the coder wrote ``text``. ``stopped``: the coder stopped and waits (``status``
    IDLE, or FAILED when the run can't go on); ``ended``: the session is over for good
    (DONE). ``at`` is the runner's time of the event, so a restart reports only newer stops.
    """

    kind: str
    text: str = ""
    status: str = IDLE
    at: str = ""


class Backend(Protocol):
    """A way to run a coding session; one class per runner."""

    async def start(
        self,
        job_id: str,
        title: str,
        brief: str,
        rubric: str,
        repo: str,
        branch: str,
        model: str,
    ) -> str:
        """Start a session on ``brief`` and return its id. ``rubric`` says what done is for
        a repository job ("" without one); ``repo`` is "owner/name", "" for none; ``model``
        is the coder's model, when the runner lets a session choose it."""
        ...

    async def send(self, session: str, text: str) -> None: ...

    async def interrupt(self, session: str) -> None: ...

    async def cleanup(self, session: str) -> None:
        """The job is closed: what its runner keeps of it on disk and can rebuild (its
        dependencies, builds, caches) may go."""
        ...

    def follow(self, session: str) -> AsyncIterator[Event]:
        """The session's events from the start, deduplicated by the backend, until the
        connection ends; the runner reconnects while the job is open. Raises SessionGone
        when the backend has no such session."""
        ...

    def console_url(self, session: str) -> str: ...


@dataclass
class Job:
    id: str
    title: str
    request: str
    session_id: str
    repo: str = ""
    status: str = RUNNING
    model: str = ""
    created_at: str = ""
    updated_at: str = ""
    # The last thing the coder said when it stopped, and the pull request once it has one.
    report: str = ""
    pr_url: str = ""
    # The pull request review its last message links to: "" when it names none.
    review_url: str = ""
    # The runner's time of the last stop reported, so a restart reports only newer ones.
    reported_at: str = ""
    # The user asked to stop it: the next stop closes it.
    closing: bool = False
    # Started by the code, not the user (the nightly review): nobody waits for it, so its
    # first stop ends it.
    quiet: bool = False
    # Why it last stopped (QUESTION, REPLY, REPORT, UNFINISHED, SILENT), for the user's line.
    stop: str = ""
    # The user wrote to it since its last stop: the next stop answers them.
    asked: bool = False
    # How many times it was sent back to work since its last stop worth reporting.
    nudges: int = 0

    def summary(self) -> dict[str, Any]:
        return {
            "job": self.id,
            "title": self.title,
            "repo": self.repo or None,
            "status": self.status,
            "stopped_on": self.stop or None,
            "model": self.model or None,
            "pull_request": self.pr_url or None,
            "last_report": self.report or None,
            "updated_at": self.updated_at,
        }


STOP_MEANINGS = {
    QUESTION: "a question for the user",
    REPLY: "its answer to the user's follow-up",
    REPORT: "its final report",
    UNFINISHED: "it stopped without a report or a question",
    SILENT: "it stopped without a word",
}


def asks_user(text: str) -> bool:
    """The coder's last words hold a question: its last paragraph asks something."""
    paragraphs = [p for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    return bool(paragraphs) and "?" in paragraphs[-1]


def stop_kind(text: str, job: Job) -> str:
    """Why the coder stopped, from what it said since its last stop."""
    if not text:
        return SILENT
    if asks_user(text):
        return QUESTION
    if job.asked:
        return REPLY
    if job.pr_url:
        return REPORT
    return UNFINISHED


class JobStore:
    def __init__(self, file: Path) -> None:
        self._file = file

    def all(self) -> list[Job]:
        try:
            data = json.loads(self._file.read_text())
        except (OSError, ValueError):
            return []
        known = {f.name for f in fields(Job)}
        return [Job(**{k: v for k, v in item.items() if k in known}) for item in data]

    def get(self, job_id: str) -> Job | None:
        return next((j for j in self.all() if j.id == job_id), None)

    def put(self, job: Job) -> None:
        job.updated_at = now()
        jobs = [j for j in self.all() if j.id != job.id] + [job]
        self._file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._file.with_name(self._file.name + ".tmp")
        tmp.write_text(json.dumps([asdict(j) for j in jobs], ensure_ascii=False))
        os.chmod(tmp, 0o600)
        tmp.replace(self._file)


Reporter = Callable[[Job, str], Awaitable[None]]
StopListener = Callable[[Job], Awaitable[None]]


class JobRunner:
    def __init__(
        self,
        backend: Backend,
        store: JobStore,
        *,
        report: Reporter,
        # Where the backend clones a repository, with {job} and {name} (the repo's name).
        repo_path: str = "/workspace/{name}",
        git_name: str = "",
        git_email: str = "",
        user_name: str = "the user",
        assistant_name: str = "the assistant",
        gone: str = GONE,
        label: str = "Job {id}",
        models: dict[str, str] | None = None,
        reconnect_seconds: float = RECONNECT_SECONDS,
        tracker: Tracker | None = None,
        writer: ReportWriter | None = None,
        progress_updates: bool = False,
        language: str = "English",
    ) -> None:
        self._backend = backend
        self._language = language
        # Off: a job is timed for its estimate, but the user hears only its stops.
        self._progress_updates = progress_updates
        # Rewrites what the coder said into the report the user reads; without one, the
        # coder's last message is the report.
        self._writer = writer
        self._tracker = tracker
        # The tracker's run of each job the user waits for, and what its coder last said.
        self._runs: dict[str, Run] = {}
        self._last_said: dict[str, str] = {}
        self._store = store
        # The followed repositories (followed_repos), once the dev activity has them: a job
        # runs only on a repository followed with coding jobs allowed.
        self.followed: Any = None
        self._report = report
        self._gone = gone
        self._label = label
        self._repo_path = repo_path
        self._models = MODELS | (models or {})
        self._git_name = git_name
        self._git_email = git_email
        self._user = user_name
        self._assistant = assistant_name
        self._reconnect_seconds = reconnect_seconds
        self._tasks: dict[str, asyncio.Task] = {}
        self._cleanups: set[asyncio.Task] = set()
        # The jobs being followed: one object each, shared by the follower and the tools.
        self._live: dict[str, Job] = {}
        self._stop_listeners: list[StopListener] = []

    def on_stop(self, listener: StopListener) -> None:
        """``listener`` hears each stop reported, after the report went out."""
        self._stop_listeners.append(listener)

    def attach(
        self,
        report: Reporter | None = None,
        tracker: Tracker | None = None,
        writer: ReportWriter | None = None,
    ) -> None:
        """Where the reports go, who tells the news on the way and who rewrites the reports,
        once the app is up: the tools are built before it."""
        if report is not None:
            self._report = report
        if tracker is not None:
            self._tracker = tracker
        if writer is not None:
            self._writer = writer

    def console_url(self, job: Job) -> str:
        return self._backend.console_url(job.session_id)

    def list(self) -> list[Job]:
        jobs = [self._live.get(j.id, j) for j in self._store.all()]
        return sorted(jobs, key=lambda j: j.created_at, reverse=True)

    def get(self, job_id: str) -> Job:
        job_id = job_id.strip().lstrip("#")
        job = self._live.get(job_id) or self._store.get(job_id)
        if job is None:
            raise ToolError(f"No job {job_id}: list_jobs gives the ones there are.")
        return job

    def brief(self, job_id: str, request: str, repo: str, branch: str) -> str:
        repo_lines = ""
        if repo:
            repo_lines = REPO_LINES.format(
                repo=repo,
                path=self._repo_path.format(job=job_id, name=repo.rsplit("/", 1)[-1]),
                branch=f" (branch {branch})" if branch else "",
                git_name=self._git_name or self._user,
                git_email=self._git_email or "",
            )
        return BRIEF.format(
            user=self._user,
            assistant=self._assistant,
            language=self._language,
            repo_lines=repo_lines,
            request=request,
        )

    def model_for(self, complexity: str) -> str:
        try:
            return self._models[complexity or NORMAL]
        except KeyError:
            raise ToolError(f"complexity must be one of {', '.join(MODELS)}.") from None

    async def start(
        self,
        title: str,
        request: str,
        repo: str = "",
        branch: str = "",
        complexity: str = NORMAL,
        *,
        quiet: bool = False,
        announce: bool = False,
        rubric: str | None = None,
        followed_for: str = "jobs",
    ) -> Job:
        """``rubric`` is a template on ``{repo}``; the pull request rubric by default."""
        followed = self.followed
        if repo and followed is not None and not followed.allows_github(repo, followed_for):
            raise ToolError(
                f"Coding jobs are not allowed on {repo}: the user allows them in Lineup's "
                "followed repositories."
            )
        job_id = secrets.token_hex(2)
        rubric = (rubric or RUBRIC).format(repo=repo) if repo else ""
        model = self.model_for(complexity)
        session = await self._backend.start(
            job_id,
            title[:200],
            self.brief(job_id, request, repo, branch),
            rubric,
            repo,
            branch,
            model,
        )
        job = Job(job_id, title, request, session, repo, model=model, created_at=now(), quiet=quiet)
        self._store.put(job)
        if announce and not quiet:
            self._track(job, f"job_{complexity or NORMAL}", JOB_SECONDS[complexity or NORMAL])
        self._follow_in_background(job)
        return job

    def _track(self, job: Job, kind: str, default: float) -> None:
        if self._tracker is None:
            return
        if old := self._runs.pop(job.id, None):
            old.end(ok=False)

        def said() -> str:
            last = " ".join(self._last_said.get(job.id, "").split())
            return f'"{last[:70]}{"…" if len(last) > 70 else ""}"' if last else ""

        self._runs[job.id] = self._tracker.begin(
            kind,
            self._label.format(id=job.id),
            default,
            said,
            silent=not self._progress_updates,
        )

    def estimate_minutes(self, job: Job) -> int | None:
        run = self._runs.get(job.id)
        return run.estimate_minutes if run else None

    async def ask(self, job_id: str, text: str, *, announce: bool = False) -> Job:
        job = self.get(job_id)
        if job.status not in OPEN:
            raise ToolError(f"Job {job.id} is {job.status}: start a new one.")
        await self._backend.send(job.session_id, text)
        job.status = RUNNING
        job.asked = True
        job.nudges = 0
        self._store.put(job)
        if announce:
            self._track(job, "job_follow_up", JOB_SECONDS["follow_up"])
        if job.id not in self._tasks:
            self._follow_in_background(job)
        return job

    async def stop(self, job_id: str) -> Job:
        job = self.get(job_id)
        if job.status not in OPEN:
            return job
        if job.status == RUNNING:
            job.closing = True
            self._store.put(job)
            await self._backend.interrupt(job.session_id)
            return job
        self._close(job, STOPPED)
        return job

    async def resume(self) -> None:
        """After a restart, follow again every session still open."""
        for job in self._store.all():
            if job.status in OPEN:
                self._follow_in_background(job)

    async def aclose(self) -> None:
        for task in list(self._tasks.values()):
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        if self._cleanups:
            await asyncio.gather(*self._cleanups, return_exceptions=True)

    def _follow_in_background(self, job: Job) -> None:
        self._live[job.id] = job
        self._tasks[job.id] = asyncio.create_task(self.follow(job))

    def _close(self, job: Job, status: str) -> None:
        job.status = status
        self._store.put(job)
        cleanup = asyncio.create_task(self._cleanup(job))
        self._cleanups.add(cleanup)
        cleanup.add_done_callback(self._cleanups.discard)
        task = self._tasks.pop(job.id, None)
        if task is not None and task is not asyncio.current_task():
            task.cancel()

    async def _cleanup(self, job: Job) -> None:
        try:
            await self._backend.cleanup(job.session_id)
        except Exception:
            # The coder's idle sweep cleans it later anyway.
            log.warning("Job %s: closed, its artifacts not cleaned now", job.id, exc_info=True)

    async def follow(self, job: Job) -> None:
        """Read the session's events until the job is closed, reconnecting when the
        connection drops: the backend replays from the start and deduplicates, and stops
        already reported are told apart by their time."""
        said: list[str] = []
        while job.status in OPEN:
            try:
                async for event in self._backend.follow(job.session_id):
                    await self._handle(job, event, said)
                    if job.status not in OPEN:
                        break
            except asyncio.CancelledError:
                raise
            except SessionGone:
                log.warning("Job %s: session %s is gone, closing", job.id, job.session_id)
                await self._stopped(job, STOPPED, [self._gone], now())
            except Exception:
                log.warning("Job %s: connection lost", job.id, exc_info=True)
            if job.status in OPEN:
                await asyncio.sleep(self._reconnect_seconds)
        self._tasks.pop(job.id, None)

    async def _handle(self, job: Job, event: Event, said: list[str]) -> None:
        if event.kind == "said":
            if event.text.strip():
                said.append(event.text.strip())
                self._last_said[job.id] = event.text.strip().splitlines()[-1]
            # A word newer than the last stop reported means a turn runs; a replayed one
            # (a reconnection) does not.
            if job.status == IDLE and (not event.at or event.at > job.reported_at):
                job.status = RUNNING
                self._store.put(job)
        elif event.kind == "stopped":
            status = STOPPED if job.closing else event.status
            if job.quiet and status == IDLE:
                status = DONE
            await self._stopped(job, status, said, event.at)
        elif event.kind == "ended":
            status = job.status if job.status in (FAILED, STOPPED) else DONE
            await self._stopped(job, status, said, event.at)

    async def _stopped(self, job: Job, status: str, said: list[str], at: str) -> None:
        text = "\n".join(said).strip()
        for url in PR_URL.findall(text):
            job.pr_url = url
        if at and at <= job.reported_at:
            # Replayed by a reconnection or a restart: handled already, and the job may have
            # moved on since.
            said.clear()
            self._last_said.pop(job.id, None)
            return
        job.reported_at = max(job.reported_at, at)
        kind = stop_kind(last_message(said), job)
        if (
            status == IDLE
            and not job.quiet
            and kind in NUDGED
            and job.nudges < MAX_NUDGES
            and await self._nudge(job, kind)
        ):
            # What it said is kept: its report may be in it, and the next stop reports it.
            return
        messages = list(said)
        said.clear()
        self._last_said.pop(job.id, None)
        job.stop, job.asked, job.nudges = kind, False, 0
        reviews = REVIEW_URL.findall(last_message(messages))
        job.review_url = reviews[-1] if reviews else ""
        # It stopped to report or to wait for the user: what they waited for is over.
        if run := self._runs.pop(job.id, None):
            run.end(ok=status != FAILED)
        # A quiet job's words are not shown: kept whole for what reads them (its lessons
        # come last).
        if job.quiet:
            text = text if len(text) <= MAX_REPORT_CHARS else "…" + text[-MAX_REPORT_CHARS:]
        else:
            text = await self._report_text(job, status, kind, messages)
        # A session that ends with nothing new after its report: the user heard it already.
        repeat = not text and status == DONE and bool(job.report)
        if text:
            job.report = text
        if status in OPEN:
            job.status = status
            self._store.put(job)
        else:
            self._close(job, status)
        if not repeat:
            try:
                await self._report(job, text)
            except Exception:
                log.exception("Job %s: could not report", job.id)
        for listener in self._stop_listeners:
            try:
                await listener(job)
            except Exception:
                log.exception("Job %s: a stop listener failed", job.id)

    async def _report_text(self, job: Job, status: str, kind: str, said: list[str]) -> str:
        if self._writer is None:
            return clip(last_message(said))
        about = (
            f'Job "{job.title}" on {job.repo or "no repository"}, {status}, stopped on: '
            f"{STOP_MEANINGS.get(kind, kind)}. Pull request: {job.pr_url or 'none'}."
        )
        return await self._writer(about, said)

    async def _nudge(self, job: Job, kind: str) -> bool:
        """Sends the coder back to work after a stop the user can do nothing with; False
        when the message could not be sent, and the stop is reported as it is."""
        try:
            await self._backend.send(job.session_id, NUDGE.format(why=NUDGES[kind]))
        except Exception:
            log.warning("Job %s: stopped %s, could not send it back to work", job.id, kind)
            return False
        job.nudges += 1
        job.status = RUNNING
        self._store.put(job)
        log.info("Job %s: stopped %s, sent back to work (%d)", job.id, kind, job.nudges)
        return True
