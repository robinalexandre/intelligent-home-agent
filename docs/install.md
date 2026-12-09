# Install on a server, in one command

For a new server rented at a hosting company, or any computer running Debian or Ubuntu:
one command, or one block pasted when the server is made, installs Docker and Lineup,
opens a setup page in your browser for the questions, and starts Lineup at every boot.
The questions are the same as in [setup.md](setup.md); everything this does can be done
by hand from there.

## What you need

- A server with **Ubuntu 24.04 or 22.04, or Debian 12**, and its root access (or a user
  with `sudo`). Any provider works: Hetzner, DigitalOcean, Hostinger, OVHcloud, Scaleway,
  Linode, or a computer at home.
- **Memory and disk by what you want it to do**: [how big a server](#how-big-a-server),
  below. With less than 3.5 GB of memory and no swap, the install adds a 2 GB swap file.
  Nothing is built on the server: Lineup's images are downloaded, ready-made.
- **Ports 80 and 443** open to the server (the provider's firewall, if you use one), for
  its HTTPS certificate and the page; and 22 for SSH. A server at home needs none of
  them: [a server at home](#a-server-at-home).
- An API key for the model you choose (step 2 of [setup.md](setup.md#2-the-model)), or
  your Claude subscription's token, or a local model.

## How big a server

Pick the size from what you want Lineup to do; you can move to a bigger plan later, the
data stays. Measured on a server with everything on, at rest: the agent about 1.2 GB of
memory, the knowledge base about 0.85 GB, the remote browser about 1 GB, the WhatsApp
bridge 0.3 to 0.5 GB, the coding agent about 2.2 GB; some 6 GB used in all.

| What you want | Memory | Processors | Disk | At Hostinger |
|---|---|---|---|---|
| **The essentials**: chat, mail, calendar, memory, your notes (the knowledge base), dreams; the AI by API key or your Claude subscription | 4 GB | 1 to 2 vCPU | 20 GB | KVM 1 |
| **Everything** (recommended): the essentials, plus WhatsApp, the remote browser, several mailboxes | 8 GB | 2 vCPU | 40 GB | KVM 2 |
| **With the coding agent**: coding jobs on your repositories, on top of everything | 16 GB | 4 vCPU | 80 GB | KVM 4 |

- **Disk**: the agent's image is about 0.8 GB on disk (0.3 GB to download), the Claude
  subscription's Claude Code included. The remote browser and the WhatsApp bridge are about
  1 GB each to download, more once unpacked; the coding agent keeps clones of your
  repositories and a cache of 5 GB at most (`CODER_CACHE_MAX_GB`). Leave room for what the
  agent keeps (mail, documents, memory) and for the system's own updates.
- **A local AI (Ollama)** is not recommended on a rented server: without a graphics card a
  model answers slowly, and it needs 16 GB of memory or more on top of the rest. An API key
  or your Claude subscription answers faster for less.
- Hostinger's plans ([its VPS page](https://www.hostinger.com/vps-hosting), checked on
  2026-12-08): KVM 1 is 1 vCPU, 4 GB, 50 GB of disk; KVM 2 is 2 vCPU, 8 GB, 100 GB; KVM 4
  is 4 vCPU, 16 GB, 200 GB. Any provider works with the same numbers.

## With a terminal

Log in to the server (`ssh root@<its address>`, or the provider's web console) and run:

```bash
curl -fsSL https://raw.githubusercontent.com/robinalexandre/lineup/main/deploy/install.sh | sudo sh
```

It installs what is missing, then opens the setup page and says where, with its code:

```
lineup: installing Docker, from Docker's own script (get.docker.com)
lineup: fetching the code (main) into /opt/lineup
lineup: installed. One step is left, the questions: a name, the AI model, where you live, how
lineup: you talk to it. They write /opt/lineup/.env, readable by root only.
lineup: the setup page is open for an hour:  https://203.0.113.5/setup
lineup: its setup code (typed on the page; also in  sudo lineup setup-code):  7KQ4M-XH2PT-9WRCA
lineup: the browser may say the connection failed for a minute or two, while the address
lineup: gets its certificate: reload then.
lineup: or answer them in this terminal instead:  sudo lineup setup --terminal
```

Rather read the script before running it? Download it, read it, then run it:

```bash
curl -fsSLO https://raw.githubusercontent.com/robinalexandre/lineup/main/deploy/install.sh
less install.sh
sudo sh install.sh
```

## Without a terminal: a cloud config

Most providers take a *cloud config* (also called *user data* or *cloud-init*) when a
server is made: Hetzner names the field **Cloud config**, DigitalOcean **User data**. Paste
the whole of [deploy/cloud-init.yaml](../deploy/cloud-init.yaml) there:

```yaml
#cloud-config
write_files:
  - path: /etc/lineup/install.env
    permissions: "0644"
    content: |
      # LINEUP_REF=main
runcmd:
  - [sh, -c, "curl -fsSL https://raw.githubusercontent.com/robinalexandre/lineup/main/deploy/install.sh | sh"]
```

The server installs everything by itself in a few minutes after its first start (its log
is `/var/log/cloud-init-output.log`), then opens its setup page. Its code is on the
server's console (the provider's panel has a console view), or with
`sudo lineup setup-code`.

The cloud config holds no secret, and must not: whatever runs on the server can read it
back, and the provider keeps it. What it may hold is `LINEUP_SETUP_HASH`, the SHA-256 of a
setup secret made in your browser: useless to whoever reads it. Then the browser that made
it opens `https://<the server>/setup#<the secret>` and you type nothing; what comes after
`#` is never sent to a server, and the page takes it out of the address bar.

## In one click at Hostinger

The **Deploy on Hostinger** button on the project's site creates a VPS in your own
Hostinger account and runs [deploy/hostinger.yml](../deploy/hostinger.yml) with Hostinger's
Docker Manager. The button is Hostinger's own link
([its format](https://www.hostinger.com/support/deploy-on-hostinger-button)):
`https://www.hostinger.com/docker-hosting?compose_url=<the Compose file>&REFERRALCODE=<code>`;
the site shows it only with the project's referral code, and says so under it.

Docker Manager runs that one Compose file and nothing else: no install script, no systemd,
no `lineup` command. Each part of the path above is a container instead, with the same
rules:

- **The setup code** is in the log of the `setup` container (Docker Manager, the project,
  its logs), which only your Hostinger account sees. This path has no secret made in the
  browser: the link carries no cloud config.
- **Closed?** After an hour unused, restart the `setup` container from Docker Manager: a
  new code is in its log. Once your answers are in, a restart opens nothing.
- **Root's side** is the `warden` container: root inside it, without the dangerous
  capabilities, with no path of the host and no Docker socket. As on a server, it reads
  what the page writes as hostile, takes your answers once, writes the agent's settings
  with an API token it makes, mints the pairing codes (within 30 minutes, ten at most),
  then closes setup for good. The page runs as a user of its own and never sees the
  agent's settings. The warden then stays, for the optional services (below).
- **HTTPS** by Caddy, for the server's IP address, as above.
- **The knowledge base** is the `kb` container, always on, from its published image
  (`ghcr.io/robinalexandre/lineup-kb`): your notes kept on the server
  ([knowledge.md](knowledge.md)), about 0.6 GB of memory at rest. The setup page's "Sync
  with a Git repository" is not offered here: set `KB_REPO` and `KB_GITHUB_TOKEN` in Docker
  Manager's environment of the project instead.
- **Updates**: the images are the latest release of the major version (`:1`). A new
  release is proposed in your chat; once you say yes, the `updater` container, the only one
  with the Docker socket, installs it and rolls back if the agent does not answer
  ([updates.md](updates.md#the-hostinger-path-why-the-updater-has-the-docker-socket)).

### WhatsApp and the remote browser

Both are in the Compose file, so Docker Manager downloads and creates them with the rest,
and both wait, idle, until you turn them on: on the setup page (WhatsApp in *Where to talk
to it*, the remote browser in *The web*), or later in the app, **Settings > Features**.
Turned off there, they stop within seconds; turned on again, they come back with what
they kept (the linked number, the sites you are logged into). No terminal, nothing to
edit.

- **WhatsApp**: once on, the same screen of Lineup on the web shows a QR code; scan it
  from WhatsApp > Linked devices on your phone. The assistant then writes to you in your
  "Message yourself" chat ([chat.md](chat.md#whatsapp) says what this means for your
  account).
- **The remote browser**: **Open the browser** in the same screen opens its page, on your
  server's address at port 8443, from a link that works once, within ten minutes, for the
  browser that opens it (twelve hours, then ask again). When a site needs you to log in,
  the assistant tells you to open it from there: it never sends a link in the chat, so
  nothing it reads can make it give one away. Nobody else reaches the page: it has no
  password of its own, the agent is its door.
- **How it works**: each of these containers starts on a small gate that does nothing
  (a shell and `sleep`, under 3 MB of memory) until the warden puts a mark in that
  container's own volume; it then runs the program the image was made for, and stops it
  when the mark goes. The app asks the warden through a file; the warden accepts only
  "on" or "off" for these two names, makes their secrets itself, writes the agent's
  settings, and the agent starts again on them by itself. No container gets the Docker
  socket ([the design](design/one-click-deploy.md#optional-services-without-the-docker-socket)).
- **What it costs**: about 2.3 GB more to download at the first deploy (WhatsApp's
  gateway 1.1 GB, Chrome 1.1 GB, its proxy 0.08 GB; the whole stack about 2.7 GB), some
  5 GB more on disk, whether you use them or not. Turned on, WhatsApp takes 0.4 to 0.6
  GB of memory and the browser about 0.7 GB: the essentials fit a 4 GB server (KVM 1)
  with both on, at light use; with many sites or a busy WhatsApp, take 8 GB.
- **On an ARM server** (Hostinger's are amd64), set `WAHA_IMAGE=devlikeapro/waha:arm`
  and `BROWSER_IMAGE=lscr.io/linuxserver/chromium:latest` in Docker Manager's
  environment for the project.
- **Not on this path yet**: the knowledge base and the coding agent (their images are
  built from source, none is published), Tailscale (it needs a key typed somewhere), the
  file drives (their logins are made in a terminal), your own search engine. They need a
  server installed by `install.sh` for now.

What is different from a server installed by `install.sh`:

- **Every model but Ollama.** An API key, any OpenAI-compatible server, or your **Claude
  subscription**: the published image has Claude Code in it, and the page asks for the
  token of `claude setup-token` exactly as on a server installed above (the same check,
  kept only in the agent's settings file, never shown or logged). Ollama is not offered:
  nothing else runs next to the image, and a small server without a graphics card could not
  run a model well anyway ([how big a server](#how-big-a-server)).
- **The settings file** is `root:10001` mode 640 (the agent runs as 10001 and reads it,
  read-only), where a server installed above has it mode 600 for root alone.
- **The page stops itself.** At the end of setup the warden stops reading what the page
  writes and empties its folder, but it cannot remove the page's container (that needs
  the Docker socket, which nothing gets here). A page that was taken over could keep
  answering at `/setup`; it would hold no secret and nothing would read what it writes.
  Stop the `setup` container in Docker Manager to be sure.
- **Updates and settings** go through Docker Manager: a newer image tag in the Compose
  file, the containers' logs to see what happens. WhatsApp and the remote browser are
  switched from the app (above); other features added later need the settings file in
  the `agent_config` volume, edited from Hostinger's browser terminal.
- **It needs the published image** `ghcr.io/robinalexandre/lineup:1`, from the first
  release (1.0.0) on; the remote browser needs a release that has its files and its
  driver in the image (the one after 2026-12-08): with an older one, the app does not
  offer it.

**Tested on 2026-12-08** without Hostinger: the same file run by `docker compose up` on a
fresh Ubuntu 24.04 with Docker only, the image built there under its published name,
Pebble standing in for Let's Encrypt (one line added to Caddy's rules to trust it). The
code showed in the `setup` log only, an IP certificate came, a restart gave a new code,
Chromium went through every step (the page offered no subscription and no Ollama), the
agent started with the token the warden made (`.env` `root:10001` 640), and **I'm done**
left `/setup` answering 404 with the page's volume empty; after a reboot the agent
answered and the setup containers stayed down. Not run: Hostinger's Docker Manager itself.

**WhatsApp and the remote browser on this path, 2026-12-08**, in a fresh Ubuntu 24.04 VM
(arm64, 4 GB) with Docker only, the file run by `docker compose up` (the ARM images set as
above, the agent's image built there under its published name): every optional container
idled at its gate (0.6 to 2.6 MB each); WhatsApp and the browser chosen on the setup page
(its API, as the page sends it) started with the agent, WAHA answering the app's link
with a real QR code and Chromium's page served only to a browser that came through a
door link (401 without it, with a forged cookie, or with the same link twice); each turned
off and on from `PUT /hub/v1/features/…` stopped or started within seconds, the agent
starting again on its own; after a reboot both stayed as they were. The warden had no
socket and no host path (`CapEff` 0xb, read-only root), and refused every other ask
(another name, a link, a folder, "on; reboot"), `.env` unchanged. Not run: Hostinger's
Docker Manager, amd64 (Google Chrome, `devlikeapro/waha:latest`), Caddy's port 8443 with a
real certificate (no public address in the VM), a phone scanning the code.

**The subscription on this path, 2026-12-08**: the image built with Claude Code in it for
arm64 (0.8 GB, 0.3 GB compressed) started the agent from a read-only settings file with
`ENGINE=subscription` and printed `engine: Claude subscription (...)`; the page's answers
going through the warden to the agent's settings, the token in no log and no other file,
by `tests/test_hostinger.py`. Not run: a real Claude plan answering on this path, amd64.

## The setup page

At `https://<the server's address>/setup`, in English, French, Spanish or Simplified Chinese
(the browser's language), phone or computer:

1. **You**: the assistant's name, your first name, its language, your time zone.
2. **The AI**: an API key (Anthropic, OpenAI, Mistral, Gemini, Groq, OpenRouter, with a
   link to where each is made), your **Claude subscription** (run `claude setup-token` on
   a computer with a browser and paste the token, as in the terminal), a model on the
   server with Ollama (not on the Hostinger path), or any OpenAI-compatible server.
3. **Home**: your town, looked up with Open-Meteo for the weather and travel times.
4. **What it does**: everything Lineup does, in ten groups (what it learns from you,
   where to talk to it, mail and calendar, files, home and car, health and outdoors,
   places, work and code, money, the web), each with a **Turn all on** switch and its
   details folded under it. What needs nothing more turns on at once; what needs an
   account, a key or a login (a mailbox, a calendar, a drive, the car...) is marked **to
   connect later** and never holds the setup up. **Next** keeps the defaults, a working
   assistant: what it learns from you (its memory, the night dreams and your habits,
   standing approvals), the Lineup app, the guides, the check before you leave and the
   web pages. Telegram's bot token can be given here, or later.
5. **Pair**: once the agent is started and answers, a QR code to scan with the Lineup app
   (a pairing code valid ten minutes, once), and a button for Lineup on the web.

The answers go through the terminal wizard's own steps (`scripts/setup.py`), so `.env` is
the same as if you had answered in a terminal: written mode 600, readable by root only,
never shown back. What is to connect later is kept as `WANTED_FEATURES`; the app lists
it until it is connected ([hub-api.md](hub-api.md#26-still-to-connect)). To connect one:
`sudo lineup setup --terminal`, choose **add**: the menu has the same groups, and what is
still to connect is picked by default ([setup.md](setup.md#then-add-what-you-want)). On
the one-click Hostinger deploy, WhatsApp and the remote browser chosen here start with the
agent, nothing to connect in a terminal
([above](#whatsapp-and-the-remote-browser)).

**How it is kept yours** ([the design](design/one-click-deploy.md#the-setup-page)):

- **A setup code locks it.** The server keeps only the code's SHA-256 and compares in
  constant time. Wrong tries slow an address down (five a minute, then a growing wait,
  twenty in all), and many from everywhere make wrong tries wait ten minutes; the right
  code always gets in and is never deleted by wrong ones, so nobody can spoil your setup
  by guessing. It is made on the server at its first start (15 characters, about 73 bits) and
  shown only there: the install's output, the console, `sudo lineup setup-code` (a file
  readable by root only). Or it is made in your browser, as above.
- **An hour**, from the page's first start, to unlock it.
- **One session, once.** The right code opens one session, in the browser that typed it,
  and is deleted: it opens nothing else, not even a second tab elsewhere (a reload in the
  same browser carries on). The session lasts an hour; once your answers are in, you have
  30 minutes to pair the app, then the page closes. Once you press **I'm done** (or at the
  end of either), `/setup` is gone for good and its container removed.
- **Root does not trust it.** The page runs as its own user, without privileges, and
  writes into one folder; root takes its answers from there once, only as a plain file of
  that user, checks every key and value against a short list, and writes `.env` itself,
  with the agent's API token it makes. Root also mints the app's pairing code and gives
  the page only its link: the page never holds the token. Nothing it writes can change
  which containers run or how, nor change the answers once taken
  ([why](design/one-click-deploy.md#root-does-not-trust-the-page)).
- **HTTPS from the first boot**, by Caddy ([compose/deploy.yml](../compose/deploy.yml),
  [deploy/Caddyfile](../deploy/Caddyfile)): with no domain name, Let's Encrypt gives the
  server's IP address a certificate of six days, renewed by Caddy. The first one takes a
  minute or two: until then the browser can't connect. At home, Tailscale's certificate,
  or none on the home network if you chose it ([a server at home](#a-server-at-home)).
- **Its own rules**: it loads nothing from elsewhere, runs no inline script, can't be put
  in a frame, takes writes only from itself (a session cookie and a CSRF token on each),
  and logs no request. Nothing typed on it ever appears in a log; the only line that
  carries a secret is the setup code made on the server, on purpose, for whoever controls
  the server.

**Closed?** After the hour: `sudo lineup setup --new-code`, or
restart the server from the provider's panel and read the new code on its console.

**A name instead of an IP address**: point a DNS record to the server, and set
`LINEUP_ADDRESS=<the name>` in the cloud config (or `/etc/lineup/lineup.conf`, then
`sudo lineup setup`).

**A server at home**: [below](#a-server-at-home).

## A server at home

A computer at home, behind your router, has a private address (`192.168.x.x`, `10.x.x.x`,
`172.16.x.x` to `172.31.x.x`, or a carrier's shared `100.64.x.x`). No public certificate
can name it, and browsers and the Lineup app refuse a connection without one. The install
sees such an address, whether it found it or you gave it in `LINEUP_ADDRESS`, and asks
which way you want:

```
lineup: this server's address, 192.168.1.20, is private (a home network): no public
lineup: certificate can name it, and browsers and the Lineup app refuse a connection
lineup: without one. Two ways:
lineup:   1. Tailscale (recommended): ...
lineup:   2. No HTTPS, on the home network only: ...
lineup: your choice, 1 or 2 [1]:
```

**1. Tailscale (recommended).** [Tailscale](https://tailscale.com) is a private network
between your own devices, free for personal use. The server joins yours and gets a name
such as `lineup.<your tailnet>.ts.net`, with a real HTTPS certificate that browsers and
the Lineup app accept; your phone and computers reach it wherever they are, with the
Tailscale app signed in to the same account. Nothing is opened on your router.

- Before: in the Tailscale admin console, **DNS**, turn on **MagicDNS** and **HTTPS
  Certificates** (once per tailnet).
- The install asks for an **auth key** (admin console, **Settings**, **Keys**; typed
  hidden, kept in a file only root reads, deleted once the server is in), or, with none,
  shows a **login link** on the console: open it on any device signed in to Tailscale.
  The page and the key never cross the network unencrypted.
- The setup page is then at `https://lineup.<your tailnet>.ts.net/setup`, the address the
  app pairs with too. Tailscale takes Caddy's place in front of the page and the agent
  ([compose/deploy-tailscale.yml](../compose/deploy-tailscale.yml)), on the server's
  Tailscale name only, never on the internet (no Funnel).

**2. No HTTPS, on the home network only.** Lineup answers in plain HTTP on the server's
home address, and nowhere else. **The connection is not encrypted: someone on the same
Wi-Fi could see what you exchange, the pairing code included. Avoid it on a shared Wi-Fi.**
The install asks you to type `yes` to that. Then:

- Caddy listens on port 80 of that address only, without a certificate
  ([compose/deploy-http.yml](../compose/deploy-http.yml),
  [deploy/Caddyfile.http](../deploy/Caddyfile.http)); the setup page is at
  `http://192.168.1.20/setup` and says it is not encrypted.
- The Lineup app accepts plain HTTP for a home network's address only, and shows **Non
  chiffré** in Settings while it is paired that way; Lineup on the web shows it under the
  sidebar.
- Never for a public address: the install, root's check of the page's answers
  ([deploy/setup_drop.py](../deploy/setup_drop.py)) and the app each refuse it.

Without a terminal (a cloud config), the install takes Tailscale and shows its login link
on the server's console; set `LINEUP_HTTPS=lan-http` and `LINEUP_ACCEPT_HTTP=yes` for the
second way. Or give the server a public name whose ports 80 and 443 your router forwards
to it, in `LINEUP_ADDRESS`. The choice is kept in `/etc/lineup/lineup.conf`
(`LINEUP_HTTPS`); to change it, run the install again with the other one and
`sudo lineup setup --reopen`.

## What it does

[deploy/install.sh](../deploy/install.sh), in order; run again, it changes nothing that is
already there:

1. Stops unless it runs as root on Debian or Ubuntu.
2. Installs `curl`, `git`, `python3` and the certificates if one is missing.
3. Installs Docker with Docker's own script ([get.docker.com](https://get.docker.com)), if
   `docker compose` is not there yet, from a temporary folder of its own.
4. Adds a 2 GB swap file on a server with less than 3.5 GB of memory and no swap.
5. Clones the code into `/opt/lineup`: the latest release (read from GitHub's releases
   page), or the release or branch you name.
6. Finds the server's address (the one it goes out with), unless you gave one; for a
   private address, asks how HTTPS comes ([a server at home](#a-server-at-home)).
7. Installs the `lineup` command (`/usr/local/bin/lineup`), a message at login while setup
   is not done, `lineup.service`, which starts Lineup at every boot,
   `lineup-apply.path`, which takes the setup page's answers, `lineup-update.path`,
   which installs a release once you said yes to it ([updates.md](updates.md)), and
   `lineup-supervisor.service`, which adds a part you asked for from the app
   ([below](#adding-a-part-from-the-app)), with the key the agent signs those asks with
   (`/etc/lineup/supervisor.key`, root's only).
8. Opens the setup page: Caddy and the page, in a plain Python container with the code
   mounted read-only, so it opens in seconds while the agent's image is fetched later.

When the page has the answers, `lineup apply` moves them to `/opt/lineup/.env`, pulls the
agent's published image (the release checked out, `latest` on `main`; with voice messages,
the variant that has them) and starts it behind the same Caddy; when setup is done it
removes the page. Every image is pulled, none built
([deployment.md](deployment.md#the-images)); `LINEUP_BUILD=yes` builds them from the code
instead, for developers.

Nothing else is changed: no user is added, no firewall rule, no SSH setting.

Settings, in the environment or in `/etc/lineup/install.env`:

| Setting | Default | |
|---|---|---|
| `LINEUP_DIR` | `/opt/lineup` | Where the code and `.env` go. |
| `LINEUP_REF` | the latest release | A release tag (`v1.2.3`) or a branch. Unset, the newest published release, read from GitHub (`main` if GitHub cannot be read): its images are published, and the server's [updates](updates.md) follow releases. `main`, for developers: the newest code, updated by hand with `lineup update`. |
| `LINEUP_REPO` | the project's | Your own copy of the repository. |
| `LINEUP_SWAP` | `2G` | The swap file's size; `0` for none. |
| `LINEUP_ADDRESS` | its own IPv4 | The name or IP address the certificate and the page are for. |
| `LINEUP_SETUP_HASH` | none | The SHA-256 of a setup secret made elsewhere; none: a code made on the server. |
| `ACME_CA` | Let's Encrypt | Another ACME directory (a test CA). |
| `LINEUP_HTTPS` | asked for a private address | `tailscale` or `lan-http` ([a server at home](#a-server-at-home)). |
| `LINEUP_ACCEPT_HTTP` | none | `yes`: you accept no HTTPS on the home network (`lan-http` needs it). |
| `LINEUP_TAILSCALE_AUTHKEY` | asked | A Tailscale auth key; in the environment only, never in `install.env`. |
| `LINEUP_BUILD` | none | `yes`: the images are built on the server from the code, never pulled (kept in `/etc/lineup/lineup.conf`). A build takes minutes and memory. |

## The lineup command

Run as root (`sudo lineup ...`):

| Command | Does |
|---|---|
| `lineup setup` | Opens the setup page for an hour (or says it is already set up). |
| `lineup setup --new-code` | The same with a new code: the last one is dead, its tries and its hour forgotten. |
| `lineup setup-code` | The code made on this server, while the page is open. |
| `lineup setup-close` | Closes the setup page now; done by itself 30 minutes after your answers are in. |
| `lineup setup --reopen` | On a server already set up: the page again, from the start, with a new code; the current `.env` is kept aside as `.env.before-reopen-<date>`. The only way the page's answers are taken a second time. |
| `lineup setup --terminal` | The questions of [setup.md](setup.md) here instead (`scripts/setup.py`), then fetches the images and starts the agent. Run again: add features, or start over. |
| `lineup status` | What runs, and whether the agent answers. |
| `lineup logs` | The agent's log, as it goes (Ctrl-C to stop). |
| `lineup diagnose` | A file to share when stuck (below), in `/root`, readable by root only. |
| `lineup start`, `lineup stop` | Start or stop it. |
| `lineup update` | On a release (the default): the newest release of its major version, checked against the project's releases, started with its images, and rolled back if the agent does not answer as that release within five minutes ([updates.md](updates.md)). On a branch: its newest code and the newest images, restarted. |
| `lineup self-update` | Run by `lineup-update.path` when you tapped Install in the chat or the app: the same as `lineup update` on a release, for the release you said yes to. |
| `lineup supervisor` | Run by `lineup-supervisor.service`: adds or removes a part you asked for from the app ([below](#adding-a-part-from-the-app)). `lineup stack <compose words>` is its way to the stack: `docker compose` exactly as `lineup start` runs it. |
| `--build` | After `start`, `update` or `setup --terminal`: builds the images here from the code instead of pulling them, this once (`LINEUP_BUILD=yes`: always). |

Everything else works as in [setup.md](setup.md): `cd /opt/lineup` and use `scripts/dc`,
`python3 scripts/setup.py`, the docs' commands.

**At boot**, `lineup.service` runs `lineup start --boot` once Docker runs: the containers
come back; a server not set up yet opens its page again, with a new code on its console.

**When it is stuck**, `sudo lineup diagnose` writes a diagnostic to send to whoever helps
you ([scripts/diagnose.py](../scripts/diagnose.py)); when the start fails during setup, the
setup page offers the same file to download. It says what runs (the machine, the
versions, the containers), every setting's name with a value only for the choices (the
provider, the model, on or off), the features (what the agent serves now, and for each
feature whether the app's switch in `features.json` or `.env` decides it), and the log
lines that say how it runs: errors, warnings, what is on and off, and Caddy's certificate
lines (what failed, for which issuer, when it tries again). No secret by construction: a
value of `.env` is never shown, the logs keep no line about what the assistant read or
was told, and what is left loses anything that looks like a key or token, e-mail, IP and
hardware (MAC) addresses, URL queries and anything in quotes (but in Caddy's certificate
errors, which hold no one's words); the times of the log lines stay. It is plain text:
read it before you send it.

**To remove it**: `sudo lineup stop`, `sudo systemctl disable lineup.service
lineup-apply.path lineup-update.path lineup-supervisor.service`, then delete `/opt/lineup`, `/etc/lineup`, `/var/lib/lineup`,
`/usr/local/bin/lineup`, `/etc/systemd/system/lineup*` and `/etc/update-motd.d/99-lineup`.
The data stays in Docker's volumes (`docker volume ls`) until you remove them.

**`intelligent-home-agent` in Docker's lists** (containers, volumes, the image): that is
the Compose project's name from before the project was called Lineup
([docker-compose.yml](../docker-compose.yml)). It stays, since renaming it would leave
every existing server's data behind in volumes under the old name.

## Adding a part from the app

Some features need more than settings: a container next to the agent or a part of the
agent's image. On a server installed by this script, their row in **Settings > Features**
has **Add to the server**: the app says what it adds, about how much it downloads, that the
server restarts, and waits for your yes; then it shows each step until the server answers
again ([hub.md](hub.md#adding-a-part-to-the-server-from-the-app)).

| What | For | Downloads, about |
|---|---|---|
| The knowledge base (`compose/kb.yml`) | your notes, searched and drawn as a map | 0.9 GB (its image and its model) |
| WhatsApp's gateway (`compose/waha.yml`) | talking to the assistant on WhatsApp; the row then shows the QR code that links your number | 1.1 GB |
| Speech recognition (the `voice` part) | voice messages understood on the server | 0.3 GB for the image with every part, then 0.5 GB of speech model |
| Video (`video`), iCloud (`icloud`), Trade Republic (`investments`) | the cameras, Apple Reminders, Notes and Find My, your portfolio | 0.3 GB for the image with every part, once |

The parts of the image come from the published image that has every optional part
(`AGENT_VARIANT=full`): adding one adds them all, and the next ones download nothing. A
server that builds its own images (`LINEUP_BUILD=yes`) builds the agent again with the part
instead. The sizes are estimates, never measured on a real download.

Not on the list, and still set up on the server: the coding agent (it needs a token from
your Claude or ChatGPT account and one for GitHub), the remote browser (its page needs a
door of its own on this path), the drives, Ollama, your own search engine.

### How it is done, and why it is safe

The agent installs nothing: it has no Docker socket and no access to the host, and a model
that read a hostile web page must never be able to start a container. Root's **supervisor**
does the work (`deploy/supervisor.py`, run by `lineup-supervisor.service`):

- **A unit of the host, not a container.** This server's root side already runs on the host
  (the `lineup` command, the setup's and the updates' units), and `docker compose` with the
  stack's own files is the one way to add a part that keeps the stack what `lineup start`
  would make. As a unit of root, no container gets the Docker socket at all; a container
  holding it would be root on the server too, and one more thing to reach.
- **Reached by the agent alone.** It answers on a Unix socket in
  `/var/lib/lineup/supervisor/agent/`, a folder of root and the agent's group (750), mounted
  read-only into the agent's container and no other (`compose/deploy.yml`); never on a
  network, never published.
- **Signed.** The install makes a key (`/etc/lineup/supervisor.key`, 64 hexadecimal
  characters, root's, mode 600); `lineup start` gives the agent a read-only copy next to the
  socket. Every request carries an HMAC-SHA256 of its method, path, time, a nonce and its
  body; the supervisor takes it within a minute of its time, each nonce once. A request
  without the key is refused before it is read.
- **A closed list.** A request names one of six parts and says on or off, nothing else; a
  name, a kind or a key it does not know refuses the whole request. It never takes an image
  name, a command, a mount, a path or a value: the Compose file, the image, the secrets
  (WhatsApp's key and dashboard password, made there with `secrets`) and every line it
  writes to `.env` are its own.
- **Only your confirmed tap.** The agent asks only from `POST /hub/v1/server/bricks`, which
  takes a paired Lineup app's token (never the agent's own token or an uploader's) and an
  explicit confirmation, three times in ten minutes per device. No tool of the assistant reaches the supervisor: its client is in
  `server_bricks.py`, which no tool imports, and a test keeps it so.
- **Few, one at a time, and never during an update.** Six jobs a day; one at a time; under
  the same lock as the updates (`/var/lib/lineup/stack.lock`), so an update waits for a part
  being added and a part is refused during an update.
- **Rolled back.** `.env` is kept as it was; the part's images are fetched (or built), the
  stack started, and the agent must answer, have the part (the part's library imports) and
  the part's containers run, within five minutes. Otherwise its containers go, `.env` comes
  back byte for byte, and the stack starts again as before: the app says "put back as it
  was" and why. A failed download changes nothing. If the stack does not come back either,
  the app says it needs a look on the server: `sudo lineup status`, `sudo lineup logs`.
- **WhatsApp's number.** Once you scanned the QR code, the supervisor asks the gateway, on
  its port on this machine only, which number it is linked to, and gives it to the agent as
  its chat (as the warden does at Hostinger); only a number is taken.

| Who is hostile | What it can do | What it cannot |
|---|---|---|
| A web page or a mail the assistant reads | Nothing here: no tool reaches the supervisor | Add or remove a part, read the key |
| A paired app, stolen | Ask for one of the six parts, on or off, six times a day | Name an image, a command, a mount or a value; skip the rollback |
| The agent, taken over | The same, with the key it holds | Anything outside the list; reach Docker or the host |
| Another container of the stack | Nothing: the socket is not mounted there, and it has no key | Reach the supervisor |
| A part, bad | Fail its check: it is rolled back | Stay unhealthy |

**Older servers**: a server installed before this gets the unit, its folders and its key at
its next `sudo lineup start` (an update does it). Until then, and on every other install,
the row keeps saying what to do on the server:

- **Installed by hand** ([setup.md](setup.md)): nothing on the host answers the agent. Add
  the file to `COMPOSE_FILE` (or the part to `EXTRAS`) in `.env` and start again, as the row
  says. You may run the supervisor yourself (`deploy/supervisor.py serve`, with the folder,
  the key and the mount of `compose/deploy.yml`), at your own risk.
- **The one-click Hostinger deploy**: WhatsApp and the remote browser have their switch
  there already, and the knowledge base is on; the parts of the image are not added from the
  app on that path (the updater, its one container with the Docker socket, takes releases
  only).
- **Not in Docker** (the agent run with `uvicorn` directly): the row says it is done by hand.

## Tested

**Adding a part from the app, 2026-12-09**: by the test suite only. The supervisor
(`tests/test_supervisor.py`) against a fake stack that answers as Compose would, and over a
real Unix socket with real signatures; the agent's routes (`tests/test_server_bricks.py`)
against that same supervisor; the web app's confirmation and progress (`ServerAdd.test.tsx`),
the Apple apps' in their UI test. Not run: a real server, a real download, a real rollback.

**On 2026-12-08**, in a fresh Ubuntu 24.04 (arm64) with systemd as its first process, a
privileged container on a Mac standing in for a new server:

- The install run as a cloud config runs it (no terminal), then `lineup setup --terminal`
  answered (a stub model server on the machine, no model provider called): the agent
  built, started, answering `/health` and one `/v1/ask`; after a restart it came back by
  itself.
- The install with `LINEUP_SETUP_HASH` and `ACME_CA` pointing to
  [Pebble](https://github.com/letsencrypt/pebble), Let's Encrypt's test CA, on the same
  network: Caddy got a six-day certificate for the server's bare IP address (the
  `shortlived` profile) and served the page with it. Chromium, through a proxy on that
  network, opened `/setup#<secret>` and went through every step; the agent was built and
  started by `lineup-apply.path`, the QR code showed a pairing link root minted, and
  **I'm done** removed the page. Then, as root on the server: `.env` mode 600 with root's
  own token, `status/` `root:10001` 750; a second `apply.env` dropped as the page's user
  was refused and logged, `.env` unchanged; the closing timer was set; a pairing code asked
  after the window was refused; `lineup setup-close` left no `drop/`; `/setup` answered
  404. Then a restart, and the agent answered again.
- The page's rules (the code, the tries, the hour, CSRF, one-time use, nothing left open,
  nothing typed in a log) by `tests/test_setup_web.py`, and its QR codes against the
  `qrcode` library.

**A server at home, on 2026-12-08**, in an Ubuntu 24.04 (arm64) virtual machine on a Mac,
its address `192.168.5.15` (a stub model server on the machine):

- Without a terminal, the install took Tailscale, started its container and showed the
  login link on the console. Not signed in to a tailnet: the `.ts.net` certificate and the
  page and app over it are not verified yet.
- In a terminal, it asked; a wrong answer and a "no" asked again, "2" and "yes" chose no
  HTTPS. Plain HTTP was refused without `LINEUP_ACCEPT_HTTP=yes`, for a public address and
  for a `100.x.x.x` one.
- Chrome, through the machine, opened `http://192.168.5.15/setup`: the warning above the
  code, every step, the agent built and started, the pairing QR code; Lineup on the web
  paired over HTTP and showed **Non chiffré**; **I'm done** closed `/setup` (404). Caddy
  listened on `192.168.5.15:80` only (nothing on `127.0.0.1:80` nor on 443), `.env` had
  `PUBLIC_URL=http://192.168.5.15`, mode 600, and the agent's pairing links carried
  `scheme=http`. The Lineup app over HTTP: by its tests and builds, not on a phone yet.

Not run: a provider's real cloud-init, Let's Encrypt itself (Pebble stands in; the trust
of Pebble's own HTTPS was the one line added to the Caddyfile for the test), Debian, a
machine under 3.5 GB, `lineup update`, a phone scanning the QR code into the Lineup app.
