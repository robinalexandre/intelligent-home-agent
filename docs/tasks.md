# Scheduled tasks and the notes repository

| | |
|---|---|
| **What it does** | Runs things by itself and tells you: a reminder at a time, a check every week, the briefing each morning. And, in a GitHub repository of yours, notes for your coding sessions. |
| **What you need** | A chat channel or `NTFY_URL`, so it can reach you. For the notes: a GitHub token and a repository. |
| **Settings** | `TASKS_STORE`, `MORNING_BRIEFING_AT`, `EVENING_RECAP_AT`; `GITHUB_TOKEN`, `NOTES_REPO`, `NOTES_WRITE`; the wizard's `briefing` and `github` items. All of them: [settings.md](settings.md#tasks-and-alerts). |
| **Check it works** | The task tools are in the startup log's tools; ask "remind me in two minutes to stretch" and wait for the message. |
| **Verified** | Not run against the real service yet: the test suite only, against simulated services. |

Two things that go together but work apart:

- **Tasks** the assistant starts by itself: a reminder at a time, a check every morning,
  the briefing at 07:30. No account needed.
- **A notes repository** on GitHub: reminders and handoff notes for your coding sessions,
  which the assistant reads and, if you let it, writes. Optional.

## Tasks

Ask "remind me tomorrow at ten to call the plumber", "every Monday, tell me which
invoices are unpaid" or "check twice a day whether my parcel moved". The assistant writes
a task; every minute the agent looks at the tasks and runs the ones that are due, as if
you had just sent the request. The reply arrives in your chat, or as a push notification.

### What it needs

A way to reach you when you asked nothing: a **chat channel** (WhatsApp or Telegram,
[chat.md](chat.md)) or **`NTFY_URL`** ([ntfy](integrations.md), a free push app).
Without either there are no tasks and no task tools. Nothing else to set up.

Every report is also kept (the last 50) and served by `GET /v1/tasks/reports`, with
`?since=<the "at" of the last one you have>` for the newer ones only. A client that
prefers fetching to being pushed, such as a Home Assistant automation that reads the
report aloud, can use that.

A chat channel, when one is configured, takes the reports first (ntfy only gets one the
chat could not take). A task then runs in the chat's conversation: you can answer its
report, what it proposes waits for your go as a choice to tick under it, and the files
it made are sent with it. A push can't be answered, so a task that runs through ntfy
only reads and reports: what would need your go is left out.

### The briefing and the recap by themselves

```bash
MORNING_BRIEFING_AT=07:30
EVENING_RECAP_AT=19:00
```

Each becomes a task that runs every day at that time (in `TIMEZONE`). They follow the
same sections as when you ask for them (`BRIEF_SECTIONS`). The other repeating tasks due
at the same minute are folded into the briefing rather than sent one by one. This
replaces a cron job calling `POST /v1/briefing`; that endpoint still works.

### Where tasks are kept: `TASKS_STORE`

| `TASKS_STORE` | Where | Needs |
|---|---|---|
| `local` (default) | `DATA_DIR/tasks`, one Markdown file per task | nothing |
| `github` | a folder of the notes repository, `<assistant>/tasks` | `NOTES_REPO`, `GITHUB_TOKEN` allowed to write its contents |
| `off` | nowhere: no tasks | |

`TASKS_PATH` changes the folder. `<assistant>` is `ASSISTANT_NAME` in lower case ("Nova"
gives `nova/tasks`).

With `local`, the assistant's own tools are how tasks are made, listed, changed and
removed; you can also edit the files (`scripts/dc exec agent ls /app/data/tasks`).
With `github`, you and your coding assistant can drop a task file in the folder from any
computer, and git keeps the history.

### A task file

```markdown
---
title: Unpaid invoices
on: 2026-11-16 08:30
every: monday
until: 2027-01-31
---

List the invoices still unpaid and who to chase first.
```

| Field | Meaning |
|---|---|
| `title` | One line; it is the title of the notification. |
| `on` | When it starts: `YYYY-MM-DD HH:MM` or `YYYY-MM-DD`. For a repeating task, its time of day (09:00 without one). |
| `until` | Last day it may run (optional). |
| `every` | Repeats: `day`, `weekday`, week days (`monday, thursday`), `3 days` (counted from `on`), `month` (on `on`'s day). Without it, the task runs once. |
| `times` | A repeating task several times a day: `08:00, 14:00`. |
| `digest` | `yes`: gathers the other repeating tasks due with it into its one message (the briefing). `no`: never folded into one. |
| `fresh` | `yes`: see below. |
| `jobs` | The repositories it may start coding jobs on by itself, `owner/name` separated by commas, or `own` for all of yours (see [jobs.md](jobs.md#tasks-allowed-to-start-jobs)). Only you set it: in the file, or by asking in your own words (`allow_task_jobs`, which waits for your go). |
| `done`, `closed` | Written by the agent. `done: 2026-11-16` closes a repeating task for that day; set it yourself to skip today. |

The body is the request, written as you would say it. Only simple `key: value` lines are
read.

What happens when it runs:

- A task that runs **once** moves to `past/` with a `closed:` line.
- A **repeating** task stays, and may stay silent: it sends nothing when there is nothing
  new. It gets its previous reports back so it only says what changed.
- A task that fails is logged and you are told it failed; it is never run twice.
- A time missed while the agent was off: a one-off task runs at the next start (until
  `until`); a repeating one runs once if it is still the same day.

### Repeating tasks and the web: `fresh`

A repeating run carries its last report, which came from what an earlier run read
(emails, a web page). So it is treated like a request that read others' content: it can
read and report, but web searches and writes do not run in it. That is deliberate: a
task that runs unattended every day is where a planted instruction would do most harm.

A task that needs a web search each time (a tech watch, "any news about X") runs
*fresh* instead: clean, without its last report, only told when it last ran. The agent
switches a task to fresh runs by itself the first time a run is refused a search; write
`fresh: yes` to start that way, or `fresh: no` to forbid it.

### Tasks on arrival or departure: `on_zone`

With [location sharing](location.md) on, a task can wait for the phone instead of the
clock: `on_zone: enter Beach` or `on_zone: exit Home` (several places separated by
commas), and no `on`. It runs fresh each time the phone crosses that place's boundary,
until `until`; `paused: yes` keeps it without running it.

### What the assistant may do with tasks

- `schedule_task` only runs in a request that read nothing written by others. After the
  request read an email or a page, the task waits for your yes, shown word for word: an
  email can't plant a task.
- Changing or deleting a task takes your own message, never a task or a plan.
- Letting a task start coding jobs (its `jobs:` line) takes your own message, in a
  request that read nothing, and your go; `schedule_task` and `update_scheduled_task`
  never write that line.
- Keys and tokens are refused in a task.
- A task can't do more than you can ask: the same rules apply to what it reads and
  writes.

## The notes repository

A private GitHub repository holding notes for your coding sessions:

```bash
GITHUB_TOKEN=github_pat_...   # Contents: read (and write, for NOTES_WRITE or TASKS_STORE=github)
NOTES_REPO=you/your-notes
NOTES_WRITE=true              # optional
```

| Folder | What | The assistant |
|---|---|---|
| `reminders/` (`ASSISTANT_REMINDERS_PATH`) | Reminders for your coding sessions, one file each, same format as a task file plus `where`, `machine`, `group` | reads the due ones (`get_assistant_reminders`, also in the briefing); with `NOTES_WRITE`: leaves one, marks one done, deletes one |
| `handoffs/` (`HANDOFFS_PATH`) | Handoff notes: the goal, where a piece of work stands, the next steps; the computer one is for (`machine`, a name in the `machines/` folder beside it) and what it may do there (`scope`) | with `NOTES_WRITE`: writes one, deletes one; with the hub's `HUB_SIGNING`, also one that runs by itself on a computer (`run_now`), and runs one again with another scope, repo or branch (`change_handoff_scope`) |
| `<assistant>/tasks/` | Tasks, with `TASKS_STORE=github` | see above |

So you can say "leave a note for my next coding session: finish the checkout page, the
payment form still fails on Safari", and find it on your computer.

One way to get such a repository, with something that reads it: the config sync of
[claude-code-kit](https://github.com/robinalexandre/claude-code-kit) keeps a private
repository of coding-assistant settings and notes across your computers, and its
reminders and handoff skills show these files at the start of a session. The formats here
are the kit's, so the two work together without any setting. It is not required: the
files are plain Markdown, and any tool, script or person can read and write them.
`ASSISTANT_REMINDERS_REPO` is the former name of `NOTES_REPO` and still works.

Rules:

- Marking a reminder done, deleting one, deleting a handoff note: always shown to you
  first, and done on your yes.
- Leaving a reminder or a handoff note after the request read others' content also waits
  for your yes, every word shown.
- A handoff that runs by itself on one of your computers (`run_now`) only follows your own
  message: after a read, or from a scheduled task, it is refused, never proposed; in a
  reply to the assistant's own message it waits for your yes. Running one again with
  another scope, repo or branch (`change_handoff_scope`) always waits for your yes and
  never comes from a scheduled task ([hub.md](hub.md#handoffs-that-run-by-themselves)).
- A closed reminder moves to `reminders/past/` with a `closed:` line; a repeating one
  gets `done: <today>` and comes back on its next day.
- Each note is a new file and one commit (`chore(sync): add reminders/... from nova`); the
  agent never overwrites a note.

### Reading your repositories

```bash
GITHUB_REPOSITORIES=true
```

Read-only tools over what the token can see: `list_repositories`, `browse_repository`
(a folder or a text file), `search_repository`, and `check_dependencies`, which reads a
repository's lockfiles (npm, pnpm, Composer, Poetry, uv, Pipfile, pinned requirements)
and asks [OSV.dev](https://osv.dev) which exact versions have a known flaw or are
malicious. Only your own repositories are checked. The names and versions of the packages
are sent to OSV.dev; nothing else leaves. With a notes repository, it is where the
assistant looks first for anything about your projects.

A classic token with the `repo` scope sees every repository of yours. A fine-grained
token limited to the notes repository keeps the assistant to that one.

### A repository encrypted with git-crypt

As for [the memory](memory.md#optional-a-repository-encrypted-with-git-crypt): give the
repository's exported key and the agent reads and writes reminders, handoff notes and
tasks in git-crypt's own format.

```bash
NOTES_CRYPT_KEY=<git-crypt export-key, base64, one line>
```

- Not needed when the memory is in the same repository and `MEMORY_CRYPT_KEY` is set.
- Which folders are encrypted comes from the repository's `.gitattributes`. If it can't
  be read, every folder the agent writes to counts as encrypted. A file found encrypted
  is written back encrypted.
- Without a key, an encrypted file is left out, never shown as noise. With a key that
  can't be used, the notes tools and the repository's tasks are off, and the log says so.

## The notes folder

The same notes can be a folder of the server instead of a repository on GitHub: the
config sync folder of claude-code-kit in its Syncthing mode (the kit's default), which
[Syncthing](https://syncthing.net) keeps the same on your computers and on the server, in
seconds and with no git host. The agent then reads and writes plain files there.

```bash
COMPOSE_FILE=docker-compose.yml:compose/kb.yml:compose/syncthing.yml
# sets NOTES_DIR=/notes for the agent; NOTES_WRITE and TASKS_STORE=github work as above
```

`compose/syncthing.yml` adds a Syncthing container, running as the agent's user, whose web
page stays on the server's loopback (`ssh -L 8384:127.0.0.1:8384 <server>`, then
`http://127.0.0.1:8384`): pair your computers there and share their `~/.claude-sync` with
the folder ID `claude-sync`. The knowledge base indexes the folder's `knowledge/` and
`assistant/facts/` from it, again every `KB_PULL_SECONDS`.

- Every folder, file and rule of the table above is the same, minus the commits: a note is
  a file written at once (never half of it), and a write made against a version of a file
  (a reminder done, a handoff moved, a pr-watch record) is refused when the file changed
  meanwhile, as GitHub refuses it.
- The hub looks for what Syncthing brought every `NOTES_DIR_POLL_SECONDS` (5): one look at
  each file's size and date, a read only of what changed. The app sees a change from one of
  your computers within seconds.
- The files are in clear on the server, as on your computers. The memory's notes go only
  to a folder that stays private: one the folder's `.gitattributes` encrypts for its git
  copy, or any folder with `NOTES_DIR_PRIVATE=true` when it never goes to a git host
  (never with the bridge below, which pushes the folder to one).
- `NOTES_REPO` and `GITHUB_TOKEN`, when set too, still serve what lives on GitHub alone:
  pr-watch's shared snapshot, on its own branch.
- A computer that can't run Syncthing (a work computer whose IT forbids it) can stay on
  git: `COMPOSE_PROFILES=bridge` starts the config sync's bridge, which clones `NOTES_REPO`
  into the folder (unlocked with `NOTES_CRYPT_KEY` when it encrypts folders), then every
  minute commits what Syncthing brought, merges what the git computers pushed and pushes the
  result. `GITHUB_TOKEN` must be allowed to write that repository. Start it before you add
  the folder in Syncthing, so the folder begins as the repository's copy.

## What is not there

- No task without a chat channel or a push channel (`NTFY_URL`), and no answer to a
  push: what needs your yes is not parked by a task sent through ntfy.
- A file the assistant made during a task is sent in a chat, not attached to a push
  notification.
- Seconds: tasks are checked once a minute (`TASKS_POLL_SECONDS`).
- One list of tasks per agent: there are no separate users.
