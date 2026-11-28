# AGENTS.md

Notes for any coding agent (and person) working in this repository.

## Setup

```bash
python3.12 -m venv .venv && . .venv/bin/activate   # or: uv venv && uv pip install ...
pip install -e ".[dev]"
```

## Checks (all three must pass, CI runs them)

```bash
ruff check .
ruff format --check .        # `ruff format .` to fix
pytest -q
```

Tests never touch the network: HTTP goes through `respx`, the model through `FakeLLM` in
`tests/conftest.py`. If your shell exports `GITHUB_TOKEN`, `ANTHROPIC_API_KEY` or other
settings, tests that build `Settings` clear the ones they care about; when in doubt run
`env -u GITHUB_TOKEN pytest -q`.

## Layout

```
src/intelligent_home_agent/
  main.py           FastAPI app: /v1/ask, /v1/briefing, /v1/files, auth, tool registry
                    wiring, the list of what waits for the user's go under a reply
  agent.py          tool-use loop: files, long results, taint tracking, memory scrubbing,
                    displays (voice, notification, chat), journal hook
  llm.py            provider interface (LLMClient, LLMResponse), the Anthropic client and
                    the OpenAI-compatible one (OpenAI, Mistral, Ollama...)
  engine.py         Claude on a Claude subscription (ENGINE=subscription): a turn run by
                    Claude Code through the Agent SDK, the tools still run by the registry;
                    subscription_first and SubscriptionFirst for the server's own model
                    calls; engines.py builds one engine per model (docs/subscription.md)
  prompts.py        system prompt, built from what is configured
  i18n.py           every word the code says to the user, per language
  ha_client.py      the Home Assistant REST client behind tools/home_assistant.py
  activities.py     outdoor activity catalog (stdlib only, used by scripts/setup.py)
  activity_alerts.py  a message when a good window is coming for an activity: the watch,
                    its tools, what it sends with main.tell_user (docs/outdoor.md)
  config.py         settings (env / .env)
  conversations.py  conversation state: messages, files (Attachment), writes waiting for
                    the user's go (Proposal), pending Home Assistant confirmations; what
                    of a chat is saved in DATA_DIR (ConversationStore.save, FileStore)
  config_crypt.py   git-crypt as a codec, for a memory or notes kept in an encrypted
                    repository
  tasks.py          tasks the agent starts by itself: TaskRunner (a job of the app),
                    TaskReports; main.run_task and run_digest answer them (docs/tasks.md)
  deliver.py        where a report written with nobody asking goes: ReportChannel
                    (a chat first, then ntfy), Delivery, Outbox (GET /v1/tasks/reports)
  chat.py           a chat with the agent in a messaging app: the ChatChannel interface
                    (docs/chat.md); whatsapp.py (through a WAHA gateway) and telegram.py
                    (a bot, the Bot API) are its two channels
  chat_session.py   the agent in such a chat, the same for every channel: answers,
                    what waits for the user's go sent as a choice to tick, the votes
                    that run it; ChatReports plugs a chat into deliver.py
  transcription.py  voice messages as text, on the server (the "voice" extra)
  speech.py         voice notes answering them: the Speaker interface, ElevenLabs first
  progress.py       news of work running in the background, said in the chat
  jobs.py           coding jobs handed to a subagent (docs/jobs.md): JobStore, JobRunner,
                    the Backend protocol; jobs_claude_code.py (the coder container) and
                    jobs_managed.py (Anthropic Managed Agents) are its two runners
  coder_approvals.py  Claude Code's permission prompts in the coder, asked to the user
  coder_sessions.py   every Claude Code session of the coder (coder/sessions.py reads
                    their transcripts): listed, answered, their news told to the user
  review.py         the nightly review: a quiet coding job over the day's journal
                    (docs/review.md); curation.py turns its lessons into notes
  leaks.py          keeps what a request holds out of text the model writes for the outside
  journal.py        one line per request, per day, in DATA_DIR/journal
  drive_content.py  the text inside the files of the drives (tools/drives.py), indexed
                    for search; scanned PDFs read by the model where the provider can
  office.py         Word, Excel, PowerPoint, OpenDocument and iWork files as text or preview
  icloud_web.py     the iCloud session behind Reminders, Notes and Find My, and its
                    login by hand (python -m intelligent_home_agent.icloud_web) or from
                    the chat (ICloudLogin: icloud_login, and the one-time page main serves)
  notify.py         ntfy push
  shared_links.py   short-lived public links to a picture (reverse image search)
  guides.py         the guides app (docs/guides.md): its store and pages under
                    /guides/<token>/; guides_static/ is the page (no build step),
                    guides_words.py its words per language (app.json), meals.py the
                    food journal, assistant_notes_app.py the coding notes in the app
  home_devices.py   devices driven without Home Assistant (Hue, Devialet, Android TV,
                    Apple TV and HomePods, Nuki, Netatmo, PetKit, a car), each on with its
                    settings; unofficial libraries are optional extras
  departure.py      POST /v1/departure: what is still unlocked or on, fixes parked
  pet_alerts.py     the pet supplies watched and pushed through ntfy
  tools/base.py     Tool and its flags, ToolContext, ToolRegistry (the rules live here)
  tools/proposals.py     run_proposals, propose_action, propose_plan...: the user's go
  tools/long_results.py  read_result_part, for results too long for one read
  tools/memory.py        facts kept about the user, in a local file or a repository
                         (TextFile: LocalFile, GitHubFile); procedures.py, turned_down.py
                         and past_conversations.py sit beside it (docs/memory.md)
  tools/            one module per capability, each with a build_*_tools() factory
scripts/setup.py         the wizard: interactive .env writer (stdlib only). A short
                         essential path, then one menu of optional features (FEATURES,
                         ask_features); run on an existing .env it adds to it
scripts/                 build_shortcuts.py (Siri Shortcuts, macOS), mcp_login.py (a
                         connector's browser login), jobs_setup.py (Managed Agents),
                         mcp_bridge.py (a stdio MCP server on the user's own computer,
                         served over the tailnet; mcp_bridge_mac.sh keeps it running),
                         browser-auth.sh (the remote browser's login page),
                         browser-check.sh and browser-signals.sh (whether Chrome answers,
                         what a bot check sees), drive-renew.sh (a drive's login renewed),
                         and one login or pairing script per device that needs it
compose/                 one Compose file per optional container or way to reach the
                         agent, picked by COMPOSE_FILE (COMPOSE_ORDER in scripts/setup.py
                         is their order); browser*.yml, vpn.yml and browser/ are the
                         remote browser (tools/browser.py, tools/vpn.py,
                         tools/home_exit.py, browser_signals.py, docs/browser.md)
coder/                   the coder container (its own image, compose/coder.yml): Claude
                         Code for the coding jobs; agents/coder.md holds its house rules,
                         environments/coder.yaml the Managed Agents sandbox
scripts/update.sh        git pull and rebuild on the server, the coder left running
                         unless it changed (docs/jobs.md)
docs/setup.md            the guided path: six steps, then one line per optional feature
docs/settings.md         every setting, in the order of setup.md and .env.example
docs/<feature>.md        one page per feature, all starting with the same five-row table
tests/                   pytest, no network; test_docs.py keeps the docs in step with
                         config.py (settings, links, the pages' common start)
```

## Conventions

- Python 3.12+, type hints, `from __future__ import annotations`, line length 100.
- A tool is a `Tool(name, description, input_schema, handler)`; its factory returns `[]`
  when it isn't configured, so the registry and the prompt only show what works.
- Errors meant for the model are `ToolError`; anything else is logged as a crash.
- Security rules are flags on `Tool`, enforced in `ToolRegistry.run` and `Agent`; see
  "Tool flags" below. Never weaken them, the entity policy in `tools/home_assistant.py`,
  or the later-turn confirmation for sensitive domains, without a test that shows why.
- There is one mechanism for "this waits for the user's go": the registry parks the call
  and `main.with_waiting` lists it under the reply. Don't build another one in a tool.
- New settings go in `config.py`, `.env.example` (with a comment, in its feature's
  block) and `docs/settings.md`: `tests/test_docs.py` fails otherwise. Ask for them in
  `scripts/setup.py` if a new user needs them.
- A new way to reach the agent is a file in `compose/` that adds to `docker-compose.yml`,
  its name in `COMPOSE_ORDER` and a choice in `ACCESS` in `scripts/setup.py`, and a row in
  docs/setup.md, step 4.
- New user-facing words go through `i18n.py` (English first, French kept up to date).
- The product is for anyone: nothing may assume one country, language, provider or
  habit. Where several common ways exist, make it a setting and document the others.
- Test data stays fictional: `0.0, 0.0` or famous public places, names like "Sam" or
  "Jo", `example.com` addresses, `192.0.2.x` or `192.168.1.50` and up.
- Docs: plain and short; say what works and what doesn't, and what was never run
  against the real service.

## Tool flags

A request is *tainted* once it read content written by others. `ToolContext.tainted` is
true after a tool with `taints` (private content: `ctx.private_read`), `reads_pages`
(`ctx.page_hosts`) or `reads_web` (`ctx.web_read`) ran, when the user sent a file, or when
the caller says so. Calls of one batch were all decided before any ran, so a taint applies
from the next batch on. After a tainted request only the question, the reply and the names
of the tools used stay in memory.

| Flag on `Tool` | Meaning |
|---|---|
| `taints` | Output is private content written by others (mail, calendar, an account). |
| `reads_pages` | Output is a web page; the handler records its site with `ctx.read_page(host)`. |
| `reads_web` | Output is written from public web pages (a search answer): others' words, nothing private. |
| `needs_clean_turn` | Acts on the home or writes: in a tainted request (or a reply quoting a message) it is parked for the user's go instead of run. |
| `never_park` | With `needs_clean_turn`: refused instead of parked (`run_proposals` itself). |
| `needs_user_request` | Destroys something: in a scheduled task it waits for the user (parked) or is refused. |
| `proposable` | May be parked even without `needs_clean_turn`; also parks in a repeating task. |
| `always_propose` | Parked even in a clean request: the user always sees it first (connector writes, plans). |
| `runs_shown_writes` | Only runs what the user was already shown, so it works in a reply quoting the list. |
| `describe` | `async (args) -> str`: the action in one line for the user, built by the code (use `i18n`). Default: the tool's name and every argument. `describe_whole(label)` shows each argument. |
| `vet` | `(args, ctx)`, sync or async: raises `ToolError` for what could never run, before it is parked. |
| `already_done` | `async (args, ctx) -> dict \| None`: what the user already did that the write would repeat (an event already in a calendar, an email already sent). Found, the write neither runs nor parks, the model gets it, and the request counts as having read private data; `EVEN_IF_DONE` in the schema lets the user insist. A `ToolError` in the check leaves the write as it was. |
| `multiline_args` | Argument names that may hold line breaks (shown as ⏎, needs `describe`). |
| `clean_runs_in_tasks` | In a repeating task's run, refused with a note that later runs start clean. |
| `starts_job` | Starts a coding job on `args["repo"]`: a task whose `jobs:` line covers it (`ctx.job_grant`, `JobGrant`) runs it without the user's go, while the run read nothing, a few per run. |
| `writes_from_data` | With `starts_job`: the code writes the job's request from data it reads itself (the model gives only the repository), so the grant still covers it after reads. |

Parking: `ToolRegistry.run` stores a `Proposal` (tool, exact arguments, summary) in the
conversation and adds a `{"type": "proposal", "number", "summary"}` action; the tool
returns `{"status": "waiting_for_the_user"}` to the model. `main.with_waiting` writes the
numbered list under the reply and marks the proposals shown; only shown ones can run, and
only through `run_proposals` in a later turn that read nothing. A handler can ask for the
same by raising `ParkInstead` (a search after a private read), or park another tool's call
with `park(tool, args, ctx)`.

`ToolContext` (one per request) carries: `conversation` (with `files`, `proposals`,
`long_results`), `actions` (what the client or `main` does after the reply: `reminder`,
`proposal`, `written`, `share_file`, `question`), the taint state above, `leaks` and
`keep_in(text, "query" | "address")` for text that leaves, `offered_urls`, `named_hosts`
and `free_site()` for browsing tools, `scheduled`, `repeating`, `quoted`, `approved_plan`,
`approving`, `answerable`, `calendar_places`, `job_grant`, and `cleanups` (awaited when the request
ends).

A handler returns JSON-able data or a string; an `Attachment` (the model reads the file);
or `WithImage(data, image)` (data plus a picture). Results over 12 000 characters are kept
apart automatically. To hand a file to the user: `ctx.conversation.keep_file(Attachment(
name, mimetype, data, origin="agent"))` then `ctx.actions.append({"type": "share_file",
"name": kept.filename})`.

## Porting or adding a feature

One capability is one module in `tools/` plus its wiring. Do every step; skip one only
when it truly doesn't apply, and say so in the pull request.

1. **`src/intelligent_home_agent/tools/<feature>.py`**: a client class if it talks to a
   service, and `build_<feature>_tools(...) -> list[Tool]` that returns `[]` when the
   feature isn't configured. Set the flags from the table above: `taints=True` on
   anything that returns text written by others, `needs_clean_turn=True` on anything that
   acts or writes (it then waits for the user's go by itself after a read),
   `needs_user_request=True` on anything that destroys, a `describe` for every write, a
   `vet` for what can be refused before asking. Errors for the model are `ToolError`.
   Take `language` as an argument when the code writes words for the user.
2. **`tools/__init__.py`**: import and export the factory (and its client class).
3. **`config.py`**: the settings, in their own `# --- Feature ---` block, off by default
   (`None`, `[]` or `False`); secrets as `SecretStr | None`; CSV lists as `CsvList` and
   added to `_split_csv`. Files it keeps go under `Path(settings.data_dir)`.
4. **`main.py`, `build_registry`**: `registry.extend(build_<feature>_tools(...))`, behind
   the `if settings...` that says it is configured, before the core tools at the end
   (`build_proposal_tools`, `build_long_result_tools`). Something to open and close goes
   in `lifespan`; something to keep doing in the background (an index kept fresh) is a
   coroutine function appended to `registry.jobs`, which `lifespan` runs and cancels.
5. **`prompts.py`**: one `lines.append(...)` in `_daily_help`, behind
   `if "<a tool name>" in t`, saying when to use the tools; add the tool to
   `_PRIVATE_SOURCES` when it has `taints`. A briefing section goes in `BRIEF_SECTIONS`
   (`config.py`) and `_brief_sources`.
6. **`i18n.py`**: every word the code itself says to the user (a `describe` line, a
   message `main` sends), as a field of `Strings`, English first, French kept up to date.
   Text for the model (tool descriptions, `ToolError`, results) stays in English.
7. **`.env.example`** and **`docs/settings.md`**: every setting, with a comment, empty or
   commented out, in the feature's block (both files follow the order of docs/setup.md).
8. **`docs/<feature>.md`**: starts with the five-row table every page has (**What it
   does**, **What you need**, **Settings**, **Check it works**, **Verified**), then how to
   get the credentials and what the agent may and may not do. "Verified" says plainly
   what was run against the real service and what was only tested against a fake. Add a
   row for it in docs/setup.md under "Then add what you want", in its group.
9. **`README.md`**: a bullet under "What it does", in its group; a row in the security
   model's table when the feature writes, sends data out or reads content written by
   others; a line under "Not verified yet" for what was never run for real. Settings do
   not go in the README: only the essentials are listed there.
10. **`scripts/setup.py`**, when a new user needs it: an `ask_<feature>(p, env)` function,
    an entry in `FEATURES` (the one menu of optional features) and in the `steps` of
    `ask_features`, the keys in `GROUPS` (and in `SECRET_KEYS` when secret). A sidecar is
    `add_file(env, "<name>")`, an optional library `add_extra(env, "<extra>")`. Don't add
    a question to the essential path. `tests/test_setup.py` feeds the answers in order
    (`essentials(features="<feature>")`, then the feature's answers): add yours there.
11. **`tests/test_<feature>.py`**: no network (`respx` for HTTP, `FakeLLM` for the model).
    Cover the handler, each refusal, and through `ToolRegistry.run` that a write parks
    after a read and runs through `run_proposals`. Add the tool names to
    `test_registry_only_has_configured_tools` in `tests/test_api.py` (absent when not
    configured) and to `ALL_TOOLS` in `tests/test_prompts.py`.
12. **`pyproject.toml`** for a new dependency (with a comment saying what needs it; an
    optional extra when it is heavy or niche, the feature staying off without it), and
    the `Dockerfile` or a file in `compose/` for a system package or a sidecar (then its
    name in `COMPOSE_ORDER`, `scripts/setup.py`).

When the feature comes from another codebase, the same twelve steps apply, plus: rename
the package, replace every example with a fictional one, translate comments and fixtures
to English, move user-facing words to `i18n.py`, call the model only through `LLMClient`
(`response.content` is a list of dict blocks, never SDK objects), turn what was
hard-coded for one vendor or one country into a setting, and keep every security rule
with its tests.

The sections below are the same recipe for four particular kinds of feature: a channel
for what the agent says by itself, a chat channel, a model provider, an outdoor activity.

## What survives a restart

Everything kept is under `Path(settings.data_dir)`: `journal/`, `conversations/` and
`files/` (chats only: `main.save_conversation`, `restore_conversations`, `file_store`),
`memory.md` and `procedures.md` (unless `MEMORY_STORE=github`), `turned-down-alerts.json`,
`activity-alerts.json`.
`tasks/` (unless `TASKS_STORE=github`), `tasks-done.json`, `tasks-reports.json` and
`task-outbox.json` (which tasks ran, their last reports, what was sent).
`jobs.json`, `progress-durations.json` and `review-done.json` (coding jobs, how long
they took, the last night reviewed).
`coder-sessions.json` (what was already told of the coder's sessions).
`pet-alerts.json`, `car-left.json` (the car check's last stop), `icloud-web/` (the iCloud session), `whisper/` (the speech model),
`claude/` (Claude Code's own files with `ENGINE=subscription`), `drive-trash/` (copies of
what was deleted from a drive), `investments.session` (the broker's session, encrypted),
`guides/` (the guides app and its food journal). docs/settings.md lists them for the user:
add yours there.
A feature that keeps a file follows the same pattern: written through a temporary file,
mode 600, named by the code and never by what a client or a model sent. What must reach
every request's prompt (as the memory does) is added to `main.Kept.prompt_text`, which is
the `memory=` hook of `Agent`; that text is also registered with the leak guard.

## Adding a channel for what the agent says by itself

A task's report leaves through `app.state.delivery` (`deliver.Delivery`). A new channel
(a chat) is a class with the attributes of `deliver.ReportChannel` (`name`, `display`,
`conversation_id`, `reaches`) and `async send(title, text)`. Put it first in
`main.build_delivery` and name it in `main.reports_reach`, which is what turns the
tasks on; name it in `main.jobs_reach` too, which turns the coding jobs on. With a
`conversation_id`, tasks run in that conversation and may park writes for the user's
go there (`main.answer_task`), and a coding job's report and a permission prompt of
the coder land there too (`main.report_job`, `ask_coder_permission`); with `None`
(ntfy) nothing is parked.

## Adding a chat channel

A messaging app is a class with the methods of `chat.ChatChannel`: it brings the
user's messages (`ChatHandler.answer(text, files, quoted)`), sends text, files and
choices (`send_choices`, whose ticks come back through `ChatHandler.chose`), and may
show typing and marks. Build it in `main.build_channels` behind its settings;
`chat_session.ChatSession` does everything else and `ChatReports` makes it the first
way out for tasks. Three rules: only the user reaches the handler (drop anyone
else's messages, votes and taps before anything reads them); a message that quotes
or forwards another says so (`quoted` "own" or "other"), so its writes wait; sending
fails with `httpx.HTTPError` and never shows a secret (see `TelegramError`). Its words
for the user go through `i18n.py`, its tests through `respx`.

## Adding an LLM provider

A server that speaks the OpenAI Chat Completions API needs no code: add it to
`OPENAI_COMPATIBLE` in `llm.py` and to `MODELS` in `scripts/setup.py` (a test keeps the two
in step), and a row in the table of docs/setup.md, step 2. For another API:

1. In `llm.py`, write a class with `async def create(self, **kwargs) -> LLMResponse`.
   It receives `model`, `max_tokens`, `system`, `tools` (`name`, `description`,
   `input_schema`) and `messages` in the Messages format used throughout the code
   (`text`, `tool_use`, `tool_result` blocks, plus `image` and `document` for files; text
   blocks and tools may carry a `cache_control` marker to drop when the vendor has no
   prompt caching; `tool_choice={"type": "none"}` asks for words only). Convert to the
   vendor's format and back;
   map the stop reason to `end_turn`, `tool_use` or `max_tokens`.
2. Make `build_llm_client` return it, and add its name to `PROVIDERS`. Add it to
   `WEB_SEARCH_PROVIDERS` only if it can run the
   server-side search tool used by `tools/web.py`; otherwise web search stays off.
3. Add a test with a fake vendor client covering a tool call round trip.

## The subscription engine

With `ENGINE=subscription` a turn runs in Claude Code (`engine.ClaudeCodeEngine`), which
calls the tools back one at a time through `Agent._run_tool`: the registry and its flags
decide exactly as on the API, so a tool needs nothing special. Two things to know:

- A model call of the server's own (a search answer, a scan to read, a summary) should go
  to the plan first: pass `SubscriptionFirst(subscription_engine(settings, model), llm)`
  where an `LLMClient` is expected (plain prompts go to the plan, anything with tools or
  files to the API), or call `subscription_first(engine, on_subscription, on_api)` when
  the run needs one of Claude Code's own tools (`builtin=["WebSearch"]`, `["Read"]` with
  `files=`). Those are held by `BuiltinGuard`; never allow another one without a guard
  and a test.
- Without an API key the API client is `engine.NoApi`, whose `create` raises `NoApiKey`:
  a tool that calls the model turns it into a `ToolError`, and a tool that only works on
  the API (it needs `llm.files`, a server-side tool) must stay unregistered then.

Tests use a scripted stand-in for the SDK (`tests/test_engine.py`), so they pass without
the `subscription` extra installed.

## Adding an outdoor activity

Add an `Activity` to `CATALOG` in `activities.py`: kind `weather` with limits (rain,
wind, temperature, visibility) is enough for `get_outdoor_forecast` to handle it. Kinds
`wind` and `surf` reuse the per-spot tools. Add aliases in the languages you know.
An activity in the catalog can be alerted on with nothing more (`activity_alerts.py`);
its name in another language goes in `activity_names` (`i18n.py`). A source of measured
wind is a class in `tools/live_wind.py`, named in `config.LIVE_WIND_SOURCES`.
