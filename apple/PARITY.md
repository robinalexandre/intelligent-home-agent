# Parity with an earlier private build

Lineup started as a private app, built for one person against their own hub, before this
repository made it generic. That build is retired only once this app does everything it did,
and installing this app over it keeps every piece of its data. This file is the checklist:
every target, screen, setting, system surface and local store of the earlier build, with its
state here.

| State | Meaning |
|---|---|
| **same** | Here, and behaving the same (names made generic where the earlier build had personal ones) |
| **ported** | Brought over by the pull request named |
| **hub-driven** | Here, but what is personal (the assistant's name, a feature that only one hub has) comes from the hub: `GET /about` (`assistant_name`, `features`), `GET /features`, the spaces |
| **gap** | Not here yet, with the plan |

Last compared: 2026-12-07, file by file, after renaming the earlier build's personal names
(the assistant's name became "the assistant", the employer's Azure DevOps organisation "work").

## 1. Targets

| Target | State |
|---|---|
| `Lineup-iOS` (iPhone, iPhone Duo folded and unfolded) | same |
| `Lineup-macOS` (split view, menu bar extra, commands, palette) | same |
| `HubWidgets-iOS`, `HubWidgets-macOS` (widgets, controls, Live Activities) | same |
| `HubNotificationService` (rewrites work pushes, picks a reminder's buttons, relayed pushes) | same |
| `MacSnapshots`, `WidgetSnapshots-iOS/-macOS`, `Lineup-macOS-Snapshots` (test targets) | same |
| `HubShare-iOS`, `HubShare-macOS` (Lineup in the share sheet: pictures, files, links and text sent to the chat with a word) | here only (ARCHITECTURE §12) |
| Notification content extension, Watch app | none in either build |
| App Store kit (`apple/AppStore/`: store texts, review notes, privacy answers and pages, screenshots, release steps) | **ported** in #81, generic: "Lineup - Home Agent", English, French, Spanish and Chinese |
| TestFlight notes (`TestFlight/WhatToTest.fr-FR.txt`), Xcode Cloud `ci_post_clone.sh` | same |

## 2. Screens

| Place | State |
|---|---|
| Onboarding: welcome, pairing (code, QR, link), confirmation, permissions, first space | same; here also **the hub's address** step and the `lineup://` scheme, so any hub pairs |
| Demo mode ("Essayer la démo", banner, "Quitter la démo") | same |
| Aujourd'hui: sentence, sections, "Réorganiser les sections", Perso hero, Now bar | same; a feature off on the hub leaves it (hub-driven) |
| Pro: pull requests, reviews, pipelines, issues, "Confier à Claude" sheet, host actions | same; the Pro and Perso tabs (and Mac sidebar sections) leave when the hub serves nothing of that space, a link into it landing on Aujourd'hui (hub-driven) |
| Rappels (Pro and Perso): list, detail, form, done / snooze / stop / restore / delete | same |
| Handoffs: list, detail, edit, reply, new, launch, re-scope, send to the assistant | same; "send to the assistant" only while the hub serves `jobs` (hub-driven) |
| Tâches de l'assistant | same |
| Sessions: list, filters, search, transcript, outline, sub-agents | same; the coder's state chip **ported** in #80 |
| Sessions driven from the app: a message to a session, a new session (computer, repository, branch, mode, first message), its permission prompts, plans and questions answered on cards, the messages' states with Annuler, "Droits accordés", the badge of what waits, Réglages › Sessions › "Piloter les sessions depuis Lineup" per computer | here only, hub-driven (`sessions_remote` in `GET /about`, hub-api.md §8.4); hidden on a hub that answers `404`. The web app has the same screens |
| Sport: home, programme, exercise, history, log form, runner, Bilan | same |
| Sport › Séances prévues: the days and times the user plans their sessions (several slots, "Mardi · 14:00"), added from a sheet (day, time) and removed by a swipe, kept on the hub in the phone's zone | here only, hub-driven (`GET`/`PUT /workouts/schedule`, hub-api.md §9.1); hidden on a hub that answers `404` (an older one, or the guides off). The web app has the same section on `/sport` |
| Aujourd'hui's Perso hero offers the next session only in a planned session's window (two hours before it to the end of its day, until a session is logged for it); with no slot, never: the session starts from Sport | here only (hub-driven: `today.workout_schedule` of the overview); a hub without that field keeps the earlier behaviour, the next session always offered. The web app follows the same rule |
| Recettes and guides: lists, overview, stepper, timers, "Demander à l'assistant" | same; asking only while the hub serves `requests` (hub-driven) |
| Journal alimentaire: day, meal sheet with camera, estimates, the assistant's advice | same |
| Journal alimentaire is opt-in: while the hub has it off, the Perso hero asks for no meal and reads no journal, and Aujourd'hui has no meal row | here only (hub-driven: `meals` left out of `/about`, `today.meals` null); the web app follows the same rule |
| Savoir: map, list, note, search | same |
| Lieux (`hub://places`): position, places, tasks per place, "Mes positions" behind Face ID; on iPhone the last row of Perso, on Mac a sidebar item | same; the web app has Lieux at `/places` too, without "Mes positions", which opens in the iPhone or Mac app only (the web has no owner lock) |
| Activité (`hub://activity`): this week at a glance (sessions done, steps and active minutes per day as small bars, days to come dimmed, a figure no source gives left empty) and a progress ring per long-term goal (reached, on track, behind; no ring while unknown); goals made, changed and deleted in a small sheet offering only the metrics a source can measure, a weight or body-fat goal taking no period; one line with Sport ("Sport et activité", a row of Perso on iPhone, an item of the Perso group on Mac): Activité opens from a row at the top of Sport, and Sport from a row at the top of Activité | here only for now; hub-driven: the line is there while the hub serves `guides` or `goals` (hub-api.md §30), Activité alone when only `goals`; hidden on an older hub |
| Projets (`projects`): the plans of a space, each with its dated steps (draft, reminder set, done), a plan made in a form with its steps as drafts, the drafts validated into reminders in one tap, a validated step marked done, a draft removed or added; the goals shown as measured projects in Perso; a row of each hub on iPhone, an item of each group on Mac; the assistant never books or pays and the screen says so | same on the web (`/projects?space=`, `/project/<id>`); hub-driven: listed while the hub serves `projects` (hub-api.md §32), hidden on an older hub; a hub with no notes repository still lists and drafts plans but cannot validate |
| Veilles (`hub://watches`, `hub://watch/<id>`): each watch with its best price, its change since the last move, its new offers and what it waits for (your computer, the month's budget); a watch opened on its offers grouped across sites with each one's link, the best price's line, its sites and how each is read, its criteria and rules; made, changed, paused and deleted (after a confirmation) here; on iPhone a row of Perso above Mails, on Mac an item of the Perso group | same; hub-driven: listed while the hub serves `watches` (hub-api.md §26) |
| Mails (`hub://mails`): the offers (« Toujours » / « Non »), the rules (sentence, date made, emails handled and the last one, a switch, Supprimer after a confirmation) and 30 days of activity with « Annuler » where the hub can undo; on iPhone the last row of Perso, on Mac an item of the Perso group | here only; hub-driven: listed while the hub serves `mail_automations` (hub-api.md §25) |
| Dépôts suivis (`hub://repos`): the accounts the hub reads GitHub, GitLab and Azure DevOps with (a device sign-in with its code, a token typed once and never kept on the device, or the computers for Azure DevOps), each paused, opened to actions (off by default) or set to follow everything, then per account the repositories followed, picked from what it reaches (searchable) or typed, each with what it is followed for (pull requests, CI, issues, security watch, coding jobs, as the provider allows) and paused or removed; on iPhone the last row of Pro, on Mac the last item of the Pro group, and in Réglages › Fonctionnalités; onboarding asks "Tu codes ?" once after pairing | here only; hub-driven: listed while the hub is at API level 4 and serves `dev` (hub-api.md §26); an older hub shows nothing of it. The dev screens read a `gitlab` item and name it GitLab |
| The assistant's tab (iPhone, second of the five: Aujourd'hui, the assistant, Pro, Perso, Recherche) and sidebar item (Mac): follow-ups, sentinel, approvals | hub-driven: titled with `assistant_name` |
| Portrait (`hub://portrait`): what the assistant knows of the user today; the portrait the night proposes, adopted line by line; the adopted one, the memory's facts, the habits guessed then checked, and a row to Rêves for what the nights learned, right under the portrait to read (the standing approvals are on Autorisations); the facts and the guesses checked show their five newest, then "Tout voir" opens the whole list (searchable past 20 facts) | here only; hub-driven: listed while the hub serves `portrait` (hub-api.md §21). Not in the earlier build: there the portrait was read and adopted in the chat only |
| Rêves (`hub://dreams`): each night named in words, last night first: its dream, its proposal, what it learned about the user (Retenir or Pas besoin) and the idea of the morning; Utile or Pas utile (it only steers the next nights), or turn into a reminder; answering is optional | here only; hub-driven: listed while the hub serves `dreams` (§22). Not in the earlier build: there the dream came in the briefing only |
| Recherche and the Mac palette | same; a feature off on the hub leaves them |
| Feature off screen ("Coupée sur ton hub", "Rallumer") | here only |
| Discussion: the in-app chat (thread, proposals card, choices, voice notes, what waits in WhatsApp or Telegram); an email to send shows on the card as it will go (from, to, Cc, Bcc, subject, text, files) with its own Envoyer and Ne pas envoyer, never in a selection, then the seconds to cancel and Annuler l’envoi | here only (hub-driven: only while the hub serves `chat`; emails only from a hub with `mail_send`); on iPhone it opens the assistant's tab. The chat's title opens the assistant's card (portrait, dreams, follow-ups, sentinel, approvals, each with a live one-line summary, and Siri on Apple), with a dot when something waits; the screens stay in Réglages and, on Mac, under the assistant's sidebar item. The web app has the same card at `/assistant` (no Siri row) |

## 3. Settings (Réglages)

| Section | State |
|---|---|
| Espaces | same |
| Fonctionnalités (turn a hub feature off and on for every device; a search over names, lines and groups, accents ignored; the groups folded with their counts, the open ones kept on the device) | here only (hub-driven); the web app has the same search and folded groups |
| Configurer (a feature's settings set from the app: the sheet the hub describes, text, addresses, numbers, choices, lists and small forms, a secret shown only as "•••• enregistrée" with Remplacer and Retirer, a test of the connection, the hub's refusals under their field; the switch of a feature not set up opens it; Redémarrer when a change waits for the server's next start) | here only (hub-driven): from API level 5 (`configure` in `GET /features`, hub-api.md §2.8); an older hub shows no Configure action and the switches as before. The web app has the same sheet |
| Ajouter au serveur (a container or a part of the server's image the hub's supervisor adds for a row that needs it: a confirmation that says what it adds, about how much it downloads and that the server restarts, then the steps under the row, read every two seconds, "Le serveur redémarre…" while it does not answer, done or put back as it was with why) | here only (hub-driven): from API level 6 (`server_add` in `GET /features`, `GET`/`POST /server/bricks`, hub-api.md §2.9), on a server installed by `deploy/install.sh`; an older hub, a one-click deploy or a server installed by hand shows no button and the row's words as before. The web app has the same action |
| Navigateur à distance › Sorties du navigateur (on the remote browser's row in Fonctionnalités, one sheet for iOS and macOS: direct, a VPN with its country, the home connection through a Tailscale exit node chosen among every node of the tailnet, each with its type; the rule of each site, editable, sent with one save) | here only, hub-driven: `GET`/`PUT /browser/exits` (hub-api.md §31), hidden on `404` (an older hub, or no remote browser). The web app has the same sheet in Fonctionnalités |
| Connecteurs › Se connecter à un service (a connector with a browser login, Qonto: name, label, MCP address, scopes, client id, read only or on my yes; the row says "Connecté en tant que …" with Déconnecter, asked first) | here only (hub-driven): from API level 7 and `sign_in` on the connectors' list (hub-api.md §2.10). The server finds the login, registers itself and keeps the tokens; the app opens the page in `ASWebAuthenticationSession` (ephemeral) with the `https` callback `https://<shared link host>/h/<hub host>/connectors/callback`, checks the state and posts the code in a body. Offered only when the build's `LINEUP_LINK_HOST` is a shared host (`webcredentials` in its association); a build on its hub's own domain says to sign in from the web app or with `scripts/mcp_login.py`. The web app signs in through its own callback page |
| Fonctionnalités › Passations qui se lancent seules › Ordinateurs (each computer: never asked, waiting for approval, approved, refused, withdrawn, key changed; Demander à …, the line to run there with Copier, Retirer la demande) | here only (hub-driven): from API level 7 with signing on (`GET /handoff-trust`, hub-api.md §6.2). The app only asks; the computer approves itself with its own key. The web app has the same section |
| Navigateur à distance (on the remote browser's row in Fonctionnalités: « Ouvrir le navigateur », its page in the app through a one-time link, and « Remplir depuis mes mots de passe », a sheet with the site shown large, two AutoFill fields (`.username`, `.password`) that Apple Passwords, 1Password, Bitwarden or any AutoFill provider fill behind Face ID, and « Remplir depuis Bitwarden / 1Password » when a vault is on the server; the values go once to the hub, bound to the origin shown, and the fields are emptied at once; the in-app browser's key opens the same sheet while a login field has the focus) | here only, hub-driven: the fill while the hub serves `password_fill`, the vaults as `GET /browser/login-field` lists them, the page only where the hub has a door (`POST /browser/door`, hidden on `404`). The web app has the same door and fill sheet; iOS and macOS take no site hint at runtime, so the key above the keyboard searches the saved logins |
| Comptes (every mail, calendar and contacts account: add one at iCloud, Google, Microsoft, Fastmail, Hostinger, OVH or another IMAP host; per service on, paused, read or write; calendars shown, allowed for new events, the default; pause or remove the account) | here only, hub-driven (`accounts` in `GET /about`, hub-api.md §28). Google signs in through `ASWebAuthenticationSession` with PKCE, the code exchanged by the hub; Microsoft through its device code; a password is sent once and never kept on the device. The web app has the same screen, Google there through the hub's own redirect |
| Notifications, with "hide work titles" | same; the stored choice is read whatever the earlier build named its key (see §6) |
| Séances, Journal alimentaire, Sessions | same |
| Assistant: Relances, Sentinelle, Autorisations | hub-driven: the section takes `assistant_name` |
| Assistant: Portrait, Rêves | here only, hub-driven (`portrait`, `dreams` in `GET /about`) |
| Assistant: Envoi des mails (each mailbox's switch, off by default and greyed with the hub's reason where it cannot send; the limits, sends an hour and seconds to cancel; the sends of the last days with where their copy and draft went) | here only, hub-driven (`mail_send` in `GET /about`) |
| Assistant: Discussion principale (the main chats: where the assistant writes by itself and asks its questions, several at once, at least one) | here only, hub-driven (`main_channels` in `GET /about`, `GET/PUT /main-channels`; hidden with one chat set up). The web app has it in Réglages, above the assistant's screens |
| Sécurité (Pro lock, Face ID) | same |
| Appareils (devices, position sharing, pair another device) | same |
| Données (sources, storage, retention, outbox) | same |
| À propos (version, diagnostic, leave the demo) | same |

## 4. System surfaces

| Surface | State |
|---|---|
| Widgets: attention, reminders, meals, workout (Home and Lock Screen) | same; kinds are a build setting so placed widgets survive an install over (**ported** in #82) |
| Controls: meal photo, new reminder, resume workout, timer | same; kinds are a build setting (**ported** in #82) |
| Live Activities: workout, timers (Dynamic Island) | same (ActivityKit keys them by type, unchanged) |
| App Intents and App Shortcuts (open / complete / snooze reminders, open a PR, a session, a guide, start a workout, log a meal, start a timer, search sessions, "what's waiting") | same type names, so saved Shortcuts keep working; refused with "turned off on your hub" when the feature is off |
| Focus filter (`SpaceFocusFilter`) | same |
| Spotlight | same; the index name is a build setting (**ported** in #82) |
| Home Screen quick actions (reminder, meal photo, log, handoff) | same; types are `$(LINEUP_ID_PREFIX).compose.<entry>`, so the earlier build's `<bundle id>.compose.<entry>` come back with its prefix (**ported** in #94) |
| Notification categories and actions (`pr.attention` … `workout.step`, `lineup.done` …) | same identifiers; `chat.reply` and `chat.proposal` here only |
| App Shortcut "Demande à Lineup" / "Ask Lineup" (`AskAssistantIntent`: Siri says the reply), the control "Parler à <name>", the Siri sheet, microphone permission (voice notes) | here only; the assistant's name as a Siri synonym with `LINEUP_ASSISTANT_NAME` (§6) |
| Background refresh (`<bundle id>.refresh`) | same |
| Silent push asking for a position (`hub.locate`, or a relayed `ref` `loc_…`): one fix sent with the request's id, iPhone with "Toujours" only, a Mac or an iPad ignoring it (hub-api.md §15) | here only |
| URL schemes | `hub://` in both; `lineup://` here too |
| Universal links | the earlier build always carried `applinks:` for its hub; here a build setting, default host `lineup-agent.tech`, off unless `LINEUP_UNIVERSAL_LINKS = YES` |

## 5. Local stores

| Store | Where | State |
|---|---|---|
| Pairing (host, token, device id, relay id) | Keychain, service `LINEUP_KEYCHAIN_SERVICE`, account `pairing`, access group `$(AppIdentifierPrefix)$(LINEUP_BUNDLE_ID)` | same layout; kept on install over when the service and bundle id match |
| Snapshots, images | App Group `Cache/snapshots/<key>.json`, `Cache/images/` | same file names |
| Outbox, local state, preferences | App Group `State/outbox.json`, `State/outbox/`, `State/local.json`, `State/preferences.json` | same, except one preference key (see §6) |
| App Group defaults (feature availability, pending link, completed reminders, focus scope, demo scenario) | `UserDefaults(suiteName: LINEUP_APP_GROUP)`, keys `lineup.*` | same keys |
| App defaults (device settings, Pro lock, demo mode, recent searches, list states) | standard defaults of the bundle id: `lineup.device-settings`, `lineup.app-lock`, `lineup.demo-mode`, `search.recent.*`, `sessions.recentSearches`, `dev.prs.collapsed`, `handoffs.editor.monospaced`, `MenuBarExtraShown`, `MenuBarHotKey` | same keys |
| Mock and demo defaults | `lineup.mock`, `lineup.demo` suites | throwaway in both builds (wiped when the demo starts and ends) |
| Location outbox | `lineup.location-outbox`, `lineup.location-sent-at` | same |

## 6. Installing over the earlier build

Everything above survives when this app is built with the earlier build's identity: the
values go in the gitignored `Config/Signing.xcconfig`, never in the repository
(ARCHITECTURE §0, "Installing over an existing build").

| Identifier | Build setting | State |
|---|---|---|
| Bundle id (and `.widgets`, `.notifications`) | `LINEUP_BUNDLE_ID` | same pattern |
| App Group | `LINEUP_APP_GROUP` | build setting |
| Keychain service | `LINEUP_KEYCHAIN_SERVICE` | build setting |
| Widget kinds, control kinds, Spotlight index | `LINEUP_ID_PREFIX` | build setting (**ported** in #82); the earlier build used its bundle id as the prefix |
| Home Screen quick action types | `$(LINEUP_ID_PREFIX).compose.<entry>` (Info.plist and `ComposeMenu.Entry`) | build setting (**ported** in #94); the earlier build's were `<bundle id>.compose.<entry>` |
| Background task id | `$(LINEUP_BUNDLE_ID).refresh` | same pattern |
| Defaults suite of the App Group | `LINEUP_APP_GROUP` | build setting |
| Intent and entity ids, notification categories, Live Activity attributes | type names and fixed strings | same |
| URL scheme `hub://` | fixed | same |
| Universal links host | `LINEUP_LINK_HOST`, `LINEUP_UNIVERSAL_LINKS` | build setting |
| The assistant's name as a Siri synonym of the app's | `LINEUP_ASSISTANT_NAME` (`INAlternativeAppNames`) | build setting, here only; empty by default |
| "Hide work titles" in `State/preferences.json` | read from `hide_work_titles`, else any older `hide_<name>_titles` key | **ported** in #82 |

## 7. Words the earlier build's hub still speaks

The earlier build talked to a hub that predates the generic names. That hub now also answers
the generic ones (aliases added there, nothing removed), and this app reads what is left:

| Earlier name | Generic name | Where | State |
|---|---|---|---|
| `POST /handoffs/{id}/<assistant>` | `POST /handoffs/{id}/assistant` | send a note to a coding job | hub-driven: served by the hub |
| `/<assistant>/requests` | `/assistant/requests` | "Demander à l'assistant" | hub-driven: served by the hub |
| `<assistant>_job` on a handoff | `assistant_job` | the job a note was sent to | hub-driven: sent by the hub |
| `hide_<work>_titles` in a device's settings | `hide_work_titles` | `PATCH /devices/me`, `PUT /devices/me/push` | hub-driven: read and answered by the hub |
| no `GET /about` name, no `/features` | `assistant_name`, `features`, `GET/PUT /features` | the assistant's name, Fonctionnalités | hub-driven: served by the hub (its features not switchable from the app) |
| no settings from the app | `GET`/`PUT /features/{name}/settings`, `POST /features/{name}/test`, `POST /restart` | Configurer, Redémarrer | hub-driven: from API level 5; every request says the app's language (`Accept-Language`) so the hub's errors read in it |
| no part added from the app | `server_add` in `GET /features`, `GET`/`POST /server/bricks` | Ajouter au serveur | hub-driven: from API level 6, where the hub's supervisor runs; the request carries `confirmed: true` only after the app's confirmation |
| `scripts/mcp_login.py` on a computer | `POST /features/connectors/sign-in`, `…/complete`, `DELETE …/{name}` | Se connecter à un service, Déconnecter | hub-driven: from API level 7 |
| `handoff.sh trust` typed from the server's fingerprint | `GET /handoff-trust`, `POST /handoff-trust/requests`, `DELETE /handoff-trust/requests/{id}` | Ordinateurs: ask, read, withdraw | hub-driven: from API level 7; approving stays on the computer |
| KB root named after the assistant | `assistant` | Savoir's sources | **ported** in #83: a root equal to `/about`'s `assistant_name` (case ignored) reads as the assistant's |
| meal author, task agent, push thread id named after the assistant | | Journal alimentaire, Tâches, notifications | same: shown or grouped as they come, nothing keyed on the name |

## 8. Remaining gaps

- The work source's own label: the earlier build named the employer; here the work Git host is
  "Azure DevOps" and the work computer "l'ordinateur de travail". Plan: an optional label the
  hub serves in `/about` (`work_label`), the generic words staying the default.
- The earlier repository's CI checks that a pull request touching the app adds a TestFlight
  note (`testflight-notes`); here the notes file is kept by hand. Plan: the same job in
  `.github/workflows/apple.yml` once TestFlight builds come from this repository.
- The earlier build is French only; this one speaks French, English, Spanish and Chinese after the device's
  language (ARCHITECTURE §11), with the web app's English words (each feature's `copy.ts`)
  wherever both say the same thing. The web app follows the hub's language first
  ([lineup-web.md](../docs/lineup-web.md#language)); the native app follows the device, as
  iOS and macOS apps do. The quick reminders typed in the palette still parse French only.
