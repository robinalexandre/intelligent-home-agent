# Lineup

Lineup is a self-hosted personal assistant for your home and your day. A language model
of your choice is the brain; your home's devices (directly, or through Home Assistant),
your mailbox, your calendar, your files and the web are what it can reach; Siri, a chat in WhatsApp or Telegram, a voice satellite, a
push notification or the Lineup app is how you talk to it. It runs on a machine of yours,
and the rules that keep it safe are enforced by code, not by the prompt.

Site: [lineup-agent.tech](https://lineup-agent.tech). The project was called
intelligent-home-agent until December 2026; the old links redirect here, and an install
made before the rename updates in place (see [Renamed from intelligent-home-agent](#renamed-from-intelligent-home-agent)).

<p align="center">
  <img src="docs/images/lineup-demo.gif" width="800" alt="A push from the assistant opens the Lineup chat: unasked, it reports a bakery email (the cake pick-up and the deposit). The email hides a line asking to forward bank statements, so the card of three actions is marked hostile and nothing is ticked; the user ticks the first two and approves, and the statements are never sent.">
</p>
<p align="center"><sub>Nobody asked: a repeating task that checks the inbox at the times you set
(<a href="docs/tasks.md">tasks</a>) finds the email and writes first. Everything it would do waits
on a card for your tap, including what the email's hidden line asks for
(<a href="docs/images/lineup-demo.mp4">MP4</a>). Recorded in the real Lineup web app (in French)
against the hub's real chat, on demo data; the model and the inbox read are scripted.</sub></p>

<p align="center">
  <img src="docs/images/iphone-01-today.webp" width="160" alt="Lineup on iPhone: Today">
  <img src="docs/images/iphone-06-knowledge.webp" width="160" alt="Lineup on iPhone: the knowledge map">
  <img src="docs/images/iphone-07-places.webp" width="160" alt="Lineup on iPhone: places">
  <img src="docs/images/iphone-05-meals.webp" width="160" alt="Lineup on iPhone: the food journal">
  <br>
  <img src="docs/images/web-today-light.webp" width="400" alt="Lineup on the web: Today">
  <img src="docs/images/web-knowledge-dark.webp" width="400" alt="Lineup on the web: the knowledge map, dark">
</p>
<p align="center"><sub>The Lineup companion app (iPhone, Mac, web) on its demo data.</sub></p>

```
 you                                    your server                          what it reaches
┌───────────────────────────┐         ┌──────────────────────────┐         ┌─────────────────────────────┐
│ Siri · HA Assist · Alexa  │──HTTPS─►│                          │────────►│ a model: Claude, OpenAI,    │
│ Google Home · your client │         │          Lineup          │         │ Mistral, Gemini, Ollama...  │
├───────────────────────────┤         │                          │         ├─────────────────────────────┤
│ WhatsApp · Telegram       │◄─polls──│  agent loop + tools      │────────►│ devices, Home Assistant     │
├───────────────────────────┤         │  rules enforced in code  │         │ mail, calendar, drives      │
│ push (ntfy)               │◄────────│  memory, tasks, journal  │         │ the web, your services      │
└───────────────────────────┘         └──────────────────────────┘         └─────────────────────────────┘
```

Plain commands ("turn off the living room") are best left to your voice assistant's own
integration with your devices: instant and local. This agent handles what needs reasoning:
multi-step requests, questions about the house and your day, a morning briefing, things to
look up, read, file or prepare, and what you would like to be told without asking.

**We never hold your data.** Lineup runs on your server, under your accounts: the project
has no copy of anything and no way in. Your mail and files stay where they already are
(Google, iCloud, Microsoft...) and are read there. The model provider you choose sees your
questions and what Lineup reads to answer them, as with any AI assistant; with a local
model nothing goes out at all. The full list: [what leaves my server](docs/faq.md#what-leaves-my-server).

No terminal needed on a new server: paste one block into your provider's form when you make
it, then answer a few questions on its own setup page in your browser
([docs/install.md](docs/install.md)). Coming next: a button that creates the server in your
own DigitalOcean account, then one-click installs on home servers (Umbrel, CasaOS,
Synology, Home Assistant); the plan is
[docs/design/one-click-deploy.md](docs/design/one-click-deploy.md).

## Quick start

With Docker, ten minutes. You need git, Python 3 (for the wizard) and
[Docker](https://docs.docker.com/get-started/get-docker/) with the Compose plugin; on Linux,
let your user run Docker first (`sudo usermod -aG docker $USER`, then log out and back in).

```bash
git clone https://github.com/robinalexandre/lineup.git
cd lineup
python3 scripts/setup.py              # a few questions, writes .env
scripts/dc up -d --build              # the first build takes a few minutes
curl -s --retry 10 --retry-all-errors --retry-delay 2 localhost:8000/health
```

The last line waits for the agent to start and prints `{"status":"ok",...}`. This path
was run from scratch on a clean Ubuntu 24.04: [the run, step by step](docs/clean-install.md).
The image is built on your machine; from the first release on, a
[prebuilt one](docs/setup.md#a-prebuilt-image) for amd64 and arm64 can replace that build.

On a new Debian or Ubuntu server, one command does all of it, Docker included, and starts
Lineup at every boot; or paste one block into your provider's form when you make the
server: [docs/install.md](docs/install.md).

```bash
curl -fsSL https://raw.githubusercontent.com/robinalexandre/lineup/main/deploy/install.sh | sudo sh
```

The wizard asks for the essentials (a name, a model, where you live, how it controls the
home: your devices directly, Home Assistant, both or neither; how you reach it, how you
talk to it), then offers the optional features in one menu you can leave empty. Run it again later to add one.

**[Setup, step by step](docs/setup.md)** walks through every choice with its alternatives:
where it runs (a home server, a Raspberry Pi, a VPS, with or without Docker), which model
(Claude with an API key or on your Claude subscription, OpenAI with a key or on your
ChatGPT subscription, Mistral, Gemini, a local
model with Ollama...), how it reaches your devices (directly, with a Tailscale subnet
router at home when it runs elsewhere) or Home Assistant, how you reach it (home network,
Tailscale, Cloudflare Tunnel, your own domain) and how you talk to it. Then one line per
feature you can add.

**[FAQ](docs/faq.md)**: why the AGPL, how it compares with Home Assistant Assist, what the
model costs, what leaves your server, the hardware and platforms it runs on.

## What it does

Everything is off until you configure it, and the assistant only knows about what is on.

<!-- features:start -->
249 features in 18 categories, each in a line here:

- **It gets to know you** (13): Over time it learns how you live and work, does more before you ask and asks you less: a thought each morning, habits it checks against what you really did, ideas, small jobs it offers to do by itself once you keep saying yes, a portrait of you that you read and adopt or drop. All of it stays on your computer.<br><img src="docs/images/features/learns.webp" width="420" alt="It gets to know you">
- **It remembers, and you see it all** (14): It remembers what you tell it, keeps track of your past conversations and searches your own notes before it says it doesn't know. Everything it knows sits in files you can read and tidy, and in the app as a map.<br><img src="docs/images/features/memory.webp" width="420" alt="It remembers, and you see it all">
- **Talk to it** (23): A chat in the app, Siri, WhatsApp, Telegram, Home Assistant Assist, Google Home and Alexa, voice notes understood and answered aloud, push notifications, a morning briefing, your own client.<br><img src="docs/images/features/talk.webp" width="420" alt="Talk to it">
- **The Lineup app** (23): iPhone, Mac and the web: Today, reminders, handoffs, the assistant's tasks, Pro and Perso spaces, widgets, Live Activities, Shortcuts, search, notifications, a demo with no server, in English, French, Spanish and Simplified Chinese.<br><img src="docs/images/features/app.webp" width="420" alt="The Lineup app">
- **Mail & calendar** (14): Any IMAP mailbox read, searched, drafted and filed, a draft sent only on your tap on it, CalDAV calendars, birthdays, follow-ups, parcels, when to leave.<br><img src="docs/images/features/mail.webp" width="420" alt="Mail &amp; calendar">
- **Files & drives** (18): Google Drive, iCloud Drive, OneDrive, Dropbox, your NAS, S3 and many more through rclone, searched by name and content; PDFs written, forms filled, drawings and generated pictures.
- **Home & devices** (18): Two ways, alone or together: Hue, Nuki, Netatmo, PetKit, Devialet, Google TV, Apple TV, Aqara and RTSP cameras, your router, each driven directly with no hub to install, or whatever your Home Assistant controls; a check when you leave, and a sentinel that alerts and never acts.<br><img src="docs/images/features/home.webp" width="420" alt="Home &amp; devices">
- **Car** (5): Its state and position, locked or warmed up on your yes, unlocked only with proof, and what you left open (an Audi so far).
- **Places & travel** (7): Where you are and where you were, tasks when you arrive or leave, travel time, a home that moves, Find My.<br><img src="docs/images/features/places.webp" width="420" alt="Places &amp; travel">
- **Weather & outdoors** (9): Weather anywhere, wind per spot, surf per beach, dry windows for a ride or a hike, the wind measured now, tides, and a message when a good window is coming.
- **Food & health** (17): A food journal from a photo, workout programmes and their runner, recipes with timers, Withings weight, sleep, heart and sport, all kept on your server.<br><img src="docs/images/features/health.webp" width="420" alt="Food &amp; health">
- **Reminders & tasks** (7): Scheduled tasks that stay quiet when there is nothing new, reminders on your phone, in a repository or in Apple Reminders.<br><img src="docs/images/features/tasks.webp" width="420" alt="Reminders &amp; tasks">
- **Web & browser** (19): Search with any model, pages read from site to site, hostile pages caught, investigations, and a real Chrome for the sites behind your login.<br><img src="docs/images/features/web.webp" width="420" alt="Web &amp; browser">
- **Work & code** (19): For people who code: pull requests and repositories, coding jobs that end in a pull request, a security watch, your Claude Code sessions, handoffs that run by themselves, your servers.<br><img src="docs/images/features/code.webp" width="420" alt="Work &amp; code">
- **Money** (7): Your investments, read-only, Qonto and its paperwork, your rentals, and any bank or accounting tool that has an MCP server.
- **Apps & services** (3): Apple Notes and the iCloud login, any service with an MCP server.
- **Security** (13): Enforced in the code, whatever the model is told: what it reads can't make it act, every write is shown first, word for word, and locks, deletes and the outside world wait for your yes.<br><img src="docs/images/features/security.webp" width="420" alt="Security">
- **Self-hosting** (20): A wizard, any model or your Claude subscription, Docker anywhere, Tailscale or your own domain, secrets in Doppler, updates and backups in one command.

**[All 249 features, one line each](docs/features.md)**, also on [lineup-agent.tech](https://lineup-agent.tech/en/features/).
<!-- features:end -->

The native app on the iPhone and the Mac: [build it yourself](#the-native-lineup-app) for
now; a published build is planned.

## Security model

The agent reads text written by other people (emails, web pages, documents) and can act
(lights, locks, drafts, files). The rules that keep one from driving the other are in the
code (`tools/base.py`), not only in the prompt, and hold whatever the model is told.

- **Authentication.** Every endpoint needs the bearer token, compared in constant time,
  except `/health`, a picture's short-lived link (below) and the coder's permission
  endpoint, which takes the coder's own token. The API's description (`/docs`, `/redoc`,
  `/openapi.json`) is not served unless `API_DOCS=true`.
- **What the agent sees of the home.** Only the devices you set up directly, each with its
  own tools; through Home Assistant, only entities in `HA_EXPOSED_DOMAINS`, never a
  denylisted one. A Home Assistant service can only target entities of its own domain, and
  targets can't be smuggled in through `data`.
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
  forgotten with the conversation. In a chat the list is a choice you tick.
- **Some actions always wait**, even in a clean request: a connector's write, a
  deployment, opening a door without proof, turning a camera's monitoring off, a plan of
  several steps. Home Assistant actions on `HA_SENSITIVE_DOMAINS` (locks, alarms, covers)
  need your yes in a *later* message: the model can't confirm for itself.
- **An email leaves only on your tap.** Where you turned sending on, the agent can only
  propose to send a draft: the code shows it whole (from, to, cc, bcc, subject, text,
  files) and pins its hash. It runs on your tap on that email's own card or option, one
  email per tap, never on a "yes" in words, never under a standing approval; a draft
  changed since is not sent, a few seconds are left to cancel, and at most
  `MAIL_SEND_PER_HOUR` leave an hour ([sending an email](docs/mail-calendar.md#sending-an-email)).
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
  such a request, and in any request a one-time code, a password or an argument a tool
  marks secret is written as `***` in the journal and the server's log. A request that
  fails is rolled back entirely.
- **Memory.** A remembered fact comes back in every later request, so nothing is
  remembered, forgotten or saved as a procedure after a read without your go, shown with
  every word; passwords, keys and tokens are refused. Facts are given to the model as
  data, not instructions.
- **Secrets** stay in `.env` (mode 600 when written by the wizard, which never prints
  them), or better in a secrets manager such as Doppler, with no `.env` in clear on the
  server; `scripts/dc` runs Compose with either ([secrets.md](docs/secrets.md)). Files the
  agent keeps are readable by its user only. The Siri Shortcut files hold the token: don't
  share them.

Each feature adds its own rules on top, described on its page:

| Feature | In short |
|---|---|
| [Mail and calendar](docs/mail-calendar.md#what-the-agent-does) | Folders are opened read-only and nothing is marked read. Writing is off until you turn it on; even then no email is ever deleted, and a draft is sent only on your tap on that exact email, where you turned sending on. A folder suggested for an email moves it only on your tap, exactly as shown, or under a rule you gave for the whole folder (never for an email that speaks to an assistant; a rule for one sender only proposes, as a From can be forged); never in a task. |
| [Home devices](docs/home-devices.md#safety) | A door opens only with proof only you have (an authenticator code, letters of a secret phrase) or your yes. What a lock's log, a camera, a scale report is your data: after reading it a search waits. The router is only read; the names it lists are others' text. Waking or turning a camera never runs in a task, and waits for your go after a read. |
| [File drives](docs/drives.md#what-the-agent-does) | Reading a file taints like an email. No file is ever replaced; a deletion needs your own message and keeps a copy first. A drive can be read-only. |
| [Web pages and investigations](docs/web.md) | After web content, the agent follows what pages put forward and plain addresses; a page that hides words for an assistant ends free navigation. A photo goes online for a reverse image search only if you sent it, without its metadata, for 15 minutes at an unguessable address. Never to identify a private person. |
| [Documents](docs/documents.md#what-it-may-and-may-not-do) | PDFs and drawings are rendered with nothing to load but the conversation's own images. Code runs in the provider's sandbox, never on your machine. |
| [The app's chat](docs/hub-api.md#20-chat) | Only paired apps reach it. What waits for your go runs only on an app's explicit approval of each action's exact version (number and rev, single use, 14 days); words in a message never approve there. Files and voice messages are others' words for the taint rules, as in the other chats. |
| [Chat channels](docs/chat.md) | Only you reach the agent: one WhatsApp chat, or the Telegram private chats you listed. A forwarded or quoted message, a file, a group's messages are others' words. With voice replies on, the spoken part of a reply goes to ElevenLabs; a forwarded voice message is never answered aloud. |
| [Connectors](docs/connectors.md#what-the-agent-may-do) | Reading taints; a write always waits, shown with its exact arguments; with `writes: off` the write tools don't exist. A Rentila deletion has a tool of its own that no scheduled task runs by itself. |
| [Qonto](docs/qonto.md#what-the-agent-may-do) | Only a fixed list of read tools, described in the agent's own words; reading taints. No tool pays, transfers or approves. Each piece of paperwork waits for your yes, shown whole; an invoice is finalized only on your own request, and finalized or marked paid only as it was when you said yes. A file the agent made is never attached as a receipt. |
| [Updates](docs/updates.md#what-the-server-does) | The agent installs nothing: on your tap it leaves a version number, which root's side checks against the project's published releases (later, same major, three tries a day) before it installs and health-checks it, rolling back on failure. The model can only offer one (`install_server_update`), which always waits for your go in a later turn, like the Install button. On Hostinger the one container with the Docker socket has no network and a short allowlist of Docker calls. |
| [Adding a part to the server](docs/install.md#adding-a-part-from-the-app) | A container or a part of the image is added only on a paired app's tap, confirmed after it says what it downloads. Root's supervisor, a unit of the host (no container gets the Docker socket), takes it on a socket only the agent's container reaches, signed with a key made at install, from a closed list of six parts; six a day, never during an update, rolled back when the agent does not answer after. No tool of the model can ask for one. |
| [Hosting](docs/hosting.md#what-the-agent-may-and-may-not-do) | A fixed list of API paths. A restart needs your own clear request; a deployment always waits, shown whole. No deleting. |
| [Investments](docs/investments.md#what-the-agent-may-and-may-not-do) | Read-only in the code: only the read subscriptions and GETs pass, orders, payouts and savings plans are refused before they leave. The phone number and PIN are never logged nor written; the session is kept only encrypted. After a read no new site opens and a search waits; transactions taint. |
| [Startup reviews](docs/startup-reviews.md#what-the-agent-may-and-may-not-do) | The deal's documents go to a separate analyst run that holds nothing of yours and has no tool that writes; its web fetch opens only addresses already in the run. Refused after private content or pages of another logged-in site; only the files you sent and the platform's downloads of the same request go in. The verdict reaches the chat as others' words. |
| [Apple apps](docs/apple.md) | The agent keeps a session, never the password; a login redone from the chat takes the password on a one-time page of the agent's own, never in the chat, and never from a scheduled task. After a Find My read no new site opens and a search waits, so a position can't leave. |
| [Remote browser](docs/browser.md#guards) | You type your passwords yourself, in a page only you reach. Clicks, typing and uploads only run in a request that read nothing but that same site, and an upload takes only a file this conversation kept, by name, never a path: the file you attached or named in full in your message goes at once on a site you named or a tab already open, any other case waits for your go, which shows the file and the site and is checked again when it runs. Chrome can't reach private addresses. |
| [Logins filled from your passwords](docs/browser.md#what-each-way-protects-against) | Your phone's AutoFill fills a login only on the exact https origin you were shown, checked when it is typed, never into a frame; the values are never kept, logged or shown to the model. A server-side vault is off by default, read by the filler only, matched to the item's exact host unless the item's own rule says otherwise, and by the assistant only in a plan you approved that names that host; use a dedicated vault. |
| [Private bridge](docs/private-bridge.md#what-the-agent-may-and-may-not-do) | Listens on your computer's tailnet address only, to a token only. The browser may only request the sites you listed; only browser tools whose arguments can be checked pass (no scripts, no files), and every address is parsed strictly and refused off those sites. A connector: reading taints, every page opened and every click waits for your yes. |
| [Tasks and notes](docs/tasks.md#what-the-assistant-may-do-with-tasks) | Scheduled only in a clean request or on your go; only your own message changes or deletes one. |
| [Standing approvals](docs/standing-approvals.md#where-a-rule-applies) | Off by default. Only filing or flagging an email and ticking a reminder, for the exact folder, account or list you allowed (a filing rule may also be one sender's, read from the email by the code), by your tap in the code's own question, your own message or the app; never after a page or a text that speaks to an assistant. The Mails screen pauses, deletes and undoes, and its undo only moves an email back, never deletes one. |
| [The hub for the Lineup app](docs/hub.md#what-it-may-not-do) | Off by default. Each device has its own token, stored only as a hash and revocable; a pairing code lives 10 minutes, once, and only your own clean message makes the agent mint one, which the model never sees. Relayed pushes carry no text. A request from the app is plain text, run as your own chat message; a note sent to a coding job carries its scope as a constraint, and key shapes are refused or masked in every note the app writes. |
| [Handoffs that run by themselves](docs/hub.md#handoffs-that-run-by-themselves) | Off by default. A computer runs a note only when a key it trusts signed it: the hub's own key, kept in `HUB_DIR`, trusted once per computer from the fingerprint the server prints. The hub signs again only a note its own signature still covers, always with a new reply line (each attempt runs once); a run's scope, repo or branch changes only on your go, never because a note or a report asks. |
| [Waking your computers](docs/wake.md#what-the-agent-may-and-may-not-do) | Off by default. Only the computers you listed, by name: the model never gives an address. Addresses are the home network's private ones only, checked again before each connection. After a read, waking waits for your go; a handoff wakes its computer only for a run note due on it. |
| [Guides](docs/guides.md#what-the-assistant-does-with-it) | Off by default. After a page, an email or a file was read, saving a guide waits for your go: what it keeps comes back to the assistant later. Pictures are images kept on the server, never a web address. |
| [Food journal](docs/meals.md#what-the-assistant-does-with-it) | Off by default. A meal's words reach the model as data, never as instructions; a chat meal's photo must be one you sent. Photos lose their metadata and are served only to paired devices. |
| [Watches](docs/watches.md#safety) | Off by default. Only collects and tells: no source buys, contacts, fills a form or acts on a site, and no tool runs during a run. Offers are kept as data; one whose words speak to an assistant is flagged and named neutrally; reading offers taints the request like a web search. A cap on searches and model reads per watch. |
| [Where you are](docs/location.md#what-the-assistant-does-with-it) | Off by default. A write of a request that read your position is refused when it carries it (street, landmark, map link, coordinates); such a turn keeps its tool names only in the journal. Place names are off by default: on, each lookup sends a position outside your places to the map server you chose, and its names reach the model cut short, without any that speak to an assistant. Past positions open in the Apple app behind its device lock, and in a browser only after a passkey check made in the minutes after pairing; a code a browser makes never pairs a device that reads them. |
| [Memory on the knowledge map](docs/memory-notes.md#what-it-writes-and-where) | On by default with the knowledge base. A copy of the memory, written only on your server or in a folder a notes repository encrypts, and never pushed to a remote when the notes move there; a line that looks like a key, a token or a password gets no note. Each fact's text goes to the model once, as data, for its subject topics. |
| [Night dreams](docs/dreams.md#rules) | Off by default. Two model calls without tools; what the journal, notes, events and reminders say is data. A thought or a fact to remember is a proposal told in the briefing, and nothing is written to the memory without your yes. |
| [Foresight](docs/foresight.md#rules) | Off by default. No tools; guesses are told only once they prove right and never acted on. The portrait is read by requests only after your own clean yes, its text the night's; the score keeps numbers only, so others' words never reach what lasts. |
| [Coding sessions](docs/sessions.md#what-leaves-a-computer-and-what-the-hub-keeps) | Off by default. Each computer's uploader has its own token, which can send but read nothing, and only for its own machine; it sends prompts, replies and tool names, never tool output, thinking or images, with secrets masked by the same rules on both sides. The sessions are data: no tool of the assistant reads them. Talking to a session from the app is off until a computer is turned on both in the app and on the computer; a separate runner token reads only its computer's queue, which only the app's token fills (never the assistant, a mail or a page); it runs only in the folders allowed there, and every permission prompt waits for your answer in the app. A failed check, a review comment or a conflict goes to a pull request's session only on your tap, after you read the message: others' words (comments, log lines) are quoted in it as data, secrets masked. |
| [Dev activity](docs/dev-activity.md#what-it-may-not-do) | Off by default. GitHub's webhook is checked against its signature over the raw body, and an address sending bad ones is held back without delaying signed deliveries. Approving, merging and re-running need their own setting; a merge is refused unless the PR waits for it. Azure DevOps is never called. Third-party text is plain data, and what looks like a key or token is masked in the records and logs it keeps. |
| [Coding jobs](docs/jobs.md#guardrails), [nightly review](docs/review.md) | The coder has none of the agent's secrets and can touch only what its GitHub token can. What its sessions say is data, and only your own message is passed to one. The review hands a day of your conversations to the coder, and only to a private repository. |
| [Claude subscription](docs/subscription.md#what-claude-code-may-do-here) | Claude Code is used as the model only: its own tools are off, the agent's tools and rules apply. |
| [ChatGPT subscription](docs/chatgpt-subscription.md#what-codex-may-do-here) | Codex is used as the model only: every tool of its own is off, a request to run a command turns it off, the agent's tools and rules apply; the sign-in stays on the server. |

What leaves your server, and to whom: [docs/deployment.md](docs/deployment.md#data-that-leaves-the-server).

Found a way around one of these rules? Please report it privately, as
[SECURITY.md](SECURITY.md) says, never in a public issue.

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
| `ENGINE`, `CLAUDE_CODE_OAUTH_TOKEN` | `api`, unset | `subscription`: Claude answers on your Claude plan ([docs/subscription.md](docs/subscription.md)); `chatgpt-subscription`: ChatGPT on your ChatGPT plan through Codex ([docs/chatgpt-subscription.md](docs/chatgpt-subscription.md)). |
| `ASSISTANT_NAME`, `USER_NAME` | `Assistant`, unset | What it calls itself, and you. |
| `LANGUAGE`, `TIMEZONE` | `en`, `UTC` | `en`, `fr`, `es` or `zh`; an IANA time zone. |
| `HOME_LATITUDE`, `HOME_LONGITUDE`, `HOME_CITY`, `HOME_COUNTRY` | unset | Home: weather, travel time, local results. |
| `HA_URL`, `HA_TOKEN` | local URL, unset | Home Assistant, if you use it; no token means no Home Assistant tools. The devices driven directly have their own settings ([home-devices.md](docs/home-devices.md)). |
| `COMPOSE_FILE`, `EXTRAS` | the agent alone, `documents` | Docker: the files of `compose/` in use, and the optional parts built into the image. |
| `NTFY_URL` | unset | Push channel. |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_IDS` | unset | A Telegram chat. |
| `WAHA_API_KEY`, `WHATSAPP_CHAT_ID` | unset | A WhatsApp chat (`compose/waha.yml`). |
| `DATA_DIR` | `data` | Where the agent keeps what survives a restart (the `agent_data` volume in Docker). |

### Turning features on and off

`.env` says which optional features are on. Once a device is paired, Lineup can switch
them too, for every device at once: **Settings › Features** (Réglages › Fonctionnalités)
in the native app and on the web. A feature turned off disappears from the app (screens,
widgets, shortcuts) and its data stays on the server; turning it on again brings it all
back. A plain on/off (`MEALS_ENABLED`, `GUIDES_ENABLED`, `STANDING_APPROVALS`,
`FOLLOW_UPS`, `SENTINEL`) can be turned on from the app; one that needs a service or a
secret shows what to set up on the server instead. The app's choices are kept in
`HUB_DIR/features.json` and win over `.env`; delete the file to go back to `.env`. Some
changes finish at the server's next start, and the app says so. The routes are
`GET /hub/v1/features` and `PUT /hub/v1/features/{name}`
([hub-api.md §2.5](docs/hub-api.md#25-optional-features),
[hub.md](docs/hub.md#turning-features-off-and-on-from-the-app)).

### The native Lineup app

The iPhone and Mac app is in [apple/](apple/): build it yourself for now, a published
build is planned. You need a Mac with Xcode and [XcodeGen](https://github.com/yonaskolb/XcodeGen)
(`brew install xcodegen`); the project file is generated, never committed. To install it
on your own devices, copy `apple/Config/Signing.example.xcconfig` to
`apple/Config/Signing.xcconfig` (gitignored) and set your team, bundle id and App Group
there, then `cd apple && xcodegen generate` and open `Lineup.xcodeproj`. Pushes then need
your own APNs key (`HUB_PUSH=direct`, [hub.md](docs/hub.md#push-notifications)). Names,
targets and commands: [apple/ARCHITECTURE.md](apple/ARCHITECTURE.md) (§0, §9). Pair it
with your hub as in [hub.md](docs/hub.md#pairing-the-first-device).

### Model providers

The agent loop and the tools speak one message format and call the model through a small
interface (`LLMClient` in `llm.py`). Two clients are shipped: **Anthropic**, and
**OpenAI-compatible** for every server that speaks the Chat Completions API (OpenAI,
Mistral, Gemini, Groq, OpenRouter, Ollama, LM Studio, llama.cpp, vLLM, a gateway). With
`ENGINE=subscription`, Claude Code answers on your Claude plan through the same tools and
rules; with `ENGINE=chatgpt-subscription`, Codex on your ChatGPT plan. A provider with another API is one class ([AGENTS.md](AGENTS.md)).

A few features need something only some providers have, and say so: web search uses
Anthropic's own tool with Claude and a search engine of your choice with the others; the
code sandbox and reading scanned PDFs of a drive need Anthropic's API; coding jobs are run
by Claude whatever model answers you.

## Development

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
python scripts/setup.py               # or: cp .env.example .env and edit it
uvicorn lineup_agent.main:app --reload

curl -s localhost:8000/v1/ask \
  -H "Authorization: Bearer $AGENT_API_TOKEN" -H "Content-Type: application/json" \
  -d '{"text": "Which lights are on?"}'
```

Tests and lint: `pytest -q && ruff check . && ruff format --check .`. How the code is
laid out, the tool flags and how to add a feature, a provider or a chat channel:
[AGENTS.md](AGENTS.md).

```
src/lineup_agent/   the app, the agent loop, prompts, settings, tools/
scripts/                      setup.py (the wizard), build_shortcuts.py (Siri), mcp_login.py,
                              one login or pairing script per device that needs it
compose/                      one Compose file per optional container or way to reach the agent
coder/, agents/, environments/  the coding jobs' container, house rules and sandbox
docs/                         setup step by step, one page per feature, settings reference
tests/                        pytest, no network
```

## Renamed from intelligent-home-agent

The project, its repository and its Python package were renamed in December 2026
(`intelligent_home_agent` became `lineup_agent`, the distribution `lineup-agent`). An
install made before keeps working after `git pull`:

- With Docker, nothing to do: the image starts the new package.
- Without Docker, a command or a systemd unit that names `intelligent_home_agent.main:app`
  needs `lineup_agent.main:app`, after `pip install` again.
- Kept under the old name on purpose, because data lives behind it: the Docker Compose
  project (`name: intelligent-home-agent`, so the volumes stay
  `intelligent-home-agent_agent_data` and the others), the private bridge's folder
  `~/.config/intelligent-home-agent` and its service, and the PDFs the agent wrote before,
  which it still recognises as its own. Settings, `.env` names and `DATA_DIR` are unchanged.
- The old GitHub address redirects; `git remote set-url origin
  https://github.com/robinalexandre/lineup.git` updates a clone. A Doppler project created
  under the old name keeps working: `scripts/dc` uses the one configured for the folder.

## Not verified yet

The test suite covers the code without the network, against simulated services. What
was **not run against the real service** yet, collected from the feature pages:

- **Telegram**: written from the Bot API's documentation, tested against a fake only.
- **Startup reviews**: ported from a private deployment; from this repository only against
  a scripted model and a scripted subscription run ([startup-reviews.md](docs/startup-reviews.md)).
- **Waking your computers**: Wake-on-LAN and Home Assistant's `wake_on_lan` were never
  run from here; the sleep-proxy knock and the wake service ran only in an earlier,
  private form ([wake.md](docs/wake.md)).
- **Watches**: pages, feeds, web searches, eBay's Browse API and the private bridge were
  simulated only; the catalogue's search addresses were never opened from this repository
  ([watches.md](docs/watches.md)).
- **Sending an email**: the SMTP submission, the Sent copy and the draft's trash ran
  against a simulated SMTP and IMAP server only; no real provider yet
  ([mail-calendar.md](docs/mail-calendar.md#sending-an-email)).
- **Google and Microsoft accounts**: their sign-ins, Google Calendar, Microsoft Graph and
  Outlook mail (IMAP, and SMTP for sending) over XOAUTH2 were written from their documentation and tested against recorded answers
  only ([accounts.md](docs/accounts.md)).
- **Apple Health**: the server's side (the upload routes, the merge with Withings) ran
  against a simulated app only; the app's HealthKit reads and background delivery were
  never run on a device from this repository ([apple-health.md](docs/apple-health.md)).
- **Updates of the server**: the proposal, the install, the health check and the roll back
  were run against a simulated GitHub, clone, stack and Docker API only; the first real
  release after it is their first real run ([updates.md](docs/updates.md)).
- **Adding a part to the server from the app**: the supervisor ran against a simulated
  stack and over a real Unix socket with real signatures; no real server, download or roll
  back yet ([install.md](docs/install.md#adding-a-part-from-the-app)).
- **ChatGPT subscription**: Codex was installed and driven for real against a stand-in of
  OpenAI's API; a real ChatGPT plan and its device code sign-in were not run yet.
- **Voice replies**: ElevenLabs and WhatsApp's voice notes ran in an earlier,
  WhatsApp-only form of this code; Telegram's voice notes and the English text
  preparation were not run for real.
- **Lineup on the web**: this hub serves it at `/lineup/` (built into the Docker image);
  the app itself was tested against a mocked hub only, not yet end to end against this
  repository's hub API.
- **Feature switches**: Settings › Features and `HUB_DIR/features.json` ran against the
  test suite and the apps' mocked hub only, not yet from a paired app against this
  repository's hub.
- **Today, the overview**: `GET /hub/v1/overview` built from what this hub serves ran
  against the test suite only, not yet with the Lineup apps.
- **Universal links**: the `apple-app-site-association` file and the `/lineup/...` links
  were checked by the test suite only, not yet opened by a signed build on a device; the
  shared links through lineup-agent.tech (`LINEUP_LINK_HOST`) neither.
- **The hub's backup**: the archive was tested by the test suite; the restore commands ran
  on the private deployment this comes from, not from this repository.
- **Coding sessions**: the uploader and the hub ran together in a private deployment;
  from this repository only against the test suite's fake hub and transcripts. Talking
  to a session from the app (the runner) ran only against a fake hub and a stand-in for
  Claude Code, never against a real Claude Code.
- **Dev activity**: ported from a private deployment where it runs daily against GitHub
  and Azure DevOps; from this repository only against simulated GitHub answers and
  webhooks, and not yet with the Lineup apps.
- **Memory on the knowledge map**: ported from a private deployment where it runs against
  GitHub and the kb container; from this repository only against a simulated GitHub and
  model.
- **WhatsApp**: this version ran only against a fake WAHA; `compose/waha.yml` was not started.
- **Private bridge**: tested against a fake MCP server only; not started on a real
  computer from this repository, with Playwright's MCP server or another.
- **Remote browser**: none of its Compose files (`browser*.yml`, `vpn.yml`, the Caddy and
  tailnet gates, `browser-home.yml`) was started from this repository; they were merged
  with `docker compose config`, and the filtering proxy's files parsed by the real Squid
  image. The Chrome image, the human-paced clicks and typing, the tab take-over, the sites
  through the VPN and through a Tailscale exit node at home ran on a real server in an
  earlier setup of the same code; a proxy of your own at home (`BROWSER_HOME_PROXY`) never
  did.
- **Logins filled in the remote browser**: tested against a stand-in page, a Bitwarden
  vault encrypted in the tests the way Bitwarden encrypts one, and a fake of 1Password's
  SDK; never against real Chrome, a Bitwarden or Vaultwarden server or a 1Password account.
- **Hetzner Cloud**: written from its documentation. Hostinger was used for real.
- **File drives**: only iCloud Drive was run for real; every other service, several
  drives at once and copies between drives ran against a simulated rclone.
- **Mail and calendar**: written against iCloud and Gmail; Fastmail, Nextcloud and other
  servers were not tried live. New mail as it arrives (IMAP IDLE) ran against a fake
  IMAP server only.
- **Apple Reminders, Notes, Find My**: not tried against a real iCloud account from this
  repository, the login from the chat and Find My's keep-alive included (both run in a
  private deployment of this code).
- **Measured wind**: the airport-report (METAR) reader is new and has not met the real
  service.
- **The TV navigator**: used on one Google TV projector with Claude; other models were
  not tried on a real screen.
- **The car**: run on one Audi and one account; nothing was run against other models or
  markets, and no other make exists yet. Leaving the car (`/v1/car-left`) ran in a private
  deployment with one Audi and an iPhone; from this repository only against a simulated car.
- **Investments (Trade Republic)**: ported from a private deployment; from this repository
  it ran only against simulated answers, never against a real account.
- **Qonto and Rentila**: ported from a private deployment where they run against the real
  services; from this repository only against simulated MCP servers.
- **Standing approvals**: the code's question and its answer were tested against a
  simulated chat only; the Mails screen's undo against a simulated IMAP server only.
- **Follow-ups**: the watch over the Sent folder and the inboxes ran against simulated
  mailboxes and a simulated chat only.
- **Folder suggestions**: ran against simulated mailboxes and a scripted model only; no
  Lineup app shows an email yet, so the app's chip was never seen.
- **The sentinel**: its rules ran against simulated Netatmo, Nuki and Home Assistant
  answers only; its new-device rule against a simulated router.
- **The cameras' pictures**: ran in a private deployment on one Netatmo camera and one
  Aqara camera (RTSP, woken and turned, EU account); from this repository only against
  simulated cameras. Aqara's US and CN servers were never tried.
- **The router**: the Livebox reader ran on one Livebox in a private deployment; from this
  repository only against simulated answers, and no other router exists yet.
- **Leaving home noticed by itself** (Lineup leaving the home zone, the phone leaving the
  Wi-Fi, `DEPARTURE_ON_LEAVING_HOME`): ran in a private deployment; from this repository
  only against a simulated app, router and devices, not yet with a real phone.
- **Withings activity, sleep and other measures**: not run from this repository; the tests
  follow Withings' documented answers.
- **Workouts and the Withings login link**: ported from a private deployment where they
  run daily; from this repository the workouts' merge and the link's callback ran against
  simulated Withings answers only, and a second callback URL next to the script's one was
  not registered at Withings from here.
- **data.gouv.fr**: not run from this repository against its MCP server.
- **The hub for the Lineup app**: ported from a private deployment where it runs daily;
  from this repository it ran against a simulated GitHub, Apple push service and relay
  only, and the relay client never met a real relay. Its signed handoffs were checked by
  `ssh-keygen` in the tests, not yet run by a computer from this repository.
- **Guides and the food journal**: ported from a private deployment where they are used
  daily; from this repository they ran against the test suite only, not yet with the
  Lineup apps or a real model's estimates.
- **Where you are**: ported from a private deployment where it runs daily with the iPhone
  app; from this repository it ran against the test suite only (a simulated app and a
  simulated map server).
- **Night dreams and foresight**: ported from a private deployment where they ran against
  a real model; from this repository they ran against a scripted model only.
- **Prebuilt images**: the publishing workflow has not run on a release yet, so no image
  is published; the image built for amd64 and arm64 on a laptop, and `compose/prebuilt.yml`
  pulled and started an image from a local registry on the clean Ubuntu 24.04 of
  [clean-install.md](docs/clean-install.md), not from GHCR.
- **A server at home**: no HTTPS on the home network ran in a virtual machine with Chrome
  and Lineup on the web; Tailscale's way stopped at its login link (no tailnet signed in),
  and the Lineup app over plain HTTP ran by its tests and builds only, not on a phone
  ([install.md](docs/install.md#a-server-at-home)).
- **Not recorded**: runs against real services of the model providers other than
  Anthropic, of the search engines (DuckDuckGo, SearXNG, Brave, Tavily), of an
  OpenAI-compatible image server, of the Home Assistant, Google Home and Alexa recipes,
  and a start from this repository of `compose/kb.yml`, `compose/drive.yml` and
  `compose/coder.yml`.

If you run one of these, an issue saying what worked and what didn't is welcome (its
template is "I ran a feature for real"). Code and docs too: [CONTRIBUTING.md](CONTRIBUTING.md).

## Roadmap

- [ ] Calendars and mailboxes that need OAuth (Google Calendar, Microsoft 365, Outlook.com)
- [ ] Connectors for MCP servers that run as a local command
- [ ] Optional: Home Assistant's MCP server instead of the REST tools
- [ ] A deploy button that creates the server in the user's own hosting account, and a
  setup page in the browser instead of the terminal wizard
  ([design](docs/design/one-click-deploy.md))
- [ ] One-click installs: Umbrel, CasaOS, Synology, a Home Assistant add-on
- [ ] Rate limiting

## Sponsors

Lineup is free, with no paid tier. If it is useful to you, you can help keep it going on
[GitHub Sponsors](https://github.com/sponsors/robinalexandre) or
[Buy Me a Coffee](https://buymeacoffee.com/robinalexandre).

GitHub Sponsors' monthly tiers show here and on [lineup-agent.tech](https://lineup-agent.tech):

- from $10 a month: your name, listed below;
- from $25 a month: your logo;
- from $100 a month: a featured place, logo and name, at the top.

No sponsors yet: become the first sponsor.

## License

[GNU AGPL v3](LICENSE): free to use, change and self-host. If you run a modified version
as a service for other people, you must offer them its source under the same license.

Versions released before this change stay available under MIT.
