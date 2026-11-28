# Coding jobs

| | |
|---|---|
| **What it does** | Hands a fix or a feature on one of your GitHub repositories to a coding subagent, which works on its own, opens a pull request and reports. For people who code; off by default. |
| **What you need** | A chat channel or `NTFY_URL`; a GitHub token limited to the repositories it may touch; a Claude plan (the coder container, `compose/coder.yml`) or Anthropic's API (Managed Agents). |
| **Settings** | `JOBS_RUNNER`, `JOBS_GITHUB_TOKEN`, `CODER_TOKEN`, `CLAUDE_CODE_OAUTH_TOKEN`; the wizard's `jobs` item. All of them: [below](#setup). |
| **Check it works** | The startup log says `coding jobs: on, run by claude_code`; ask for a small job on a test repository. |
| **Verified** | Not run against the real service yet: the test suite only, against simulated services. `compose/coder.yml` was not started and no Managed Agents session was run. |

For people who code. Ask the agent for a change on one of your GitHub repositories, and a
coding subagent does it on its own while the agent keeps answering you:

> "Start a job on me/shop: cache the catalogue's prices, with tests." → Job a3f1 started,
> about 25 minutes.
>
> (later, in your chat or as a push) 🛠️ Job a3f1 "Price cache" waits for your answer —
> https://github.com/me/shop/pull/12 Done, tests pass. Should the cache also be
> invalidated when a product is updated?
>
> "Tell job a3f1: yes, at every update."

```
you ─► agent ─ start_job ─► coder: Claude Code, git, gh
 ▲       │                      │ clones the repo, codes, tests, pushes, opens the PR
 └ reports (ntfy, a chat) ◄─────┘
```

Off by default: nothing here exists until `JOBS_RUNNER` is set and a channel can carry the
reports. The coder is Claude (Claude Code, or Anthropic's Managed Agents), whatever model
answers you: the agent itself may run on any provider with `claude_code`. Another coding
agent would be one more class with the methods of `jobs.Backend`.

## How it works

- `start_job` hands the request, with its context (repository, branch, git identity, how
  to open the pull request, what "done" means), to a runner, and returns at once. A
  background task follows the runner's events: each time the coder stops (done, a
  question, a failure), its last words reach you under a line the code writes with the
  job's number and status, and the pull request's address once one appears in them.
- **Reports leave the way the agent's own reports do** ([tasks](tasks.md)): in your chat
  when one is set up ([chat.md](chat.md)), where you answer them in the same
  conversation, else as an ntfy push. They are also kept for a client to fetch
  (`GET /v1/tasks/reports`).
- Nothing comes in between: while a job runs you hear nothing of its steps, only its
  estimate when it starts, then its report when it ends (done, failed, stopped) or when it
  waits for your answer. `JOBS_PROGRESS_UPDATES=true` adds a ⏳ line about each quarter of
  its expected time, with what the coder last said.
- A stop is told apart by what the coder said, and its line says so: ✅ done for the final
  report (its last words hold the pull request; for a job without a repository, what it
  said), 🛠️ waits for your answer only when they end with a question, 💬 for the answer to
  your follow-up. A turn that ends with nothing said, or with neither a report nor a
  question ("I'll wait for the CI"), is not reported: the coder is sent back to work, twice
  at most, then the stop is reported as it is (⚠️). With `claude_code` the coder's session
  lives only while a turn runs, so it is also kept from waiting in the background: a Bash
  command asked for in the background is refused with the reason, and the wakeup, monitor
  and cron tools are off; it waits in the foreground, in a command with a time limit.
- You answer through the agent, from any client: `ask_job` queues your message in the
  session, the coder takes it into account and its reply comes back the same way.
  `list_jobs` says where each job stands, with its last report; `stop_job` interrupts a
  running job and closes it. A session left idle costs nothing; it stays open for
  follow-ups until you stop it.
- Jobs are kept in `DATA_DIR/jobs.json`: after a restart, the agent follows every open
  session again, reads its history first and reports only the stops it had not reported.
  A session the runner no longer knows is closed as stopped, with a ⚠️ line, rather than
  polled forever.

Two runners exist (`JOBS_RUNNER`):

### Claude Code on your subscription (`claude_code`)

The `coder` service of [`compose/coder.yml`](../compose/coder.yml) runs Claude Code through
the [Agent SDK](https://code.claude.com/docs/en/agent-sdk/overview), signed in with your
Claude account, so a job draws on your plan's limits instead of API credit. Each job is one
Claude Code session in its own folder under `/work`, where the repository is cloned first;
a follow-up resumes the session once the current turn is over, and an interrupt ends the
turn. The coder's system prompt is Claude Code's own plus the house rules in
[`agents/coder.md`](../agents/coder.md); the repository's own `CLAUDE.md` applies as in
your own sessions.

- The house rules are yours to edit: they ship generic (follow the repository's own
  conventions, a branch of your own, tests before pushing, no secrets). Rebuild the
  container after a change.
- The coder container gets its own secrets and none of the agent's (no `env_file`): the
  Claude login (`CLAUDE_CODE_OAUTH_TOKEN`, from `claude setup-token`, valid a year), the
  GitHub token (`JOBS_GITHUB_TOKEN`, used by git through `gh` and by the GitHub API) and
  the shared `CODER_TOKEN`. No `ANTHROPIC_API_KEY` goes there: it would outrank the login
  and bill the API. The agent reaches it on an internal network; the coder reaches
  GitHub, Claude and the package registries on a network of its own, and nothing else of
  the stack.
- Tools run without prompts (`dontAsk` mode with a fixed list: files, shell, web fetch);
  anything else is denied. `CODER_MAX_BUDGET_USD` stops a runaway turn on Claude Code's
  own cost estimate, notional on a subscription.
- The agent picks the coder's model per job from the request's complexity, without asking
  you: `JOBS_MODEL_SIMPLE` for a change anyone could make in minutes, `JOBS_MODEL_NORMAL`
  for almost everything, `JOBS_MODEL_COMPLEX` only when it is really hard. A job keeps its
  model for its follow-ups; `list_jobs` shows it.
- **The coder's shell can read its own environment, so the GitHub token's scope is the
  boundary**: give it a fine-grained token limited to the repositories you allow.
- The image has git, `gh`, Python and Node. Add what your repositories need to build and
  test to [`coder/Dockerfile`](../coder/Dockerfile).
- Claude Code's transcripts live on the `coder_work` volume, so a session resumes after a
  restart; a turn cut by a restart is reported as such.
- **The coder cleans up after itself** (`coder/cleanup.py`): the server's disk is shared
  with everything else on it. A job the agent closes (done, failed, stopped), or one idle
  for `CODER_IDLE_HOURS` (48), goes whole: its git worktrees (`git worktree remove`, then
  `git worktree prune`), its clone with its local branches, its temporary folders; a
  follow-up to it is refused, start a new job. When it holds work found nowhere else
  (commits on no remote, uncommitted changes), or another session still works there, only
  its dependencies, builds and tool caches (`node_modules`, `dist`, `.venv`, `.next`...),
  its pushed worktrees and its `tmp` folders go. The clones of `/work/repos` keep their
  code and local work, and lose those artifacts once no session worked in them for
  `CODER_IDLE_HOURS`; their extra worktrees and local branches untouched for
  `CODER_RETENTION_DAYS` (7) go too, once every commit of theirs is on a remote (never the
  default or the checked-out branch, never a worktree with changes or a lock). A session
  counts as at work while it wrote within `CODER_IDLE_HOURS` or its process is alive (a
  Remote Control session left open), and nothing it works in is touched. The coder's files
  in `/tmp` untouched for as long go, Claude Code's own excepted. A folder git tracks a
  file in is never removed. The package caches (npm, pnpm, pip, uv, Playwright's
  browsers...) are emptied, largest first, once together they outgrow
  `CODER_CACHE_MAX_GB` (5), never while a job runs. It sweeps every hour and touches
  nothing outside the coder's container and volume (no `docker prune`).
  `coder_disk_usage` gives the agent the detail of what the coder holds on the disk.
  Tested against git repositories made in a temporary folder, not on a real server.

### Managed Agents (`managed`)

A [Managed Agents](https://platform.claude.com/docs/en/managed-agents) session: Anthropic
runs the coder's loop and a per-session sandbox, billed to the API. It needs
`LLM_PROVIDER=anthropic` and its key, and no extra container. `agents/coder.md` is the
agent (its front matter names the model), `environments/coder.yaml` its sandbox with
package registries and GitHub as its only network; `scripts/jobs_setup.py` creates them
once, plus a vault holding the GitHub token as `GH_TOKEN`, substituted into the coder's
calls at egress. The repository is mounted through Anthropic's git proxy, so the token
never enters the sandbox. Each session carries a hard spend cap (`JOBS_BUDGET_USD`, at
list prices; at the cap it pauses, reported with 💸) and an outcome: a separate grader
checks the pull request against the rubric and sends the coder back up to
`JOBS_MAX_ITERATIONS` times. A tool call the sandbox pauses for approval is refused (⛔ in
the report), and the Console shows every session live.

## Guardrails

- Only your own message, in a request that read nothing else, starts a job or writes to
  one. From a request that read an email, a page or a repository, `start_job` and
  `ask_job` wait for your go like the other writes; a scheduled task can only propose
  one, unless you allowed it to start jobs ([below](#tasks-allowed-to-start-jobs)). So
  nothing the agent reads can start code running on your repositories.
- What the coder may touch is bounded by the GitHub token. The house rules keep it on a
  branch of its own, never the default branch.
- The coder's reports are others' content for the agent: they come into a conversation
  as data, and `list_jobs` taints the request like reading GitHub does.
- What leaves your server: the request you gave and the repository's content go to
  Anthropic (Claude Code on your plan, or the Managed Agents session), and what the coder
  writes goes to GitHub. Nothing else the agent knows is handed to a job, except by the
  [nightly review](review.md), which says so.

## Tasks allowed to start jobs

A [scheduled task](tasks.md) may start jobs by itself, without your go at each run, once
you allowed it. The permission is a line of the task's front matter:

```markdown
---
title: Security watch
on: 2026-11-16 09:00
every: day
jobs: own
---

Run check_dependencies on my active repositories.
```

`jobs:` names the repositories it may start jobs on, `owner/name` separated by commas
(`jobs: me/app, me/site`), or `own` for every repository of yours that
`list_repositories` gives (`GITHUB_REPOSITORIES=true`). Without the line, a task's jobs
wait for your go as before.

To allow a task, either:

- ask in the chat, in your own words ("allow the Security watch task to start jobs on
  all my repositories"). The agent calls `allow_task_jobs`, which always waits for your
  go, showing the task and the repositories; nothing is written before. It is refused in
  a task, or once the request read an email, a page or a file, so nothing read can ever
  ask for it. "Take back the Security watch's right to start jobs" removes the line the
  same way;
- or add the line yourself in the task's file (in `DATA_DIR/tasks`, or the tasks folder
  of your notes repository).

`schedule_task` and `update_scheduled_task` never write that line.

What the code then checks, at every call (`JobGrant` in `tools/base.py`):

- the repository is one the line names (for `own`, one `list_repositories` gives);
- `start_job` runs only while the run has read nothing yet, so its request comes from
  the task's own text, never from an email, a page or a file. A repeating task starts
  each run with its last report, written from what earlier runs read: give it
  `fresh: yes` for its free-form jobs to run, or they wait for your go. A tool whose job
  the code writes itself from data (`start_security_bump`, from OSV.dev's answer) runs
  even after reads, the model giving only the repository;
- a run under a plan you approved, or one that quotes a message, gets no grant;
- at most 3 jobs per run (`MAX_TASK_JOBS`); past that, the task says what is left;
- the task's message ends with a line per job started, written by the code ("🛠️ Job
  ab12 started by the task: …"), so a run that started one is never silent, and a
  digest (the briefing) repeats it for the tasks it gathers. Each job reports when it
  ends, as usual.

**Security upgrades.** With `GITHUB_REPOSITORIES=true` and the jobs on,
`start_security_bump` turns what `check_dependencies` found in one of your repositories
into one job: every critical, high or malicious flaw with a fixed version is upgraded to
the lowest version OSV.dev gives as fixing all of a package's flaws, in one pull request
with CI. The code writes the job's request itself, from the lockfile's package names and
versions and OSV.dev's ids only (never a flaw's summary, which anyone can write), and
leaves out the flaws an open pull request or job of that repository already names. The
coder merges it only where the repository's own rules already say a pull request gets
merged once its CI passes, and never on a major version change. A flaw without a known
fix, or one seen only on the web, is reported as before, never a job. A security watch
task with `jobs: own` then fixes what it finds by itself; anywhere else the upgrade waits
for your go like any job. Tested against simulated GitHub, OSV.dev and coder only.

## Setup

The wizard (`scripts/setup.py`) offers `jobs` in its menu, with Docker and once a chat or a
push channel is set. By hand:

1. A way for reports to reach you: a chat ([chat.md](chat.md)) or `NTFY_URL`.
2. A GitHub token on the repositories the coder may work on, with **Contents** and
   **Pull requests** read and write (a fine-grained token limits it to a list).
3. For `claude_code`, on a computer with a browser, signed in to your Claude account:
   ```bash
   claude setup-token
   ```
   Then in the server's `.env`:
   ```bash
   COMPOSE_PATH_SEPARATOR=:
   COMPOSE_FILE=docker-compose.yml:compose/coder.yml     # after the files you already have
   JOBS_RUNNER=claude_code
   JOBS_GITHUB_TOKEN=...
   JOBS_GIT_NAME=Your Name
   JOBS_GIT_EMAIL=you@example.com
   CODER_TOKEN=...                # python3 -c "import secrets; print(secrets.token_urlsafe(32))"
   CLAUDE_CODE_OAUTH_TOKEN=...    # the token setup-token printed
   ```
   and `docker compose up -d --build`. `CLAUDE_CODE_OAUTH_TOKEN` is the same setting as for
   [`ENGINE=subscription`](subscription.md): setting it does not change who answers you.
   Without Docker the coder is yours to run (`coder/`, with the variables of
   `compose/coder.yml`), and `CODER_URL` says where it is.
4. For `managed`, from any computer, with the same Anthropic API key as the server:
   ```bash
   pip install anthropic pyyaml
   ANTHROPIC_API_KEY=... python scripts/jobs_setup.py --github-token ...
   ```
   It writes `jobs.env` with `JOBS_AGENT_ID`, `JOBS_ENVIRONMENT_ID`, `JOBS_VAULT_ID` and the
   token: add them and `JOBS_RUNNER=managed` to the server's `.env`, delete the file,
   restart. To change the agent later, edit `agents/coder.md` and run the script again with
   `--agent-id`, `--environment-id` and `--vault-id`.
5. The startup log says `coding jobs: on, run by claude_code` (or `managed`), or why not.

| Setting | Default | What it does |
|---|---|---|
| `JOBS_RUNNER` | `off` | `claude_code`, `managed` or `off`. |
| `CODER_URL`, `CODER_TOKEN` | set by `compose/coder.yml`, unset | Where the coder container is, and the secret both share. |
| `JOBS_GITHUB_TOKEN` | unset | The coder's GitHub token: its scope is what a job can touch. |
| `JOBS_GIT_NAME`, `JOBS_GIT_EMAIL` | unset | The identity of the coder's commits. |
| `JOBS_MODEL_SIMPLE`, `JOBS_MODEL_NORMAL`, `JOBS_MODEL_COMPLEX` | Claude Sonnet, Opus, the strongest | `claude_code`: the coder's model by complexity. |
| `JOBS_PROGRESS_UPDATES` | `false` | A ⏳ line about each quarter of a job's expected time; off, only its stops. |
| `CODER_MAX_BUDGET_USD` | `15` | `claude_code`: runaway guard per turn. |
| `CODER_RC_NAME`, `CODER_SYNC_REPOS`, `CODER_JOBS_REMOTE_CONTROL` | `Home agent code`, `false`, `true` | Remote Control, below. |
| `CODER_IDLE_HOURS`, `CODER_CACHE_MAX_GB`, `CODER_RETENTION_DAYS` | `48`, `5`, `7` | `claude_code`: the coder's disk cleanup, above. |
| `CODER_SESSIONS_WATCH`, `CODER_SESSIONS_POLL_SECONDS` | `true`, `60` | `claude_code`: the news of the coder's sessions, below; `false` keeps the tools only. |
| `CODER_RELAY_MODEL` | Claude Sonnet | `claude_code`: the model of the short turn that passes your answer to a session. |
| `JOBS_AGENT_ID`, `JOBS_ENVIRONMENT_ID`, `JOBS_VAULT_ID` | unset | `managed`: written by `scripts/jobs_setup.py`. |
| `JOBS_BUDGET_USD`, `JOBS_MAX_ITERATIONS` | `10`, `5` | `managed`: the spend cap per job and the grader's rounds. |

## Remote Control: the coder as your own Claude Code

Optional, with `claude_code`. Once turned on, the coder runs Claude Code's Remote Control
server in `/work/repos`: open a session from claude.ai/code or the Claude app and it works
on your server, on your subscription. With `CODER_SYNC_REPOS=true` the coder also keeps
every repository the GitHub token reaches cloned there (at start, then fetched every 30
minutes; a clean clone on its default branch is fast-forwarded). Repositories whose name
starts with a dot are not cloned: in the trusted root, a `.claude` folder would hand
Claude Code settings.

Turning it on, once: Remote Control needs a full Claude login, not the setup-token (which
can't open it and would shadow the login, so the Remote Control process drops it). On the
server:

```bash
docker compose exec -it coder sh /app/coder/setup-remote-control.sh
```

It runs `claude auth login` (open the link, sign in, paste the code), then Remote Control
once in the terminal to answer its first questions; stop it with Ctrl-C once it shows its
link, and the coder keeps it running (`/work/remote-control.log`). The login expires:
Claude Code warns days before, and the same script logs in again.

**The jobs in the Claude app too** (`CODER_JOBS_REMOTE_CONTROL`, on by default; `false`
turns it off). A job runs through the Agent SDK, not through the Remote Control server, so
on its own it never shows in the app. Once Remote Control is turned on, each turn first
asks its own Claude Code session to open Remote Control (the SDK's `remote_control`
control request, what `/remote-control` does in a terminal), under the name
`<ASSISTANT_NAME> · <title>`; the next turns reattach to the same remote session (a fresh
one if that fails), and the coder's `GET /jobs/{id}/events` gives its link as
`remote_url`. The session is live in the app while a turn runs: you see the coder work,
and what you type there reaches it as your own message. Between turns it stays listed but
idle; follow-ups still go through the agent.

- It needs Remote Control's full login: the setup-token can't open it, so a job shown this
  way runs on that login instead (`CLAUDE_CODE_OAUTH_TOKEN` is emptied for it). Without
  the login, or when the request fails (logged as a warning), the job runs as before, on
  the setup-token, out of the app. When the login expires, jobs fall back the same way
  until it is renewed.
- The Python SDK has no method for this request yet; the coder sends it through the SDK's
  internal control channel, which is why `claude-agent-sdk` is pinned in
  `coder/Dockerfile`. Check it still works after raising that pin. Never run against the
  real service from this repository's tests: they use a stand-in for the SDK.

**Permission prompts.** A PermissionRequest hook (`coder/permission_hook.py`, set by
`coder/setup.py` in the coder's Claude settings) posts each prompt of those sessions to
the agent, with the coder's token:

- Through a one-way channel (ntfy), you get a line saying that a prompt waits in the
  Claude app, without its text, once a minute at most. You answer in the Claude app.
- In a chat, the prompt arrives as a write waiting for your go, like any other (a
  choice to tick, or your yes): allowing it is always yours, a written no refuses it. The agent can never
  allow one by itself, whatever it read. No answer within 4 minutes: the hook decides
  nothing and the prompt stays open in the Claude app. A prompt that can't be shown whole
  (over 400 characters, several lines) is left to the app, and three at most wait at a
  time.

What a prompt shows (a command, a path) is written by the coder's model, which may have
read anything: it is shown to you as a question and never acted on by the agent.

## Every session of the coder, followed and answered through the agent

With `claude_code`, the jobs are not the only Claude Code sessions in the coder: Remote
Control opens one for each conversation you start from claude.ai/code or the Claude app.
The agent follows them all, whichever way you talk to it.

- **Where each stands.** The coder reads the transcript of every session it holds
  (`coder/sessions.py`, under `CLAUDE_CONFIG_DIR`) and serves them on `GET /sessions`:
  title, folder, state, last activity, your last prompt and Claude's last words. The
  agent's `list_coder_sessions` lists them ("where is the shop session at?") and reads
  one's last exchanges. The state comes from the transcript: `waiting` when Claude's last
  message closed the turn, `running` mid-turn and written to in the last five minutes,
  `silent` mid-turn and quiet longer (a long command, or a permission prompt waiting),
  `cut` mid-turn when the container last started.
- **Told only what needs you.** A watcher polls every minute
  (`CODER_SESSIONS_POLL_SECONDS`) and tells you when a session finished its work or asks
  something (with what it said), when a restart of the container cut sessions mid-turn
  (naming them), and when the coder stopped answering. A quick exchange (a turn under
  five minutes) is left to the Claude app, where you follow it, and a finished turn waits
  two minutes for you to answer there first; the answer to a message you sent through the
  agent comes at once. Jobs are left to their own reports. The news leave the way a job's
  report does: in your chat (WhatsApp, Telegram, any channel of [docs/chat.md](chat.md)),
  or as a push notification without one. `CODER_SESSIONS_WATCH=false` keeps the two tools
  and turns the news off.
- **Answering a session.** `ask_coder_session` ("tell the shop session: go ahead") posts
  to the coder's `POST /sessions/{id}/messages`. The coder finds the session's inbox in
  Claude Code's own record of its running sessions (`CLAUDE_CONFIG_DIR/sessions/<pid>.json`)
  and a short relay turn (Claude Code with only `SendMessage`, on `CODER_RELAY_MODEL`)
  hands the message over through
  [cross-session messaging](https://code.claude.com/docs/en/cross-session-messaging). It
  counts as delivered only when `SendMessage` itself ran with that address and that exact
  text and said it succeeded, whatever the relay's model claims. The session gets it as a
  message from another session, saying it comes from you through the agent, and acts on
  it within its own permissions (its prompts still come to you, above); its answer stays
  in the same conversation, in the Claude app, and reaches you with the turn-ended news.
  A session that is closed or was cut by a restart has no inbox: only the Claude app
  reopens it. A session set to bypass permissions holds such messages for approval in
  the app.

Only your own message writes to a session, as with `ask_job`: after the agent read
anything, and in a scheduled task, `ask_coder_session` waits for your go. What a session
says was written by a model that may have read anything: it comes to the agent as data,
and `list_coder_sessions` taints the request.

Both rest on how Claude Code keeps its transcripts and its record of running sessions on
disk, which is not a documented interface, and on cross-session messaging: an update of
Claude Code may break the list or the relay (the jobs don't depend on them). They are on
with the coder's jobs and off without them; there is nothing to set up.

## Updating without ending its sessions

`docker compose up -d --build` after a `git pull` rebuilds every image; when the coder's
image changed (or the build cache is cold) Compose recreates the container, and that
ends every Claude Code session running in it: the jobs' turns and your Remote Control
sessions. `scripts/update.sh` updates the server without that:

```bash
scripts/update.sh                      # git pull, then rebuild; the coder only if it changed
UPDATE_CODER=always scripts/update.sh  # the coder too
UPDATE_PULL=no scripts/update.sh       # rebuild what is checked out
```

It reads the stack from `COMPOSE_FILE` in `.env`, as `docker compose` does. The coder is
rebuilt when its files (`coder/`, `agents/`) changed since the commit it was last built
from, or when its Compose settings did (a variable of `compose/coder.yml` you changed in
`.env`); otherwise every other service is updated and the coder is left alone. What it
was last built from is kept in `.coder-deployed`, beside `.env`. The first run has
nothing to compare with and rebuilds everything. A turn cut by a rebuild is reported as
such, and a cut Remote Control session is named in the chat (above).

## Not included

Two things you might expect are left out: a proxy
publishing the coder's dev servers under a domain (it rested on one particular
reverse-proxy and login setup), and secrets managers inside the coder. The coder's Dockerfile is
the place for what your own projects need.

## Cost

`claude_code`: your Claude plan's usage limits, shared with your own Claude Code sessions;
nothing billed per token. `managed`: the coder's tokens (the model in `agents/coder.md`;
the per-job model choice does not apply) plus the sandbox's running time, on the API,
capped per job by `JOBS_BUDGET_USD`; the Console shows each session's cost.
