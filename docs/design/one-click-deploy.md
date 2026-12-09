# Design: one-click deploy and a setup page in the browser

**Status: a proposal, nothing here is built.** Researched on 2026-12-08; prices and
programs change, so every claim below links its source, and what could not be confirmed
says so.

Today someone at ease with a terminal installs Lineup: `git clone`, `scripts/setup.py`,
`scripts/dc up` ([setup.md](../setup.md)). This page plans the way for everyone else: a
button that creates a server **in the user's own account** at a mainstream provider, then a
setup page in the browser instead of the terminal wizard, then one-click installs on home
servers.

## The promise, and what it rules out

> **We never hold your data.**

- The server is the user's: their account at the provider, their card, their region. The
  project never has a login to it, a copy of its disk or a key to its secrets.
- Mail, calendars and files stay where they are (Google, iCloud, Microsoft, a NAS...) and
  are read there, as today.
- The model provider the user picks sees their questions and what the agent reads to answer
  them. With a local model nothing goes out. The landing page says this in plain words.
- What the project runs today stays as small as it is: the site, which logs no hub, and the
  published app's push relay, which gets a device token and a generic text, never a title
  or a body ([faq.md](../faq.md#what-leaves-my-server)).

So: **no hosting by the project in the classic sense, ever.** If people ask for it, a later
option is *sealed* hosting (confidential VMs, keys only the user holds), studied then, not
here. Every step below must keep a deploy button from turning into a back door: no token of
the user's provider kept by the project, no setup secret passing through the project's
servers, no remote access added "for support".

## What exists today, and what is reused

| Piece | Where | Reused for |
|---|---|---|
| The terminal wizard | `scripts/setup.py`: `ask_identity`, `ask_model`, `ask_home`, `ask_access`, `ask_channels`, `ask_features`; `MODELS`, `ACCESS`, `COMPOSE_ORDER`, `GROUPS`, `SECRET_KEYS`; `render`, `merge_env`, `write_private` (mode 600 before the first byte) | The setup page asks the same questions with the same choices and writes the same `.env` through the same `render` and `write_private`. The questions move to data both front ends read (below). |
| Words for the user | `i18n.py`, English, French, Spanish and Chinese | The page's labels and help. |
| City lookup | `geocode()` (Open-Meteo) | The same, from the page. |
| Telegram chat id | `telegram_chat()` | The same: the page reads the id from the bot token. |
| One-time pages | The iCloud login page (`/v1/icloud/login`): valid ten minutes and once, loads nothing, posts only to itself, its state kept out of the access log ([apple.md](../apple.md#logging-in-again-from-the-chat)) | The setup page follows the same rules. |
| Pairing | `POST /hub/v1/pairing-codes`: a code valid ten minutes, once, and its `hub://pair` link ([hub.md](../hub.md#pairing-the-first-device)); the iPhone app's onboarding already scans a QR code (`apple/App/Shared/Features/Onboarding/QRScanner.swift`) | The page's last step shows that link as a QR code. |
| HTTPS | `compose/caddy.yml` (`AGENT_DOMAIN`), `compose/tailscale.yml` | Caddy in front from the first boot; Tailscale for those who want nothing public. |
| Prebuilt image | `ghcr.io/robinalexandre/lineup`, built per release ([setup.md](../setup.md#a-prebuilt-image)) | **A prerequisite**: a deploy can't build the image on a 2 GB server. No release exists yet. |
| Secrets manager | `scripts/dc` reads Doppler when there is no `.env` ([secrets.md](../secrets.md)) | Unchanged; an option for technical users after setup. |

## Where the server runs: what providers offer today

What a publisher can do at each provider for a deploy into the **user's** account, checked
2026-12-08. Lineup needs about 2 GB of memory for the agent and Caddy, 4 GB with the
optional containers (remote browser, knowledge base); ports 80 and 443 for HTTPS.

| Provider | One click for a third party | Effort for us | User pays (4 GB) | User-data / API | OAuth |
|---|---|---|---|---|---|
| **Hostinger** | "Deploy on Hostinger" link with a compose file | None: a link | $6.49/month on a 24-month promo, $11.99 at renewal (KVM 1) | Post-install script (48 KB); compose deploy by API (marked experimental) | No |
| **DigitalOcean** | Marketplace 1-Click (image pre-selected by a link); OAuth for a deploy page | Packer image and a review; or a deploy page | $24 (2 vCPU) | `user_data` on create | **Yes, PKCE** |
| **Hetzner Cloud** | None: Hetzner takes no third-party apps | Docs only | €16.99-19.99 (CPX22); the cheaper CX23/CAX11 shown "currently unavailable" | `user_data`, 32 KiB | No |
| **Akamai / Linode** | Public StackScripts; Marketplace closed to submissions | A StackScript | $24 | Metadata service | Yes |
| **Scaleway** | None found | Docs only | about €15-20 (not confirmed) | user-data (docs not reachable) | No |
| **OVHcloud** | None found | Docs only | VPS-1 from €3.81 excl. VAT | Public Cloud only, not the VPS | Its own delegation flow (not checked) |

### Hostinger

- **The "Deploy on Hostinger" button** is a link,
  `https://www.hostinger.com/docker-hosting?compose_url=<raw compose file URL>`, that "can be
  placed on any website or documentation"; after checkout "the VPS automatically prepares the
  Docker environment, and the Docker Manager opens with the Compose file, which is ready to
  deploy". An optional `&REFERRALCODE=` gives the user a discount and the publisher cashback.
  No approval is mentioned. No way to pass environment variables is mentioned, so the compose
  file must make its own secrets
  ([Hostinger support, published 2025-09-08, updated 2026-10-29](https://www.hostinger.com/support/deploy-on-hostinger-button/)).
- **Templates**: some 22 ready-made OS and app templates (Docker with Traefik, Coolify,
  n8n...); no program for a third party to add one was found
  ([VPS plans](https://www.hostinger.com/vps-hosting)).
- **API** (a bearer token made in hPanel, no OAuth): buying a VPS charges the default
  payment method; setup takes a template, a data centre, a post-install script (kept at
  `/post_install`, logged to `/post_install.log`, 48 KB at most) and SSH keys; a compose
  project can be deployed from content, a URL or a GitHub repository, marked experimental
  ([API overview](https://docs.hostinger.com/api-reference/overview),
  [OpenAPI](https://developers.hostinger.com/openapi/openapi.json)).
- **Price**: KVM 1 (1 vCPU, 4 GB, 50 GB) $6.49/month when 24 months are paid upfront,
  $11.99 at renewal; KVM 2 (2 vCPU, 8 GB) $8.79, then $14.99; about ten data centres.
- **Not confirmed**: how the panel's browser terminal behaves. Docker Manager shows a
  project's logs ("monitor status, view logs, or update the configuration", the same page);
  the setup code is read there ([A Compose-only deploy](#a-compose-only-deploy-hostinger)).

### DigitalOcean

- **Marketplace 1-Click Apps** are snapshot images. A listing's deploy link opens Droplet
  creation with the image picked
  ([vendor guide](https://marketplace.digitalocean.com/vendors/getting-started-as-a-digitalocean-marketplace-vendor),
  [an example listing](https://docs.digitalocean.com/products/marketplace/catalog/coolify/)).
  To be listed: apply in the Vendor Portal, build the image with Packer, pass the
  `cleanup.sh` and `img_check.sh` checks (firewall on, no SSH keys left), put first-boot
  scripts in `/var/lib/cloud/scripts/per-instance` and a `99-` MOTD, then DigitalOcean
  reviews it ([marketplace-partners](https://github.com/digitalocean/marketplace-partners)).
  No fee or review time is published; tax forms are asked of vendors.
- **The "Deploy to DigitalOcean" button** is for App Platform only, not Droplets
  ([doc](https://docs.digitalocean.com/products/app-platform/how-to/add-deploy-do-button/)).
  App Platform runs containers without a disk of their own we control: not a fit.
- **User-data** is set at creation, in the panel or the API, and can't be changed after
  ([doc](https://docs.digitalocean.com/products/droplets/how-to/provide-user-data/)). No
  link that pre-fills it was found.
- **OAuth**: public clients use the authorization code flow with PKCE (`S256`), no client
  secret, registered through dynamic client registration; their access tokens last one hour
  ([OAuth doc](https://docs.digitalocean.com/reference/api/oauth/)). A page in the user's
  browser can therefore create the Droplet in the user's account with a token that never
  reaches the project. **Not confirmed**: that the API answers a browser's cross-origin
  requests (CORS), and the narrowest scope that creates a Droplet
  ([scopes](https://docs.digitalocean.com/reference/api/scopes/)).
- **Price**: Basic Droplets $12 (2 GB, 1 vCPU), $18 (2 GB, 2 vCPU), $24 (4 GB, 2 vCPU)
  ([pricing](https://www.digitalocean.com/pricing/droplets)).

### Hetzner Cloud

- **Apps** are Hetzner's own images; the repository says they "cannot accept ...
  suggestions for new apps as of now"
  ([hetznercloud/apps](https://github.com/hetznercloud/apps),
  [docs](https://docs.hetzner.com/cloud/apps/overview/)).
- **Cloud config** is a field of the console, 32 KiB at most
  ([creating a server](https://docs.hetzner.com/cloud/servers/getting-started/creating-a-server/)).
  The API takes `user_data` and `ssh_keys`; a project token, no OAuth
  ([API spec](https://docs.hetzner.cloud/cloud.spec.json)). No link that picks an image or
  fills the cloud config was found.
- **Price**: the cost-optimized plans (CX23, 2 vCPU and 4 GB, €5.99; CAX11 €6.49) all show
  "currently unavailable" ([page](https://www.hetzner.com/cloud/cost-optimized/)); orderable
  today: CPX12 (2 GB) €9.99-11.99, CPX22 (4 GB) €16.99-19.99 depending on the location
  ([page](https://www.hetzner.com/cloud/regular-performance/)). Prices rose during 2026
  (dates from secondary sources only).

### Akamai / Linode, Scaleway, OVHcloud

- **Linode**: the Marketplace "is not receiving app submissions at this time"
  ([CONTRIBUTING](https://github.com/akamai-compute-marketplace/marketplace-apps/blob/main/docs/CONTRIBUTING.md));
  anyone can publish a Community StackScript, whose fields the user fills in at creation
  ([StackScripts](https://techdocs.akamai.com/cloud-computing/docs/stackscripts)); user-data
  through the Metadata service
  ([doc](https://techdocs.akamai.com/cloud-computing/docs/overview-of-the-metadata-service));
  OAuth clients exist ([API](https://techdocs.akamai.com/linode-api/reference/post-client));
  $12 for 2 GB, $24 for 4 GB ([pricing](https://www.akamai.com/cloud/pricing/cpu)).
  No link to one StackScript was confirmed.
- **Scaleway**: InstantApps are five official images
  ([Marketplace API](https://api.scaleway.com/marketplace/v2/images?page_size=100)); no
  third-party program found; cloud-init and prices could not be read from its site (it
  refused the fetch), so they are not confirmed.
- **OVHcloud**: the VPS 2027 range starts at €3.81/month excl. VAT for 2 vCores and 4 GB
  ([announcement](https://blog.ovhcloud.com/vps-2027/),
  [VPS](https://www.ovhcloud.com/en-ie/vps/)); its app VPS offers are its own; no user-data
  on the VPS was found (Public Cloud instances take it, as OpenStack does).

### The generic path: one cloud config

One `#cloud-config` installs Docker, writes the deploy compose file, and starts it. It works
wherever user-data is a field of the create form (DigitalOcean, Hetzner, Linode, Scaleway,
OVH Public Cloud); on Hostinger the same steps go in a post-install script. It stays under
Hetzner's 32 KiB. It carries **no secret**: on most clouds any process on the machine can
read user-data back from the metadata service, and the provider keeps it. What it may carry
is the *hash* of a setup secret (below), which is useless to whoever reads it.

## Recommendation for phase 1

1. **The generic cloud config, with a page on the site that writes it.** It works at
   Hetzner, DigitalOcean, Linode and Scaleway today, needs no one's approval, and lets the
   setup secret be made in the user's browser (below). The user copies one block into the
   provider's form; the page says where, per provider, with screenshots.
2. **Hostinger's "Deploy on Hostinger" link**, right after: the only true one-click path for
   a non-technical person today, the cheapest 4 GB, no approval. Its limit is that the
   compose file is the same for everyone, so the setup code must be made on the server and
   read in Docker Manager (to be checked). The 24-month upfront promo must be said plainly.
3. **DigitalOcean next**: a deploy page that signs in with DigitalOcean (OAuth, PKCE, in the
   browser) and creates the Droplet with the cloud config, if the API accepts a browser's
   requests; and, in parallel, a Marketplace listing, whose review time is unknown. It is the
   cleanest "the user owns everything" path, at a higher price ($24).

Hetzner, often the cheapest, can't be one click (no third-party apps, no OAuth) and its
cheap plans can't be ordered at the moment: it gets the generic path and its own short guide.

## The setup page

### The threat

A new server gets a public address that scanners reach within minutes, and the certificate
transparency logs publish any name it gets a certificate for. A setup page that trusts
whoever comes first is taken by whoever comes first: in 2017 bots finished fresh WordPress
installs with their own database and took the hosting account
([Wordfence](https://www.wordfence.com/blog/2017/07/wpsetup-attack/)); Coolify's docs warn
that "anyone who reaches the registration page first can become the instance admin"
([Coolify](https://coolify.io/docs/knowledge-base/create-root-user-with-env)); Portainer stops
itself after five minutes without an admin "to prevent a malicious user taking over a fresh
install" ([Portainer](https://docs.portainer.io/faqs/installing/your-portainer-instance-has-timed-out-for-security-purposes-error-fix)).
For Lineup the stake is worse than a defaced site: the attacker would pair their own phone,
set their own model key and wait for the user to type a mailbox password.

### The approach

1. **Locked by a setup secret.** The page does nothing until it gets the secret, compared in
   constant time with a hash kept in the data volume. Wrong tries slow an address down:
   five a minute, then a wait that doubles up to two minutes, twenty in all for that
   address (an IPv6 address counts by its /64) in that opening. A hundred wrong tries from
   everywhere in ten minutes make wrong tries wait ten minutes; the right secret is checked
   first and always gets in. None of it deletes the secret or locks the owner out:
   otherwise anyone on the internet could kill a user's setup by guessing badly. The secret is spent the moment setup
   succeeds.
2. **Where the secret comes from, by path** (never shown on the page itself):
   - *Deploy page or OAuth (generic, DigitalOcean)*: the site's page makes a secret of 128
     random bits **in the user's browser** (Web Crypto), puts only its SHA-256 in the cloud
     config, and keeps
     the secret in the address it opens next, after `#`
     (`https://<server>/setup#<secret>`), which browsers never send to a server. The user
     never sees a code; the project never sees the secret; the provider sees a hash.
   - *Hostinger's link, the app stores, a hand install*: the server makes the secret on its
     first start, as Jenkins and GitLab do
     ([Jenkins](https://www.jenkins.io/doc/book/installing/linux/#unlocking-jenkins),
     [GitLab](https://docs.gitlab.com/install/next_steps/)), and shows it only to whoever
     already controls the machine: the container's log (Docker Manager), a file readable by
     root only, the console and a `99-` MOTD on a VPS, as DigitalOcean's first-boot
     guidance has it ([marketplace-partners](https://github.com/digitalocean/marketplace-partners)).
     Typed by hand, it is five words from a list of 7,776 (about 64 bits): easier to copy
     from a log than hex, and far beyond reach at a few hundred tries an hour.
3. **HTTPS from the first boot.** Let's Encrypt issues certificates for an IP address since
   2026-01-15, with the six-day "shortlived" profile they require, by the http-01 or
   tls-alpn-01 challenge ([Let's Encrypt](https://letsencrypt.org/2026/01/15/6day-and-ip-general-availability));
   Caddy, already in `compose/caddy.yml`, gets one before the page answers and renews it.
   Not `sslip.io` or `nip.io`: they are not on the Public Suffix List, so every user would
   share one limit of 50 certificates a week
   ([rate limits](https://letsencrypt.org/docs/rate-limits/)). Over plain HTTP the page
   only redirects. Until the certificate exists it says "starting, one minute". Whether
   Caddy's ACME client asks for IP certificates with that profile is **to check**; certbot
   does (`--ip-address --preferred-profile shortlived`,
   [Let's Encrypt](https://letsencrypt.org/2026/03/11/shorter-certs-certbot)).
4. **A short window.** Without the secret given within an hour of the first start, the
   setup page closes. Restarting the setup container opens it again with a new secret.
   Once setup is done, the page and its routes are gone for good: the setup container
   exits and the agent takes its place behind Caddy.
5. **Nothing public at all, for those who want it.** A Tailscale auth key pasted into the
   cloud config (an ephemeral, single-use key: it is visible in user-data) puts the server
   on the user's tailnet, and the page is served only there, with a `ts.net` certificate
   ([cloud-init](https://tailscale.com/kb/1293/cloud-init),
   [Serve](https://tailscale.com/kb/1312/serve)). Or bind it to `127.0.0.1` and open it
   through `ssh -L 8000:localhost:8000`.
6. **The page itself** follows the iCloud login page's rules: loads nothing from elsewhere,
   no inline script, can't be framed, posts only to itself, secrets typed into password
   fields and never echoed back, the secret and every field kept out of the access log.

### Root does not trust the page

As built (deploy/, scripts/setup_web.py): the page runs as uid 10001 in a container with
no capability, a read-only file system and the code mounted read-only. It is the part
facing the internet, so the host's root, which applies its answers, treats it as
compromised:

- **One folder it writes.** `/var/lib/lineup/setup` is root's; the page writes only in
  `drop/` (its own uid) and reads root's `status/` (how the build goes, the hash given by
  the cloud config) read-only. Root writes its status and log only in `status/`, so a link
  left in `drop/` can't make root overwrite a file.
- **Nothing copied, everything checked.** `deploy/setup_drop.py` reads `drop/apply.env`
  only as a regular file, not a link (`O_NOFOLLOW`), one name, owned by uid 10001, under
  64 KB. Each key must be one the page writes, each value in its form (an enum, a token
  shape, plain text without `$`, quotes, backticks, backslashes or `#`); one out of place
  refuses the file. The Compose files, the image's parts, the address and the public URL
  are root's own: a key that could change what Docker runs (`COMPOSE_*`, `DOCKER_*`,
  `AGENT_IMAGE`, `SYSTEM_PACKAGES`, a path, a port) is refused. Root then writes `.env`
  itself, through a new file renamed into place.
- **Taken once.** After the first answers, a mark in root's `status/` refuses any later
  `apply.env` (logged, the file removed unread), as does a `.env` that holds a token; only
  `lineup setup --reopen`, typed on the server, takes answers again.
- **Root's secrets stay root's.** The agent's API token is made by root, never taken from
  the page; root mints the app's pairing code with it and leaves only the code's link in
  `status/pair.json` for the page to show. `status/` is `root:10001`, mode 750, and the
  file 640: nobody else on the host reads it, and root deletes it once the page showed
  it. A new code is asked for by a file in `drop/`, which root answers by minting one,
  only within 30 minutes of the answers being taken (its marker's time) and ten times at
  most. At the end of those 30 minutes a timer root set (`systemd-run`) runs
  `lineup setup-close`: the page's container stops and `drop/` goes, whatever the page did;
  a boot after that time does the same.
- **The caller's own address.** The limits count tries per caller, so the address must
  be the caller's: Caddy has a fixed address on a fixed subnet (`compose/deploy.yml`) and
  sets `X-Forwarded-For` to the address it was reached from, overwriting what the caller
  sent; the page (`--trust-proxy`) and the agent (`FORWARDED_ALLOW_IPS`) take that header
  from Caddy's address only. Two callers get two budgets; a forged header changes
  nothing. The agent's own port is published on `127.0.0.1` only (root mints pairing codes
  through it), where a caller comes from Docker's gateway, never trusted.
- **One reading of a line.** `.env` is split on `\n` only, everywhere (the page, root, the
  wizard): `str.splitlines()` also breaks on `\x0b`, `\x0c`, `\x1c`-`\x1e`, `\x85`,
  ` ` and ` `, so a value holding one could read as a second `KEY=` line to one
  parser and not to another. Values must be printable, and root refuses a file on which
  the two ways of splitting disagree.
- **The secret opens one session, once.** The first right secret is deleted as it opens
  a session, whose cookie (`__Host-`, `HttpOnly`, `Secure`, `SameSite=Strict`) lasts an
  hour; once the answers are applied, 30 minutes to pair, then the page closes for good.
  A page restarted after its secret was used, spent or out of time serves nothing: only
  the owner opens it again, from the server (`sudo lineup setup --new-code`, or a
  restart).

What a compromised page can still do: write wrong answers within those forms (a wrong
model key, a wrong town), which the owner sees and fixes; read the answers typed into it.

### A Compose-only deploy (Hostinger)

Hostinger's button runs one Compose file in Docker Manager: no install script, no systemd,
no root on the host of ours. [deploy/hostinger.yml](../../deploy/hostinger.yml) keeps the
rules above with containers alone, all from the published image (pinned to its major
version, `:1`) plus Caddy and Alpine:

| The server path | The Compose-only path |
|---|---|
| `install.sh` finds the address | `address`: one run with the host's network, writes it to a volume |
| Caddy with an IP certificate | the same Caddy rules, inline (a test keeps them equal to `deploy/Caddyfile`) |
| Caddy's fixed address, the only one whose `X-Forwarded-For` is taken | the same subnet, address and pool; the agent has no port on the host at all |
| The page as uid 10001, writing `drop/` only | the page as uid 10003, writing its own volume only; the agent's settings volume is not mounted in it |
| Root (`deploy/lineup`, `setup_drop.py`) reads `drop/` as hostile | `warden` (`setup_drop.py warden`): root in its container with only `CHOWN`, `DAC_OVERRIDE` and `FOWNER`, read-only, no host path, no Docker socket; the same checks, the same code |
| Answers taken once, `.env` written by root with its own token | the same; the agent's settings in their own volume, `root:10001` 640, mounted read-only in the agent |
| Pairing codes by root, 30 minutes, ten at most | the same |
| The code on the console, `sudo lineup setup-code` | in the `setup` container's log, which only the Hostinger account sees (Docker Manager) |
| `sudo lineup setup --new-code` | restarting the `setup` container after an unused hour; never once answers are in |
| A timer stops the page's container at the window's end | the warden empties the page's volume and stops reading it; it cannot stop the container |
| Optional containers started by root with their Compose files | declared in the file, each at a gate the warden opens ([Optional services](#optional-services-without-the-docker-socket)) |

What it cannot keep, said rather than weakened:

- **The page's container is not removed by root.** That takes the Docker socket, and
  handing it to any container would give that container the host. The page exits by
  itself when setup ends; one taken over could keep serving `/setup`, with no secret left
  in it and nothing reading what it writes. The docs tell the owner to stop it.
- **No secret made in the browser.** The link carries only the Compose file's address,
  with no way to pass a value, so the code is made on the server and read from its log.
- **Only what the published image runs by itself**: models with an API key or an
  OpenAI-compatible server. The page does not offer the Claude subscription (no Claude
  Code in the image) nor Ollama (no container next to it), and the warden refuses them.

### What it asks

The essentials first, as the terminal wizard does; the rest is "later, from the app".

| Step | What | How | In `scripts/setup.py` today |
|---|---|---|---|
| 1 | Language, time zone | From the browser, confirmed | `LANGUAGE`, `TIMEZONE` (`detect_timezone`) |
| 2 | The assistant's name, the user's first name | Two fields | `ask_identity` |
| 3 | The model | An API key (Anthropic, OpenAI, Mistral, Gemini, OpenRouter...), with a link to where it is made; or a Claude subscription; or a local model | `ask_model`, `MODELS`, `ask_subscription` |
| 4 | Where they live | A town, looked up | `ask_home`, `geocode` |
| 5 | Mail and calendar | Per account: the provider picked from a list, an app password with the provider's own page linked (Gmail, iCloud, Fastmail...); Microsoft 365 and Google Calendar still need OAuth, which Lineup doesn't do yet | `ask_mail`, `ask_calendar`, `MAIL_HOSTS`, `DAV_URLS` |
| 6 | A chat, optional | Telegram: a bot token, the chat id read for the user. WhatsApp: the gateway's QR code shown on the page, scanned with the phone | `ask_telegram`, `telegram_chat`, `ask_whatsapp` |
| 7 | The Lineup app | A QR code of a fresh `hub://pair` link (ten minutes, once), and the same as a link for the web app | `ask_hub` |
| later | File drives, home devices, Home Assistant, the remote browser | From the app or a second visit of the page, one at a time | `ask_drives`, `ask_devices`, `ask_home_assistant`... |

A Claude subscription is signed in with `claude setup-token`, which today needs a computer
with a browser. Whether the page can run it in the container, show its sign-in link and take
the code back is **to check**; until then the page offers an API key or a local model.

### Where the secrets go

- In the same `.env`, written by the same `render` and `write_private` (mode 600, never a
  symbolic link), inside the data volume, never in the image or the cloud config. The agent
  reads it from there (a setting for the file's path, where today it is `.env` in the
  working directory).
- The setup secret's hash is deleted with the page; the agent's API token is made on the
  server and never shown: the app gets its own device token by pairing.
- The provider's disk is not encrypted with a key only the user holds: the provider could
  read it, as it could any server's. That is the limit of "your server" and the reason for
  the sealed option later.

### Which containers run

The terminal wizard picks Compose files (`COMPOSE_FILE`). A container can't start its
siblings without the Docker socket, which the setup page must never have. So:

- **On a server installed by `install.sh`**, root's helper (`deploy/lineup`) runs
  `docker compose up` with the files the answers pick.
- **On Hostinger's link** there is no root of ours on the host: the optional services
  are in the Compose file from the start, each waiting at a gate the warden opens
  (below). The app stores would take the same file.

### Optional services without the Docker socket

As built for Hostinger (deploy/hostinger.yml, `Gates` in deploy/setup_drop.py,
service_switches.py, compose/browser/gate-door.Caddyfile). The owner asked for WhatsApp,
the remote browser and the rest to be turned on and off in one click, from the setup page
and later from the app, with no terminal; Docker Manager runs one Compose file and
nothing else.

**The choice.** Two designs were weighed, in this order:

1. *No socket at all*: every optional service declared in the Compose file, so Docker
   Manager creates it with the rest, its entrypoint replaced by a gate. The gate is a
   shell loop that idles until the file `on` exists in the service's own gate volume
   (mounted read-only), then `exec`s the image's own entrypoint and command, whole; a
   watcher it leaves behind sends `TERM` (then `KILL` 30 s later) to that process once
   `on` is gone, the container exits, and `restart: unless-stopped` brings it back to
   the idle gate. Only the warden writes the gates.
2. *A Docker API proxy of our own*, reachable by the warden only, allowing start, stop,
   restart and inspect of a fixed list of containers and nothing else.

The first works for every service shipped here, so the second was not built: no
component has any way to the Docker API. What made the first possible:

- Every image has `/bin/sh` and `sleep` (checked: WAHA, linuxserver Chrome and Chromium,
  Ubuntu's Squid, alpine/socat, Caddy).
- Its entrypoint and command are written out as `command`, as `docker image inspect`
  gives them (`/usr/bin/tini -- /entrypoint.sh` for WAHA, `/init` for linuxserver's
  s6, Squid's `entrypoint.sh -f … -NYC`); `tests/test_hostinger.py` freezes them.
- The program stopped by the gate must leave on `TERM`. s6 and tini, PID 1 in their
  images, do; Squid and Caddy get Compose's `init: true` so that they are not PID 1
  (which ignores a signal it has no handler for).
- What the services read from the repository (Squid's rules, Chrome's start scripts and
  policies, the browser page's door) is copied from the agent's image into a volume by a
  one-shot `files` container: Docker Manager has no checkout to bind-mount.
- A one-shot service other services wait for (`browser-proxy-sites`) cannot be gated:
  `compose up` would wait forever. Squid's gated command writes its empty lists itself.
- Secrets the services need (WAHA's API key and dashboard password) are made by the
  warden and kept in the service's own gate volume, mode 600, as `KEY=value` lines the
  gate exports before `exec`; the agent gets the same key in its settings.

**The path of a switch.**

```
setup page ──WANTED_FEATURES (allowlist, once)──▶ warden ──"on" + env──▶ gate_<service> (ro in it)
app ──PUT /features/whatsapp──▶ agent ──/switches/whatsapp "on"──▶ warden ──.env block──▶ agent restarts itself
```

- At setup, the items the page sends (`WANTED_FEATURES`, checked like every other key)
  that need a service turn its gate on before the agent first starts.
- Later, the agent writes one file per service, `on` or `off`, in a volume only it and
  the warden mount. The warden takes it as it takes the page's drop: a plain file of
  the agent's uid, not a link, a few bytes, a name in its fixed list (`whatsapp`,
  `browser`), the content exactly `on` or `off`; anything else is removed unread and
  logged.
- The warden writes the agent's settings for what is on under a marked block at the end
  of `.env` (only when they change) and `services.json` next to it. The agent watches
  `.env` and, once it changed, stops itself gracefully; Docker starts it again with the
  new settings. The app shows `restart_needed` meanwhile.
- WhatsApp is linked from the app: the agent asks WAHA for its QR code
  (`GET /hub/v1/whatsapp/link`, WAHA's own port is published nowhere). Once linked,
  the warden asks WAHA who the account is, keeps the id only if it is digits and
  `@c.us`, and writes `WHATSAPP_CHAT_ID`, unless the page gave one.
- The remote browser's page has no login of its own on this path (Authelia needs two DNS
  names under one domain; the server has an IP address). Caddy serves it on the same
  address, port 8443, through `browser-gate`, which asks the agent about every request
  (`forward_auth`); the agent lets through a browser holding a session cookie it set when
  that browser opened a one-time link it gave (`browser_door.py`: ten minutes, once,
  twelve hours, hashes in memory). Links are minted only for a paired app
  (`POST /hub/v1/browser/door`); the model never mints nor sees one: when a site needs a
  login, its tool says where in the app the user opens the browser, so a prompt injected
  by a page or a mail cannot make it leak a link.

**Threat model.**

| Who is hostile | What it can do | What it cannot |
|---|---|---|
| The internet | Reach Caddy (80, 443, 8443): the agent's API (bearer tokens), the page while setup is open, the door (`/browser-door/open`, `/check`) | Reach any optional service directly: no port of theirs is published; open Chrome's page without a live link from the agent; guess a code (192 random bits) |
| The setup page, taken over | Choose WhatsApp or the browser, as the user could | Name another service, pass a value to one, write the agent's settings beyond the allowlist |
| The agent, taken over (it holds every secret already) | Turn WhatsApp and the browser on or off; read their keys | Ask for any other container, run a command, give a service a setting, start a container with other options: the warden takes two names and two words |
| WAHA or Chrome, taken over | What they could anyway (the WhatsApp session, the browser's profile); read their own gate (their own key) | Turn themselves or another service on (gates are read-only in them, each service sees its own); reach the warden, which listens on nothing |
| The warden, taken over (root in its container) | Edit the agent's settings, turn the two services on or off, read the gates | Touch the host or Docker: no socket, no host path, read-only root, `CapEff` limited to `CHOWN`, `DAC_OVERRIDE`, `FOWNER`, `no-new-privileges` |

**Updates, the one exception.** Installing a release must pull an image and recreate
containers, which only Docker does. So since 1.4 one container, `updater`, holds the
socket: no network, its only input a version the warden checked against the project's
releases, and every Docker call checked against a short list (`deploy/updater.py`). Why
not Hostinger's own API instead (its tokens carry the whole account's rights), and its
threat model: [updates.md](../updates.md#the-hostinger-path-why-the-updater-has-the-docker-socket).
The switches above still never reach it.

What a gate cannot do: anything the Compose file does not declare. A switch never
creates a container, pulls an image, adds a mount, a port or a capability, or changes a
command; the worst a switch can do is run, as declared, a service the user could have
turned on, or stop one.

**What it costs**, measured on 2026-12-08: the optional images are downloaded and
created at the first deploy whether used or not, about 2.3 GB to download for amd64
(WAHA 1.07 GB, Chrome 1.13 GB, Squid 0.08 GB, socat 0.004 GB; the whole stack about 2.7
GB) and about 5 GB on disk once unpacked (WAHA 2.9 GB and Chromium 2.0 GB measured on
arm64). Idle at its gate, each takes 0.6 to 2.6 MB of memory; on, WAHA 0.4 to 0.6 GB,
Chromium about 0.7 GB. Pulling lazily would need something that can pull, which is the
socket; neither design avoids the download, the proxy one included (it may not create).

**Not on this path yet.** The knowledge base and the coding agent have no published
image (they are built from source); once `images.yml` publishes them, each is a gate
and an entry in `OPTIONAL`. Tailscale needs a key the user types, the drives a login made
in a terminal, SearXNG an item in the setup's groups: the same mechanism takes each when
its way in exists.

### Pairing at the end

The last step mints a pairing code (`POST /hub/v1/pairing-codes`, valid ten minutes, once)
and shows its `hub://pair?host=...&code=...` link as a QR code drawn on the server, as an
SVG of the same origin (the page loads nothing from elsewhere). The iPhone app's onboarding
already scans it; the web app opens the same link. The page then says "done", closes, and
the setup secret is spent.

## C: the app stores, on the same page

The stores run a compose stack and give it a web address; each brings its own login, so the
setup secret comes from them or from the container's log:

| Store | Package | Getting in | Config form | The setup secret |
|---|---|---|---|---|
| Home Assistant apps (named add-ons until 2026.2) | `config.yaml`, multi-arch image, `/data` | A repository of ours that anyone adds by URL, no review ([guide](https://contributors.home-assistant.io/apps/guides/repository/)) | Yes: `options` and `schema` ([reference](https://contributors.home-assistant.io/apps/reference/configuration/)) | Not needed behind ingress (Home Assistant's own login); the form can take the model key |
| Umbrel | `umbrel-app.yml`, compose, prebuilt amd64 and arm64 images pinned by digest, no Docker socket | A community app store first: the official one only takes established apps ([umbrel-apps](https://github.com/getumbrel/umbrel-apps), [community store](https://github.com/getumbrel/umbrel-community-app-store)) | No: setup must be a page in the browser, no terminal | Umbrel's login protects the app; the secret can come from `APP_PASSWORD` |
| CasaOS / ZimaOS | compose with an `x-casaos` block ([spec](https://github.com/IceWhaleTech/CasaOS-AppStore/blob/main/docs/specs/compose-and-x-casaos.md)) | A pull request to the store, or a third-party store users add by URL ([guide](https://github.com/IceWhaleTech/CasaOS-AppStore/blob/main/docs/guides/third-party-store-guide.md)) | Ports, folders and variables editable at install (community sources) | From the container's log |
| Synology | An SPK whose `docker-project` worker runs a compose project ([docs](https://help.synology.com/developer-guide/resource_acquisition/docker-project.html)); Package Center review ([checklist](https://help.synology.com/developer-guide/appendix/publication_review.html)) | Synology's review, no published delay | An install wizard (its doc page could not be read) | From the wizard or the log |

TrueNAS (a `questions.yaml` form, [truenas/apps](https://github.com/truenas/apps)), Unraid
Community Apps and Cloudron's community apps work the same way, later.

All of them reuse the setup page unchanged; only where the secret comes from differs, and
the stores with a login of their own let the page skip it. Their common prerequisite is the
same as the VPS path: the prebuilt multi-arch image.

## Phased plan

Smallest shippable first; each phase is usable alone. Efforts are for one person who knows
the code.

| Phase | Ships | Effort |
|---|---|---|
| 0 | The first release: the prebuilt image for amd64 and arm64, and a deploy compose file with no `build:` | 1-2 days |
| 1 | The setup page (its own small container in the same image), the essentials 1 to 4 and 7, Caddy with an IP certificate, the secret from the log or from the `#`; the generic cloud config and a page on the site that writes it, with guides for Hetzner and DigitalOcean | 1.5-2 weeks |
| 2 | The "Deploy on Hostinger" link, after checking the log in Docker Manager on a real order | 2-3 days |
| 3 | Mail, calendar, Telegram and WhatsApp in the page (steps 5 and 6), and the host helper for optional containers | 1-2 weeks |
| 4 | The DigitalOcean deploy page with OAuth (if the API accepts the browser's calls); the Marketplace application, whose review runs alongside | 1 week, plus the review |
| 5 | The Home Assistant app repository and an Umbrel community store | 2-3 days each |
| 6 | CasaOS, then a Synology package | 2 days; about a week plus the review |

The site keeps its own rule while this ships: the landing page and README say what exists,
and "coming next" for the rest, never that a button works before it does.

## Open questions for the owner

1. **The referral code.** Hostinger's link can carry one that pays the project and gives the
   user a discount. Take it, say it openly, or leave it out so no provider is favoured?
2. **Which provider leads**: Hostinger (one click, cheapest, 24 months upfront for the low
   price) or DigitalOcean (OAuth, monthly billing, twice the price)? The plan above does
   the generic path first so the answer can wait for phase 2.
3. **The site's rule of loading nothing from elsewhere.** A deploy page that talks to
   DigitalOcean's API from the browser needs `connect-src` for that API in the site's
   Content-Security-Policy. Allow it on that one page, or host the deploy page apart?
4. **A Claude subscription in the page**: worth the work (running `claude setup-token` in
   the container), or API keys and local models only at first?
5. **Is one hour the right window** for the setup page, and are twenty wrong tries per
   address and a ten-minute pause after a hundred from everywhere the right limits?
6. **Support**: when a non-technical user is stuck on their own server, what does the
   project offer, given that it has no access by design? A diagnostic the user copies from
   the page (with secrets removed)?
7. **Sealed hosting later**: what demand would make it worth studying (a number of
   requests, a waiting list)?
