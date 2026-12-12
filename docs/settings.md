# Settings

Every setting, in the order of [setup.md](setup.md) and [.env.example](../.env.example).
They are environment variables, usually written in `.env`; an empty value means "not set".
`python3 scripts/setup.py` writes the common ones. Only two are required:
`AGENT_API_TOKEN`, and `LLM_API_KEY` (unless the model is local or answers on a Claude
subscription). A feature is off until its settings are filled in, and the startup log
(`scripts/dc logs agent`) lists the tools that are on and says why a feature is off.

Two kinds of settings share `.env`:

- those the **agent** reads (`config.py`): most of this page;
- those **Docker Compose** reads to build and wire the containers, marked *(Compose)*:
  the agent never sees them, and they do nothing without Docker.

- [The essentials](#the-essentials): [API](#api), [Docker Compose](#docker-compose),
  [model](#the-model), [assistant](#the-assistant), [home](#the-home),
  [reaching the agent](#reaching-the-agent), [talking to it](#talking-to-it)
- Features: [home devices](#home-devices), [mail and calendar](#mail-and-calendar),
  [files and documents](#files-and-documents), [the web](#the-web),
  [memory and knowledge](#memory-and-knowledge), [tasks and alerts](#tasks-and-alerts),
  [connectors and hosting](#connectors-and-hosting), [Apple apps](#apple-apps),
  [remote browser](#remote-browser), [coding jobs and nightly review](#coding-jobs-and-nightly-review),
  [outdoor](#outdoor)

## The essentials

### API

| Setting | Default | What it does |
|---|---|---|
| `AGENT_API_TOKEN` | required | Bearer token every client sends. `python3 -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `API_DOCS` | `false` | `true` serves the API's description at `/docs`, `/redoc` and `/openapi.json`. Those pages take no token: anyone who reaches the agent can read them. |

### Docker Compose

| Setting | Default | What it does |
|---|---|---|
| `COMPOSE_FILE`, `COMPOSE_PATH_SEPARATOR` *(Compose)* | `docker-compose.yml` | The files of `compose/` in use, joined with `:` ([setup.md](setup.md#4-reaching-the-agent)). |
| `EXTRAS` *(Compose)* | `documents` | Optional parts built into the image, comma-separated: `documents`, `video`, `subscription`, `voice`, `icloud`, `browser`, `devices` (or `petkit`, `android-tv`, `apple`), `curation`, `investments`. Rebuild after changing it. |
| `SYSTEM_PACKAGES` *(Compose)* | empty | Debian packages added to the image, e.g. `adb` for the TV navigator. |
| `LINEUP_IMAGE_TAG` *(Compose)* | `latest` | The release of the images Lineup publishes and Compose pulls instead of building them (the agent with `compose/prebuilt.yml`, the coder, the home proxy), best the one checked out (`1.2.3`); `lineup` sets it on a release's tag ([deployment.md](deployment.md#the-images)). |
| `AGENT_VARIANT` *(Compose)* | empty | With `compose/prebuilt.yml`: empty for the default published agent (`documents`, `subscription`), `full` for the one with every part of `EXTRAS` and `adb`. The setup page and the wizard set it. |
| `AGENT_IMAGE` *(Compose)* | `ghcr.io/robinalexandre/lineup:latest` | With `compose/prebuilt.yml`: another image to run altogether; its `EXTRAS` and `SYSTEM_PACKAGES` are its own ([setup.md](setup.md#a-prebuilt-image)). |
| `KB_IMAGE` *(Compose)* | `ghcr.io/robinalexandre/lineup-kb:latest` | The knowledge base's image ([knowledge.md](knowledge.md)). |
| `CODER_IMAGE` *(Compose)* | `ghcr.io/robinalexandre/lineup-coder:latest` | The coder's image ([jobs.md](jobs.md)), e.g. one of your own built `FROM` it with your repositories' tools. |
| `DATA_DIR` | `data` | Where the agent keeps what must survive a restart; the `agent_data` volume in Docker (leave it as it is there). See [below](#what-the-agent-keeps-on-disk). |

### The model

[setup.md, step 2](setup.md#2-the-model); [subscription.md](subscription.md).

| Setting | Default | What it does |
|---|---|---|
| `LLM_PROVIDER` | `anthropic` | `anthropic`, `openai`, `mistral`, `gemini`, `groq`, `openrouter`, `ollama`, `lmstudio` or `openai-compatible`. |
| `LLM_API_KEY` | required, except local servers and a subscription | The provider's key (`ANTHROPIC_API_KEY` also accepted). |
| `LLM_MODEL` | `claude-sonnet-5-5` with Anthropic, else required | The model that answers; it must support tool calling (`ANTHROPIC_MODEL` also accepted). |
| `LLM_BASE_URL` | the provider's | The server's address, usually ending in `/v1`; required for `openai-compatible`. |
| `MAX_TOKENS`, `MAX_TOOL_ITERATIONS` | `1024`, `8` | Length of a spoken reply, and how many rounds of tools one request may take. |
| `MAX_CHAT_TOKENS`, `MAX_CHAT_TOOL_ITERATIONS` | `4096`, `30` | The same for a reply read in a chat (`"display": "chat"`). |
| `ENGINE` | `api` | `subscription`: Claude Code answers on your Claude plan (only with `LLM_PROVIDER=anthropic`, needs the `subscription` extra). `chatgpt-subscription`: Codex answers on your ChatGPT plan (only with `LLM_PROVIDER=openai`; [chatgpt-subscription.md](chatgpt-subscription.md)). |
| `CLAUDE_CODE_OAUTH_TOKEN` | unset | The token `claude setup-token` prints; also the coder's login for [coding jobs](jobs.md). |
| `SUBSCRIPTION_MODEL` | `LLM_MODEL` | The model the subscription answers with. On a ChatGPT plan with neither set, Codex picks the plan's own. |
| `SUBSCRIPTION_DISPLAYS` | `chat` | Where the subscription answers, among `voice`, `notification`, `chat`; the API answers the rest. Without an API key it answers everywhere. |

### The assistant

| Setting | Default | What it does |
|---|---|---|
| `ASSISTANT_NAME` | `Assistant` | What the assistant calls itself; also closes a conversation ("thanks, Assistant"). |
| `USER_NAME` | unset | What the assistant calls you. |
| `PERSONA_FILE` | unset | A text file you write about the assistant, your home and how to answer, added to its instructions ([plugins.md](plugins.md#a-persona-file)). |
| `LANGUAGE` | `en` | `en`, `fr`, `es` (Spanish) or `zh` (Simplified Chinese): the replies and the words the code itself writes (buttons, errors, notifications, briefings). |
| `TIMEZONE` | `UTC` | IANA time zone, e.g. `Europe/Paris`. |
| `CONVERSATION_TTL_SECONDS` | `300` | How long a spoken conversation is remembered, with its files and what waits for your yes. |
| `CHAT_CONVERSATION_TTL_SECONDS` | `43200` | The same for a chat (`"display": "chat"`). |
| `MAX_HISTORY_MESSAGES` | `40` | How many messages of a conversation the model is given again. |

### The home

| Setting | Default | What it does |
|---|---|---|
| `HOME_LATITUDE`, `HOME_LONGITUDE` | unset | Home, for weather, travel time and outdoor forecasts. |
| `HOME_CITY`, `HOME_COUNTRY` | unset | Local web search results; the two-letter country also picks the paper size and the public-service sites ([web.md](web.md)). |
| `HA_URL`, `HA_TOKEN` | `http://homeassistant.local:8123`, unset | Home Assistant, if you use it; no token means no Home Assistant tools. The devices driven directly are [below](#home-devices). |
| `HA_EXPOSED_DOMAINS` | common domains | Only entities of these domains are visible. |
| `HA_SENSITIVE_DOMAINS` | `lock,alarm_control_panel,cover` | Acting on these needs your yes in a later message. |
| `HA_ENTITY_DENYLIST` | empty | Entities the agent never sees. |
| `HA_PROXY_URL` | unset | HTTP proxy to reach Home Assistant (a VPN sidecar; `compose/tailscale.yml` sets it). |
| `HA_TIMEOUT_SECONDS` | `10` | How long a call to Home Assistant may take. |

### Reaching the agent

All *(Compose)*; [setup.md, step 4](setup.md#4-reaching-the-agent).

| Setting | Default | What it does |
|---|---|---|
| `AGENT_BIND` | `127.0.0.1` | `0.0.0.0` opens port 8000 to the home network, in plain HTTP. |
| `AGENT_DOMAIN` | unset | The agent's domain name, with `compose/caddy.yml` or `compose/traefik.yml`; with `compose/deploy.yml` ([install.md](install.md)) a name or an IP address. |
| `ACME_CA` | Let's Encrypt | `compose/deploy.yml`: the ACME directory Caddy gets its certificate from. |
| `LINEUP_SETUP_STATE` | `/var/lib/lineup/setup` | `compose/deploy.yml`: the setup page's state on the server, gone once setup is done. |
| `LINEUP_UPDATE_STATE` | `/var/lib/lineup/update` | `compose/deploy.yml`: where the agent asks root for an update and reads how it went ([updates.md](updates.md)). |
| `LINEUP_SUPERVISOR_STATE` | `/var/lib/lineup/supervisor` | `compose/deploy.yml`: root's supervisor's folder; its `agent/` (the socket and the agent's copy of the key) is mounted read-only into the agent ([install.md](install.md#adding-a-part-from-the-app)). |
| `TRAEFIK_NETWORK`, `TRAEFIK_ENTRYPOINT`, `TRAEFIK_CERTRESOLVER` | `proxy`, `websecure`, `letsencrypt` | Your Traefik's Docker network, HTTPS entry point and certificate resolver. |
| `TS_AUTHKEY`, `TS_HOSTNAME` | required, `home-agent` | Tailscale: an auth key and the node's name (`compose/tailscale.yml`). |
| `TS_SERVE` | `serve` | `funnel`: a public address. `serve-browser`: also the remote browser's page, tailnet only. |
| `TS_EXTRA_ARGS` | empty | e.g. `--accept-routes`, to reach devices behind a subnet router. |
| `TUNNEL_TOKEN` | required | Cloudflare Tunnel's token (`compose/cloudflared.yml`). |

### Talking to it

[setup.md, step 5](setup.md#5-talking-to-it); [chat.md](chat.md), [integrations.md](integrations.md).

| Setting | Default | What it does |
|---|---|---|
| `NTFY_URL`, `NTFY_TOKEN` | unset | Push channel (a full ntfy topic URL; a token for a protected server): `/v1/briefing` with `push`, and what the agent says by itself when there is no chat. |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_IDS` | unset, empty | Telegram chat through a bot of your own; only the listed private chats reach the agent. On with both. |
| `TELEGRAM_API_URL` | `https://api.telegram.org` | Another server speaking the Bot API. |
| `WAHA_URL`, `WAHA_API_KEY`, `WAHA_SESSION` | unset, unset, `default` | The WAHA gateway linked to your WhatsApp number (`compose/waha.yml` sets the URL). |
| `WAHA_DASHBOARD_PASSWORD`, `WAHA_DASHBOARD_USERNAME`, `WAHA_ENGINE`, `WAHA_PORT` *(Compose)* | required, `admin`, `GOWS`, `3000` | The WAHA container: its dashboard's login, its engine, its port on this machine's loopback. |
| `WAHA_IMAGE` *(Compose)* | WAHA pinned by digest | The WAHA container's image. The pinned one is built for amd64 only: on arm64 (Apple silicon, Raspberry Pi), `devlikeapro/waha:arm`. |
| `WHATSAPP_CHAT_ID` | unset | Your number as `<digits>@c.us`: the one chat the agent talks in. WhatsApp is on with this and WAHA. |
| `AGENT_WAHA_SESSION`, `AGENT_WAHA_URL`, `AGENT_WAHA_API_KEY` | unset | A session linked to a number of the agent's own; URL and key default to `WAHA_*`. |
| `WHATSAPP_MARKER` | `🤖` | What the agent's WhatsApp messages start with. |
| `WHATSAPP_POLL_SECONDS` | `5` | How often the chat is read. |
| `WHATSAPP_READABLE_CHATS` | empty | Groups and communities the agent may sum up on request. |
| `CHAT_VOTE_GRACE_SECONDS` | `5` | How long a one-tap answer in a chat can still be changed. |
| `MAIN_CHANNELS` | empty | The main chats, where what the agent says by itself and its own questions go: `lineup`, `whatsapp`, `telegram`, comma-separated, or `both` (`whatsapp,lineup`) or `all`. A question asked in several is answered once, in whichever you answer first ([chat.md](chat.md#main-chats)). Empty: the first chat set up. The choice made in the app (`HUB_DIR/main-channels.json`) wins over it. |
| `WHISPER_MODEL`, `WHISPER_LANGUAGES` | empty, `LANGUAGE` | Voice messages sent in a chat, transcribed on this machine (`voice` extra); the languages you speak in them. |
| `ELEVENLABS_API_KEY` | unset | Voice messages in a chat answered by a voice note, spoken by ElevenLabs; needs `WHISPER_MODEL` ([chat.md](chat.md#voice-replies)). |
| `ELEVENLABS_VOICE_ID`, `ELEVENLABS_MODEL` | `EXAVITQu4vr4xnSDxMaL` (Sarah), `eleven_flash_v2_5` | The voice (a premade one, or your own from Voice Design) and the model. |
| `ELEVENLABS_MAX_CHARS` | `400` | A spoken part longer than this goes in writing instead. |
| `BRIEF_SECTIONS` | all | What the briefing and the recap cover, any of `calendar,travel,mail,pull_requests,reminders,weather,activities`. A section without its source is skipped. |
| `WEATHER_DETAIL` | `short` | `off`, `short` (one sentence) or `detailed`. |

## Features

### Home devices

[home-devices.md](home-devices.md), [health.md](health.md).

| Setting | Default | What it does |
|---|---|---|
| `HUE_BRIDGE_URL`, `HUE_APP_KEY` | unset | Philips Hue lights, straight from the bridge. |
| `DEVIALET_URL`, `DEVIALET_MAX_VOLUME` | unset, `70` | A Devialet Phantom speaker; every volume the agent sets is capped. |
| `ANDROID_TV_HOST`, `ANDROID_TV_CLIENT_CERT`, `ANDROID_TV_CLIENT_KEY` | unset | A Google TV / Android TV device (`android-tv` extra); `scripts/android_tv_pair.py` writes them. |
| `ANDROID_TV_NAME`, `ANDROID_TV_MAX_VOLUME` | `TV`, `70` | What you call it, and the volume cap. |
| `ANDROID_TV_APPS`, `ANDROID_TV_CHANNEL_APP`, `ANDROID_TV_CHANNELS` | built-in apps, unset, empty | More apps (JSON), the live TV app, and names for channel numbers (JSON). |
| `ANDROID_TV_NAVIGATOR`, `ANDROID_TV_NAVIGATOR_MODEL`, `ANDROID_TV_NAVIGATOR_ACTIONS` | `false`, a small model, `25` | Find and start something inside an app: a helper model reads the screen over ADB. |
| `APPLE_DEVICES`, `APPLE_TV_COMPANION_CREDENTIALS`, `APPLE_TV_AIRPLAY_CREDENTIALS` | unset | Apple TV and HomePods (`apple` extra); what `scripts/apple_devices.py` prints. |
| `NUKI_API_TOKEN` | unset | A Nuki smart lock, through the Nuki Web API. |
| `UNLOCK_TOTP_SECRET`, `UNLOCK_PHRASE` | unset | Proof asked before a door opens (`scripts/unlock_codes_setup.py`). Neither: opening waits for your yes each time. |
| `CAR_PROVIDER`, `CAR_VIN`, `CAR_REFRESH_TOKEN`, `CAR_CLIENT_ID` | unset | A connected car: `audi` (myAudi, through the app's unofficial API) so far; `scripts/audi_login.py` writes them. |
| `CAR_PIN`, `CAR_NAME` | unset, "the car" | The maker's PIN, which allows locking and the heating (unlocking also needs the unlock proof above); what you call the car. |
| `NETATMO_CLIENT_ID`, `NETATMO_CLIENT_SECRET`, `NETATMO_REFRESH_TOKEN` | unset | Netatmo cameras, weather station, thermostat (`scripts/netatmo_login.py`). |
| `CAMERAS_RTSP` | unset | Cameras with an RTSP stream on the home network, `Name=rtsp://user:password@host:554/path`, separated by `;` ([cameras](home-devices.md#cameras); the `video` extra). |
| `AQARA_TOKEN`, `AQARA_PHONE_ID`, `AQARA_CAMERA_DID` | unset | An Aqara camera's session in Aqara's cloud (unofficial), to wake it for a picture and turn it: `scripts/aqara_login.py` writes them. |
| `AQARA_REGION`, `AQARA_CAMERA` | `EU`, unset | The Aqara account's region (`EU`, `US`, `CN`); the camera's name in `CAMERAS_RTSP` (unset: the only one there). |
| `CAMERA_WAKE_SECONDS`, `CAMERA_TURN_SECONDS` | `5`, `3` | How long a camera is left to get ready after waking and after a turn, before its picture. |
| `PETKIT_USERNAME`, `PETKIT_PASSWORD`, `PETKIT_REGION` | unset, unset, `HOME_COUNTRY` | PetKit feeder and litter box (`petkit` extra), through a second PetKit account. |
| `PETKIT_ALERTS` | `true` | With a chat or `NTFY_URL`: a message when supplies run low or the bin is full. |
| `PETKIT_LITTER_ALERT_PERCENT`, `PETKIT_FOOD_ALERT_PERCENT` | `50`, `45` | The levels under which you are told. |
| `PETKIT_BIN_REMIND_MINUTES`, `PETKIT_CHECK_MINUTES` | `120`, `180` | How often a full bin is said again, and how often the supplies are looked at. |
| `PETKIT_QUIET_START`, `PETKIT_QUIET_END` | `22`, `8` | Hours between which nothing is read or sent. |
| `HOME_PROXY_URL` | `HA_PROXY_URL` | HTTP proxy to reach devices on the home network from elsewhere. |
| `HOME_TIMEOUT_SECONDS` | `10` | How long a call to a device may take. |
| `DEPARTURE_CHECK` | `true` | `POST /v1/departure`: what is still unlocked or on when you leave; with a car, `POST /v1/car-left` too ([leaving the car](home-devices.md#leaving-the-car)). |
| `DEPARTURE_ON_LEAVING_HOME` | `false` | Lineup's phone leaving the home zone is a departure too (needs `LOCATION_ENABLED`); the check then shows in Lineup's places with a switch ([leaving home](home-devices.md#leaving-home)). |
| `DEPARTURE_WIFI_MINUTES` | `0` (off) | Your phone off the home Wi-Fi this many minutes, read on the router (`ROUTER_PROVIDER`), is a departure too, unless a fresh Lineup position places the phone at home ([leaving home](home-devices.md#leaving-home)). |
| `DEPARTURE_WIFI_DEVICE` | the first of `ROUTER_PRESENCE_DEVICES` | That phone, as the router names it. |
| `DEPARTURE_WIFI_FROM_HOUR`, `DEPARTURE_WIFI_TO_HOUR` | `8`, `22` | The hours the Wi-Fi is watched: a sleeping phone drops the Wi-Fi too. |
| `DEPARTURE_WIFI_POLL_SECONDS` | `120` | How often the router is asked. |
| `DEPARTURE_LOCATE_SECONDS` | `60` | Off the Wi-Fi with no fresh Lineup position, the phone is asked for one with a silent push (needs `LOCATION_ENABLED` and `HUB_PUSH`) and given this long to answer before the Wi-Fi decides; `0` asks nothing ([leaving home](home-devices.md#leaving-home)). |
| `CAR_LEFT_WAIT_SECONDS` | `180` | How long the car is given to report it is parked and locked before `POST /v1/car-left` checks it. |
| `ROUTER_PROVIDER`, `ROUTER_PASSWORD` | unset | The home's router, read-only: `livebox` (an Orange Livebox, unofficial) so far, and its admin password ([router](home-devices.md#router)). |
| `ROUTER_URL`, `ROUTER_USERNAME` | the provider's | Where the router answers and its admin user (Livebox: `http://192.168.1.1`, `admin`). |
| `ROUTER_PRESENCE_DEVICES` | unset | Your phones as the router names them, comma-separated: what `who_is_home` looks for by default. |
| `SENTINEL` | `false` | The home sentinel: alerts for motion while you are away, batteries and devices offline; it never acts ([the sentinel](home-devices.md#the-sentinel)). |
| `SENTINEL_PRESENCE_ENTITY` | unset | A Home Assistant entity that says whether you are home (`person.sam`, `device_tracker.phone`): read for motion while away, beside Lineup's location and the Wi-Fi departure watch, which need no Home Assistant. |
| `SENTINEL_DESCRIBE_MODEL` | `DRIVE_OCR_MODEL`'s | The model that describes an event's picture in one line; the picture goes to its provider. |
| `WITHINGS_CLIENT_ID`, `WITHINGS_CLIENT_SECRET`, `WITHINGS_REFRESH_TOKEN` | unset | Weigh-ins, activity, sleep and the week's sport sessions from Withings, read-only (`scripts/withings_login.py`). |
| `WITHINGS_LOGIN_LINK` | `false` | `withings_login`: a link to connect Withings again from the phone. Needs `PUBLIC_URL` and `<PUBLIC_URL>/v1/withings/callback` registered in the Withings app ([health.md](health.md#reconnect-from-the-phone)). |

### Mail and calendar

[mail-calendar.md](mail-calendar.md).

| Setting | Default | What it does |
|---|---|---|
| `MAIL_ACCOUNTS` | `[]` | IMAP accounts, a JSON list of `name`, `host`, `username`, `password`; optional `port` (993), `mailbox`, `write` (drafts, flags, filing), `address`, `drafts`, `sent`, `trash`, `realtime` (`true`; `false` leaves the account out of the watch below), `send` (`false`; `true` lets a draft be sent on your tap, needs `write`), `smtp_host` (the IMAP host with `imap.` made `smtp.`), `smtp_port` (`587` STARTTLS, or `465` TLS), `smtp_username`, `smtp_password` (the IMAP login), `sent_copy` (a copy in Sent, except on Gmail), `oauth` (`microsoft`, or `google` with `GOOGLE_MAIL_OAUTH`, instead of a password: the sign-in made in the app's Accounts for that username). |
| `ACCOUNTS_IN_APP` | `true` | With the hub: the Lineup app's Accounts screen adds, pauses and removes mailboxes, calendars and contacts, kept in `DATA_DIR/accounts.json` with the ones above ([accounts.md](accounts.md)). |
| `GOOGLE_IOS_CLIENT_ID` | Lineup's shared client | Google Calendar sign-in from the Apple app: an iOS OAuth client id, public, no secret ([accounts.md](accounts.md#what-the-server-owner-sets-up)). Empty: no Google sign-in. |
| `GOOGLE_WEB_CLIENT_ID`, `GOOGLE_WEB_CLIENT_SECRET` | unset | Google sign-in from the web app: a web OAuth client of your own, with `PUBLIC_URL` for the way back. Unset: the web app asks to connect from the iPhone or Mac app. |
| `GOOGLE_MAIL_OAUTH` | `false` | Advanced: Gmail read over IMAP with the Google sign-in instead of an app password. Asks for Google's restricted mail scope, which a shared client may only use after Google's yearly security assessment (CASA) ([accounts.md](accounts.md#google)). |
| `MICROSOFT_CLIENT_ID`, `MICROSOFT_TENANT` | Lineup's shared app, `common` | Outlook.com and Microsoft 365 sign-in (mail, sending and calendar): an Entra app registration's client id, public, no secret ([accounts.md](accounts.md#microsoft)). Empty: no Microsoft sign-in. |
| `DELIVERIES_ENABLED` | `true` | With a mailbox: parcels noted from shipping emails. |
| `FOLLOW_UPS`, `FOLLOW_UP_DAYS` | `true`, `5` | With an account that writes and a chat: when nobody answered an email you sent, ask after that many days whether to draft a reminder ([follow-ups](mail-calendar.md#follow-ups)). |
| `MAIL_REALTIME` | `true` | With a mailbox and a chat or ntfy: watch each inbox (IMAP IDLE) and tell what matters as soon as it arrives ([new mail as it arrives](mail-calendar.md#new-mail-as-it-arrives)). |
| `MAIL_REALTIME_FROM_HOUR`, `MAIL_REALTIME_TO_HOUR` | `7`, `22` | The hours new mail is told as it arrives; outside them it is left to your tasks (the morning briefing). |
| `MAIL_FOLDER_SUGGESTIONS` | `true` | With an account that writes: when you read an email, propose one of your folders for it; it moves only on your tap ([folder suggestions](mail-calendar.md#folder-suggestions)). |
| `MAIL_FOLDER_MODEL` | `LLM_MODEL` | The model asked when the history and the names find no folder. |
| `MAIL_SEND` | `true` | With an account whose `send` is on (or switched on in the Lineup app): a draft may be sent, only on your own tap on that exact email ([sending an email](mail-calendar.md#sending-an-email)). `false` turns sending off for every account. |
| `MAIL_SEND_PER_HOUR`, `MAIL_SEND_UNDO_SECONDS` | `10`, `10` | At most that many emails sent an hour; each held that many seconds after your tap, so you can still cancel it (`0`: sent at once). |
| `CALDAV_URL`, `CALDAV_USERNAME`, `CALDAV_PASSWORD` | unset | The calendar server and an app password. |
| `CALDAV_CALENDARS` | all | Only these calendars, by name. |
| `CALDAV_WRITE`, `CALDAV_DEFAULT_CALENDAR` | `false`, the server's | Let the agent add events, and to which calendar. |
| `CARDDAV_URL`, `CARDDAV_USERNAME`, `CARDDAV_PASSWORD` | unset, CalDAV's | Contacts' birthdays in the agenda. |
| `TRAVEL_ENABLED`, `TRAVEL_MARGIN_MINUTES` | `true`, `10` | When to leave for an appointment (needs home). |
| `NOMINATIM_URL`, `OSRM_URL` | OpenStreetMap's public servers | The geocoder and the router behind travel times, if you run your own. |

### Files and documents

[drives.md](drives.md), [documents.md](documents.md).

| Setting | Default | What it does |
|---|---|---|
| `DRIVE_URL`, `DRIVE_USER`, `DRIVE_PASSWORD` | set by `compose/drive.yml`, `agent`, unset | The rclone sidecar's API and the login both share. |
| `DRIVES` | `[]` | The drives, a JSON list of `name`, `remote`, and optionally `label`, `backend`, `read_only`, `content`. |
| `DRIVE_INDEX_HOURS` | `24` | How old the index of file names may get. |
| `DRIVE_TRASH_DAYS`, `DRIVE_TRASH_MAX_ITEM_MB`, `DRIVE_TRASH_MAX_TOTAL_MB` | `30`, `1024`, `5120` | The local copies of what the agent deletes from a drive. |
| `DRIVE_CONTENT` | `true` | Search inside the files. |
| `DRIVE_OCR`, `DRIVE_OCR_MODEL` | `off`, a small model | `model`: scanned PDFs read by the model (Anthropic's API only today). |
| `DOCUMENTS_ENABLED` | `true` | PDFs, forms, pages, drawings (the `documents` extra; Pango for the PDFs written from HTML). |
| `PAPER_SIZE` | `auto` | `a4`, `letter`, or by `HOME_COUNTRY`. |
| `PDF_FONT_DIR` | DejaVu Sans | A folder of fonts for PDFs, forms and drawings; its family comes first in a PDF. |
| `EXERCISE_PHOTOS_ENABLED` | `false` | Exercise photos from a public-domain bank. |
| `CODE_EXECUTION_ENABLED`, `CODE_EXECUTION_MODEL` | `false`, `LLM_MODEL` | Calculations and charts in the provider's sandbox (Anthropic's API only). |
| `GENERATION_GEMINI_API_KEY`, `GENERATION_GEMINI_IMAGE_MODEL`, `GENERATION_GEMINI_VIDEO_MODEL` | unset, `gemini-2.5-flash-image`, `veo-3.1-lite-generate-001` | Pictures and clips from Google's models, billed there. |
| `GENERATION_OPENAI_API_KEY`, `GENERATION_OPENAI_BASE_URL`, `GENERATION_OPENAI_IMAGE_MODEL`, `GENERATION_OPENAI_VIDEO_MODEL` | unset, OpenAI's, `gpt-image-2`, `sora-2` | The same from OpenAI, or any server that speaks its images API. A model set to `off`: none of that kind. |
| `GENERATION_DEFAULT_PROVIDER` | the first configured | `gemini` or `openai`, when both are set. |
| `GENERATION_MAX_IMAGES`, `GENERATION_MAX_VIDEOS` | `6`, `2` | The most one request may make. |

### Lineup, the hub's web app

[lineup-web.md](lineup-web.md).

| Setting | Default | What it does |
|---|---|---|
| `LINEUP_WEB_DIR` | `web/lineup/dist` | The folder of the web app's build, served at `/lineup/`. Missing: `/lineup/` answers 404. |

### The web

[web.md](web.md).

| Setting | Default | What it does |
|---|---|---|
| `WEB_SEARCH_ENABLED` | `true` | Web search. |
| `WEB_SEARCH_BACKEND` | `auto` | `native` (Anthropic's own tool; Codex's own on a ChatGPT plan), or `duckduckgo`, `searxng`, `brave`, `tavily` with any model. `auto`: `native` with Anthropic or a ChatGPT plan, `duckduckgo` otherwise. |
| `WEB_SEARCH_URL`, `WEB_SEARCH_API_KEY` | unset | Your SearXNG's address; a Brave or Tavily key. |
| `SEARXNG_SECRET` *(Compose)* | required with `compose/searxng.yml` | The secret of the SearXNG container. |
| `WEB_SEARCH_MODEL` | a small Claude model with `native`, else `LLM_MODEL` | The model that writes the answer. |
| `WEB_SEARCH_MAX_USES`, `WEB_SEARCH_RESULTS` | `3`, `5` | Searches per question (`native`); results read per search (the others). |
| `WEB_PAGES_ENABLED` | `true` | Reading public pages and documents. |
| `WEB_TRUSTED_DOMAINS` | empty | Sites added to your country's public services, the only ones opened after private content. |
| `DATA_GOUV_ENABLED` | `true` | France's public open data (data.gouv.fr), offered only with `HOME_COUNTRY=FR`. |
| `INVESTIGATIONS_ENABLED` | `false` | The investigation tools. |
| `PUBLIC_URL` | unset | The agent's own public address, for reverse image search, the Lineup app's pairing link and the iCloud login from the chat. |
| `SERVICE_SWITCHES_DIR` | unset | Set by `deploy/hostinger.yml`: the folder where the agent asks the warden to turn WhatsApp or the remote browser on or off, from the app's features; the agent starts again when the warden changes its settings ([install.md](install.md#in-one-click-at-hostinger)). |

### Updates of the server

[updates.md](updates.md).

| Setting | Default | What it does |
|---|---|---|
| `SELF_UPDATE` | `ask` | Before a choice made in the app: `ask` (each release proposed in the main chats, with what's new and an Install button), `auto` (installed by itself, between 9:00 and 20:00), `never` (none looked for). Kept in `DATA_DIR/self-update.json` once chosen in the app. |
| `SELF_UPDATE_REQUESTS`, `SELF_UPDATE_STATUS` | unset | Set by `compose/deploy.yml` and `deploy/hostinger.yml`: the folder where the agent asks the server's root side for a release, and the file where that side says how it went. Unset: the server is updated by hand and only told about a release. |
| `SUPERVISOR_SOCKET`, `SUPERVISOR_KEY_FILE` | unset | Set by `compose/deploy.yml`: the socket of root's supervisor (`deploy/supervisor.py`), which adds a container or a part of the image when the owner taps **Add to the server** in the app, and the key the agent signs those asks with ([install.md](install.md#adding-a-part-from-the-app)). Unset: the app says how to add them by hand. |

### Memory and knowledge

[memory.md](memory.md), [knowledge.md](knowledge.md).

| Setting | Default | What it does |
|---|---|---|
| `MEMORY_STORE` | `local` | Where the memory is kept: `local` (files in `DATA_DIR`), `github` (a repository) or `off`. |
| `MEMORY_REPO` | unset | `owner/repo` for `MEMORY_STORE=github`; `GITHUB_TOKEN` must be allowed to write to it. |
| `MEMORY_PATH`, `PROCEDURES_PATH` | `memory.md`, `procedures.md` | The two files; in a repository they default to a folder named after the assistant. |
| `MEMORY_CRYPT_KEY` | unset | The git-crypt key of a repository that encrypts that folder. |
| `MEMORY_COPY_DIR` | `DATA_DIR/memory-copy` | With `MEMORY_STORE=github`: a copy of the two files, in step with each read and write, used while GitHub can't be reached. |
| `JOURNAL_KEEP_DAYS` | `365` | Days the journal of requests is kept; `0` turns it off, and the search of past conversations with it. |
| `FILES_KEEP_DAYS` | `30` | Days the files of a chat are kept on disk; `0`: memory only. |
| `KB_URL`, `KB_STORE_DIR` | set by `compose/kb.yml` | The knowledge base container, and the volume the agent shares with it: the notes kept on the server ([knowledge.md](knowledge.md#where-the-notes-are)) and kb's token. |
| `KB_TOKEN` | made in `KB_STORE_DIR` | The secret the agent and kb share; set, it wins over the one made. |
| `KB_REPO`, `KB_GITHUB_TOKEN`, `KB_PULL_SECONDS`, `KB_CRYPT_KEY` *(Compose)* | unset (the notes on the server), unset, `300`, unset | A notes repository kb indexes instead (owner/repo or a git URL), a token that reads it, how often it is pulled, its git-crypt key if it has one. |
| `KB_NOTES` *(Compose)* | `knowledge` and `assistant/facts` of the store; kb's defaults with `KB_REPO` | The folders of the clone kb indexes, separated by `:`; add the memory's notes there with a repository ([memory-notes.md](memory-notes.md)). |
| `MEMORY_NOTES` | `false`; `true` from the setup | The memory and the procedures as notes of the knowledge base, one per fact or how-to: in the notes on the server, else in an encrypted folder of `NOTES_REPO` ([memory-notes.md](memory-notes.md)). |
| `MEMORY_NOTES_PATH` | `assistant/facts` on the server, `<assistant>/facts` in a repository | Their folder; keep its last folder `facts`. |
| `MEMORY_NOTES_TOPICS_MODEL` | the agent's model | The small model that gives each note its subject topics, once per fact. |
| `DREAMS_ENABLED` | `false` | The night dreams ([dreams.md](dreams.md)): two model calls a night on the day before. |
| `DREAMS_AT`, `DREAMS_TELL_BY` | `04:45`, `10:00` | Local time after which the day before is dreamt; by when a dream no briefing told goes as a message of its own. |
| `DREAMS_MODEL` | the agent's model | The model of the night's calls. |
| `DREAMS_FAR_EVERY` | `3` | One night in this many also reads older days of the journal; `0`: never. |
| `DREAMS_LEAVE_OUT` | unset | Topics never brought up unasked, beside health and body measurements: by the night, foresight, the meals' estimates and advice, and every reply. |
| `DREAMS_NOTES_REPO`, `DREAMS_NOTES_PATH` | unset (the notes on the server), `knowledge` | A notes repository and its folder, whose notes of the last 7 days the dream reads. |
| `FORESIGHT_ENABLED` | `false` | After the dream: guesses of your next day checked the night after, ideas, a weekly portrait you adopt ([foresight.md](foresight.md)). |

#### What the agent keeps on disk

Everything is under `DATA_DIR`, readable by the agent's user only:

| Path | Holds |
|---|---|
| `memory.md`, `procedures.md` | The memory (unless `MEMORY_STORE=github`). |
| `memory-copy/` | With `MEMORY_STORE=github`: the copy used while GitHub can't be reached (`MEMORY_COPY_DIR`). |
| `standing-approvals.json` | The writes you let run without asking, those counted toward asking, those you said no to. |
| `followups.json` | The emails followed up, and where each stands. |
| `accounts.json` | With the hub: your accounts (mail, calendars, contacts), what to use from each, and the secrets of those added in the app (app passwords, Google and Microsoft refresh tokens), mode 600. The logins of `.env` are not copied there ([accounts.md](accounts.md)). |
| `mail-watch.json`, `mail-told.json` | With `MAIL_REALTIME`: the last message seen in each inbox, and the emails already handled as they arrived or by a task (two weeks), so none is told twice. |
| `mail-folder-index.json`, `mail-folder-suggestions.json` | With `MAIL_FOLDER_SUGGESTIONS`: who wrote the emails filed in each of your folders (addresses and hashed Message-IDs, read again daily), and the senders whose suggestions you dismissed (30 days). |
| `mail-send.json` | With an account that may send: each mailbox's switch from the Lineup app, and every email sent, cancelled or failed in the last 30 days (who, subject, file names, how it ended; never the text). |
| `sentinel.json` | The sentinel's rules, what it saw last and its latest alerts. |
| `journal/` | One line per request, one file per day. |
| `dreams.json` | The night dreams, the facts they would keep, and when each was told. |
| `foresight.json`, `profile.json` | The guesses of your days and their score, the ideas, the portrait adopted and the one that waits. |
| `conversations/`, `files/` | Chats in progress and their files. |
| `tasks/`, `tasks-done.json`, `tasks-reports.json`, `task-outbox.json` | Tasks (unless `TASKS_STORE=github`), which ran, their reports. |
| `main-chat-questions.json` | The code's questions asked in several main chats: each one's copy per chat and the chat that answered first. |
| `self-update.json` | The updates' choice made in the app, the last release found, the ones proposed or turned down, and the last result told ([updates.md](updates.md)). |
| `turned-down-alerts.json`, `activity-alerts.json`, `pet-alerts.json` | Alerts you turned down or asked for. |
| `departure.json` | The departure under way and Lineup's switch of the departure check. |
| `jobs.json`, `progress-durations.json`, `review-done.json`, `coder-sessions.json` | Coding jobs, the coder's sessions and the nightly review; `progress-durations.json` also times the startup reviews. |
| `startup-memos.json` | With `STARTUP_REVIEWS_ENABLED`: the latest memo of each startup reviewed (fifty at most), for `compare_startups`. |
| `car.json` | The car's renewed login. |
| `trade-republic.session` | With `TRADE_REPUBLIC_SESSION_KEY`: the Trade Republic session, encrypted with that key. |
| `withings.json` | Withings' current refresh token (it rotates on each use), and the `.env` one it descends from. |
| `hub/` | The hub (unless `HUB_DIR`): `hub.sqlite` (paired devices, token hashes, push registrations, the last week's notification texts), `settings.json` (the rule set), `features.json` (the features turned off or on in the app, which win over their settings), `main-channels.json` (the main chats chosen in the app, which win over `MAIN_CHANNELS`), `cache.json` (the copy of the notes repository), `push-relay.json` (the relay's secret); with `HUB_SIGNING`, `handoff-key` (the hub's private signing key); with `LOCATION_ENABLED`, `location.json` (the last position and zone crossings), `places.json` (the places added in the app), `location-history.sqlite` (the positions of the days kept) and `location-settings.json` (how many days); with `HUB_SESSIONS`, `sessions.sqlite` (the coding sessions); with `HUB_CHAT`, `chat.sqlite` and `chat-files/` (the app's chat as it shows it). |
| `guides/` | The guides (unless `GUIDES_DIR`): `guides.json`, `logs.json` (the sessions logged), `trash.json` (guides deleted in the last 30 days), `images/`. |
| `meals/` | The food journal (unless `MEALS_DIR`): `meals.json`, `advice.json` (each day's advice), `photos/`. |
| `watches.json` | With `WATCHES_ENABLED`: the watches, their offers and price histories, the calls they spent this month, the messages waiting for the end of the quiet hours. |
| `icloud-web/`, `whisper/`, `claude/`, `drive-trash/` | The iCloud session, the speech model, Claude Code's transcripts, copies of files deleted from a drive. |
| `engines/` | With a subscription engine: the program it runs (Claude Code or Codex), downloaded at the first start and checked against its pin ([subscription.md](subscription.md#claude-code-downloaded-at-the-first-start)). |
| `codex/` | With `ENGINE=chatgpt-subscription`: Codex's own folder, with your ChatGPT login (`auth.json`, refreshed by Codex). |

### Tasks and alerts

[tasks.md](tasks.md).

| Setting | Default | What it does |
|---|---|---|
| `TASKS_STORE` | `local` | Where tasks are kept: `local` (`DATA_DIR/tasks`), `github` (a folder of `NOTES_REPO`) or `off`. Tasks need a chat channel or `NTFY_URL`. |
| `TASKS_PATH`, `TASKS_POLL_SECONDS` | `tasks`, `60` | The folder (in a repository: `<assistant>/tasks`) and how often it is checked. |
| `MORNING_BRIEFING_AT`, `EVENING_RECAP_AT` | unset | Send the briefing and the recap every day at that time (`07:30`). |
| `STANDING_APPROVALS` | `false` | After you approved the same filing, flag or tick a few times, ask once in the chat whether to do it without asking ([standing-approvals.md](standing-approvals.md)). |
| `STANDING_APPROVALS_THRESHOLD` | `3` | How many approvals of the same one before asking (2 to 10). |
| `GITHUB_TOKEN` | unset | Pull requests waiting for you; also what `MEMORY_STORE=github` and the notes repository use. |
| `GITHUB_REPOSITORIES` | `false` | Read the files of your repositories and check their dependencies for known flaws; read-only. Also lists your repositories in the Lineup app's handoff pickers (`GET /hub/v1/repos`). |
| `NOTES_REPO` | unset | `owner/repo` with notes for your coding sessions (`ASSISTANT_REMINDERS_REPO` still works). |
| `ASSISTANT_REMINDERS_PATH`, `HANDOFFS_PATH` | `reminders`, `handoffs` | Its two folders. |
| `NOTES_WRITE` | `false` | Let the agent leave reminders and handoff notes there and close reminders. |
| `NOTES_CRYPT_KEY` | `MEMORY_CRYPT_KEY` when the same repository | The git-crypt key of that repository. |
| `NOTES_DIR` | unset | The same notes as a folder of the server: your config sync folder that Syncthing keeps in step, read and written as plain files instead of through GitHub ([tasks.md](tasks.md#the-notes-folder)). `NOTES_REPO` and `GITHUB_TOKEN` then only serve what lives on GitHub alone (pr-watch's shared snapshot). |
| `NOTES_DIR_PRIVATE` | `false` | The folder never goes to a git host: every folder of it may hold the memory's notes. Off: only the folders its `.gitattributes` encrypts. |
| `NOTES_DIR_POLL_SECONDS` | `5` | How often the hub looks for files Syncthing brought. |

### The hub for the Lineup app

[hub.md](hub.md), [hub-api.md](hub-api.md).

| Setting | Default | What it does |
|---|---|---|
| `HUB_ENABLED` | `false` | The API the Lineup app talks to, under `PUBLIC_URL/hub/v1`. Off: every hub route answers 404. |
| `HUB_DIR` | `DATA_DIR/hub` | Its devices, rule set, copy of the notes repository and push registration. |
| `HUB_PRO_KINDS` | empty | Kinds of items always Pro (`reminder`, `handoff`, `task`, `note`, `session`...). |
| `HUB_PRO_GROUPS` | `work` | Reminder groups that are Pro. |
| `HUB_KB_PRO_TOPICS`, `HUB_KB_PERSO_TOPICS` | empty | Topics that make a knowledge base note Pro or Perso. The four lists are the rule set until the app changes it; by default only the reminders of the group `work` are Pro. |
| `HUB_PRO_REMINDER_FIELDS` | `false` | `true`: a reminder that names the repository folder it was written in or the computer it waits for (`where:`, `machine:`) is Pro. Not in the app's rule set. |
| `HUB_KB_PRO_ROOTS` | empty | Knowledge base roots whose notes are all Pro, unless a note says `space:` itself: `memory-repos`, `memory-folders` (what the coding tool remembers of a repository or a folder). Not in the app's rule set. |
| `HUB_PRO_HOSTS`, `HUB_PRO_REPOS`, `HUB_PRO_MACHINES` | empty | Confidential work: an item that names one of these hosts (a link or a git remote, its subdomains too, such as `git.example.com`), repositories (`owner/name`) or computers (where a note was written, is for or runs) is Pro, so its text never travels in a push. Part of the rule set like the lists above. |
| `HUB_PUSH` | unset | Push notifications: `off`, `direct` (your own APNs key) or `relay` (the published app's relay). Unset: `direct` when `HUB_APNS_KEY` is set, else `relay` ([hub.md](hub.md#push-notifications)). |
| `HUB_APNS_BUNDLE_ID` | unset | The app's bundle id, the APNs topic: needed for `direct`, optional for `relay`. With `HUB_APNS_TEAM_ID`, it also names your build in `/.well-known/apple-app-site-association` ([hub.md](hub.md#universal-links)). |
| `HUB_APNS_KEY`, `HUB_APNS_KEY_ID`, `HUB_APNS_TEAM_ID` | unset | `direct`: your `.p8` key (PEM, or its base64 on one line), its key id and your Apple team id. |
| `HUB_PUSH_RELAY_URL` | `https://lineup-agent.tech/relay/v1` | `relay`: the relay's `https://` address, by default the published app's free relay; `off` for none, so no pushes without your own key. |
| `LINEUP_LINK_HOST` | unset | Where the links the assistant sends to a Lineup screen point. Unset: `PUBLIC_URL/lineup/…`, which a Lineup you build yourself opens. `lineup-agent.tech`: `https://lineup-agent.tech/h/<your host>/…`, which the published app opens ([hub.md](hub.md#universal-links)). |
| `HUB_SIGNING` | `false` | Handoff notes that run by themselves on one of your computers: the hub signs them with its own key (`HUB_DIR/handoff-key`), which each computer trusts once ([hub.md](hub.md#handoffs-that-run-by-themselves)). Off: no note the hub writes runs by itself. |
| `WAKE_DEVICES` | `[]` | Your computers the agent may wake at home, a JSON list of `name`, `method` (`wol`, `home_assistant` or `sleep_proxy`), `mac`, and optionally `label`, `machine` (its name in the handoff notes), `broadcast`, `host` and `port` (how it tells the computer woke), `wake_port` and `wake_token` (the wake service), `connector` (an `MCP_SERVERS` name that runs on it). A run note due on one wakes it ([wake.md](wake.md)). Empty: nothing is ever woken. |
| `HUB_CHAT` | `true` | A chat with the assistant inside the app (iPhone, Mac, web), with the same rules as WhatsApp and Telegram, which it makes optional ([hub-api.md](hub-api.md#20-chat)). It comes after them for what the assistant says by itself. Off: no chat in the app. |
| `WANTED_FEATURES` | unset | Written by the setup: what you chose that needs an account, a key or a login (`mail`, `calendar`, `drives`...), comma-separated. The app lists those not connected yet ([hub-api.md](hub-api.md#26-still-to-connect)); connecting one takes it off the list, nothing needs to change here. |

### Where you are

[location.md](location.md).

| Setting | Default | What it does |
|---|---|---|
| `LOCATION_ENABLED` | `false` | The phone's last position and zone crossings, sent by Lineup (`HUB_ENABLED`), for `get_my_location` and the tasks that wait for an arrival or a departure (`on_zone`). Off: no location route nor tool. |
| `LOCATION_HISTORY_DAYS` | `3` | Days of positions kept for the history (0 to 366), until the app changes it; 0 keeps the last position only. |
| `LOCATION_LOST_PHONE_HOURS` | `6` | A phone with Lineup's regular tracking on that sends nothing for this many hours (0 to 72) is said lost, once, in the main chats with its last position, until the app changes it; 0 never ([lost phone](location.md#a-lost-phone)). |
| `LOCATION_QUIET_START`, `LOCATION_QUIET_END` | `22`, `8` | The hours of the day when the lost-phone message waits. |
| `LOCATION_HOME_NAME` | `Home` in `LANGUAGE` | The home zone's name. |
| `LOCATION_ZONES` | `[]` | More places to watch, JSON: `[{"name","latitude","longitude","radius_m"}]` (100 to 5000 m, 300 by default). Home and the spots in season are zones already. |
| `LOCATION_PLACE_NAMES` | `false` | Name a position outside your places (street, neighbourhood, town) with the Nominatim server of `NOMINATIM_URL`; each lookup sends that position there. |
| `NOMINATIM_USER_AGENT` | a generic one | The User-Agent sent to that server; OpenStreetMap's public one asks for one that identifies your install. |

### Coding sessions

[sessions.md](sessions.md).

| Setting | Default | What it does |
|---|---|---|
| `HUB_SESSIONS` | `false` | Take the Claude Code sessions each computer's uploader sends, and serve them to Lineup (`HUB_ENABLED`): list, transcript, search, which are open. |

### Dev activity

[dev-activity.md](dev-activity.md).

| Setting | Default | What it does |
|---|---|---|
| `HUB_DEV` | `false` | The app's PRs, review requests, CI runs and issues, from the `pr-watch` folder of `NOTES_REPO` and from GitHub with `GITHUB_TOKEN`. Needs `HUB_ENABLED`. |
| `HUB_GITHUB_ACTIONS` | `false` | Lets the app approve, merge and rerun on GitHub. |
| `HUB_GITHUB_POLL_SECONDS` | `180` | How often the server pulls GitHub itself; `0` leaves GitHub to the computers' pr-watch. |
| `HUB_GITHUB_RESYNC_SECONDS` | `1800` | How often a repo whose webhook speaks is read again anyway. |
| `HUB_WEBHOOK_SECRET` | unset | The secret of GitHub's webhook to `PUBLIC_URL/hub/v1/github/webhook`; unset, the route answers `404`. |
| `GITHUB_OAUTH_CLIENT_ID` | unset | The client id of a GitHub App (or OAuth app) with device flow on, for signing in to GitHub from the app's followed repositories. Unset: the app asks for a token. Not a secret. |
| `GITLAB_OAUTH_CLIENT_ID` | unset | The same for a GitLab application on gitlab.com (scopes `read_api`, `read_user`, and `api` for actions). |
| `DEV_OAUTH_CLIENTS` | unset | `host=client_id` pairs, comma-separated, for GitHub Enterprise Server and self-managed GitLab. |
| `DEV_LOCAL_HOSTS` | unset | Self-managed code hosts on your own network, `host` or `host:port`, comma-separated. Only these may resolve to a private address (for an account where you ticked "On my local network"), and only these may use a port besides 443 and 8443. |
| `DEV_PROVIDER_POLL_SECONDS` | `300` | How often the server reads GitLab and Azure DevOps (signed in with a token) for the followed repositories; `0` turns it off. |

### Guides

[guides.md](guides.md).

| Setting | Default | What it does |
|---|---|---|
| `GUIDES_ENABLED` | `false` | Workout programmes, recipes and step-by-step guides the assistant writes, followed in Lineup (`HUB_ENABLED`), and the sessions logged there. |
| `GUIDES_DIR` | `DATA_DIR/guides` | Where the guides, the logged sessions, the trash and the guides' images are kept. |

### Goals and activity

[goals.md](goals.md).

| Setting | Default | What it does |
|---|---|---|
| `GOALS_ENABLED` | `false` | Long-term goals and the Activity view in Lineup (`HUB_ENABLED`), measured against the sessions, activity, measures and meals already read. Turned on once by itself when sport data exists, unless set. |
| `GOALS_DIR` | `DATA_DIR/goals` | Where the goals are kept. |

### Apple Health

[apple-health.md](apple-health.md).

| Setting | Default | What it does |
|---|---|---|
| `APPLE_HEALTH_ENABLED` | `false` | What the Lineup app on an iPhone or iPad reads from Apple Health (steps, workouts, sleep, heart rate, resting heart rate, HRV, weight, active energy), type by type as the user allows it, kept on this server (`HUB_DIR/apple-health.sqlite`) and merged with Withings in the health tools. Needs `HUB_ENABLED`. |
### Projects

[projects.md](projects.md).

| Setting | Default | What it does |
|---|---|---|
| `PROJECTS_ENABLED` | `false` | Long tasks planned in dated steps in Lineup (`HUB_ENABLED`): the assistant drafts them, you validate, each step becomes a reminder (`NOTES_REPO`). Your goals show there as measured projects. |
| `PROJECTS_DIR` | `DATA_DIR/projects` | Where the plans are kept. |

### Food journal

[meals.md](meals.md).

| Setting | Default | What it does |
|---|---|---|
| `MEALS_ENABLED` | `false` | Meals noted in Lineup (a photo, a few words) or told in the chat, estimated by the model, with the day's totals and a word on its balance. |
| `MEALS_DIR` | `DATA_DIR/meals` | Where the meals, their photos and the days' advice are kept. |
| `MEALS_PROTEIN_TARGET_G`, `MEALS_KCAL_TARGET` | `60,100`, `2000,2500` | The day's targets, low then high. |
| `MEALS_GOAL` | empty | Your goal in your own words ("build muscle"), given to the model with each estimate and advice. |
| `MEALS_AUTO_ESTIMATE` | `true` | Estimate each meal noted in the app right away and give each day its advice; off, only the assistant estimates them, in a chat. |
| `MEALS_ESTIMATE_MODEL` | `LLM_MODEL` | The model of those estimates; it must read pictures for photos. |

### Watches

[watches.md](watches.md).

| Setting | Default | What it does |
|---|---|---|
| `WATCHES_ENABLED` | `false` | Searches and prices followed across sites (a flat, an object, a car, a trip, a hotel), told only when something changes, with Lineup's Watches screen. Off: no watch tool nor route. |
| `WATCHES_MODEL` | `LLM_MODEL` | The model that reads a page the code can't (one page, no tool). |
| `WATCHES_CALLS_PER_RUN`, `WATCHES_CALLS_PER_MONTH` | `8`, `200` | A watch's cost cap: the web searches and model reads it may spend per run and per calendar month. An API, a feed or a product page's own data spend none. |
| `WATCHES_QUIET_START`, `WATCHES_QUIET_END` | `22`, `8` | The hours of the day when the watches' messages wait. |
| `WATCHES_EBAY_CLIENT_ID`, `WATCHES_EBAY_CLIENT_SECRET` | unset | An eBay application's keys (developer.ebay.com), for its Browse API; unset, eBay is read through a web search restricted to it. |
| `WATCHES_EBAY_MARKETPLACE` | after `HOME_COUNTRY` | `EBAY_FR`, `EBAY_US`, `EBAY_GB`...; `EBAY_US` for a country eBay has no site for. |
| `WATCHES_COMPUTER` | unset | The `MCP_SERVERS` name of the private bridge ([private-bridge.md](private-bridge.md)): the sites that refuse servers are read in the browser on your computer. Unset, they say "needs your computer". |

### Connectors and hosting

[connectors.md](connectors.md), [plugins.md](plugins.md), [hosting.md](hosting.md), [investments.md](investments.md),
[startup-reviews.md](startup-reviews.md).

| Setting | Default | What it does |
|---|---|---|
| `MCP_SERVERS` | `[]` | Remote MCP servers, a JSON list of `name`, `url`, a login, and optionally `label`, `writes` (`off` or `confirm`), `read_tools`. |
| `PLUGINS` | empty | Python modules of your own with a `setup(ctx)`, comma-separated, loaded at startup. |
| `PLUGINS_DIR` | unset | A folder whose every module and package is loaded as a plugin. Installed packages with a `lineup_agent.plugins` entry point load without either. |
| `HOSTING_PROVIDER`, `HOSTING_API_TOKEN` | unset | Your servers at `hostinger` or `hetzner`. |
| `TRADE_REPUBLIC_PHONE`, `TRADE_REPUBLIC_PIN` | unset | Your investments at Trade Republic, read-only (`investments` extra): the login's phone number (international) and PIN. |
| `TRADE_REPUBLIC_SESSION_KEY` | unset | A Fernet key that keeps the session, encrypted, across restarts; unset, each restart needs a new login. |
| `TRADE_REPUBLIC_WAF` | `off` | `awswaf` when Trade Republic's firewall blocks the login (HTTP 405). |
| `STARTUP_REVIEWS_ENABLED` | `false` | Startup reviews ([startup-reviews.md](startup-reviews.md)): a deal's documents checked on the web, a verdict and a PDF memo; needs the `documents` extra and the Claude subscription or Anthropic's API. |
| `STARTUP_REVIEW_MODEL` | `SUBSCRIPTION_MODEL`, else `LLM_MODEL` | The analyst's model. |
| `STARTUP_REVIEW_PLATFORM`, `STARTUP_REVIEW_SITES` | unset | The club or platform you invest through, and its sites: only their pages, among the sites you are logged into, and their downloads go with a review, besides the files you send. |
| `STARTUP_REVIEW_MAX_SEARCHES`, `STARTUP_REVIEW_MAX_FETCHES` | `25`, `20` | The analyst's web searches and pages opened, per review. |

### Apple apps

[apple.md](apple.md).

| Setting | Default | What it does |
|---|---|---|
| `ICLOUD_APPLE_ID` | unset | Apple Reminders, Notes and Find My, after a login by hand (`icloud` extra), or from the chat with `PUBLIC_URL` set. |
| `ICLOUD_REMINDER_LISTS`, `ICLOUD_REMINDERS_DEFAULT_LIST` | all, the busiest | The Reminders lists the agent sees, and where a new reminder goes. |
| `ICLOUD_NOTES`, `ICLOUD_FIND_MY` | `true` | `false` leaves Notes or Find My out. |
| `ICLOUD_FIND_MY_KEEP_ALIVE_MINUTES` | `5` | A light request to Find My every N minutes keeps its own credential in use (no device is located); `0` for none. |

### Remote browser

[browser.md](browser.md). Docker only.

| Setting | Default | What it does |
|---|---|---|
| `BROWSER_PUBLIC_URL` | unset | The address of the browser's page, sent to you as the login link. Empty: no browser. |
| `BROWSER_DOOR` | `false` | The page has no login of its own: the agent is its door, and each link it sends opens the page once, for one browser, for twelve hours. Set by the warden of `deploy/hostinger.yml` ([install.md](install.md#in-one-click-at-hostinger)). |
| `BROWSER_CDP_HOST`, `BROWSER_CDP_PORT`, `BROWSER_DOWNLOADS_DIR` | set by `compose/browser.yml` | Chrome's control port and its downloads folder. |
| `BROWSER_IMAGE` *(Compose)* | Google Chrome stable | The browser's image. Google builds Chrome for amd64 only: on arm64, a Chromium image such as `lscr.io/linuxserver/chromium:latest`. |
| `BROWSER_GATE` *(Compose)* | `login` | `tailnet`: the page is served to your Tailscale devices only, with no login of its own. |
| `BROWSER_DOMAIN`, `AUTH_DOMAIN`, `AUTH_COOKIE_DOMAIN` *(Compose)* | required with the login page | The page's name, its login page's, and the domain both are under. |
| `AUTH_EXTRA_DOMAIN` *(Compose)* | unset | A second domain, and its subdomains, put behind the same login page (e.g. dev servers); it must fit `AUTH_COOKIE_DOMAIN`. |
| `AUTH_SESSION_SECRET`, `AUTH_STORAGE_KEY`, `AUTH_JWT_SECRET` *(Compose)* | required with the login page | Three secrets of the login page (`openssl rand -hex 32` each). |
| `VPN_SERVICE_PROVIDER`, `VPN_TYPE` *(Compose)* | required with `compose/vpn.yml`, `wireguard` | Pages seen from another country: gluetun's name for your VPN provider, and `wireguard` or `openvpn`. |
| `WIREGUARD_PRIVATE_KEY`, `WIREGUARD_ADDRESSES`, `WIREGUARD_PRESHARED_KEY`, `OPENVPN_USER`, `OPENVPN_PASSWORD` *(Compose)* | unset | The credentials your VPN provider uses. |
| `VPN_CONTROL_KEY` | unset | A key for the VPN container's control server. Without it `browser_open` takes no country. |
| `VPN_CONTROL_URL`, `BROWSER_ABROAD_PROXY` | set by `compose/vpn.yml` | That control server, and the proxy port that leaves through the VPN. |
| `BROWSER_VPN_SITES`, `BROWSER_VPN_COUNTRY` | unset | Sites that refuse a server's address (comma-separated, with their subdomains), reached through the VPN from the normal window, in that country (gluetun's English name). Needs `compose/vpn.yml`. |
| `BROWSER_HOME_SITES` | unset | Sites that refuse a VPN's addresses too, reached through your home connection only. |
| `BROWSER_HOME_PROXY` | set by `compose/browser-home.yml` | The home connection: an HTTP proxy whose connections leave from home (`http://host:port`), yours if you run one. |
| `BROWSER_HOME_EXIT_NODE`, `BROWSER_HOME_TS_AUTHKEY`, `BROWSER_HOME_TS_HOSTNAME` *(Compose)* | unset, unset, `agent-browser` | With `compose/browser-home.yml`: the exit node at home (its `100.x.y.z` address), an auth key for the stack's own node, and that node's name. |
| `BROWSER_HOME_EXIT_NODE` | unset | The exit node's Tailscale address the home connection starts with; the app's exit settings take over once saved (`compose/browser-home.yml`). |
| `BROWSER_HOME_CONTROL_URL`, `BROWSER_HOME_CONTROL_KEY` *(key: secret)* | set by `compose/browser-home.yml`; the key unset | The control server beside `browser-home`, through which the app lists the tailnet's exit nodes and switches the exit node, and the key it answers to (`openssl rand -hex 32`). Without the key the exit node stays the variable's. |
| `BROWSER_SITES_DIR` | set by `compose/browser.yml` | Where the agent writes the filtering proxy's two site lists from the exits set in the app. |
| `BROWSER_HOME_FILTER_PROXY` | set by `compose/browser.yml` | Where the agent wakes the filtering proxy's home parent up once home answers. |
| `BROWSER_PASSWORD_FILL` | `true` | The Lineup app's **Fill from my passwords**: your phone's AutoFill types a login into the remote browser, on the site the sheet showed ([browser.md](browser.md#logins-from-your-phones-passwords)). |
| `BITWARDEN_ENABLED` | `false` | Logins filled from a dedicated Bitwarden or Vaultwarden vault ([browser.md](browser.md#logins-from-a-password-vault)). Needs the `bitwarden` extra. |
| `BITWARDEN_URL`, `BITWARDEN_EMAIL` | `https://vault.bitwarden.com`, unset | The server (`https://vault.bitwarden.eu`, or your Vaultwarden's address) and the dedicated account's email. |
| `BITWARDEN_CLIENT_ID`, `BITWARDEN_CLIENT_SECRET`, `BITWARDEN_PASSWORD` | unset | That account's personal API key and its master password, which decrypts the vault on the server. |
| `BITWARDEN_COLLECTION` | unset | Only the logins of this collection (its ID). |
| `ONEPASSWORD_ENABLED` | `false` | Logins filled from one dedicated 1Password vault ([browser.md](browser.md#logins-from-a-password-vault)). Needs the `onepassword` extra. |
| `ONEPASSWORD_TOKEN`, `ONEPASSWORD_VAULT` | unset | A service account token that reads that vault only, and the vault's ID. |

### Coding jobs and nightly review

[jobs.md](jobs.md), [review.md](review.md).

| Setting | Default | What it does |
|---|---|---|
| `JOBS_RUNNER` | `off` | `claude_code` (the coder container, on your Claude subscription) or `managed` (Anthropic Managed Agents, on the API). Jobs need a chat channel or `NTFY_URL`. |
| `CODER_URL`, `CODER_TOKEN` | set by `compose/coder.yml`, unset | `claude_code`: where the coder is, and the secret both share. |
| `JOBS_ENGINE` | `claude` | `claude_code`: who codes in the coder, `claude` (Claude Code on your Claude plan) or `codex` (Codex on your ChatGPT plan or an OpenAI API key). [jobs.md](jobs.md#codex-in-the-coder). |
| `JOBS_OPENAI_API_KEY` *(Compose)* | unset | `JOBS_ENGINE=codex`: an OpenAI API key for Codex, given to the coder only; unset, the ChatGPT sign-in. |
| `JOBS_GITHUB_TOKEN` | unset | The coder's GitHub token: its scope is what a job can touch. |
| `JOBS_GIT_NAME`, `JOBS_GIT_EMAIL` | unset | The identity of the coder's commits. |
| `JOBS_MODEL_SIMPLE`, `JOBS_MODEL_NORMAL`, `JOBS_MODEL_COMPLEX` | `claude-sonnet-5-5`, `claude-opus-5-5`, `claude-fable-5-1` | `claude_code`: the coder's model by complexity; with `JOBS_ENGINE=codex`, a Claude model means Codex's own default. |
| `JOBS_PROGRESS_UPDATES` | `false` | You hear of a job only when it ends or waits for your answer; `true` adds a ⏳ line about each quarter of its estimate. |
| `CODER_MAX_BUDGET_USD`, `CODER_RC_NAME`, `CODER_SYNC_REPOS` *(Compose)* | `15`, `Home agent code`, `false` | `claude_code`: runaway guard per job; Remote Control's name and whether repositories are kept cloned. |
| `CODER_SESSIONS_WATCH`, `CODER_SESSIONS_POLL_SECONDS` | `true`, `60` | `claude_code`: news of every Claude Code session of the coder (one finished, one asks something), and how often they are looked at. |
| `CODER_JOBS_REMOTE_CONTROL`, `CODER_MAX_TURNS` *(Compose)* | `false`, `6` | `claude_code`: each job also shown in the Claude app (needs Remote Control's full login); how many turns run at once, the next ones waiting. |
| `CODER_IDLE_HOURS`, `CODER_CACHE_MAX_GB`, `CODER_RETENTION_DAYS` *(Compose)* | `48`, `5`, `7` | `claude_code`: the coder's disk cleanup: a job or clone idle this long loses what it can rebuild, the package caches past this size are emptied, the clones' pushed worktrees and branches go after this many days. |
| `CODER_RELAY_MODEL` *(Compose)* | `claude-sonnet-5-5` | `claude_code`: the model of the short turn that passes your answer to a session. |
| `JOBS_AGENT_ID`, `JOBS_ENVIRONMENT_ID`, `JOBS_VAULT_ID` | unset | `managed`: written by `scripts/jobs_setup.py`. |
| `JOBS_BUDGET_USD`, `JOBS_MAX_ITERATIONS`, `JOBS_WORKSPACE` | `10`, `5`, `default` | `managed`: the spend cap per job, the grader's rounds, the Anthropic workspace. |
| `REVIEW_REPO` | unset | Your own private copy of this repository, `owner/repo`. Unset: no review. |
| `REVIEW_AT`, `REVIEW_ALLOW_PUBLIC` | `05:30`, `false` | When the day before is reviewed; whether a repository that is not private may receive the journal. |
| `REVIEW_LESSONS_REPO`, `REVIEW_LESSONS_PATH` | unset (the notes on the server), `knowledge` | Where the review's lessons are curated into notes (`curation` extra). |

### Outdoor

[outdoor.md](outdoor.md).

| Setting | Default | What it does |
|---|---|---|
| `OUTDOOR_ACTIVITIES` | none | e.g. `surf,wingfoil,cycling`; names or aliases from `activities.py`. |
| `WIND_SPOTS`, `SURF_SPOTS` | `[]` | Spots for wind sports and surf (JSON). |
| `WIND_MODEL` | `best_match` | Open-Meteo's model for wind forecasts. |
| `RIDEXP_ENABLED` | `false` | Wind, waves and harbour tides at the spots from RideXP instead of Open-Meteo ([outdoor.md](outdoor.md#ridexp-optional)); a spot may name its RideXP spot in `ridexp_id`. |
| `HOME_MOVES` | `[]` | Where home is from a given day, when you move (JSON). |
| `LIVE_WIND_SOURCES`, `LIVE_WIND_RADIUS_KM` | none, `20` | Wind measured now near the spots: any of `openwindmap`, `metar`, `meteofrance`. |
| `METEOFRANCE_APPLICATION_ID` | unset | The free id `meteofrance` needs. |
| `ACTIVITY_ALERTS` | none | Activities you are told about when a good window is coming. They need a chat or `NTFY_URL`. |
| `ACTIVITY_ALERTS_LEAD_HOURS`, `ACTIVITY_ALERTS_QUIET_START`, `ACTIVITY_ALERTS_QUIET_END` | `24`, `22`, `8` | How early at most, and the silent hours. |
| `OPEN_METEO_TIMEOUT_SECONDS` | `10` | How long a forecast request may take. |
