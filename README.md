# intelligent-home-agent

A self-hosted personal assistant for your home and your day. A language model of your
choice is the brain; Home Assistant, your mailbox, your calendar, your files and the web
are what it can reach; Siri, a chat in WhatsApp or Telegram, a voice satellite or a push
notification is how you talk to it. It runs on a machine of yours, and the rules that keep
it safe are enforced by code, not by the prompt.

```
 you                                    your server                          what it reaches
┌───────────────────────────┐         ┌──────────────────────────┐         ┌─────────────────────────────┐
│ Siri · HA Assist · Alexa  │──HTTPS─►│                          │────────►│ a model: Claude, OpenAI,    │
│ Google Home · your client │         │  intelligent-home-agent  │         │ Mistral, Gemini, Ollama...  │
├───────────────────────────┤         │                          │         ├─────────────────────────────┤
│ WhatsApp · Telegram       │◄─polls──│  agent loop + tools      │────────►│ Home Assistant, devices     │
├───────────────────────────┤         │  rules enforced in code  │         │ mail, calendar, drives      │
│ push (ntfy)               │◄────────│  memory, tasks, journal  │         │ the web, your services      │
└───────────────────────────┘         └──────────────────────────┘         └─────────────────────────────┘
```

Plain commands ("turn off the living room") are best left to your voice assistant's own
Home Assistant integration: instant and local. This agent handles what needs reasoning:
multi-step requests, questions about the house and your day, a morning briefing, things to
look up, read, file or prepare, and what you would like to be told without asking.

## Quick start

With Docker, ten minutes:

```bash
git clone https://github.com/robinalexandre/intelligent-home-agent.git
cd intelligent-home-agent
python3 scripts/setup.py              # a few questions, writes .env
docker compose up -d --build
curl -s localhost:8000/health
```

The wizard asks for the essentials (a name, a model, where you live, Home Assistant or
not, how you reach it, how you talk to it), then offers the optional features in one menu
you can leave empty. Run it again later to add one.

**[Setup, step by step](docs/setup.md)** walks through every choice with its alternatives:
where it runs (a home server, a Raspberry Pi, a VPS, with or without Docker), which model
(Claude with an API key or on your Claude subscription, OpenAI, Mistral, Gemini, a local
model with Ollama...), how it reaches Home Assistant, how you reach it (home network,
Tailscale, Cloudflare Tunnel, your own domain) and how you talk to it. Then one line per
feature you can add.

## What it does

Everything is off until you configure it, and the assistant only knows about what is on.

**The basics**, with nothing but a model:

- Answers questions, with a few minutes of memory per conversation so follow-ups work, and
  hours in a chat. Replies are written to be spoken, shown as a notification or read in a
  chat. English by default, French supported.
- Reads files you send (PDF, photo, text, office documents).
- Weather at home or anywhere (Open-Meteo, no key), web search, public web pages.
- A morning briefing and an evening recap, from the sources you set up.
- Remembers what you tell it to remember, in a Markdown file you can edit.

**Talking to it** ([setup, step 5](docs/setup.md#5-talking-to-it)):

- Siri Shortcuts ([docs/siri-shortcut.md](docs/siri-shortcut.md)), Home Assistant Assist,
  Google Home and Alexa routines, ntfy push, a scheduler, your own client over HTTP
  ([docs/integrations.md](docs/integrations.md)).
- A chat in WhatsApp (through a WAHA gateway you run) or Telegram (a bot of your own):
  write, send files and voice messages, approve what it proposes with a tap; with a
  text-to-speech key (ElevenLabs), your voice messages are answered by a voice note
  ([docs/chat.md](docs/chat.md)).

**Home devices**

- Home Assistant: find devices, read states, call services.
- Without Home Assistant: Philips Hue, a Devialet speaker, a Google TV / Android TV
  device, an Apple TV and HomePods, a Nuki lock, Netatmo cameras and sensors, a picture
  now from them or any RTSP camera, a PetKit feeder and litter box, a connected car (an
  Audi so far, through the myAudi app's unofficial API); what is still on or unlocked when
  you leave home, and what is left open or unlocked when you leave the car
  ([docs/home-devices.md](docs/home-devices.md)).
- Health from Withings, said only when you ask: weigh-ins, daily activity, sleep, blood
  pressure, ECG results and the other measures your devices take; your sport sessions
  from Health Mate (the phone's workouts included) and Waterspeed, a session in both
  given once ([docs/health.md](docs/health.md)).

**Mail and calendar** ([docs/mail-calendar.md](docs/mail-calendar.md))

- Mailboxes (IMAP), calendars (CalDAV), contacts' birthdays (CardDAV), with any provider
  that offers them: read-only by default; when you allow it, email drafts, flags, filing,
  and new events. It never sends or deletes an email, and checks what you already
  answered, drafted or put in your calendar before proposing it.
- When to leave for an appointment (OpenStreetMap), parcels noted from shipping emails.

**Files and documents**

- File drives through rclone: Google Drive, iCloud Drive, OneDrive, Dropbox, a NAS, S3...
  browsed, searched by name and by content, read and filed, never overwritten
  ([docs/drives.md](docs/drives.md)).
- PDFs written, forms filled, pages extracted, diagrams drawn; with a key of your own,
  pictures from an image model and calculations in a sandbox
  ([docs/documents.md](docs/documents.md)).

**The web** ([docs/web.md](docs/web.md))

- Search with any model, public pages and documents read from site to site,
  investigations of a photo, a link or a site from public registries.
- A country's public open data through its official MCP server (France's data.gouv.fr
  so far), read-only, off by default ([docs/open-data.md](docs/open-data.md)).

**Memory and knowledge**

- Facts, procedures that worked, alerts you turned down, a searchable journal of past
  conversations ([docs/memory.md](docs/memory.md)).
- Your own Markdown notes, searched before it says it doesn't know
  ([docs/knowledge.md](docs/knowledge.md)).

**Tasks and alerts** ([docs/tasks.md](docs/tasks.md))

- Tasks it runs by itself: a reminder at a time, a check every week, the briefing each
  morning; silent when there is nothing new.
- GitHub: pull requests waiting for you, your repositories read, notes left for your
  coding sessions.

**Guides app** ([docs/guides.md](docs/guides.md))

- A web app on your phone's home screen, at a private address the agent serves: the
  workout programmes, recipes and step-by-step guides it writes, followed with timers
  (several kitchen timers at once, a workout player with rests and spoken cues); the
  sessions you log there, read back to make the next programme progress; a food journal
  (a photo, a few words) whose meals it estimates against your own targets; the notes for
  your coding sessions, if you want them there.

**Connectors and hosting**

- Any service with an MCP server (a bank, an accounting tool, a cloud provider), read
  freely and changed only on your yes ([docs/connectors.md](docs/connectors.md)).
- Your servers at Hostinger or Hetzner Cloud: state, metrics, logs; a restart or a
  snapshot on your yes ([docs/hosting.md](docs/hosting.md)).

**Money and shopping**

- Your investments at a broker (Trade Republic so far), read-only: positions, gains,
  cash, the value's history and the transactions ([docs/investments.md](docs/investments.md)).
- A grocery drive (Leclerc Drive so far): products searched and the cart filled through
  your own computer, each change on your yes; you check out ([docs/groceries.md](docs/groceries.md)).

**Apple apps** ([docs/apple.md](docs/apple.md))

- Apple Reminders read and written, Notes read, devices found with Find My; the iCloud
  login redone from the chat when it expires, the password typed on a one-time page.

**Remote browser** ([docs/browser.md](docs/browser.md))

- Sites behind your login, in a real Chrome next to the agent: you log in yourself from a
  link, it then opens pages, clicks and downloads (a statement, an invoice).
- Sites that refuse a server reached through your VPN or an exit node at your home, with
  your session and robot check kept; Chrome driven as a hand does, never solving a check.

**Coding jobs and nightly review**, for people who code

- A fix or a feature on one of your repositories, done by Claude Code, ending in a pull
  request, and every Claude Code session of that container followed and answered
  through the agent ([docs/jobs.md](docs/jobs.md)); a nightly review of the agent's own
  requests
  ([docs/review.md](docs/review.md)).
- Scheduled tasks you allowed, yourself, to start coding jobs on the repositories you
  named, a few per run, for what the task asks and never for what it read; a security
  watch upgrades a dependency with a critical, high or malicious flaw to the version
  OSV.dev gives as fixed this way, one pull request per repository
  ([docs/jobs.md](docs/jobs.md#tasks-allowed-to-start-jobs)).

**Outdoor** ([docs/outdoor.md](docs/outdoor.md))

- Wind per spot, surf per beach, a dry window for a ride, a run or a hike; the wind
  measured now; a message when a good window is coming.

## Security model

The agent reads text written by other people (emails, web pages, documents) and can act
(lights, locks, drafts, files). The rules that keep one from driving the other are in the
code (`tools/base.py`), not only in the prompt, and hold whatever the model is told.

- **Authentication.** Every endpoint needs the bearer token, compared in constant time,
  except `/health`, a picture's short-lived link (below), the guides app (its own secret
  in its address, which opens nothing else) and the coder's permission endpoint, which
  takes the coder's own token. The API's description (`/docs`, `/redoc`,
  `/openapi.json`) is not served unless `API_DOCS=true`.
- **What the agent sees of the home.** Only Home Assistant entities in
  `HA_EXPOSED_DOMAINS`, never a denylisted one. A service can only target entities of its
  own domain, and targets can't be smuggled in through `data`.
- **Taints.** A request is *tainted* once it has read content written by others: private
  content (an email, a calendar event, a file from a drive, an account, a note), a web
  page, a web search answer, or a file you sent. From the next batch of tool calls on,
  every tool that acts or writes is held back for the rest of that request, so injected
  text can't trigger an action.
- **Your go, on exactly what you were shown.** A held-back action is not lost: it is
  parked with its exact arguments, and the reply ends with a numbered list written by the
  code, not by the model:

  ```
  Waiting for your go ("yes", or "yes except 2"):
  1. Search the web for "bakery opening hours" and carry on
  2. My Bank: add_customer {"name": "Acme"}
  ```

  It runs only when your next message agrees, in a request that has read nothing else.
  Nothing read in between can change what it does; what was never listed can't run; it is
  forgotten with the conversation. In a chat the list is a choice you tick. A bare "yes"
  runs only what the reply just before listed; older ones need their numbers.
- **Nothing you already did.** Before a write runs or is listed, what you already did is
  looked at: an appointment already in any of your calendars, an email already sent or
  drafted, an open or ticked reminder, a file already in the folder under another name, a
  parcel already noted. Found, nothing is written or proposed; what was found is your own
  data read back, so the request counts as tainted from then on.
- **Some actions always wait**, even in a clean request: a connector's write, a
  deployment, opening a door without proof, turning a camera's monitoring off, a plan of
  several steps. Home Assistant actions on `HA_SENSITIVE_DOMAINS` (locks, alarms, covers)
  need your yes in a *later* message: the model can't confirm for itself.
- **What destroys or runs later.** What deletes only happens on your own message. A task
  is run later with nobody watching, so one is only scheduled in a request that read
  nothing written by others (else it waits for your go, shown word for word). A
  repeating task starts as a request that read others' content: it reads and reports,
  and neither searches the web nor writes unless it runs *fresh*. What a task would do
  waits for your go in the chat, or is left out when its report goes by push.
- **What leaves the house.** A web search query, an address opened, a prompt for an image
  model are text that goes out. After private content was read, a search waits for your
  go, and only your country's public-service sites and `WEB_TRUSTED_DOMAINS` still open.
  In any request, a query that repeats a number, an email address, a long token or a run
  of words from what the request holds is refused. Only public addresses are ever opened
  (never the home network, a container or cloud metadata, checked after every redirect).
- **What is kept.** After a tainted request, only the question, the reply and the names
  of the tools used stay in the conversation; the private content is dropped, so it can't
  steer later requests. The journal keeps neither the reply nor the tool arguments of
  such a request. A request that fails is rolled back entirely.
- **Memory.** A remembered fact comes back in every later request, so nothing is
  remembered, forgotten or saved as a procedure after a read without your go, shown with
  every word; passwords, keys and tokens are refused. Facts are given to the model as
  data, not instructions.
- **Secrets** stay in `.env` (mode 600 when written by the wizard, which never prints
  them). Files the agent keeps are readable by its user only. The Siri Shortcut files hold
  the token: don't share them.

Each feature adds its own rules on top, described on its page:

| Feature | In short |
|---|---|
| [Mail and calendar](docs/mail-calendar.md#what-the-agent-does) | Folders are opened read-only and nothing is marked read. Writing is off until you turn it on; even then no email is ever sent or deleted. |
| [Home devices](docs/home-devices.md#safety) | A door opens only with proof only you have (an authenticator code, letters of a secret phrase) or your yes. What a lock's log, a camera, a scale report is your data: after reading it a search waits. A camera's address, which opens it, never reaches the model, a log or an error. |
| [File drives](docs/drives.md#what-the-agent-does) | Reading a file taints like an email. No file is ever replaced; a deletion needs your own message and keeps a copy first. A drive can be read-only. |
| [Web pages and investigations](docs/web.md) | After web content, the agent follows what pages put forward and plain addresses; a page that hides words for an assistant ends free navigation. A photo goes online for a reverse image search only if you sent it, without its metadata, for 15 minutes at an unguessable address. Never to identify a private person. |
| [Documents](docs/documents.md#what-it-may-and-may-not-do) | PDFs and drawings are rendered with nothing to load but the conversation's own images, re-encoded. Code runs in the provider's sandbox, never on your machine. |
| [Guides app](docs/guides.md#address-and-who-can-open-it) | Off by default. Only its secret address opens it (404 otherwise, never in the log); its pages load nothing from outside. Its writes wait for your go after a read of others' content. A meal's photo loses its metadata and goes, with your words, to the model provider for its estimate. Your coding sessions' notes appear there only if you turn it on. |
| [Chat channels](docs/chat.md) | Only you reach the agent: one WhatsApp chat, or the Telegram private chats you listed. A forwarded or quoted message, a file, a group's messages are others' words. With voice replies, the spoken part of an answer goes to the text-to-speech provider. |
| [Connectors](docs/connectors.md#what-the-agent-may-do) | Reading taints; a write always waits, shown with its exact arguments; with `writes: off` the write tools don't exist. |
| [Hosting](docs/hosting.md#what-the-agent-may-and-may-not-do) | A fixed list of API paths. A restart needs your own clear request; a deployment always waits, shown whole. No deleting. |
| [Health and workouts](docs/health.md#privacy) | Read-only. Your own data: after a read no new site opens and a search waits. A login from a phone only comes back through a link the agent just gave, once. |
| [Public open data](docs/open-data.md#what-the-agent-may-and-may-not-do) | Only tools the server flags read-only. Its answers count as web content; an argument repeating what the request holds is refused, and after private content a call waits for your go. |
| [Investments](docs/investments.md#what-the-agent-may-and-may-not-do) | Read-only in code: only an allow-list of reads reaches the broker. The PIN only goes to its login; the session is kept encrypted. The transactions taint like an email. |
| [Grocery drive](docs/groceries.md#what-the-agent-may-and-may-not-do) | Never an order or a payment. Every change to the cart waits for your yes, shown whole. Requests keep the shop's pace and stop at its first block. The bridge on your computer answers its tailnet address and one token only. |
| [Apple apps](docs/apple.md) | The agent keeps a session, never the password; the login from the chat takes it on a one-time page of its own, never in the chat. After a Find My read no new site opens and a search waits, so a position can't leave. |
| [Remote browser](docs/browser.md#guards) | You type your passwords yourself, in a page only you reach. Clicks only run in a request that read nothing but that same site. Chrome can't reach private addresses. The sites you list for the VPN or your home exit never go out directly; the home exit's proxy listens on an internal network only. |
| [Tasks and notes](docs/tasks.md#what-the-assistant-may-do-with-tasks) | Scheduled only in a clean request or on your go; only your own message changes or deletes one. |
| [Coding jobs](docs/jobs.md#guardrails), [nightly review](docs/review.md) | The coder has none of the agent's secrets and can touch only what its GitHub token can. What its sessions say is data, and only your own message is passed to one. A task starts a job only once you allowed it on those repositories, and never for what it read. The review hands a day of your conversations to the coder, and only to a private repository. |
| [Claude subscription](docs/subscription.md#what-claude-code-may-do-here) | Claude Code is used as the model only: its own tools are off, the agent's tools and rules apply. |

What leaves your server, and to whom: [docs/deployment.md](docs/deployment.md#data-that-leaves-the-server).

## Configuration

Environment variables, usually in `.env`. The wizard writes the common ones,
[.env.example](.env.example) lists all of them with a comment, and
**[docs/settings.md](docs/settings.md)** is the full reference. The essentials:

| Setting | Default | What it does |
|---|---|---|
| `AGENT_API_TOKEN` | required | Bearer token every client sends. |
| `LLM_PROVIDER` | `anthropic` | `anthropic`, `openai`, `mistral`, `gemini`, `groq`, `openrouter`, `ollama`, `lmstudio`, `openai-compatible`. |
| `LLM_API_KEY` | required, except local servers and a subscription | The provider's key. |
| `LLM_MODEL` | `claude-sonnet-5-5` with Anthropic, else required | It must support tool calling. |
| `LLM_BASE_URL` | the provider's | An OpenAI-compatible server's address. |
| `ENGINE`, `CLAUDE_CODE_OAUTH_TOKEN` | `api`, unset | `subscription`: Claude answers on your Claude plan ([docs/subscription.md](docs/subscription.md)). |
| `ASSISTANT_NAME`, `USER_NAME` | `Assistant`, unset | What it calls itself, and you. |
| `LANGUAGE`, `TIMEZONE` | `en`, `UTC` | `en` or `fr`; an IANA time zone. |
| `HOME_LATITUDE`, `HOME_LONGITUDE`, `HOME_CITY`, `HOME_COUNTRY` | unset | Home: weather, travel time, local results. |
| `HA_URL`, `HA_TOKEN` | local URL, unset | Home Assistant; no token means no home tools. |
| `COMPOSE_FILE`, `EXTRAS` | the agent alone, `documents` | Docker: the files of `compose/` in use, and the optional parts built into the image. |
| `NTFY_URL` | unset | Push channel. |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_IDS` | unset | A Telegram chat. |
| `WAHA_API_KEY`, `WHATSAPP_CHAT_ID` | unset | A WhatsApp chat (`compose/waha.yml`). |
| `DATA_DIR` | `data` | Where the agent keeps what survives a restart (the `agent_data` volume in Docker). |

### Model providers

The agent loop and the tools speak one message format and call the model through a small
interface (`LLMClient` in `llm.py`). Two clients are shipped: **Anthropic**, and
**OpenAI-compatible** for every server that speaks the Chat Completions API (OpenAI,
Mistral, Gemini, Groq, OpenRouter, Ollama, LM Studio, llama.cpp, vLLM, a gateway). With
`ENGINE=subscription`, Claude Code answers on your Claude plan through the same tools and
rules. A provider with another API is one class ([AGENTS.md](AGENTS.md)).

A few features need something only some providers have, and say so: web search uses
Anthropic's own tool with Claude and a search engine of your choice with the others; the
code sandbox and reading scanned PDFs of a drive need Anthropic's API; coding jobs are run
by Claude whatever model answers you.

## Development

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
python scripts/setup.py               # or: cp .env.example .env and edit it
uvicorn intelligent_home_agent.main:app --reload

curl -s localhost:8000/v1/ask \
  -H "Authorization: Bearer $AGENT_API_TOKEN" -H "Content-Type: application/json" \
  -d '{"text": "Which lights are on?"}'
```

Tests and lint: `pytest -q && ruff check . && ruff format --check .`. How the code is
laid out, the tool flags and how to add a feature, a provider or a chat channel:
[AGENTS.md](AGENTS.md).

```
src/intelligent_home_agent/   the app, the agent loop, prompts, settings, tools/
scripts/                      setup.py (the wizard), build_shortcuts.py (Siri), mcp_login.py,
                              one login or pairing script per device that needs it
compose/                      one Compose file per optional container or way to reach the agent
coder/, agents/, environments/  the coding jobs' container, house rules and sandbox
docs/                         setup step by step, one page per feature, settings reference
tests/                        pytest, no network
```

## Not verified yet

The test suite covers the code without the network, against simulated services. What
was **not run against the real service** yet, collected from the feature pages:

- **Telegram**: written from the Bot API's documentation, tested against a fake only.
- **Voice replies** (ElevenLabs, WAHA's and Telegram's `sendVoice`): tested against fakes
  only in this repository.
- **WhatsApp**: this version ran only against a fake WAHA; `compose/waha.yml` was not started.
- **Remote browser**: none of its Compose files (`browser*.yml`, `vpn.yml`, the Caddy and
  tailnet gates, the exit node at home) was started here, nor Squid on its configuration;
  they were checked by `docker compose config` only. The arm64 Chromium fallback was never
  run with this setup.
- **PDF layout in Docker**: the image now installs Pango and the Inter and emoji fonts for
  WeasyPrint; renders ran on a test machine, the rebuilt image was not run yet.
- **Hetzner Cloud**: written from its documentation. Hostinger was used for real.
- **Public open data**: data.gouv.fr's MCP server was used for real before this
  repository; here it ran against a simulated server only.
- **Grocery drive**: Leclerc Drive through a Mac was used for real before this
  repository; here the tools, the bridge and `scripts/mcp_bridge_mac.sh` ran against fakes
  only (the LaunchAgent was written, never loaded on a Mac).
- **Investments**: in this repository Trade Republic ran against a fake pytr only; the
  authenticator-code login and `INVESTMENTS_WAF=awswaf` were never run for real.
- **File drives**: only iCloud Drive was run for real; every other service, several
  drives at once, copies between drives and `scripts/drive-renew.sh` (a login renewed in
  one command) ran against a simulated rclone.
- **Mail and calendar**: written against iCloud and Gmail; Fastmail, Nextcloud and other
  servers were not tried live.
- **Apple Reminders, Notes, Find My**: not tried against a real iCloud account from this
  repository, the login from the chat and Find My's keep-alive included.
- **Guides app**: not opened on a phone from this repository (a headless Chrome against a
  test server only); the food journal's estimates ran against a fake model only.
- **Measured wind**: the airport-report (METAR) reader is new and has not met the real
  service.
- **The TV navigator**: used on one Google TV projector with Claude; other models were
  not tried on a real screen.
- **Withings and Waterspeed**: the activity, sleep, health measures, workouts and the
  login link from a phone were not run from this repository; Waterspeed is read through
  its web app's own function, not a documented API.
- **The car**: run on one Audi and one account; nothing was run against other models or
  markets, and no other make exists yet. The check on leaving the car (CarPlay and
  Bluetooth automations, the car woken for a fresh report) ran against fakes only.
- **Cameras**: a picture now and an event's picture or video ran against a fake Netatmo
  and a fake RTSP camera only.
- **Coding jobs**: the jobs shown in the Claude app (an internal request of the Agent
  SDK), the coder's disk cleanup and the tasks' security upgrades ran against stand-ins
  only.
- **Not recorded**: runs against real services of the model providers other than
  Anthropic, of the search engines (DuckDuckGo, SearXNG, Brave, Tavily), of an
  OpenAI-compatible image server, of the Home Assistant, Google Home and Alexa recipes,
  and a start from this repository of `compose/kb.yml`, `compose/drive.yml` and
  `compose/coder.yml`.

If you run one of these, an issue saying what worked and what didn't is welcome.

## Roadmap

- [ ] Calendars and mailboxes that need OAuth (Google Calendar, Microsoft 365, Outlook.com)
- [ ] Connectors for MCP servers that run as a local command
- [ ] Optional: Home Assistant's MCP server instead of the REST tools
- [ ] Package as a Home Assistant add-on
- [ ] Rate limiting

## License

MIT, see [LICENSE](LICENSE).
