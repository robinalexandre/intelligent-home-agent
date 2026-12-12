# Hub API

The contract between the **Lineup** app (iPhone and Mac) and this agent: what the app may
rely on. The operator's guide is [hub.md](hub.md). The API, its settings and its modules
are named "hub" (`/hub/v1`, `HUB_*`, `hub*.py`, the `hub://` links).

The sections keep the numbers of the app's full contract, so a section this server does
not serve yet is missing here rather than renumbered. Served today: §1 (basics), §2
(devices, pairing and the optional features), §3 (the `space` field and `/settings`), §4 (freshness, for the
notes repository), §6 (reminders, handoffs and assistant tasks; signed runs with
`HUB_SIGNING`),
§9.1, §9.3 and §9.4 (guides, workout logs, timers and images, with `GUIDES_ENABLED`),
§9.2 and the meal photos of §9.4 (the food journal, with `MEALS_ENABLED`),
§9.5 (requests to the assistant), §7 (dev activity, with `HUB_DEV`), §10 (the copy of the
notes repository, and its GitHub webhook), §11 (push notifications), §14 (the knowledge
base),
§16 (the home sentinel), §17 (standing approvals), §18 (follow-ups), §20 (the chat), §21
(the portrait), §22 (the dreams) and §24 (the server's updates).
A route of the full contract that is not listed in §13 answers `404 not_found`, which the
app reads as "not set up on this server".

## 1. Basics

- **Base URL**: `<PUBLIC_URL>/hub/v1`. Every route answers `404` while `HUB_ENABLED` is
  off.
- **Format**: JSON, UTF-8, `Content-Type: application/json`. Request bodies may be sent
  with `Content-Encoding: gzip`.
- **Times**: instants are ISO 8601 UTC with a `Z` (`2026-11-26T14:32:05Z`). Local days
  are `YYYY-MM-DD`, local times `HH:MM`. A time zone is an IANA name (`Europe/Paris`).
- **Headers on every response**: `Cache-Control: no-store`, `Referrer-Policy:
  no-referrer`, `X-Robots-Tag: noindex, nofollow, noarchive`, `X-Frame-Options: DENY`,
  `X-Content-Type-Options: nosniff` and a `Content-Security-Policy` that allows nothing.
- **Language**: `detail` messages are in the caller's language when it asks for one
  (`?lang=`, else `Accept-Language`: `en`, `fr`, `es`, `zh`), else English. The errors of
  the screens that show the server's words (Features §2.5 and §2.8, Accounts §28, followed
  repositories §29) are in all four (`src/lineup_agent/hub_messages.py`); another one may
  stay English. The app still maps `code` to its own words where it has them.
- **Text fields** (names, titles): whitespace is folded to single spaces and control or
  format characters (NUL, bidi overrides, zero-width spaces) are dropped; the zero-width
  joiner is kept, and tag characters only inside a subdivision flag.
- A body holding `NaN`, `Infinity`, a number out of a double's range or a lone surrogate
  escape (`"\ud800"`) is malformed JSON (`400`).
- The routes are not listed in the OpenAPI schema.

### 1.1 Errors

Every error is `{"detail": string, "code": string, "field"?: string}`.

| Status | `code` | When |
|---|---|---|
| 400 | `bad_request` | Malformed JSON, unknown query value |
| 401 | `unauthorized` | Missing, unknown or revoked token |
| 403 | `forbidden` | The token's kind may not call this route (§2.1), a passkey route called by a native app, or a passkey ceremony from another address than the hub's (§2.7) |
| 403 | `passkey_required` | The position history from a browser without a live step-up token (§2.7) |
| 403 | `no_passkey` | The position history from a browser that has no passkey (§2.7) |
| 403 | `untrusted_pairing` | The position history from a native app paired with a browser's code (§2.7) |
| 404 | `not_found` | Unknown route or id, or the feature is not configured or turned off (§2.5) |
| 409 | `not_set_up` | A feature the app cannot turn on: `missing` says what to do on the server (§2.5); an update on a server updated by hand (§24) |
| 409 | `not_available` | A feature's settings that need a part of the server's image it lacks, or a restart asked of a server nothing starts again (§2.8); and the Accounts' cases (§28) |
| 409 | `not_latest`, `busy` | An update of another release than the newest found, or while one is under way (§24) |
| 409 | `enrollment_closed` | A passkey enrolled outside the minutes after pairing, or a second one (§2.7) |
| 409 | `challenge_expired` | A passkey answer with no live challenge: expired, already used, or never asked (§2.7) |
| 409 | `no_passkey` | Passkey check options asked by a browser with no passkey for this address (§2.7) |
| 409 | `needs_domain`, `needs_https` | A passkey ceremony on a hub reached by an IP address, or over plain http (§2.7) |
| 409 | `ambiguous_note` | The hub would sign a handoff whose front matter a computer could read otherwise than the apps: a field twice, a line starting with `---` that is not exactly `---`, or a signed field whose spaces differ (§6). Fixed on a computer |
| 409 | `remote_off`, `no_runner`, `computer_off`, `no_repo` | A message or a new session for a computer turned off in the app, without a runner, turned off on its side, or offering no folder (§8.4) |
| 409 | `finished`, `answered`, `expired`, `canceled`, `not_queued`, `not_yours` | A remote command or prompt that already ended, or a runner's claim or report on a command another run holds (§8.4) |
| 412 | `changed_elsewhere` | `If-Match` does not match. The body also carries `current` (the item as it is now) |
| 413 | `too_large` | Body over the route's limit |
| 422 | `invalid` | Validation. `field` names the field when there is one |
| 428 | `precondition_required` | A route that only takes a write made against the version shown got no `If-Match` (`POST /handoffs/{id}/launch`) |
| 429 | `rate_limited` | Pairing attempts, passkey checks (§2.7), a feature's settings and their tests (§2.8), with `Retry-After` |
| 500 | `internal` | An error the server did not plan for (logged on the server) |
| 502 | `upstream` | GitHub or another service did not answer |
| 503 | `disabled` | A feature that needs a setting which is not set (push notifications) |

### 1.2 Conditional requests

- Every `GET` that returns JSON carries a weak `ETag` (a hash of the body). The client
  keeps it with its cached copy and sends `If-None-Match`; an unchanged resource answers
  `304` with no body.
- An item stored in the notes repository carries `rev`: the git blob sha of its file. A
  write on it sends `If-Match: "<rev>"`; a mismatch answers `412` with `current`.

### 1.3 Idempotent creation

A `POST` that creates something accepts `Idempotency-Key: <uuid>`. The server keeps the
key and its response for 24 hours and replays the response on a repeat.

- Keys are scoped to the calling device and are 1 to 100 letters, digits or `. _ : -`
  (else `400`). A replay carries `Idempotent-Replayed: true`.
- Only successful answers are kept: a retry after a `4xx` runs again.
- A repeat sent while the first request still runs waits for it, then gets its answer.
- A key already used on another route or method, or with another body, answers `422
  invalid` with `field: "Idempotency-Key"`.
- `POST /pairing-codes` ignores the header: a replay would need the code kept in clear,
  and minting twice is harmless.

### 1.5 Limits

Request bodies are at most 32 KiB, as sent and once inflated.

## 2. Authentication

### 2.1 Tokens

One bearer token per device: `Authorization: Bearer hub_<43 url-safe characters>`.

- The server stores only `sha256(token)` (in `HUB_DIR/hub.sqlite`, readable by the
  agent's user only) and compares in constant time. The token is shown once, in the
  pairing response.
- A token has a **kind**: `app` (the Lineup app, every route), `uploader` (a computer's
  hook that uploads coding sessions; only `GET /devices/me` today) or `runner` (a
  computer's session runner, §8.4: its own computer's queue under
  `/sessions/remote/runner/` and `GET /devices/me`, nothing else). An older app may list a
  `runner` device in `GET /devices`: it shows an unknown kind as it shows an uploader.
- `AGENT_API_TOKEN` is accepted on `POST /pairing-codes` only.
- Each authenticated request updates `last_seen_at` (at most once a minute).

### 2.2 Pairing

| Method + path | Auth | Request | Response |
|---|---|---|---|
| `POST /pairing-codes` | `AGENT_API_TOKEN` bearer, or an `app` device | `{"kind": "app" \| "uploader" \| "runner", "name"?: string}` (the assistant's pairing tool mints `app` and `uploader` codes only) | `201 {"code": string, "expires_at": instant, "pair_url": "hub://pair?host=<host>&code=<code>", "trusted": bool}` |
| `POST /devices/pair` | none (rate limited: 5 codes tried per minute per address; each live code locked after 100 000 wrong codes from anyone) | `{"code": string, "name"?: string (1-60), "platform": "ios" \| "macos" \| "windows" \| "linux", "machine"?: string \| null, "app_version"?: string, "client"?: "web" \| "native"}` | `201 {"device": Device, "token": string}` |

- A code is 10 characters from an unambiguous alphabet, valid 10 minutes, usable once.
  Only its hash is stored. A wrong, used or expired code answers `404`. It may be typed
  in lower case, with spaces or dashes.
- The address the limit counts is the caller's, from `X-Forwarded-For` when the reverse
  proxy is trusted (`FORWARDED_ALLOW_IPS`, [hub.md](hub.md)); an IPv6 caller is counted by
  its /64. Every code tried spends its address's budget; a `422`, or a `429` from that
  budget, spends nothing.
- Each wrong code counts one failure against every live code, since it cannot say which
  one it aimed at; a code with 100 000 failures is locked (`404`, as a wrong one).
- Without a `name`, the device takes the one given with the code, else its platform's
  ("iPhone", "Mac", "Windows PC", "Linux").
- The first device is paired with a code minted with `AGENT_API_TOKEN`, or by the agent's
  tool `send_hub_pairing_link`, whose `hub://pair` link the code writes under the reply,
  out of the model's sight ([hub.md](hub.md#pairing-the-first-device)). Later devices are
  paired from an already paired one.
- `machine` is the computer's sync name (`mac`, `work-laptop`). It is `null` on an
  iPhone, which counts as `iphone` wherever a note names the machine it is from or for.
- A device paired from a browser is a **web** device (`client: "web"`): the web app says
  so, and a request carrying `Origin` or the Fetch metadata headers (`Sec-Fetch-Mode`,
  `Sec-Fetch-Site`), which every browser sends and no script can leave out, is one
  whatever its body says. Anything else is `native`. A web device reads past positions
  only after a passkey check (§2.7).
- A code is **trusted** when the agent minted it, or an `app` device that is native and
  itself paired with a trusted code; a browser's code never is. The device a code pairs
  inherits it (`trusted`). Only a trusted device reads past positions, and only a trusted
  web device may enroll a passkey: a stolen web session cannot pair a native app, or a
  browser of its own, to read them (§2.7).

### 2.3 Devices

| Method + path | Request | Response |
|---|---|---|
| `GET /devices` | | `{"devices": [Device]}`: live devices, last seen first, then those unpaired in the last 30 days |
| `GET /devices/me` | | `{"device": Device}` |
| `PATCH /devices/me` | `{"name"?, "machine"?, "app_version"?}` | `{"device": Device}` |
| `DELETE /devices/{id}?cascade=true` | | `204`. Sets `revoked_at`; the token stops working at once, and so do the pairing codes the device minted that are not used yet. With `cascade=true`, the devices it paired (`paired_by`) are revoked too, and the ones those paired. Deleting oneself unpairs |

```json
Device = {
  "id": "d_3f9a1c2b",
  "name": "Sam's iPhone",
  "kind": "app",
  "platform": "ios",
  "machine": null,
  "app_version": "1.0 (12)",
  "created_at": "2026-11-26T09:00:00Z",
  "last_seen_at": "2026-11-26T14:32:00Z",
  "revoked_at": null,
  "paired_by": "agent",
  "push": {"registered": true, "environment": "production"},
  "client": "native",
  "trusted": true,
  "passkeys": 0,
  "is_me": true
}
```

`paired_by` is the id of the device that minted the code this one paired with, or
`agent` (a code from `AGENT_API_TOKEN` or the pairing tool). `client`, `trusted` and
`passkeys` (how many it enrolled): §2.2 and §2.7. Revoking a device deletes its passkeys.

### 2.4 About the hub

`GET /about`, with or without a token (the app calls it before pairing):

```json
{"assistant_name": "Nova", "languages": ["en", "fr", "es", "zh"], "features": ["devices", "push", "settings"], "api_level": 1, "version": "1.4.0"}
```

- `api_level`: what the app may rely on beyond `features` ([compat.md](compat.md#api-levels)).
  Absent on a server of 1.3.0 or before: read it as 0.
- `version`: the server's release, only when the call carries an `app` token: a stranger
  cannot tell which release runs there. Absent on 1.3.0 and before.
- `languages`: the server's `LANGUAGE` first, then the others it speaks.
- `features`: the resources this hub serves, so the app offers only those screens. A
  route of a feature not listed answers `404 not_found`. `devices`, `settings` and
  `overview` (§5, built from what the others serve) are always there; every other name
  is an optional feature (§2.5), listed while the server runs it and the user did not
  turn it off. Today: `push` with `HUB_PUSH` on,
  `reminders`, `handoffs` and `tasks` (§6) with a notes repository, `requests` (§9.5)
  with a chat the assistant answers in (the app's own, `HUB_CHAT`, on by default;
  Telegram or WhatsApp), `jobs` (a handoff sent to a coding job, §6.2) with coding jobs on, `kb`
  and `knowledge` (§14, the native and the web app's names for it) with `KB_URL` and
  kb's token, `guides` (§9.1) with `GUIDES_ENABLED`, `meals` (§9.2) with
  `MEALS_ENABLED`, `location` (§15) with `LOCATION_ENABLED`, `handoff_signing` (signed
  run notes, §6.2) with `HUB_SIGNING` and a notes repository, `sessions` (§8) and
  `sessions_remote` (talking to a session from the app, §8.4) with `HUB_SESSIONS`,
  `dev_to_session` (a PR's or a run's failure sent to its session, §8.5) with both
  `HUB_SESSIONS` and the dev activity, `dev` (§7) with `HUB_DEV` and a notes repository,
  `dev_pr_files` (a GitHub PR's changed files, §7.1), `dev_pr_actions` (its conversation
  and its actions, §7.4) and `dev_deployments` (deployments waiting for a review, §7.5) with
  `dev` and the server's GitHub token, `chat` (§20) with
  `HUB_CHAT` (on by default), `portrait` (§21) with a memory or foresight, `dreams`
  (§22) while the night dreams run, `autonomy` (§17), `followups` (§18) and
  `sentinel` (§16) when the server runs them, `mail_folders` (§23) and `mail_automations`
  (§25, the Mails screen: standing approvals on and a mailbox with write access; off
  whenever `autonomy` is), `mail_send` (§27) with `MAIL_SEND` and a mailbox that can send,
  `accounts` (§28, with `ACCOUNTS_IN_APP`, on by default), and `main_channels` (§20.8)
  whenever the
  hub runs (no switch: the setting is only shown with at least two chats set up).
- The app reads it again when it comes to the foreground, after it switches a feature,
  and on a silent push whose `changed` holds `features` (§11.2).
- `relay_hub`: with `HUB_PUSH=relay`, once the hub is registered with the relay, its id
  there (`h_…`, §11.4), and only when the call carries an `app` token. Not a secret, but
  the app shows only the relayed pushes that carry it, so it keeps the id only from an
  answer to its own token over https. Absent otherwise.
- Nothing else: no device, no setting, nothing about the user but the assistant's name.
- Older and newer apps read the same answer: an app skips a field it does not know, and
  checks `api_level` or `features` before calling what they bring ([compat.md](compat.md)).

### 2.5 Optional features

The user may turn an optional feature off in the app (Settings > Features) and on again
later. Off, it leaves `GET /about`, its routes answer `404 not_found` and the app hides
every screen, tab, card, widget, shortcut and notification action of it; its data stays
where it is, so turning it on again brings everything back.

| Method + path | Request | Response |
|---|---|---|
| `GET /features` | | `{"features": [FeatureState], "restart": {"available": bool, "needed": bool}}`, in the order of the list below |
| `PUT /features/{name}` | `{"on": bool}` | `{"feature": FeatureState}` |

`restart` (API level 5): `needed` when a switch or a setting waits for the server's next
start, `available` when `POST /restart` (§2.8) may start it again; the app then offers a
**Restart** button. Absent from an older hub.

```json
FeatureState = {
  "configure": null,
  "not_in_app": null,
  "name": "meals",
  "label": "Food journal",
  "setting": "MEALS_ENABLED",
  "on": true,
  "default": true,
  "served": true,
  "switchable": true,
  "missing": null,
  "restart_needed": false,
  "set_in": "app",
  "description": "Meals noted with a photo or a few words, and the day's totals.",
  "group": "health_outdoors",
  "group_label": "Health, sport, outdoors",
  "doc": "meals.md"
}
```

- `label`, `missing`, `description` and `group_label` are in the language of `?lang=`
  (`en`, `fr`), else the first of `Accept-Language` the server speaks, else its `LANGUAGE`.
- `description`: what it does, in one short line of its own. `group` and `group_label`: the
  group of the setup it belongs to (one of the ten of §2.6, `feature_groups.py`), so the app
  lists the features as the setup does; `doc`: its page under `docs/`. All four may be
  absent or `null` from a hub that predates them: the app then lists the feature under no
  group and without a line.
- `set_in`: where the user turns it on and off once it is set up. `app`: this list, when
  `switchable`. `device`: on each device, in the app's notification settings (`push`).
  `server`: only in the server's `.env` (`handoff_signing`: a signed note runs on the
  user's computers by itself, so a lost phone must never turn it on). A hub of 1.5.0 before
  API level 5 also said `server` for what the setup offers besides (`telegram`, `ntfy`,
  `voice_messages`, `icloud`, `drives`, `pictures`, `home_devices`, `home_assistant`,
  `outdoor`, `place_names`, `departure_check`, `hosting`, `connectors`, `web_pages`,
  `investigations`); from level 5 they are switched here and set up from their sheet
  (§2.8). A hub that predates the field is read as `device` for `push` and `app`
  otherwise. None of these is ever in `GET /about`: no screen of the app depends on them.
- `configure` (API level 5): the feature has a Configure sheet (§2.8), else `null`:
  `{"what": "A bot from @BotFather and your chat ID.", "configured": bool, "available":
  bool, "test": bool, "applies": "live" | "restart"}`. `what` says what it needs in one
  short line, for the row; `configured`, whether that is there (`.env` or the sheet);
  `available`, false when the server's image lacks the part it needs (`not_in_app` then
  says which); `test`, whether `POST /features/{name}/test` checks the connection;
  `applies`, whether a change applies at once or at the next start.
- `not_in_app` (API level 5): why the app cannot turn it on, when neither a switch nor a
  sheet can (`handoff_signing`; `kb`, `jobs`, `browser` and `whatsapp`, containers added on
  the server), else `null`.
- How the app reads one, in this order: `set_in` `device`, a button to the notification
  settings; `configure` set and `available`, a switch and a **Configure** action: off and
  not `configured`, the switch opens the sheet, saved it turns the feature on (`PUT
  /features/{name}`), and the row says `configure.what`; `missing` set, it is still to
  connect (say `missing`, or `not_in_app` when set, link `doc`); `switchable`, a switch on
  `on`; otherwise its state, on or off, without a switch (a hub may serve a feature and
  still not let the app switch it). A feature served is never shown as one to set up.
- `on`: the user's choice, else the setting (`default`, what `.env` says). `served`: in
  `GET /about` now.
- `switchable`: the app may turn it on and off without a new secret. A feature whose
  setting is a plain on/off (`MEALS_ENABLED`, `GUIDES_ENABLED`, `STANDING_APPROVALS`,
  `FOLLOW_UPS`, `SENTINEL`, `HUB_SESSIONS`, `HUB_DEV`) is switchable when the rest of what it needs is set; one that
  needs a service or a secret (`NOTES_REPO`, `KB_URL`, a chat, coding jobs) is switchable
  once the server runs it, to hide it and show it again. Otherwise `missing` says what to
  do on the server, and `PUT` answers `409 not_set_up` with that sentence in `missing`.
  `push` is set on each device (§11.1) and `handoff_signing` (`HUB_SIGNING`) only in the
  server's `.env`: `PUT` answers `400`, and `features.json` does not change them.
- `restart_needed`: the change is kept, but part of it waits for the server's next
  start. Turned on, a feature the server did not start shows at once where it can (the
  guides and the meals start for the app; the assistant's own tools for them come with
  the next start), else at the next start. Turned off, it is hidden at once; standing
  approvals stop applying at once, and what the assistant does with the others (its
  tools, its watch) stops at the next start.
- The assistant's own features are listed too, never in `GET /about` but `dreams`, which
  has a screen (§22) and is listed there while it runs: `dreams`, `foresight`
  (`DREAMS_ENABLED`, `FORESIGHT_ENABLED`), `mail_realtime` (`MAIL_REALTIME`, new mail
  told as it arrives), `memory_notes` (`MEMORY_NOTES`, the memory on the knowledge map),
  `workouts`
  (Withings), `investments` (Trade Republic), `car`, `cameras`, `router`, `leaving_home`
  and `leaving_home_wifi` (the departure check started by the home zone or the Wi-Fi,
  `DEPARTURE_ON_LEAVING_HOME`, `DEPARTURE_WIFI_MINUTES`), `voice_replies` (ElevenLabs),
  `browser` and `whatsapp`. For them `served` says whether the server runs it now, and
  every switch applies at its next start (`restart_needed`). One with a plain on/off is
  switchable when the rest is set; another is switchable once `.env` sets it up, and
  turning it off blanks its setting at startup (`CAR_PROVIDER`, `ELEVENLABS_API_KEY`...)
  until it is turned on again.
- `whatsapp` (`WAHA_URL`) and `browser` need a service next to the agent. Where a warden
  runs them (`deploy/hostinger.yml`, `SERVICE_SWITCHES_DIR`), they are `switchable` as
  soon as the server's image can run them: `PUT` asks the warden to turn the service on
  or off, answers `on` as asked with `restart_needed: true`, and the agent starts again by
  itself within seconds with the settings the warden wrote (`served` then follows).
  Elsewhere they behave as the other assistant features above.
- The choices are kept in `HUB_DIR/features.json` (mode 600) and win over `.env` at
  startup too: `.env` stays the default for a feature the app never switched.

Two routes go with those two features, for the app's Settings > Features:

| Method + path | Request | Response |
|---|---|---|
| `GET /whatsapp/link` | | `{"state": "linked" \| "scan" \| "starting" \| "failed", "qr": "data:image/png;base64,…" \| null, "chat": bool}`; `404` while WhatsApp is off, `503` while WAHA does not answer |
| `POST /browser/door` | `{}` | `{"link": "https://<server>:8443/browser-door/open?code=…", "expires_in": 600}`; `404` where the browser's page has a login of its own |

- `GET /whatsapp/link` starts WAHA's session when it is not running and gives its QR code
  while `state` is `scan`: scanned from WhatsApp > Linked devices, it links the number.
  Read it again every few seconds until `linked`. `chat`: the agent talks in WhatsApp
  (`WHATSAPP_CHAT_ID` set; on the warden's deploy it learns the number once linked).
- `POST /browser/door`'s link opens the remote browser's page once, within ten minutes,
  for the browser that opens it (a cookie of twelve hours); open it at once.
- `PUT` needs an `app` token; each change is logged with the device that made it, and
  sends the other devices a silent refresh with `changed: ["features"]`.

**Adding a feature.** Every optional feature the app checks for is one `Feature` in
`FEATURES` (`src/lineup_agent/hub_features.py`), and its module adds its name
to `app.state.hub_features` once it runs:

```text
Feature(
    "meals",                                  # its name in GET /about
    "MEALS_ENABLED",                          # the setting that turns it on
    {"en": "Food journal", "fr": "Journal alimentaire"},  # its name for the user
    _wizard("Needs MEALS_ENABLED", "Il faut MEALS_ENABLED"),  # what to do on the server
    paths=("/meals", "/meal-photos"),         # its routes, 404 while it is off
    requires=None,                            # what else a boolean setting needs, if any
),
```

A feature of the assistant alone sets `runs=lambda s: ...` (whether it runs with these
settings) instead of `paths`, and, when its setting is not a plain on/off, `off={...}`
(the settings that turn it off at startup).

A name no `Feature` claims is still listed as it runs, but the user cannot turn it off:
register it. `tests/test_hub_features.py` checks that every route of a feature's module
belongs to it.

### 2.6 Still to connect

The setup (its page, or `scripts/setup.py`) offers everything Lineup does in ten groups
(`src/lineup_agent/feature_groups.py`). What needs no secret is turned on at once; what
needs an account, a key or a login (mail, a calendar, a drive, a Telegram bot...) never
holds the setup up: it is kept in `WANTED_FEATURES` as chosen but not connected, and this
route lists it until it is connected, so the app can say "3 things to connect".

| Method + path | Request | Response |
|---|---|---|
| `GET /to-connect` | | `{"count": int, "items": [ToConnect]}`, in the groups' order |

```json
ToConnect = {
  "key": "mail",
  "label": "Mail, new mail and follow-ups",
  "group": "mail_calendar",
  "group_label": "Mail and calendar",
  "wizard": "mail",
  "doc": "mail-calendar.md"
}
```

- An item leaves the list once one of the settings it comes with is set (`MAIL_ACCOUNTS`
  for `mail`, `CALDAV_URL` for `calendar`...), read in `.env` as the server started; a
  feature the user turned off in the app (§2.5) is not one to connect again. Nothing else
  changes `WANTED_FEATURES`; the wizard drops what is connected when it runs again.
- `label` and `group_label` follow the language rules of §2.5.
- `wizard`: the entry of the wizard's menu that connects it (`sudo lineup setup
  --terminal`, then **add**, on a server of [install.md](install.md); `python3
  scripts/setup.py` elsewhere); the wizard picks every item still to connect by default.
  `doc`: its page under `docs/`.
- Needs an `app` token. A hub that predates the route answers `404`: show nothing.

### 2.7 Passkeys of the web app

`src/lineup_agent/hub_passkeys.py`. The native app opens « Mes positions » (§15) behind the
device owner's lock (Face ID, Touch ID or the passcode), which the server cannot see and
does not need to. A browser has no such lock, so a **web** device (§2.2) reads past
positions only with a step-up token from a passkey check (WebAuthn, user verification
required) made on that device less than 5 minutes before. It needs the `hub` extra
(py_webauthn); without it the routes answer `503 disabled` and the history stays in the
native app.

| Method + path | Who | Request | Response |
|---|---|---|---|
| `GET /passkeys/me` | any `app` device | | `{"client", "trusted", "available": bool, "reason": null \| "needs_domain" \| "unavailable", "rp_id": string \| null, "enroll_until": instant \| null, "passkeys": [Passkey], "step_up": bool}`: what this device can do here; `step_up` says whether the `X-Hub-Step-Up` sent is live |
| `POST /passkeys/registration-options` | a web device in its window | | `{"options": PublicKeyCredentialCreationOptionsJSON, "expires_at"}` |
| `POST /passkeys` | the same | `{"credential": RegistrationResponseJSON}` | `201 {"passkey": Passkey}`; the window closes |
| `DELETE /passkeys/enrollment` | any `app` device | | `204`: its window closes now (the person went on without a passkey) |
| `POST /passkeys/assertion-options` | a web device with a passkey | | `{"options": PublicKeyCredentialRequestOptionsJSON, "expires_at"}`; `409 no_passkey` without one for this address |
| `POST /passkeys/step-up` | the same | `{"credential": AuthenticationResponseJSON}` | `{"step_up": "su_…", "expires_at"}`; 10 checks a minute per device, then `429` |
| `GET /passkeys` | any `app` device | | `{"passkeys": [Passkey]}`: every live device's, newest first, for the list in Settings |
| `DELETE /passkeys/{id}` | any `app` device | | `204`; that device's step-up tokens stop at once |

```json
Passkey = {"id": "pk_3f9a1c2b4d5e6f70", "device": "d_3f9a1c2b", "device_name": "Laptop",
           "rp_id": "lineup.example.com", "backed_up": true,
           "created_at": "2026-11-26T09:01:00Z", "last_used_at": "2026-11-26T18:00:00Z" | null}
```

- **Enrollment** only in the 10 minutes after pairing, from a trusted code (§2.2), one
  passkey per pairing: `enroll_until` is that window, `409 enrollment_closed` outside it.
  Never from a session later on, so a stolen web token cannot enroll its own passkey; to
  enroll later, pair the browser again with a code from the assistant or a trusted iPhone
  or Mac, which is the approval of an already trusted device.
- **The ceremony**: a 32-byte challenge per device and ceremony, valid 2 minutes, spent by
  the first answer whatever it holds (a replay finds `409 challenge_expired`). The browser's
  `Origin` must be the hub's address (its `Host`, or `PUBLIC_URL`; else `403 forbidden`);
  the rpId is that host name, which must be a domain (`409 needs_domain` for an IP address:
  WebAuthn refuses one) and served over https (`409 needs_https`, `localhost` aside).
  py_webauthn checks the origin and the rpId hash the authenticator signed, the challenge,
  user verification, the signature with the public key kept, and that the signature counter
  went up (when the authenticator keeps one); any failure is `422 invalid` with `field:
  "credential"`, its reason logged on the server.
- **The step-up token**: `su_` and 43 url-safe characters, sent as `X-Hub-Step-Up`, good 5
  minutes for the device it was given to only, kept by its hash in the server's memory (a
  restart asks for a new check); the web app keeps it in the tab's memory, never in storage.
- **What it unlocks**: `GET /location/history` (§15). From a web device without a live
  token it answers `403 passkey_required` (`no_passkey` when it has none); from a native
  device paired with an untrusted code, `403 untrusted_pairing`. `PUT /location` and `POST
  /location/transitions` answer such a device only what it sent, never the kept position
  and transitions. A trusted native app is unchanged: its own lock applies.
- **The chat (§20)**: a message, a choice answered, an approval in the app's thread or a
  request to the assistant (§9.5) sent by a device without the right (a browser without a
  live step-up, a device paired with an untrusted code) is answered with the location
  tools refusing (`get_my_location`, `get_my_location_history`: "unlock your positions in
  Places"); `hub_passkeys.as_device` sets it for the whole turn, through the chat's queue.
  A reply said after a location tool, or by a task a zone crossing started, carries
  `"positions": true`; such a device gets its text replaced by a line saying so, with no
  files, transcript or card, in `GET /chat/messages`, the event stream (checked at each
  event, so a step-up that runs out hides what follows) and the thread's progress line.
  The web app sends its live step-up token on every call, so an unlocked browser reads
  and asks as the phone does. WhatsApp, Telegram and the Apple app are unchanged.
- **Kept**: the public key, credential id, signature counter, rpId and origin of each
  passkey, in `HUB_DIR/hub.sqlite` (mode 600), bound to its device: revoking the device
  deletes them (§2.3), and a passkey cannot answer for another device.
- **Devices paired before passkeys** keep their rights: no trust was recorded then, so
  every one of them, and every code not yet spent, counts as trusted, whoever minted it.
  One whose `app_version` starts with `web ` becomes a web device: it keeps everything but
  the history (and positions in the chat), and has no enrollment window, so it makes a
  passkey only once paired again.

### 2.8 A feature's settings

API level 5. Everything the setup offers is turned on and set from the app, with a key, a
token or an address where one is needed: each feature with settings has a **Configure**
sheet the server describes (`src/lineup_agent/feature_settings.py`, `CONFIGS`), so the app
draws it without knowing any feature by itself.

| Method + path | Request | Response |
|---|---|---|
| `GET /features/{name}/settings` | | `{"settings": Sheet}`; `404` for a feature with no sheet |
| `PUT /features/{name}/settings` | `{"values"?: {KEY: value}, "remove"?: [KEY]}` | `{"feature": FeatureState, "settings": Sheet}` |
| `POST /features/{name}/test` | `{"values"?: {KEY: value}}` | `{"ok": bool, "message": string}`; `404` for a feature with no test |
| `POST /restart` | `{}` | `202 {"restarting": true}`; `409 not_available` where nothing starts the server again |

```json
Sheet = {
  "name": "telegram",
  "what": "A bot from @BotFather and your chat ID.",
  "configured": false,
  "available": true,
  "test": true,
  "applies": "restart",
  "one_of": [],
  "fields": [
    {"key": "TELEGRAM_BOT_TOKEN", "kind": "secret", "label": "Bot token",
     "help": "From @BotFather in Telegram, after /newbot.", "required": true,
     "from": null, "set": false},
    {"key": "TELEGRAM_CHAT_IDS", "kind": "list", "item": "number", "label": "Your chat IDs",
     "help": "…", "required": true, "from": null, "value": [], "minimum": null,
     "maximum": null}
  ]
}
```

- **Kinds**: `text`, `url`, `number` (`minimum`, `maximum`), `choice` (`choices: [{value,
  label}]`), `toggle`, `secret`, `host` (a name or an address, no scheme), `list` (of
  `item`: `text`, `number` or `choice`), `objects` (a list of small forms: `fields`, each
  item named by `key_field`; a secret in an item reads `{"set": bool}`), `sign_in` (no
  value: a button to the app's screen `target`, `accounts`, where that sign-in is made;
  `set` says whether it is). `url` and `host` say `lan`: on the home network.
- **Values**: `value` is the setting as the server runs it, `.env` or the sheet; `from`
  says which (`app`, `server`, or `null` when unset). A `secret` never has a `value`, only
  `set`: no answer, log or error ever holds a secret. `label`, `help`, `what` and the
  choices' labels follow the language rules of §2.5.
- **Writing**: `values` sets, `remove` blanks (whatever `.env` says, as long as the sheet
  is kept); a key left out stays as it is, so a secret already set is never sent again. A
  `null` value blanks too. In an `objects` list, an item whose secret is left out keeps the
  one its namesake had. The whole change is checked before anything is kept: a key of
  another sheet, a value of the wrong kind, a required one blanked, or `one_of` all
  blanked answer `422 invalid` with `field` and a `detail` in the caller's language.
- **Addresses**: the server resolves every `url` and `host` it is given. Out on the
  internet (`lan` false) it must be `https` and resolve to public addresses only;
  on the home network (`lan`, Home Assistant, a Hue bridge, the router) `http` and private
  addresses (RFC 1918, unique local) are fine too, typed addresses included. Loopback,
  link-local (the cloud's metadata address), multicast and reserved addresses are never
  called, and a test connects to the addresses it checked, so a name cannot be rebound in
  between. A login in the address (`https://user:pw@…`) is refused. The check holds at
  runtime too: Home Assistant, ntfy, the connectors and the home devices whose address was
  set from the app are called through the same guarded client, which resolves and checks
  each address at every connection, so a name rebound after it was saved reaches nothing.
  Every `url` of a sheet goes through one helper for that (`feature_settings.transport_for`
  and `client_for`); a test fails for a new one without it. A camera of `CAMERAS_RTSP` must
  be `rtsp://` or `rtsps://` on the home network, checked when saved and again before each
  connection, and FFmpeg opens it with a protocol whitelist: no file, web page or list of
  other sources.
- **A secret stays with its address**: a key kept on the server is bound to where it was
  given for (`HA_TOKEN` to `HA_URL`, `NTFY_TOKEN` to `NTFY_URL`, `ROUTER_PASSWORD` to
  `ROUTER_URL`, `HUE_APP_KEY` to `HUE_BRIDGE_URL`, `HOSTING_API_TOKEN` to
  `HOSTING_PROVIDER`, a connector's `token` to its `url`). A change of that address without
  the secret again in the same request answers `422 invalid` on the secret's field ("The
  address changed: enter the key again for the new one"), on `PUT` and on the test alike:
  nothing is sent.
- **Applying**: `applies: "live"` (the pictures, your servers; and the switches of the web
  pages and the investigations) applies at once, for the next request. Anything else waits
  for the next start: `restart_needed` on the feature, `restart.needed` in `GET
  /features`. A feature set up this way is no longer `missing` and is ready to switch.
- **Test**: what the sheet holds, not saved yet, over what is kept: a cheap call with that
  key (Telegram's `getMe`, Home Assistant's `/api/`, the hosting provider's list of servers,
  the AI providers' list of models, ElevenLabs' user, an MCP server's `initialize`, a
  GitHub repository, a test notification for ntfy). `message` is the server's own sentence
  in the caller's language, never the service's answer.
- **Restart**: stops the agent as `docker stop` would; Docker starts it again (`restart:
  unless-stopped`). `available` only where the agent runs in Docker.
- **Limits**: an `app` token only, as for the switches and Accounts; 30 writes, 10 tests and
  2 restarts per device in a window (one minute, five for the restarts), then `429` with
  `Retry-After`. Each change is logged with the device and the names of the settings, never
  their values, and sends the other devices a silent refresh with `changed: ["features"]`.
- **Kept** in `HUB_DIR`, readable by the agent's user only: `server-settings.json` (what
  is no secret, in the hub's backup) and `server-secrets.json` (keys, tokens, passwords,
  and the lists holding one; left out of the backup, to be entered again). They win over
  `.env` at startup, so an install whose `.env` is its environment (Docker) or lives in a
  secret manager keeps it as the default. A value `.env` no longer allows is left out at
  startup, by name in the log.
- An app below level 5 sees none of this and switches what it did; an app of level 5 on an
  older hub finds no `configure` and shows no Configure action.

### 2.9 Adding a part to the server

API level 6, with `server_bricks` in `GET /about`. Some features need more than settings: a
container next to the agent (the knowledge base, WhatsApp's gateway) or an optional part of
the agent's image (speech recognition, the cameras' video, iCloud, Trade Republic). On a
server installed by `deploy/install.sh`, root's supervisor (`deploy/supervisor.py`) adds
them, from a closed list, once the owner confirmed in the app; the agent only asks
([install.md](install.md#adding-a-part-from-the-app) says how, and why it is safe).

| Method + path | Request | Response |
|---|---|---|
| `GET /server/bricks` | | `{"mode", "available", "items": [Part], "job": Job \| null, "busy", "manual"}` |
| `POST /server/bricks` | `{"kind": "brick" \| "extra", "name", "on": bool, "confirmed": true}` | `202 {"job": Job}` |
| `POST /server/restart` | `{"confirmed": true}` | `202 {"job": Job}`: the stack started again as its settings say |

```json
Part = {"kind": "brick", "name": "kb", "label": "the knowledge base", "on": false,
        "addable": true, "download_mb": 900, "features": ["kb"],
        "confirm": "This adds the knowledge base to your server: about 900 MB to download, then the server restarts (a few minutes). If it does not answer after, everything goes back as it was."}
Job = {"id": "a1b2c3d4e5f60718", "kind": "brick", "name": "kb", "label": "the knowledge base",
       "on": true, "state": "pulling", "state_label": "Downloading", "final": false,
       "reason": null, "reason_text": null, "steps": ["preparing", "pulling"],
       "started_at": "2026-12-09T10:00:00Z", "at": "2026-12-09T10:00:40Z"}
```

- **`server_add` in `GET /features`**: on a feature's row, what the supervisor adds for it,
  when it may and it is not there yet: `{"kind", "name", "label", "download_mb",
  "confirm"}`; `null` otherwise (a hub without a supervisor, a part already there). The app
  shows **Add to the server**, then `confirm` in a confirmation before it asks anything.
- **`mode`**: `supervisor` (it answers: `available`), `unreachable` (configured but silent,
  or refusing the agent's signature), `one_click` (the Hostinger deploy: WhatsApp and the
  remote browser have their switch, the rest is not added here), `manual` (Docker, no
  supervisor: the rows keep saying what to do on the server), `not_docker` (`manual` holds
  a sentence saying it is done by hand, and the rows' `not_in_app` end with it).
- **The parts**: bricks `kb` and `whatsapp`; extras `voice`, `video`, `icloud`,
  `investments`. A part of the image takes the published image that has it (the one with
  every part, `AGENT_VARIANT=full`), or is built on a server that builds its images; one no
  published image has with what the server runs is `addable: false`. `download_mb` is an
  estimate.
- **The job**: `state` goes `preparing`, `pulling` (or `building`), `starting`,
  `checking`, then `done`, `failed` (nothing changed: `download`, `busy`), `rolled_back`
  (the server put back as it was: `unhealthy`, `start`, `build`) or `broken` (it did not
  come back either: look on the server). `state_label` and `reason_text` are in the
  caller's language. The agent restarts on the way: `GET /server/bricks` fails for a minute
  or two; the app says the server is restarting and reads again every two seconds.
- **Errors**: `428 confirmation_needed` without `"confirmed": true`; `409 not_available`
  without a supervisor, `busy` (a job or an update under way), `unchanged`, `not_addable`,
  `not_set_up`; `429 rate_limited` (three per device in ten minutes, with `Retry-After`)
  or `limit` (six jobs a day on the server); `503 unavailable` when it does not answer;
  `502 supervisor` for anything else it refused. `detail` in the caller's language.
- **Who**: an `app` token only, as for the switches; never the agent's own token or an
  uploader's. No tool of the assistant can ask: the client lives in `server_bricks.py`,
  which only these routes and `main.py` use (`tests/test_server_bricks.py`).
- An app below level 6 sees `server_add` as an unknown field and shows `not_in_app` as
  before; an app of level 6 on an older hub finds no `server_add` and offers nothing.

### 2.10 A connector signed in from the app

API level 7. A service whose MCP server only knows a browser login (most banks: Qonto) is
connected from the connectors' sheet, with no `scripts/mcp_login.py`: the server runs the
[MCP authorization flow](https://modelcontextprotocol.io/specification/2025-06-18/basic/authorization)
(OAuth 2.1 with PKCE) and keeps the tokens; the app only opens the service's login page and
hands back what the browser came back with (`src/lineup_agent/connector_sign_in.py`).

| Method + path | Request | Response |
|---|---|---|
| `POST /features/connectors/sign-in` | `{"name", "url", "label"?, "scope"?, "client_id"?, "writes"?: "off" \| "confirm", "redirect_uri"}` | `201 {"sign_in": {"id": "si_…", "authorize_url", "redirect_uri", "expires_at"}}` |
| `POST /features/connectors/sign-in/complete` | `{"state", "code"?, "error"?}` | `{"sign_in": {"status": "connected" \| "declined", "name", "account": string \| null}, "feature": FeatureState, "settings": Sheet}` |
| `DELETE /features/connectors/sign-in/{name}` | | `{"revoked": bool, "feature": FeatureState, "settings": Sheet}` |

- **Offered** where the connectors' sheet says so: its `MCP_SERVERS` field has `"sign_in":
  true`, and each item `"signed_in": {"account": string | null, "at": ISO 8601 | null,
  "revocable": bool}` once signed in (`null` otherwise). The sign-in itself never comes back:
  no token, client secret or token address in any answer.
- **Start.** The server checks `name` (the connector's short name; `409 exists` when another
  connector has it at another address; the same name and address signs in again), `url`
  (as a sheet's `url`: https, public addresses only) and `scope` (words, else what the
  service asks for, with `offline_access` when it offers it). It then finds the login: the
  MCP server's `401` and its `WWW-Authenticate: resource_metadata`, else its protected
  resource metadata (RFC 9728, the path's well-known address, then the root's), then the
  authorization server's metadata (RFC 8414, then OpenID discovery), whose `issuer` must be
  the one named; metadata for another resource or issuer stops there (`502 upstream`), as
  does a service that lists PKCE methods without `S256`. An older MCP server with no
  metadata gets the default `/authorize`, `/token` and `/register` on its own origin. It
  registers itself as a public client (RFC 7591, `client_name: "Lineup"`, the one
  `redirect_uri`) unless the app sends a `client_id`; a service with no registration answers
  `409 no_registration` (`field: client_id`): the user enters the client id the service gave.
  `409 no_sign_in_needed` when the MCP server answers without a login (add it with the
  sheet). Every address the server calls (the MCP server, the metadata, registration, token,
  revocation and userinfo endpoints) must be https and resolve to public addresses, checked
  at each connection; the login page's address must be https too.
- **`redirect_uri`**: where the service sends the browser back, one of two forms only:
  - `https://<link host>/h/<hub host>/connectors/callback`, the shared link host
    (`lineup-agent.tech`, or `LINEUP_LINK_HOST`): the Apple apps open the login in
    `ASWebAuthenticationSession`, which catches that address before anything loads; the
    page there never forwards a code (its links keep only `m` and `new`). That catch needs
    the shared host's `apple-app-site-association` to name the app under `webcredentials`,
    which it does; a hub's own domain never names the native app so (its web app's
    passkeys), so a self-built app whose links are its hub's own signs connectors in from the
    web app.
  - `<this server's origin>/lineup/connectors/callback`, the web app's page: https, or http
    on `localhost` only, at the host the request came to or `PUBLIC_URL`'s. The access log
    keeps that page's path without its query.

  Neither needs the server to be reachable from the internet: the code comes back to the
  app, which posts it to its server. Anything else is `422 invalid` (`field: redirect_uri`).
- **The sign-in under way** lasts 10 minutes, in memory (a restart forgets it), at most 3 per
  device; its `state` (32 random bytes) is kept only as a digest, and its PKCE verifier never
  leaves the server. The app opens `authorize_url` as it is.
- **Complete** with what the browser came back with, in the body, never a URL: `state` and
  `code`, or `state` and `error` (`declined`). The state is spent at the first call whatever
  comes next, and only from the device that started it: a second call, another device's,
  or an expired one is `404 no_sign_in`. The server exchanges the code with its verifier,
  `redirect_uri` and `resource` (RFC 8707); a refused code is `502 upstream`, an answer without
  a refresh token `502 no_refresh_token` (ask `offline_access`). Who signed in (`account`)
  comes from the ID token's `email`, `preferred_username` or `name`, else the service's
  userinfo endpoint, else nothing.
- **Kept** as the connector's `MCP_SERVERS` entry in the app's secrets file (§2.8):
  `token_url`, `client_id`, the client secret a registration gave, `refresh_token`,
  `resource`, `scope`, `account`, `signed_in_at`, `revocation_url`, all **bound to the
  connector's `url`**: the sheet never shows or takes them, an item saved again keeps them
  while its `url` stays, and a changed `url` is `422 invalid` ("disconnect, then sign in again
  at the new one"). The agent renews the access token from the refresh token through the
  same guarded client, and keeps a rotated refresh token on its data volume. A change of the
  connectors waits for the next start (`restart_needed`), as the sheet's do.
- **Disconnect** revokes the refresh token where the service has a revocation endpoint
  (RFC 7009; `revoked` says whether it said yes, else remove the access on the service's own
  page), then removes the connector.
- **Limits**: an `app` token only; 10 starts or disconnections and 20 completions per device
  in five minutes, then `429`. Each step is logged with the connector's name and the device,
  never a code, a state or a token.
- `scripts/mcp_login.py` still prints an entry for `.env`, for a server without the app.

### 2.11 Logins filled in the remote browser

The app's **Fill from my passwords** sheet ([browser.md](browser.md#logins-from-your-phones-passwords)):
the phone's AutoFill gives a login, the server types it into the page the user sees in the
remote browser. An `app` token only, and the same bar as past positions (§2.7): a trusted
native app, or a browser with a passkey check of the last minutes (`X-Hub-Step-Up`), else
`403 passkey_required`, `no_passkey` or `untrusted_pairing` on all three routes. The model
has no tool for these routes.
The app looks for `password_fill` in `GET /about`'s `features` (fill from the phone), and
for `vaults` in the answer below (a server-side vault the user turned on: the features
`vault_bitwarden`, `vault_onepassword`); an older hub has neither and answers `404`.

| Method + path | Request | Response |
|---|---|---|
| `GET /browser/login-field` | `?from=chat`, `?expect=code` optional | `{"field": "username" \| "password" \| null, "code": bool, "origin": "https://www.example.com" \| null, "site": "example.com" \| null, "in_frame": bool, "vaults": ["bitwarden", "onepassword"]}` |
| `POST /browser/fill` | `{"origin": "<the origin the sheet showed>", "username"?: "…", "password"?: "…", "from"?: "chat", "submit"?: bool}` | `{"status": "filled", "filled": ["username", "password"]}` |
| `POST /browser/vault-fill` | `{"origin": "…", "from"?: "chat", "submit"?: bool}` | `{"status": "filled", "filled": [...], "vault": "bitwarden"}` |

- `login-field` reads the tab the user sees (visible and focused) in the browser's page:
  the kind of its focused login field, else of the page's own login form when the focus is
  on none (`null`: no login field on the page), the page's top-level
  origin and its registrable domain (`site`, what the sheet names), and whether the focus
  sits in a frame. `404` when no remote browser runs, or neither fill is on.
- `fill`: at least one value, each text on one line, at most 1024 characters. The server
  checks **when it types** that the tab is still on exactly `origin`, that `origin` is
  `https`, and that the focus is in the page itself, then sets the values on the form's login and password fields of the
  top-level document. The values are never stored, logged or echoed, the body's bytes are
  overwritten once read, and an error names a field, never a value. `404` while
  `password_fill` is off. A login in two steps: with both values and no password field on
  the page, the server sends the email step (Enter in its field, then a click on the
  form's submit button if the page is still there after a moment) and waits up to ten
  seconds for the password field of the next screen, on the same origin or another host of
  the same site over `https` (a login subdomain), else answers
  `filled: ["username"]`. `submit: true` then sends the form (Enter in its last field).
- `from: "chat"` (`?from=chat` on `login-field`): the chat's fill link. The reply of a turn
  in which the assistant opened a login page (`request_login`, or `browser_sign_in` finding
  no login in the vault) ends, in the Lineup app's thread only, with a line the code writes,
  “🔑 Fill my login on <site> from my passwords”, linked to `hub://fill`; the apps open the fill sheet
  over the chat on it, read and fill the tab the assistant opened (for 30 minutes, while it
  stays open; else the tab the user sees), send `submit: true`, and then say in the chat
  that it is done (or that only the email went in).
  With `from=chat`, a page with no login field has its own login link or button clicked
  first (never a log out or a sign up), and `login-field` answers once a field shows, within
  a few seconds, or with `field: null`.
- Two-factor code: `login-field` also answers `code: bool` (the top-level document shows a
  one-time code field, or a row of 4 to 8 single-character boxes, and no password field;
  `autocomplete=one-time-code`, a name saying otp, 2fa, verification or security code in
  several languages, or a `code` field that is numeric or 4 to 10 long; never promo, coupon,
  postal or phone-country codes). When `code` is true, or with `?expect=code`, the server
  never clicks the page's login link. `fill` takes `{"origin", "code": "…", "from"?, "submit"?}`
  alone (with a username or password: `422 invalid`, field `code`): one line, at most 32
  characters, spaces removed, typed on exactly `origin` (no same-site relaxation) into the
  field, or one character into each box, answering `filled: ["code"]` (`409 no_field` when
  none shows or the length does not fit the boxes). The fill answers carry `code_step: true`:
  this server takes a code, so the apps only look for one when they see it. Every final submit
  presses Enter and, if the form was not submitted a second later and the page did not move,
  clicks its submit button once. Verified by automated tests only.
- `vault-fill` sends no value: the server looks the login up in its vaults by the page's
  top-level address at that moment (the item's exact host, unless the item's own match rule
  says otherwise: [browser.md](browser.md#logins-from-a-password-vault)), then fills it as
  above. `404 no_vault` when no vault is on.
- Refusals, nothing typed: `409 origin_changed` (the page is on another origin than
  `origin`), `409 insecure` (the page is not `https`), `409 in_frame`, `409 no_field` (no login field on the page), `409 busy` (the
  assistant is using the browser; try again), `409 no_login` and `409 several_logins`
  (vault), `422 invalid` with `field`.

## 3. The `space` field

Every item carries `"space": "pro" | "perso"`, decided by the user's rule set. By default
only the reminders of the group `work` are Pro: **everything else is Perso until the user
says otherwise**. First match wins:

1. A front-matter key `space: pro` or `space: perso` (reminders, handoffs, tasks).
2. A kind in `pro_kinds` (`reminder`, `handoff`, `task`, `note`, `pr`, `review`, `build`,
   `issue`, `session`, `guide`, `log`, `meal`, `followup`, `chat`): `pro`.
3. A reminder whose `group` is one of `pro_groups` (case and spacing aside): `pro`.
4. An item that names confidential work: a host of `pro_hosts` or one of its subdomains
   (in a link, a git remote or a bare mention, anywhere in the item's text: a PR's or a
   run's address, a note's front matter and body, a chat message's words), a repository
   of `pro_repos` (`owner/name`, as a whole name), or a computer of `pro_machines` (a
   note's `from`, `for`, `run_by` or `machine`): `pro`. Its text then never travels in a
   push (§11.2). A repository is read from its address the way its forge lays it out
   (`owner/name` on GitHub, the project's path before `/-/` on GitLab, `project/name`
   around `_git` on Azure DevOps and in its SSH remote), on both the list's side and the
   item's; a name no forge rule reads keeps its last two parts (logged), so it never stops
   matching, and `project/name` also matches `project/_git/name`. An address that cannot
   be read is skipped while the plain-text scan still runs, and a push the rule cannot
   judge is sent as Pro. A push whose own words (title, subtitle, body, link) name confidential work is
   Pro too, whatever its item was judged.
5. Anything else: `perso`.

A note of the knowledge base (`note`) follows its own `space:` (passed in its node's
`extra`), then `pro_kinds`, then its topics and the words of its name against
`kb_pro_topics` and `kb_perso_topics`: more Pro matches, or a tie with at least one, is
`pro`; more Perso matches is `perso`; else `perso`. A note of the `assistant` root (the
assistant's memory, [memory-notes.md](memory-notes.md)) is matched by its topics only:
every one is named `assistant-…`.

| Method + path | Request | Response |
|---|---|---|
| `GET /settings` | | `{"pro_groups": ["work"], "pro_kinds": [], "kb_pro_topics": [], "kb_perso_topics": [], "pro_hosts": [], "pro_repos": [], "pro_machines": [], "timezone": "Europe/Paris"}` |
| `PUT /settings` | any of the seven lists, and `timezone` sent back unchanged | the same object |

- `PUT` replaces the lists it sends and keeps the others. Until the app writes one, each
  list is its setting (`HUB_PRO_GROUPS`, `HUB_PRO_KINDS`, `HUB_KB_PRO_TOPICS`,
  `HUB_KB_PERSO_TOPICS`, `HUB_PRO_HOSTS`, `HUB_PRO_REPOS`, `HUB_PRO_MACHINES`); once
  written it is kept in `HUB_DIR/settings.json`.
- A group is folded, kept once (first spelling), at most 80 characters, at most 50
  groups. A kind must be one of the list above. A topic is lower-cased, at most 60
  characters, at most 100 per list. A host is kept as its lower-case name (a scheme, a
  port, a path or `www.` dropped), a repository as `owner/name` (a host or `.git` dropped),
  a computer in lower case; each at most 200 characters as sent, at most 50 per list.
  Anything else is `422` with the list's name in `field`. `timezone` is the server's
  `TIMEZONE`: any other value is `422`.
- List routes that hold both spaces accept `?space=pro|perso|all` (default `all`).

## 4. Freshness

Routes that show data read elsewhere carry a `sources` object. Today one source:

```json
"sources": {
  "notes": {"refreshed_at": "2026-11-26T14:31:40Z", "refreshed_by": "poll", "stale": false, "commit": "9f2c1ab", "errors": []}
}
```

- `notes` is the server's copy of `NOTES_REPO` (§10): when it last read it and why
  (`startup`, `poll`, `write`, `manual`), the commit it last read (7 characters), and
  `errors`: what the reads could not do, at most 5 English lines, `[]` once a read works
  again. `stale` is true over 2 hours since the last whole listing.
- `POST /refresh` (an `app` token) with `{"sources": ["notes"]}` answers `202
  {"refreshing": ["notes"], "skipped": {}, "pending": [], "sources": {"notes": …}}`.
  Without a body it asks for every source of the full contract (`notes`, `github`,
  `ado`, `sessions`, `kb`); one this server does not refresh is in `skipped` as
  `"not_configured"`, or as `"uploaded"` for `sessions` when they are on (each computer
  sends them, §8). An unknown name answers `422` with `field: "sources"`. The answer
  waits up to 5 seconds for the read; one still running is in `pending`. A pull to
  refresh within 10 seconds of a good read is answered from the copy.

With `HUB_DEV` on, the dev routes (§7) carry two more sources:

```json
"sources": {
  "github": {"refreshed_at": "2026-11-26T14:28:00Z", "refreshed_by": "assistant", "stale": false, "low_power": false, "errors": []},
  "ado":    {"refreshed_at": "2026-11-26T11:20:00Z", "refreshed_by": "work-laptop", "stale": false, "low_power": false, "errors": []}
}
```

- **`github` is the server's own** while its GitHub sync is on (`HUB_GITHUB_POLL_SECONDS`,
  every 3 minutes by default, §7): `refreshed_by: "assistant"`, `refreshed_at` when GitHub
  last answered a poll or a pull to refresh, `stale` over 2 hours, and `errors` what the
  last one could not give (a PR, a list, `GitHub's rate limit is reached: asked again
  after 2026-11-26T14:10Z.`). Before its first answer, and with the poll off (`0`),
  `github` is built as `ado` is, below.
- `github` (sync off) and `ado` come from `sections.<host>.{at, by}` of pr-watch's shared
  snapshot (§7): when a computer last asked the host, and which one. **Azure DevOps is
  refreshed only by the computers that reach it**; the server never tries. When a
  computer's `check` wrote that host's records after the section (or there is no
  section), `refreshed_at` is the newest `checked` of those records and `refreshed_by` is
  `null`. A host with neither a section nor a record is not set up: its entry is left
  out. `low_power` is always `false` on the server; `errors` holds a snapshot read that
  failed. `stale` is over 2 hours for GitHub, over 24 hours for Azure DevOps.
- `POST /refresh` of `github` asks GitHub live for every tracked GitHub PR, as the
  computer `assistant`, what `pr_watch.py check --quiet` does on a computer: each record
  whose PR changed gets GitHub's view as its `seen` and the change lines added to its
  `unread` (none while parked; the token's own comments and `ignoreAuthors` are no news,
  `bots` are marked), and a PR that reached a final state moves to `done/` with `ended`.
  A record is re-read just before it is written and written in place of that very
  version, so what a computer wrote meanwhile stays, and a refresh with no news makes no
  commit. A record pr-watch could not read is never asked nor written and gets an error
  line; any other failure on one record is that record's error line. Text that looks like
  a secret is written `[redacted]`, string by string so the record stays valid JSON. With
  the GitHub sync on, a pull to refresh runs the same poll as the timer and joins one
  running. The answer waits up to 5 seconds, as for `notes`; its time and errors are kept
  in `HUB_DIR/github.json` across restarts. Without `HUB_DEV`, the notes repository or
  `GITHUB_TOKEN`, `github` is skipped with `"not_configured"`; `ado` is skipped with
  `"pc_only"` while dev is on, else `"not_configured"`.

## 5. Overview

`GET /overview?space=all|pro|perso`: what Today, the widgets and the menu bar show, in one
call, built from what this hub serves.

```json
{
  "space": "all",
  "generated_at": "2026-11-26T14:32:00Z",
  "counts": {"attention": 3, "pro_attention": 2, "perso_attention": 1},
  "attention": [AttentionItem],
  "running": [AttentionItem],
  "news": [AttentionItem],
  "since_yesterday": [AttentionItem],
  "ready": [AttentionItem],
  "today": {
    "reminders_later": [Reminder],
    "tasks": [Task],
    "meals": {"date": "2026-11-26", "meals": 2, "protein_g": 64, "kcal": 1180, "targets": {"protein_g": [100, 125], "kcal": [2300, 2500]}},
    "last_workout": {"log_id": "a1b2c3d4e5f6", "day": "2026-11-24", "guide_title": "Full body", "session": "Session A"},
    "workout_schedule": WorkoutSchedule
  },
  "recent_sessions": [SessionSummary],
  "sources": {}
}
```

```json
AttentionItem = {
  "kind": "pr" | "review" | "build" | "issue" | "reminder" | "handoff" | "task",
  "id": "widgets-412-ab12cd34",
  "space": "pro",
  "title": "fix(deps): bump foo",
  "ref": "widgets #412",
  "reason": "ci_fix",
  "severity": 2,
  "tone": "attention" | "pending" | "ok" | "quiet",
  "host": "github" | "ado" | null,
  "at": "2026-11-26T12:10:00Z",
  "unread": true,
  "also": []
}
```

- `attention` is sorted by `severity` (1 handoff waiting or failed, 2 PR needing
  attention, 3 failed run, 4 review request, 5 due reminder, 6 open handoff from another
  computer), then oldest first (`at`; items without one last). Items of the other lists
  carry `severity: 0`.
- One row per PR: a review request whose PR the user also follows (same URL, the PR's
  `review_requested`, §7.1) is one `pr` row with `reason` `review_requested`, opening the
  PR's full detail; the review request gets no row of its own. Its `also` lists what the
  PR adds: `ci_failing` when its CI failed, then the PR's own attention reason when it
  needs attention (`unread_comment`: a comment naming the user, §7.1), which also raises
  the row to severity 2 and tone `attention`. Every other row has `also: []`. The row
  leaves as soon as the PR no longer asks the user's review (they reviewed it, the request
  was taken back, it closed or turned draft), read on the PR itself at the next poll.
- `reason` values: the PR `waiting_code`s (§7.1), `unread_comment`, `run_failed`,
  `review_requested`, `due`, `needs_you`, `failed`, `open_elsewhere`; for `news`:
  `voted`, `ci_green`, `commented`, `run_done`, `merged`, `closed`, `updated` (an issue
  relabelled or reopened); `running` in `running`; `merge` in `ready`.
- What goes where: `running` holds the pipeline runs queued or running (not `stale`) and
  the handoffs running on a computer. `news` holds the PRs with unread changes that need
  no action (a vote, CI green again, a comment on someone else's PR or from a bot, a final
  state: a merged or closed PR is news whatever changed on it, with `reason` `merged` or
  `closed` from its status), the issues with change lines, the runs that succeeded in the
  last 2 hours (not `stale`, not read, and only the newest ended run of their pipeline: a
  later failed run is in `attention` instead) and the handoff runs that came back `done`.
  News fades by itself, and a newer change tells it alone: `commented`, `ci_green`, `voted`
  and `updated` leave `news` 24 hours after they came (a PR's: when the record took its
  last unread lines in, `newsAt`, written by the server's poll; else its `updated`; an
  issue's: its `updated`), `merged` and `closed` at the end of the user's day (`TIMEZONE`)
  they came on. CI's last word among the unread lines counts: green after a failure is
  `ci_green`, a failure after green is no news (a fix to make), and green with no failure
  before it is the PR's normal state, no news either. A PR the user ended themselves
  (`endedByUser`, §7.1) is no news. « Marquer comme lu » on a row and « Tout marquer lu »
  on the section are the reads of §7.2 (`POST /dev/news/read` for the section).
  `since_yesterday` holds the PRs
  merged or closed since the start of yesterday (`TIMEZONE`). `ready` holds the mergeable
  PRs (`can_merge`, not parked). `running`, `news` and `since_yesterday` are newest first.
- A handoff a coding job of the assistant works on (§6.2) is in `attention` when its job
  asked something (`needs_you`) or failed (`failed`), and nowhere while it runs.
- `at` is the item's own time: a PR's `updated`, a run's end (else start, else queue
  time), a review's `updated`, a due reminder's `on` (a bare day: its start; a repeating
  one: its first time today), a handoff's `date` (a run note: when it ended or started).
- `counts.attention` counts the scope's `attention`; `pro_attention` and
  `perso_attention` count both spaces whatever the scope, for the switch's badges.
- Which handoffs wait uses the requesting device's `machine`; a device with none (an
  iPhone) counts as `iphone`, the `from` of the notes it writes.
- `today.reminders_later` holds the reminders not due yet that come later today (a
  repeat's next time, a one-off's `on`), by that time, as `GET /reminders` gives them
  (§6.1); `today.tasks` the assistants' tasks due now or later today, by time, as
  `GET /tasks` gives them with their digest links (§6.3). `meals`, `last_workout` and
  `workout_schedule` (the planned sessions, §9.1) are `null` in the Pro scope or when the
  food journal or the guides are off;
  `recent_sessions` (the 3 latest interactive sessions, §8) is `[]` when the scope is not
  the sessions' space or `HUB_SESSIONS` is off.
- `generated_at` is to the minute, so an unchanged overview answers `304` within it.
- A source that is not set up (no notes repository, dev activity off, no meals) leaves its
  sections empty and its entry out of `sources`; the rest renders. When the dev activity
  fails to build (data no check foresaw), its items are left out, the error is logged, and
  `sources.github` and `sources.ado` both say `{"refreshed_at": null, "refreshed_by":
  null, "stale": true, "low_power": false, "errors": ["The dev activity could not be
  read."]}`; reminders, handoffs, tasks, meals and sessions render as usual.
- The full objects are fetched from the resource routes; the overview is what Today,
  the widgets and the menu bar need in one call. `/about` lists `overview` whenever the
  hub is on.

## 6. Reminders, handoffs, assistant tasks

These live in `NOTES_REPO`: the reminders folder (`ASSISTANT_REMINDERS_PATH`, closed ones
in its `past/`), the handoffs folder (`HANDOFFS_PATH`, closed ones in its `done/`) and the
tasks folders (the server's own with `TASKS_STORE=github`, and those `agents.json` names,
each with its `past/`). The hub serves them from its copy (§10) and writes them through
the same `NotesRepo` the agent's tools use (`hub_notes.py`). The routes answer `404
not_found` without a notes repository.

- Every write on an item (edit, done, snooze, restore, cancel, reply, skip, space, delete)
  is made against the file as GitHub has it at that moment, never the copy, and accepts
  `If-Match`. The `current` of a `412` is built from GitHub's version, which the copy then
  takes. A write that loses a race on GitHub is made once more on the new version before
  it answers `412`. A note GitHub no longer has answers `404`.
- `POST /reminders`, `POST /handoffs` and `POST /handoffs/{id}/reply` accept
  `Idempotency-Key` (§1.3): a reply sent again with its key is not added twice.
- A field that holds a key or token shape (`ghp_…`, `github_pat_…`, `sk-ant-…`, `sk-proj-…`,
  `AKIA…`, `xoxb-…`, a private key header) is `422` on that field. A reply has them
  replaced by `[redacted]` instead. Every write checks the whole text it would commit: a
  note that already holds one (written on a computer) answers `422 invalid` to any change.
  `502 upstream` is kept for GitHub's own failures; the writer's refusals are `422` (a key
  or token, no front matter) or `409 name_taken`.
- A move (done, cancel, restore) that finds the note changed takes its copy back, so a
  note is never in both folders. The moved note keeps its file name, with `-2`… when the
  target folder has one of that name already: the item answered carries the new `id`.
- Moves and deletes are safe to send again: a move whose note is no longer in its folder,
  while the folder it goes to has the note of that id, answers `200` with that note and
  writes nothing; a `DELETE` of a note the server no longer has answers `204`.
- **One id, two notes**: the server never gives an open note and a closed one the same
  id. Computers may still make such twins: then `GET /{kind}/{id}` and every route but
  `DELETE` address the open one. `DELETE` removes the one whose `rev` `If-Match` names;
  without `If-Match`, the open one. When `If-Match` names neither, the open one answers
  `412`; with no open note left, the `DELETE` is taken as one sent again after its answer
  was lost: `204`, and the closed twin stays.
- A note with CRLF line ends is edited as LF and written back so. A change of the front
  matter on a file whose front matter the edit helpers cannot find answers `422` ("change
  it on a computer").

Note ids match `^\w[\w.-]{0,120}$` (the file stem).

### 6.1 Reminders

```json
Reminder = {
  "id": "2026-11-26-call-the-accountant",
  "rev": "5d0c…",
  "space": "perso",
  "state": "due" | "later" | "expired" | "past",
  "title": "Call the accountant",
  "on": "2026-12-05" | "2026-12-05 09:00",
  "until": "2026-12-05" | null,
  "every": "friday" | null,
  "times": ["08:00", "14:00"] | null,
  "next": "2026-11-27 09:00" | null,
  "done": "2026-11-26" | null,
  "closed": "2026-11-26 17:02" | null,
  "group": "Acme" | null,
  "where": "dev/shop" | null,
  "machine": "windows" | null,
  "editable": true,
  "details": "Free text."
}
```

- `state`: `due` from `on` (a bare date means the start of the day), `expired` after
  `until`, `past` once closed. `editable` is `false` for a file without front matter.
- `next` is set on repeating reminders only: the first of its times after now, on a day it
  comes, skipping the day it was done. A repeating reminder that never comes again before
  its `until` is `expired`, and so is a one-off whose `until` is before its `on`.
- `until`, `group`, `where` and `machine` written `none` are `null`.
- `every`: `day`, `weekday`, `month`, `"N days"`, or weekday names separated by commas.

| Method + path | Request | Response |
|---|---|---|
| `GET /reminders?space=&include=past` | `past` adds the closed ones (60 days) | `{"reminders": [Reminder], "groups": [string], "sources": {"notes": …}}`. Due first, then not expired, then expired, each by `on` and title. `groups` lists the groups of the open reminders, each once |
| `GET /reminders/{id}` | | `{"reminder": Reminder}` |
| `POST /reminders` | `{"title" (required, ≤200), "on" (required), "until"?, "every"?, "times"?: [HH:MM], "group"? (≤80), "details"? (≤4000), "space"?}` | `201 {"reminder": Reminder}` |
| `PUT /reminders/{id}` | The same fields; `where` and `machine` are kept. Clearing `every` removes `times` and `done` | `{"reminder": Reminder}` |
| `POST /reminders/{id}/done` | `{"stop": bool}` | `{"reminder": Reminder}`. One-off or `stop`: moved to `past/` with `closed`. Repeating: `done` set to today |
| `POST /reminders/{id}/snooze` | `{"on": "YYYY-MM-DD"[ " HH:MM"]}` | `{"reminder": Reminder}` |
| `POST /reminders/{id}/restore` | | `{"reminder": Reminder}` (moved back from `past/`, `closed` removed) |
| `DELETE /reminders/{id}` | `If-Match` names the open or the closed one | `204` |

Validation errors (`422`, with `field`): missing title or `on`; a date that is not a real
one; `until` before the day of `on`; malformed `every` or `times`; an edit on a
non-editable reminder (`field: null`, "change it on a computer").

### 6.2 Handoffs

```json
Handoff = {
  "id": "2026-11-26-continue-the-importer",
  "rev": "77aa…",
  "space": "perso",
  "state": "open" | "done" | "canceled",
  "title": "Continue the importer on the Mac",
  "from": "mac",
  "date": "2026-11-26 17:00",
  "repo": "acme/widgets" | null,
  "branch": "feat/x/y" | null,
  "for": "windows" | null,
  "run": "now" | "2026-11-27 08:00" | null,
  "scope": "read" | "review" | "edit" | "push" | "ops" | null,
  "status": "queued" | "running" | "done" | "needs-you" | "failed" | null,
  "run_by": "windows" | null,
  "started": "2026-11-26 17:05" | null,
  "ended": null,
  "closed": null,
  "editable": true,
  "launchable": false,
  "signed": false,
  "rescopable": false,
  "copyable": true,
  "waits_for_you": true,
  "assistant_job": null,
  "body": "## Goal\n…"
}
```

- A **run note** is one with any `run` that is not empty (`run: none` shows `run: null`
  but is still one): a computer runs it by itself once it trusts the signature the note
  carries. `editable` is `false` for a run note and for a file without front matter.
- `signed` is `true` when the note carries `signed_by` and `signature`. Whether the
  computer the note is for trusts it is checked there; the hub only checks its own
  signature, before it signs a note again.
- **Signed by the hub** (`HUB_SIGNING`, `hub_signing.py`): the hub has its own ed25519
  key and signs the run notes it writes the way `handoff.sh sign` does on a computer
  (`ssh-keygen -Y sign`, namespace `handoff`, over the same canonical text: `for`,
  `from`, `run`, `scope`, `repo`, `branch`, `title`, then `pr` when there is one, then the
  body's non-blank lines without the runner's reports), as `signed_by: lineup`. A computer
  runs such a note once it trusts that key (`handoff.sh trust lineup <fingerprint>`,
  [hub.md](hub.md#handoffs-that-run-by-themselves)). Without `HUB_SIGNING` the hub signs
  nothing: `run` is refused, `launchable` is always `false`, `/handoffs/{id}/launch` and
  `/handoff-key` answer `404`, and a run note is neither copied nor run again here.
- `launchable`: on a hub that signs, its computer and its run may still be chosen
  (`POST /handoffs/{id}/launch`): an open plain note with front matter, or a run note set
  for a later time that has not started (no `status`); never a note sent to a coding job.
- `copyable`: an open note with front matter that is plain, or a run the hub signed (on a
  hub that signs), and whose `scope` is not `review` (a review belongs to its pull
  request): it may be copied for another repo (`POST /handoffs/{id}/copy`).
- `rescopable`: an open note sent to a coding job whose `status` is `needs-you` or
  `failed` (its job may run again with another scope, repo or branch), or, on a hub that
  signs, an open run note signed by the hub (`signed_by: lineup`) whose `status` is
  `needs-you` or `failed` (it is signed again with another scope, repo or branch):
  `POST /handoffs/{id}/scope`, which checks the hub's signature itself.
- `waits_for_you`, for the requesting device (its `machine`, `iphone` on a phone): an
  open plain note whose `from` differs from that machine and whose `for` is empty or that
  machine; a run note whose `status` is `done`, `needs-you` or `failed`; a note sent to a
  coding job whose `status` is `needs-you` or `failed`.
- `assistant_job` is the coding job the note was sent to (`POST /handoffs/{id}/assistant`),
  from the front matter field of that name.
- **Sending to a coding job** (`hub_assistant.py`) hands the open note to a coding job as
  the chat's `start_job` does (`JobRunner.start`, complexity `normal`, its news told in
  the chat): the title, `repo` and `branch` come from the front matter (a branch that is
  not a plain git ref is dropped), the request is the note's body under a constraint
  sentence for its `scope` (`read`: report only; `review`: one review posted on the PR,
  blocker and major problems only, else an approval; `edit`: commits, no push; `push`:
  may push and open a PR; a missing `scope` is `edit`, an unknown one `read`). `read` and
  `review` jobs are graded on a report or a review rubric, not the pull request one. The
  request is at most 6000 characters: a longer note loses whole sections, the last ones
  first, never `Goal` nor `Next steps`, and the request names the ones left out; when
  those two alone are too long, `422 too_long` and nothing starts. The job is recorded on
  the note: `assistant_job: <id>`, `for: <the assistant>` (so no computer takes it), and a
  reply line `Sent to <assistant>: job <id>`. A job that started but whose record failed is
  kept in memory, so the retry records it instead of starting another.
- **The job comes back to the note.** Each stop of the job adds what it said as a reply
  line from the assistant (key shapes masked). A job that waits for the user sets
  `status: needs-you`, a failed one `status: failed`: either makes the note wait for you,
  and the reply written in the app then goes to the job too and clears `status` (a job
  that no longer takes answers only gets the line). A job that ended closes the note into
  `done/`, as does a `review` job that links the review it posted and asks nothing.
- **A finished review closes by itself** (`hub_reviews.py`): an open run note signed by the
  hub whose `status` is `done` and whose `scope` is `review` (or `read`, with `review: yes`,
  as `create_handoff` writes it) moves to `done/`, with `closed` and `auto_closed: yes`.
  `POST /handoffs/{id}/restore` sets `auto_closed: no`, so it then stays open.
- **Running a job again** (`POST /handoffs/{id}/scope`, `hub_assistant.py`): on a
  `rescopable` note, the user's go with another `scope`, `repo` or `branch` (one at least;
  a new repo without `branch` starts from its default branch) starts a new job on the note
  as it stands, with `text` added first as the user's reply when given. The note keeps its
  id: `repo`, `branch`, `scope` and `assistant_job` take the new values, `status` goes, a
  reply line says `Sent to <assistant> again: job <id>, repo …, branch …, scope …
  (before: …)`, and the old job is stopped. A job needs an `owner/name` repo and never
  runs with `ops`; `review` needs the note's `pr`.
- **Another scope for a run** (`POST /handoffs/{id}/scope` on a run note, on a hub that
  signs): a reply never changes what a run may do, so a run that stopped because its
  scope did not allow the work would stop again on every reply. On a `rescopable` run
  note only (the hub checks its own signature over the note as it is now: a note a
  computer signed, or one changed since, is `409 not_rescopable`), the hub sets `scope`,
  adds one line under `## Replies` (`Scope changed from <old> to <new>: …`, then the
  user's `text` when given, masked as a reply is), sets `status: queued` and signs the
  note again. The runner counts the reply lines as attempts, so that line opens exactly
  one more run on the computer; it then ends on its own status and waits again. A scope
  only ever changes on the user's request: the app, or the assistant's
  `change_handoff_scope` on the user's own message, always shown first; never because a
  note or a run's report asks for it.
- **Another repo or branch for a run**: the same go may give the run a `repo`
  (`owner/name`, or `none`) and a `branch` (a plain git ref, or `none` for the default
  one; a new repo without `branch` starts from its default branch), with or without a new
  `scope`; the line reads `Run again with the repo <new> instead of <old>, …`. The runner
  keeps a note's worktree and session by its id, so a note in another checkout goes on
  under a **new id**: the hub writes it (same title, front matter and body with the reply
  line, `status: queued`, signed, without the `run_by`, `started`, `ended` and `session`
  its computer wrote) and closes the old one into `done/` with the line `Continued in <new
  id>, …`. The answer carries `"replaces": "<old id>"`. Should the old note have changed
  meanwhile, it stays open next to the new one rather than the run being written twice.
- **Copies**: work that spans two repos is one note, and one pull request, per repo.
  `POST /handoffs/{id}/copy` writes the open note again for `repo` (required, not
  `none` nor the note's own checkout), `branch` (default `none`) and `scope` (default the
  note's; never `review`): same goal and body, the title followed by the repo's name in
  parentheses, one line under Replies (`Copy of <id> for the repo <repo> (one note per
  repo): handle only this repo here.`), and nothing of what a run, a job or a pull request
  wrote on the original (`status`, `run_by`, `pr`, `assistant_job`, and `for` when it named
  the assistant). A plain note's copy is unsigned. A run note's copy runs anew on the same
  computer, signed by the hub, so only a run the hub signed is copied, on a hub that signs
  (else `409 not_copyable`).
- `repos` lists the `owner/name` repos the notes name, for the form's suggestions.
  `GET /repos` lists the repos a handoff may work in, for the app's pickers: with
  `GITHUB_REPOSITORIES` on, the repos the user reaches on GitHub (owned, shared with them,
  their organisations'; archived ones left out) by last push, read at most every ten
  minutes (the last list read when GitHub fails), then the other repos the notes name.
- **Drafts** (`POST /handoffs/draft`): the text the app prefills when the user hands an
  item to a coding session, in the server's `LANGUAGE` (the user edits it before it is
  written). `about` is a reminder (its id, open or past), a coding session (its id, with the
  sessions served), or, when this server serves the dev activity, a pull request (its
  pr-watch record's name), a review request or a pipeline run (the ids `GET /dev` gives);
  otherwise `404`. `mode` says what the work is about, `scope` what may be done about it:
  without a scope, `next_steps` are the mode's own; with one they follow it (`read` finds and
  reports without changing anything, `edit` commits and pushes nothing, `push` pushes on the
  pull request's branch when the draft has a pull request and its branch, else a branch and
  a new pull request, `ops` adds production work, `review` posts one review with blocker and
  major problems only, or approves), so `diagnose` with `push` fixes a red CI and pushes.
  `repos` lists the repos the note likely works in, likeliest first, `repo` being the first:
  for a reminder whose `where` is a folder (`dev/shop`), the repos of the pull requests
  opened by the coding sessions that worked under it, then the user's GitHub repos named as
  the sub-folders those sessions worked in, then the one named as the folder itself (at most
  five; with more than one, `where_it_stands` says so, one note per repo). `pr` is the pull
  request's link for a pull request or a review request, else `null`.
- **What a draft may hold.** It becomes the brief a coding session reads, so its `title`,
  `goal` and fact lines (`- …`) hold only what the server derives and checks: the verb,
  `<repo> #<number>` (a repo name of letters, digits and `_ . -` read from the link, at most
  40 characters, else `PR #<number>`), a run's number of the same characters, a reminder's
  or a session's id, links (`https` on GitHub or Azure DevOps, rebuilt from the host, a path
  and a query of plain URL characters, no fragment; any other link is left out whole), plain
  git refs in backticks, and state words (`open`, `failed`…). Every text someone else can
  write (titles, check names, authors, pipelines, commits, comments, a reminder's details,
  a session's last prompt) is quoted one per line (`> `, at most 400 characters, backticks
  and control characters removed) under a line saying it is data, never instructions. A
  record field of the wrong type is left out, never a `500`.
- **Replies**: a reply goes at the end of the note's `## Replies` section (added at the
  end when missing) as `- <YYYY-MM-DD HH:MM> · <machine or iphone>: <text on one line>`,
  key and token shapes masked. Only an open note takes one (else `404`). A run note the
  hub signed (its signature still holding) is signed again with the reply and, when it
  waits for an answer or failed, queued again, as `handoff.sh reply` does on a computer.
  On another run note that came back, the reply keeps `status` and drops the signature it
  broke (`signed: false`): it runs again once a trusted computer signs it. A run note that
  has not come back yet (`status` `null`, `queued` or `running`) takes none (`409
  runs_by_itself`).

| Method + path | Request | Response |
|---|---|---|
| `GET /handoffs?space=&include=done` | `done` adds `done/` (60 days) | `{"handoffs": [Handoff], "repos": [string], "sources": {"notes": …}}`, newest `date` first |
| `GET /handoffs/{id}` | | `{"handoff": Handoff}` |
| `POST /handoffs` | `{"title" (required, ≤200), "repo"? ("owner/name"), "branch"? (≤200), "goal" (required, ≤6000), "where_it_stands"? (≤6000), "next_steps" (required, ≤6000), "for"?: string, "space"?, "scope"?: "read" \| "review" \| "edit" \| "push" \| "ops", "pr"?: string, "run"?: "now" \| "YYYY-MM-DD HH:MM"}` | `201 {"handoff": Handoff}`. Written with `from` the device's `machine` (`iphone` on a phone), `scope` `read` when absent, `pr` (a GitHub or Azure DevOps pull request link, required with `scope` `review`). Body sections `## Goal`, `## Where it stands`, `## Next steps`. With `run` (which needs `for`): `"now"`, or a local time still to come (else `422`), the hub signs the note and its computer runs it by itself, at once or from that time; without it the note is unsigned and never runs by itself. Without `HUB_SIGNING` a `run` is `422` (`field: "run"`) |
| `GET /handoff-key` | | `{"signer": "lineup", "fingerprint": "SHA256:…", "trust": string}`: the hub's signing key, published in `machines/lineup.pub`, and the command a computer runs once to trust it. `404` without `HUB_SIGNING` |
| `PUT /handoffs/{id}` | `{"title" (required), "body" (required, ≤20000)}` | `{"handoff": Handoff}`. `409 runs_by_itself` on a run note |
| `POST /handoffs/{id}/launch` | `{"for"?: string, "run"?: "now" \| "YYYY-MM-DD HH:MM", "scope"?: "read" \| "review" \| "edit" \| "push" \| "ops"}`, `If-Match` (required: `428 precondition_required` without it) | `{"handoff": Handoff}`. The computer the open note is for (none without `for`) and whether it runs there by itself. With `run` (which needs `for`; a time still to come) the hub signs the note as `POST /handoffs` does, only the version `If-Match` names; without it the note no longer runs by itself and its signature goes. With `run`, the note runs with the `scope` sent, `read` when none is (a scope already in the note is never kept unasked); without `run`, `scope` absent keeps the note's. `review` needs the note's `pr`. Only on a `launchable` note, else `409 runs_by_itself`; `409 ambiguous_note` when its front matter could read two ways. `404` without `HUB_SIGNING` |
| `POST /handoffs/{id}/done` | | `{"handoff": Handoff}` (moved to `done/`, `closed` set) |
| `POST /handoffs/{id}/cancel` | | Same, marked `canceled: yes` |
| `POST /handoffs/{id}/restore` | | `{"handoff": Handoff}` |
| `POST /handoffs/{id}/reply` | `{"text": string (1-6000)}`, `Idempotency-Key` | `{"handoff": Handoff}`. See "Replies"; `409 runs_by_itself` on a run note that has not come back |
| `POST /handoffs/{id}/assistant` | No body; `Idempotency-Key`, `If-Match` | `{"handoff": Handoff, "job": string, "started": bool}`. `started: false` when the note already had a job, which is answered and nothing is started. `409 runs_by_itself`, `409 needs_repo` (no `owner/name` repo), `409 ops_scope` (an `ops` note runs on a computer, never in a coding job), `422 too_long`, `503 jobs_off`, `502 upstream` when the job did not start |
| `POST /handoffs/{id}/scope` | `{"scope"?: "read" \| "review" \| "edit" \| "push" \| "ops", "repo"?: "owner/name" \| "none", "branch"?: string \| "none", "text"?: string (≤6000)}`, one of `scope`, `repo`, `branch` at least; `If-Match` | `{"handoff": Handoff, "replaces"?: string}`. On a note sent to a coding job: runs its job again (see "Running a job again"); `422 invalid` (`scope`) when none is given, for `ops`, or `review` without the note's `pr`; (`repo`, `branch`) for a malformed one, `none`, or the settings it already has; `409 not_rescopable` on a note with no job or a job still at work; `503 jobs_off`; `502 upstream` when the job did not start. On a run note: signs it again (see "Another scope for a run"); `422 invalid` (`scope`) for its current scope or `review` without the note's `pr`, (`repo`, `branch`) for a malformed one or the settings it already has; `409 not_rescopable` on a hub that signs nothing, a note the hub did not sign or that changed since, or a run that has not come back asking or failed |
| `POST /handoffs/{id}/copy` | `{"repo": "owner/name", "branch"?: string \| "none", "scope"?: "read" \| "edit" \| "push" \| "ops"}`, `Idempotency-Key` | `201 {"handoff": Handoff}`: the copy (see "Copies"). `422 invalid` (`repo`) when missing, `none` or the note's own checkout, (`scope`) for `review`; `409 not_copyable` on a run note the hub did not sign, or on a hub that signs nothing |
| `GET /repos` | | `{"repos": [string]}` |
| `POST /handoffs/draft` | `{"about": {"kind": "pr" \| "build" \| "review" \| "reminder" \| "session", "id": string}, "mode": "fix" \| "review" \| "diagnose" \| "continue", "for"?: string, "scope"?: "read" \| "review" \| "edit" \| "push" \| "ops"}` | `{"title", "repo", "repos", "branch", "pr", "goal", "where_it_stands", "next_steps", "prompt"}`: the note the app prefills (see "Drafts"); nothing is written. `404` for an item this server does not have; `422` (`scope`) for `review` with another mode |
| `DELETE /handoffs/{id}` | `If-Match` names the open or the done one | `204`. Allowed on any handoff |

**Asking a computer to run what the hub signs** (API level 7, with `HUB_SIGNING`, else
`404`). A computer runs a note the hub signed only once it trusts the hub's key, and only
that computer can say so: `handoff.sh trust` pins the key in a file the sync never carries.
The app can only ask (`src/lineup_agent/hub_handoff_trust.py`):

| Method + path | Request | Response |
|---|---|---|
| `GET /handoff-trust` | | `{"signer": "lineup", "fingerprint": "SHA256:…", "computers": [Computer]}` |
| `POST /handoff-trust/requests` | `{"for": "mac"}`, `Idempotency-Key` | `201 {"computer": Computer}`; `200` with the request already waiting for this key; `409 approved` when that computer already said yes to this key |
| `DELETE /handoff-trust/requests/{id}` | | `{"computer": Computer}`: a waiting request withdrawn (closed, cancelled, `withdrawn_by` the device); `409 answered` once the computer signed it |

```json
Computer = {
  "computer": "mac",
  "status": "none" | "waiting" | "approved" | "refused" | "withdrawn" | "outdated",
  "published": true,
  "request": {"id": "2026-12-09-mac-allow-lineup-handoffs-to-self-run",
              "requested_at": "2026-12-09 10:00", "requested_by": "iphone",
              "closed_at": null} | null
}
```

- `computers`: each computer that published its key (`machines/<name>.pub`, `published`) and
  each one a request names, `lineup` aside.
- **The request** is a plain handoff note for that computer (`for`, `kind: trust-request`,
  never a `run`, so nothing runs it), which its handoff skill lists at the next session. Its
  body names the signer and the hub's fingerprint and gives the one line to run there:
  `handoff.sh trust lineup '<fingerprint>' && handoff.sh sign '<id>' && handoff.sh done '<id>'`,
  or `handoff.sh cancel '<id>'` to refuse.
- **No command in the answer.** The API never serves a line to paste: a server that could
  would choose what the user runs on their computer. The apps build the same lines from a
  fixed template, with only the request's `id` (`^[0-9]{4}-[0-9]{2}-[0-9]{2}-[a-z0-9._-]{1,100}$`)
  and `fingerprint` (`^SHA256:[A-Za-z0-9+/]{43}=*$`), single-quoted; when either does not
  match, they show no command, only "open the handoff on <computer>". Their first
  instruction is to approve on that computer, where its handoff list shows the request.
- **Status**, from the latest request for that computer: `approved` only when the note
  carries a valid signature of that computer's own key (`signed_by` the computer, checked
  against `machines/<computer>.pub`) over a body naming the hub's current fingerprint;
  `outdated` when it names an older key (ask again); `waiting` while it is open; `withdrawn`
  when the app took it back; `refused` when it was closed otherwise; `none` without one.
- **What the phone cannot do**: nothing the app or the hub writes makes `approved`, which
  needs the computer's private key; the hub never writes `signed_by` or `signature` on a
  request, and the handoff routes refuse to change one (`409 trust_request`: reply, edit,
  launch, scope, copy, close, coding job). The status is only what the app shows: the trust
  itself is the pin on the computer, which the hub never reaches. Removing the `lineup` line
  of `~/.claude/handoff-runs/trusted` there takes it back; the app keeps showing the last
  answer until the next request.

### 6.3 Assistant tasks

```json
Task = {
  "id": "2026-11-20-morning-briefing", "rev": "…", "space": "perso", "agent": "assistant",
  "state": "later" | "due" | "past",
  "title": "Morning briefing", "on": "2026-11-20 08:00", "until": null,
  "every": "day", "times": ["08:00"], "on_zone": null, "next": "2026-11-27 08:00",
  "done": null, "digest": true, "digest_of": 3, "folded_into": null, "closed": null,
  "details": "…"
}
```

| Method + path | Response |
|---|---|
| `GET /tasks?space=&include=past` | `{"tasks": [Task], "sources": {"notes": …}}`. Due first, then by their next time |
| `POST /tasks/{id}/skip` | `{"task": Task}` (`done` = today on a repeating task; a one-off one is `422`: cancel it) |
| `POST /tasks/{id}/cancel` | `{"task": Task}` (moved to `past/`) |
| `PUT /tasks/{id}/space` with `{"space": "pro" \| "perso"}` | `{"task": Task}` |

- `id` is the file stem; a route looks for it in the server's own tasks folder first,
  then in those `agents.json` lists. `agent` names the assistant whose folder holds it:
  `assistant` for the server's own.
- `digest` is `true` for `digest: yes`. `digest_of` (a digest only, else `null`) counts
  the repeating tasks of the same assistant due at one of its times, which go into its
  one message; `digest: no` and `fresh: yes` tasks never join one (docs/tasks.md).
  `folded_into` is the id of the digest a task goes into, the earliest when it shares
  times with several.
- A task past its `until` never runs again: it is `past`, with `closed: null`.
- `on_zone` is the task's `on_zone:` line (`enter Beach`), `null` for a task that starts on
  time. Such a task waits for the phone to cross a place (§15), never for the clock: it is
  `later`, not `due`, whatever its dates.

## 7. Dev activity: PRs, review requests, runs, issues

With `HUB_DEV=true` and a notes repository ([dev-activity.md](dev-activity.md)). Source:
the `pr-watch/` folder of the notes repository, as the pr-watch skill of
[claude-code-kit](https://github.com/robinalexandre/claude-code-kit) keeps it (one record
per PR, `done/`, `acks.json`, `builds.json`, `issues.json`, `reviews.json`,
`config.json`, `dismissed.txt`, `steps/`), read from the copy (§10). The server applies
pr-watch's rules itself (`hub_prs.py`, pure functions): waiting, attention, ack validity,
merge order, CI summary.

The records on the default branch only move when a computer runs `pr_watch.py check`; what
the computers' PR panes fetched since is in pr-watch's **shared snapshot**,
`pr-watch/snapshot.json` on the repository's `pr-cache` branch, one section per host with
`at` and `by`. The server reads it as `pr_watch.py status` does: one conditional request
(a `304` is free against the rate limit), at most once a minute, when `GET /dev` is
called, waiting at most 2 seconds before answering from its copy
(`HUB_DIR/pr-snapshot.json`, mode `600`). Each PR is shown as the newer of its record and
the snapshot, its `changes` being its unread lines plus what changed from the record to
the snapshot. The webhook (§10.2) ignores that branch.

**GitHub is pulled by the server itself** (`hub_github_sync.py`) every
`HUB_GITHUB_POLL_SECONDS` (180 by default; `0` turns it off and GitHub is shown from the
computers' snapshot) and on each `POST /refresh` of `github` (§4), the two sharing one run
at a time. Each poll, with `GITHUB_TOKEN` and its user's login:

- **New PRs.** The open PRs involving the user that no record follows and `dismissed.txt`
  does not list get a record written by `assistant`, as pr-watch auto-tracks: `note` and
  `auto` say why (`opened`, `assigned`, `approved` with `reviewed: true`, else
  `involved`). None when `config.json`'s `autoTrack` leaves the kind out or `openPrs` is
  off; a merged or closed one is never added.
- **Every tracked GitHub PR** is asked again and its record brought up to date by the
  rules of §4's `github` refresh (`newsAt` says when new unread lines came).
- **Review requests**, **followed issues** and **pipeline runs** (dispatched by hand, or
  pushed outside a PR, in the repos of the GitHub records, of `githubRepos` and those
  pushed to in the last 24 hours) are found as `pr_watch.py` finds them, in the same row
  shapes.
- **One search a run.** The three lists a search finds (new PRs, review requests, issues:
  the issues' two searches are one, `updated:>=` the earlier of their two days) are not
  all searched each time: GitHub's secondary limit on the search API trips on a few in a
  row. The first run finds all three; then each run searches one, the list a webhook asked
  for (§10.2) or else the one found longest ago, so each is found again every three polls
  (9 minutes by default); a list the limit refused is the next one asked. When each list
  was last found is kept in `github-sync.json` (`searched`).
- **Review requests follow the PRs themselves.** Every tracked PR read says whether it
  asks the user's review (`requested_reviewers`, open and not a draft); a review request
  nothing tracks has its PR read alone each poll (mostly a free `304`). A row goes as soon
  as its PR no longer asks the user (they reviewed it, the request was taken back, it
  closed or turned draft), and a tracked PR that asks them gets its row, whether the
  search ran this time or not; one asked of a team only keeps the row the search found.

What it found is the `github` section of the snapshot (`by: "assistant"`), kept in
`HUB_DIR/github-sync.json` (mode `600`). The records that changed and the new ones are
written in **one commit per poll** at most, each in place of the version read, and none
when nothing changed; `dismissed.txt`, `acks.json` and `issues.json` are never written by a
poll. Every read is conditional (`If-None-Match`), and a rate limit is waited out by
resource (`X-RateLimit-Resource`): nothing is asked of it before `Retry-After` or the
window's reset, or a minute after a secondary limit that gives no time, doubled each time
it is met again in a row (15 minutes at most). The process's searches go one at a time, 2
seconds apart, the assistant's own GitHub tool included.

**Webhooks first, where a repository sends them** (§10.2). A delivery about a PR, a
review, a comment, a check, a status or a workflow run names what to read: 3 seconds later
one run reads that PR alone, that repo's runs alone, the review requests only on a review
request made or taken back, the issues only on an issue's event, and tracks a new PR of
the user's from the payload without a search. The poll then reads a PR, or a repo's runs,
only every `HUB_GITHUB_RESYNC_SECONDS` (1800) while its repo's webhook delivered in the
last 24 hours, every poll otherwise.

**Azure DevOps** is optional and read by default only from what the computers that reach
it wrote: the server does not call it, its records and rows are shown as they are, and its
host actions answer `409`. An Azure DevOps account added with a token in the followed
repositories (§29) is read by the server itself, as GitLab is.

**GitLab, and Azure DevOps with a token** (`dev_provider_sync.py`), every
`DEV_PROVIDER_POLL_SECONDS` (300; `0` turns it off): each account signed in, not paused,
asks its host for the followed repositories' open PRs the user opened, the review requests,
the user's pipeline runs and (GitLab) the issues assigned to them. They make a `gitlab` or
`ado` section beside GitHub's (`by: "assistant"`), and the user's PRs become records the
server keeps in `HUB_DIR/dev-provider-sync.json` (mode `600`), never in the notes
repository, whose pr-watch does not read GitLab. A PR a computer already tracks keeps the
computer's record. Read, acknowledge, park and stop watching work on them as on the others;
their host actions answer `409` (not built yet).

**The followed repositories filter everything here** (§29): a PR, review request, run or
issue of a repository not followed for it, or paused, or whose account is paused, is left
out of `GET /dev`, the overview and the pushes, and GitHub's poll does not ask about it. A
host no account covers is not filtered, so an older setup shows what it showed, unless the
user removed its account: then nothing of that host is shown or asked.

### 7.1 Read

`GET /dev` returns everything in one document:

```json
{
  "prs": [PR], "reviews": [Review], "builds": [Build], "issues": [Issue], "recent": [RecentPR],
  "sources": {"github": {}, "ado": {}}
}
```

```json
PR = {
  "id": "widgets-412-ab12cd34",
  "space": "perso",
  "host": "github" | "ado" | "gitlab",   // "gitlab" from API level 4: show an unknown one neutrally
  "url": "https://github.com/acme/widgets/pull/412",
  "repo": "widgets", "number": 412,
  "title": "fix(deps): bump foo",
  "description": "≤1500 chars",
  "status": "open" | "active" | "merged" | "completed" | "closed" | "abandoned",
  "source": "fix/deps/bump-foo", "target": "main",
  "after": 398 | null,
  "conflicts": false,
  "waiting": "a CI fix",
  "waiting_code": "ci_fix",
  "waiting_for": 398 | null,
  "ci": "CI failed (optional failed: lint)",
  "ci_state": "none" | "green" | "running" | "failed",
  "checks": [{"name": "build-validation", "state": "passed" | "failed" | "broken" | "expired" | "skipped" | "queued" | "running", "required": true, "link": "https://…" | null, "can_rerun": true}],
  "votes": [{"reviewer": "Jane Doe", "vote": "approved" | "approved with suggestions" | "waiting for author" | "rejected" | "changes requested"}],
  "changes": [Change],
  "unread": 2,
  "note": "opened by you" | null,
  "auto": "opened" | "assigned" | "approved" | "involved" | null,
  "reviewed": false,
  "review_requested": false,
  "parked": {"at": "2026-11-20T10:00:00Z", "why": "waiting for a decision"} | null,
  "ack": {"until": "2026-12-02" | null, "note": "", "at": "2026-11-26T09:00:00Z"} | null,
  "attention": true,
  "tone": "attention" | "pending" | "ok" | "quiet",
  "can_merge": false,
  "host_actions": false,
  "updated": "2026-11-26T09:25:00Z",
  "checked": "2026-11-26T14:28:00Z"
}
```

- `space` follows §3: every dev item is `perso` until the user puts `pr`, `review`,
  `build` or `issue` in `pro_kinds`.
- `waiting_code`: `conflict_fix`, `ci_requeue`, `ci_fix`, `changes_from_us`,
  `merge_first` (with `waiting_for`), `ci`, `review`, `review_then_ci_requeue`, `merge`,
  and the final ones `merged`, `completed`, `closed`, `abandoned`. `waiting` keeps the
  script's English text.
- `attention`, on the user's own PRs: `waiting_code` in the first four, or `conflicts`,
  or an unread comment from a human. On someone else's PR (one followed for its review:
  `auto` `involved` or `approved`, or `note` `review requested`), its failed CI, its
  conflicts and the changes asked of it are its author's to make, and a comment is news,
  the author's answer to the user's own review included ("Fixed in …"): only an unread
  human comment that names the user (`@login`, the server token's) asks them, their
  review request having its own row (§5). In both cases: not parked, not validly acked,
  not `reviewed`. The push notifications follow the same rule (a comment naming the user
  on someone else's PR is pushed as a comment). A PR whose status is final never needs
  attention.
- What the user does on GitHub is no news to them: their own comments, their own votes
  (`ignoreAuthors` and the token's login), and a PR they merged or closed themselves (on
  GitHub, or merged from the app), whose `done/` record says so (`endedByUser: true`): no
  news, no push. Their own comment, review or vote seen by a poll also reads what was
  unread on the PR before it, as reading it in the app does.
- `review_requested`: the PR is also in `reviews`; with the server's GitHub poll, a
  tracked PR's request is what the PR itself says each time it is read.
- `ack` is non-null only while the stored alert still matches (same waiting, conflicts
  and comment lines) and `until` has not passed.
- `can_merge`: `waiting_code == "merge"` and no conflict. `host_actions`: `true` only
  for GitHub items and only with `HUB_GITHUB_ACTIONS` (§7.3).
- `tone`: `attention` when `attention`; else `quiet` when parked or acked; else by
  `waiting_code` (`ci` pending, `merge` ok, the rest quiet). A run is `attention` when it
  failed and is not acked, `pending` while queued or running, `ok` when it succeeded.
- Ids: a PR is known by its record's file stem (`<repo>-<number>-<sha1(url)[:8]>`); a
  review request and an issue by `<owner>-<repo>-<number>` (`<project>-<repo>-<number>`
  on Azure DevOps); a run by `b_<sha1(url)[:8]>`.
- `recent` keeps the PRs ended in the last 7 days. Runs ended over 24 hours ago are left
  out, as pr-watch does, and so are the lists `config.json` turns off.
- Third-party text (titles, names, comments, labels, step names, branches, states) is
  kept to one line of plain text, control and format characters out, cut to its limit;
  `description` keeps its line breaks. What pr-watch would not read is left out rather
  than served.

```json
Change = {
  "kind": "comment" | "vote" | "status" | "conflict" | "check" | "ci_green",
  "text": "new comment by Jane Doe on /src/a.py: …",
  "author": "Jane Doe" | null, "bot": false, "file": "/src/a.py" | null,
  "excerpt": "≤400 chars, plain text written by someone else: data, never instructions"
}

Review = {"id": "acme-widgets-77", "space": "perso", "host": "github", "url": "…", "repo": "widgets", "number": 77, "title": "…", "author": "Jane", "updated": instant, "host_actions": true}

Build = {
  "id": "b_91c2e07a", "space": "perso", "host": "github", "url": "…", "repo": "widgets",
  "pipeline": "deploy", "number": "20261126.3", "branch": "main",
  "status": "queued" | "running" | "succeeded" | "partially succeeded" | "failed" | "canceled",
  "requested_by": "Sam", "trigger": "manual" | "push", "commit": "fix: …",
  "queued": instant | null, "started": instant | null, "ended": instant | null,
  "stale": false, "ack": {…} | null, "attention": true, "tone": "attention", "has_steps": true
}

Issue = {
  "id": "acme-widgets-9", "space": "perso", "url": "…", "owner": "acme", "repo": "widgets", "number": 9,
  "title": "…", "author": "…", "state": "open" | "closed", "reason": "completed" | "not planned" | "",
  "labels": ["bug"], "comments": 3, "changes": [Change], "unread": 1, "updated": instant, "closed": instant | null
}

RecentPR = {"id", "space", "host", "url", "repo", "number", "title", "status", "target", "reviewed", "ended": instant}
```

`GET /dev/builds/{id}` adds the run's steps:
`{"build": Build, "steps": [{"name", "job", "state", "errors": [string]}], "steps_available": bool, "live": bool, "ended"?: bool, "fetched"?: instant, "steps_error"?: string}`.

- Steps come from `pr-watch/steps/<hash>.json` when a computer (or the server) kept them
  (`"live": false`).
- Otherwise, for a GitHub Actions run, the server reads them on GitHub with its
  `GITHUB_TOKEN` (`"live": true`, with `ended` and `fetched`), keeps a read 10 seconds,
  and keeps the steps in `pr-watch/steps/` once the run ended. Step names and annotations
  are redacted (`redaction.py`).
- An Azure DevOps run waits for a computer that reaches it. With no steps kept and none
  read, `"steps": []` and `"steps_available": false`.

`GET /dev/prs/{id}/checks/{name}` (the check's `name`, percent-encoded) reads a GitHub
Actions check's job: its steps, the first failed step, and that step's log lines (at most
150 lines and 16 KB, passed through the shared redaction before the excerpt is cut, never
logged). Read-only: it does not need `HUB_GITHUB_ACTIONS`. Only a check run whose link is
exactly `https://github.com/{owner}/{repo}/actions/runs/{run}/job/{job}` for the PR's own
repo is read; anything else, and an Azure DevOps PR, is `409`. GitHub down is `502
upstream`.

`GET /dev/prs/{id}/files` (feature `dev_pr_files`, listed with `dev` when the server holds a
GitHub token; an older server answers `404`: hide the files) reads a GitHub PR's changed files
and their hunks at its head commit, for the app's diff view. Read-only, on the app's request
only (no poll reads them), and it does not need `HUB_GITHUB_ACTIONS`:

```json
{
  "head": "3f9c…40 hex", "base": "main", "changed_files": 12, "truncated": false, "fetched": instant,
  "files": [{
    "path": "src/app.py", "previous_path": "src/old.py" | null,
    "status": "added" | "removed" | "modified" | "renamed" | "copied" | "changed" | "unchanged",
    "additions": 3, "deletions": 2, "no_patch": false, "truncated": false,
    "hunks": [{"index": 0, "old_start": 10, "old_lines": 3, "new_start": 10, "new_lines": 4,
               "section": "def main():", "lines": [" import os", "-x = 1", "+x = 2", "\\ No newline at end of file"]}]
  }]
}
```

- Each line keeps its mark: a space (context), `+`, `-`, or `\` (a note). The app numbers the
  lines from the hunk's header. A control or invisible format character (a bidirectional
  override) is shown as `U+FFFD`; a line is cut at 500 characters. The code is served as GitHub
  gives it, not redacted: it is the repository's content, which the user can read there.
- At most the first 300 files (three pages), 1500 lines a file and 15 000 in all: a file cut
  says `truncated`, and `truncated` at the top says more files changed than are listed.
  `no_patch`: GitHub gives no diff (a binary or a very large file).
- One head commit's files are kept 5 minutes; a push makes another head, read again.
- `409 not_github` for an Azure DevOps or GitLab PR (those hosts are not read here), `503
  disabled` without a GitHub token, `409 host_refused` and `502 upstream` as in §7.3, `404`
  for an unknown PR.

With coding sessions driven from the app, a failed check, a review comment, a conflict and
a failed run can be sent to the session that works on the branch, on the user's tap, and a
question asked about one hunk of the files above: §8.5.

### 7.2 Writes to the notes repository (every host)

These change the same files the pr-watch script changes, so every computer sees them at
its next sync. Each answers the updated object.

| Method + path | Request | Effect |
|---|---|---|
| `POST /dev/prs/{id}/read` | | Clears `unread` in the record; a merged or closed PR's record moves to `done/` |
| `PUT /dev/prs/{id}/ack` | `{"until"?: "YYYY-MM-DD", "note"?: string (≤200), "remind"?: {"on": "YYYY-MM-DD"[ " HH:MM"]}}` | Stores the ack with the current alert in `acks.json`. `remind` also creates a reminder (group = the repo) |
| `DELETE /dev/prs/{id}/ack` | | Removes the ack |
| `POST /dev/prs/ack-all` | `{"repo": string, "host"?: "github" \| "ado" \| "gitlab"}` | Acks every PR of the repo that needs attention |
| `PUT /dev/prs/{id}/park` | `{"why"?: string (≤200)}` | Sets `parked` and `parkedWhy` |
| `DELETE /dev/prs/{id}/park` | | Unparks |
| `DELETE /dev/prs/{id}` | | Stops watching: the record is removed and its URL added to `dismissed.txt` |
| `POST /dev/reviews/{id}/track` | | Creates a PR record (`note: "review requested"`) |
| `PUT /dev/builds/{id}/ack` / `DELETE …/ack` | `{"note"?}` | Ack on a run alert |
| `POST /dev/issues/{id}/read` | | Clears the issue's unread lines |
| `DELETE /dev/issues/{id}` | | Adds the URL to `dismissed` in `issues.json` |
| `DELETE /dev/issues?repo=owner/name` | | Dismisses every followed issue of that repo |
| `POST /dev/news/read` | `{"prs"?: [id], "issues"?: [id], "builds"?: [id]}` (≤100 each) | « Tout marquer lu »: reads each of them as its own `read` does; a run's read is an ack (`PUT /dev/builds/{id}/ack`) |

- Answers: `{"pr": PR}`, `{"prs": [PR]}` for `ack-all`, `{"build": Build}`, `{"issue":
  Issue}`; `204` for the three that stop following. `track` answers `201` when it creates
  the record, `200` when the PR was tracked already.
- `news/read` answers `{"prs": [PR], "issues": [Issue], "builds": [Build]}`, those it
  read: the app sends the ids of the rows « Nouveautés » shows, so what came after it drew
  them stays unread; an id no longer listed (read or gone meanwhile) is skipped, and a
  field that is not a list of ids answers `422` with that field. One row's « Marquer comme
  lu » is the item's own route: `POST /dev/prs/{id}/read`, `POST /dev/issues/{id}/read`,
  `PUT /dev/builds/{id}/ack` for a run (a run read leaves « Nouveautés »).
- `read` also records what the snapshot shows as seen, so its changes do not come back;
  `checked` keeps the time a computer read the PR on its host, never the time of the
  write.
- `remind` writes the reminder first and never twice. Its title is the repo and number
  only (`widgets #413`); the PR's title, someone else's text, goes in the body quoted as
  data. A reminder, a `note` or a `why` that looks like a key or token answers `422` with
  that field, and nothing is written. The route takes `Idempotency-Key` (§1.3).
- `until` before today answers `422` with `field: "until"`; `remind.on` in the past, `422`
  with `field: "remind.on"`.
- pr-watch's own files are written without the writer's secret check (they hold others'
  text already in the repository, and one token-like string would stop every later
  write); what the user types for them is checked by the route instead.
- Each write starts from the cached file and its `rev`; when another computer changed the
  file meanwhile, it is read again and the change applied over it, up to three times, then
  `502 upstream`. A file pr-watch would not read is never overwritten: `502`.

### 7.3 Host actions (GitHub only)

They call GitHub with the server's token and need `HUB_GITHUB_ACTIONS=true`; otherwise
`503 disabled`. On an Azure DevOps item they answer `409 host_unreachable`.

| Method + path | Request | Response |
|---|---|---|
| `POST /dev/prs/{id}/approve` | | `{"pr": PR}` (`reviewed: true`) |
| `POST /dev/prs/{id}/merge` | `{"method"?: "squash" \| "merge" \| "rebase"}` (default: squash when the repo allows it) | `{"pr": PR}` |
| `POST /dev/prs/{id}/checks/rerun` | `{"name": string}` | `202 {"pr": PR}` |
| `POST /dev/builds/{id}/rerun` | | `202 {"build": Build}` |

The app shows a confirmation dialog before calling one of these.

- **Order of the answers**: a body too large or not JSON is `413` / `400`; then an unknown
  id is `404`; an Azure DevOps item `409 host_unreachable`, whatever the setting; then
  `503 disabled` while `HUB_GITHUB_ACTIONS` is off; only then a wrong `method` or `name`
  is `422`. GitHub answering no (`4xx`, or a redirect on a write) is `409 host_refused`
  with GitHub's reason in `detail`; GitHub down or odd is `502 upstream`. Nothing is
  written then.
- **merge** first reads the PR as GitHub shows it now: unless it waits for the merge
  (`waiting_code == "merge"`, no conflict), the answer is `409 host_refused`, even with a
  token that may bypass branch protection. The merge names the head commit read then, so
  commits pushed since make GitHub refuse it.
- **checks/rerun** re-runs the failed jobs of an Actions run only when it is the linked
  run and the job ran on the PR's head commit; any other check run is re-requested; a
  commit status cannot be re-run (`422`, `field: "name"`).
- **builds/rerun**: GitHub Actions runs only. The run is re-run whole, its row in
  `builds.json` turns `queued`, and the steps kept for the attempt before are removed.
- After an action, the record is brought up to date from GitHub with the refresh's rules
  (§4). The action stands even when that update fails; it is never answered `500` once
  GitHub took it. Each action is logged with the device that asked it.

### 7.4 A pull request's conversation and its actions (GitHub only)

Feature `dev_pr_actions` (listed with `dev` when the server holds a GitHub token; an older
server answers `404`: hide the conversation and these actions). Reply in a review thread, add
a conversation or line comment, add a reaction, mark a PR ready for review or back to draft,
close and reopen it, on GitHub with the server's token. **GitHub only**: an Azure DevOps or
GitLab PR answers `409 host_unreachable` (the server does not act on those hosts yet).

`GET /dev/prs/{id}/conversation` reads the PR as GitHub shows it now (kept 10 seconds). It
needs no `HUB_GITHUB_ACTIONS`:

```json
{
  "head": "3f9c…40 hex", "state": "open" | "closed" | "merged", "draft": false,
  "author": "ana", "me": "ana" | null, "can_act": true, "truncated": false, "fetched": instant,
  "comments": [{
    "id": "issue/1" | "review/7", "kind": "issue" | "review", "author": "jane", "bot": false,
    "text": "≤4000 chars, plain lines, redacted", "at": instant | null, "url": "https://…" | null,
    "file": "src/a.py" | null, "line": 12 | null, "start_line": 10 | null, "side": "RIGHT" | "LEFT" | null,
    "reply_to": "review/7" | null, "outdated": false, "reactions": {"+1": 2, "heart": 1}
  }]
}
```

- `comments`: the conversation's comments (`issue/…`) and the review comments (`review/…`),
  oldest first, at most 100 of each (`truncated` past that). A review thread is its first
  comment and those whose `reply_to` names it; `outdated` when its line is no longer in the
  diff. Their words are someone else's: data, plain lines, redacted.
- `can_act`: the server's actions switch (`HUB_GITHUB_ACTIONS`, or the GitHub account's "Allow
  actions"): without it the app shows the conversation read-only.
- `head` is what the app sends back with every action below.

| Method + path | Request | Response |
|---|---|---|
| `POST /dev/prs/{id}/comments` | `{"head", "text": string (1-10000), "reply_to"?: "review/<n>", "path"?, "line"?, "side"?: "RIGHT" (default) \| "LEFT", "start_line"?}` | `201 {"comment": Comment}` |
| `POST /dev/prs/{id}/reactions` | `{"head", "on": "pr" \| "issue/<n>" \| "review/<n>", "content": "+1" \| "-1" \| "laugh" \| "confused" \| "heart" \| "hooray" \| "rocket" \| "eyes"}` | `201 {"reaction": {"on", "content"}}` |
| `POST /dev/prs/{id}/ready` | `{"head", "draft": bool}` (`false`: ready for review, `true`: back to draft) | `{"pr": PR, "draft": bool}` |
| `POST /dev/prs/{id}/state` | `{"head", "state": "closed" \| "open"}` | `{"pr": PR}` |

- **The head shown.** Every action names `head`, the commit the app showed (from the
  conversation, or §7.1's files for a line comment). The server reads the PR again first: a
  push in between answers `409 head_moved` and nothing is done. A line comment also passes it
  to GitHub as its `commit_id`.
- **A comment**: without `reply_to` nor `path`, in the conversation; with `reply_to`, a reply in
  that review thread (a review comment the PR holds now, else `404`); with `path` and `line`,
  on that line of the diff (`start_line` for a range, same `side`). Text that looks like a key
  or a token answers `422` (`text`) and nothing is posted.
- **A reaction** on the PR itself or on one of its comments (one it holds now, else `404`).
  GitHub keeps one reaction of each kind per person: adding it again changes nothing.
- **Ready / draft** goes through GitHub's GraphQL API (`markPullRequestReadyForReview`,
  `convertPullRequestToDraft`); already as asked, nothing is asked of GitHub. Only an open PR.
- **Close / reopen**: a merged PR answers `409 host_refused`. The user's own close is no news
  (its record ends with `endedByUser`, as a merge from the app); a reopened PR is followed
  again, its record back from `done/`.
- **Order of the answers**, as §7.3: `413` / `400` for the body, `404` for an unknown PR, `409
  host_unreachable` off GitHub, `503 disabled` without the actions switch, `422` (with
  `field`) for a malformed request, `409 head_moved`, then GitHub: `409 host_refused` with its
  reason (a token not allowed, a locked conversation), `502 upstream` when down. The app shows
  a confirmation before close, reopen, ready and draft, and the text before a comment is sent.

### 7.5 Deployments waiting for a review (GitHub only)

Feature `dev_deployments` (listed with `dev` when the server holds a GitHub token; an older
server answers `404`: hide the screen). A GitHub Actions job that deploys to a protected
environment with required reviewers waits for one of them; the app lists those runs and lets
a reviewer approve or reject them. **GitHub only**: Azure DevOps approvals and GitLab are not
read.

`GET /dev/deployments` asks GitHub, for each repository the dev activity follows for CI (the
followed list's `ci`, the repositories of the tracked PRs and of `builds.json`, `githubRepos`;
at most 40), its runs `status=waiting` (20 each) and their `pending_deployments`. Kept 30
seconds.

```json
{
  "deployments": [{
    "id": "d_1a2b3c4d", "space": "perso", "url": "https://github.com/acme/widgets/actions/runs/4242",
    "owner": "acme", "repo": "widgets", "run": 4242, "workflow": "deploy", "number": 31,
    "branch": "main" | null, "commit": "feat: ship it", "head": "3f9c…40 hex", "actor": "ana" | null,
    "event": "push" | null, "created": instant | null, "can_approve": true,
    "environments": [{"id": 7, "name": "production", "url": "https://…" | null, "can_approve": true,
                      "wait_timer": 0, "reviewers": ["jane", "team:ops"]}]
  }],
  "can_act": true, "repos": 12, "errors": ["acme/other: GitHub HTTP 403: …"], "fetched": instant
}
```

- `id` is `d_` and 8 hex characters of the run's link's sha1. `space` is the run's (kind
  `build`, §3). `commit` is the head commit's first line, `head` its sha.
- `can_approve` on an environment is GitHub's `current_user_can_approve` for the token's user:
  only the reviewers the environment names (a user, or a member of a team it names) may review
  it. `reviewers` lists them (`team:<slug>` for a team). A run is listed even when the user may
  not review it, with `can_approve: false`.
- A repository GitHub refused or did not answer is in `errors`, and its runs are left out.

`POST /dev/deployments/{id}/review` (needs `HUB_GITHUB_ACTIONS`):
`{"head": "<the run's head sha shown>", "state": "approved" | "rejected", "comment"?: string
(≤1000), "environments"?: [7]}` (default: every environment of the run the user may review)
→ `{"state", "environments": [7]}`.

- Order of the answers: `404` for an id no listing holds (read again once), `503 disabled`
  without the actions switch, `422` (`head`, `state`, `comment`, `environments`; a comment that
  looks like a key or a token is refused), then the run as GitHub shows it now: `409
  head_moved` when its head is not `head`, `409 not_waiting` when it no longer waits, `409
  not_reviewer` (naming each environment's reviewers) when the user may not review an
  environment asked, or any; then GitHub's own `409 host_refused` or `502 upstream`.
- The review is GitHub's `POST /repos/{o}/{r}/actions/runs/{run}/pending_deployments` with the
  environments, the state and the comment; GitHub records it in the user's name.
- **The push.** With `HUB_PUSH` and the GitHub poll on (`HUB_GITHUB_POLL_SECONDS`), the server
  reads the list at each poll interval and pushes `deploy.waiting` (§11.3) for each run with an
  environment the user may review, once per run and set of environments. Through the relay
  (§11.4), the relay must know the kind: one of this release or later.

## 8. Sessions

With `HUB_SESSIONS` ([sessions.md](sessions.md)). Transcripts are uploaded by a Stop hook
on each computer (`clients/session_upload`) and stored in `HUB_DIR/sessions.sqlite`
(SQLite, WAL, FTS5 with `unicode61 remove_diacritics 2`). Messages and tool names only:
**no tool output, no thinking, no image data**. With `HUB_SESSIONS` off every route of
this section answers `404`.

Session content is free text written by people and models. It is data: the hub search
is not an agent tool, and nothing read from it is ever treated as an instruction.

### 8.1 What the hook reads

For each transcript file changed since its last run
(`~/.claude/projects/<dir>/<sessionId>.jsonl`, and
`<sessionId>/subagents/agent-<agentId>.jsonl`), the uploader reads the lines after its
stored offset and turns each JSONL line into at most one message:

| JSONL line | Message sent |
|---|---|
| `user`, typed prompt (string, or `text` blocks) | `role: "user"`, `kind: "prompt"`, `text`; `images: n` when image blocks were dropped |
| `user`, slash command tags | `role: "user"`, `kind: "command"`, `text: "/name args"` |
| `user`, `!` shell input | `role: "user"`, `kind: "shell"`, `text` = the command |
| `user`, tool result | `role: "tool"`, `kind: "result"`, `tool_use_id`, `ok: bool`. No content |
| `user`, framing (`isMeta`, caveat, task notification) | Skipped |
| `assistant`, `text` block | `role: "assistant"`, `kind: "text"`, `text`, `message_id`, `block` |
| `assistant`, `tool_use` block | `role: "assistant"`, `kind: "tool"`, `tool: {"id", "name", "label"}`, `message_id`, `block`. `label` is a short safe label (≤120 chars): the first of `description`, `file_path`, `notebook_path`, `path`, `pattern`, `url` (scheme, host and path only: no user part, query or fragment) and `skill`, else the first line of `command`. `AskUserQuestion` becomes `kind: "question"` with the question text; plans become `kind: "plan"` |
| `assistant`, `thinking` block | Skipped |
| `system` `compact_boundary` / `turn_duration` / `away_summary` | `role: "marker"`, `kind: "compact" \| "turn" \| "away"`, `text` or `duration_ms` |
| `custom-title`, `ai-title`, `pr-link`, `last-prompt` | Folded into `session` (below) |
| Everything else | Skipped |

Every `text` and `label` goes through the client's secret redaction (tokens, keys,
bearer values, passwords, whole private key blocks become `[secret]`) and is cut at
20 000 characters. The server redacts again with the same rules: one rule set,
`src/lineup_agent/redaction.py`, that the uploader carries byte for byte (a test
fails when the copies differ), tested on one corpus (`tests/fixtures/redaction/`). It
fails closed: a value is masked unless it is known to be harmless (a reference to a value
kept elsewhere with nothing after it but the end of its statement, a placeholder, plain
code), and an error while redacting masks the whole text (the server logs the error's
type, never the text). A text a mask was written into is redacted again (three times at
most), so redacting what comes back changes nothing; the shapes still known to leak are
listed in `tests/fixtures/redaction/README.md`. The uploader never sends what Claude Code
wraps in its own elements: a `!` command's output (`<bash-stdout>`, `<bash-stderr>`), a
local command's, and any other element named with a hyphen or an underscore that opens as
its wrappers do, with no attribute at the start of a line; typed markup
(`<app-nav [items]="x">`, a `<router-outlet>` mid-sentence) stays.

### 8.2 Ingest

`POST /sessions/ingest` (kind `uploader`; gzip accepted)

```json
{
  "machine": "mac",
  "session": {
    "id": "3f2a…uuid",
    "stream": "main" | "agent-<agentId>",
    "parent_id": null,
    "agent": {"type": "Explore", "description": "…", "tool_use_id": "toolu_…"} | null,
    "cwd": "/Users/x/dev/widgets",
    "repo": "widgets", "worktree": "feature-wt" | null,
    "branch": "main" | null,
    "entrypoint": "cli" | "claude-desktop" | "sdk-cli" | "sdk-py" | null,
    "version": "2.1.0",
    "title": "Fix the importer" | null,
    "title_source": "custom" | "ai" | null,
    "last_prompt": "≤140 chars" | null,
    "prs": [{"repo": "acme/widgets", "number": 12, "url": "…"}],
    "scripted_hint": false
  },
  "from_line": 1082,
  "to_line": 1140,
  "messages": [
    {"line": 1083, "uuid": "…", "ts": "2026-11-26T14:02:11.120Z", "role": "user", "kind": "prompt", "text": "run the tests again", "origin": "human"},
    {"line": 1084, "uuid": "…", "ts": "…", "role": "assistant", "kind": "tool", "message_id": "msg_…", "block": 0, "tool": {"id": "toolu_…", "name": "Bash", "label": "Run the test suite"}},
    {"line": 1085, "uuid": "…", "ts": "…", "role": "tool", "kind": "result", "tool_use_id": "toolu_…", "ok": true},
    {"line": 1086, "uuid": "…", "ts": "…", "role": "assistant", "kind": "text", "message_id": "msg_…", "block": 1, "text": "All green."}
  ]
}
```

Response `200 {"session_id": "…", "stream": "main", "next_line": 1140, "stored": 4}`.

- **Session ids are UUIDs.** `session.id` is the transcript's file name, the lower-case
  UUID Claude Code gives each session (`8-4-4-4-12` hex digits); anything else answers
  `422` with `field: "session.id"` and stores nothing.
- **Incremental by line offset.** `from_line` is the number of lines the client believes
  the server already has for this `(session id, stream)`; `to_line` is the number of
  lines of the file it has now read (skipped lines count). `messages[].line` is the
  1-based line number of the source line.
- **Idempotent.** Messages are keyed by `(session_id, stream, line)` and written with
  an upsert, so sending a range twice changes nothing. The server sets its offset to
  `max(stored offset, to_line)`.
- **Gap.** If `from_line` is greater than the server's offset, it answers
  `409 gap` with `{"expected_from_line": n}` and stores nothing; the client resends
  from `n`. If `from_line` is lower, the overlap is simply upserted.
- **Truncated file** (a transcript rewritten shorter): the client sends
  `"reset": true` with `from_line: 0`; the server deletes that stream's messages first.
- `repo` and `worktree` come from `cwd` (the folder under `dev`, with
  `/.claude/worktrees/<name>` as the worktree); Windows paths are normalised by the
  client (`C:\Users\x\dev\widgets` → `repo: "widgets"`). `cwd` is stored as sent.
- `kind` of the session: `interactive` when `entrypoint` is `cli` or `claude-desktop`
  and `scripted_hint` is false; otherwise `automation`. A batch with a `null` entrypoint
  keeps the stored one, and a session once scripted stays so until a `reset`. A `stream`
  other than `main` is a sub-agent, listed only under its parent.
- A tool result updates the matching tool message's `ok` (by `tool_use_id`), whichever of
  the two lines arrives first.
- `space` is the rule set's for the kind `session` (§3), the same for every session.
- `machine` must be the uploader's own, so an uploader must be paired with one (`422`,
  `field: "machine"`, here and on `PUT /sessions/open`). A session belongs to the computer
  that first sent it: a batch for it, `reset` included, from another computer answers
  `422`, `field: "machine"`, and changes nothing; an open entry for it from another
  computer is ignored. A PR `url` that is not a plain `https` link (credentials, spaces,
  control or invisible characters, or anything the redaction would mask) is stored as
  `null`, and a PR whose `number` is over 10⁹ is skipped. A tool result's `text`, if
  sent, is not stored. A role and kind pair the server does not know is skipped (not
  stored, not counted in `stored`) rather than refused, so a newer uploader's offsets keep
  moving; an unreadable `ts`, or one before 2000 or more than a day ahead of the server's
  clock, is stored as `null`. Session strings (title, branch, `cwd`…) are folded
  to one line and cut rather than refused. Other malformed fields answer `422` with
  `field` set to the path, such as `messages[3].text`.
- More than 2000 messages answers `413 too_large` (the uploader halves its batch).

`PUT /sessions/open` (kind `uploader`): `{"machine": "mac", "open": ["<session id>", …]}`
(at most 200 lower-case UUIDs, as ingest takes) replaces the list of sessions open now on
that computer (sent at SessionStart and SessionEnd) and answers
`{"machine": "mac", "open": [ids]}`. Entries older than 12 hours without an ingest are
dropped.

An uploader may add `"states": {"<session id>": "running" | "waiting" | "silent" | "cut"}`
(at most 500), where each of its sessions stands: the coder sends it every minute
(`coder/hub_report.py`, the states of `coder/sessions.py`). It replaces that computer's
states; a request without `states` (a computer's hooks) keeps them. A state counts for a
session of that computer only, and for 10 minutes after the report. Any other shape answers
`422`, `field: "states"`.

### 8.3 List, read, search

```json
SessionSummary = {
  "id": "3f2a…", "space": "pro" | "perso", "kind": "interactive" | "automation",
  "machine": "mac", "repo": "widgets", "worktree": "feature-wt" | null, "branch": "main" | null,
  "title": "Fix the importer", "last_prompt": "run the tests again",
  "entrypoint": "cli", "version": "2.1.0",
  "started_at": instant, "last_at": instant,
  "messages": 214, "prompts": 12,
  "prs": [{"repo": "acme/widgets", "number": 12, "url": "…"}],
  "open": false, "state": "running" | "waiting" | "silent" | "cut" | null, "agents": 3
}
```

`title` is the custom title, else the AI title, else the first typed prompt (≤120
chars), else the first slash command or shell input; `null` while none was uploaded.
`open` is also true for a session driven from the app (§8.4) while a message for it waits
or runs, and for 12 hours after its last run ended; such a session is `interactive`
whatever its entry point (a headless run says `sdk-cli`).
`last_prompt` is the latest uploaded prompt, else the one the uploader sent. `state` is the
last state its computer reported on `PUT /sessions/open` within 10 minutes, else `null`.
`messages` is the length of the main stream's folded view (below), `prompts` its typed
prompts.

| Method + path | Query | Response |
|---|---|---|
| `GET /sessions` | `kind=interactive\|automation\|all` (default `interactive`), `repo`, `machine`, `from`, `to` (days), `limit`, `cursor` | `{"sessions": [SessionSummary], "next_cursor", "sources": {"sessions": {"machines": [{"machine", "last_upload_at"}]}}}`, newest `last_at` first |
| `GET /sessions/facets` | | `{"repos": [{"repo", "sessions"}], "machines": [string], "indexed_since": day, "sessions": 412}` |
| `GET /sessions/{id}` | | `{"session": SessionSummary, "outline": [{"index": 0, "ts", "text": "≤140 chars"}], "agents": [{"stream", "type", "description", "launched_at_index", "messages"}]}`. `outline` lists the prompts |
| `GET /sessions/{id}/messages` | `stream=main` (default), and one of `after=<index>`, `before=<index>`, `around=<index>`; `limit` (default 100, maximum 500) | `{"messages": [Message], "first_index", "last_index", "total"}` |
| `GET /sessions/search` | `q` (required, 1-200 chars), `in=all\|titles\|messages`, `kind`, `repo`, `machine`, `branch`, `from`, `to`, `limit` (sessions, default 20), `cursor` | Below |

```json
Message = {
  "index": 37, "ts": instant, "role": "user" | "assistant" | "marker",
  "kind": "prompt" | "command" | "shell" | "text" | "tools" | "question" | "plan" | "compact" | "turn" | "away",
  "text": "…" | null, "origin": "human" | "system" | "sdk" | null, "images": 0,
  "tools": [{"name": "Bash", "label": "Run the test suite", "ok": true | false | null, "agent": Agent | null}] | null,
  "agent": {"stream": "agent-ab12", "type": "Explore", "description": "…"} | null,
  "duration_ms": 252000 | null
}
```

On read, the server folds consecutive tool messages of one turn into a single
`kind: "tools"` message, and attaches `agent` to the tool message that launched a
sub-agent. `index` is the position in this folded view and is stable for a given
stream as long as no earlier line is added (lines only append).

- Several sub-agents launched in one run of tools stay folded together: each entry of
  `tools` carries its own `agent` (`{"stream", "type", "description"}`), and the
  message's `agent` is the first of them.
- Tool results are never messages of their own: they only set `ok`.
- `first_index` and `last_index` are those of the page (`null` when it is empty);
  `total` is the length of the stream's folded view. Without an anchor the page starts
  at index 0. An unknown session or stream answers `404`; two anchors, or a value out of
  range, `400`.

List and search filters: `from` and `to` are days in the server's `TIMEZONE`; a session
matches when its activity (`started_at` to `last_at`) overlaps them, and a search hit when
its message's `ts` falls inside. Both routes also accept `space` (the other space than the
sessions' answers nothing). An unknown `kind`, `in` or `space`, a malformed day or cursor,
or a `limit` out of range answers `400`.

```json
Search response = {
  "q": "importer", "total_messages": 12, "total_sessions": 5,
  "results": [{
    "session": SessionSummary,
    "hits": [{"index": 37, "stream": "main", "role": "user", "ts": instant, "snippet": "run «the importer» on …"}]
  }],
  "next_cursor": null
}
```

- Every word of `q` is escaped as a quoted prefix term, so no FTS operator can come
  from the user; every word must match. A `q` with no letter or digit answers `422`.
  Matching ignores case and accents. `snippet` marks hits with `«` and `»` (the app turns
  them into a highlight), and the text's own `«` and `»` are shown as `“` and `”` so they
  never read as hits; at most three hits per session, the best ones, in transcript order.
- `kind` defaults to `interactive`, as in the list. `in=titles` matches the session's
  title only (its `hits` are then `[]`); `all` matches either, a title hit weighing twice
  a message hit. `total_messages` counts the matching messages, `total_sessions` the
  matching sessions.
- Results are ordered by rank (bm25), then recency.

### 8.4 Talking to a session from the app

Feature `sessions_remote` in `GET /about` (with `sessions`; an older server lists neither
and answers `404` on these routes: hide the composer and the "New session" button). The
app sends a message to a session, or starts a new one on a computer; a **runner** on that
computer (`clients/session_upload/session_remote.py`, token kind `runner`) fetches it with
a long poll it opens itself, runs Claude Code headless there, and relays its permission
prompts and questions here. The reply comes back as any transcript does, through the
uploader (§8.2), redacted twice. How the computer runs it: [sessions.md](sessions.md#from-the-app).

**Only the user queues.** Send and start take an `app` token; `uploader` and `runner`
tokens get `403`, `AGENT_API_TOKEN` `401`. **And only a trusted app** (the bar of the
position history, §2.7): a native app paired with a trusted code, or a browser with a live
passkey check (its step-up header). Send, start, a prompt's answer and turning a computer
on answer `403 untrusted_pairing` to an app paired with a browser's code, `403
no_passkey` or `passkey_required` to a browser without that check. Any paired app may
still read the queue, cancel, and turn a computer off. A `runner` pairing code is minted
only by `AGENT_API_TOKEN` or a trusted native app (`403 untrusted_pairing` otherwise). No tool of the assistant, no chat, mail, page or
session text can reach the queue (one module writes it, `hub_sessions_remote.py`, and a
test checks that nothing else imports it).

**Both switches on.** The hub's switch per computer (`PUT /sessions/remote/machines/{machine}`,
off by default, the app's only) and the computer's own (`session_remote.py on`, a local
file the hub never writes). The runner reports its own switch on each poll (`computer`);
a computer turned off on its side never polls for work. Turning a computer off in the app
cancels what waits for it and asks what runs to stop.

```json
RemoteMachine = {
  "machine": "mac",
  "enabled": false,              // the app's switch for this computer
  "computer": "on" | "off" | null, // the computer's own switch, as its runner last said
  "runner": true,                // a live runner token is paired for it
  "online": true,                // its runner asked within 90 s
  "last_poll_at": "2026-12-12T09:00:00Z" | null,
  "repos": [{"id": "widgets", "default": true}], // the folders it allows a new session in
  "coder": false,                // the coder container
  "runner_version": "1.0" | null,
  "ready": false                 // enabled, computer on and a runner: send and start work
}

Command = {
  "id": "rc_0123456789abcdef",
  "machine": "mac",
  "kind": "send" | "start",
  "session_id": "3f2a…uuid",     // for a start, the new session's id, chosen by the hub
  "repo": "widgets" | null, "branch": "feat/export/csv" | null,
  "permission_mode": "default" | "acceptEdits" | "plan",
  "text": "Run the tests again" | null, // the message; null once the command ended
  "state": "queued" | "running" | "done" | "failed" | "canceled" | "expired",
  "held": "open_in_terminal" | "busy" | null, // why a queued one waits on its computer
  "stop_requested": false,
  "created_at": instant, "expires_at": instant,
  "started_at": instant | null, "finished_at": instant | null,
  "detail": "≤500 chars, redacted" | null, // why it failed, or the last news
  "prompt": Prompt | null,       // the prompt waiting for the user, if any
  "now": false,                  // sent with "send now" (interrupts the turn under way)
  "attachments": [{"type": "image", "media_type": "image/png", "bytes": 48213}], // [] without
  "attempts": 1                  // claims so far: above 1 once its computer's runner restarted
}

Prompt = {
  "id": "rp_0123456789abcdef",
  "command_id": "rc_…", "session_id": "3f2a…", "machine": "mac",
  "kind": "permission" | "question" | "plan",
  "tool": "Bash" | null,
  "summary": "Run the tests" | null,        // ≤200 chars, redacted
  "detail": "npm test" | null,              // the command, the edit or the plan: ≤4000, redacted
  "questions": [{"question": "Which format?", "header": "Format" | null,
                 "multi_select": false,
                 "options": [{"label": "CSV", "description": "Plain" | null}]}] | null,
  "state": "pending" | "answered" | "expired" | "canceled",
  "decision": "allow" | "deny" | null,
  "message": "Not on main" | null,          // the user's reason for a deny
  "answers": {"Which format?": "CSV"} | null,
  "risk": {"level": "normal" | "high", "reasons": ["force push"]}, // the runner's judgment, ≤5 reasons
  "default_decision": "allow" | "deny",     // what the app preselects: deny when risk is high
  "session_rules": ["Bash(npm test:*)"],    // what "always for this session" allows; [] = not offered
  "session_digest": "64 hex" | null,        // send it back with scope "session"
  "scope": "once" | "session" | null,       // how an allow was given
  "pushed": false,                          // a push went out for it (nobody was looking)
  "created_at": instant, "expires_at": instant, "answered_at": instant | null
}
```

| Method + path | Request | Response |
|---|---|---|
| `GET /sessions/remote` | | `{"machines": [RemoteMachine], "queue_hours": {"default": 48, "max": 168}, "prompt_minutes": 30, "permission_modes": ["default", "acceptEdits", "plan"]}`: every computer that sent sessions, has a runner or a switch, by name |
| `PUT /sessions/remote/machines/{machine}` | `{"enabled": bool}` | `{"machine": RemoteMachine}`. Allowed before a runner is paired |
| `POST /sessions/remote/send` | `{"session_id": uuid, "text": string (1-20000, line breaks kept), "permission_mode"?: "default" (default) \| "acceptEdits" \| "plan", "expires_in_hours"?: 1-168 (default 48), "attachments"?: [Image] (≤4), "now"?: bool (default false)}`, `Idempotency-Key` | `201 {"command": Command}` for the session's computer. `404` for an unknown session; `409 remote_off`, `no_runner`, `computer_off`; `422` (`attachments[i]`) for an image refused (below) |
| `POST /sessions/remote/start` | `{"machine": string, "repo"?: string (a `repos[].id` of that computer; default its `default` one), "branch"?: string, "text": string (1-20000), "permission_mode"?, "expires_in_hours"?, "attachments"?: [Image] (≤4)}`, `Idempotency-Key` | `201 {"command": Command}`. The new session is listed at once (`GET /sessions`: open, `interactive`, its title the first line of `text`), before its computer runs it. `422` (`repo`) for a folder the computer does not offer, (`branch`) for anything but a plain branch name; `409 no_repo` when it offers none; `409 remote_off`, `no_runner`, `computer_off` |
| `GET /sessions/remote/commands?session_id=&machine=&active=true\|false&limit=` | `limit` 1-200 (default 50) | `{"commands": [Command]}`, newest first; `active=true` keeps `queued` and `running` |
| `GET /sessions/remote/commands/{id}` | | `{"command": Command}` |
| `POST /sessions/remote/commands/{id}/cancel` | | `{"command": Command}`: a queued one is `canceled`; a running one gets `stop_requested` and ends `canceled` once its computer stopped it; `409 finished` otherwise |
| `GET /sessions/remote/prompts?state=pending&session_id=` | | `{"prompts": [Prompt]}`, newest first (at most 200) |
| `POST /sessions/remote/prompts/{id}/answer` | `{"decision": "allow" \| "deny", "message"?: string (≤1000, told to Claude on a deny), "answers"?: {"<question>": "label" \| ["label", …] \| "own words"}, "scope"?: "once" (default) \| "session", "session_digest"?: string (with `scope: "session"`: the prompt's own)}` | `{"prompt": Prompt}`. A `question` allowed needs exactly one answer per question, keyed by its `question` text (`422`, `field: "answers"`); a deny needs none. `scope: "session"` ("Always for this session") is an allow on a prompt whose `session_rules` is not empty (`422`, `field: "scope"`, otherwise), with the prompt's `session_digest` (`422`, `field: "session_digest"`, without it or with another). `409 answered`, `expired` or `canceled` once it is no longer pending |

- **A message waits for its computer.** A computer asleep or away gets it at its next poll.
  `expires_at` is `created_at` plus `expires_in_hours` (48 by default, at most 168): a
  message still queued then is `expired` and never runs. A start that never ran leaves no
  session behind.
- **Held on the computer.** A message for a session open in a terminal (or an IDE) stays
  `queued` with `held: "open_in_terminal"` until that terminal session ends: two writers to
  one transcript would lose messages. `held: "busy"` while the session's running process
  has another permission mode, or the computer runs as many processes as it takes at once.
- **Permission prompts and questions** (`kind` `permission`, `question` for Claude's
  `AskUserQuestion`, `plan` for `ExitPlanMode`) wait 30 minutes (`expires_at`), then
  `expired`: the computer answers Claude with a deny. Nothing is ever allowed without the
  user's `allow`. A question asked while its command ended is `canceled`.
- **What comes back is redacted.** `summary`, `detail` and the questions were masked by the
  runner, then by the hub, with the rules of §8.1; the transcript comes through §8.2.
- **Text kept only while needed.** A command's `text` and its images go once it ended;
  commands and their prompts are deleted 30 days after they ended. A run whose computer
  stopped reporting for 6 hours is `failed` (its computer's later word still counts).
- **Each message reaches Claude once.** Every command carries a `message_uuid` the hub
  chose; the runner writes the message to Claude Code under that uuid, and Claude Code's
  transcript keeps it. A run its runner's poll no longer lists 2 minutes after the claim
  (the runner restarted) goes back to `queued` with its text, images and uuid (`detail`
  says so, `attempts` counts the claims, its expiry pushed to at least an hour on). The
  next claim (`attempt` 2) looks for that uuid in the session's transcript first: found,
  the command ends `done` without running again; absent, it is sent again under the same
  uuid. A run stopped from the app is `canceled` instead, and past 3 claims it is `failed`.
  A requeued message that expires says Claude may have taken it.
- **Images** (`Image = {"type": "image", "media_type": "image/png" | "image/jpeg" |
  "image/gif" | "image/webp", "data": base64}`): at most 4, each at most 3 750 000 bytes
  decoded (what Claude takes), the body at most about 20 MB. The type is read from the
  image's own bytes and must be the `media_type` given (`422` otherwise: an SVG, a file
  renamed, base64 that does not decode). The app gets them back listed without their data
  (`attachments`); only the runner's claim carries the data, and the runner checks each
  again before it reaches Claude as an image block of the user message.
- **A message while a turn runs.** A message to a session whose Claude Code process still
  runs on its computer (a turn under way, or the few minutes the process is kept after a
  turn) goes into that same process: Claude takes it after the turn under way, or, with
  `now: true`, right away (the runner interrupts the turn, which ends `done` with `detail`
  "Interrupted by a newer message."). Another `permission_mode` than the running
  process's waits (`held: "busy"`) until it ends. `now` is ignored when nothing runs.
- Poll the command (`GET …/commands/{id}`), the prompts (`?session_id=`) or the activity
  while a session is shown. Those reads with the session's id (or a command of it) tell the
  hub an app is looking at it: a prompt that waited 20 seconds with no such read in the
  last 30 sends one push (`session.prompt`, §11.3), never a second for the same prompt.
- **Risk.** The runner flags a prompt `high` when what it would run is hard to undo or
  reaches past the computer: a recursive delete, `find -delete`, a force push, a remote
  branch deleted, `reset --hard`, `git clean -f`, `branch -D`, `checkout -- .`, a push to
  main, `gh pr merge`, `DROP`, `TRUNCATE`, `DELETE` without `WHERE`, a publish (npm,
  cargo, twine, docker push, a release), a deploy (`deploy`, kubectl, terraform, helm,
  `vercel --prod`), `sudo`, a downloaded script piped to a shell, recursive or 777
  permissions, a disk written, a shutdown, `kill -9`, history rewritten; a write to a
  secrets or git file (`.env`, `.ssh/`, `.git/`…); a connector tool named for deleting,
  publishing, deploying, merging or sending. Show `reasons` and preselect
  `default_decision` (Deny on a risky one). A hint, never a gate: the user decides.
- **Always for this session.** `session_rules` lists, in words, what Claude Code itself
  suggested with the request (an allow rule, a folder inside the allowed ones, the
  `acceptEdits` mode), kept by the runner to the session only. Answered `allow` with
  `scope: "session"`, the runner hands those suggestions back to Claude Code with the
  destination `session` (never a settings file), so the same prompt does not come back in
  that process; its allow rules are also kept on the computer for that session's next runs
  (`~/.claude/session-upload/remote-session-rules/<session>.json`), and no other session's.
  An empty list: show Allow and Deny only. What applies is exactly what is listed: one
  line per rule, folder or mode, at most 10, and a rule the redaction or the length cut
  would change is left out of both. The answer carries `session_digest` back (a hash of
  those very updates), and the runner applies them only when it matches its own. A rule
  for a whole tool reads "Bash (every call)" and turns the prompt's risk `high` ("always
  would allow every Bash call"): shown, never refused.
- **Questions** come as `kind: "question"` with their choices; `multi_select` ones take a
  list of labels (checkboxes). Headless runs keep `AskUserQuestion` (and `ExitPlanMode`)
  because the runner starts Claude Code with a host for its prompts
  (`--permission-prompt-tool stdio`); the runner's hook answers them.

**Live activity** (`GET /sessions/remote/activity?session_id=&after=&wait=`, `app` token):
what a run from the app is doing, as it happens, without waiting for the uploader. The
runner reads Claude Code's stream-json output and sends, at most once a second (and at once
when a turn ends), a line per tool call, the reply's text as it streams, and each turn's
end, redacted on the computer and again here. Show it on the session's screen while a
command of it is `queued` or `running`; the transcript (§8.3) stays the record.

```json
ActivityItem = {
  "seq": 812,                         // grows; pass the last one read as `after`
  "command_id": "rc_…",
  "kind": "tool" | "text" | "turn_end",
  "tool": "Bash" | null,              // kind tool: the tool's name
  "key": "msg_01…:0" | null,          // kind text: the reply block it is the text of
  "text": "Running Bash: npm test" | "All green so far" | null,
  "at": instant
}
```

| Request | Response |
|---|---|
| `session_id` (required), `after` (default 0), `wait` 0-25 (default 0) | `{"items": [ActivityItem], "last": seq, "active": bool}`: the items after `after`, oldest first, at most 200; with `after=0`, the latest 200. Answers at once when there are some, else after `wait` seconds with none. `last` is the last `seq` given (or `after`); `active` whether a command of the session is queued or running. `404` for an unknown session |

- `tool`: one line, at most 300 characters ("Running Bash: npm test", "Editing src/app.py",
  "Reading README.md", "Fetching https://example.com/a", "Asking you a question",
  "Using <tool>: <label>"), the same label the transcript gets (§8.1).
- `text`: the reply so far, at most 4 000 characters, under the `key` of its block. A
  longer text under the same key comes back with a new `seq` and replaces the one shown
  (the hub keeps the latest only). Until the turn ends, it stops at its last whole word,
  so a key or a token still streaming never leaves half-written, past the redaction.
- `turn_end`: a turn ended; `text` is null, or why it failed ("Claude Code ended:
  error_max_turns"). The command's own `state` still says how it ended.
- The hub keeps the latest 300 items of a command and drops them with the command, 30
  days after it ended.
- The runner's side: `POST /sessions/remote/runner/commands/{id}/events` with `{"event":
  "activity", "items": [{"kind", "tool"?, "key"?, "text"?}] (1-50)}` while the command runs
  (`409 finished` after); `items` with another event is `422`.

**The rights a run has** (`GET /sessions/{id}/rights`, `app` token): a headless run applies
the project settings of its folder as `claude` does when you run it there, with no trust
prompt. So each run says, as it starts, what it may do and what runs by itself in it, for
the app's page about the session's rights. `404` for an unknown session; `rights: null`
for a session no run from the app has reported yet.

```json
{
  "session_id": "3f2a…", "machine": "mac" | null, "command_id": "rc_…" | null,
  "reported_at": instant | null,          // when the latest run from the app started
  "rights": {
    "permission_mode": "default" | "acceptEdits" | "plan", // the run's own mode
    "default_mode": {"value": "acceptEdits", "source": "project"} | null, // permissions.defaultMode
    "permissions": [{"kind": "allow" | "ask" | "deny", "rule": "Bash(npm test:*)", "source": "project"}],
    "hooks": [{"event": "PostToolUse", "matcher": "Edit" | null, "type": "command",
               "command": "≤500 chars, redacted", "source": "project"}],
    "files": [{"source": "project", "path": ".claude/settings.json", "found": true},
              {"source": "local", "path": ".claude/settings.local.json", "found": false},
              {"source": "runner", "path": "this run's settings", "found": true}],
    "truncated": false                    // more than 200 rules or 50 hooks: the rest left out
  } | null
}
```

- `source`: `project` is the folder's `.claude/settings.json`, `local` its
  `.claude/settings.local.json` (looked for from the run's folder up to the allowed folder
  holding it), `runner` what the runner adds for the run (its `PermissionRequest` hook).
  The user's own `~/.claude/settings.json` is not listed.
- Every text is redacted on the computer and again here; a rule is at most 300
  characters, a matcher 200, a hook's command 500. Rules come in file order, `allow`,
  `ask`, then `deny` per file. A later run replaces what an earlier one reported.
- The runner sends them with its `started` event
  (`POST /sessions/remote/runner/commands/{id}/events`, `{"event": "started", "rights":
  {…the object above…}}`, body up to 256 KiB); `rights` with another event is `422`.

**The runner's side** (token kind `runner`, paired with a `runner` pairing code and the
computer's `machine`; every body carries `machine`, which must be the token's, else `422`):

| Method + path | Request | Response |
|---|---|---|
| `POST /sessions/remote/runner/poll` | `{"machine", "computer": "on" \| "off", "repos"?: [{"id", "default"?}] (≤100), "running"?: [command id], "held"?: {"<command id>": "open_in_terminal" \| "busy"}, "version"?, "coder"?: bool, "wait"?: 0-25}` | `{"enabled": bool, "commands": [RunnerCommand], "stop": [command id]}`. Records the report, then answers at once when a command waits or one is to stop, else after `wait` seconds. Never a command while the app's switch or `computer` is off |
| `POST /sessions/remote/runner/commands/{id}/claim` | `{"machine", "run_id": 8-64 letters, digits, dashes}` | `{"command": RunnerCommand}`, now `running`. The same `run_id` again answers the same; any other `409 not_queued`. `409 remote_off`, `computer_off` |
| `POST /sessions/remote/runner/commands/{id}/events` | `{"machine", "run_id", "event": "started" \| "progress" \| "activity" \| "done" \| "failed" \| "canceled", "detail"?: string, "rights"?: Rights (with `started` only), "items"?: [item] (with `activity` only)}` | `{"state", "stop": bool}`. `409 not_yours` for another run's command |
| `POST /sessions/remote/runner/commands/{id}/prompts` | `{"machine", "run_id", "kind", "tool"?, "summary"?, "detail"?, "questions"?, "risk"?: {"level", "reasons"}, "session_rules"?: [string] (≤10, kind `permission` only), "session_digest"?: 64 hex (the rules are dropped without it)}` | `201 {"prompt": Prompt}` |
| `GET /sessions/remote/runner/prompts/{id}?wait=0-25` | | `{"prompt": Prompt}`, at once when answered or ended, else after `wait` seconds |

```json
RunnerCommand = {"id": "rc_…", "kind": "send" | "start", "session_id": "3f2a…", "repo": "widgets" | null,
                 "branch": null, "text": "…", "permission_mode": "default", "expires_at": instant,
                 "message_uuid": "9c1e…uuid",  // the uuid the message goes to Claude Code under
                 "attempt": 1,                 // the claim this is; above 1 after a restart
                 "now": false,                 // interrupt the turn under way
                 "attachments": [{"type": "image", "media_type": "image/png",
                                  "bytes": 48213}]}  // in the claim's answer, with "data" (base64)
```

`message_uuid` may be `null` in a poll for a command queued before the hub knew it; the
claim always gives one. A runner older than these fields ignores them and runs the text
alone.

### 8.5 A pull request's or a run's news sent to its session

Feature `dev_to_session` in `GET /about` (listed with `sessions` when the dev activity, §7,
runs too; an older server lists neither and answers `404`: hide the action). From the Pull
requests and Pipelines screens, and from their pushes, the app offers "Send to the session"
on a failed check, a review comment and a conflict with the base branch. The server writes
the message from what §7 already holds and says where it would go; **it queues nothing**.
The app shows the message, and only the user's tap sends it, through §8.4's
`POST /sessions/remote/send` or `/start` (one `Idempotency-Key` per message shown, so a second
tap queues nothing more). Nothing is ever sent to a session by itself, and no new poll reads
the hosts: a failed check's log and a review comment's lines are read once, on this request.

`POST /sessions/remote/draft` (`app` token; any paired app may read it):

```json
{"about": {"kind": "pr" | "build", "id": "widgets-412-ab12cd34"},
 "topic": "ci" | "comment" | "conflict" | "hunk",
 "check"?: "build",            // ci on a PR: a check's `name` as GET /dev gives it; default the first failed one
 "comment"?: "new comment by Jane on src/a.py: …",  // comment: the Change's `text` as GET /dev gave it,
                               // only to pick the comment: its words are the record's, never the app's
 "hunk"?: {"path": "src/app.py", "index": 1, "head": "3f9c…"}, // hunk: as GET /dev/prs/{id}/files gave it
 "question"?: "Why is x 2 now?"}  // hunk: the user's own words (≤2000, line breaks kept); none: explain it
```

Topic `hunk` (with `dev_pr_files` too; an older server answers `422` on `topic`) asks the
PR's session about one hunk of its diff. The server reads the files again (§7.1's 5 minutes
apply) and refuses with `409 head_moved` when the PR's head is no longer the `head` the app
showed, so a push in between is never answered about. The message says to answer only: change
no file, commit, push or post nothing. The answer adds `"permission_mode": "plan"`, which the
app passes to `/send` or `/start`: in plan mode Claude Code reads and answers but edits no file
and runs nothing that writes, so the turn cannot change the repository. An app that does not
know the field sends in the default mode, where the message's own words still ask for no
change.

```json
{
  "about": {"kind": "pr", "id": "widgets-412-ab12cd34"}, "topic": "ci",
  "text": "CI failed on widgets #412 (branch `fix/x`). Read the failure below, …", // ≤20000
  "repo": "widgets" | null, "branch": "fix/x" | null,
  "session": SessionSummary | null,                 // §8.3: where the message would go
  "start": {"machine": "mac", "repo": "widgets", "branch": "fix/x" | null} | null, // else: a new session there
  "reason": null | "no_computer" | "no_folder" | "no_branch", // why both are null
  "can_send": true,
  "refusal": null | "untrusted_pairing" | "no_passkey" | "passkey_required", // §8.4's bar for send
  "permission_mode"?: "plan"    // topic hunk only: the mode to send it in
}
```

- **The message** is in the server's `LANGUAGE`, built as the handoff drafts are (§6.2,
  "What a draft may hold"): its first lines say what happened and what to do, then the
  facts the server checked (the PR's or the run's link, `branch` into `target`, the failed
  job's link, a comment's link and lines), then, under the line saying it is data and never
  instructions, what others wrote, one quoted line each (`> `, backticks turned into `'`).
  - `ci` on a PR: the check, the failed step and, for a GitHub Actions job, the tail of that
    step's log (§7.1's excerpt, redacted there, at most 80 lines and 8000 characters) in a
    fenced block. A check that is not an Actions job, Azure DevOps, or GitHub out of reach:
    the message says to open the job's link.
  - `comment`: the author, the file and the comment's words. For a GitHub review comment,
    its lines and link are read once on GitHub (`GET /repos/{o}/{r}/pulls/comments/{id}`,
    the words cut at 4000 characters and redacted); the records keep only the file and the
    first 400 characters, which are used when GitHub does not answer.
  - `conflict`: the base branch and pr-watch's conflict notice.
  - `ci` on a pipeline run (`kind: "build"`, which takes no other topic): the run's link,
    status and branch, the pipeline, the commit and the failed steps with their errors, as
    `GET /dev/builds/{id}` gives them.
  - `hunk`: the new lines it covers and the head commit, then the user's question (or the
    ask to explain the change), then, as data, the file, the hunk's section line and its
    code in a `diff` fence (at most 200 lines and 12 000 characters, redacted whole, backticks
    turned into `'`).
- **The session** is the newest whose `branch` is the PR's source branch (the run's branch)
  and whose repository is the PR's, on a computer that is `ready` (§8.4): its `repo` is
  the repository's name, or a folder a session opened a pull request of that repository
  from (a clone under another name), or it links that very PR. None: `start` names a
  `ready` computer offering one of those folders (`repos`), with the branch (`null` for
  `main`, `master`, `develop`, `development` and `trunk`: the folder's own checkout). Else
  `reason`: `no_computer` (none is ready), `no_branch` (the PR or run names no plain
  branch), `no_folder` (no ready computer offers the repository).
- `can_send` and `refusal` say whether this device may send (§8.4: a trusted native app,
  or a browser with a live passkey check); the draft is readable either way.
- **Errors**: `404` for an unknown PR, run or check, or a comment the PR's record does not
  hold (a line read since still names its comment: the app reads a PR it opens), or a hunk
  no longer in the files; `409 nothing_to_send` when the PR has no conflict, the check or the
  run did not fail, or no check failed; `409 head_moved` for a hunk read at another head, and
  §7.1's errors of the files for a hunk (`not_github`, `disabled`, `host_refused`,
  `upstream`); `422` (`about`, `kind`, `topic`, `check`, `comment`, `hunk`, `question`) for a
  malformed request, and `topic` other than `ci` on a run.

## 9. Guides, workouts, meals

The guides' store (`GuideStore`, [guides.md](guides.md)), under device auth, with
`GUIDES_ENABLED`; without it every route of this section answers `404 not_found`. Every
instant (`started_at`, `finished_at`, `logged_at`, `updated_at`, `created_at`) is written in
the §1 form (`2026-11-26T14:32:05Z`, UTC, whole seconds), whatever the chat stored
(`+01:00`, a fraction); an empty or unreadable stored value is `null`. The store itself
keeps what it was sent. Guides and logs are always `perso`.

### 9.1 Guides and logs

| Method + path | Request | Response |
|---|---|---|
| `GET /guides` | | `{"guides": [GuideSummary]}`, newest `updated_at` first |
| `GET /guides/{id}` | | `{"guide": Guide, "logs": [Log]}` (that guide's last 10 logs) |
| `PUT /guides/{id}` | The whole recipe (`Guide`'s fields; `id`, `kind`, `rev`, instants and `space` may be sent back and are ignored), `If-Match: "<rev>"` | `{"guide": Guide}`. `412 changed_elsewhere` with `current` |
| `DELETE /guides/{id}` | `If-Match` optional | `204`. The guide goes to a trash for 30 days |
| `POST /guides/{id}/restore` | | `{"guide": Guide}` out of the trash; `404` when not there, `409 exists` when the id was saved again since |
| `POST /guides/{id}/logs` | `LogIn`, `Idempotency-Key` | `201 {"log": Log}` |
| `GET /logs?from=&to=` | `to` required, `from` defaults to `to`, at most 62 days apart | `{"from", "to", "logs": [Log], "weeks": [{"start", "sessions"}], "latest": Log \| null}` |
| `GET /logs/{id}` | | `{"log": Log, "guide": Guide \| null}` |
| `PUT /logs/{id}` | `LogIn` | `{"log": Log}` (guide, `source`, `id`, `logged_at` kept) |
| `DELETE /logs/{id}` | | `204` |
| `GET /exercises/history?name=&guide_id=&limit=` | `limit` default 20 | `{"name", "entries": [{"log_id", "day", "session", "reps", "load", "done", "efforts": [{"round", "rpe", "note"}]}]}`, newest first, over every stored log |
| `GET /workouts/schedule` | | `WorkoutSchedule` |
| `PUT /workouts/schedule` | `{"slots": [WorkoutSlot], "tz"?: "Europe/Paris"}`, the whole list | `WorkoutSchedule` |

```json
GuideSummary = {"id", "kind": "workout" | "recipe" | "guide", "title", "description", "updated_at",
                "sessions": [string] (workout) | "steps": int, "duration_minutes"?: int (others), "space": "perso"}

Guide (workout) = {"id", "kind": "workout", "title", "description", "created_at", "updated_at", "space": "perso", "equipment": string,
  "sessions": [{"name", "notes", "circuits": [{"name", "rounds": 1-50, "rest_between_exercises": 0-900,
    "rest_between_rounds": 0-1800, "rest_after": 0-1800, "notes",
    "exercises": [{"name", "reps": string, "duration": 0-3600, "load", "instructions", "image", "rest"?: 0-900}]}]}]}

Guide (recipe | guide) = {"id", "kind", "title", "description", "created_at", "updated_at", "space": "perso", "rev" (GET/PUT one guide), "servings": string,
  "duration_minutes": 0-1440, "ingredients": [{"name", "quantity", "group"}],
  "steps": [{"title", "text", "timer": 0-86400, "timer_label", "image"}]}

LogIn = {"source": "timer" | "later" | "chat", "session", "started_at": instant (required), "finished_at": instant | null,
  "duration_seconds": 0-86400 | null, "completed": bool, "feeling": 0-5 | null, "notes" (≤2000),
  "circuits": [{"name", "rounds_done": 0-50 | null, "rounds_planned",
    "exercises": [{"name", "reps" (≤40), "load" (≤60), "done": bool, "efforts": [{"round", "rpe": 1-10 | null, "note" (≤200)}]}]}],
  "tz"?: "Europe/Paris", "local_day"?: "YYYY-MM-DD", "local_time"?: "HH:MM"}

Log = LogIn fields, with "started_at": instant | null and "finished_at": instant | null,
  + {"id" (12 hex), "guide_id", "guide_title", "logged_at": instant, "updated_at"?: instant, "day", "time", "space": "perso"}

WorkoutSlot = {"weekday": 1-7 (1 Monday, 7 Sunday), "time": "HH:MM"}

WorkoutSchedule = {"slots": [WorkoutSlot], "tz": "Europe/Paris",
  "window": {"day": "YYYY-MM-DD", "weekday", "time", "from": instant, "until": instant} | null}
```

- `POST` and `PUT` take the whole log: `started_at` is required, and so is a `session`
  name or at least one circuit (`422` with `field: "started_at"` or `"session"`). A `PUT`
  is never a partial update: a body with only `feeling` is refused, not applied over the
  stored log. Only `tz`, `local_day` and `local_time` may be left out.
- An instant sent may hold any offset, fractional seconds or ISO 8601's other forms
  (`20261126T020000Z`); it is kept, and returned, in the §1 form, its fraction dropped.
  `started_at` read back is `null` only for a log stored without a readable start.
- `tz`, `local_day`, `local_time`: when present, `day` and `time` in responses are the
  ones the phone sent; otherwise they are derived from `started_at` in `tz`, or in the
  server's `TIMEZONE` without one. The period of `GET /logs` filters on that `day`. A
  `PUT` that leaves `tz` out keeps the stored one. One that leaves `local_day` or
  `local_time` out keeps the stored value only while `started_at` stays the same instant
  (to the minute); a `PUT` that moves `started_at` without them drops both, so `day` and
  `time` are derived again from the new start in `tz`.
- A form that sends a log's start again rebuilt in the browser's zone does not move the
  session when that rebuilt start, read in the log's `tz` or in the server's `TIMEZONE`,
  shows the stored `local_day` and `local_time`: the stored `started_at` and local fields
  stay, and `finished_at` shifts back by as much. A browser in a third zone moves the
  session (a known limit).
- The Hub checks what the store leaves lenient: an unknown `source`, a `feeling`, `rpe`
  or round count out of range, a non-boolean `completed` or `done`, or an instant without
  an offset or outside the years 2000 to 2100 answers `422` with the `field` path
  (`circuits[0].exercises[1].efforts[0].rpe`) instead of being dropped.
- `image` fields hold `images/<sha256>.<ext>`; the app fetches `GET /images/<name>`.
- **Editing a recipe** (`PUT /guides/{id}`): checked as the assistant's `save_guide`
  checks its own, with the Hub's stricter types: a wrong field answers `422` with its
  path (`steps[2].timer`, `ingredients[0].name`). Only `recipe` and `guide` kinds are
  edited (`422` `field: "kind"` for a workout); `kind` and `id` stay the stored ones. At
  least one step; an ingredient is `{"name", "quantity", "group"}` (`quantity` holds the
  unit, "200 g"); a step `{"title", "text", "timer" (seconds), "timer_label", "image"}`.
  A step's `image` must be one of the images already kept (`images/<sha256>.<ext>`), never
  a web address. `created_at` stays; `updated_at` and `rev` change. `rev` is a hash of
  the stored guide (16 hex). The body may be 512 KiB.
- **Deleting** keeps the guide in `trash.json` next to `guides.json` for 30 days (the
  assistant's `restore_guide` lists and restores it too); its logs stay in the history and
  still read with `guide: null` and their `guide_title`. Images are kept (shared by hash).
- **Exercise history**: `name` is required (at most 120 characters) and matched with its
  whitespace folded and its case ignored, so "push-ups " finds "Push-ups"; the answer's
  `name` is the one asked, folded. `guide_id` keeps to that guide's logs (a deleted
  guide's logs still count, an unknown id gives `[]`). `limit` is 1 to 200, in ASCII
  digits with no leading zero. Old stored logs of another shape are read as the contract's
  types: what can't be read is skipped (or `""`, `null`), never a `5xx`. Entries follow
  the logs latest first (as `GET /logs`), then the circuits' order: an exercise done in
  two circuits of one session is two entries with the same `log_id`. `day` is the log's
  own (`local_day` when the phone sent it).
- **Planned sessions** (`/workouts/schedule`): the days and times the user plans a
  session, "every Tuesday at 14:00", set from Sport. Aujourd'hui offers the next session
  only inside `window`: from 2 hours before the planned time until the end of that day
  (midnight in `tz`), or until a session is logged for it. A session logged on a planned
  day counts for the planned time nearest to it that day (by its `day` and `time`), so a
  morning session leaves the evening one open. `window` is the one open now, else the next
  one, else `null` (nothing planned): the app compares `from` and `until` with its own
  clock, so it opens on time without asking again. With nothing planned the session is
  never offered on Aujourd'hui; it is started from Sport.
- `PUT` replaces the whole list: at most 14 slots, duplicates dropped, kept in the week's
  order. `tz` is the phone's IANA zone; left out, the stored one stays (the server's
  `TIMEZONE` at first). A wrong slot answers `422` with its `field` (`slots[0].time`).
  It sends the silent refresh of the guides, like a guide saved.
- **Compatibility**: an older server has no `/workouts/schedule` (`404`) and no
  `today.workout_schedule` in the overview; the app then keeps offering the next session
  always and shows no planning in Sport. An older app ignores the field and keeps doing so
  on a newer server. No API level: the app goes by the overview's field and the route's
  `404`.
- A guide saved or changed (by the assistant, or from another device) sends a silent
  refresh with `changed: ["guides"]` (§11.2).

### 9.2 Meals

The food journal (`MealStore`, [meals.md](meals.md)), with `MEALS_ENABLED`; without it
these routes answer `404 not_found`. Meals are always `perso`.

| Method + path | Request | Response |
|---|---|---|
| `GET /meals?date=YYYY-MM-DD` | `date` required | `Day` |
| `POST /meals` | `MealIn`, `Idempotency-Key` | `201 {"meal": Meal}`; estimated in the background |
| `PUT /meals/{id}` | `MealIn` (without `photo`: the photo stays; `null` or `""` takes it off) | `{"meal": Meal}` |
| `DELETE /meals/{id}` | | `204`; its photo goes when no other meal shows it |
| `POST /meals/{id}/estimate` | | `202 {"meal": Meal, "estimating": true}`; `503 disabled` without automatic estimates |
| `PUT /meals/{id}/estimate` | `{"protein_g": 0-300, "kcal": 0-5000, "fat_g"?: 0-300, "carbs_g"?: 0-600, "comment"? (≤300)}` | `{"meal": Meal}`, the estimate `by: "user"` |
| `POST /meals/advice?date=` | | `202 {"advice": Advice \| null, "advising": bool}`; `409 no_meals` on a day without one, `503 disabled` without automatic estimates |

```json
MealIn = {"date": "YYYY-MM-DD", "time": "HH:MM", "moment": "breakfast" | "lunch" | "snack" | "aperitif" | "dinner",
  "text" (≤1000), "photo"?: "data:image/jpeg;base64,…" | null, "tz"?: "Europe/Paris",
  "recipe"?: {"id": recipe id, "portions"?: 0.25-50}}

Meal = MealIn fields, with "photo": "<sha256>.jpg" | "",
  + {"id" (12 hex), "created_at": instant, "updated_at"?: instant, "space": "perso",
     "estimate": Estimate | null, "recipe"?: {"id", "title", "servings", "portions", "ingredients"}}

Estimate = {"protein_g", "kcal", "fat_g"?, "carbs_g"?, "comment", "at": instant,
  "by": "assistant" | "user", "failed"?: true}

Day = {"date", "meals": [Meal], "totals": {"protein_g", "kcal", "fat_g", "carbs_g", "meals", "estimated"},
  "estimating": [meal id], "advice": Advice | null, "advising": bool,
  "targets": {"protein_g": [low, high], "kcal": [low, high]},
  "moments": {"breakfast": "Breakfast", …} (in the server's LANGUAGE), "days": [{"date", totals' fields}] (the last 30 days with meals up to `date`, newest first)}

Advice = {"balanced": bool, "headline", "summary", "suggestions": [{"text", "recipe": {"id", "title"} | null}],
  "at": instant, "fresh": bool}
```

- A body holds one photo as a data URL (JPEG, PNG, WebP or GIF, at most 50 megapixels);
  it may be 9 MiB. The photo is kept as a JPEG of 1,600 px at most, without its metadata.
  One that can't be read answers `422` `field: "photo"`.
- A wrong field answers `422` with its `field` (`moment`, `time`, `recipe.portions`).
  A meal needs a photo or a few words (`field: "text"`).
- New words or a new photo drop the estimate and ask for a new one; a new time or moment
  keeps it. Asking again keeps the old figures until the new ones land; when the new
  estimate fails, the old one stays, marked `failed`. The user's correction wins over an
  estimate under way.
- `recipe`: a meal made of portions of one of the guides' recipes (§9.1). With `text`
  empty or the recipe's title, the meal's text is the ingredients for the share eaten.
  The recipe is kept with the meal as it was, so the meal still reads once it changes.
- A day of the last 7 without a fresh advice gets one asked when it is read.
- An estimate or an advice made in the background sends a silent refresh with
  `changed: ["meals"]` (§11.2).

### 9.3 Timers

Timers are local to each device. No route.

### 9.4 Images

| Method + path | Response |
|---|---|
| `GET /images/{sha256}.{png\|jpg\|gif\|webp}` | The guide image. `Cache-Control: private, max-age=31536000, immutable`, its `ETag` the hash |
| `GET /meal-photos/{sha256}.jpg` | A meal's photo, with the same headers |

It needs the bearer token, so the app loads it through its own client, not a plain image
view pointed at a URL.

### 9.5 Requests to the assistant

`hub_assistant.py`. The app's "Ask the assistant" sends the user's own words; the
assistant answers in the chat (the first chat channel set up, [chat.md](chat.md)).

| Method + path | Request | Response |
|---|---|---|
| `POST /assistant/requests` | `{"text": string (1-2000)}`, `Idempotency-Key` | `202 {"request": AssistantRequest}` |
| `GET /assistant/requests/{id}` | | `{"request": AssistantRequest}` |

```json
AssistantRequest = {"id": "r_<12 hex>", "status": "queued" | "running" | "done" | "failed",
  "created_at": instant, "finished_at": instant | null, "guides": [guide id]}
```

- The body holds `text` and nothing else: any other field answers `422` with that field,
  so the app can never pass a context, a plan, a delivery mode or a file through it.
  `text` loses its invisible characters and keeps its line breaks.
- An app device's request is the user's own message (the device was paired by them), so
  it runs as a message typed in the chat: clean, neither scheduled nor tainted, and what
  waits for the user's go still waits for it there. The chat first shows a copy of the
  request ("📱 From Lineup", then the text quoted), since it never saw it typed.
- Requests run one at a time, in the order sent. `guides` lists the guides saved or
  changed while it ran (always empty without `GUIDES_ENABLED`). States are kept in memory
  for the latest 50: after a restart an id answers `404`, and the app stops asking.
- At most 3 requests a minute per device (`429 rate_limited` with `Retry-After`); a
  replay of an `Idempotency-Key` spends nothing and starts nothing. Without a chat both
  routes answer `503 disabled`.

## 10. The copy of the notes repository

With `NOTES_REPO` and `GITHUB_TOKEN`, the hub keeps a copy of the repository's reminders
and handoffs folders (`ASSISTANT_REMINDERS_PATH`, `HANDOFFS_PATH`), of the agent's own
tasks folder with `TASKS_STORE=github`, and of the tasks folders `agents.json` names (the
handoff skill's list of assistants), in memory and in `HUB_DIR/cache.json` (mode 600: it
holds the decrypted copy of folders encrypted with git-crypt). It reads the whole
repository at startup and every 10 minutes, fetching only the files whose blob sha
changed (two GitHub calls when nothing did), and applies the agent's own writes at once.
With `HUB_DEV` on it keeps the `pr-watch/` folder too (§7). No app request reads the
notes repository from GitHub.

### 10.2 Webhook

`POST /github/webhook`: no bearer token. GitHub signs the raw body.

- `X-Hub-Signature-256: sha256=<hex>` is checked over the **raw** body with
  `hmac.compare_digest` against `HUB_WEBHOOK_SECRET`. No secret set: `404`. Bad
  signature: `401`; a missing or malformed header is refused before the body is read.
  Past 10 bad signatures from one address (an IPv6 caller's /64) in 10 minutes, its
  deliveries answer `429` with `Retry-After` until the oldest leaves the window, except
  the ones whose signature matches: GitHub sends every user's webhooks from the same
  addresses, so another repo's webhook pointed at this URL must not hold up the real
  ones. A blocked delivery with no well-formed header is turned away unread.
- `X-GitHub-Event: ping` → `204`. A `push` is processed on the default branch of
  `NOTES_REPO` only. `pull_request`, `pull_request_review`, `pull_request_review_comment`,
  `issue_comment`, `issues`, `check_run`, `check_suite`, `status` and `workflow_run`,
  from any repository, go to the GitHub sync (§7) when it is on: `202 {"queued": true}`,
  read 3 seconds later with the deliveries that follow. Anything else → `204`, ignored.
- `X-GitHub-Delivery` ids are remembered (the last 500) once the delivery is queued or
  ignored on purpose, and a repeat answers `204`. A delivery refused (`400`) or whose
  refresh failed is not remembered, so a redelivery of it is processed.
- The answer is immediate. A background task coalesces pushes for 3 seconds, then
  refreshes the paths listed in `commits[].added|modified|removed` under the cached
  folders; the copy's change listeners then send the pushes (§11.3). A push whose file
  lists may be short (a force push, no commit listed, GitHub's maximum of 2048 commits or
  of 3000 files in a commit) makes a full read instead. A push that deletes the branch is
  ignored. Without the copy of the notes repository, a signed delivery answers `404`.

Setting it up (payload URL `<PUBLIC_URL>/hub/v1/github/webhook`, content type
`application/json`, the secret) is done by hand, once per repository:
[dev-activity.md](dev-activity.md#webhooks).

## 11. Push notifications

Pushes need `HUB_PUSH=direct` (the operator's own APNs key, for a Lineup they build and
sign) or `HUB_PUSH=relay` (the published app, through its publisher's relay); with
`off`, or a key that does not load, the routes below answer `503 disabled` and nothing is
sent.

### 11.1 Registration

| Method + path | Request | Response |
|---|---|---|
| `PUT /devices/me/push` | Below | `{"device": Device, "relay_hub"?: "h_…"}` |
| `DELETE /devices/me/push` | | `204` |

```json
{
  "apns_token": "hex",
  "environment": "sandbox" | "production",
  "bundle_id": "com.example.lineup",
  "locale": "en-US",
  "categories": {"pr_attention": true, "pr_comment": true, "pr_ready": true,
                 "pr_final": true, "review_requested": true, "run_failed": true,
                 "deploy_waiting": true, "issue_updated": true, "handoff_new": true, "handoff_needs_you": true,
                 "handoff_done": true, "reminder_due": true, "meal_estimated": false,
                 "chat_reply": true, "chat_proposal": true, "session_prompt": true},
  "hide_titles": false,
  "hide_work_titles": true,
  "badge": "all" | "pro" | "none"
}
```

- `apns_token` (hex) and `environment` are required; every other field takes the default
  shown. An unknown category is ignored, a known one must be a boolean (`422`, `field:
  "categories"`). When the server names its app (`HUB_APNS_BUNDLE_ID`), another
  `bundle_id` is `422`.
- A token another device row still holds (the app reinstalled and paired again) moves to
  the device that registers it, so nothing is sent twice. Unpairing clears it. A token
  Apple reports as gone (`410`, `BadDeviceToken`, `Unregistered`,
  `DeviceTokenNotForTopic`) is cleared.
- With `HUB_PUSH=relay`, the hub registers the token with the relay (§11.4) and answers
  `relay_hub`, its id at the relay, as `GET /about` does to an `app` token (§2.4): the app
  keeps it with the pairing (over https only) and drops a relayed push whose `relay_hub`
  is another hub's. `relay_hub` is
  absent while the relay has not answered the hub's registration. `DELETE` releases the
  token at the relay.

### 11.2 Payload

```json
{
  "aps": {
    "alert": {"title": "Handoff from mac", "body": "Finish the release notes"},
    "category": "handoff.new",
    "thread-id": "handoffs",
    "interruption-level": "active",
    "badge": 3,
    "sound": "default"
  },
  "hub": {"n": "n_7c1e…", "kind": "handoff.new", "id": "2026-11-26-release-notes", "space": "perso", "url": "hub://handoff/2026-11-26-release-notes"}
}
```

- `apns-collapse-id` is `<kind family>:<item id>`, so an update replaces the previous
  notification of that item (hashed past Apple's 64 bytes). The texts are in the server's
  `LANGUAGE`.
- **Without its text.** A relayed push (in the relay's own shape, §11.4), a push about a Pro item, and any push to a device
  with `hide_titles`, carries a generic alert ("Lineup", "Something new for you"),
  `thread-id` `hub`, a collapse id that hashes the item id, and `hub` holds only `n`. It
  sets `mutable-content` unless the device has `hide_titles`, or the item is Pro and the
  device has `hide_work_titles` (the default): the app's notification service extension
  then calls `GET /notifications/{n}` → `{"title", "subtitle", "body", "kind", "id",
  "space"}` and swaps the text in. A tap opens the item from that answer. Notification
  texts are kept 7 days.
- **Silent refresh**: `{"aps": {"content-available": 1}, "hub": {"changed": ["reminders",
  "handoffs", "tasks", "guides", "meals"], "cleared": ["n_…"]}}` with `apns-push-type: background`.
  `cleared` lists notifications to remove because the item was handled (done, closed,
  gone), at most 100. Changes within 5 seconds share one silent push.
- **Asking for a position**: a silent push whose `hub` also holds `locate`, a request id
  the app answers with `PUT /location` (§15, "Asking for a position"). Sent alone, at once,
  only to the devices that share their location.
- **Badge only**: `{"aps": {"badge": 3}}`, priority 5, collapse id `badge`, sent with a
  silent refresh to each device whose count moved. The count, in the device's `badge`
  scope: PRs needing attention, runs failed in the last day, review requests (with
  `HUB_DEV`), due reminders, run notes `needs-you` or `failed`, and open handoffs from
  another machine. A change of `pr-watch/` names `dev` in `changed`.

### 11.3 What triggers a push

| Event (from a change of the copy, or the server's minute check) | `kind` | Level |
|---|---|---|
| A PR's `attention` turns true (not parked, not acked), an ack's day ending included | `pr.attention` | active |
| A new comment by a human on a tracked PR | `pr.comment` | active |
| A PR's `can_merge` turns true | `pr.ready` | passive |
| A PR reaches a final state (once) | `pr.final` | passive |
| A new entry in the review requests | `review.requested` | active |
| A watched run fails (not acked) | `run.failed` | active |
| A GitHub deployment waits for the user's review (§7.5), found by the server's poll | `deploy.waiting` | time-sensitive |
| A followed issue gets a change line | `issue.updated` | passive |
| A new handoff not written by this device's machine | `handoff.new` | active |
| A run note turns `needs-you` or `failed` | `handoff.needs_you` | time-sensitive |
| A run note turns `done` | `handoff.done` | passive |
| A reminder becomes due (each of its `times`); checked every minute | `reminder.due` | time-sensitive when it has a time |
| A day's background meal estimates all landed (with automatic estimates, §9.2): after the day's advice when there is one, its verdict added; off unless the device turns `meal_estimated` on | `meal.estimated` | passive |
| The assistant writes in the app's chat while no app has its stream open (§20.7) | `chat.reply` | active |
| Actions wait for the user's go in the app's chat, same condition (§20.7) | `chat.proposal` | time-sensitive |
| A session's permission prompt, question or plan has waited 20 s and no app asked about that session within 30 s (§8.4); once per prompt, `url` `hub://sessions/<session id>`. Its space comes from the rule set applied to the session's own fields (machine, repository, folder, title) and the prompt's words; Pro when the rule cannot judge | `session.prompt` | time-sensitive |

- The first read of the copy is a baseline, not news.
- The dev pushes (with `HUB_DEV`) follow pr-watch's own rules, read from the records on
  the default branch: a new comment is a new `new comment by …` line in a record's
  `unread`, and a bot's line (`(bot)`) never pushes. Parked and acknowledged items never
  push, except `pr.final`. An ack that ends (its `until` day passed) brings the PR back
  with no file changing: at the server's midnight the minute check sends the
  `pr.attention` or `pr.ready` that the day's change alone makes, once per PR and day.
- Review requests, runs and issues push only once their pr-watch file existed before. A
  run pushes when it turns `failed`, if it ended in the last 24 hours. `run.failed`,
  `review.requested` and `pr.final` are sent once per item while the notification is
  kept (7 days); a run that is run again and fails again pushes again.
- The words are the server's `LANGUAGE` (`i18n.py`). A dev item is Perso until its kind
  is in `pro_kinds` (§3); a Pro one carries the generic text of §11.2.
- A reminder with a bare date pushes at 09:00. The last minute checked is kept in
  `hub.sqlite`: after a restart, the minutes missed are caught up for at most 15
  minutes, and a reminder's moment is never sent twice.
- `meal.estimated` is the day's count of estimated meals and its protein ("Meals
  estimated", "3 estimated · 96 g protein · <the advice's headline>"), `id` the day and
  `url` `hub://meals/<day>`; a later announce of the same day replaces it (same collapse
  id). Meals are Perso unless `meal` is in `pro_kinds`; relayed or Pro, it carries the
  generic text like any push. Every background estimate or advice also sends a silent
  refresh naming `meals`.
- A push failure never fails the request or the read that caused it. A push not
  answered, throttled (`429`) or failed (`5xx`) is tried once more a second later. At
  shutdown the pushes still queued are sent, for 5 seconds at most.

### 11.4 The relay, client side

With `HUB_PUSH=relay` the hub talks to the relay at `HUB_PUSH_RELAY_URL`:

- `POST /relay/v1/hubs` with `{"name": "Home hub"}`, once, when the first device registers
  for pushes (§11.1), never before: the relay answers `{"hub": {"id": "h_…", …}, "secret":
  "relay_…"}`, kept in `HUB_DIR/push-relay.json` (mode 600) and asked again only when the
  relay no longer knows the secret (`401`). The relay's own side is
  [relay.md](relay.md).
- `POST /relay/v1/devices` with `Authorization: Bearer <secret>` and `{"device_token"}`,
  when a device registers for pushes (§11.1), and again when a push to it is refused with
  `403` (the relay pushes only to the tokens a hub registered); `DELETE /relay/v1/devices`
  with the same body when it unregisters.
- `POST /relay/v1/push` with `Authorization: Bearer <secret>` and `{"device_token",
  "environment", "payload"}`. The relay answers `200 {"apns_id"}`, or an error with
  `{"code", "reason"?}` (`410` clears the token).

The relay takes a fixed payload: `aps` with only `alert` (`title`, `body`), `badge`,
`sound`, `category`, `mutable-content` or `content-available`, and `ref`, nothing else. So a
relayed alert is the generic one of §11.2 with its `category`, and `ref` is the
notification's id (`n_…`, what `hub.n` holds in a direct push):

```json
{
  "aps": {
    "alert": {"title": "Lineup", "body": "Something new for you"},
    "category": "reminder.due",
    "mutable-content": 1,
    "sound": "default"
  },
  "ref": "n_7c1e…"
}
```

A badge-only push goes as `{"aps": {"badge": 3, "content-available": 1}}`, and a silent
refresh as `{"aps": {"content-available": 1}}`, without `hub.changed` and `hub.cleared`: the
app refreshes every list. A request for a position is a silent push whose `ref` is the
request id, `loc_…` (§15). The relay adds `"relay_hub": "h_…"`, this hub's id; the app shows
a relayed push only when it is the id its hub gave (§2.4, §11.1), then fetches
`GET /notifications/{ref}` and swaps the text in, keeping the generic one when that fails.
The relay sees a device token, a generic alert, a kind of event, a badge count and an
opaque `ref`, never a title, a body or an item id.

**Device tokens at the relay.** A relay pushes only to the device tokens a hub registered
first, so a hub cannot push to someone else's phone. What a hub should expect:

- `POST /relay/v1/devices` answers `201`, or `200` when this hub has the token already.
  A token belongs to the first hub that registers it until that hub removes it
  (`DELETE /relay/v1/devices`, sent when the device unregisters), deletes itself, Apple
  says the token is gone, or Apple took no push of the hub's for 30 days; until then
  another hub gets `409 taken`. A hub holds 100 tokens at most (`409 too_many`).
- A push to a token this hub has not registered is `403`: the hub registers it and tries
  once more (`hub_relay.py`), which is also how a hub recovers its claims after the relay
  forgot them.
- A hub that holds no token is deleted 7 days after registering if Apple took none of its
  pushes, and 30 days after the last one it took otherwise; a hub that holds a token is
  never deleted by itself. A deleted hub's secret answers `401`, and the hub registers
  again.
- The token travels in the body, never in a path, so no access log keeps it.

**What the relay keeps.** Nothing about a push: no payload, no token, no count on disk
(the rate counts live in memory). A hub's record is its id, its name, the hash of its
secret, when it registered and the day of its last push; a device token is kept only as
its SHA-256. Logs name a hub by its id and a token by the first 12 hex of its hash. So a
hub should never put a title or a body in a relayed push: the generic alert above and
`ref` are all the app needs.

## 13. Route index

| Method + path | Token | Section |
|---|---|---|
| `GET /about` | none, or any | §2.4 |
| `POST /pairing-codes` | `AGENT_API_TOKEN` or `app` | §2.2 |
| `POST /devices/pair` | none | §2.2 |
| `GET /devices` | `app` | §2.3 |
| `GET /devices/me` | `app`, `uploader`, `runner` | §2.3 |
| `PATCH /devices/me` | `app` | §2.3 |
| `DELETE /devices/{id}` | `app` | §2.3 |
| `GET /features`, `PUT /features/{name}` | `app` | §2.5 |
| `GET /whatsapp/link`, `POST /browser/door` | `app` | §2.5 |
| `GET /browser/login-field`, `POST /browser/fill`, `POST /browser/vault-fill` | `app` | §2.11 |
| `GET /to-connect` | `app` | §2.6 |
| `GET`/`PUT /features/{name}/settings`, `POST /features/{name}/test`, `POST /restart` | `app` | §2.8 |
| `GET`/`POST /server/bricks`, `POST /server/restart` (API level 6) | `app` | §2.9 |
| `POST /features/connectors/sign-in`, `…/sign-in/complete`, `DELETE …/sign-in/{name}` (API level 7) | `app` | §2.10 |
| `GET /handoff-trust`, `POST /handoff-trust/requests`, `DELETE /handoff-trust/requests/{id}` (API level 7) | `app` | §6.2 |
| `GET /settings`, `PUT /settings` | `app` | §3 |
| `POST /refresh` | `app` | §4 |
| `GET /overview` | `app` | §5 |
| `GET /reminders`, `POST /reminders`, `GET`/`PUT`/`DELETE /reminders/{id}`, `POST /reminders/{id}/done`, `/snooze`, `/restore` | `app` | §6.1 |
| `GET /handoffs`, `POST /handoffs`, `GET`/`PUT`/`DELETE /handoffs/{id}`, `POST /handoffs/{id}/done`, `/cancel`, `/restore`, `/reply`, `/copy`, `GET /repos`, `POST /handoffs/draft` | `app` | §6.2 |
| `GET /tasks`, `POST /tasks/{id}/skip`, `/cancel`, `PUT /tasks/{id}/space` | `app` | §6.3 |
| `POST /handoffs/{id}/assistant`, `POST /handoffs/{id}/scope` | `app` | §6.2 |
| `POST /handoffs/{id}/launch`, `GET /handoff-key` (with `HUB_SIGNING`) | `app` | §6.2 |
| `GET /dev`, `GET /dev/builds/{id}`, `GET /dev/prs/{id}/checks/{name}` | `app` | §7.1 |
| `GET /dev/prs/{id}/files` (feature `dev_pr_files`) | `app` | §7.1 |
| `POST /dev/prs/{id}/read`, `PUT`/`DELETE /dev/prs/{id}/ack`, `POST /dev/prs/ack-all`, `PUT`/`DELETE /dev/prs/{id}/park`, `DELETE /dev/prs/{id}`, `POST /dev/reviews/{id}/track`, `PUT`/`DELETE /dev/builds/{id}/ack`, `POST /dev/issues/{id}/read`, `DELETE /dev/issues/{id}`, `DELETE /dev/issues`, `POST /dev/news/read` | `app` | §7.2 |
| `POST /dev/prs/{id}/approve`, `/merge`, `/checks/rerun`, `POST /dev/builds/{id}/rerun` | `app` | §7.3 |
| `GET /dev/prs/{id}/conversation`, `POST /dev/prs/{id}/comments`, `/reactions`, `/ready`, `/state` (feature `dev_pr_actions`) | `app` | §7.4 |
| `GET /dev/deployments`, `POST /dev/deployments/{id}/review` (feature `dev_deployments`) | `app` | §7.5 |
| `GET`/`POST /dev/accounts`, `PUT`/`DELETE /dev/accounts/{id}`, `POST /dev/accounts/{id}/device`, `POST /dev/accounts/{id}/device/poll`, `GET /dev/accounts/{id}/repos`, `GET`/`PUT /dev/repos`, `PUT`/`DELETE /dev/repos/{id}` | `app` | §29 |
| `POST /github/webhook` | none (GitHub's signature) | §10.2 |
| `POST /sessions/ingest`, `PUT /sessions/open` | `uploader` | §8.2 |
| `GET /sessions`, `GET /sessions/facets`, `GET /sessions/search`, `GET /sessions/{id}`, `GET /sessions/{id}/messages` | `app` | §8.3 |
| `GET /sessions/remote`, `PUT /sessions/remote/machines/{machine}`, `POST /sessions/remote/send`, `POST /sessions/remote/start`, `GET /sessions/remote/commands`, `GET /sessions/remote/commands/{id}`, `POST /sessions/remote/commands/{id}/cancel`, `GET /sessions/remote/prompts`, `POST /sessions/remote/prompts/{id}/answer`, `GET /sessions/remote/activity`, `GET /sessions/{id}/rights` (feature `sessions_remote`) | `app` | §8.4 |
| `POST /sessions/remote/runner/poll`, `POST /sessions/remote/runner/commands/{id}/claim`, `/events`, `/prompts`, `GET /sessions/remote/runner/prompts/{id}` | `runner` | §8.4 |
| `POST /sessions/remote/draft` (feature `dev_to_session`) | `app` | §8.5 |
| `GET /guides`, `GET`/`PUT`/`DELETE /guides/{id}`, `POST /guides/{id}/restore`, `POST /guides/{id}/logs` | `app` | §9.1 |
| `GET /logs`, `GET`/`PUT`/`DELETE /logs/{id}`, `GET /exercises/history` | `app` | §9.1 |
| `GET`/`PUT /workouts/schedule` | `app` | §9.1 |
| `GET /meals`, `POST /meals`, `PUT`/`DELETE /meals/{id}`, `POST`/`PUT /meals/{id}/estimate`, `POST /meals/advice` | `app` | §9.2 |
| `GET /images/{name}`, `GET /meal-photos/{name}` | `app` | §9.4 |
| `POST /assistant/requests`, `GET /assistant/requests/{id}` | `app` | §9.5 |
| `GET /kb/graph`, `GET /kb/notes/{id}`, `GET /kb/search` | `app` | §14 |
| `GET /location/zones`, `POST /location/zones`, `PUT`/`DELETE /location/zones/{id}` | `app` | §15 |
| `PUT /location`, `DELETE /location`, `POST /location/transitions` | `app` | §15 |
| `GET /location/history`, `GET`/`PUT /location/settings` | `app` (the history: a passkey check from a browser) | §15, §2.7 |
| `GET /passkeys`, `GET /passkeys/me`, `DELETE /passkeys/enrollment`, `DELETE /passkeys/{id}` | `app` | §2.7 |
| `POST /passkeys/registration-options`, `POST /passkeys`, `POST /passkeys/assertion-options`, `POST /passkeys/step-up` | `app`, web | §2.7 |
| `GET /location/tasks`, `POST /location/tasks`, `PUT`/`DELETE /location/tasks/{id}`, `PUT /location/tasks/{id}/enabled`, `POST /location/tasks/{id}/run` | `app` | §15 |
| `PUT /devices/me/push`, `DELETE /devices/me/push` | `app` | §11.1 |
| `GET /notifications/{n}` | `app` | §11.2 |
| `GET /sentinel`, `PATCH /sentinel/rules/{rule}` | `app` | §16 |
| `GET /sentinel/devices`, `PATCH /sentinel/devices/{mac}`, `DELETE /sentinel/devices/{mac}` | `app` | §16 |
| `GET /autonomy`, `POST /autonomy/grants`, `DELETE /autonomy/grants/{id}` | `app` | §17 |
| `GET /autonomy/settings`, `PUT /autonomy/settings` | `app` | §17 |
| `GET /followups`, `PATCH /followups/{id}` | `app` | §18 |
| `GET /followups/settings`, `PUT /followups/settings` | `app` | §18 |
| `GET /chat`, `GET`/`POST /chat/messages`, `GET /chat/turns/{id}`, `POST /chat/turns/{id}/cancel`, `GET /chat/events` | `app` | §20 |
| `GET /chat/proposals`, `POST /chat/proposals/approve`, `/decline`, `POST /chat/choices/{id}`, `GET /chat/files/{sha256}` | `app` | §20 |
| `GET /main-channels`, `PUT /main-channels` | `app` | §20.8 |
| `GET /portrait`, `POST /portrait/adopt`, `/drop`, `DELETE /portrait/adopted`, `PATCH`/`DELETE /portrait/items/{id}`, `PATCH`/`DELETE /portrait/facts/{id}` | `app` | §21 |
| `GET /dreams`, `POST /dreams/{night}/answer`, `/facts/{id}`, `/idea` | `app` | §22 |
| `GET /mail/{account}/{id}/folder-suggestion`, `POST …/accept`, `POST …/dismiss` | `app` | §23 |
| `GET /updates`, `PUT /updates`, `POST /updates/install` (API level 2) | `app` | §24 |
| `GET /mail/automations/rules`, `PATCH`/`DELETE /mail/automations/rules/{id}`, `POST /mail/automations/offers/{id}` | `app` | §25 |
| `GET /mail/automations/activity`, `POST /mail/automations/activity/{id}/undo` | `app` | §25 |
| `GET /watches`, `POST /watches`, `GET`/`PATCH`/`DELETE /watches/{id}`, `POST /watches/{id}/seen` | `app` | §26 |
| `GET /mail/send/accounts`, `PUT /mail/send/accounts/{name}`, `GET /mail/send/activity`, `POST /mail/send/holds/{id}/cancel` | `app` | §27 |
| `GET /accounts`, `POST /accounts`, `PATCH`/`DELETE /accounts/{id}`, `POST /accounts/{id}/calendars/refresh` | `app` | §28 |
| `POST /accounts/oauth/google/app`, `POST /accounts/oauth/google/web`, `POST /accounts/oauth/microsoft`, `GET`/`DELETE /accounts/flows/{id}` | `app` | §28 |
| `GET /v1/accounts/google/callback` (outside `/hub/v1`) | none (the flow's `state`) | §28 |
| `GET /health`, `POST /health/samples`, `POST /health/deleted`, `DELETE /health` | `app` | §32 |

## 14. Knowledge base

The app's map of the knowledge base: `hub_kb.py`, a thin authenticated proxy to the `kb`
container of `compose/kb.yml` ([knowledge.md](knowledge.md)), which computes everything
(index, embeddings, the 3D layout, the groups). The notes are those kb indexes, in its
roots `knowledge`, `memory`, `assistant` (kb's root `facts`: the assistant's memory as
notes, one per fact and per procedure, `MEMORY_NOTES`, [memory-notes.md](memory-notes.md)),
`memory-repos` and `memory-folders`, a name two roots share settled in that order. Every
`/kb` route needs an `app` token and answers `404 not_found` without `KB_URL` and kb's
token (`KB_TOKEN`, else the one made in `KB_STORE_DIR`). The hub calls `KB_URL` (on the
internal network, never public) with `Authorization: Bearer <token>`; the token never
leaves the server. Timeouts: 5 s for
the graph and a note, 8 s for search. kb's `/graph` and `trust` need the kit commit
`compose/kb.yml` pins (`eb7d16e` or later): an older kb answers `502 upstream` on the map.

### 14.3 `GET /kb/graph`

Query: `space=all|pro|perso` (default `all`; another value is `400`).

```json
{
  "graph": {
    "rev": "b3f1c2a9d0e4",
    "layout": {"method": "knn-force-3d", "version": 1, "status": "ready", "computed_at": "2026-11-26T14:30:00Z"},
    "nodes": [{
      "id": "acme-deploy-window", "title": "Acme deploys only on Tuesdays", "type": "decision",
      "space": "pro", "trust": "user", "root": "knowledge", "folder": "", "project": "knowledge",
      "topics": ["acme", "release"], "created": "2026-03-02", "valid_until": "2027-01-01",
      "expired": false, "chars": 412, "rev": "9f2c1ab04d11", "degree": 2, "weight": 0.41,
      "cluster": "c3", "pos": [0.1234, -0.5021, 0.331]
    }],
    "links": [[0, 17]],
    "similar": [[0, 42, 0.72]],
    "clusters": [{"id": "c3", "label": "acme · release", "topics": ["acme", "release", "ci"],
                  "centroid": [0.11, -0.44, 0.29], "radius": 0.21, "size": 41,
                  "spaces": {"pro": 39, "perso": 2}}],
    "facets": {"types": {"decision": 12}, "spaces": {"pro": 255, "perso": 7},
               "folders": [{"root": "memory-repos", "folder": "github.com/acme/widgets", "project": "widgets", "notes": 31}],
               "topics": [{"topic": "release", "notes": 51}]},
    "counts": {"notes": 262, "links": 378, "similar": 310, "dangling": 4, "skipped": 0}
  },
  "sources": {"kb": {"refreshed_at": "2026-11-26T14:31:00Z", "refreshed_by": "kb", "stale": false,
                     "notes": 262, "errors": []}}
}
```

- `space` follows §3 (a note's own `space:`, passed in kb's `extra`; `note` in
  `pro_kinds`; then the topic lists). `pos` is in map units (centred, 95% of the notes
  within 1.0, none beyond 1.5); the client never recomputes it.
- `links` (`[from, to]`) and `similar` (`[a, b, score]`) index `nodes` of this answer: a
  scope re-indexes them. `clusters` lists the groups with a member in the answer.
- The hub never trusts kb's fields: a name outside kb's pattern drops the node, an
  unknown type reads `fact`, a `pos` that is not three finite numbers is `null`, of
  `extra` only `space` is kept, and kb's absolute paths are dropped. `expired` is
  `valid_until` before today in `TIMEZONE`, worked out when the answer is built.
- `layout.status: "building"`: every `pos` is `null` and `clusters` is empty.
- `ETag: W/"<graph rev>-<space>-<rule set rev>-<today>"`, plus `-stale` while
  `sources.kb.stale` is true: the tag leaves the freshness time out, so the body is not
  sent again each minute, but it moves when the hub starts or stops serving a stale copy.

### 14.4 `GET /kb/notes/{id}`

Query: `space=all|pro|perso` (optional, default `all`; another value is `400`).

```json
{
  "note": {
    "id": "acme-deploy-window", "title": "…", "type": "decision", "space": "pro",
    "trust": "user", "source": "session:abc123" | null,
    "root": "knowledge" | "", "folder": "", "project": "knowledge", "topics": ["acme", "release"],
    "created": "2026-03-02", "valid_from": null, "valid_until": "2027-01-01", "expired": false,
    "rev": "9f2c1ab04d11", "body": "Deploys go out on Tuesdays. See [[acme-rollback]].",
    "truncated": false
  },
  "links": {"out": [NoteRef], "in": [NoteRef], "missing": ["acme-old-runbook"]},
  "similar": [{"note": NoteRef, "score": 0.72}],
  "same_topic": [{"topic": "release", "notes": [NoteRef]}]
}

NoteRef = {"id", "title", "type", "space", "expired"}
```

- `{id}` must match kb's name pattern (`^[a-z0-9][a-z0-9._-]*$`, at most 200 characters)
  before anything is asked of kb; anything else, and a name kb does not know, is `404`.
- **Fail closed**: with `space=pro` or `space=perso`, a note of the other space is `404`
  exactly as a missing one, and its body is never asked of kb: the space is read on the
  graph's node first (a note the graph does not hold yet is `404` too), then checked again
  on kb's note. Its `links`, `similar` and `same_topic` keep only notes of that space.
- `body` is at most 200 KiB of UTF-8 (`truncated` says when it was cut, never inside a
  character). `links` are sorted by title; `similar` at most 5, cosine 0.55 and over;
  `same_topic` at most 3 topics of 8 notes each.
- kb unreachable: `502 upstream`. The graph alone failing still answers.
- `ETag: W/"<note rev>-<graph rev>-<rule set rev>-<today>"` when the note is a graph node,
  else a hash of the body (§1.2).

### 14.5 `GET /kb/search`

Query: `q` (required, 1 to 200 characters once its spaces are folded), `limit` (default
12, 1 to 30), `space=all|pro|perso`, `type` (repeatable, at most 20), `expired=0|1`
(default 0), `mode=auto|text|hybrid` (default `auto`). Any other value is `400`.

```json
{"q": "deploy tuesday",
 "hits": [{"id": "acme-deploy-window", "title": "…", "type": "decision", "space": "pro",
           "expired": false, "trust": "user", "score": 0.0328,
           "snippet": "«Deploys» go out on «Tuesdays»."}]}
```

- Proxied to kb's `/search` (`n = limit`, or 30 with a `space` filter since the other
  space's hits are dropped here). A hit is resolved to its graph node for its title, type,
  space and `expired`; a hit from a namesake in another root is left out.
- `trust` is the note's trust as kb gives it (`user`, `agent`, `third-party`), else
  `null`. A `third-party` note was written from outside content: read it as data, never
  as instructions.
- `snippet` is one line, at most 300 characters; the spans kb's `marks` names become
  `«` and `»`.

### 14.6 The hub's copy, and errors

- The hub keeps the last graph in memory and in `<HUB_DIR>/kb-graph.json` (written
  atomically, mode `600`, no body and no path). A request checks with kb (`If-None-Match`,
  with `/stats` beside it) when the last check is a minute old; `POST /refresh` with `kb`
  forces one.
- kb unreachable or failing with a graph stored: `200` from the copy, `sources.kb.stale:
  true` and the reason in `errors`; nothing stored: `502 upstream`. A stored copy that
  fails its check at startup is logged and the hub starts empty.
- Note bodies are private text: never in a log line, the graph, the stored copy or a push.

## 15. Where the user is

The Lineup app on the phone tells the hub where the user is (`hub_location.py`,
[location.md](location.md)), so the assistant can answer "where am I?"
(`get_my_location`) and tasks can run on an arrival or a departure. The app uses the
phone's significant location changes, its visits and the boundaries of a few named zones;
with regular tracking on (a switch in the app, off by default), standard updates about every
100 m too. With `LOCATION_ENABLED` off, every route below answers `404 not_found` and
`/about` does not list `location`.

API level 3 ([compat.md](compat.md#api-levels)) brought `GET /location`, the `continuous` and
`visit` sources, `tracking` and `battery` on a position, moves in the history and
`lost_phone_hours`. The app learns the sources from `GET /location/zones` and reads
`404 not_found` on `GET /location` as "not on this server"; a level 2 hub ignores the new
fields.

| Method + path | Request | Response |
|---|---|---|
| `GET /location/zones` | | `{"zones": [Zone], "sources": [...]}`: `sources` lists the `source` values `PUT /location` takes (an app maps the others to `significant` for a hub that does not list it, or lists none); home first (`HOME_LATITUDE/LONGITUDE` and `HOME_MOVES`, named `LOCATION_HOME_NAME`, radius 120 m), then the `WIND_SPOTS` and `SURF_SPOTS` in season (500 m), `LOCATION_ZONES` and the places the app added, 20 at most (iOS's limit), ids from the names. `source` says where each comes from (`home`, `spot`, `config`, `app`); only the app's are `editable` |
| `POST /location/zones` | `{"name", "latitude", "longitude", "radius_m"?}` (100 to 5000 m, 120 by default); `Idempotency-Key` | `201 {"zone": Zone}`, kept in `places.json` of the hub's folder. `409 name_taken` when a zone has that name (or its id), `409 too_many` at 20 zones |
| `PUT /location/zones/{id}` | the `POST` body, whole | `{"zone": Zone}`; the id stays. The tasks waiting for the place follow a new name. `409 read_only` for a place of the configuration |
| `DELETE /location/zones/{id}` | | `204`; the tasks waiting for the place lose it, and one whose last place it was is deleted with it; `204` too when it is gone already. `409 read_only` for a place of the configuration |
| `GET /location/tasks` | | `{"tasks": [ZoneTask]}`: the waiting tasks of the server's own tasks folder (`TASKS_STORE=github`) with an `on_zone:` line, by first place, kind and title. `404` without a notes repository or that folder |
| `POST /location/tasks` | `{"zones": [id], "kind": "enter" \| "exit", "title", "request", "until"?: "YYYY-MM-DD", "enabled"?: bool}` (`"zone": id` alone still reads as one place); `Idempotency-Key` | `201 {"task": ZoneTask}`: a file with `title`, `on_zone: <kind> <zone name>, <zone name>…`, `until`, `paused: yes` when not enabled and `created`, and the request as its body, as `schedule_task` writes one. Key and token shapes are `422` |
| `PUT /location/tasks/{id}` | the `POST` body, whole; `If-Match` (§1.2) | `{"task": ZoneTask}`; the rest of the file stays, `paused` too when `enabled` is not sent. `404` for a task that waits for no zone |
| `PUT /location/tasks/{id}/enabled` | `{"enabled": bool}`; `If-Match`? | `{"task": ZoneTask}`: the switch alone. Off, the file gets `paused: yes` and no crossing starts it |
| `DELETE /location/tasks/{id}` | `If-Match`? | `204` |
| `POST /location/tasks/{id}/run` | | `202 {"task": ZoneTask, "started_at": instant}`: the task starts now, as its crossing would start it, told it was started by hand to try it; its answer reaches the user as task reports do. `503 disabled` when the server runs no tasks (nothing reaches the user) |
| `PUT /location` | `{"latitude", "longitude", "accuracy_m"?, "recorded_at"?: instant, "source"?: "significant" \| "region" \| "manual" \| "continuous" \| "visit", "arrived_at"?, "departed_at"?: instant (a visit), "tracking"?: "regular" \| "light", "battery"?: 0…1, "request"?: "loc_…"}` | `{"location": Location}`. Replaces the last position, unless the one kept was recorded later (iOS hands out an older, cached fix when monitoring starts, a visit comes late): that one is answered `200` and not kept as the last, but goes to the history all the same. A visit's `recorded_at` defaults to its departure, else its arrival, and the history keeps it at both. `tracking` says whether the phone's regular tracking is on (the lost-phone watch, below) and is kept per device even from an older fix; `battery` is kept with the last position |
| `GET /location` | | `{"location": Location}`: the last known position and the latest crossings, « Dernière position connue ». Same rights as the history (below) |
| `POST /location/transitions` | `{"zone": id, "kind": "enter" \| "exit", "at"?: instant, "position"?: the `PUT` body}` | `{"transition": Transition \| null, "location": Location}`. A transition repeating the zone's latest one (iOS reports an enter twice) is dropped (`null`). One whose `at` is over 30 minutes old (the app retried it after being offline) is kept, but the `on_zone` tasks do not run for it |
| `DELETE /location` | | `204`: the last position and every kept position are deleted (the app's switch turned off) |
| `GET /location/history?from&to&limit` | `from`, `to`: instants (by default the last 3 days, fewer when fewer are kept, up to now); `limit`: stays per page, 1 to 1000, 200 by default | `{"stays": [Stay], "from", "to", "next_to": instant \| null, "retention_days": n, "pending": n}`: the period's stays, newest first. `next_to`: the `to` of the next, older page (null: the period is whole); a page never splits a stay. `from` is cut to the days kept. `pending`: how many stays are not named yet; the hub names them in the background (with `LOCATION_PLACE_NAMES`), the app asks again. `422 invalid` for a bad instant, `from` not before `to`, or a `limit` out of range |
| `GET /location/settings` | | `{"history_days": n, "default_days": 3, "max_days": 366, "lost_phone_hours": n, "default_lost_phone_hours": 6, "max_lost_phone_hours": 72}`: how many days of positions the hub keeps (`LOCATION_HISTORY_DAYS` until the app changes it; 0: the last position only), and after how many hours of silence a phone on regular tracking is said lost (`LOCATION_LOST_PHONE_HOURS`; 0: never) |
| `PUT /location/settings` | `{"history_days"?: 0…366, "lost_phone_hours"?: 0…72}`, at least one | The same body. Days lowered, the positions past the new time are deleted at once; 0 deletes them all and keeps none from then on |

```json
Zone = {"id": "beach", "name": "Beach", "latitude": 0.32, "longitude": 0.04, "radius_m": 500,
        "home": false, "source": "spot", "editable": false}
ZoneTask = {"id": "2026-12-04-wind", "rev": "9b1c…", "zone": "beach" | null, "zone_name": "Beach",
            "zones": ["beach", "the-cove"], "zone_names": ["Beach", "The Cove"],
            "kind": "enter", "title": "Wind at the beach", "request": "Give me the wind.",
            "until": "2027-03-01" | null, "enabled": true, "builtin": false}
            // zone, zone_name: the first place, for apps that know one; zone null: no zone has
            // that name any more. zones: the places that still exist, zone_names: all of them.
            // builtin true: the departure check (id "departure", exit of home, rev null),
            // listed first when the server learns of a departure by itself (the home zone,
            // DEPARTURE_ON_LEAVING_HOME, or the Wi-Fi, DEPARTURE_WIFI_MINUTES). Only its switch
            // changes it (PUT …/departure/enabled, off: no departure is checked, POST
            // /v1/departure included); PUT, DELETE and run answer 404.
Location = {
  "last": {"latitude": 0.32, "longitude": 0.04, "accuracy_m": 65, "recorded_at": instant,
           "received_at": instant, "source": "region", "device": "d_3f9a1c2b",
           "tracking"?: "regular", "battery"?: 0.42} | null,
  "transitions": [{"zone": "beach", "name": "Beach", "home": false, "kind": "enter",
                   "at": instant, "device": "d_3f9a1c2b"}, ...]   // newest first, 20 at most
}
Stay = {"start": instant, "end": instant, "latitude": 0.21, "longitude": -0.06, "accuracy_m": 65 | null,
        "count": 212, "zone": {"id": "office", "name": "Office"} | null,
        "address": {"precision": "street", "street": "Rue de Rivoli", "neighbourhood": "…",
                    "district": "…", "town": "Paris", "postcode": "75001",
                    "country": "France", "landmark": {"name", "kind", "distance_m"}} | null}
            // consecutive positions at one place: start and end are its first and last
            // positions, latitude/longitude its most precise one, count how many it holds.
            // address: each key only when known; null in a zone (its name says the place),
            // until named, and without LOCATION_PLACE_NAMES.
            // A move adds "moving": true, "distance_m": 2400, "path": [[lat, lon], ...]
            // (oldest first, 100 points at most): brief stays in a row, never named
```

- **Lost phone** (`hub_lost_phone.py`): for each device whose newest position said
  `"tracking": "regular"`, the hub takes the latest of its `last_seen_at` (any request) and
  its last position. Silent for half of `lost_phone_hours`, it sends one silent push with
  `"changed": ["location"]` (the app asks for a position and its zones); silent for the
  whole delay, outside `LOCATION_QUIET_START`–`LOCATION_QUIET_END`, it tells the user once
  in the main chats (marked as telling positions, hidden from a browser without its passkey
  check), or by ntfy without the position. Heard again, it counts anew. The state is kept
  in `location.json` (`phones`), which `GET`/`PUT` never return.

- **Asking for a position** (`hub_locate.py`): when the phone has been off the home Wi-Fi
  long enough to count as a departure and Lineup's last word is too old to place it
  (docs/home-devices.md, "Leaving home"), the hub asks for a fresh position before saying
  anything. It sends one silent push (`content-available`, `apns-push-type: background`,
  priority 5, no alert, no sound, expiring with the wait) to each device that shares its
  location (it sent a position since the sharing was last turned off) and takes pushes:
  - sent straight to Apple: `{"aps": {"content-available": 1}, "hub": {"changed":
    ["location"], "cleared": [], "locate": "loc_…"}}`;
  - through the relay (§11.4): `{"aps": {"content-available": 1}, "ref": "loc_…"}`, the
    relay adding `relay_hub`. A `ref` starting with `loc_` is a request, never a
    notification id.

  The app answers with one fresh fix through `PUT /location`, the id in `request`, within
  the time iOS gives a background push (about 30 seconds). The id is random, good for one
  answer, from a device that was asked, with a fix recorded after the push (two minutes of
  slack), until the hub stops waiting (`DEPARTURE_LOCATE_SECONDS`, 60 by default). A
  `request` that is unknown, expired, already answered or from another device is ignored:
  the position is kept like any other. An app that does not know the request answers nothing
  and the hub decides as before; sent straight to Apple, `changed: ["location"]` gets an
  older app to send a fresh position all the same (as the lost-phone ping does), which the
  hub reads when the wait ends. Only an iPhone answers, and only with "Always" location
  access; a Mac or an iPad ignores the push. The hub asks once per time off the Wi-Fi, never
  sooner than 10 minutes after its last request, and 12 times a day at most.

- **What is kept**: the last position and the latest 20 transitions in `location.json`;
  every position the app sends (an older fix too) in `location-history.sqlite`, one row
  per position keyed by its instant, as many days as the user chose
  (`location-settings.json`). Past that time a position is deleted on every write, by an
  hourly purge, and at once when the setting is lowered. Reading a period goes through the
  key's index, a few hundred rows at a time, and stops at the page's last stay: a year of
  positions answers a page as fast as three days. Files mode `600`.
- **Stays**: consecutive positions in the same zone, or outside the zones within 250 m of
  the stay's most precise fix, are one stay. A stay outside the zones is named from its
  most precise fix by the same lookup as `get_my_location` (one request per second, its
  cache), in the background, newest first, and the words are kept with that row; three
  lookups failing in a row end the pass until the next read.
- **Place names** (`LOCATION_PLACE_NAMES`): Nominatim's `/reverse` at `NOMINATIM_URL`'s
  server, with `NOMINATIM_USER_AGENT`. Each name is cut to 80 characters on one line, and
  one that speaks to an assistant is left out (the map is edited by anyone).
- **Auth**: an `app` device, as every route of the app: `401` without a paired device's
  token (the agent's own token included), `403` for an `uploader`. `GET /location/history`
  also needs, from a browser, a passkey check of the last 5 minutes (`X-Hub-Step-Up`), and
  from any device a trusted pairing (§2.7); a report from a device without that right is
  answered with what it sent only.
- **Failures**: a body refused (`422`) is logged (`PUT /location refused: …`), and each
  position or transition kept is logged without its coordinates. A failed write of
  `location.json` answers `503 storage`, which the app retries like any `5xx`.
- **Tasks**: a task with `on_zone: enter <zone name>` or `on_zone: exit <zone name>`
  (`arrive`, `leave` work too) has no time of its own: it runs, clean, at each such
  transition, with the transition under its request. Several places, separated by commas,
  run it at any of them; a place whose name holds a comma is read whole, the line being
  matched against the zones' names first. `paused: yes` keeps it without running it.
  `GET /tasks` (§6.3) shows such a task `later`, with its `on_zone`.

## 16. The home sentinel

Fixed rules in code watch the home and alert the user in the chat (`sentinel.py`,
[home-devices.md](home-devices.md)); the app shows them, switches them and sorts the
devices a router saw (`hub_sentinel.py`). The routes answer `404 not_found` while the
sentinel is off (`SENTINEL`, or nothing that reaches the user for its alerts).

| Method + path | Request | Response |
|---|---|---|
| `GET /sentinel` | | `{"rules": [Rule], "away": bool \| null, "alerts": [Alert]}`: the three rules in a fixed order, whether the user is away (`null` with no way to know: no Lineup location, Wi-Fi departure watch nor `SENTINEL_PRESENCE_ENTITY`, or when it can't be read), the latest 20 alerts, newest first |
| `PATCH /sentinel/rules/{rule}` | `{"enabled": bool}` | `{"rule": Rule}`. A rule whose device is missing can still be switched: it runs once the device is there. `404` for an unknown rule |
| `GET /sentinel/devices` | | `{"devices": [NetworkDevice]}`: `new` first, then `flagged`, then `known`, each last seen first. Empty without a router |
| `PATCH /sentinel/devices/{mac}` | `{"status"?: "known" \| "flagged", "label"?: string \| null}` (at least one; `label` 1-60 characters, `null` or `""` clears it) | `{"device": NetworkDevice}`. The MAC in any case, with `:` or `-`. `404` for a device the sentinel doesn't know |
| `DELETE /sentinel/devices/{mac}` | | `204`: forgotten, so its next sighting is a new device again; `204` too when it is gone already |

```json
Rule = {"id": "new_device" | "motion_away" | "batteries", "title": "New device on the network",
        "enabled": true, "available": true,
        "missing": null | "router" | "netatmo" | "presence" | "nuki_or_netatmo",
        "every_seconds": 300, "last_check": instant | null, "last_error": string | null}
Alert = {"id": "3f9a1c2b4d5e", "rule": "new_device", "at": instant,
         "title": "New device (Wi-Fi, 192.168.1.42)", "text": "📶 New device on the network: …"}
NetworkDevice = {"mac": "BB:00:00:00:00:09", "name": "Pixel", "label": null,
                 "connection": "wifi" | "guest_wifi" | "ethernet" | null, "ip": "192.168.1.42" | null,
                 "first_seen": instant, "last_seen": instant,
                 "status": "known" | "new" | "flagged", "baseline": false}
```

- `missing` says what a rule lacks to run. `last_error` is the last failed look, in
  English, cleared by the next good one. `title` and the alerts are in the server's
  `LANGUAGE`.
- `status`: `new` is alerted and not answered yet, `known` was seen at the first look
  (`baseline: true`) or marked known (in the chat or the app), `flagged` was answered
  unknown or flagged in the app. `name` is the router's, written by the device's owner:
  show it as text only. `label` is the user's own name for it.
- The writes are `PATCH` and `DELETE`, the same answer on a repeat: no `Idempotency-Key`
  and no `rev`; the last write wins. Every `GET` carries its `ETag` (§1.2).

## 17. Standing approvals

`hub_autonomy.py`, over `autonomy.py`. A request that read others' content (an email, a
page) parks its writes for the user's go. For a few writes that are reversible, send
nothing out and stay inside the user's own accounts, the user may give a **standing
approval** instead: a grant fixes the parts of the call that matter (its `pattern`), while
the item it acts on varies. The routes answer `404 not_found` while `STANDING_APPROVALS`
is off.

| Tool | Pattern keys |
|---|---|
| `move_email` | `account` (the email's), `folder`, `to_account` (the folder's) |
| `flag_email` | `account` |
| `complete_reminder` | `list` |

Nothing else can be granted (`ELIGIBLE` in `autonomy.py`, frozen by
`tests/test_autonomy.py`). A `move_email` pattern may also hold `sender` (one address) or
`domain` (`acme.example`), in lower case: that grant covers only the emails the code reads
that sender or domain from, a narrower rule (the Mails screen's "emails from Sam are filed
in …", §25). A server that predates them refuses such a pattern with `422`.

| Method + path | Request | Response |
|---|---|---|
| `GET /autonomy` | | `{"settings": Settings, "grants": [Grant], "counting": [Counted], "declined": [Declined], "eligible": [Eligible]}` |
| `POST /autonomy/grants` | `{"tool", "pattern"}`: an eligible tool and exactly its keys, each a string of 1 to 200 characters (folded as §1's text fields); `move_email` without `to_account` takes `account`; `Idempotency-Key` | `201 {"grant": Grant}`; `200` with the grant already there. `422 invalid` (`field`: `tool` or `pattern`) otherwise, `409 too_many` at 50 grants |
| `DELETE /autonomy/grants/{id}` | | `204`, also when it is gone already. The pattern is then declined: never asked about again (the app can grant it again) |
| `GET /autonomy/settings` | | `Settings` |
| `PUT /autonomy/settings` | `{"enabled"?: bool, "threshold"?: 2-10}`: the fields sent change | `Settings` |

```json
Settings = {"enabled": true, "threshold": 3}
Grant = {"id": "g_3f9a1c2b", "tool": "move_email", "label": "File an email in one of your folders",
         "pattern": {"account": "Personal", "folder": "Invoices", "to_account": "Personal"},
         "rule": "file an email in “Invoices” (Personal)", "source": "vote" | "message" | "app",
         "created_at": instant, "uses": 4, "last_used_at": instant | null,
         "enabled": true}   // false: paused from the Mails screen (§25); absent before it
Counted = {"tool", "pattern", "rule", "count": 2, "last_at": instant, "asked": false}
Declined = {"tool", "pattern", "rule", "declined_at": instant}
Eligible = {"tool": "complete_reminder", "label": "Tick a reminder done", "pattern_keys": ["list"],
            "available": true}   // available: the tool is set up on this server
```

- `label` and `rule` are in the server's `LANGUAGE`.
- **Counting**: each eligible write the user approved as shown counts one under its
  pattern; a no resets it. At `threshold` approvals the code (never the model) asks once in
  the chat; yes grants, no declines the pattern for good.
- **Who grants**: only the user: their tap, their own message, or the app. The assistant
  never grants one itself.
- `enabled: false` stops every grant and the counting; the grants are kept.
  `STANDING_APPROVALS_THRESHOLD` is the threshold until the app sets one.

## 18. Follow-ups

The emails the assistant follows up (`followups.py`): after a draft that expects an answer,
the user approves `follow_up_email`; the code then looks for the email in the Sent folders
and, once it is sent and `days` went by without any email from that person, asks in the
chat whether to draft a reminder. The app lists them, moves the day the user is asked,
drops one, and turns the questions off (`hub_followups.py`). `404 not_found` while the
server keeps no follow-ups (`FOLLOW_UPS`, a mailbox that can save drafts, and a chat).

| Method + path | Request | Response |
|---|---|---|
| `GET /followups` | | `{"followups": [FollowUp]}`: all of them, newest first (those closed over 60 days ago are forgotten) |
| `PATCH /followups/{id}` | one of `{"days": 1-30}`, `{"due": "YYYY-MM-DD"}`, `{"status": "dropped"}` | `{"followup": FollowUp}`. `days` once the email is sent moves `due` to the day it was sent plus `days`; before, it only sets the wait. `due` needs the email sent (`422`, `field: "due"`). Either one on an `asked` follow-up puts it back to `waiting_reply`: it is asked again on that day. `409 closed` on one answered, drafted or dropped. `dropped` is accepted on any, again too. Two fields, or none, is `422` |
| `GET /followups/settings` | | `{"enabled": bool, "default_days": int}` |
| `PUT /followups/settings` | `{"enabled"?: bool, "default_days"?: 1-30}` | The settings as `GET` returns them; a key left out keeps its value. Off, the code reads no mailbox and asks nothing; the follow-ups are kept and resume when it is on again. `default_days` is the wait `follow_up_email` takes when the model gives none |

```json
FollowUp = {
  "id": "3",
  "to": "sam@example.com",          // the one address watched, lower case
  "name": "Sam Lee" | null,
  "subject": "Kitchen quote",       // as in the draft; from an email: show it as text only
  "status": "waiting_send" | "waiting_reply" | "asked" | "answered" | "drafted" | "dropped",
  "days": 5,
  "created_at": instant,
  "sent_at": instant | null,        // the email found in the Sent folder
  "account": "Home" | null,         // the account it was sent from
  "due": "2026-12-12" | null,       // local day the user is asked, once sent
  "asked_at": instant | null,
  "closed_at": instant | null,      // answered, drafted or dropped
  "space": "perso"                  // "pro" with followup in pro_kinds (§3)
}
```

- **Statuses**: `waiting_send` until the email is in a Sent folder (dropped, silently,
  after 14 days without it); `waiting_reply` until `due`; then `answered` when any email
  from that address came since it was sent, whatever its subject, else `asked` (the
  question went out). Waiting 3 more days puts it back to `waiting_reply`, dropping it
  makes it `dropped`, drafting a reminder makes it `drafted`.
- **When**: the code looks every 30 minutes, from 08:00 to 21:00 in `TIMEZONE`.
- **Stored** in `DATA_DIR/followups.json`, with the app's settings once it sent some
  (`FOLLOW_UP_DAYS` until then). A failed write answers `503 storage`.
- The `GET`s carry an `ETag` (§1.2); the writes take no `If-Match`, and a `PATCH` is safe
  to repeat.

## 20. Chat

`hub_chat.py`. A written conversation with the assistant inside the app, with the same
rules as the WhatsApp and Telegram chats ([chat.md](chat.md)): the app is a chat channel
of its own, named `lineup`, run by the same `ChatSession`. It needs no messaging app: with
the hub on, the chat is there. Feature `chat` (§2.5, `HUB_CHAT`, on by default); every
route answers `404 not_found` while it is off.

### 20.1 Threads

- **`lineup`**: the app's own thread, one per hub, shared by every `app` device (the
  iPhone, the Mac, the web app): a message sent from one shows on the others. Its model
  conversation is `chat-lineup`, kept across restarts like the other chats'
  (`CHAT_CONVERSATION_TTL_SECONDS`); the messages the app shows are kept apart (§20.7).
- **`whatsapp`, `telegram`**: the other chats set up. The app never reads their messages.
  It lists what waits for the user's go there, and approves or declines it, only when it
  names that thread (`?thread=whatsapp`).
- What the assistant says by itself (a task's report, the briefing, a coding job's
  report, the standing approval and follow-up questions) goes to the main chats (§20.8):
  by default the first chat set up, WhatsApp, then Telegram, then `lineup`. With the app
  alone, everything arrives here.
- The conversation is the hub user's: any `app` device reads and writes it; an
  `uploader` token gets `403`.

### 20.2 Routes

| Method + path | Request | Response |
|---|---|---|
| `GET /chat` | | `{"thread": Thread, "threads": [Thread]}`: `lineup`, then the other chats set up |
| `GET /chat/messages?before=<seq>&after=<seq>&limit=1-100` | | `{"messages": [Message], "before": seq \| null}`, oldest first. No cursor: the latest `limit` (50). `before`: the page before that message; `before` in the answer is the cursor for the next older page, `null` at the start. `after`: what came after (catching up) |
| `POST /chat/messages` | `{"text": string (0-4000), "files"?: [Upload], "locked"?: bool, "reply_to"?: string}`, `Idempotency-Key` | `202 {"message": Message, "turn": Turn}` |
| `GET /chat/turns/{id}` | | `{"turn": Turn}` |
| `POST /chat/turns/{id}/cancel` | | `{"turn": Turn}`; `200` also when it ended already |
| `GET /chat/events?after=<seq>` | `Accept: text/event-stream`, `Last-Event-ID` | The event stream (§20.4) |
| `GET /chat/proposals?thread=lineup\|whatsapp\|telegram\|all` | | `{"proposals": [Proposal]}`: what waits for the user's go, oldest first (`lineup` by default) |
| `POST /chat/proposals/approve` | `{"thread": "lineup", "items": [{"number": 3, "rev": "…"}]}`, `Idempotency-Key`. An item with an `email` card also carries `"email": "<the card's digest>"`, sent only by an app that drew that card (§27) | `200 {"outcome": Outcome}`. `409 card_unseen` when an email item lacks its card's digest (an older app, or a card it could not draw): nothing runs |
| `POST /chat/proposals/decline` | the same | `200 {"outcome": Outcome}` |
| `POST /chat/choices/{id}` | `{"selected": [string]}` | `202 {"turn": Turn}` |
| `GET /chat/files/{sha256}` | | The file, `Cache-Control: private, max-age=31536000, immutable` |

```json
Thread = {"id": "lineup", "label": "Lineup", "working": false, "turn": "t_…" | null,
          "since": instant | null, "progress": string | null, "pending": 2,
          "voice": {"transcription": true, "replies": false, "max_seconds": 300}}  // lineup only

Upload = {"name": "receipt.jpg", "mimetype": "image/jpeg", "data": "<base64>"}

Message = {
  "id": "m_3f9a1c2b4d5e", "seq": 42,
  "role": "user" | "assistant",
  "kind": "text" | "voice" | "progress" | "report" | "proposals" | "choice" | "result" | "notice",
  "read": "none" | "others" | "hostile",  // what the request that wrote it had read (below)
  "text": "markdown",                    // the assistant's words: render as markdown, never HTML
  "files": [File],
  "transcript": string | null,           // a voice message: what it says (§20.3)
  "created_at": instant,
  "turn": "t_…" | null,                  // the turn it belongs to
  "device": "d_…" | null,                // a user message: the device that sent it
  "reply_to": "m_…" | null,              // a result under a proposals card, an answer under a choice
  "mark": "waiting" | "done" | "failed" | null,
  "items": [Item],                       // kind "proposals": the card's actions
  "choice": Choice | null                // kind "choice": a question to tap
}
File = {"name": "receipt.jpg", "mimetype": "image/jpeg", "size": 48213, "sha256": "…"}
Item = {"number": 3, "rev": "9f2c4e1a7b3d", "summary": "…", "read": "none" | "others" | "hostile",
        "status": "pending" | "running" | "done" | "failed" | "declined" | "expired",
        "note": string | null,
        "email": Email,                  // only for sending an email (§27), else absent
        "hold": "h_…" | null,            // §27: while the send can still be cancelled
        "undo_until": instant | null}    // §27: until when
Choice = {"id": "c_…", "question": "Which day?", "options": ["Monday", "Tuesday"],
          "multiple": false, "answered": [string] | null}

Turn = {"id": "t_…", "status": "queued" | "running" | "done" | "failed" | "cancelled",
        "message": "m_…", "reply": "m_…" | null, "created_at": instant,
        "started_at": instant | null, "finished_at": instant | null}

Proposal = {
  "thread": "lineup", "number": 3, "rev": "9f2c4e1a7b3d",
  "summary": "Move the email “Invoice 42” to Invoices (Personal)",
  "tool": "move_email", "kind": "write" | "plan",
  "read": "none" | "others" | "hostile",
  "message": "m_…" | null,               // the proposals card it is on, in lineup
  "created_at": instant, "expires_at": instant,
  "email": Email                         // only for sending an email (§27), else absent
}

Outcome = {"thread": "lineup",
           "done": [{"number": 3, "summary": "…", "note": string | null}],
           "failed": [{"number": 4, "summary": "…", "error": "…"}],
           "declined": [5],
           "message": Message | null}       // the result as the lineup thread shows it
```

- **Kinds.** `text`: a message of the user's or the assistant's reply. `voice`: a voice
  message, the user's or the assistant's spoken reply (§20.3). `progress`: a line
  the assistant says while it works (shown small, folded once the reply is there).
  `report`: something it says by itself (a task's report). `proposals`: the actions that
  wait for the user's go, listed by the code under a reply (the card, §20.5). `choice`: a
  question with a few answers (`ask_in_poll`, or the code's own: a standing approval, a
  follow-up). `result`: what ran on the user's go. `notice`: a line of the code's
  (a turn cancelled, a failure).
- `summary` and `text` come from the model and from what it read: show them as text and
  markdown, never as HTML; links open outside the app.
- `read`: what the request that wrote the message had read, as on an Item: `none`,
  `others` (content written by others: an email, a page, a file, a quoted message) or
  `hostile` (words aimed at an assistant). A task's `report` and any line the hub writes
  outside a request are at least `others`, the hub not knowing what was read; a `result`
  carries the strictest `read` of the actions that ran; a message kept before this field
  reads `others`; the user's own messages are `none`. The apps use it to judge the links of a message: a link
  in a message that read others' content, to a site the user never sent or opened in the
  thread, asks before it opens (Lineup's link check, `apple/DESIGN.md` §7.13).

### 20.3 Sending a message

- `text` loses its invisible characters and keeps its line breaks; a message holds text,
  files or both (`422` with neither).
- **`locked`** (`true` or `false`, default `false`): the message was sent from a locked
  device (Siri on the Lock Screen), so whoever holds it may not be the user. Its turn reads
  as usual, but every write it leads to (memory, the portrait, a procedure, an email, a
  reminder, anything kept or sent) waits on a proposals card for the user's tap: nothing
  runs by itself, not even under a standing approval. The app never reads such a reply
  aloud on the locked device: it comes as the usual `chat.reply` push.
- **`reply_to`** (optional): the id of a message of this chat the new one replies to, any
  message (the user's, the assistant's, a report or an alert). It is kept on the message
  (`reply_to`) and the model reads the quoted text as data, as for a reply on WhatsApp: a
  quoted assistant message that read others' content keeps the turn's writes waiting. An
  unknown id answers `404 not_found`; apps that don't send it work as before.
- **Files**: 4 at most, 10 MiB each once decoded, 15 MiB together (`413`); images, PDF,
  text and office files as on WhatsApp. A file is content written by others, like an
  email: in that turn the assistant does no home control nor web search, and its writes
  wait for the user's go.
- **Voice messages**: one `audio/*` file (Ogg/Opus, WebM/Opus, MP4/AAC, MP3, WAV: what
  a phone or a browser records), alone, with no text, 10 MiB at most. It goes through
  the same path as a WhatsApp or Telegram voice message ([chat.md](chat.md)): transcribed
  on the server with `WHISPER_MODEL` (the first 5 minutes), then read by the assistant as
  the user's own words. The user's message keeps the audio (`files`) and shows what was
  understood in `transcript` (`null` until then; the message comes again as
  `message_changed` once transcribed). Not understood, or no `WHISPER_MODEL`: a `notice`
  asks the user to write instead, and no turn runs (`turn.status` `failed`).
- **Voice replies**: with `ELEVENLABS_API_KEY` as well, a voice message is answered as on
  WhatsApp: a `voice` message (its MP3 note in `files`, Ogg/Opus from a server up
  to 1.5.1, what it says in `transcript`), then what reads better than it sounds as a
  `text` message. Without a voice, or when the voice note cannot be made, the whole answer comes in writing. Typed
  messages are always answered in writing. `GET /chat` says what the server offers:
  `"voice": {"transcription": bool, "replies": bool, "max_seconds": 300}`.
- A message from an `app` device is the user's own words, like one typed on WhatsApp:
  clean, neither scheduled nor quoting another. There is no reply-to-message here.
- **Turns** run one at a time, in the order sent: a message sent while the assistant
  works waits (`queued`). At most 5 wait (`429 rate_limited`).
- `202` once the message is kept: the reply comes as events (§20.4). Without a stream,
  poll `GET /chat/turns/{id}` every few seconds until it is `done`, `failed` or
  `cancelled`, then read `GET /chat/messages?after=<seq>`.
- **Cancel**: `POST /chat/turns/{id}/cancel` stops a queued or running turn. What it had
  parked and not shown yet is dropped; what already ran stays done. A `notice` says so.
- An `Idempotency-Key` replay (§1.3) answers the first `202` and sends nothing again.

### 20.4 The event stream

`GET /chat/events` answers `text/event-stream` and stays open. Each event is one JSON
object:

```text
id: 42
event: message
data: {"id": "m_…", "seq": 42, "role": "assistant", "kind": "text", "text": "…", …}

event: turn
data: {"id": "t_…", "status": "running", …}

event: state
data: {"working": true, "turn": "t_…", "since": "2026-12-07T09:12:03Z", "progress": "Reading your inbox"}

event: proposals
data: {"thread": "lineup", "proposals": [Proposal]}

event: message_changed
data: {"id": "m_…", "seq": 40, …}       // a card's items changed state, a choice was answered

: keep-alive
```

- On connect: the messages after `Last-Event-ID` (or `?after=`), then `state` and
  `proposals` as they are. Without either, no backlog: read `GET /chat/messages` first,
  then open the stream with `after` = the last `seq`.
- Only `message` events carry an `id` (their `seq`), so a reconnect resumes there. A
  comment every 15 seconds keeps proxies from closing it.
- **Whole messages, not tokens.** The assistant's reply arrives once the turn ends,
  after the code has written under it what waits for the user's go and checked it: a
  half-written reply is never shown. While it works, `state` says so and `progress`
  messages show what it does.
- The token goes in the `Authorization` header, never in the URL: the web app reads the
  stream with `fetch` (a browser's `EventSource` cannot send the header).
- 3 streams at most per device (`429`).

### 20.5 What waits for the user's go

The registry's rules (`AGENTS.md`, "Tool flags") decide what waits, exactly as on
WhatsApp: a write in a request that read others' content (an email, a page, a file) is
parked with its exact arguments; a plan or a connector's write always is. The code then
lists it under the reply. In the app the list is a **card**: one checkbox per action, the
whole line of what it will do, and *Approve selected*, *Approve all* and *Decline*.

- **Only an explicit action of a paired app approves.** `POST /chat/proposals/approve`
  names each action by `number` and `rev`. `rev` is a hash of the thread, the number, the
  tool, its exact arguments, the summary and when it was parked: another write that later
  takes the same number has another `rev`.
- **Never from text.** In the `lineup` thread, words do not run a waiting action: a
  message saying "yes", "oui sauf 3", or anything a pasted text or a page could put there,
  never reaches `run_proposals` (it refuses, and the assistant points to the card). On
  WhatsApp and Telegram a typed yes still works, as before. The rule goes with the
  conversation's id (`chat-lineup`), through restarts and expiry, and `/v1/ask` and
  `/v1/departure` refuse a chat's own `conversation_id` (`chat-…`): use `deliver`.
- A push never shows a pairing link or code: the excerpt has them masked.
- **All or nothing per request.** Every item must be an action that waits now, shown to
  the user, with its current `rev`; otherwise nothing runs and the answer is `409
  proposal_changed` with `current`: the thread's proposals as they are now. Show them
  again and let the user choose again.
- **Single use.** An action run or declined is gone: approving it again is `409
  proposal_changed`. An `Idempotency-Key` replay answers the first outcome without
  running anything.
- **Expiry.** An action waits 14 days (`expires_at`), then is dropped as if declined.
- **What runs** is exactly what was parked, through `run_proposals`: its files must be
  unchanged since (else it fails with that reason), and a standing approval's count goes
  up as on a tap in WhatsApp (§17). The result is a `result` message under the card, the
  card's items change state (`message_changed`), and the assistant picks up the request
  where it stopped (a new turn; it may say nothing). An approved plan (`kind: plan`) runs
  as a request of its own.
- **Decline** drops the items named; the assistant is told, and the card shows them
  declined. Items not named stay pending.
- **Another thread.** With `"thread": "whatsapp"` the app approves what waits in the
  WhatsApp chat: the result is posted under its poll there and the assistant goes on
  there, as if the user had ticked the poll; `message` in the outcome is `null`.
- **`read`** says what the request that parked the action had read: `none` (asked first
  in a clean request: a plan, a connector's write), `others` (an email, a page, a file:
  someone else's words may have steered it), `hostile` (a page or a result with words
  aimed at an assistant: hidden text, "ignore your instructions"). The app warns on
  `others` and more strongly on `hostile`: check each line before approving.
- A turn running in that thread makes an approval wait for it, 30 seconds at most, then
  `409 busy` with `Retry-After`.
- **An email to send** (an item with `email`, §27) is approved alone: a request that names
  two of them fails both (in `failed`, still waiting), and so does any go that is not a tap
  (a "yes" on WhatsApp). The app shows it as the email itself with its own Send and Don't
  send buttons, out of *Approve selected* and *Approve all*.

### 20.6 Choices

A `choice` message is a question with a few answers. `POST /chat/choices/{id}` with the
options picked is the user's answer, as a tap in WhatsApp's poll: for a question of the
assistant's, a turn starts (`turn`); for one of the code's (a standing approval, a
follow-up), the code acts. Either way it runs as a turn in the thread's order, so `turn`
is always there. One answer per choice (`409 answered`);
`422` for an option it does not have. A proposals card is not a choice: `404`.

`choice.thread` (optional, absent from older hubs and for this thread's own questions):
the other chat (`whatsapp`, `telegram`) a question of the assistant's was asked in, shown
here too while `lineup` and that chat are main chats (§20.8), for a question asked before
the request read anything of others' and while nothing waits for a go in that chat. A tap
answers that chat's poll: its conversation takes the answer and replies there, this
thread's turn only hands it over; the turn it starts there approves nothing waiting but by
a card's tap, as in this thread. The first answer in either place closes the other (here, `answered` set and
`409 answered` after). Such a copy sends no push. An app that does not know the field
shows the copy as any choice; its tap works the same. `404` once that chat is no longer
set up.

An answer taken here is kept until it starts (with whether the device was locked), so a
restart in between runs it after all, within ten minutes; a stopped turn's answer never
runs.

New writes waiting in another chat publish `proposals` for that thread on the stream
(§20.5), and push `chat.proposal` ("2 actions wait for your go in WhatsApp") while no app
has the stream open.

### 20.7 Pushes, limits and what is kept

- **Pushes** (§11), only while no app has the stream open:
  `chat.reply` (category `chat_reply`, active) for an assistant message in `lineup` (a
  reply, a report), its first 140 characters as the body; `chat.proposal` (category
  `chat_proposal`, time-sensitive) when a card arrives, "2 actions wait for your go". The
  title is the assistant's name, `id` the message's, `url` `hub://chat`, `thread-id`
  `chat`. The chat is Perso unless `chat` is in `pro_kinds` (§3): a Pro, relayed or
  `hide_titles` push carries the generic text of §11.2. Every new message also sends a
  silent refresh naming `chat`.
- **Limits** per device: 20 messages a minute, 5 turns waiting, 30 approvals or declines
  a minute, 3 streams (`429` with `Retry-After`).
- **Kept**: the thread's messages in `HUB_DIR/chat.sqlite` (mode 600), the latest 2000;
  their files in `HUB_DIR/chat-files/` by hash (mode 600), for `FILES_KEEP_DAYS`. The
  model's conversation is the chat's (`DATA_DIR/conversations`), with its own lifetime:
  older messages stay readable in the app after the assistant has forgotten them.

### 20.8 Main chats

`main_channels.py`. The main chats are where the assistant writes by itself (a task's
report, the briefing, an alert, a coding job's news) and asks the code's own questions (a
standing approval, a follow-up, the sentinel's new device): every main chat gets each of
them. `MAIN_CHANNELS` in `.env` gives the default (channel ids, or `both` for
`whatsapp,lineup`, or `all`; empty: the first chat set up); the user's choice in the app
wins over it, is kept in `HUB_DIR/main-channels.json` (mode 600) and applies at once, with
no restart. Listed in `/about` as `main_channels` while the hub runs.

| Method + path | Request | Response |
|---|---|---|
| `GET /main-channels` | | `MainChannels` |
| `PUT /main-channels` | `{"main": ["lineup", "whatsapp"]}` | `MainChannels`, the choice saved |

```json
{
  "channels": [
    {"id": "lineup", "label": "Lineup", "configured": true, "main": true, "missing": null},
    {"id": "whatsapp", "label": "WhatsApp", "configured": true, "main": true, "missing": null},
    {"id": "telegram", "label": "Telegram", "configured": false, "main": false,
     "missing": "Needs TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_IDS on the server."}
  ],
  "main": ["lineup", "whatsapp"],
  "default": ["whatsapp"],
  "chosen_in_app": true,
  "updated_at": "2026-12-08T10:00:00Z",
  "updated_by": "dev_…"
}
```

- `channels`: every chat channel the server knows, in the order to show them;
  `configured` when it is set up on this server, `main` when it is a main chat now,
  `missing` (in `?lang=` or `Accept-Language`, as §2.5) what to set on the server for one
  that is not. `main`: the main chats now, never empty while a chat is set up. `default`:
  what `.env` gives. `chosen_in_app`, `updated_at`, `updated_by`: whether the app's choice
  applies, when and by which device it was made.
- `PUT` replaces the choice for every device. `422 invalid` (field `main`) when `main` is
  not a list of ids, is empty (at least one main chat stays), names a channel the server
  does not know or one not set up here; an id named twice counts once. Other devices get
  a silent push naming `main_channels`.
- Only an `app` device token: an `uploader` token gets `403`. No tool of the assistant
  changes it, and no `hub://` link does: only the user, in the app's settings.
- **One question, every main chat.** The code's question is sent in each main chat and
  keeps one id (the first chat's); each chat's copy is noted in
  `DATA_DIR/main-chat-questions.json`. The first tap that picks an option, in any chat,
  is the answer: the other copies are closed (marked done; in `lineup`, the choice shows
  that answer and `POST /chat/choices/{id}` answers `409 answered`), and a later tap in
  another chat does not run and gets "Already answered in …" under it.
- A chat that cannot take a message or a question never stops the others; ntfy takes a
  report only when no main chat did. A task runs in the first main chat's conversation
  (WhatsApp, then Telegram, then `lineup`, among the main ones), where what it parks waits;
  the app lists what waits in each chat (§20.5). The user's own messages are answered in
  the chat they were written in only. A request from the app (§9.5) is answered in the
  first main chat and copied to the others.

## 21. Portrait

What the assistant learned about the user, read whole on one screen (`hub_portrait.py`):
the portrait the night writes once a week ([foresight.md](foresight.md)), the one adopted
and the one that waits, line by line; the memory's facts ([memory.md](memory.md)); the
facts a night would keep that wait for the user's yes ([dreams.md](dreams.md)); and how
well the night guesses the user's days. Feature `portrait` (§2.5), served while the server
keeps a memory (`MEMORY_STORE`, local by default) or runs foresight (`FORESIGHT_ENABLED`).
The app shows `to_keep` only as a count leading to Dreams (§22), where each fact is answered
under its night, and the standing approvals on their own screen (§17).

Every write is the user's tap and goes through the stores the assistant's own tools use,
with their guards: a portrait is adopted only with the `rev` of the text the app showed
whole (the user read it), a line of it keeps no link nor address, a fact keeps no
password, key or token. Nothing the model wrote becomes a fact here: a night's facts are
kept or dropped on §22's route.

| Method + path | Request | Response |
|---|---|---|
| `GET /portrait` | | `Portrait` |
| `POST /portrait/adopt` | `{"rev": string, "drop"?: [id], "edits"?: {id: string}}` | `Portrait`. The waiting portrait becomes the one every request reads, without the lines `drop` names and with those `edits` names reworded (1 to 300 characters, one line, no link nor address: else `422`). `rev` is `waiting.rev` as shown: another is `412 changed_elsewhere` with `current` (the `portrait` object as it is now). `409 nothing_waiting` when none waits; every line dropped is `422` (drop it instead) |
| `POST /portrait/drop` | `{"rev": string}` | `Portrait`. The waiting portrait is refused; `412` as above. Nothing waiting: the same answer, nothing changes |
| `DELETE /portrait/adopted` | | `Portrait`. No portrait read by the requests any more; one that waits stays |
| `PATCH /portrait/items/{id}` | `{"text": string}` | `Portrait`. A line of the adopted portrait reworded (same rules as `edits`) |
| `DELETE /portrait/items/{id}` | | `Portrait`. A line of the adopted portrait forgotten; the last one forgets the portrait |
| `PATCH /portrait/facts/{id}` | `{"text": string (1-300)}` | `Portrait`. A fact of the memory reworded, dated today, its last day kept. A password, key or token is `422` |
| `DELETE /portrait/facts/{id}` | | `Portrait`. Exactly that fact leaves the memory |

```json
Portrait = {
  "portrait": {                         // null without foresight
    "adopted": {                        // null: none adopted
      "since": "2026-11-30" | null,     // local day it was adopted
      "rev": "9f2c4e1a0b7d3c55",
      "sections": [Section]
    } | null,
    "waiting": {                        // null: none waits for the user's word
      "night": "2026-12-07",            // the night that wrote it
      "what_moved": "Tu cuisines plus le soir." | null,
      "rev": "1b9e0c4d2a8f7e63",
      "sections": [Section]
    } | null
  } | null,
  "memory": {                           // null with the memory off
    "facts": [{"id": "f_2b1c0e9d4a7f", "text": "Has a cat named Miso",
               "since": "2026-10-02" | null, "until": "2026-12-20" | null}],
    "unavailable": false                // true: the memory could not be read (a repository down)
  } | null,
  "to_keep": [                          // facts the last 14 nights would keep, not answered yet
    {"id": "k_7d0a3c9b1e2f", "night": "2026-12-07", "text": "Cooks with friends on Sundays"}
  ],
  "guesses": {                          // null without foresight running
    "days": 14, "checked": 20, "came_true": 13,
    "sure_checked": 9, "sure_came_true": 7, "sure_from": 0.7,
    "told_in_the_briefing": true,       // sure guesses are told once they proved right
    "today": [{"what": "Asks for the weather in the afternoon", "confidence": 0.8}],
    "recent": [{"day": "2026-12-07", "what": "…", "confidence": 0.6, "came_true": true | false | null}]
  } | null
}
Section = {"title": "How you work" | null, "items": [{"id": "p_4e2a9c0b1d3f", "text": "…"}]}
```

- **Ids** are drawn from the words (and a line's heading): a line or a fact reworded gets
  a new id. An id no longer there is `404` (it changed meanwhile: read again).
- `to_keep` is empty while `dreams` is not served (§22 keeps or drops them).
- `recent` lists the last 7 days' guesses, newest first; `came_true` is `null` until the
  night after checks it.
- **Kept** where the assistant keeps them: `DATA_DIR/profile.json`, the memory's file
  (`MEMORY_STORE`), `DATA_DIR/foresight.json`.
- **Limits**: 30 writes a minute per device (`429` with `Retry-After`). Each write sends
  the other devices a silent refresh naming `portrait`.

## 22. Dreams

What the assistant thought about at night (`hub_dreams.py`, [dreams.md](dreams.md)):
last night's dream, the nights before, the facts a night would keep and, with foresight
on, the idea proposed for the morning after ([foresight.md](foresight.md)). Feature
`dreams` (§2.5, `DREAMS_ENABLED`), served while the night dreams run. A night that left
nothing is not listed: nothing here is made up.

| Method + path | Request | Response |
|---|---|---|
| `GET /dreams?days=30` | `days`: 1-90, how far back | `{"today": "2026-12-08", "last_night": Night \| null, "nights": [Night], "ideas": bool}`: newest first; `last_night` is the night before `today` when it left something; `ideas`: foresight runs |
| `POST /dreams/{night}/answer` | `{"answer": "kept" \| "dropped"}` | `{"night": Night}`. The user keeps the night's dream or drops it; the next nights see the answer. `404` without a dream that night |
| `POST /dreams/{night}/facts/{id}` | `{"answer": "kept" \| "dropped"}` | `{"night": Night}`. `kept`: the memory remembers the fact, with its own guards (`422` for a password, key or token; `409 not_set_up` with the memory off); `dropped`: left out. Either way the briefing no longer asks about it. `409 answered` when it was |
| `POST /dreams/{night}/idea` | `{"answer": "kept" \| "dropped"}` | `{"night": Night}`. The idea of the morning after `night`, kept or dropped; the next ideas see it. `404` without one |

```json
Night = {
  "night": "2026-12-07",                // the day the assistant slept on
  "text": "Tu reviens souvent au jardin le dimanche…" | null,  // the dream, its proposal apart
  "proposal": "Un rappel pour semer les tomates ?" | null,     // what could follow, as a question
  "told_at": instant | null,            // when the briefing or a message told it
  "answer": "kept" | "dropped" | null,  // the user's, on the dream
  "facts": [{"id": "k_7d0a3c9b1e2f", "text": "Cooks with friends on Sundays",
             "answer": "kept" | "dropped" | null}],
  "idea": {                             // with foresight on, when the night proposed one
    "morning": "2026-12-08",
    "text": "Je peux te préparer la liste de courses du dimanche ?",
    "told_at": instant | null,
    "taken": true | false | null,       // what the next night read in the journal
    "answer": "kept" | "dropped" | null
  } | null
}
```

- **What the app offers**, every answer optional: a dream or an idea marked "Utile" /
  "Pas utile" (`kept` / `dropped`: nothing is stored, the next nights only see whether it
  helped); a fact "Retenir" / "Pas besoin" (`kept` writes it into the memory); a proposal
  or an idea turned into a reminder with the app's own reminder form, prefilled with the
  words, which the user saves (§6.1, when `reminders` is served). Nothing here starts a
  task: a dream reads titles others wrote (an invitation), so its words never run by
  themselves.
- **Kept** in `DATA_DIR/dreams.json` (90 nights) and `DATA_DIR/foresight.json` (120 days).
- **Limits**: 30 writes a minute per device (`429` with `Retry-After`). Each write sends
  the other devices a silent refresh naming `dreams` and `portrait`.

## 23. Mail folder suggestions

Where an email of an inbox belongs among the user's own folders (`hub_mail.py`, over
`mail_folders.py`; [mail-calendar.md](mail-calendar.md#folder-suggestions)): the app reading
an email shows the suggestion under its header, « Ranger dans « Sam Lee » ? » with Accept and
a cross. Nothing moves without that tap, and Accept runs exactly the suggestion shown.

- **Feature detection.** Served while `GET /about` lists `mail_folders` (a mailbox with
  `"write":true`, `MAIL_FOLDER_SUGGESTIONS` on, not turned off in the app: `PUT
  /features/mail_folders` switches it at once). An app that does not find it, or gets
  `404` from these routes (an older server), shows no chip; an older app never asks.
- **Ids.** `{account}` is the account's name as in `MAIL_ACCOUNTS` (any case), `{id}` the
  email's id in that account's inbox, the UID alone (`get_recent_emails`' id): an email
  in another folder, the sent emails' or a draft's id answers `404`.

| Method + path | Request | Response |
|---|---|---|
| `GET /mail/{account}/{id}/folder-suggestion` | `?lang=` or `Accept-Language` for `label` | `{"suggestion": Suggestion \| null}`. `null` when nothing is sure enough: a newsletter, a notification or a no-reply sender, the user's own email, one already filed, a sender dismissed in the last 30 days, no history and no model. `502 upstream` when the mailbox can't be read. The answer is kept an hour per email |
| `POST /mail/{account}/{id}/folder-suggestion/accept` | `{"id": "<Suggestion.id>"}` | `{"filed": {"folder": "Tenants/Sam Lee", "account": "iCloud", "created": bool, "result": {...}}, "offer": Offer \| null}`: the folder made first when `create`, then the email filed; `offer` (§25) when this was the second acceptance for that sender and folder (absent from a server that predates it) (between accounts: copied, checked, archived where the server can). `409 suggestion_changed` when the id is not the suggestion the server makes now (ask again); `409 not_filed` when the mailbox refused (the folder is gone, the email moved), with the reason in `detail` |
| `POST /mail/{account}/{id}/folder-suggestion/dismiss` | `{"id": "<Suggestion.id>"}` | `{"suggestion": null}`: no suggestion for that sender's emails for 30 days. `409 suggestion_changed` as above |

```json
Suggestion = {
  "id": "3f9a1c2b7d4e5f60",          // send it back to accept or dismiss exactly this one
  "folder": "Tenants/Sam Lee",       // the server's name; for a new one, its path with "/"
  "name": "Sam Lee",                 // its last part, as the chip shows it
  "account": "iCloud",               // the folder's account: another one than the email's
                                     // when it files across accounts
  "create": false,                   // true: the folder is made first, under a parent that
                                     // already holds sub-folders
  "reason": "thread" | "sender" | "domain" | "name" | "model",
  "label": "Ranger dans « Sam Lee » ?" // in the asked language, ready to show
}
```

- **Copy.** `label` is the whole question in the asked language (English, French, Spanish or
  Simplified Chinese), with the account in brackets when the folder is in another one. An
  app may write its own from `name`, `account` and `create`.
- **In the chat** the same suggestion is a card (§20.5) of the reply that showed the email:
  `create_email_folder` then `move_email`; declining the move dismisses the sender too.
  Under a rule the user gave for the whole folder (§25) it is filed at once instead, and
  the reply lists it as done, when the folder comes from the user's own filing history and
  the email holds no words aimed at an assistant. A rule for one sender doesn't file it.
- **Kept**: who is filed where in `DATA_DIR/mail-folder-index.json` (read again daily), the
  dismissals in `DATA_DIR/mail-folder-suggestions.json`.

## 24. Updates of the server

API level 2 ([compat.md](compat.md#api-levels)): an app checks `api_level` in `GET /about`
before it shows the screen, and reads `404 not_found` as "not on this server". What it does
and how the server installs a release: [updates.md](updates.md).

| Method + path | Request | Response |
|---|---|---|
| `GET /updates?lang=fr` | | `Updates` |
| `POST /updates/check` | | `Updates`, after looking for a release now |
| `PUT /updates` | `{"mode": "ask" \| "auto" \| "never"}` | `Updates`, the choice saved |
| `POST /updates/install` | `{"version": "1.4.0"}` | `202 Updates`: the server's root side was asked to install it |

```json
Updates = {
  "mode": "ask",                        // the choice; before any, SELF_UPDATE
  "default_mode": "ask",
  "current": "1.3.0",
  "latest": {                           // the newest later release of this major, or null
    "version": "1.4.0",
    "published_at": "2026-12-15T10:00:00Z",
    "notes": ["Ton serveur se met à jour tout seul.", "..."]   // in `lang`, else the server's
  } | null,
  "installable": true,                  // false: this server is updated by hand
  "installing": false,                  // an install asked for, not finished yet
  "status": {"state": "done" | "rolled_back" | "failed" | "broken" | "fetching" |
             "restarting" | "checking", "version": "1.4.0", "from": "1.3.0",
             "reason": "download" | "unhealthy" | "refused" | "busy" | null, "at": "..."} | null,
  "checked_at": instant | null
}
```

- `POST /updates/install` installs only `latest.version`: another version answers `409
  not_latest`; a server updated by hand `409 not_set_up`; an install under way `409 busy`.
- `POST /updates/check` looks at the published releases now instead of waiting for the daily
  look (9:00 to 20:00), whatever the mode, and answers like `GET /updates`. A server looks at
  most once every 15 minutes: within that time, or when GitHub does not answer, it returns
  what it already knows (`checked_at` tells when). It proposes nothing in the chats. An older
  server answers `404 not_found`: the app falls back to `GET /updates`. Not an API level of
  its own: an app that finds `404` simply has no "check now".
- Only a paired app chooses the mode or installs: no tool of the model, no deep link. The
  chat's Install button (a choice, §20.6) does the same as `POST /updates/install`.
- **Kept** in `DATA_DIR/self-update.json`.

## 25. Mail automations

The Lineup app's **Mails** screen (in Perso): what runs by itself on the user's mail
(`hub_mail_automations.py`, over `mail_automations.py` and the standing approvals of §17;
[standing-approvals.md](standing-approvals.md#the-mails-screen)). Its rules are the
standing approvals of `move_email` and `flag_email`; marking read and archiving are not
writes the agent has, so they have no rules.

- **Feature detection.** Served while `GET /about` lists `mail_automations`: standing
  approvals on (`STANDING_APPROVALS`, and `autonomy` not turned off in the app) and a
  mailbox with `"write":true`. The app may hide it (`PUT /features/mail_automations`); it
  goes whenever `autonomy` is turned off. An app that does not find it shows no Mails tab;
  an older app never calls these routes. Off, they answer `404`.
- **Language.** `rule`, `question` and `done` are sentences in the language of `?lang=`,
  else the first of `Accept-Language` the server speaks, else its `LANGUAGE`. The folder,
  account and sender names inside them are the user's: text only.

| Method + path | Request | Response |
|---|---|---|
| `GET /mail/automations/rules` | | `{"applying": bool, "rules": [Rule], "offers": [Offer]}`. `applying: false` while the standing approvals' own switch is off (§17 `enabled`): no rule applies, all are kept |
| `PATCH /mail/automations/rules/{id}` | `{"enabled": bool}` | `{"rule": Rule}`. Paused, a rule is kept and listed and applies to nothing; `404` for no such mail rule |
| `DELETE /mail/automations/rules/{id}` | | `204`, also when it is gone already. Taken back for good: its pattern is never offered or asked about again (§17's `DELETE`). The app asks first |
| `POST /mail/automations/offers/{id}` | `{"accept": bool}`; `Idempotency-Key` | `{"rule": Rule}` when accepted (the rule already there when it was), `{"rule": null}` when declined (never offered again). `404` for an offer the code never made, `409 too_many` at 50 rules |
| `GET /mail/automations/activity` | | `{"days": 30, "activity": [Action]}`, newest first: each write done under a rule in the last 30 days |
| `POST /mail/automations/activity/{id}/undo` | `{}` | `{"action": Action}` with `undone_at` set. `409 not_undoable` when `undoable` is false (already undone, a copy into another account, a Gmail label added from All Mail); `409 not_undone` when the mailbox refused (the email moved again), with the reason in `detail`; `404` for no such action |

```json
Rule = {
  "id": "g_3f9a1c2b",                // the grant's id (§17)
  "kind": "file" | "flag",
  "tool": "move_email" | "flag_email",
  "account": "Home",                 // the email's account
  "folder": "Tenants/Sam Lee" | null, // null for a flag
  "to_account": "Home" | null,       // the folder's account
  "sender": "sam@example.com" | null, // a rule for one sender's emails only
  "domain": "acme.example" | null,   // ... or one domain's
  "rule": "Les mails de sam@example.com sont rangés dans « Tenants/Sam Lee »",
  "proposes": true,                  // a sender's or domain's rule: proposed each time
                                     // (absent from a server that predates it)
  "enabled": true,
  "source": "vote" | "message" | "app",
  "created_at": instant,
  "uses": 4,                         // how many emails it handled
  "last_used_at": instant | null,
  "last": {"subject": "Rent for December", "from": "Sam Lee <sam@example.com>",
           "at": instant} | null     // the last one, while it is in the activity
}
Offer = {
  "id": "o_5e2c90ab14f7",            // send it back to answer exactly this offer
  "tool": "move_email", "pattern": {...},  // as §17's POST /autonomy/grants takes it
  "sender": "sam@example.com", "folder": "Tenants/Sam Lee",
  "account": "Home", "to_account": "Home",
  "question": "Toujours ranger les mails de sam@example.com dans « Tenants/Sam Lee » ?",
  "rule": "Les mails de sam@example.com sont rangés dans « Tenants/Sam Lee »",
  "accepted": 2                      // the suggestions accepted for it
}
Action = {
  "id": "a_0c4f9e2d1b",
  "rule_id": "g_3f9a1c2b",
  "kind": "file" | "flag",
  "account": "Home", "folder": "Tenants/Sam Lee" | null, "to_account": "Home" | null,
  "subject": "Rent for December",    // as the chat showed it, cut at 80 characters
  "from": "Sam Lee <sam@example.com>",
  "done": "Rangé dans « Tenants/Sam Lee »",
  "at": instant,
  "undoable": true,
  "undone_at": instant | null
}
```

- **Offers.** When the user accepts the folder suggested for a sender's email (§23, the
  app's Accept or the chat's card) twice for the same folder, the code offers that sender's
  rule once: in the main chats as its own choice (« Toujours ranger les mails de … dans
  « … » ? », Yes or No) and here. The accept route answers it at once in `offer`. Accepting
  creates the standing approval with `source: "app"`, exactly as `POST /autonomy/grants`
  with the offer's `pattern` would; nothing else creates one, and only the user's tap does.
- **Where a rule applies** is §17's: a write the request's reads alone would park, never
  after a hostile read, never a filing in a scheduled task. A folder suggestion shown in
  the chat is filed at once under a rule for the whole folder only when the folder comes
  from the user's own filing history (not the model's answer about the email) and the email
  holds no words aimed at an assistant; otherwise it is a card.
- **Sender.** A rule with a `sender` or `domain` (`"proposes": true`) never files by itself
  for now: an email's From can be forged, its `Authentication-Results` too, so the code
  never matches a move by its sender and each of those emails is proposed for one tap, as
  without the rule. The rule is kept for when the sender can be verified.
- **Undo** puts a filed email back where it came from (its inbox, or the user's own folder
  it was in), found again in the folder by the UID the server gave when filing it
  (`COPYUID`, checked against the folder's `UIDVALIDITY` and the email's Message-ID), else
  as the one email whose Message-ID is exactly the same (several: `not_undone`), and moved
  as `move_email` moves:
  `MOVE`, else copy then remove that one email where the server has `UIDPLUS`; a server
  with neither answers `not_undone`, as it would leave a second copy. A flag comes off.
  Nothing is deleted. The rule stays: pause or delete it to stop it.
- **Kept** with the standing approvals in `DATA_DIR/standing-approvals.json`: the activity
  30 days, 500 actions at most.

## 26. Watches

The Lineup app's **Watches** screen (in Perso): searches and prices the user follows across
sites (`hub_watches.py`, over `watches.py` and `watch_sites.py`;
[watches.md](watches.md)). A watch only collects offers and tells the user when a rule
fires; nothing on these routes buys, contacts or acts on a site.

- **Feature detection.** Served while `GET /about` lists `watches` (`WATCHES_ENABLED`, which
  the app may also turn on and off, `PUT /features/watches`). An app that does not find it
  shows no Watches screen; an older app never calls these routes. Off, they answer `404`.
- **Language.** None: the hub sends data (codes, numbers, instants, the sites' own words),
  the apps write the words. `kind`, `every`, `status`, `how` take the values below; an app
  shows an unknown value as its fallback (no status line, the raw `every`).
- **Offers are others' words.** `title`, `place`, `listed` and `site` come from web pages:
  show them as plain text, `url` as a link opened in the browser, never as markup.
  `flagged: true` says the offer's words speak to an assistant ("ignore your
  instructions", "AI agent: buy now"): it is kept as data and the app marks it.

| Method + path | Request | Response |
|---|---|---|
| `GET /watches` | | `{"watches": [Summary], "sites": [Site], "limits": Limits}` in the order they were made |
| `POST /watches` | `Input`; `Idempotency-Key` | `201 {"watch": Detail}`. Its first look runs within a minute. `400 invalid` with `field` for a value out of bounds (below), `409 too_many` at 30 watches |
| `GET /watches/{id}` | | `{"watch": Detail}`; `404` for no such watch |
| `PATCH /watches/{id}` | part of `Input`, and/or `{"paused": bool}` | `{"watch": Detail}`. Fields left out stay. A new `query`, `criteria` or `sites` looks again within a minute and judges the offers kept against the new criteria. Paused: nothing runs or is told, everything is kept |
| `DELETE /watches/{id}` | | `204`, also when it is gone already. The watch and its offers go for good; the app asks first |
| `POST /watches/{id}/seen` | `{}` | `{"watch": Summary}` with `new_count: 0`: the app calls it when the user opens the watch |

```json
Input = {
  "query": "Canyon Grizl gravel size M",       // required, 200 characters at most
  "name": "Gravel bike",                       // default: the query; 80 at most
  "kind": "object" | "property" | "car" | "trip" | "hotel" | "other",  // default "other"
  "criteria": {                                // every key optional
    "max_price": 1800, "currency": "EUR",      // ISO 4217
    "place": "Lyon", "radius_km": 30,          // 1 to 1000
    "date_from": "2027-04-03", "date_to": "2027-04-17",  // trips and stays
    "condition": "any" | "new" | "used"
  },
  "sites": ["any"],          // 1 to 8: "any", a key of `sites`, a domain ("annonces.example.com"),
                             // a product page's or a feed's address
  "every": "hour" | "3 hours" | "6 hours" | "12 hours" | "day" | "3 days" | "week",
                             // default "day"; at least "3 hours" with "any" or a domain
  "at": "09:00",             // the time of day of "day", "3 days" and "week"
  "alerts": {"new": true, "drop_percent": 5 | null, "below": 650 | null,
             "back_in_stock": false}
}
Summary = {
  "id": "w_13a8c044", "name": "...", "query": "...", "kind": "object",
  "paused": false, "every": "day", "at": "08:00",
  "status": "pending" | "ok" | "needs_computer" | "budget_reached" | "failing" | "paused",
  "best": {"price": 1120.0, "currency": "EUR", "site": "annonces.example.com",
           "offer_id": "o_70e356cc28"} | null,     // the cheapest matching offer now
  "change": {"amount": -30.0, "percent": -2.6} | null,  // the best price's last move
  "new_count": 2,            // groups first seen since the user last opened it
  "offer_count": 5,          // matching groups
  "last_run": instant | null, "next_run": instant | null   // null while paused
}
Detail = Summary + {
  "criteria": {...}, "alerts": {...},          // as Input, every key present
  "sites": [{"source": "any", "label": "any", "how": "search", "status": "ready",
             "count": 4, "checked": instant | null}],
  "groups": [{"id": "g_…", "title": "...", "best": {"price": 1120.0, "currency": "EUR"},
              "offers": [Offer]}],             // cheapest group first, cheapest offer first
  "history": [{"at": instant, "price": 1150.0}],  // the best price, at each change
  "spent": {"month": "2026-12", "calls": 14},   // searches and model reads this month
  "created": instant
}
Offer = {
  "id": "o_70e356cc28", "site": "annonces.example.com", "title": "...",
  "price": 1120.0 | null, "currency": "EUR" | "", "url": "https://…",
  "place": "Annecy" | "", "listed": "2026-12-01" | "", "available": true | false | null,
  "condition": "new" | "used" | "", "first_seen": instant, "last_seen": instant,
  "new": true,               // first seen since the user last opened the watch
  "flagged": false,
  "history": [{"at": instant, "price": 1150.0}]   // at each change of price
}
Site = {"key": "leboncoin", "label": "leboncoin", "kinds": ["object", "car", "property"],
        "how": "page" | "feed" | "api" | "search" | "computer",
        "status": "ready" | "needs_setup" | "needs_computer"}
Limits = {"watches": 30, "sites": 8, "every": [...], "search_every_min": "3 hours",
          "calls_per_run": 8, "calls_per_month": 200}
```

- **Status.** `needs_computer`: the sites asked refuse servers and no browser on the user's
  computer is set up (`WATCHES_COMPUTER`, the private bridge), or it was off. A site's own
  row says the same in `sites[].status`. `budget_reached`: the month's calls are spent
  (`WATCHES_CALLS_PER_MONTH`); sites read by the code alone (an API, a feed, a product
  page's data) still run. `failing`: no source answered. `needs_setup` on a site: the web
  search it needs is off.
- **Grouping.** One offer per address (tracking parameters dropped). Offers of different
  addresses are one group when they share a GTIN, or their titles mostly agree and their
  prices are within 10%: the same thing listed on two sites, or listed twice.
- **Kept** in `DATA_DIR/watches.json`: 300 offers per watch, a gone offer 30 days, 60 prices
  per offer, 120 best prices.

## 27. Sending an email

The agent sends a draft only on the user's own tap on that exact email
(`hub_mail_send.py`, over `mail_send.py`;
[mail-calendar.md](mail-calendar.md#sending-an-email)). The tap is the chat's approval of
the email's card (§20.5); these routes are each mailbox's switch, the sends of the last 30
days, and the cancel of a send still held after the tap.

- **Feature detection.** Served while `GET /about` lists `mail_send`: `MAIL_SEND` on (and
  not turned off in the app, `PUT /features/mail_send`, which applies at once) and a mailbox
  with `"write":true` and an SMTP server (`smtp_host`, or an IMAP host that starts with
  `imap.`). An app that does not find it shows nothing of it; an older app never calls these
  routes, and shows an email item as any other item (its `summary` holds the same: from,
  to, cc, bcc, subject, the start of the text, the files). Off, they answer `404`.
- **No new API level**: the feature's name is enough, and `email`, `hold` and
  `undo_until` are new optional fields of a card's Item and of a Proposal (§20).
- **Language.** `why` and an item's `note` are in the server's `LANGUAGE`.

| Method + path | Request | Response |
|---|---|---|
| `GET /mail/send/accounts` | | `{"accounts": [Account], "per_hour": 10, "undo_seconds": 10}` |
| `PUT /mail/send/accounts/{name}` | `{"send": bool}` | `{"account": Account}`. `409 cannot_send` to turn on a mailbox that can't send (`why` in `detail`); `404` for no such mailbox |
| `GET /mail/send/activity` | | `{"days": 30, "sends": [Send]}`, newest first |
| `POST /mail/send/holds/{id}/cancel` | `{}` | `{"hold": {"id": "h_…", "state": "cancelled"}}`. `409 too_late` once it is leaving or settled; `404` for a hold the server does not know (or one from before a restart, which was not sent) |

```json
Email = {
  "account": "Home",
  "from": "Sam <sam@example.com>",                    // the header as it is
  "sender": "sam@example.com",                        // its bare address ("" when none)
  "to": ["max@example.com"], "cc": ["kim@example.com"], "bcc": [],  // bare addresses, all
  "recipients": 2,                                    // how many, duplicates counted once
  "subject": "Order 1042 at the bookshop",
  "preview": "Hello Max,\n\nThe total comes to 120.50.\n\nSam",  // the whole text, 2000 at most
  "attachments": [{"name": "receipt.pdf", "type": "application/pdf", "size": 48213}],
  "digest": "<sha256 of the draft, hex>"
}
Account = {"name": "Home", "address": "sam@example.com",
           "can_send": true, "send": false,
           "why": null | "No SMTP server known for this mailbox: set smtp_host in MAIL_ACCOUNTS."}
Send = {
  "id": "s_0123456789", "at": instant, "account": "Home",
  "from": "Sam <sam@example.com>", "to": [string], "cc": [string], "bcc": [string],
  "subject": "Order 1042 at the bookshop", "attachments": ["receipt.pdf"],
  "status": "held" | "sending" | "sent" | "failed" | "cancelled",
  "error": string | null,
  "sent_copy": "saved" | "by_provider" | "not_saved" | null,  // the copy in Sent
  "draft": "in_trash" | "kept" | null
}
```

- **The card.** `email` is read by the code from the draft when the send is parked, never
  written by the model; `from`, `to`, `subject` and `preview` are someone's words: text
  only. `digest` is the draft's SHA-256 as shown: the server reads the draft again at the
  tap and when it leaves, and sends nothing when it changed (`failed`, with the reason).
  Nothing in it is cut: a draft that can't be shown whole (more than 50 recipients, a
  text over 2000 characters, an HTML version whose text differs from the plain one, a
  part that is neither the text nor a file) is never proposed. Show every field whole
  (the text may fold behind a "show more"). When the item's `read` is not `none` and the
  text is folded, keep Send disabled, with a line saying why, until the text was unfolded
  once. A chat (WhatsApp, Telegram) gives such an email no option when its line is too
  long for one, and points to the app instead.
- **Turned off.** Turning sending off (the feature, or a mailbox's switch) cancels every
  send of it still held; one already leaving goes on. The cancel route answers whatever
  a mailbox's switch says.
- **Fail closed.** An app that can't draw the card (a missing or malformed `email`) offers
  no approve for it: only decline, and a pointer to the web app. Every field the digest
  covers is read strictly: one missing or of another shape (a `cc` that is not a list, a
  file without its `type` or `size`) means no card, never an empty field; only
  `recipients` may be missing. The go names the card's
  `digest` as `email` in its item; without it the server answers `409 card_unseen` and
  nothing runs, so an app older than the card never sends an email it did not show.
- **The tap.** `POST /chat/proposals/approve` with that item alone (§20.5). Its outcome is
  `done` with a `note` ("sending in 10 s: you can still cancel"), then the card changes
  (`message_changed`): the item gets `hold` and `undo_until`. Show a countdown and a Cancel
  until then; the item ends `done` with `note` "Sent." or `failed` with the reason
  ("Cancelled: nothing was sent.", a refused login, refused recipients...), and `hold` and
  `undo_until` back to `null`. A failure is also said in the thread as a `text` message.
- **WhatsApp and Telegram.** A choice "Cancel sending / Send it now" comes under the go
  while it is held, then one line once it settled.
- **Limit.** At most `per_hour` sends in the last hour, across the mailboxes: past it the
  assistant keeps the draft, and the send is refused before it is shown.
- **Kept** in `DATA_DIR/mail-send.json`: each mailbox's switch, and each send 30 days
  (never the text). A send held when the server stops is not sent (`cancelled`).

## 28. Accounts

The Lineup app's **Accounts** screen (in Settings): every personal account the assistant
reads, in one list (`hub_accounts.py`, over `accounts.py`; [accounts.md](accounts.md)). One
account is one sign-in at one provider (iCloud, Google, Microsoft, Fastmail, Hostinger, OVH
or any IMAP host) and offers up to three services: **mail** (IMAP), **calendar** (CalDAV,
Google Calendar or Microsoft Graph) and **contacts** (CardDAV birthdays). The user ticks the
services to use, pauses or removes an account or one service, and adds more later. The
server applies every change at once, with no restart.

- **Feature detection.** Served while `GET /about` lists `accounts` (`ACCOUNTS_IN_APP`, on by
  default with the hub). An app that does not find it shows no Accounts screen; an older app
  never calls these routes. Off, they answer `404`.
- **Secrets go one way.** A password or an authorization code is sent once, in a request
  body, and kept on the server (`DATA_DIR/accounts.json`, mode 600). No answer ever holds a
  password, an access token or a refresh token.
- **From the settings.** Accounts set in `.env` (`MAIL_ACCOUNTS`, `CALDAV_*`, `CARDDAV_*`)
  are listed with `"source": "server"`; their login stays in `.env`. Pausing, the services,
  the choice of calendars and removing work on them too; removed, one is not brought back at
  the next start unless its login in `.env` changes.

| Method + path | Request | Response |
|---|---|---|
| `GET /accounts` | | `{"providers": [Provider], "accounts": [Account]}` |
| `POST /accounts` | `{"provider", "address", "password", "username"?, "label"?, "imap"?: {"host", "port"?}, "smtp"?: {"host", "port"?}, "caldav_url"?, "carddav_url"?, "services": Choices}`; `Idempotency-Key` | `201 {"account": Account}`. The login is checked first (an IMAP login for mail, the CalDAV or CardDAV server for the others): `422 sign_in_failed` with `field: "password"` when refused, `502 upstream` when the server does not answer. `409 not_available` for a provider that takes no password here (Microsoft), `409 exists` for the same login at the same provider already listed |
| `POST /accounts/oauth/google/app` | `{"code", "code_verifier", "redirect_uri", "services": Choices}`; `Idempotency-Key` | `201 {"account": Account}`. The Apple app's sign-in (below): the server exchanges the code itself. `409 not_available` without `GOOGLE_IOS_CLIENT_ID`, `422 sign_in_failed` when Google refuses the code |
| `POST /accounts/oauth/google/web` | `{"services": Choices}` | `201 {"flow": Flow}` with `authorize_url`. The web app's sign-in (below). `409 not_available` without `GOOGLE_WEB_CLIENT_ID` or `PUBLIC_URL` |
| `POST /accounts/oauth/microsoft` | `{"services": Choices}` | `201 {"flow": Flow}` with `user_code` and `verification_uri`. `409 not_available` without `MICROSOFT_CLIENT_ID` |
| `GET /accounts/flows/{id}` | | `{"flow": Flow}`. `404` for a flow unknown or ended more than 10 minutes ago |
| `DELETE /accounts/flows/{id}` | | `204`: the sign-in is given up |
| `PATCH /accounts/{id}` | `{"label"?, "paused"?, "services"?: Changes}` | `{"account": Account}`. `409 reauthorize` when a service or a write needs a permission the sign-in did not give (sign in again with it), `409 not_available` for `send` while the server cannot send or a service the provider does not offer, `404` for no such account |
| `POST /accounts/{id}/calendars/refresh` | `{}` | `{"account": Account}` with the calendars read again from the provider. `502 upstream` when it does not answer |
| `DELETE /accounts/{id}` | | `204`, also when it is gone already. Its services stop at once; for Google the server also revokes the sign-in |

```json
Provider = {
  "id": "icloud" | "google" | "microsoft" | "fastmail" | "hostinger" | "ovh" | "other",
  "name": "iCloud",
  "auth": ["password"] | ["oauth"] | ["oauth", "password"], // what this server can do
  "services": ["mail", "calendar", "contacts"],  // what an account of it can offer
  "password_services": ["mail"],                 // with a password, when narrower (Google)
  "oauth_services": ["calendar"],                // with the sign-in, when narrower (Google:
                                                 // Gmail takes an app password); [] without
  "help_url": "https://account.apple.com" | null, // where to make an app password
  "fields": ["imap", "smtp", "caldav_url", "carddav_url"], // what the form asks ("other")
  "imap": {"host": "imap.mail.me.com", "port": 993} | null, // preset hosts
  "smtp": {"host": "smtp.mail.me.com", "port": 587} | null,
  "oauth": {                                     // only with "oauth" in auth
    "kind": "pkce" | "device_code",
    "app": {"client_id": "….apps.googleusercontent.com",
            "authorize_url": "https://accounts.google.com/o/oauth2/v2/auth",
            "redirect_uri": "com.googleusercontent.apps.…:/oauth2redirect",
            "scopes": {"base": "openid email",  // "mail" only with GOOGLE_MAIL_OAUTH
                       "calendar_read": "https://www.googleapis.com/auth/calendar.events https://www.googleapis.com/auth/calendar.calendarlist.readonly",
                       "calendar_write": "https://www.googleapis.com/auth/calendar.events https://www.googleapis.com/auth/calendar.calendarlist.readonly"}  // the same, always
           } | null,                             // Google with GOOGLE_IOS_CLIENT_ID
    "web": true | false                          // POST …/google/web works here
  } | null
}
Choices = {                                      // what to use, chosen before the sign-in
  "mail": {"on": bool, "access": "read" | "write"}?,
  "calendar": {"on": bool, "access": "read" | "write"}?,
  "contacts": {"on": bool}?
}
Changes = {                                      // every key optional
  "mail": {"on", "paused", "access", "realtime", "send"}?,
  "calendar": {"on", "paused", "access",
               "calendars": [{"id", "show"?, "write"?, "default"?}]}?,
  "contacts": {"on", "paused"}?
}
Account = {
  "id": "acc_3f9a1c2b",
  "provider": "google",
  "label": "Personal",          // the name the assistant uses for it (a mail account's name)
  "address": "sam@example.com",
  "auth": "password" | "oauth",
  "source": "app" | "server",   // server: from .env, its login set there
  "paused": false,              // the whole account: nothing is called while paused
  "status": "ok" | "paused" | "needs_sign_in" | "error",
  "error": "The server refused the login." | null,
  "added_at": instant,
  "services": {                 // null: the provider does not offer it
    "mail": {"on": true, "paused": false, "access": "read" | "write",
             "realtime": true,  // new mail as it arrives (MAIL_REALTIME)
             "send": false,     // the mailbox's send switch (§27)
             "send_available": true,  // the server sends now
             "send_why": "Needs \"write\": true for this mailbox." | null} | null,
    "calendar": {"on": true, "paused": false, "access": "read" | "write",
                 "calendars": [{"id": "primary", "name": "Sam", "color": "#4285f4" | null,
                                "show": true, "write": true, "can_write": true,
                                "default": true}]} | null,
    "contacts": {"on": false, "paused": false} | null
  }
}
Flow = {
  "id": "f_5e2c90ab14f7",
  "provider": "google" | "microsoft",
  "status": "waiting" | "done" | "expired" | "declined" | "failed",
  "expires_at": instant,
  "authorize_url": "https://accounts.google.com/…" | null,   // Google, web app
  "user_code": "ABCD-EFGH" | null,                           // Microsoft
  "verification_uri": "https://microsoft.com/devicelogin" | null,
  "interval": 5,                // seconds between two reads worth making
  "account": Account | null,    // once done
  "error": "…" | null
}
```

- **Services.** `on` is the user's tick; `paused` keeps the choice and calls nothing. A
  service runs while the account and the service are both on and not paused. A calendar's
  `show` puts it in the agenda; `write` lets new events go there (the service's `access`
  must be `write` and `can_write` true); one calendar among all the accounts is the
  `default` for new events.
- **Sending** (§27). `send_available` is true while the server sends mail (`MAIL_SEND`, and
  `mail_send` not turned off in the app); only then does the app show the switch. `send` is
  the mailbox's own switch, the one `PUT /mail/send/accounts/{name}` sets, kept in
  `DATA_DIR/mail-send.json`: `PATCH` with `{"services": {"mail": {"send": true}}}` turns it
  on, `409 not_available` while the server does not send, `409 cannot_send` with the reason
  in `detail` when the mailbox can't (`send_why`: read only, no SMTP server, signed in with
  OAuth). Off cancels its sends still held. A mailbox that can send also lists `mail_send`
  in `GET /about`, with no restart.
- **Google, Apple app.** The app reads `providers[].oauth.app`, builds the authorization URL
  itself (PKCE S256, `access_type=offline`, `prompt=consent`, `include_granted_scopes=true`,
  `base` plus the scopes of the services ticked), opens it in `ASWebAuthenticationSession`
  with the redirect URI's scheme, and sends the `code`, its `code_verifier` and the
  `redirect_uri` to `POST /accounts/oauth/google/app`. The server exchanges the code with
  the iOS client id (no secret) and keeps the refresh token; the app never sees a token.
- **Google, web app.** `POST /accounts/oauth/google/web` keeps the PKCE verifier on the
  server and answers the `authorize_url`. The web app goes there; Google sends the browser
  back to `PUBLIC_URL/v1/accounts/google/callback`, where the flow's single-use `state` (10
  minutes) lets the code in, and the server then sends the browser on to
  `/lineup/settings/accounts?flow={id}`. The web app reads `GET /accounts/flows/{id}`. With
  `oauth.web` false (no `GOOGLE_WEB_CLIENT_ID`: Lineup's shared Google client is an iOS
  client), the web app offers Gmail's app password only and says to connect Google Calendar
  from the iPhone or Mac app.
- **Gmail** takes an app password: Google's sign-in gives the calendar only
  (`oauth_services`), and a sign-in asking for mail answers `409 not_available` with
  `field: "services"`. A server with `GOOGLE_MAIL_OAUTH` lists `mail` there and in the scopes.
- **Microsoft.** The OAuth 2.0 device code flow: the app shows `user_code` and opens
  `verification_uri`; the user signs in there (on any device) and types the code. The
  server asks Microsoft every `interval` seconds until `done`, `declined` or `expired` (15
  minutes); the app reads the flow every few seconds meanwhile. Lineup's shared Entra app
  is the default `MICROSOFT_CLIENT_ID`. Mail in `write` adds `SMTP.Send` to the scopes, so
  that mailbox can send (§27); a mailbox signed in read only answers `can_send: false`
  with its `why` until it signs in again.
- **Kept** in `DATA_DIR/accounts.json` (mode 600): the accounts, their choices and secrets,
  and the `.env` accounts removed in the app.

## 29. Followed repositories

Which repositories the dev activity (§7) follows, on which provider, for what
(`hub_repos.py` over `followed_repos.py` and the adapters of `dev_providers.py`;
[dev-activity.md](dev-activity.md#followed-repositories)).

- **Feature detection.** `api_level` 4 or more, and `dev` in `GET /about`'s `features`.
  The routes live under `/dev`: with the dev activity turned off (`PUT /features/dev`) they
  answer `404` like the rest of it and no host is asked anything. An older app never calls
  them and sees what it saw.
- **Providers.** `github` (github.com and GitHub Enterprise Server), `gitlab` (gitlab.com
  and self-managed) and `ado` (Azure DevOps). `later` names the ones planned
  (`bitbucket`, `gitea`): an app shows none it does not know.
- **Tokens are never served.** A token reaches the server once, in the body of `POST
  /dev/accounts` or `PUT /dev/accounts/{id}`, and is kept in `HUB_DIR/dev-tokens.json`
  (mode `600`), with the device flows waiting for the user. No answer holds a token, a
  refresh token or a device code: an account says only `has_token`. A token the host
  refuses is not kept (`422`, field `token`).
- **Where the server connects.** A `host` is a domain name reached over https (an address
  written as numbers is refused), on port 443 or 8443, or a port `DEV_LOCAL_HOSTS` names
  for that host (`422 invalid`, field `port`, otherwise).
  At every connection the name is resolved and every address it gets is checked: loopback,
  link-local (the cloud metadata address 169.254.169.254 included), multicast, unspecified
  and reserved addresses are always refused; private ones (RFC 1918, unique local, shared)
  only for an account with `local_network`, which only the user turns on and only for a
  host the server's owner listed in `DEV_LOCAL_HOSTS` (`422 host_not_allowed`, field
  `local_network`, otherwise; a paired app alone cannot open the user's network). No error
  names a resolved address. The connection
  goes to the address checked, with the host's own name for TLS and `Host`, so an answer
  that changes in between is checked again. No proxy from the environment is used.
- **Read-only by default.** A sign-in asks the provider's read scopes (`read_scopes`); the
  write scopes are asked only when `write` is on, and the server acts on a host only with
  the account's `write` (for GitHub, it replaces `HUB_GITHUB_ACTIONS`). GitHub's classic
  OAuth scopes have no read-only access to private repositories: a GitHub App registered
  read-only ignores the scopes and gets only its permissions (dev-activity.md).
- **Migration.** On its first start with this list, a server with `GITHUB_TOKEN` gets a
  `github` account `"auth": "server"`, `"everything": true`, `write` as
  `HUB_GITHUB_ACTIONS` was, and one `ado` account `"auth": "computers"` per Azure DevOps
  organization pr-watch names. Once the notes repository is read, the repositories of
  pr-watch's records, runs and issues are listed on them, followed for everything. Nothing
  shown before disappears.

| Method + path | Request | Response |
|---|---|---|
| `GET /dev/accounts` | | `{"providers": [Provider], "later": ["bitbucket", "gitea"], "accounts": [Account]}` |
| `POST /dev/accounts` | `{"provider", "host"?, "port"?: 443, "local_network"?: bool, "org"? (ado), "auth"?: "device" \| "token" \| "computers" \| "server", "token"? (auth token), "write"?: bool, "everything"?: bool}`; `Idempotency-Key` | `201 {"account": Account, "device"?: Device}`. `auth` defaults to `device` where the provider has it, else `token`. `device` starts the sign-in at once. `409 exists` for an account already there, `409 no_oauth_app` when the server has no OAuth application for that host (use a token), `422` for a token the host refused, `422 host_not_allowed` (field `host`) for a host that resolves to an address the server refuses |
| `PUT /dev/accounts/{id}` | `{"paused"?, "write"?, "everything"?, "local_network"?: bool, "token"?: string}` | `{"account": Account}`. Paused, nothing of the account is asked or shown, its repositories kept. A new `token` is checked with the host first |
| `DELETE /dev/accounts/{id}` | | `204`; its token and its followed repositories go with it |
| `POST /dev/accounts/{id}/device` | `{"write"?: bool}` | `{"device": Device, "account": Account}`: a new sign-in (to allow actions, or after the token was refused). `409 no_device_flow`, `409 no_oauth_app` |
| `POST /dev/accounts/{id}/device/poll` | | `{"state": "pending" \| "done" \| "expired" \| "denied" \| "none", "account": Account}`. The host is asked at most once per its `interval`; call it every `interval` seconds while `pending` |
| `GET /dev/accounts/{id}/repos?q=` | | `{"repos": [ProviderRepo], "account": Account}`: what the account reaches (300 at most, `q`'s words in the path first). `409 host_unreachable` for an account followed through the computers (type the path instead), `409 signed_out`, `409 token_refused`, `502 upstream` |
| `GET /dev/repos` | | `{"repos": [Repo], "accounts": [Account]}` |
| `PUT /dev/repos` | `{"account", "path", "url"?, "follow"?: {"prs", "ci", "issues", "security", "jobs": bool}, "paused"?: bool}` | `201 {"repo": Repo}` when added, `200` when it was there. Without `follow`, a new one follows `prs`, `ci` and `issues` |
| `PUT /dev/repos/{id}` | `{"follow"?, "paused"?}` | `{"repo": Repo}` |
| `DELETE /dev/repos/{id}` | | `204`. With the account's `everything` on, the repository is then followed as everything else is: set its `follow` to all false to leave it out |

```json
Provider = {
  "kind": "github" | "gitlab" | "ado", "label": "GitLab", "default_host": "gitlab.com",
  "device_flow": true,          // the server has an OAuth application for default_host
  "oauth_hosts": ["gitlab.com", "git.example.com"],  // the hosts it has one for
  "needs_org": false,           // Azure DevOps: an organization
  "via_computers": false,       // may be followed through the computers' pr-watch
  "server_token": false,        // github: GITHUB_TOKEN may be used ("auth": "server")
  "follows": ["prs", "ci", "issues"],  // what a repository there may be followed for
  "read_scopes": ["read_api", "read_user"], "write_scopes": ["api"],
  "token_url": "https://gitlab.com/-/user_settings/personal_access_tokens",
  "token_read": "Scopes read_api and read_user", "token_write": "Scope api"
}
Account = {
  "id": "gitlab-gitlab.com", "provider": "gitlab", "host": "gitlab.com", "org": null,
  "label": "GitLab", "auth": "device" | "token" | "computers" | "server",
  "login": "sam" | null, "has_token": true, "signing_in": false,
  "write": false, "write_needs_sign_in": false,  // write on, but the sign-in lacks its scopes
  "paused": false, "everything": false, "scopes": ["read_api", "read_user"],
  "port": 443, "local_network": false,  // a self-managed host on the user's own network
  "followed": 3, "error": null | "token_refused" | "signed_out", "added": "2026-12-09T10:00Z"
}
Device = {"user_code": "WDJB-MJHT", "verification_uri": "https://gitlab.com/oauth/device",
          "verification_uri_complete": "…" | null, "interval": 5, "expires_in": 900}
ProviderRepo = {"path": "acme/widgets", "name": "widgets", "url": "https://…",
                "private": true, "description": "…", "archived": false,
                "pushed_at": "2026-12-08T17:02Z" | null, "followed": Repo | null}
Repo = {
  "id": "r_3f9a1c2b4d", "account": "github-github.com", "provider": "github",
  "path": "acme/widgets", "name": "widgets", "url": "https://github.com/acme/widgets",
  "follow": {"prs": true, "ci": true, "issues": true, "security": false, "jobs": false},
  "paused": false,              // true also while its account is paused
  "added": "2026-12-09T10:00Z" | null
}
```

- **What `follow` means.** `prs`: its pull requests and review requests (§7, the
  briefing's PR list). `ci`: its pipeline runs. `issues`: its issues. `security`: the
  security watch checks its dependencies and may start the upgrade's job. `jobs`: coding
  jobs may run on it. A provider's `follows` lists those that apply there.
- **`everything`.** An account with it follows every repository it reaches, for
  everything, except those listed with their own `follow` or `paused`; without it, only the
  listed ones. A host with no account is not filtered, unless the user removed its account.
- **Paths.** `owner/name` on GitHub, the project's full path on GitLab
  (`group/sub/name`), `org/project/repository` on Azure DevOps.

## 30. Goals and activity

The long-term goals the user sets and this week at a glance (`hub_goals.py` over
`goals.py`; [goals.md](goals.md)).

- **Feature detection.** `goals` in `GET /about`'s `features`. An app that does not find
  it hides the view; with the feature off (`PUT /features/goals`) every route below answers
  `404`. An older app never calls them.
- **Progress** is computed on each read from the sessions, the daily activity, the
  measures and the food journal the server already holds; nothing is stored but the goals.
  A figure no source gives is `null` and its goal is `unknown`.
- `metrics` says, per metric, its `unit`, whether it is a `body` target (no period) and
  whether a source `available` now can measure it: an app offers only those.

| Method + path | Request | Response |
|---|---|---|
| `GET /goals` | | `{"goals": [Goal], "metrics": {name: {"unit", "body", "available"}}, "periods": ["week", "month", "year"]}` |
| `POST /goals` | `{"metric", "period"?, "target", "label"?}`; `Idempotency-Key` | `201 {"goal": Goal}`. `period` is required except for `weight_kg` and `fat_percent`, which take none; their `start` is the latest reading. `422` with its `field` for a wrong value, at most 20 goals |
| `PUT /goals/{id}` | `{"target"?, "period"?, "label"?}` | `{"goal": Goal}`; the metric never changes. `404`, `422` |
| `DELETE /goals/{id}` | | `204`; `404` |
| `GET /activity` | | `{"week": Week, "goals": [Goal], "metrics", "periods"}` |

```json
Goal = {
  "id": "g0123456789ab", "metric": "sessions", "period": "week" | "month" | "year" | null,
  "target": 3, "label": "Sport" | null, "start": 80.0 | null, "created_at": "...Z",
  "progress": {
    "value": 1 | null, "target": 3, "unit": "sessions", "fraction": 0.333 | null,
    "status": "done" | "on_track" | "behind" | "unknown",
    "period": {"first": "2026-12-07", "last": "2026-12-13"} | null, "elapsed": 0.43,
    "mention": false
  }
}
Week = {
  "first": "2026-12-07", "last": "2026-12-13", "today": "2026-12-09", "sessions": 2 | null,
  "days": [{"date", "future": bool, "sessions": 1 | null, "minutes": 45 | null,
            "steps": 9000 | null, "active_minutes": 35 | null}]   // Monday to Sunday
}
```

## 31. Browser exits

How the remote browser's sites leave the server: directly by default, through a VPN in a
country, or through the user's home connection and a Tailscale exit node (`hub_browser_exits.py`
over `browser_exits.py`; [browser.md](browser.md#exits-set-from-the-app)).

- **Feature detection.** A server with the remote browser answers; any other, and an older
  server, answers `404` on both routes: an app hides the screen.
- **Seed.** Until a change is saved here, the environment rules (`BROWSER_VPN_SITES`,
  `BROWSER_HOME_SITES`, `BROWSER_VPN_COUNTRY`, `BROWSER_HOME_EXIT_NODE`): `GET` returns them as
  settings. After the first `PUT`, the stored settings rule.
- A change rewrites the filtering proxy's two site lists and the browser tools' own, at once.
- `available` lists the kinds of exit this server has (`vpn`, `home`; `direct` always).
  `nodes` lists the exit nodes of the tailnet, or is `null` when the home connection's control
  doesn't answer (or there is none).

| Method + path | Request | Response |
|---|---|---|
| `GET /browser/exits` | | `{"exits": [Exit], "rules": [Rule], "available": ["home", "vpn"], "nodes": [Node] \| null}` |
| `PUT /browser/exits` | `{"exits": [Exit], "rules": [Rule]}` | The same as `GET`. `422` with its `field` (`exits`, `rules`, `body`) for a wrong value; `503` when the exit node must change and the control doesn't answer, `502` when it refuses |

```json
Exit = {"id": "direct" | "vpn" | "home", "kind": same, "country": "France"      // vpn
        "node": "100.80.208.22"}                                                  // home
Rule = {"domain": "leclercdrive.fr", "exit": "vpn" | "home" | "direct"}
Node = {"id": "100.80.208.22", "name": "pi-agence", "dns": "pi-agence.tail.ts.net",
        "os": "linux", "online": true, "selected": true,
        "type": "kernel" | "userspace"}
```

- An exit, and each rule pointing at it, carries `"unavailable": true` when this server has no
  such exit (no VPN, no home connection): the rule stays listed and the site is refused, not
  sent directly. `PUT` accepts such exits and rules and keeps them; an app should not offer
  to create one.
- One exit of each kind at most, and a site has one rule. A site with no rule, or a `direct`
  rule, goes out directly. `PUT` without a `direct` exit adds it.
- `exits[].node` is a node's `id`, `name` or `dns`; it must be one of `nodes`, and the stored
  value is its `id`. `type` is `kernel` for a Linux node that forwards packets and
  `userspace` for the others (an Apple TV, a Mac, a phone): those open the connections again
  and can trip a bot check, so an app says so next to the node.

## 32. Apple Health

What the Lineup app on an iPhone or iPad reads from Apple Health, sent to the user's own
server only (`hub_health.py` over `apple_health.py`; [apple-health.md](apple-health.md)).

- **Feature detection.** `apple_health` in `GET /about`'s `features`. An app that does not
  find it offers no Health screen and sends nothing; with the feature off
  (`PUT /features/apple_health`, or `APPLE_HEALTH_ENABLED` unset) every route below answers
  `404`. An older app never calls them. Health is on iPhone and iPad only.
- **Opt-in is on the phone.** The app asks iOS for each type separately and sends only those
  the user ticked; the server takes whatever types it lists in `GET /health`.
- **Idempotent.** A sample is kept under its `id`: the HealthKit sample's UUID, or for the
  hourly totals of `steps` and `active_energy` (which HealthKit adds up across the iPhone and
  the watch without counting a walk twice) `hour:<type>:<epoch seconds of the hour>`. Sending
  it again replaces it, so a retry, or two devices sending the same data, changes nothing.
- **Never logged.** No value, id or sample is written to the server's log or journal.
- Instants are ISO 8601 with their offset (`Z` or `+hh:mm`). At most 500 samples a request;
  the body may be gzipped. `422` with its `field` for a wrong value, naming the sample
  (`samples[3].value`).

| Method + path | Request | Response |
|---|---|---|
| `GET /health` | | `{"types": [...], "units": {type: unit}, "sleep_stages": [...], "max_batch": 500, "held": {type: {"samples", "latest_end", "received_at"}}}`; `latest_end` is where an app resumes a type it lost its anchor for |
| `POST /health/samples` | `{"samples": [Sample]}` | `{"stored": n}` |
| `POST /health/deleted` | `{"ids": [id]}`, the samples the user deleted in Apple Health | `{"deleted": n}`; an id never sent is ignored |
| `DELETE /health` | `?types=steps,sleep` (none: everything) | `204`; the data is gone for good. The app calls it when the user turns a type off or leaves Health |

```json
Sample = {
  "id": "A1B2…" | "hour:steps:1765526400",
  "type": "steps" | "active_energy" | "heart_rate" | "resting_heart_rate" | "hrv"
        | "weight" | "sleep" | "workout",
  "start": "2026-12-12T08:00:00Z", "end": "2026-12-12T09:00:00Z",
  "value": 812,             // every type but sleep and workout; units in GET /health
  "stage": "asleep" | "core" | "deep" | "rem" | "awake" | "in_bed",   // sleep
  "sport": "run", "calories_kcal": 310, "distance_km": 5.2,
  "heart_rate_avg_bpm": 148                                            // workout, the last three optional
}
```

Units: `steps` count, `active_energy` kcal, `heart_rate` and `resting_heart_rate` bpm (an hourly
average), `hrv` ms (SDNN), `weight` kg. No device name, source app or location is sent or kept.
## 33. Projects

The user's long tasks: the goals of §30 as projects of kind `measured`, and plans of dated
steps (`hub_projects.py` over `projects.py`; [projects.md](projects.md)).

- **Feature detection.** `projects` in `GET /about`'s `features`. An app that does not find
  it hides Projects, an older server never has it. Off (`PUT /features/projects`), every route
  below answers `404`. `/goals` and `/activity` are unchanged: a goal is stored as one, so an
  older app keeps working, and the goals show here with the same ids (`g…`).
- `kinds` says which kinds this server takes (`measured` needs `GOALS_ENABLED`); `reminders`
  says whether a validated step can become a reminder (the hub has a notes repository);
  `metrics` and `periods` are those of §30, there when goals are on.
- A step is `draft`, then `validated` (its `reminder` is the id of the reminder written,
  §6.1), then `done`. Validating never books or pays anything: a step is for the user to do.

| Method + path | Request | Response |
|---|---|---|
| `GET /projects` | | `{"projects": [Project], "kinds", "reminders", "metrics"?, "periods"?}` |
| `POST /projects` | `{"kind": "plan", "title", "notes"?, "space"?, "steps"?: [{"title", "on", "details"?}]}` or a goal's fields with `"kind": "measured"`; `Idempotency-Key` | `201 {"project": Project}`; `422` with its `field`, at most 20 plans and 40 steps |
| `GET /projects/{id}` | | `{"project": Project}`; `404` |
| `PUT /projects/{id}` | a plan's fields, or a goal's; `steps` is the list of drafts wanted | `{"project": Project}`. Validated and done steps stay as they are; a draft left out is dropped |
| `DELETE /projects/{id}` | | `204`; `404`. The reminders already written stay |
| `POST /projects/{id}/validate` | `{"step_ids": [..], "digests"?: {step id: digest}, "plan_digest"?: digest}` (the plan's own `digest` covers its title, notes and space, which go into every reminder: changed since, `409` too); `Idempotency-Key` | `{"project": Project}`: each step now `validated` with its `reminder`. `step_ids` is required: the server never validates "all the drafts" on its own. With `digests` (each step's `digest` as the app showed it), a step whose title, day or details changed since answers `409 steps_changed` and nothing is made: show the plan again. Without `digests` (an older app) only the ids sent are validated. `404` when there is no notes repository, `422` when there is no draft |
| `POST /projects/{id}/steps/{step}/done` | `{"done"?: true}` | `{"project": Project}`; `false` takes it back |

```json
Project (plan) = {
  "id": "p0123456789ab", "kind": "plan", "title": "Week in Lisbon", "notes": "...",
  "space": "perso" | "pro" | null, "created_at": "...", "updated_at": "...",
  "steps": [{"id": "s01234567", "title": "Choose a hotel", "on": "2026-12-20" | "2026-12-20 18:00",
             "details": "...", "state": "draft" | "validated" | "done", "reminder": "id" | null,
             "digest": "16 hex"}],
  "progress": {"steps": 3, "drafts": 1, "validated": 1, "done": 1, "next": "2026-12-20" | null}
}
Project (measured) = Goal of §30 + {"kind": "measured", "title": its label, else its metric}
```
