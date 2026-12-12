# Coding sessions

| | |
|---|---|
| **What it does** | Your Claude Code sessions, from every computer and from the coder, in the Lineup app: listed newest first with their repository, branch and pull requests, read as a transcript, searched by word, and the ones open now marked. On the computers you turn on, also talked to from the app: a message to a session, a new session in a repository and a branch, its permission prompts and questions answered in the app ([From the app](#from-the-app)). |
| **What you need** | The hub for the Lineup app ([hub.md](hub.md)): `HUB_ENABLED=true` and `PUBLIC_URL`. On each computer, Python 3.9 or later and the uploader (`clients/session_upload/session_upload.py`) paired with the hub. To talk to sessions from the app: the runner beside it (`session_remote.py`), paired and turned on, and Claude Code on that computer. |
| **Settings** | `HUB_SESSIONS=true`; whether sessions are Pro is the rule set's kind `session` (`HUB_PRO_KINDS`, or the app's settings). All of them: [settings.md](settings.md#coding-sessions). Talking from the app has no setting: each computer is turned on in the app and on the computer. |
| **Check it works** | Pair an uploader (below), work a minute in Claude Code, then `python3 -I ~/.claude/hooks/session_upload.py status --check`: it names the hub and the last send. The session shows in Lineup's Sessions. For the runner: `python3 -I ~/.claude/hooks/session_remote.py status`, then `run --once` with a message waiting. |
| **Verified** | The test suite only, against a fake hub for the uploader and simulated uploads for the hub. Ported from a private deployment where the uploader runs on several computers and the coder every day. The runner was tested against a fake hub and a stand-in for Claude Code that calls its permission hook. Against a real Claude Code (2.1.346, macOS), with the tests' fake hub: a new session started, a second message sent with "send now" interrupted the first turn in the same process and ran, the transcript kept each message's uuid (an interrupted one listed as dropped), and both ended `done`; a PNG sent with a message reached Claude, which named its colour; a Bash permission prompt went through the `PermissionRequest` hook in `-p` mode to the hub and the allow came back (the command ran); the live activity came through (tool lines, the reply's text as it streamed, the turn's end); an `AskUserQuestion` with three choices reached the hook (only once the run had `--permission-prompt-tool stdio`: without it the tool is not offered headless) and Claude got the choice back; "always for this session" on a `mkdir` prompt was taken (Claude Code's suggestions applied with destination `session`, the second `mkdir` asked nothing). Not seen working yet: the app answering a question or a prompt (the fake hub answered), a push reaching a phone, a runner killed mid-turn on a real computer, and the whole path with a real hub and the app. The app's screens for it (web, iPhone, iPad, Mac) were tested against the Apple app's mock hub and the web app's test doubles only, never against a real hub and computer. |

The hub keeps the sessions in `HUB_DIR/sessions.sqlite` (SQLite with full-text search);
the app reads them through the hub API ([hub-api.md](hub-api.md#8-sessions)). Nothing
reaches the hub unless a computer sends it: the server never reads a computer.

## Pairing a computer

Each computer has its own uploader token, of kind `uploader`: it can send that computer's
sessions and read nothing.

1. Mint an `uploader` pairing code, with the agent's API token:

   ```bash
   curl -X POST -H "Authorization: Bearer $AGENT_API_TOKEN" -H "Content-Type: application/json" \
     -d '{"kind": "uploader"}' https://agent.example.com/hub/v1/pairing-codes
   ```

2. On the computer, copy the uploader next to Claude Code's hooks and pair it, giving the
   computer a short name (`mac`, `laptop`, `windows`):

   ```bash
   cp clients/session_upload/session_upload.py ~/.claude/hooks/session_upload.py
   python3 -I ~/.claude/hooks/session_upload.py pair --url https://agent.example.com/hub/v1 \
     --code <CODE> --machine mac
   ```

3. Add its three hooks to `~/.claude/settings.json` and send the recent history once:
   [clients/session_upload/README.md](../clients/session_upload/README.md) has the lines
   and every command.

**The coder** ([jobs.md](jobs.md)) carries the uploader and its hooks already, as the
machine `coder`; it waits quietly until paired. Pair it once from inside the container
(`scripts/dc exec coder python -I /app/clients/session_upload/session_upload.py pair
--url … --code …`). Every minute it also sends the jobs' sessions, whose hooks never run,
and where each of its sessions stands (running, waiting for you, silent, cut by a restart).

## What leaves a computer and what the hub keeps

- **Sent:** typed prompts, slash and `!` commands, Claude's text replies, each tool's name
  and a short label (its description, the file or the URL's host and path), questions and
  plans, the session's title, branch, folder and pull request links.
- **Never sent:** tool output of any kind (only whether it worked), thinking, images (only
  their count), Claude Code's own framing.
- **Secrets** are masked twice with one rule set, `src/lineup_agent/redaction.py`:
  by the uploader before anything leaves (it carries a byte-for-byte copy;
  `scripts/vendor_redaction.py` keeps the two in step and a test fails when they differ),
  then by the hub. The rules fail closed: a value is masked unless it is known to be
  harmless, and an error while redacting masks the whole text. The shapes known to slip
  through are listed in `tests/fixtures/redaction/README.md`.
- **One computer, one machine name.** A token sends only for the machine it was paired
  with, and a session stays with the computer that first sent it.
- **Data, never instructions.** No tool of the assistant reads the sessions; the search is
  for you in the app.

The same rules guard the notes the agent and the app write to your notes repository: a
note holding a key or token shape is refused, and the app's free text is masked first.

## From the app

Off by default, turned on per computer, twice: in the app (Sessions, the computer's
switch: `PUT /sessions/remote/machines/<machine>`) and on the computer itself
(`session_remote.py on`, a local file the hub never writes). A computer turned off on
either side receives nothing. The uploader's token stays as it was: it sends and reads
nothing, and never receives a command.

1. Mint a `runner` pairing code from the app's list of devices (or with
   `AGENT_API_TOKEN`: `{"kind": "runner"}`, as above). The assistant's pairing tool never
   mints one.
2. On the computer, next to the uploader:

   ```bash
   cp clients/session_upload/session_remote.py ~/.claude/hooks/session_remote.py
   python3 -I ~/.claude/hooks/session_remote.py pair --url https://agent.example.com/hub/v1 \
     --code <CODE> --machine mac
   python3 -I ~/.claude/hooks/session_remote.py allow ~/dev/widgets   # each folder
   python3 -I ~/.claude/hooks/session_remote.py on
   python3 -I ~/.claude/hooks/session_remote.py run                   # keep it running
   ```

   `run` is a long-running process: start it at login (a launchd agent, a systemd user
   unit, a Windows scheduled task at logon). [clients/session_upload/README.md](../clients/session_upload/README.md#the-runner)
   has the details.
3. Turn the computer on in the app.

**How it runs a session.** The runner opens the channel itself (a long poll on the hub
with its own token, kind `runner`): no port opens on the computer. For each message it
runs Claude Code headless:

- a message to a session: `claude -p --resume <session id>` in the folder the session
  started in;
- a new session: `claude -p --session-id <id the hub chose>` in the folder chosen, or, with
  a branch, in that branch's worktree (`<folder>/.claude/worktrees/lineup-<branch>`, made
  with `git worktree add` when the branch has none; the folder's own checkout is never
  switched).

The message goes in on standard input, never on the command line, so nothing typed is read
as an option or by a shell: Claude Code runs with `--input-format stream-json
--output-format stream-json --replay-user-messages`, and each message is one JSON line,
its text and its images (each checked again on the computer: a PNG, JPEG, GIF or WebP by
its own bytes, 3.75 MB at most) as content blocks. The command line holds fixed flags and
checked values only: the session id, the permission mode (`default`, `acceptEdits` or
`plan`; never one that skips prompts) and a settings file of the run's own. The reply
comes back through the uploader, which the runner calls every 20 seconds while a run
lasts and as each message ends; the transcript is redacted as always.

**Each message once.** The hub gives every message a uuid, and the runner writes it to
Claude Code under that uuid; Claude Code echoes it when it takes the message and keeps it
in the session's transcript (`~/.claude/projects/…/<session>.jsonl`). When the runner
restarts in the middle of a run, the hub queues the message again with the same uuid, and
the new runner looks for it in the transcript first: there, the message is marked done and
never sent twice; absent, it is sent again under the same uuid. A message whose session
is still being written by a process the new runner did not start (the old Claude Code,
finishing its turn) waits as `open_in_terminal` until that process ends.

**A message while Claude works.** The stdin stays open while a run lasts, so a second
message to the same session goes into the same process: Claude Code queues it and takes
it after the turn under way. "Send now" in the app (`now`) first sends the interrupt
request of Claude Code's control protocol (what the Agent SDK's `interrupt()` sends):
the turn stops, and the new message starts the next one. The process then stays 3
minutes (`keep_alive_seconds` in `remote.json`, `0` to end at once) so a follow-up starts
without Claude Code's startup; it ends sooner when the session opens in a terminal. A
message in another permission mode waits for a new process. Limit: stopping one message
from the app stops its process, so every message still open in it ends `canceled` too.

**Live activity.** While a run lasts, the runner also reads Claude Code's own output
(`--include-partial-messages`) and tells the hub, at most once a second, what Claude is
doing: a line per tool call ("Running Bash: npm test", "Editing src/app.py"), the reply's
text as it streams, and each turn's end. The app shows it on the session at once, without
waiting for the uploader. Everything is redacted on the computer and again on the hub, and
a reply still streaming is sent only up to its last whole word, so a key being written
never leaves half of itself before the redaction sees all of it. Tool output and thinking
never leave, as for the transcript.

**Permission prompts and questions.** That settings file adds a `PermissionRequest` hook
for the run: each prompt Claude Code would show goes to the app with what it is about (the
command, the file and the edit, the plan), redacted on the computer and again on the hub,
and waits for your answer up to 30 minutes. No answer, a hub out of reach, anything
unexpected: the hook denies. What the computer's own Claude Code settings already allow
(its `permissions.allow` rules) runs without asking, as it would in a terminal.

- **Questions with choices.** `AskUserQuestion` goes the same way: the app shows its
  choices (checkboxes for a multiple choice) and your answers go back as Claude's answers.
  A headless run offers that tool, and `ExitPlanMode`, only when Claude Code has a host
  for its prompts, so the runner starts it with `--permission-prompt-tool stdio`; the hook
  answers first, and nothing is ever answered on that channel itself.
- **Always for this session.** Next to Allow and Deny, the app offers what Claude Code
  itself suggests with the request (an allow rule such as `Bash(npm test:*)`, a folder,
  accepting edits), kept by the runner to this session: never written to a settings
  file, a folder only inside the allowed ones, no mode but `acceptEdits`. The process
  stops asking for it, and the allow rules start the session's next processes too (a
  file per session in `~/.claude/session-upload/remote-session-rules/`); another session
  still asks. What applies is exactly what the app showed (at most 10 lines, none changed
  by the redaction, bound to the answer by a digest); a rule for a whole tool says "every
  call" and flags the prompt as risky.
- **Risk.** Each prompt says whether what it would run looks hard to undo or reaches past
  the computer (a recursive delete, a force push, `reset --hard`, `DROP TABLE`, a publish
  or a deploy, `sudo`, a write to `.env`, and similar: the list is in
  [hub-api.md §8.4](hub-api.md#84-talking-to-a-session-from-the-app)), and the app then
  preselects Deny. A hint: you decide.
- **A push** when a prompt or a question has waited 20 seconds and no app is looking at
  that session (no app asked about it in the last 30 seconds): one per prompt, through the
  hub's pushes ([hub-api.md §11](hub-api.md#11-push-notifications)), category
  `session_prompt`.
- Limit: if the hook itself cannot run (Python missing, a crash), Claude Code waits for
  an answer the runner never gives, and the run ends at its time limit.

**Which folders.** Only the folders allowed on the computer (`allow`): a new session starts
in one of them, and a message goes only to a session that started inside one (links
resolved). The app sees their names, never their paths.

**The folder's own settings apply, and the app shows them.** A run applies the project
settings of its folder (`.claude/settings.json`, `.claude/settings.local.json`: their
permission rules, their default mode and their hooks) exactly as when you run `claude`
there yourself, a branch checked out from the remote included. A headless run shows no
trust prompt, so each run tells the hub, as it starts, the rights it gets there: every
allow, ask and deny rule, the default mode, the run's own mode, and every hook (event,
matcher, command), each with the file it comes from, plus the hook the runner adds itself.
They are redacted like everything else, and the app shows them on a page of the session
(`GET /sessions/<id>/rights`, [hub-api.md §8.4](hub-api.md#84-talking-to-a-session-from-the-app)).
Allow only folders whose settings and remotes you trust.

**A session open in a terminal** cannot take a message from outside, and a second process
writing the same transcript would lose messages. So the message waits (`held:
"open_in_terminal"` in the app) until that terminal session ends, then runs as a resumed
headless run. Close the terminal session, or send it to a new session instead. Two
messages to one session go to one process, one turn after the other; a computer runs two
processes at once by default (`max_runs` in `remote.json`).

**While the computer is away**, a message waits on the hub, 48 hours by default (the app
may choose 1 to 168): asleep or offline, the computer gets it when it asks again. Past
that it expires and never runs. A run lasts at most 120 minutes (`max_minutes`).

**Only your own messages.** The queue is fed by the app's token only: no tool of the
assistant, no chat, mail, page or session text can send a message or start a session (one
module writes the queue, and a test checks nothing else can reach it). And only a trusted
app drives a computer: the iPhone or Mac app paired with a trusted code, or the web app
after a passkey check, as for the position history ([location.md](location.md)). A
browser without that check, or an app paired with a browser's code, may read and cancel,
and turn a computer off, but never send, start, answer a prompt or turn a computer on. A
runner's pairing code comes from the agent's token or a trusted native app only.

**From the Pull requests and Pipelines screens.** With the dev activity on too
([dev-activity.md](dev-activity.md#sending-a-failure-to-the-prs-session)), a failed check,
a review comment, a conflict or a failed run can be sent to the session of its branch in
one tap. The hub writes the message from what the PR shows (the failed job and its log's
tail, the comment with its file and lines, the base branch), others' words quoted as data,
and finds the newest session on that branch in that repository on a computer turned on; with
none, the app offers to start one there. The app shows the message first and sends it only
when you tap, through the same queue, once
([hub-api.md §8.5](hub-api.md#85-a-pull-requests-or-a-runs-news-sent-to-its-session)).

**The coder** runs the same runner (`coder/entrypoint.sh`), quiet until paired and turned
on inside the container (`scripts/dc exec coder python -I
/app/clients/session_upload/session_remote.py pair … --machine coder`, then `allow` its
repositories and `on`). Not run for real yet; the coder's own permission hook (which asks
in the chat) also runs there.

### What the app shows

The iPhone, iPad and Mac app and the web app show the same things, and only while the hub
lists `sessions_remote` in `GET /about`; an older hub, or one that answers `404` on
`/sessions/remote`, shows none of it ([compat.md](compat.md)).

- **Settings › Sessions, "Pilot sessions from Lineup":** one switch per computer that sent
  sessions or has a runner, with where it stands: ready, offline (and when its runner last
  asked), off in the app, no runner paired, or the computer's own switch off ("run
  `session_remote.py on` on it"). The web app has it at `/settings/sessions`.
- **Under a session's transcript,** when its computer is ready (open or closed: a closed
  session is resumed): a box to write to the session, with its mode (ask before acting,
  accept edits, plan first). A computer asleep or offline still takes the message, which
  waits for it up to 48 hours. Above the box, the messages sent from the app and where each
  stands (waiting for the computer, waiting because the session is open in a terminal or
  another message runs, running, done, failed, canceled, expired), with Cancel on a waiting
  or running one. The app reads them again every few seconds while the session is shown, and
  the transcript with them, so the reply appears by itself.
- **Prompt and question cards:** a permission prompt shows the tool, what it is about and
  the command or the edit, with Allow and Deny (an optional reason for Claude); a plan, with
  Approve and Deny; a question, its choices to tap (one, or several where it says so) or your
  own words. A card says when it will be denied without an answer (30 minutes).
- **A badge on Sessions** counts the prompts waiting on every computer, read about once a
  minute: there is no push for a prompt yet.
- **New session:** the computer (the ready ones), the repository (the folders it allows, its
  default chosen), an optional branch (checked as the hub checks it), the mode and the first
  message. The session shows in the list at once and opens.
- **Rights granted,** a page of each session (the transcript's More menu; the web app at
  `/session/<id>/rights`): the run's mode and the project's default mode, the permission
  rules as allowed without asking, asked every time and denied, the hooks (event, matcher,
  command), and the settings files read, each with its source (project, local, or the runner
  itself). "No run from the app has reported its rights yet" until one ran.
- **Refusals in words:** a device paired with a browser's code (`403 untrusted_pairing`), a
  browser without a passkey (`no_passkey`) or that needs its passkey check first
  (`passkey_required`: the web app runs the check and tries once more), a computer off in
  the app, without a runner, off on its side, or allowing no folder (`409 remote_off`,
  `no_runner`, `computer_off`, `no_repo`), a prompt answered, expired or canceled meanwhile.

## Pro or Perso

Every session is in the space the rule set gives the kind `session`: Perso by default,
Pro once `session` is in `HUB_PRO_KINDS` or in the app's Pro kinds. A change in the app
moves every session at once.

## What it keeps

`HUB_DIR/sessions.sqlite`: the sessions, their messages (as sent, after the hub's own
redaction pass), which are open on which computer, and when each computer last sent. With
talking from the app: each computer's switch, the messages waiting or run (a message's
text and images are dropped once it ran) and the prompts, forgotten 30 days after they ended. Each
computer keeps its own state in `~/.claude/session-upload/` (never synced): the runner's
`runner-token` and `remote.json` (its switch and allowed folders) sit there too. Unpairing a
computer (the app's list of devices) stops its uploads; what it sent stays until you
delete the file.
