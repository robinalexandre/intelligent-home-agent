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
src/lineup_agent/
  main.py           FastAPI app: /v1/ask, /v1/briefing, /v1/files, auth, tool registry
                    wiring, the list of what waits for the user's go under a reply
  agent.py          tool-use loop: files, long results, taint tracking, memory scrubbing,
                    displays (voice, notification, chat), journal hook
  llm.py            provider interface (LLMClient, LLMResponse), the Anthropic client and
                    the OpenAI-compatible one (OpenAI, Mistral, Ollama...)
  engine.py         Claude on a Claude subscription (ENGINE=subscription): a turn run by
                    Claude Code through the Agent SDK, the tools still run by the registry;
                    subscription_first and SubscriptionFirst for the server's own model
                    calls; engines.py builds one engine per model (docs/subscription.md);
                    engine_cli.py installs the program it runs at the first start, pinned
                    (version and SHA-256) and checked (scripts/engine_pins.py bumps a pin);
                    engine_codex.py is the same on a ChatGPT plan (ENGINE=
                    chatgpt-subscription): Codex's app-server, every tool of its own off,
                    the agent's tools as its dynamic tools (docs/chatgpt-subscription.md)
  prompts.py        system prompt, built from what is configured
  plugins.py        the owner's own code loaded at startup (setup(ctx): tools, loops,
                    routes, prompt words, settings) and PERSONA_FILE (docs/plugins.md)
  i18n.py           every word the code says to the user, per language
  when.py           dates and times as people say them ("tomorrow at 9:00", "samedi 28
                    nov. à 9 h"), for every line a person reads; JSON fields stay ISO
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
  main_channels.py  the main chats (MAIN_CHANNELS, chosen in the app: GET/PUT
                    /main-channels): every one gets what the agent says by itself, and a
                    code question asked in several is answered once (MainChats.ask/answers)
  transcription.py  voice messages as text, on the server (the "voice" extra)
  progress.py       news of work running in the background, said in the chat
  jobs.py           coding jobs handed to a subagent (docs/jobs.md): JobStore, JobRunner,
                    the Backend protocol; jobs_claude_code.py (the coder container) and
                    jobs_managed.py (Anthropic Managed Agents) are its two runners;
                    job_reports.py rewrites what a coder said into the user's report
  github_limits.py  GitHub's rate limits, shared by every client of the server's token
  browser_signals.py  what a bot check sees of the remote browser (scripts/browser-signals.sh)
  coder_approvals.py  Claude Code's permission prompts in the coder, asked to the user
  coder_sessions.py   every Claude Code session of the coder (coder/sessions.py reads
                    their transcripts): listed, answered, their news told to the user
  review.py         the nightly review: a quiet coding job over the day's journal
                    (docs/review.md); curation.py turns its lessons into notes
  dreams.py         the night's dream over the day's journal, the memory and the notes,
                    told by the morning briefing (docs/dreams.md); foresight.py what the
                    night learns after it: guesses checked, ideas, a portrait the user
                    adopts (tools/foresight.py, docs/foresight.md)
  typed_hosts.py    a mail, CalDAV or CardDAV server typed in the app (accounts.py), checked
                    again at every connection and connected to at the address checked
  leaks.py          keeps what a request holds out of text the model writes for the outside
  leave_out.py      the topics never raised unasked (DREAMS_LEAVE_OUT): the sentence the
                    system prompt and the meals' model calls carry
  journal.py        one line per request, per day, in DATA_DIR/journal
  loop_watchdog.py  a stuck event loop logs every thread's stack after 30 s and ends the
                    process after 180 s, for `restart: unless-stopped` to start it again
  drive_content.py  the text inside the files of the drives (tools/drives.py), indexed
                    for search; scanned PDFs read by the model where the provider can
  office.py         Word, Excel, PowerPoint, OpenDocument and iWork files as text or preview
  icloud_web.py     the iCloud session behind Reminders, Notes and Find My, and its
                    login by hand (python -m lineup_agent.icloud_web) or from
                    the chat (ICloudLogin, icloud_login and the page main serves)
  notify.py         ntfy push
  shared_links.py   short-lived public links to a picture (reverse image search)
  home_devices.py   devices driven without Home Assistant (Hue, Devialet, Android TV,
                    Apple TV and HomePods, Nuki, Netatmo, PetKit, a car), each on with its
                    settings; unofficial libraries are optional extras
  departure.py      POST /v1/departure: what is still unlocked or on, fixes parked; with
                    its settings also Lineup leaving the home zone and the phone off the
                    Wi-Fi (who_is_home), one check per departure
  pet_alerts.py     the pet supplies watched and pushed through ntfy
  sentinel.py       the home sentinel: rules in code (motion while away, batteries, a new
                    network device) that alert and never act; device names stay data
  autonomy.py       standing approvals: the few writes the user lets run without asking,
                    counted, asked about by the code, applied by ToolRegistry.run
  followups.py      emails followed up: the code watches the Sent folder and the inboxes,
                    asks in the chat, and starts the follow-up's draft on the user's tap
  mail_watch.py     new mail as it arrives: one IMAP IDLE connection per mailbox, the new
                    ids handed to a repeating task's run; MailTold keeps it and the tasks
                    from telling one email twice
  mail_folders.py   a folder suggested for the email the user reads (history of the
                    folders, names, one model call), parked for the user's go in the chat;
                    hub_mail.py serves it to Lineup (docs/hub-api.md §23)
  mail_automations.py  the Lineup app's Mails screen over the standing approvals of mail
                    writes: the rules as sentences, the offers, the activity and its undo;
                    hub_mail_automations.py serves it (docs/hub-api.md §25)
  mail_send.py      a draft sent on the user's own tap on that exact email: its card and
                    digest, the hold that can be cancelled, SMTP, the hourly limit and the
                    sends kept; tools/mail_send.py is its tool, hub_mail_send.py its routes
                    (docs/hub-api.md §27)
  accounts.py       every personal account in one list (docs/accounts.md): .env's copied in
                    at each start, the app's added, paused and removed (DATA_DIR/accounts.json);
                    AccountsRuntime gives the mailboxes and the agenda (LiveCalendar) and tells
                    its listeners of each change, which main.build_registry answers by
                    swapping the mail and calendar tools (ToolRegistry.swap): no restart.
                    oauth.py the Google (PKCE) and Microsoft (device code) sign-ins and the
                    tokens they renew; tools/calendar_google.py and tools/calendar_microsoft.py
                    the two calendar APIs; hub_accounts.py the app's routes (§28)
  guides.py         workout programmes, recipes and step-by-step guides, and the sessions
                    logged (GuideStore, docs/guides.md); hub_guides.py serves them to Lineup
  meals.py          the food journal, its background estimates and each day's advice
                    (MealStore, docs/meals.md); hub_meals.py serves it to Lineup
  watches.py        searches and prices followed across sites (docs/watches.md): the store,
                    the runs, the merge across sites, the rules that speak, the chat's tools;
                    watch_sites.py its sources, one adapter each (a product page, a feed,
                    eBay's API, a site's search page, a site by its domain, any site), the
                    cost cap (Budget); hub_watches.py serves them to Lineup
  hub_location.py   where the user is, from Lineup on their phone: positions, zones, the
                    app's places and the tasks waiting for a zone (docs/location.md);
                    hub_location_history.py keeps the positions of the days chosen, read
                    as stays and moves; hub_lost_phone.py tells the user when a phone on
                    regular tracking goes quiet; hub_locate.py asks the phone for a fresh
                    position with a silent push (a departure off the Wi-Fi);
                    tools/location.py and tools/place_names.py are its tools
  hub_passkeys.py   the web app's passkeys (WebAuthn): enrolled right after pairing only,
                    the check that gives the step-up token a browser needs to read past
                    positions (docs/hub-api.md §2.7)
  hub_backup.py     python -m lineup_agent.hub_backup: a consistent tar of
                    HUB_DIR (docs/hub.md) and of the notes' repository (KB_STORE_DIR); a
                    new file kept there goes in FILES, REBUILT or LEFT_OUT
  kb_store.py       the knowledge base's notes on the server: a bare git repository the
                    agent commits to (dulwich) and kb clones read-only; kb's token; push
                    to a remote, export (docs/knowledge.md)
  hub_chat.py       the chat inside the Lineup app: a chat channel of its own ("lineup",
                    AppChat) run by ChatSession, its thread (chat.sqlite), turns, event
                    stream and the routes; only an app's tap on a card approves there
                    (docs/hub-api.md §20)
  hub_features.py   the optional features the Lineup app checks for (FEATURES, one list):
                    GET /about, GET/PUT /features, HUB_DIR/features.json; a new feature
                    the app shows registers there (docs/hub-api.md §2.5)
  service_switches.py  where a warden runs WhatsApp and the remote browser
                    (deploy/hostinger.yml): the agent asks it, and starts again when its
                    .env changes; hub_whatsapp.py links WhatsApp from the app's QR code,
                    browser_door.py is the browser page's door there (one-time links)
  self_update.py    the server's updates on the user's say-so (docs/updates.md): a release
                    looked for once a day, proposed in the main chats with its notes
                    (release_notes.py), asked of the server's root side (deploy/self_update.py,
                    or the warden and the updater on the Hostinger path), how it went told
                    once; GET/PUT /updates and POST /updates/install for the app
  hub_reviews.py    closes a review run on a computer once its report is in (docs/hub.md)
  hub_portrait.py   what the assistant learned of the user, in Lineup: the portrait line by
                    line, the memory's facts, the guesses (docs/hub-api.md §21);
                    hub_dreams.py its nights, dreams and ideas kept or dropped (§22)
  hub_overview.py   GET /hub/v1/overview, Lineup's Today: built from what the hub serves;
                    a later feature plugs its items into app.state.hub_overview_extras
  lineup_links.py   hub:// deep links and their universal links under /lineup, and the
                    apple-app-site-association that hands them to a self-built app
  hub_sessions.py   the coding sessions the uploaders send (docs/sessions.md): ingest by
                    line offsets, list, transcript, full-text search (sessions.sqlite)
  hub_prs.py        pr-watch's rules as pure functions (waiting, attention, acks, ids);
                    hub_dev.py serves GET /dev and the writes to pr-watch's files,
                    hub_github.py the GitHub refresh and host actions, hub_github_sync.py
                    the server's own GitHub poll, hub_webhook.py GitHub's signed webhook
                    (docs/dev-activity.md)
  redaction.py      the one secret redaction for free text kept or sent (sessions, notes);
                    clients/session_upload carries a byte-for-byte copy
                    (scripts/vendor_redaction.py keeps them in step)
  tools/base.py     Tool and its flags, ToolContext, ToolRegistry (the rules live here)
  tools/capabilities.py  what_i_can_do: the domains of the tools set up, and what runs by
                    itself; a new module that defines tools gets a domain there
  tools/proposals.py     run_proposals, propose_action, propose_plan...: the user's go
  tools/long_results.py  read_result_part, for results too long for one read
  tools/memory.py        facts kept about the user, in a local file or a repository
                         (TextFile: LocalFile, GitHubFile); procedures.py, turned_down.py
                         and past_conversations.py sit beside it (docs/memory.md);
                         memory_notes.py copies it to kb notes (docs/memory-notes.md),
                         in kb_store.py's git repository on the server by default
  tools/            one module per capability, each with a build_*_tools() factory
scripts/setup.py         the wizard: interactive .env writer (stdlib only). A short
                         essential path, then one menu of optional features (FEATURES,
                         ask_features); run on an existing .env it adds to it
scripts/                 build_shortcuts.py (Siri Shortcuts, macOS), mcp_login.py (a
                         connector's browser login), jobs_setup.py (Managed Agents),
                         browser-auth.sh (the remote browser's login page),
                         drive-renew.sh (a drive's login renewed in one command),
                         browser-check.sh (the remote browser answers the agent),
                         private_bridge.py and its setup (run on the user's own computer,
                         docs/private-bridge.md), and one login or pairing script per
                         device that needs it
compose/                 one Compose file per optional container or way to reach the
                         agent, picked by COMPOSE_FILE (COMPOSE_ORDER in scripts/setup.py
                         is their order); browser*.yml, vpn.yml and browser/ are the
                         remote browser (tools/browser.py, tools/vpn.py,
                         tools/home_exit.py, docs/browser.md)
coder/                   the coder container (its own image, compose/coder.yml): Claude
                         Code for the coding jobs, or Codex with JOBS_ENGINE=codex
                         (coder/codex.py); agents/coder.md holds its house rules,
                         environments/coder.yaml the Managed Agents sandbox
clients/session_upload/  the session uploader each computer runs as a Claude Code hook
                         (standard library, Python 3.9+, ruff's target py39 there)
scripts/dc               docker compose with the settings from .env, or from Doppler when
                         there is no .env (docs/secrets.md); update.sh runs through it
scripts/update.sh        git pull and rebuild on the server, the coder left running
                         unless it changed (docs/jobs.md)
scripts/pin_images.py    the third-party images of compose/ pinned by digest, and their
                         bump; ours are published by .github/workflows/images.yml and
                         named next to their build: (docs/deployment.md, "The images");
                         tests/test_images.py keeps the two in step
scripts/api_snapshot.py  the API a release serves, kept in tests/compat/ for the next
                         releases to keep (tests/test_api_compat.py, docs/compat.md);
                         release_check.py what a version tag must carry
docs/compat.md           backward compatibility both ways: the rule, API levels, releases
docs/setup.md            the guided path: six steps, then one line per optional feature
docs/settings.md         every setting, in the order of setup.md and .env.example
docs/<feature>.md        one page per feature, all starting with the same five-row table
tests/                   pytest, no network; test_docs.py keeps the docs in step with
                         config.py (settings, links, the pages' common start)
```

## Backward compatibility, both ways

The App Store app updates itself and servers update when their owner says so, so every app
must work with older servers and every server with older apps ([docs/compat.md](docs/compat.md)).
This is a standing rule for every change:

- **Server:** never remove, rename or retype a route, a field, a value or an error code in one
  go. Add instead; deprecate what must go (`tests/compat/deprecated.json`, marked in
  docs/hub-api.md) and keep serving it for two releases at least. A new request field is
  optional. Something new an app looks for raises `API_LEVEL` (`hub.py`, a row in
  docs/compat.md) or is a name in `features`.
- **Apps (web and native):** feature-detect, never assume a route exists: check `api_level` or
  `features` first, read `404 not_found` as "not on this server" and hide what needs it. Skip
  unknown fields, never fail a whole answer on one field's shape, fall back on unknown values.
- **Checked:** `tests/test_api_compat.py` replays every release's API snapshot
  (`tests/compat/api-<version>.json`) against the code; `web/lineup/src/shared/compat.test.tsx`
  and HubKit's `HubFeatureTests` read an older and a newer server's `/about`. A release tag
  needs its snapshot (`scripts/release_check.py`, docs/compat.md "Making a release").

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
| `already_done` | `async (args, ctx) -> dict \| None`: what the user already did that the write would repeat (the event in their calendar, the email already sent). Found, the write neither runs nor waits, the request counts as having read private content, and the model gets what was found. Skipped on the user's go and when the call passes `even_if_done` (`EVEN_IF_DONE`); a check that raises `ToolError` leaves the write as it was. |
| `multiline_args` | Argument names that may hold line breaks (shown as ⏎, needs `describe`). |
| `secret_args` | Argument names the server's log and the journal write as `***` (a login's one-time code, a key), on top of `journal.SECRET_ARGS` (`code`, `password`, `passphrase`, `secret`) that every tool's are. |
| `own_tap` | Runs only on the user's tap on its own card or poll option, one per tap: never on words, never batched with another such write (sending an email). |
| `card` | `async (args) -> dict`: what the apps show of the exact item approved, read by the code when parked; its `digest` is pinned in the parked arguments (`PINNED_DIGEST`) and the handler refuses when the item changed. |
| `keeps` | A write without the flags above (a draft, a parcel note): `Tool.writes` is true, so once the user's position was read in the request (`ctx.position_words`), arguments holding it are refused. |
| `clean_runs_in_tasks` | In a repeating task's run, refused with a note that later runs start clean. |
| `starts_job` | Starts a coding job on `args["repo"]`: a scheduled task whose `jobs:` line covers that repository (`JobGrant`, `ctx.job_grant`) runs it without the user's go, while its run read nothing, a few per run, never in an approved plan or a quoting reply; the code lists each job started under the task's report. |
| `writes_from_data` | With `starts_job`: the model gives only the target and the code writes the job's request from data it reads itself (`start_security_bump`), so a task's grant still covers it after the run read others' content. |
| `pin` | `async (args) -> str`: the digest of the item an irreversible write acts on (an invoice to finalize), read by the code when the call is parked and pinned in its arguments (`PINNED_DIGEST`), as `card` does for an email; the handler reads the item again and refuses when it changed. |
| `pattern` | `async (args) -> dict[str, str]`: what a standing approval fixes (the folder, the list), read by the code. Only on the writes `autonomy.ELIGIBLE` names; a test freezes them. It may add the optional keys the code reads from the item (`move_email`: the sender), which only a narrower grant fixes. |
| `about` | `async (args) -> dict[str, str]`: what the user is shown of the item (an email's subject and sender), read before a write runs under a standing approval and kept in its activity. |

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

1. **`src/lineup_agent/tools/<feature>.py`**: a client class if it talks to a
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
   row for it in docs/setup.md under "Then add what you want", in its group, and the page
   to `site/src/docs-nav.json` with its English and French labels. A change to a page
   that has a French twin in `docs/fr/` updates the twin too
   ([CONTRIBUTING.md](CONTRIBUTING.md#translations)).
9. **`docs/features.md`** and **`docs/features.fr.md`**: a line in its category, in the
   fixed form the others have, its tool module or hub feature named in the line's
   `<!-- tools: … ; hub: … -->` (`tests/test_site_docs.py` fails for a module of `tools/`
   or a feature of `hub_features.FEATURES` that no line names); then
   `python3 site/docsite.py readme`, which writes the README's "What it does" from it.
   **`README.md`**: a row in the security model's table when the feature writes, sends
   data out or reads content written by others; a line under "Not verified yet" for what
   was never run for real. Settings do not go in the README: only the essentials are
   listed there.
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
they took, the last night reviewed), `dreams.json` (the night dreams), `foresight.json`
and `profile.json` (the guesses, ideas and the portrait).
`coder-sessions.json` (what was already told of the coder's sessions).
`startup-memos.json` (the latest memo of each startup reviewed, for compare_startups).
`HUB_DIR/features.json` (the features switched in the Lineup app, read before the tools
are built: `hub_features.with_choices`).
`HUB_DIR/main-channels.json` (the main chats chosen in the app, over `MAIN_CHANNELS`) and
`main-chat-questions.json` (each code question's copy per main chat, and who answered).
`self-update.json` (the updates' mode, the last release found, those proposed, declined or
failed, the last result told: self_update.py).
`standing-approvals.json`, `memory-copy/`, `followups.json`, `accounts.json` (the accounts and
their secrets, mode 600), `mail-watch.json` and
`mail-told.json` (the mail watch: last message seen, emails already handled),
`mail-folder-index.json` and `mail-folder-suggestions.json` (folder suggestions: who is
filed where, the senders dismissed), `mail-send.json` (each mailbox's sending switch and
the sends of 30 days), `guides/` (unless `GUIDES_DIR`), `meals/` (unless
`MEALS_DIR`), `watches.json` (the watches, their offers and price histories). In the hub's
folder, with `LOCATION_ENABLED`: `location.json`, `places.json`,
`location-history.sqlite`, `location-settings.json`.
`pet-alerts.json`, `departure.json` (the departure under way, Lineup's switch of the check),
`icloud-web/` (the iCloud session), `trade-republic.session` (the
broker's session, encrypted), `whisper/` (the speech model),
`claude/` (Claude Code's own files with `ENGINE=subscription`), `engines/` (the program a
subscription engine runs, fetched at the first start: engine_cli.py), `codex/` (Codex's own
files and the ChatGPT login with `ENGINE=chatgpt-subscription`), `drive-trash/` (copies of
what was deleted from a drive). docs/settings.md lists them for the user: add yours there.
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

`ENGINE=chatgpt-subscription` is the same on a ChatGPT plan: `engine_codex.CodexEngine`
starts Codex's app-server per turn with every tool of its own switched off (`CONFIG`) and
hands it the agent's tools as dynamic tools, which come back through the same
`Agent._run_tool`. Codex asking to run a command or edit a file turns the engine off: never
allow one. Claude Code's `builtin` map to what runs nothing on the server: `WebSearch` to
Codex's hosted search (`web_search="live"` and `webSearch` items, in that run only), `Read`
of pictures to `localImage` input; anything else raises `SubscriptionUnavailable`. Its tests
run `tests/fake_codex.py` in place of the app-server.

## Adding an outdoor activity

Add an `Activity` to `CATALOG` in `activities.py`: kind `weather` with limits (rain,
wind, temperature, visibility) is enough for `get_outdoor_forecast` to handle it. Kinds
`wind` and `surf` reuse the per-spot tools. Add aliases in the languages you know.
An activity in the catalog can be alerted on with nothing more (`activity_alerts.py`);
its name in another language goes in `activity_names` (`i18n.py`). A source of measured
wind is a class in `tools/live_wind.py`, named in `config.LIVE_WIND_SOURCES`.
