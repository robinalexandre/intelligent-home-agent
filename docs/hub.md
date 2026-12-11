# The hub: the API of the Lineup app

| | |
|---|---|
| **What it does** | Serves the Lineup app (iPhone, Mac) under `PUBLIC_URL/hub/v1`: devices paired from a link the agent sends, your Pro/Perso rule set, the reminders and handoff notes of your notes repository, push notifications. |
| **What you need** | `PUBLIC_URL` (the agent reached over HTTPS, [setup.md](setup.md#4-reaching-the-agent)); a notes repository for the notes ([tasks.md](tasks.md#the-notes-repository)); nothing more for pushes (the published app's relay by default), or your own APNs key. |
| **Settings** | `HUB_ENABLED=true`, `HUB_PUSH`, and the rest of the block: [settings.md](settings.md#the-hub-for-the-lineup-app). |
| **Check it works** | Ask the agent "send me a link to pair the Lineup app"; open it on the iPhone. `curl <PUBLIC_URL>/hub/v1/devices/me` answers `401` (on, waiting for a token) rather than `404` (off). |
| **Verified** | The test suite only, against a simulated GitHub, a simulated Apple push service and a simulated relay. Ported from a private deployment where pairing, the notes and direct pushes run daily. The relay client has not yet been run against the publisher's relay (lineup-agent.tech) from a self-hosted hub. |

The hub is a part of the agent, not another container: the same process, the same
address, under `/hub/v1`. Its contract with the app is [hub-api.md](hub-api.md). With
`HUB_ENABLED=false` (the default) every `/hub/v1` route answers `404`.

## Pairing the first device

Each device holds its own token; the server keeps only its hash. A device pairs with a
code valid 10 minutes, once:

- **From the chat.** "Send me a link to pair the Lineup app": the agent's
  `send_hub_pairing_link` mints a code, and the code (not the model) writes the
  `hub://pair` link under the reply. The model never sees the link or the code, and the
  chat hides them from what it quotes back when you reply to that message. Only your
  own message can ask for one: never a scheduled task, never a request that read
  someone else's words. It needs `PUBLIC_URL`.
- **From a computer**, with the agent's API token:

  ```bash
  curl -X POST -H "Authorization: Bearer $AGENT_API_TOKEN" -H "Content-Type: application/json" \
    -d '{"kind": "app"}' https://agent.example.com/hub/v1/pairing-codes
  ```

  The answer's `pair_url` opens the app, or the app's pairing screen takes the code.

Later devices are paired from one already paired, in the app's list of devices, which also
shows which device paired which and revokes a device (and the ones it paired) at once.

Pairing attempts are limited to 5 codes a minute per address. Behind a reverse proxy
(Caddy, Traefik, `compose/caddy.yml`...), the agent sees the proxy's address unless
uvicorn trusts it: set `FORWARDED_ALLOW_IPS` to the proxy's address in `.env` (uvicorn
reads it; the agent logs a warning when a forwarded address is ignored). Otherwise every
caller shares one budget, which slows pairing down but weakens nothing.

## Pro and Perso

The app shows two spaces. The rule set is yours: by default only the reminders of the
group `work` are Pro and everything else is Perso, until you change it in the app's
settings or ahead of time in `.env`:

- `HUB_PRO_KINDS`: kinds always Pro, for instance `handoff,session` when your coding
  notes are work;
- `HUB_PRO_GROUPS`: reminder groups that are Pro (a reminder's `group:` line), for
  instance the name of a client;
- `HUB_KB_PRO_TOPICS`, `HUB_KB_PERSO_TOPICS`: topics that place the notes of a knowledge
  base.
- `HUB_PRO_HOSTS`, `HUB_PRO_REPOS`, `HUB_PRO_MACHINES`: confidential work. A PR, a run, a
  note or a chat message that names one of these hosts (`git.example.com`, its
  subdomains too), repositories (`example-corp/billing`) or computers (`work-laptop`) is
  Pro, so its text never shows in a push: the lock screen gets the generic text.

The app edits the three lists: Settings › Spaces › Confidential work on iPhone, iPad and
Mac, Settings › Confidential work on the web (add or remove a name; the hub writes each
in the form it compares).

A note's own `space: pro` or `space: perso` line always wins. Once the app changed a list,
it is kept in `HUB_DIR/settings.json` and the setting no longer applies to it.

Two more rules live in `.env` only, both off by default:
`HUB_PRO_REMINDER_FIELDS=true` makes Pro a reminder that names the repository folder it
was written in or the computer it waits for (`where:`, `machine:`), and `HUB_KB_PRO_ROOTS`
lists knowledge base roots whose notes are all Pro, for instance
`memory-repos,memory-folders` for what your coding tool remembers of your repositories.

## The notes

With `NOTES_REPO` and `GITHUB_TOKEN`, the hub keeps a copy of the repository's reminders
and handoffs folders (and of the tasks folders of the assistants listed in
`agents.json`), refreshed every 10 minutes and at once after the agent's own writes, so
the app never waits for GitHub. The app's pull to refresh reads it again.

The app also writes them, through the same token, in the formats the notes already use
([hub-api.md](hub-api.md#6-reminders-handoffs-assistant-tasks)): it adds, edits, snoozes,
closes, restores and deletes reminders; adds, edits, answers, closes, restores and deletes
handoff notes; skips, cancels and moves the assistant's tasks between Pro and Perso. Each
write is made against the file as GitHub has it then, so a change made on a computer
meanwhile is never overwritten: the app is shown the note as it is now. The token needs
write access to the repository (`NOTES_WRITE` is about the agent's own tools, not the
app's writes).

A handoff note that runs by itself on a computer is signed by a key that computer trusts.
By default the hub holds no such key: it shows a run note, can close or delete it, and can
add an answer once its run came back (which drops the signature the answer broke, so the
run starts again only once a trusted computer signs it); it never writes a note that runs
by itself. With `HUB_SIGNING` it has its own key, and the app launches notes on your
computers: see the next section.

## Handoffs that run by themselves

| | |
|---|---|
| **What it does** | A note written in the app ("run it on the Mac now", or at a set time), or by the assistant on your own message, runs by itself on one of your computers, with no one there, and reports back under the note. A run that came back asking is answered, run again with another scope, repo or branch, or copied for another repo, from the app. |
| **What you need** | The hub with a notes repository the token may write; on each computer, the handoff runner of [claude-code-kit](https://github.com/robinalexandre/claude-code-kit) (its `handoff` skill and config sync), whose sync repository is your `NOTES_REPO`. |
| **Settings** | `HUB_SIGNING=true` ([settings.md](settings.md#the-hub-for-the-lineup-app)). |
| **Check it works** | `scripts/dc exec agent python -m lineup_agent.hub_signing` prints the key's fingerprint and the command to trust it; once a computer ran it, a note sent to that computer with "run now" shows `status: running`, then `done`. |
| **Verified** | The test suite only: the signatures are checked by `ssh-keygen -Y verify` in the tests, as the runner checks them, and the hub's routes run against a simulated GitHub. Ported from a private deployment where Lineup's notes run daily on a Mac and a PC. |

**How a computer decides.** The runner (`skills/handoff/handoff.sh` in claude-code-kit)
runs a note by itself only when it is for that computer, carries a `run`, and is signed by
a key that computer trusts: one of your computers' keys, or a signer you trusted there by
hand. A `from:` line proves nothing, since anything that can push to the repository (an
assistant reading mail or the web) can write one. With `HUB_SIGNING`, the hub signs the run
notes it writes as the signer `lineup`, with an ed25519 key it makes the first time in
`HUB_DIR/handoff-key` (mode 600, never written to the repository). Its public half is
published as `machines/lineup.pub`, next to the computers' keys (the `machines` folder
beside `HANDOFFS_PATH`), where the runner looks for it.

**Trusting the hub's key, once per computer.** The copy in the repository is only a claim:
anyone who can push there could replace it. Read the fingerprint from the server itself:

```bash
scripts/dc exec agent python -m lineup_agent.hub_signing
# Fingerprint: SHA256:…
# On each computer that runs the notes, once: bash ~/.claude/skills/handoff/handoff.sh trust lineup SHA256:…
```

(it is also in the agent's log at startup, and `GET /hub/v1/handoff-key` gives it to a
paired device). Then, on each computer that should run the notes, after a sync brought
`machines/lineup.pub`, run that `trust` command: the runner checks that the published key
has that fingerprint and pins it in `~/.claude/handoff-runs/trusted`, a file it never syncs.
`handoff.sh trust` alone lists the published keys and which ones the computer trusts. The
runner's own documentation is the skill's `SKILL.md` in claude-code-kit; this project does
not change the runner.

**Asking from the app.** Settings > Features > Handoffs that run by themselves lists your
computers (each one whose key is in `machines/`) and whether each runs what the hub signs.
The app can only ask: "Ask mac" writes a plain handoff note for that computer (never a run,
so nothing runs it), which its handoff skill lists at the next session, and the app shows
"Waiting for approval on mac". On the Mac, the note gives the one line to run there:

```bash
bash ~/.claude/skills/handoff/handoff.sh trust lineup 'SHA256:…' && bash ~/.claude/skills/handoff/handoff.sh sign '<id>' && bash ~/.claude/skills/handoff/handoff.sh done '<id>'
```

It trusts the hub's key, signs the request with the Mac's own key and closes it; the app
then shows "Approved on mac". `handoff.sh cancel '<id>'` refuses. The app offers the same
line to copy, built by the app itself from the request's id and the fingerprint once both
are checked, never a line the server sends: compare its fingerprint with the one
`python -m lineup_agent.hub_signing` prints on the server. The app reads "approved"
only from that signature, checked against the key the Mac published, over a request that
names the hub's current fingerprint, so neither a phone nor the server can make it: the
trust itself is the pin in `~/.claude/handoff-runs/trusted`, on the Mac only. The handoff
routes refuse to reply to, edit, launch or close a request (`409 trust_request`); the app
withdraws one still waiting. A new hub key makes an earlier yes `outdated`: ask again. The
computer side is the runner of claude-code-kit as it is (`trust`, `sign`, `done`, `cancel`):
there is no pane to approve in yet, only this line.

**What the hub signs, and what it never does.**

- A note written in the app with `run` (`now`, or a time to come) and the computer it is for;
  "launch" on an open plain note, or on one set for later that has not started yet.
- A reply from the app to a run it signed that came back: the note is signed again with the
  reply, and queued again when it waited for an answer or failed.
- "Run again with other settings" on a run it signed that came back asking (`needs-you`) or
  failed: another `scope`, `repo` or `branch`, with one line under the note's Replies. A
  reply alone never widens what a run may do.
- "Copy for another repo" of a run it signed: the copy runs anew on the same computer.
- It signs a note again only when its own signature still holds over the note as it is now:
  a note a computer signed, or one someone changed after the hub signed it, is never
  vouched for (`409`). It never signs a note a coding job works on.
- The scope is what the run may do there: `read` (report only, the default), `review`
  (one review posted on a pull request), `edit` (commits, no push), `push` (pushes a
  branch), `ops` (production actions the note names, with only the commands that computer
  allows in `~/.claude/handoff-runs/allowed-ops`; never in a coding job). The runner
  enforces it; the hub only writes it into what it signs.

**A finished review closes by itself.** A review the hub signed (scope `review`, or `read`
when the assistant wrote it as a review) moves to the done handoffs once its run ends
`done`: its report stays there, 60 days in the app. A run that failed or asks you something
stays open, and so does a review you restore.

**No replay.** The runner counts the lines under a note's `## Replies` as attempts and runs
each attempt once per computer, from a ledger it keeps locally. Every new signature the hub
makes on a note that ran comes with a new reply line, so a signed note pushed again, or
an old version brought back by a merge, never runs twice.

**Changing the key.** Delete `HUB_DIR/handoff-key` and restart: the hub makes a new key and
publishes it at its next signature (or at `GET /hub/v1/handoff-key`). Each computer then
trusts it again with the new fingerprint (`trust` replaces the key pinned under `lineup`);
until then the notes signed with the new key are not run, and the computer says so once.
A lost `HUB_DIR` (a new volume) makes a new key the same way. Turning `HUB_SIGNING` off
stops new signatures; to stop a computer from running what the hub already signed, remove
the `lineup` line from its `~/.claude/handoff-runs/trusted`.

**Only on the server.** Signing is turned on and off in `.env` alone. The app lists it
among the optional features (`handoff_signing`, Settings > Features) so you can see
whether it is on, but cannot switch it (`PUT /features/handoff_signing` answers `400`),
and a `features.json` that names it changes nothing: a paired phone never gets to make the
hub sign notes that run on your computers, nor a computer run them (see "Asking from the
app").

**From the chat.** With `HUB_SIGNING` and `NOTES_WRITE`, the assistant's `create_handoff`
takes `machine` and `run_now` ("run it on the Mac now"), signed with the same key as
`from: <assistant>`, and its `change_handoff_scope` does what "run again with other
settings" does, as the assistant (a repo only among your GitHub repos when
`GITHUB_REPOSITORIES` is on). `run_now` only on your own message: after it read something
written by others, or from a scheduled task, it is refused; in a reply to its own message it
waits for your yes. `change_handoff_scope` always waits for your yes and never runs from a
scheduled task ([tasks.md](tasks.md#the-notes-repository)).

## The knowledge base

With the `kb` container (`compose/kb.yml`, `KB_URL` and `KB_TOKEN`, [knowledge.md](knowledge.md))
the app shows the knowledge base as a 3D map, opens a note with its links and look-alikes,
and searches it ([hub-api.md](hub-api.md#14-knowledge-base)). The hub only relays: kb
computes the map, and the hub keeps its last copy in `HUB_DIR/kb-graph.json` so the map
still opens while kb is down. A computer that asks for one space never gets a note of the
other. The map needs the kb version `compose/kb.yml` pins; rebuild the `kb` service when
the pin moves (`scripts/dc build kb`). With `MEMORY_NOTES`, what the assistant
remembers about you shows there too, as the `assistant` folder, its facts grouped with
your notes on the same subjects ([memory-notes.md](memory-notes.md)).

When you hand an item to a coding session from the app (a reminder, a coding session, and,
where the dev activity is served, a pull request, a review request or a red pipeline run),
the hub drafts the note for you to edit: what it is about, what to do given the scope you
pick (diagnose a red CI and push the fix, review and post, report only...), and every text
someone else wrote quoted as data, never as instructions
([hub-api.md](hub-api.md#62-handoffs), "Drafts"). Nothing is written until you send it.

## Today: the overview

`GET /hub/v1/overview` gives the app's Today screen, its widgets and the menu bar in one
call ([hub-api.md](hub-api.md#5-overview)): what needs you (handoffs waiting, due
reminders and, with the dev activity on, pull requests, failed runs and review requests),
what runs, what is new, the reminders and tasks still to come today, the day's meals, the
last workout, the planned workout sessions and the latest coding sessions. The next
workout session shows on Today only around a session the user planned in Sport (from two
hours before until the end of that day, [guides.md](guides.md#planned-sessions)); with
nothing planned it is started from Sport. It is built from what this hub serves: a
feature that is off leaves its part empty, the rest renders. A feature added later brings
its own items by adding a function to `app.state.hub_overview_extras`
(`hub_overview.OverviewExtra`).

## Coding sessions

With `HUB_SESSIONS=true` the app lists, reads and searches the Claude Code sessions each
computer's uploader sends, and marks the open ones ([sessions.md](sessions.md)). An
uploader is a device of kind `uploader`, paired like the app with `{"kind": "uploader"}`.

## Dev activity

With `HUB_DEV=true` the app shows your pull requests, review requests, pipeline runs and
followed issues from the `pr-watch/` folder the pr-watch skill syncs to the notes
repository ([dev-activity.md](dev-activity.md)). The server polls GitHub itself (and
listens to its webhooks with `HUB_WEBHOOK_SECRET`); approving, merging and re-running on
GitHub need `HUB_GITHUB_ACTIONS=true`. Azure DevOps is shown from what the computers that
reach it wrote, never called.

## Handing things to the assistant

- **A request typed in the app** ("Ask the assistant") is answered in your chat, as if you
  had typed it there, under a copy of it ("📱 From Lineup"). It needs a chat channel
  ([chat.md](chat.md)); only text goes through, at most 3 requests a minute per device.
- **A handoff note sent to a coding job** starts a job on the note's repository, as
  `start_job` does in the chat ([jobs.md](jobs.md)); the note's `scope` is a constraint
  of the job (read, review, edit, push). What the job says comes back under the note, and
  your answer in the app goes to the job. It needs coding jobs on and a note that names
  an `owner/name` repo; a note with scope `ops` runs on a computer only.

## The agent's own switches

The app also shows and changes what the agent already runs, each only when it is on:
the standing approvals (`STANDING_APPROVALS`), the follow-ups (`FOLLOW_UPS`) and the home
sentinel (`SENTINEL`). Their switches set from the app (turned off, a threshold, the days
waited by default) are kept with each one's own file in `DATA_DIR` and win over the
settings. `GET /hub/v1/about` lists which of them this server serves, so the app shows
only those screens.

## Turning features off and on from the app

Settings > Features in the app lists every optional feature, and everything else the setup
offers (Telegram, the drives, the connectors, Home Assistant...), in the setup's ten groups,
each with a line on what it does and one state: on, off, to connect (with what is missing and
its guide) or, for notifications, set on each device. The groups start folded, each with how
many it holds and how many are on; the device remembers which you opened. A search at the
top finds a feature by its name, its line or its group, accents or not, and opens the groups
it is in. What you chose at setup and have not
connected yet comes first ("3 things to connect"). Turning one off hides it everywhere in the
app (screens, cards, widgets, shortcuts) and on every device; its data stays, so turning
it on again brings it all back. A feature that is a plain on/off in `.env`
(`MEALS_ENABLED`, `GUIDES_ENABLED`, `STANDING_APPROVALS`, `FOLLOW_UPS`, `SENTINEL`) can
also be turned on from the app when nothing else is missing.

The **Food journal** is opt-in: off unless the setup chose it or you turn it on here. While
it is off, Perso and Aujourd'hui show no meal card, no day's advice is pushed, and the
assistant has no meal tools (from its next start). A server that ran the journal before it
was opt-in keeps it on when a meal was noted in the last 30 days, in the app or told to the
assistant; otherwise the first start of this version turns it off once, as a switch made
here would, and turning it on again brings every meal back.

### Setting a feature up from the app

Everything the setup offers is set up from the same screen, no wizard and no `.env`
needed: each feature that takes settings has a **Configure** action, and turning on one that
is not set up yet opens it. The sheet asks what that feature needs, with a short line on
what that is: a bot token and your chat ID for Telegram, an address and a token for Home
Assistant, an API key for the pictures or ElevenLabs, a repository and a token for the
reminders and handoffs, the connectors' addresses and tokens, the drives, your outdoor
activities... A mail feature points to the Accounts screen, where mailboxes are added. A
**Test the connection** button checks a key before you save it.

- **Secrets** (keys, tokens, passwords) go to the server once and stay there: the app only
  shows "•••• set", with Replace and Remove. A secret is tied to its address: change Home
  Assistant's address, a connector's or ntfy's, and the server asks for the key again before
  it sends it anywhere.
- **Addresses** are checked by the server: what it calls on the internet must be public
  (`https`), what lives on your home network (Home Assistant, a Hue bridge, the router) may
  be private; the server's own address and the cloud's metadata address never are. The
  check runs again at each connection, not only when you save.
- **Where they are kept**: `HUB_DIR/server-settings.json` and `HUB_DIR/server-secrets.json`
  (readable by the agent's user only; the secrets file is left out of the backup). They win
  over `.env`, which stays the default: a Docker install, whose `.env` is its environment,
  or one whose `.env` comes from a secret manager, keeps working the same. Delete the two
  files to go back to `.env` alone.
- **When it applies**: the pictures and your servers apply at once, so do the switches of
  the web pages and the investigations; the rest at the server's next start. The screen then
  says that changes wait for a restart and, on a Docker install, offers a **Restart** button
  (Docker starts the agent again within seconds). Elsewhere, restart it yourself.
- **What stays on the server**: what only the server may decide (the handoffs that run by
  themselves: a lost phone must never turn them on) and what is a container next to the
  agent (the knowledge base, coding jobs, the remote browser and WhatsApp outside the
  one-click install). Their row says why; the setup wizard still sets them up.

### Adding a part to the server from the app

On a server installed by `deploy/install.sh`, a row that needs a container next to the agent
(the knowledge base, WhatsApp's gateway) or a part of the agent's image (speech recognition
for voice messages, the cameras' video, iCloud, Trade Republic) has **Add to the server**.
The app first says what it adds, about how much it downloads, and that the server restarts;
nothing happens before you confirm. Then the row shows each step (downloading, starting,
checking it answers) until the server answers again, a minute or a few. If it does not
answer, everything is put back as it was, and the row says why, in your language.

The agent itself installs nothing: root's supervisor on the server does, from a short list
in the code, six times a day at most, never during an update, and only when a paired Lineup
app asked and you confirmed; the assistant's tools can never ask it
([install.md](install.md#adding-a-part-from-the-app),
[hub-api.md §2.9](hub-api.md#29-adding-a-part-to-the-server)). Elsewhere the row keeps
saying what to do on the server: an install by hand, the one-click Hostinger deploy (where
WhatsApp and the remote browser have their switch already), or a server that does not run in
Docker, which the row says is done by hand.

The app's switches are kept in `HUB_DIR/features.json` and win over `.env`, which stays the
default; delete the file to go back to `.env`. The same screen also switches what the
assistant does with no screen of its own (the night dreams, the car, the cameras, spoken
replies, the remote browser...): those changes apply at the server's next start. Some
changes finish at the server's next start (the assistant's own tools for the meals or the
guides): the app says so ([hub-api.md](hub-api.md#25-optional-features),
[§2.8](hub-api.md#28-a-features-settings)).

On the remote browser's row, **Fill from my passwords** types a login into the page you see
there: tap the site's login field in the browser first, then let your phone's AutoFill fill
the sheet, which names the site. The server types it only if the page is still on that site,
never into a frame, and keeps nothing; a Bitwarden or 1Password vault turned on in the same
screen adds a **Fill from** button that sends no password through the phone
([browser.md](browser.md#logins-from-your-phones-passwords),
[hub-api.md §2.11](hub-api.md#211-logins-filled-in-the-remote-browser)).

## Push notifications

`HUB_PUSH` picks how pushes leave. Unset (the default), the hub uses your own APNs key
when `HUB_APNS_KEY` is set, and otherwise the published app's relay:

- **`relay`**, for the published Lineup app. Its APNs key belongs to its publisher, so
  pushes go through the publisher's relay, free for now, at `HUB_PUSH_RELAY_URL`
  (default `https://lineup-agent.tech/relay/v1`). The hub registers when the first phone
  asks it for pushes, never before (`Hub push relay: registered as h_…` in the log), and
  keeps the relay's secret in `HUB_DIR/push-relay.json`. The relay only ever gets a device token, a generic text
  ("Something new for you"), the kind of event (`reminder.due`, `pr.attention`…), a
  badge count and an opaque reference; the app fetches the real text from your hub
  (`GET /hub/v1/notifications/{n}`), so the relay never sees a title, a body or an item.
  It keeps no push: only your hub's id, a hash of its secret, the day of its last push,
  and a hash of each device token your hub registered. Your
  server's address reaches it, never your phone's: the app never talks to the relay.
  Running the relay itself is only for whoever publishes the app ([relay.md](relay.md)).
- **`direct`**, when you build and sign Lineup yourself: your own APNs key. In the Apple
  developer account, Keys › + › Apple Push Notifications service; download the `.p8`
  once. Set `HUB_APNS_KEY` (`base64 -i AuthKey_XXXX.p8 | tr -d '\n'`), `HUB_APNS_KEY_ID`
  (the key's id), `HUB_APNS_TEAM_ID` (your team id) and `HUB_APNS_BUNDLE_ID` (your build's
  bundle id). Pushes then carry their text, except a Pro item's, whose text the app
  fetches from the hub (unless the device hides work titles), and unless a device turned
  "hide titles" on.
- **`off`**: no pushes; the app refreshes when it opens. `HUB_PUSH_RELAY_URL=off` does
  the same for a hub without a key of its own. A `.env` written before the relay was the
  default says `HUB_PUSH=off`: delete that line (or set `relay`) to get pushes.

What pushes: a new handoff from another machine, a run note waiting for you, failed or
done, a reminder at its time and, with `HUB_DEV`, a PR that needs you, is commented on, is
ready to merge or ends, a review asked of you, a failed run and an issue that moved, and,
for a device that turns it on, a day's meal estimates landing ([hub-api.md](hub-api.md#113-what-triggers-a-push)). Each
device picks its categories and whether its icon counts everything, Pro only or nothing.

## Universal links

The links the assistant sends to a Lineup screen (a guide, a day of meals) are the twin of
the app's `hub://<kind>/<rest>`. An iPhone or a Mac opens such a link in the app only when
the app is associated with the link's domain, so there are two ways, picked by
`LINEUP_LINK_HOST`:

| | Own domain (default) | Shared link host |
|---|---|---|
| For | a Lineup you build and sign yourself | the published app (App Store) |
| `LINEUP_LINK_HOST` on the server | unset | `lineup-agent.tech` |
| A link | `https://<your host>/lineup/<kind>/<rest>` | `https://lineup-agent.tech/h/<your host>/<kind>/<rest>` |
| Without the app | the web app opens it | a page on lineup-agent.tech asks "Open <kind>/<rest> on your hub <your host>?" and links to `https://<your host>/lineup/<kind>/<rest>` |

**Own domain.** Your build sets `LINEUP_LINK_HOST` to this server
(`apple/Config/Signing.example.xcconfig`, [apple/ARCHITECTURE.md](../apple/ARCHITECTURE.md)
§7.1), and the server serves `/.well-known/apple-app-site-association` (and
`/apple-app-site-association`), with no token, naming the app `<HUB_APNS_TEAM_ID>.<HUB_APNS_BUNDLE_ID>`:
set both to your build's team and bundle id, even with `HUB_PUSH=off`. Without both, those
paths answer `404`. The file hands every `/lineup` path to the app except the web app's own
files and its pairing page. Apple's CDN fetches the file from your public address, so it
has to be reachable from the internet.

**Shared link host.** The published app cannot be associated with your domain, so it is
associated with `lineup-agent.tech`, which serves the file for every `/h/…` path
([site.md](site.md)). The app opens `https://lineup-agent.tech/h/<host>/<kind>/<rest>` as
`hub://<kind>/<rest>` only when `<host>` is the hub it is paired with; any other host, and
anything it cannot read, is dropped. Without the app the page never sends you anywhere by
itself: it shows the hub's host and a button, and refuses (no button) a host that is not a
plain DNS name (no IP address, port, user or password), a kind that is not plain letters,
and any path segment the hub's link builders would not write. The query keeps only `m`
(a message of a session) and `new` (a meal to add); the button always goes over `https`.
A link the shared form cannot carry (a `PUBLIC_URL` with a port or a path before `/lineup`)
stays on your own domain. Your hub's host does reach lineup-agent.tech in the path of such a
link when the app is not installed; its server keeps no access log for `/h/`.

Either way a universal link never pairs: pairing stays a `hub://pair` (or `lineup://pair`)
link with its confirmation screen. Checked by the test suite only; the shared host's page by
its own tests (`site/`).

## What it keeps

Everything is under `HUB_DIR` (`DATA_DIR/hub` by default), a folder the agent makes
readable by its own user only: `hub.sqlite` (devices and token hashes, push
registrations, the last 7 days of notification texts, idempotency keys), `settings.json`,
`features.json` (the features turned off or on in the app), `cache.json` (the copy of the notes repository, decrypted when it is encrypted),
`kb-graph.json` (the last map of the knowledge base, no note's text in it),
`push-relay.json`, with `HUB_SIGNING`, `handoff-key` (the hub's private signing key),
with `HUB_SESSIONS`, `sessions.sqlite` (the coding sessions) and, with `HUB_DEV`,
`pr-snapshot.json` (pr-watch's shared snapshot), `github.json` and `github-sync.json`
(what the GitHub sync last found), `dev-repos.json` (the followed repositories),
`dev-tokens.json` (the tokens they signed in with) and `dev-provider-sync.json` (what the
GitLab and Azure DevOps reads last found). Losing it unpairs every device, and a new signing key
has to be trusted again on each computer.

## Backing it up

`python -m lineup_agent.hub_backup` writes a gzipped tar of `HUB_DIR` to its
output, taken while the agent runs: each database is copied through SQLite's backup API, so
a write in progress never leaves a broken copy. With the knowledge base's notes kept on the
server ([knowledge.md](knowledge.md#where-the-notes-are), `KB_STORE_DIR`), their git
repository comes too, history included, its refs copied before its objects so that a
commit made meanwhile never leaves a ref without its objects.

| In the archive | Left out, and why |
|---|---|
| `hub.sqlite`, `sessions.sqlite` (unless `--no-sessions`), `chat.sqlite`, `settings.json`, `features.json`, `github.json`, `push-relay.json`, `location.json`, `places.json`, `location-settings.json`, `dev-repos.json`, `dev-provider-sync.json`, `server-settings.json`; `kb-store/notes.git` (the knowledge base's notes on the server, from the `kb_store` volume) | `cache.json`, `pr-snapshot.json`, `kb-graph.json`, `github-sync.json`: rebuilt by the server (from the notes repository, kb or GitHub), some of them decrypted. `location-history.sqlite`: a backup would keep your positions longer than the days you chose. `handoff-key`: whoever holds the archive could sign notes that run on your computers; a lost key is made again and trusted once more. `chat-files/`: the chat's files and voice notes, kept only `FILES_KEEP_DAYS`. `dev-tokens.json`: the code hosts' tokens; signing in again is safer than an archive that reads your repositories. `server-secrets.json`: the keys and tokens set in the app's Configure sheets; entered again for the same reason. `kb-token`: made again; kb's own volume (`kb_data`): its index and model, rebuilt. |

```bash
out=$HOME/backups/hub-$(date +%F).tar.gz
( umask 077 && mkdir -p "$HOME/backups" \
  && scripts/dc exec -T agent python -m lineup_agent.hub_backup > "$out" ) \
  || { rm -f "$out"; echo "Hub backup failed" >&2; false; }
```

The archive holds the device records and the transcripts: write it outside the checkout,
readable by you only (the `umask` above), and remove it when the command fails, as above,
so a cut-off archive is never left behind; check the exit code in a script or a crontab
line. The command refuses to write to a terminal. `--no-sessions` leaves out the
transcripts, the largest part. The databases are streamed, so the memory used does not
grow with them; the disk does: each database is first copied whole into the container's
`/tmp`, one at a time, so the run needs free space as large as the largest one
(`sessions.sqlite`). `scripts/dc exec -T -e TMPDIR=<folder> agent ...` puts that copy in
another folder of the container.

To restore, with the agent stopped. The WAL files (`-wal`, `-shm`) of the databases the
archive replaces are removed, as a stale WAL would be replayed over the restored file;
those of a database it does not hold (`sessions.sqlite` from a `--no-sessions` archive) are
kept:

```bash
archive=$HOME/backups/hub-2026-01-31.tar.gz
scripts/dc stop agent
docker run --rm -i -v intelligent-home-agent_agent_data:/data alpine:3.21 sh -c '
  set -e
  mkdir /restore && tar -xzf - -C /restore
  for db in /restore/hub/*.sqlite; do
    [ -e "$db" ] && rm -f "/data/hub/${db##*/}-wal" "/data/hub/${db##*/}-shm"
  done
  cp -a /restore/hub /data/' < "$archive"
scripts/dc start agent
```

The knowledge base's notes, when the archive has them, go back into the `kb_store` volume,
then kb clones them again (its clone may be ahead of the restored history):

```bash
scripts/dc stop agent kb
docker run --rm -i -v intelligent-home-agent_kb_store:/store alpine:3.21 sh -c '
  set -e
  mkdir /restore && tar -xzf - -C /restore
  rm -rf /store/notes.git && cp -a /restore/kb-store/notes.git /store/' < "$archive"
scripts/dc run --rm --no-deps --entrypoint rm kb -rf /data/.claude-sync
scripts/dc start agent kb
```

`python -m lineup_agent.kb_store export` writes the notes as plain files instead
([knowledge.md](knowledge.md#backups-and-export)).

This assumes the default `HUB_DIR` (`/app/data/hub` in the `agent_data` volume). The files
keep the agent's user (uid 10001) from the archive; its headers are GNU tar's, which
busybox's `tar` reads for a database of 8 GiB or more too. A restored `hub.sqlite` is the
devices as they were at the backup: a device revoked since (a lost phone) works again, and
one paired since must pair again, so open the app's list of devices right after and revoke
again what was revoked since. Tested by the test suite (copies of live WAL databases, the
archive's headers, the command); the restore commands were run on the private deployment
this comes from.

## What it may not do

- No route acts on the home, reads mail or talks to the model: the hub serves the app.
- Without `HUB_SIGNING` it signs nothing; with it, it signs only what a paired app asked
  for (or the assistant on your own message), and never a note it did not sign as it is.
- A token of kind `uploader` reads nothing.
- The agent's own API token mints pairing codes and nothing else here.
