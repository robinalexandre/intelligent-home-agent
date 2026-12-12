# Setup, step by step

Ten minutes to a working assistant, then one feature at a time. Each step has a few ways
to do it: pick the one that matches what you already have. Everything can be changed later.

The short version, on a machine with Docker, git and Python 3 (step 1 says how to get
them):

```bash
git clone https://github.com/robinalexandre/lineup.git
cd lineup
git checkout "$(git tag -l 'v*' --sort=-v:refname | head -n 1)"   # the latest release
python3 scripts/setup.py        # asks steps 2 to 5, writes .env
scripts/dc up -d --build        # the first build takes a few minutes
curl -s --retry 10 --retry-all-errors --retry-delay 2 localhost:8000/health
```

The last line waits for the agent to start, then prints `{"status":"ok",...}`. The third
line takes the latest release, which the published images and the updates follow
([updates.md](updates.md)); leave it out for the newest code of `main`, as a developer.
[clean-install.md](clean-install.md) is this path run from scratch on a clean Ubuntu 24.04,
with what it printed.

On a new Debian or Ubuntu server, [install.md](install.md) does all of this in one command,
Docker included, and starts Lineup at every boot; or as one block pasted into your
provider's form when the server is made.

The wizard (`scripts/setup.py`) needs only Python 3. It asks a short series of questions
(steps 2 to 5 below), then shows one menu, "what else do you want to set up now?", in the
ten groups of the setup page ([install.md](install.md#the-setup-page)): what it learns from
you, where to talk to it, mail and calendar, files, home and car, health and outdoors,
places, work and code, money, the web, then the server. A group's name picks all of it,
`none` picks nothing. Run it again later and choose **add**: it keeps your `.env` and asks
only about what you pick; the chats, the voice messages and how the agent is reached are
in the menu then too, and what the setup page marked "to connect later" is picked by
default. Everything it does can also be done by hand in `.env`:
each step below gives the exact lines, [.env.example](../.env.example) lists every setting
in the same order as this page, and [settings.md](settings.md) is the reference table.

| Step | Choices |
|---|---|
| [1. Where it runs](#1-where-it-runs) | a computer or home server, a Raspberry Pi or NAS, a VPS; with Docker or plain Python |
| [2. The model](#2-the-model) | Claude (API key, or your Claude subscription), OpenAI (API key, or your ChatGPT subscription), Mistral, Gemini, Groq, OpenRouter, a local model (Ollama, LM Studio), any OpenAI-compatible server |
| [3. The home](#3-the-home) | where you live; home control with the devices driven directly (no extra box), through Home Assistant, both, or none |
| [4. Reaching the agent](#4-reaching-the-agent) | this machine only, the home network, Tailscale, Tailscale Funnel, Cloudflare Tunnel, your own domain (Caddy, Traefik, another proxy) |
| [5. Talking to it](#5-talking-to-it) | Siri, Home Assistant Assist, Google Home, Alexa, the Lineup app's chat, WhatsApp, Telegram, push notifications, a scheduler, your own client |
| [6. Check, update, back up](#6-check-update-back-up) | |
| [Then add what you want](#then-add-what-you-want) | home devices, mail and calendar, files, the web, memory, tasks, connectors, and more: one line each |

## 1. Where it runs

The agent is one light Python process; the model runs at the provider, or on a machine of
yours (step 2).

| Where | Good when | Mind |
|---|---|---|
| A computer or home server, always on | Home Assistant is on the same network | Reaching it from outside the home is step 4. |
| A Raspberry Pi (4 or 5) or a NAS with Docker | You already have one running | 64-bit system; a Pi that already runs Home Assistant may be short on memory for both. |
| A VPS | You want it reachable from anywhere, with nothing exposed at home | It reaches Home Assistant through a VPN (step 3). |
| Your laptop | Trying it out | It only answers while the laptop is awake. |

Either way you need git, to fetch the code, and Python 3, for the wizard. A Mac and most
Linux servers have both; elsewhere, `sudo apt install git python3` on Debian or Ubuntu, or
[git](https://git-scm.com/downloads) and [Python](https://www.python.org/downloads/) on
Windows.

**With Docker** (recommended): install [Docker](https://docs.docker.com/get-started/get-docker/)
with the Compose plugin (on a Linux server, Docker's
[convenience script](https://docs.docker.com/engine/install/ubuntu/#install-using-the-convenience-script)
is the quickest). On Linux, let your own user run it, then log out and back in, or every
`scripts/dc` command stops on "permission denied while trying to connect to the docker
API":

```bash
sudo usermod -aG docker $USER
```

Every later choice that needs a container is a small file in
[`compose/`](../compose), added through `COMPOSE_FILE` in `.env`; the wizard writes that
line, so the command is always `scripts/dc up -d --build`. The agent's image is built
here from the code you cloned; [a prebuilt image](#a-prebuilt-image) can replace that
build.

**Without Docker**: Python 3.12 or later. On Debian and Ubuntu, Python's `venv` and the
Pango library that writes PDFs come apart:
`sudo apt install python3-venv libpango-1.0-0 libpangoft2-1.0-0`
(without Pango the agent runs, with no PDFs).

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install ".[documents]"
python scripts/setup.py                # answer "n" to the Docker question
uvicorn lineup_agent.main:app --host 127.0.0.1 --port 8000
```

Step 4 is then yours to set up (a reverse proxy, `tailscale serve 8000`, `cloudflared`),
and the features that are containers (knowledge base, file drives, remote browser, coding
jobs) are yours to run. [deployment.md](deployment.md#without-docker) has a systemd unit.

### A prebuilt image

By default the agent's image is built on your machine from the code you cloned: you run
exactly what you read, with the optional parts you picked (`EXTRAS`, `SYSTEM_PACKAGES`).
Each release (a `v1.2.3` tag) also publishes it, for `linux/amd64` and `linux/arm64`
(a Raspberry Pi 4 or 5 with a 64-bit system), at `ghcr.io/robinalexandre/lineup`, with
its build provenance and software bill of materials. It saves the build, a few minutes and
some memory on a small machine. In `.env` (Docker Compose 2.24 or later), add
`compose/prebuilt.yml` right after `docker-compose.yml`, before the other files you use,
and name the release you checked out:

```bash
COMPOSE_PATH_SEPARATOR=:
COMPOSE_FILE=docker-compose.yml:compose/prebuilt.yml
LINEUP_IMAGE_TAG=1.2.3
```

The command becomes `scripts/dc up -d`: the agent is pulled instead of built. Mind:

- The image has documents, Claude on your subscription and the remote browser's driver
  (`EXTRAS=documents,subscription,browser`, no `SYSTEM_PACKAGES`). For voice messages, home
  devices' libraries, iCloud, the investments or `adb`, the `full` variant has every part:
  `AGENT_VARIANT=full` (the wizard sets it). With parts of your own, build it here; the
  wizard says so when it sees both.
- Keep the checkout and the images on the same release (`git checkout v1.2.3` and
  `LINEUP_IMAGE_TAG=1.2.3`): the Compose files and scripts come from the checkout.
  `latest` follows the newest release, at each `up`.
- The other images Lineup makes (the coding jobs' coder, the remote browser's home proxy)
  are pulled too, with or without this file; `--build` builds them here
  ([deployment.md](deployment.md#the-images)).

## 2. The model

The model must support **tool calling** (function calling): that is how the agent reads a
calendar or switches a light.

| Choice | `.env` | Notes |
|---|---|---|
| Claude, API key | `LLM_PROVIDER=anthropic`, `LLM_API_KEY=` (console.anthropic.com) | The default. `LLM_MODEL` defaults to `claude-sonnet-5-5`. |
| Claude, your Claude subscription | `LLM_PROVIDER=anthropic`, `ENGINE=subscription`, `CLAUDE_CODE_OAUTH_TOKEN=`, `EXTRAS=documents,subscription` | No API bill; a few seconds slower per reply. See below. |
| OpenAI | `LLM_PROVIDER=openai`, `LLM_API_KEY=`, `LLM_MODEL=` | |
| OpenAI, your ChatGPT subscription | `LLM_PROVIDER=openai`, `ENGINE=chatgpt-subscription` | No API bill; a few seconds slower per reply; you sign in from the chat. [chatgpt-subscription.md](chatgpt-subscription.md). |
| Mistral | `LLM_PROVIDER=mistral`, `LLM_API_KEY=`, `LLM_MODEL=` | |
| Google Gemini | `LLM_PROVIDER=gemini`, `LLM_API_KEY=`, `LLM_MODEL=` | Through Google's OpenAI-compatible endpoint. |
| Groq | `LLM_PROVIDER=groq`, `LLM_API_KEY=`, `LLM_MODEL=` | |
| OpenRouter | `LLM_PROVIDER=openrouter`, `LLM_API_KEY=`, `LLM_MODEL=vendor/model` | Many models behind one key. |
| Ollama (local) | `LLM_PROVIDER=ollama`, `LLM_MODEL=` | No key, nothing leaves the machine. See below. |
| LM Studio (local) | `LLM_PROVIDER=lmstudio`, `LLM_MODEL=` | Start LM Studio's server first. |
| Any other server | `LLM_PROVIDER=openai-compatible`, `LLM_BASE_URL=http://.../v1`, `LLM_MODEL=` | llama.cpp, vLLM, LocalAI, a company gateway. A key only if it wants one. |

Model names change often, so only Anthropic has a default: copy the name from your
provider's model list. Small local models call tools less reliably than large hosted ones;
if the agent answers without looking anything up, try a larger model.

**Claude on your Claude subscription** (Pro, Max...): Claude Code runs inside the agent,
signed in to your plan, and answers through the agent's own tools and rules. On a computer
with a browser run `claude setup-token` and paste the token (the wizard's
"claude-subscription" choice). Each reply starts a Claude Code process: fine in a chat or
for a briefing, slow for a voice assistant. It can't read a file you send; with an API
key as well, the API takes those turns and the spoken replies
(`SUBSCRIPTION_DISPLAYS`). It is your own plan for your own use: read its terms.
[subscription.md](subscription.md) has the details.

**A local model with Ollama**:

- *In Docker, next to the agent*: add `compose/ollama.yml` to `COMPOSE_FILE` (the wizard
  offers it), start, then pull the model once: `scripts/dc exec ollama ollama pull <model>`.
- *Ollama already on the same machine*: `LLM_BASE_URL=http://host.docker.internal:11434/v1`
  when the agent runs in Docker (Ollama must listen on all interfaces:
  `OLLAMA_HOST=0.0.0.0`); nothing to set without Docker.
- *Ollama on another machine*: `LLM_BASE_URL=http://<its address>:11434/v1`.

Web search works with every model with nothing to set: see [the web](#the-web) below.

## 3. The home

**Where you live** gives the weather, travel times and local search results. The wizard
looks the coordinates up from a town's name (it sends that name to Open-Meteo), or type
them:

```bash
HOME_CITY=Springfield
HOME_COUNTRY=US
HOME_LATITUDE=0.0
HOME_LONGITUDE=0.0
TIMEZONE=America/New_York
```

**Home control** takes two ways, alone or together; the wizard asks which. With neither,
skip this: the agent still answers questions, gives the weather and the briefing.

| | Direct integrations | Home Assistant |
|---|---|---|
| Good when | your devices are among the brands below | you already run Home Assistant, or have devices the agent doesn't know |
| Runs at home | nothing more; for a server elsewhere, one always-on device as a Tailscale subnet router | Home Assistant |
| Set up | each device's settings ([home-devices.md](home-devices.md)) | `HA_URL`, `HA_TOKEN` (below) |

Both together work too: keep each device under one of them
([home-devices.md, both together](home-devices.md#3-both-together)).

### Direct integrations

The agent speaks to each device itself, or to its maker's cloud: no extra box.

| Device | Reached through | What it takes |
|---|---|---|
| Philips Hue lights | the home network | the bridge's address and an app key |
| Devialet Phantom speaker | the home network | its address |
| Google TV / Android TV (TV, projector, box) | the home network | its address, paired once from home |
| Apple TV, HomePods | the home network | their addresses, paired once from home |
| Cameras with an RTSP stream | the home network | each stream's address and login |
| The router (an Orange Livebox so far): who is home | the home network | its admin password |
| Nuki smart lock | Nuki's cloud | a Nuki Web API token |
| Netatmo cameras, weather station, thermostat | Netatmo's cloud | a developer app, a login once |
| An Aqara camera, woken and turned | Aqara's cloud (unofficial) | a login once |
| PetKit feeder, litter box | PetKit's cloud (unofficial) | a second PetKit account |
| A connected car (an Audi so far) | the maker's cloud (unofficial) | a login once |

Give each device on the home network a fixed address in your router (a DHCP reservation).
When the agent runs elsewhere (a VPS), it reaches them through a
[Tailscale subnet router](home-devices.md#reaching-the-home-network) at home: any
always-on device (an Apple TV, a Raspberry Pi, a NAS), `compose/tailscale.yml` and
`TS_EXTRA_ARGS=--accept-routes`. The clouds need nothing. Settings, pairing and what each
tool may do: [home-devices.md](home-devices.md).

### Home Assistant

[Home Assistant](https://www.home-assistant.io/) knows nearly every device. Create a token
in Home Assistant: your profile (bottom left) > **Security** >
**Long-lived access tokens** > Create. Better, create a dedicated non-admin user for the
agent and make the token from that user.

| The agent is... | `HA_URL` | Also |
|---|---|---|
| on the same network as Home Assistant | `http://homeassistant.local:8123`, or `http://<its IP>:8123` if that name doesn't resolve from Docker | |
| on the Home Assistant machine itself | `http://host.docker.internal:8123` | |
| elsewhere (a VPS), both on Tailscale | `http://<HA's tailnet name or 100.x address>:8123` | Add `compose/tailscale.yml` and `TS_AUTHKEY`: the agent reaches Home Assistant through that sidecar (`HA_PROXY_URL` is set for you). On the Home Assistant side, install the Tailscale add-on. |
| elsewhere, another VPN (WireGuard, ZeroTier) | Home Assistant's address on that VPN | Set the VPN up on the host; nothing to add in `.env`. |
| elsewhere, Home Assistant Cloud (Nabu Casa) or your own HTTPS address | `https://<your remote address>` | Your Home Assistant is then reachable from the internet: keep its login protected by 2FA. |

```bash
HA_URL=http://homeassistant.local:8123
HA_TOKEN=<the long-lived token>
```

The agent only sees common device types (`HA_EXPOSED_DOMAINS`) and asks for a yes in a
later message before acting on locks, alarms and covers (`HA_SENSITIVE_DOMAINS`). Hide
anything else with `HA_ENTITY_DENYLIST`. The [security model](../README.md#security-model)
says what the code enforces.

## 4. Reaching the agent

Clients (your phone, a speaker, Home Assistant) send HTTP requests to the agent with the
token from `.env`. Choose by where those clients are. A chat in WhatsApp or Telegram
needs none of this: the agent calls out, so "this machine only" is enough.

| Choice | Address clients use | You need | In `.env` |
|---|---|---|---|
| **This machine only** (default) | `http://127.0.0.1:8000` | nothing | nothing |
| **The home network** | `http://<machine's IP>:8000` | clients at home, on the same network | `AGENT_BIND=0.0.0.0` |
| **Tailscale** | `https://<name>.<tailnet>.ts.net` | a free Tailscale account, its app on your phone | `compose/tailscale.yml`, `TS_AUTHKEY` |
| **Tailscale Funnel** | the same address, public | Funnel allowed for the node in your tailnet policy | as above, plus `TS_SERVE=funnel` |
| **Cloudflare Tunnel** | `https://<hostname you choose>` | a domain managed by Cloudflare | `compose/cloudflared.yml`, `TUNNEL_TOKEN` |
| **Your own domain, Caddy** | `https://<your domain>` | a DNS record to this machine, ports 80 and 443 open to it | `compose/caddy.yml`, `AGENT_DOMAIN` |
| **Your own domain, Traefik** | `https://<your domain>` | a Traefik you already run with the Docker provider | `compose/traefik.yml`, `AGENT_DOMAIN` |

How to choose:

- Only voice satellites or Home Assistant at home talk to it: **the home network** is
  enough. It is plain HTTP, so never use it on a machine with a public address.
- Your phone must reach it away from home, and you are the only user: **Tailscale** keeps
  it off the public internet. The phone needs the Tailscale app connected.
- It must work from a device you can't put on a VPN (a HomePod away from home, a hosted
  scheduler): a public address, with **Funnel** or **Cloudflare Tunnel** when you can't or
  don't want to open ports at home, **Caddy** on a VPS or where you can.
- You already run a reverse proxy (nginx, a NAS's built-in one): keep the default and
  point the proxy to `127.0.0.1:8000`.

On a server installed by [install.md](install.md), its own Caddy reaches it; on a private
address, the install asks instead between Tailscale (recommended, a real certificate on a
`.ts.net` name) and no HTTPS on the home network, an explicit choice with its risk
([a server at home](install.md#a-server-at-home)). The Lineup app takes plain HTTP for a
home network's address only (`192.168.x.x`, `10.x.x.x`, `172.16.x.x` to `172.31.x.x`) and
shows **Non chiffré** in Settings while it is paired that way.

With a public address, the bearer token is the only thing between the internet and your
home: keep the generated one (43 random characters), and don't share the Siri Shortcut
files, which contain it.

The `.env` lines for each choice (the wizard writes them):

```bash
# Tailscale: enable MagicDNS and HTTPS certificates in the admin console (DNS page) first.
COMPOSE_PATH_SEPARATOR=:
COMPOSE_FILE=docker-compose.yml:compose/tailscale.yml
TS_AUTHKEY=tskey-auth-...        # admin console > Settings > Keys
TS_HOSTNAME=home-agent           # the <name> in the address
# TS_SERVE=funnel                # public instead of tailnet-only

# Cloudflare Tunnel: Zero Trust > Networks > Tunnels > create one, add a public hostname
# whose service is http://agent:8000, copy the token.
COMPOSE_PATH_SEPARATOR=:
COMPOSE_FILE=docker-compose.yml:compose/cloudflared.yml
TUNNEL_TOKEN=...

# Caddy
COMPOSE_PATH_SEPARATOR=:
COMPOSE_FILE=docker-compose.yml:compose/caddy.yml
AGENT_DOMAIN=agent.example.com

# Traefik: TRAEFIK_NETWORK is the Docker network it shares with its services.
COMPOSE_PATH_SEPARATOR=:
COMPOSE_FILE=docker-compose.yml:compose/traefik.yml
AGENT_DOMAIN=agent.example.com
TRAEFIK_NETWORK=proxy
TRAEFIK_CERTRESOLVER=letsencrypt
```

Several files combine, joined with `:`, e.g.
`COMPOSE_FILE=docker-compose.yml:compose/caddy.yml:compose/ollama.yml`.

## 5. Talking to it

Pick one or several; each is independent.

| Channel | Free questions | Briefing | What it takes |
|---|---|---|---|
| Siri (iPhone, HomePod, Mac, CarPlay) | yes | spoken or as a notification | [siri-shortcut.md](siri-shortcut.md); a Mac builds the Shortcuts for you. Needs step 4 beyond "this machine only". |
| Home Assistant Assist (voice satellites, the companion app on Android and watches) | yes | yes | [integrations.md](integrations.md#home-assistant-assist) |
| Google Home, Alexa | through a Home Assistant routine | yes | [integrations.md](integrations.md#google-home--google-assistant) |
| The Lineup app's chat (iPhone, Mac, web) | yes, in writing, with files and voice messages | yes, and you can answer it | The hub (`HUB_ENABLED`, `HUB_CHAT` on by default) and a paired app; no messaging app: [chat.md](chat.md#the-lineup-app) |
| WhatsApp | yes, in writing, with files and voice messages | yes, and you can answer it | A WAHA gateway you run (`compose/waha.yml`; an unofficial WhatsApp client) and `WHATSAPP_CHAT_ID`: [chat.md](chat.md#whatsapp) |
| Telegram | yes, the same | yes, the same | A bot of your own, nothing else to run: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_IDS`: [chat.md](chat.md#telegram) |
| Push notifications (ntfy, any phone or desktop) | no | yes | `NTFY_URL=https://ntfy.sh/<a long random topic>`, then the ntfy app: [integrations.md](integrations.md#phone-and-desktop-notifications-ntfy) |
| A scheduler (cron, Home Assistant, a hosted one) | n/a | yes | `POST /v1/briefing`: [integrations.md](integrations.md#scheduled-tasks-cron-a-chat-or-coding-assistant-app) |
| Your own client | yes | yes | `POST /v1/ask` with `Authorization: Bearer <AGENT_API_TOKEN>`: [integrations.md](integrations.md) |

A chat or a push channel is also what lets the agent speak first: the briefing at a set
time, reminders, alerts ([tasks and alerts](#tasks-and-alerts) below).

The quickest way to a first conversation with nothing exposed: Telegram.

```bash
TELEGRAM_BOT_TOKEN=123456:AA...     # from @BotFather, /newbot
TELEGRAM_CHAT_IDS=4242              # your chat's id; the wizard reads it for you
```

## 6. Check, update, back up

```bash
scripts/dc ps                             # every service "running" or "healthy"
scripts/dc logs agent | grep tools:       # the tools that are on, from what you configured
curl -s <address>/health                  # {"status":"ok",...}
TOKEN=$(grep '^AGENT_API_TOKEN=' .env | cut -d= -f2)
curl -s <address>/health/ha -H "Authorization: Bearer $TOKEN"     # {"home_assistant":true}
curl -s <address>/v1/ask -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" -d '{"text": "What can you do?"}'
```

`scripts/dc` is `docker compose` with the settings from `.env`, or from a secrets manager
when there is no `.env` ([secrets.md](secrets.md)); plain `docker compose` works the same
with a `.env`.

If something is off:

| Symptom | Look at |
|---|---|
| `permission denied while trying to connect to the docker API` | Your user can't run Docker yet: `sudo usermod -aG docker $USER`, then log out and back in (step 1). |
| `curl` prints nothing right after `up -d` | The agent is still starting: wait a few seconds, or keep `--retry` as in the short version. |
| The agent container restarts in a loop | `scripts/dc logs agent`: a setting is missing or wrong, and the last lines name it. |
| `home_assistant: false` | `HA_URL` from inside the container (`homeassistant.local` often doesn't resolve there: use the IP), the token, or the VPN sidecar's logs. |
| A tool you expected is missing from `tools:` | Its settings: each tool is only on when configured; the log says why a feature is off. |
| The model answers but never uses a tool | The model doesn't support tool calling, or is too small: try another. |
| `The model server answered 404` | `LLM_MODEL` isn't a model of that provider, or `LLM_BASE_URL` lacks its `/v1`. |
| The Tailscale address has no certificate | Enable HTTPS certificates in the tailnet's DNS settings, then restart the sidecar. |

**Update**: on a release, `git fetch --tags`, `git checkout` the newest `v` tag as above,
then `scripts/dc up -d --build`; the assistant tells you in the chat when a release is out
([updates.md](updates.md)). On `main`: `git pull && scripts/dc up -d --build`, or
`scripts/update.sh`, which does both and leaves the coding jobs' coder container running
unless it changed ([jobs.md](jobs.md#updating-without-ending-its-sessions)) (without
Docker: `git pull`, `pip install ".[documents]"` with the extras you use, restart).

**Back up** two things:

- `.env`: every secret and every choice. Better: keep them in a secrets manager, with no
  `.env` in clear on the server ([secrets.md](secrets.md)); `scripts/dc`, which this
  guide uses, then reads them from there.
- The `agent_data` volume (`DATA_DIR`, `./data` without Docker): the memory, the journal,
  the tasks, the chats and their files, renewed logins
  ([what is in it](settings.md#what-the-agent-keeps-on-disk)).

Some features keep a login in a volume of their own, which you would otherwise redo:
`waha_sessions` (WhatsApp), `drive_config` (file drives), `browser_profile` and
`browser_auth` (remote browser), `tailscale_state` and `browser_home_state` (the home
connection's node), `coder_work` (coding jobs). The others
(`caddy_data`, `ollama_models`, `kb_data`) only hold what can be fetched again.

What leaves your server, and to whom: [deployment.md](deployment.md#data-that-leaves-the-server).

## Then add what you want

Everything below is off until its settings are filled in, and none of it is needed by
the rest. To add one: run `python3 scripts/setup.py` again and choose **add**, or put the
lines in `.env` by hand; then `scripts/dc up -d --build`. Each page starts the same
way: what it does, what you need, the settings, how to check it works, and what was and
wasn't verified against the real service.

### Home devices

| Feature | Gives you | Needs | Page |
|---|---|---|---|
| Devices driven directly | Philips Hue lights, a Devialet speaker, a Google TV / Android TV device, an Apple TV and HomePods, a Nuki lock, Netatmo cameras and sensors, a picture now from any RTSP camera (an Aqara woken and turned), a PetKit feeder and litter box, a connected car (an Audi so far), who is home from the router (a Livebox so far); no extra box | each device's address or account; from a server elsewhere, a Tailscale subnet router at home; three of them an optional library | [home-devices.md](home-devices.md#1-direct-integrations) |
| Home Assistant | every device it knows, beside the direct ones or instead | its address and a token (step 3) | [home-devices.md](home-devices.md#2-home-assistant) |
| Leaving home | what is still unlocked, on or playing when you leave, fixed on your yes | a device above or Home Assistant, and a phone automation calling `POST /v1/departure`, Lineup leaving the home zone or your phone leaving the Wi-Fi | [home-devices.md](home-devices.md#leaving-home) |
| Leaving the car | what is left unlocked or open on the car when your phone lets go of it | the car above, and phone automations calling `POST /v1/car-left` | [home-devices.md](home-devices.md#leaving-the-car) |
| The sentinel | alerts for a new device on the network, motion while you are away (with the picture), low batteries, devices offline; it never acts | `SENTINEL=true`, a router, Netatmo or Nuki, a Home Assistant presence entity for motion, a chat or ntfy | [home-devices.md](home-devices.md#the-sentinel) |
| Health | "what do I weigh?", steps, sleep, the week's workouts, other measures, the trend; read-only | Withings devices and a free developer application | [health.md](health.md) |

### Mail and calendar

| Feature | Gives you | Needs | Page |
|---|---|---|---|
| Mail | recent and searched emails; when you allow it, drafts, flags and filing (never deletes; a draft sent only on your tap, where you turned sending on); parcels noted from shipping emails | IMAP with an app password: Gmail, iCloud, Fastmail, most hosts. Outlook.com / Microsoft 365 with their sign-in, from Lineup's Accounts ([accounts.md](accounts.md)) | [mail-calendar.md](mail-calendar.md#mail) |
| Follow-ups | asked in the chat when nobody answered an email you sent, and the reminder drafted on your tap | an account with `"write":true`, a chat channel | [mail-calendar.md](mail-calendar.md#follow-ups) |
| Calendar | your day, when to leave for an appointment; when you allow it, new events | CalDAV with a password: iCloud, Fastmail, Nextcloud...; Google Calendar and Microsoft 365 with their sign-in, from Lineup's Accounts | [mail-calendar.md](mail-calendar.md#calendar) |
| Contacts' birthdays | birthdays in the agenda | CardDAV, same login | [mail-calendar.md](mail-calendar.md#contacts-birthdays) |

### Files and documents

| Feature | Gives you | Needs | Page |
|---|---|---|---|
| File drives | browse, search (by name and by content), read and file your documents | an rclone sidecar (`compose/drive.yml`) and a login per drive: Google Drive, iCloud Drive, OneDrive, Dropbox, a NAS, S3... | [drives.md](drives.md) |
| Documents and pictures | PDFs written, forms filled, pages extracted, drawings; on by default with Docker | nothing; a Google or OpenAI key for generated pictures; Anthropic's API for the code sandbox | [documents.md](documents.md) |

### The web

| Feature | Gives you | Needs | Page |
|---|---|---|---|
| Web search | answers from the web, on by default | nothing: Claude's own tool with Anthropic, DuckDuckGo with the others; or your SearXNG (`compose/searxng.yml`), a Brave or Tavily key | [web.md](web.md#search) |
| Web pages | public pages and documents read; on by default | nothing | [web.md](web.md#reading-pages) |
| Investigations | a photo's metadata, a domain's age, archives, places; off by default | `INVESTIGATIONS_ENABLED=true`; a public address for reverse image search | [web.md](web.md#investigations) |

### Memory and knowledge

| Feature | Gives you | Needs | Page |
|---|---|---|---|
| Memory | facts you tell it to remember, procedures that worked, a search of past conversations; on by default | nothing (files in `DATA_DIR`), or a GitHub repository of yours | [memory.md](memory.md) |
| Knowledge base | your own Markdown notes searched before it says it doesn't know; on by default | `compose/kb.yml`: the notes are kept on your server, a GitHub repository is optional | [knowledge.md](knowledge.md) |
| Memory on the knowledge map | each fact it remembers and each procedure as a note of the knowledge base, filed by subject; on by default | the knowledge base; with a notes repository, `NOTES_REPO` and a folder it encrypts with git-crypt | [memory-notes.md](memory-notes.md) |
| Night dreams | at night it goes back over the day, and the morning briefing may tell a thought, a link with older days or a fact worth remembering; off by default | the journal, a chat channel or `NTFY_URL`; two model calls a night | [dreams.md](dreams.md) |
| Foresight | guesses of your next day checked the night after and told once they prove right, an idea some mornings, a weekly portrait of you that it reads once you adopt it; off by default | the night dreams; up to three more model calls a night | [foresight.md](foresight.md) |

### Tasks and alerts

| Feature | Gives you | Needs | Page |
|---|---|---|---|
| Tasks | "remind me tomorrow at ten", "every Monday tell me...", the briefing by itself every morning | a chat channel or `NTFY_URL` (step 5) | [tasks.md](tasks.md) |
| Notes for your coding sessions | reminders and handoff notes in a repository, pull requests waiting for you, your repositories read | a GitHub token, a notes repository | [tasks.md](tasks.md#the-notes-repository) |
| Standing approvals | the email you file in the same folder every month, or the reminder list you tick, done without asking once you said so; off by default | mail or Apple Reminders, a chat channel | [standing-approvals.md](standing-approvals.md) |
| Updates | each new release proposed in your main chat with what's new and an Install button, installed, checked and rolled back by itself if it fails; on by default (`SELF_UPDATE=ask`) | a server of `deploy/install.sh` or the Hostinger link; a chat channel | [updates.md](updates.md) |

### Chat channels

| Feature | Gives you | Needs | Page |
|---|---|---|---|
| WhatsApp, Telegram | a written conversation with files, voice messages and one-tap approvals; where the agent's own messages arrive | step 5 above | [chat.md](chat.md) |
| Voice assistants, push, schedulers | Siri, Home Assistant Assist, Google Home, Alexa, ntfy, cron | step 5 above | [integrations.md](integrations.md), [siri-shortcut.md](siri-shortcut.md) |
| The Lineup app | your reminders and handoff notes on the iPhone and the Mac, paired from a link the agent sends, with push notifications | `PUBLIC_URL` (step 4); a notes repository for the notes | [hub.md](hub.md), its API in [hub-api.md](hub-api.md) |
| Handoffs that run by themselves | a note written in Lineup runs on one of your computers with no one there, signed by the hub's key that computer trusts | `HUB_SIGNING=true`, the hub, claude-code-kit's handoff runner on the computers | [hub.md](hub.md#handoffs-that-run-by-themselves) |
| Waking your computers | a computer at home woken when a handoff is due on it or its browser (the private bridge) is needed, or on your word | `WAKE_DEVICES`: Wake-on-LAN from a server at home, Home Assistant, or a Mac's sleep proxy | [wake.md](wake.md) |

### Lineup, the app

| Feature | Gives you | Needs | Page |
|---|---|---|---|
| Lineup on the web | the hub's app in a browser, installable: today, reminders, handoffs, pull requests, recipes, meals, timers | the hub API, HTTPS (step 4); built into the image | [lineup-web.md](lineup-web.md) |
| The project's site | lineup-agent.tech: the landing page and the shared link host that opens the published app for any hub. Only for whoever publishes the app; a hub only names it (`LINEUP_LINK_HOST`) | a domain and a Traefik on a server | [site.md](site.md) |
| The push relay | sends the pushes of hubs that have no APNs key of their own, with the published app's key. Only for whoever publishes the app; a hub only names it (`HUB_PUSH_RELAY_URL`) | the app's APNs key, a domain and a Traefik on a server | [relay.md](relay.md) |
| Guides | workout programmes, recipes and step-by-step guides the assistant writes, followed in Lineup with timers; the sessions you log, read back to make the next ones progress | `GUIDES_ENABLED=true`, the hub (`HUB_ENABLED`) | [guides.md](guides.md) |
| Goals and activity | a few long-term goals with progress rings, and this week's activity at a glance, in Lineup | `GOALS_ENABLED=true`, the hub (`HUB_ENABLED`); sessions, Withings or the food journal to measure | [goals.md](goals.md) |
| Apple Health | steps, workouts, sleep, heart rate, weight and more from your iPhone or iPad, type by type as you allow it, kept on your server and merged with Withings | `APPLE_HEALTH_ENABLED=true`, the hub (`HUB_ENABLED`), Lineup on an iPhone or iPad | [apple-health.md](apple-health.md) |
| Projects | long tasks (holidays, a route, a move) planned in dated steps in Lineup: the assistant drafts, you validate, each step becomes a reminder; it never books or pays | `PROJECTS_ENABLED=true`, the hub (`HUB_ENABLED`), a notes repository (`NOTES_REPO`) for the reminders | [projects.md](projects.md) |
| Food journal | meals noted in Lineup or told in the chat, estimated by the model, with the day's totals against your targets and a word on its balance | `MEALS_ENABLED=true`, the hub (`HUB_ENABLED`), a model that reads pictures | [meals.md](meals.md) |
| Watches | a search or a price followed across sites (a flat, an object, a car, a trip, a hotel), told only when something changes; every offer in Lineup | `WATCHES_ENABLED=true`; a web search for "any site"; the hub for the screen | [watches.md](watches.md) |
| Where you are | "where am I?", "where is my phone?", where you were, as stays; tasks that run when you arrive somewhere or leave | `LOCATION_ENABLED=true`, the hub (`HUB_ENABLED`), Lineup on your phone | [location.md](location.md) |
| Coding sessions | your Claude Code sessions from every computer listed, read and searched in Lineup, with which ones are open | `HUB_SESSIONS=true`, the hub (`HUB_ENABLED`), the uploader paired on each computer | [sessions.md](sessions.md) |
| Dev activity | your pull requests, review requests, pipeline runs and followed issues in Lineup, with pushes when one needs you; approve and merge on GitHub if you allow it | `HUB_DEV=true`, the hub (`HUB_ENABLED`), a notes repository the pr-watch skill syncs to | [dev-activity.md](dev-activity.md) |

### Connectors and hosting

| Feature | Gives you | Needs | Page |
|---|---|---|---|
| Connectors | any service with an MCP server (a bank, an accounting tool, a cloud provider): read freely, changed only on your yes | the server's address and a login | [connectors.md](connectors.md) |
| Plugins | Python code of your own: tools, loops, routes, words for its instructions, and a persona file, without a fork. For people who code | a module with a `setup(ctx)`, `PLUGINS` or `PLUGINS_DIR` | [plugins.md](plugins.md) |
| Qonto | one or several Qonto business accounts read, and their paperwork (receipts, client invoices) on your yes; never a payment | Qonto's MCP server, signed in once per organisation | [qonto.md](qonto.md) |
| Your servers | state, metrics, backups, Docker projects; a restart or a snapshot on your yes | an API token at Hostinger or Hetzner Cloud (others: a connector) | [hosting.md](hosting.md) |
| Investments | your portfolio, gains, the value's history and transactions, read-only; Trade Republic first | a Trade Republic account, the `investments` extra (an unofficial API) | [investments.md](investments.md) |
| Startup reviews | a deal's documents checked on the web, a verdict and a PDF memo; deals compared and a budget split | `STARTUP_REVIEWS_ENABLED`, the Claude subscription or Anthropic's API | [startup-reviews.md](startup-reviews.md) |

### Apple apps

| Feature | Gives you | Needs | Page |
|---|---|---|---|
| Reminders, Notes, Find My | reminders read and written, notes read, devices found | an iCloud login typed once in the agent's container, the `icloud` extra | [apple.md](apple.md) |

iCloud's calendar, contacts and mail are under [mail and calendar](#mail-and-calendar),
iCloud Drive under [file drives](#files-and-documents), an Apple TV and HomePods under
[home devices](#home-devices), Siri under step 5.

### Remote browser

| Feature | Gives you | Needs | Page |
|---|---|---|---|
| Sites behind your login | a real Chrome you log into from a link; the agent then opens pages, clicks and downloads there (a statement, an invoice) | Docker, some 700 MB of memory, and step 4 with Caddy, Traefik or Tailscale | [browser.md](browser.md) |
| Seen from another country | prices as shown to a visitor from elsewhere | the remote browser and a VPN subscription | [browser.md](browser.md#seen-from-another-country-optional) |
| Sites that block servers | the remote browser sends the sites you list through your VPN, or through your home connection | the VPN above, or a Linux machine at home on your tailnet (or a proxy you run at home) | [browser.md](browser.md#sites-that-refuse-a-server) |
| Sites that block even that | a browser on your own computer, for the few sites whose bot protection refuses the server | a computer of yours on the same tailnet, Node.js, Python 3 | [private-bridge.md](private-bridge.md) |

### Coding jobs and nightly review

For people who code; off by default.

| Feature | Gives you | Needs | Page |
|---|---|---|---|
| Coding jobs | a fix or a feature on one of your GitHub repositories, done by Claude Code, ending in a pull request | a chat or push channel, a scoped GitHub token, a Claude plan (`compose/coder.yml`) or Anthropic's API | [jobs.md](jobs.md) |
| Nightly review | a pull request that fixes what made the agent fail the day before | the coding jobs and your own private copy of this repository; read the page first | [review.md](review.md) |

### Outdoor

| Feature | Gives you | Needs | Page |
|---|---|---|---|
| Activities | the forecast the way each activity needs it: wind per spot, surf per beach, a dry window for a ride, a run, a hike | your home location; spots for wind sports and surf | [outdoor.md](outdoor.md) |
| Wind measured now | readings from beacons, airports or official stations near your spots | a spot; a free id for Météo-France | [outdoor.md](outdoor.md#wind-measured-now) |
| Alerts | a message when a good window is coming | a chat channel or `NTFY_URL` | [outdoor.md](outdoor.md#alerts) |

### Reference

[settings.md](settings.md) (every setting), [deployment.md](deployment.md) (running it,
what leaves the server), [secrets.md](secrets.md) (the secrets in a secrets manager
instead of `.env`), [subscription.md](subscription.md) (Claude on your plan),
[the security model](../README.md#security-model).
