# Deployment

For a first install, follow [setup.md](setup.md): it covers the same ground one choice at
a time. This page is the reference behind it: running without Docker, a reverse proxy of
your own, reaching Home Assistant from a VPS, and what leaves the server.

## Where to run it

Any machine with Docker or Python 3.12+ that can reach Home Assistant (if you use it) and
the internet. Common setups:

| Setup | Reaching Home Assistant | Reaching the agent from outside |
|---|---|---|
| Home server or mini PC on the same network as HA | `HA_URL=http://homeassistant.local:8123` | Tailscale, a tunnel, or a reverse proxy with HTTPS |
| A VPS | Through a private network (Tailscale, WireGuard...): nothing at home is exposed | A reverse proxy with HTTPS on the VPS |
| The HA machine itself, if it has the memory | `HA_URL=http://host.docker.internal:8123` (`http://localhost:8123` without Docker) | Same as the home server |

The agent itself is light (one Python process); the language model runs at the provider.
A small single-board computer that already runs HA may be too tight for both. Optional
parts weigh more: the remote browser some 700 MB of memory, the speech model and the
knowledge base's embedding model about 500 MB of disk each, Claude Code 400 MB.

## With Docker

```bash
git clone https://github.com/robinalexandre/lineup.git && cd lineup
python3 scripts/setup.py          # or: cp .env.example .env && chmod 600 .env, and edit it
scripts/dc up -d --build
scripts/dc logs -f agent          # the startup log lists the tools that are on
```

`scripts/dc` is `docker compose` with the settings from `.env`, or, once they are moved to
a secrets manager and the `.env` removed, from Doppler ([secrets.md](secrets.md)): no
secret in clear on the server's disk. Use it wherever a page says `docker compose`.

`docker-compose.yml` publishes the agent on `127.0.0.1:8000` only. To expose it, add one of
the files in `compose/` (Caddy, Traefik, Tailscale, Cloudflare Tunnel: see
[setup.md](setup.md#4-reaching-the-agent)), or point a reverse proxy you already run to
that port. With a Caddy installed on the host, for example:

```
agent.example.com {
    reverse_proxy 127.0.0.1:8000
}
```

The agent starts without Home Assistant: general questions work, home tools are off until
`HA_TOKEN` is set.

Smoke test:

```bash
curl -s https://agent.example.com/health
curl -s https://agent.example.com/health/ha -H "Authorization: Bearer $AGENT_API_TOKEN"
```

Update: `git pull && scripts/dc up -d --build`, or `scripts/update.sh` (the same,
keeping the coder container of the [coding jobs](jobs.md#updating-without-ending-its-sessions)
running unless it changed). What to back up:
[setup.md, step 6](setup.md#6-check-update-back-up).

## The images

Nothing has to be built on the server: every image Lineup makes is published with each
release, and every other one is pinned by digest.

**Ours** are built by [.github/workflows/images.yml](../.github/workflows/images.yml) for
each version tag (`v1.2.3`), for `linux/amd64` and `linux/arm64`, with their build
provenance and software bill of materials, at `ghcr.io/robinalexandre/lineup*`. Each gets
the release's tags: `1.2.3`, `1.2`, `1` and `latest`. The Compose files name them next
to their `build:`, so `up` pulls one that is not on the machine yet (`LINEUP_IMAGE_TAG`
picks the release, `latest` by default) and `up --build` builds it from the checkout
instead, for a change of your own or a coder with your repositories' tools. When an image
cannot be pulled, Compose builds it.

**Theirs** are written `name:tag@sha256:<digest>`: the tag says what it follows (`caddy:2`,
a version), the digest what runs, the same on every server until the pin moves. The digest
is the multi-platform index's: each machine pulls the build for its own processor.
`python3 scripts/pin_images.py` moves every pin to its tag's newest build (a security fix of
`caddy:2`), `python3 scripts/pin_images.py caddy` only those whose name holds `caddy`; to
take another version, change the tag and run it. `--check` fails on an image left unpinned
(the tests run it), `--sizes` gives each one's download per platform. It asks the
registries directly, no Docker needed. Review the diff and run the stack before you merge
a bump.

| Image | Made by | Download, amd64 / arm64 | Pulled |
|---|---|---|---|
| `ghcr.io/robinalexandre/lineup` (the agent, the hub, Lineup on the web, the setup page) | us | 186 / 185 MB | always (with `compose/prebuilt.yml`, the install and Hostinger) |
| `ghcr.io/robinalexandre/lineup:<tag>-full` (every optional part, `adb`) | us | 360 / 326 MB | instead of the one above, when `AGENT_VARIANT=full` (voice messages on the install) |
| `ghcr.io/robinalexandre/lineup-coder` | us | 533 / 534 MB | coding jobs (`compose/coder.yml`) |
| `ghcr.io/robinalexandre/lineup-home-proxy` | us | 5 / 6 MB | the remote browser's home exit (`compose/browser-home.yml`) |
| `ghcr.io/robinalexandre/lineup-home-control` | us | about 50 MB | the app's switch of the home exit node (`compose/browser-home.yml`) |
| `ghcr.io/robinalexandre/lineup-kb` (the knowledge base) | us, from [claude-code-kit](https://github.com/robinalexandre/claude-code-kit)'s `kb` at the commit `compose/kb.yml` pins | about 450 MB on disk (arm64, measured locally); its model about 250 MB more on its volume | always: on by default (`compose/kb.yml`, Hostinger) |
| `caddy:2` | Caddy | 25 / 24 MB | always on a server (`compose/deploy.yml`, `compose/caddy.yml`, Hostinger); the remote browser's gate |
| `python:3.13-slim` | Python | 43 / 43 MB | the install's setup page, until setup is done |
| `alpine:3.20` | Alpine | 4 / 4 MB | Hostinger: finds the server's address at each start |
| `tailscale/tailscale:stable` | Tailscale | 64 / 59 MB | a server at home on Tailscale; `compose/tailscale.yml`; the browser's home exit |
| `cloudflare/cloudflared:latest` | Cloudflare | 30 / 29 MB | a Cloudflare tunnel |
| `devlikeapro/waha:latest` | WAHA | 1066 MB / none | WhatsApp, also on Hostinger once switched on in the app (arm64: WAHA's own `arm` tag, `WAHA_IMAGE`) |
| `searxng/searxng:latest` | SearXNG | 104 / 101 MB | web search on your own SearXNG |
| `ollama/ollama:latest` | Ollama | 3473 / 2570 MB | a local model |
| `rclone/rclone:1.75.1` | rclone | 34 / 32 MB | file drives |
| `lscr.io/linuxserver/chrome` | LinuxServer.io | 1133 / 1088 MB | the remote browser, also on Hostinger once switched on in the app (with Squid, socat and Caddy below) |
| `ubuntu/squid:6.6-24.04_edge` | Canonical | 79 / 75 MB | the remote browser (its filtering proxy) |
| `busybox:1.37` | BusyBox | 2 / 2 MB | the remote browser (writes the proxy's lists, then exits) |
| `alpine/socat:1.8.0.3` | Alpine | 4 / 5 MB | the remote browser (its control port's relay) |
| `authelia/authelia:4.39.28` | Authelia | 28 / 26 MB | the remote browser's login page |
| `qmcgaw/gluetun:v3.41.3` | Gluetun | 15 / 15 MB | the remote browser through a VPN |

Downloads are the compressed layers, measured on 2026-12-08 (ours: built from this
page's commit, before the first release that publishes them); unpacked, an image takes two to three times that on disk.
Pulled "always" means
by every install; the rest only when the feature is on, i.e. its file is in `COMPOSE_FILE`.

On a server installed with [deploy/install.sh](install.md), `lineup` pulls the images of
the release checked out (`latest` on `main`), and `lineup update` fetches the newest ones;
`lineup start --build`, `lineup update --build` or `LINEUP_BUILD=yes` in
`/etc/lineup/lineup.conf` build them from the code instead.

## Without Docker

On Debian and Ubuntu, first `sudo apt install python3-venv libpango-1.0-0 libpangoft2-1.0-0`
(Pango for the PDFs; the agent runs without it, with no PDFs).

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install ".[documents]"             # add the extras you use: ".[documents,voice,icloud]"
python scripts/setup.py                # answer "n" to the Docker question
uvicorn lineup_agent.main:app --host 127.0.0.1 --port 8000
```

To keep it running on Linux, a systemd unit (`/etc/systemd/system/lineup.service`,
then `systemctl enable --now lineup`):

```ini
[Unit]
Description=Lineup
After=network-online.target

[Service]
User=agent
WorkingDirectory=/opt/lineup
ExecStart=/opt/lineup/.venv/bin/uvicorn lineup_agent.main:app --host 127.0.0.1 --port 8000
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

The agent keeps its files in `DATA_DIR` (`data/` in the working directory). Reaching it is
yours to set up (a reverse proxy, `tailscale serve 8000`, `cloudflared`): the files in
`compose/` show what each one needs. The parts that are containers of their own are yours
to run too, with the agent told where they are: a WAHA gateway (`WAHA_URL`), the knowledge
base (`KB_URL`), rclone (`DRIVE_URL`), the coder (`CODER_URL`). The remote browser is not
supported without Docker.

## Reaching Home Assistant from a VPS

Join the VPS and the HA machine to the same private network. With Tailscale, for example:
install the Tailscale add-on in Home Assistant, put the VPS on the tailnet, and use HA's
tailnet address in `HA_URL`. Restrict the VPS node with an ACL so it can only reach HA on
port 8123.

If you'd rather not install anything on the VPS host, run the VPN as a sidecar container
in userspace mode and let the agent go through its outbound HTTP proxy, which is what
`HA_PROXY_URL` is for (and `HOME_PROXY_URL`, for devices driven without Home Assistant:
[home-devices.md](home-devices.md#reaching-the-home-network)). `compose/tailscale.yml`
does it (and serves the agent on the tailnet); the part that matters for Home Assistant is:

```yaml
services:
  agent:
    environment:
      HA_PROXY_URL: http://tailscale:1055
    depends_on: [tailscale]
  tailscale:
    image: tailscale/tailscale:stable
    environment:
      TS_AUTHKEY: ${TS_AUTHKEY:?set TS_AUTHKEY}
      TS_USERSPACE: "true"
      TS_STATE_DIR: /var/lib/tailscale
      TS_OUTBOUND_HTTP_PROXY_LISTEN: 0.0.0.0:1055
    volumes: [tailscale_state:/var/lib/tailscale]
    restart: unless-stopped
volumes:
  tailscale_state:
```

## Data that leaves the server

Always, once a model is set:

- The conversation, with what the tools returned, goes to the language model provider.
  With `ENGINE=subscription` it goes to Anthropic through Claude Code, on your Claude
  plan; Claude Code's telemetry is switched off, and its transcripts of the turns stay on
  the server, in `DATA_DIR/claude` ([subscription.md](subscription.md)). With a local
  model (Ollama, LM Studio) it stays on your machine.

Per feature, only when it is on:

- Weather and outdoor forecasts: coordinates of home and of your spots go to Open-Meteo;
  a spot's coordinates to the sources of measured wind you chose.
- Travel time: the destination goes to OpenStreetMap's Nominatim and OSRM. Once a request
  has read private data, only a place taken from the calendar in that request is accepted.
- Web search: only the query, in a separate model request; with a search engine
  (DuckDuckGo, SearXNG, Brave, Tavily), the query goes to that engine and its results to
  your model.
- Web pages: the address of each page opened goes to its site, from the server's own
  address. After private content, only public-service sites ([web.md](web.md)).
- Investigations: a domain name goes to rdap.org, web.archive.org, crt.sh and DNS; a place
  or a photo's GPS position to Nominatim; a photo you sent, stripped of its metadata, is
  served at `PUBLIC_URL` for 15 minutes when a reverse image search is asked for.
- Mail, calendar, contacts, file drives, Apple apps, home devices with a cloud (Nuki,
  Netatmo, PetKit), Withings, a hosting provider, a broker (Trade Republic): the agent
  talks to the account you gave it, and what it reads there goes to the model like the
  rest of the conversation.
- Voice replies in a chat: the spoken part of a reply to your voice message goes to
  ElevenLabs ([chat.md](chat.md#voice-replies)).
- Connectors: what the agent asks each service you listed in `MCP_SERVERS`.
- GitHub: fixed search queries for your pull requests; the notes, memory or tasks
  repository you configured; with `GITHUB_REPOSITORIES`, the files it reads and the
  dependency names it checks at OSV.dev.
- Chat channels: your messages and the agent's replies go through WhatsApp (by the WAHA
  gateway you run) or Telegram. ntfy: the text of what is pushed.
- Generated pictures: the prompt and the pictures you name, to Google or OpenAI. The code
  sandbox: the task and the files you name, to Anthropic.
- Remote browser: pages are fetched by the Chrome next to the agent, from the server's
  address or, when you ask for another country, through your VPN provider.
- Coding jobs: the request and the repository go to Claude (Claude Code on your plan, or
  Managed Agents on the API). The nightly review also hands it a day of the journal, your
  conversations: [review.md](review.md) says exactly what.

Voice messages are transcribed on the server; the knowledge base's index and the drives'
index are built on the server.

## Later: packaging as a Home Assistant add-on

An add-on is a Docker image plus a small manifest, published from a Git repository:

```
lineup-addon/
  repository.yaml        # name/url of the add-on repository
  lineup_agent/
    config.yaml          # name, slug, arch, ports, options schema (API keys...)
    Dockerfile           # FROM the HA base image, installs this package
    run.sh               # reads /data/options.json, exports env vars, starts uvicorn
```

Add-ons can use the Supervisor token, so no long-lived token would be needed. Not done yet.
