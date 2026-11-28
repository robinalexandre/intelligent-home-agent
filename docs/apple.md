# If you use Apple devices: Reminders, Notes and Find My

| | |
|---|---|
| **What it does** | Apple Reminders read, added, changed and ticked; Apple Notes searched and read; your devices found with Find My. |
| **What you need** | An iCloud account with Advanced Data Protection off, the `icloud` extra, and a login you type once in the agent's container (Apple ID password and 2FA code) and renew when Apple ends it, there or from the chat (with `PUBLIC_URL` on HTTPS). |
| **Settings** | `ICLOUD_APPLE_ID`; optional `ICLOUD_REMINDER_LISTS`, `ICLOUD_REMINDERS_DEFAULT_LIST`, `ICLOUD_NOTES`, `ICLOUD_FIND_MY`, `ICLOUD_FIND_MY_KEEP_ALIVE_MINUTES`, and `PUBLIC_URL` for the login from the chat; the wizard's `apple` item. |
| **Check it works** | The login command prints `Logged in: N Reminders lists`; then ask "what are my reminders?". |
| **Verified** | Not run against the real service yet: the test suite only, against a simulated iCloud, the login from the chat and its page included ([below](#when-the-login-expires)). |

Optional, and only useful with an iCloud account. Without it the agent still makes
reminders on an iPhone: the Siri Shortcut creates them from the agent's `actions`
([siri-shortcut.md](siri-shortcut.md)) and sends the open ones with the briefing. This page
is for when you want more: the agent reading and changing your reminders by itself, from
any client (a push, a chat, a scheduled briefing), reading your notes, and finding your
devices.

Other Apple things live elsewhere: the calendar, contacts' birthdays and iCloud Mail work
over the standard protocols with an app-specific password
([mail-calendar.md](mail-calendar.md)), iCloud Drive through rclone
([drives.md](drives.md)), an Apple TV or HomePods on the home network
([home-devices.md](home-devices.md)).

## What the agent can do

- **Reminders**: reads the open reminders of every list (or of `ICLOUD_REMINDER_LISTS`),
  adds one (`create_reminder`), changes its title, due date or notes (`update_reminder`),
  and ticks it (`complete_reminder`). A repeating reminder moves to its next date, as on
  the iPhone, when its rule is "every N days, weeks, months or years"; on any other rule
  (set weekdays, the month's last day, an end) the agent can't compute the next date and
  asks you to tick it on a device, so a series never ends by mistake. Without a list, a
  new reminder goes to `ICLOUD_REMINDERS_DEFAULT_LIST`, or else to the list with the most
  open reminders.
- **Notes**: searches the notes by words of their title or text, and reads one whole.
  Locked notes stay closed. It doesn't write notes (see below).
- **Find My**: your devices, and on request your family members' (each with its owner's
  first name), located on demand: online or not, battery and charging, position, whether
  at home (`HOME_LATITUDE`, `HOME_LONGITUDE`), a map link; and the sound that helps find
  one. Lost mode and erasing are not offered.

What it may do by itself:

- Writes (a reminder added, changed or ticked, a device made to ring) run right away when
  your own message asks. After anything was read in the request, the reminders themselves
  included, they wait for your go, shown whole in the list under the reply.
- Reading reminders or notes taints the request like reading an email: reminders can come
  from shared lists, notes from shared folders.
- Where people are is private: after a Find My read, the request opens no new website of
  the agent's own choosing and a web search waits for your go, so no address or query can
  carry a position out. Ringing a device still runs right away.

## How it works, and what it costs you

Apple has no public API for these apps. The agent uses
[pyicloud](https://github.com/timlaing/pyicloud), which speaks the private API of
icloud.com. It is pinned to one version (`pyicloud==2026.10.1` in `pyproject.toml`), since
Apple changes that API without notice and the library follows: expect this feature to
break now and then until the pin is raised.

- The login takes the **Apple ID's own password and a two-factor code**. App-specific
  passwords are refused by these services. You type both once, in the agent's container;
  the agent keeps only the trusted session that login leaves (`DATA_DIR/icloud-web`, on
  the agent's volume, readable by the agent only), never the password. That session is a
  key to the whole iCloud account: treat the machine that runs the agent accordingly.
- **Advanced Data Protection** must be off, and "Access iCloud Data on the Web" on
  (Settings > your name > iCloud on the iPhone).
- Reminders are read whole once from their change feed, then only what changed, so a call
  stays a few requests even with hundreds of reminders.
- A Find My call asks every device, the family's included, for a fresh position and waits
  a few seconds for the answers: it costs the devices a little battery.
- Notes can't be written: the library only reads them, and a note's body is a versioned
  document the agent would have to build itself; a wrong one could break the note on
  every device.

## Setup

`python3 scripts/setup.py` asks for this when you pick `apple` in its menu. By hand:

1. Install the library. With Docker, add `icloud` to `EXTRAS` in `.env` (e.g.
   `EXTRAS=documents,icloud`) and rebuild; without Docker, `pip install ".[icloud]"`.
2. In `.env`: `ICLOUD_APPLE_ID=you@example.com`, then `docker compose up -d --build`.
   `ICLOUD_NOTES=false` or `ICLOUD_FIND_MY=false` leaves one of them out.
3. Log in, inside the running agent (the password is asked, not echoed):
   ```bash
   docker compose exec agent python -m intelligent_home_agent.icloud_web
   ```
   Approve the sign-in on one of your devices and type the six-digit code. It is done only
   once it prints `Logged in: N Reminders lists`. Without Docker, run the same
   `python -m` command as the user that runs the agent, from the folder it runs in, so the
   session lands in its `DATA_DIR`.
4. Ask "what are my reminders?", "where is my phone?".

Until step 3 is done the tools exist and answer that the login is needed.

## When the login expires

How long a session lasts is Apple's decision; count on weeks, not months, and on it ending
early when you change the Apple ID's password or sign devices out.

- When Apple ends it, every tool answers "The iCloud login (Reminders, Notes, Find My) has
  expired", and the agent tells you how to log in again: from the chat (below), or step 3
  again, nothing else. Run that one in the agent's container: run on the host, it would
  leave the session where the agent never looks.
- **Find My stops first**, well before the session ends, while Reminders and Notes keep
  working: it says "Find My asks for the Apple ID password again", and the same login
  brings it back. See [Why Find My lapses first](#why-find-my-lapses-first) for the cause,
  what the agent does to keep it, and what it can't do. If you mostly want reminders, set
  `ICLOUD_FIND_MY=false` and ignore this.

### From the chat

When the agent has a public address on HTTPS (`PUBLIC_URL`, which the wizard sets from
`AGENT_DOMAIN`), the login can be redone from any chat (WhatsApp, Telegram, the API), with
no computer: ask "log in to iCloud again".

1. `icloud_login` gives a link to the agent's own page (`/v1/icloud/login`), valid once,
   for 10 minutes. You type the Apple ID password there: it goes from your browser to the
   agent and on to Apple, never through the chat or the model, and is dropped as soon as
   Apple has answered (the library's own copy included). The page loads nothing, runs no
   script, can't be framed, is never cached, and the access log never shows the link's
   state.
2. Apple shows a 6-digit code on your devices; give it in the chat, and `icloud_login`
   takes it. The code is neither kept nor written in the log; three wrong codes, or ten
   minutes, and the login starts again from a new link.
3. The trusted session is saved in `DATA_DIR/icloud-web`, and Reminders, Notes and Find
   My serve from it at once, without a restart.

`icloud_login` never runs from a scheduled task: you must be at your phone. Without
`PUBLIC_URL`, or with an address that isn't HTTPS, the tool is not there and the messages
give only the command of step 3.

### Why Find My lapses first

Find My is not served by the iCloud session alone. The login leaves two credentials in
`DATA_DIR/icloud-web`: the session proper (a cookie, the session token and the trust token
in the `.session` file), which Apple accepts for weeks and which Reminders and Notes use;
and a credential of Find My's own (the `X-APPLE-WEBAUTH-FMIP` cookie), which Apple issues
at the login and lets lapse on its own, minutes to hours later. icloud.com does the same:
Find My asks for the Apple ID password again when it is opened some time after the
sign-in. The trusted session spares the 2FA code; it does not spare that password.

When that credential has lapsed, Find My answers HTTP 450 and the library logs in again
with the saved session token. Early on Apple takes it and Find My goes on; later Apple
refuses it and only the password would do, which the agent doesn't keep. The agent tells
that apart from an expired session: a Find My call that Apple refuses says "Find My asks
for the Apple ID password again" and keeps the session for Reminders and Notes; only a
refused Reminders or Notes call says the whole login has expired.

What the agent does to keep Find My:

- a **keep-alive**: every `ICLOUD_FIND_MY_KEEP_ALIVE_MINUTES` (5; `0` for none) it asks
  Find My for the device list as it last knew it, without locating, so no device is woken
  and no battery spent. The request keeps the credential in use and gives the library
  its chance to renew it with the session token while Apple still takes it. Whether Apple
  counts use or only time is Apple's call: the log says how long Find My lasted after its
  last answer ("Find My wants the login again, N min after its last answer"), so the
  setting can be tuned, or set to `0` if it buys nothing. After a refusal it stays quiet,
  no request at all, until the next login from the chat; a login done on the server is
  noticed at the next Find My call that works.
- the same login as always, no password stored: when Apple refuses the token too,
  `find_my_devices` and `play_sound_on_device` say so and lead to the login from the chat
  (above), which brings Find My back at once; Reminders and Notes never stopped.

That limit is Apple's: there is no renewal of Find My's credential without the password,
and the agent won't store it. The keep-alive was never run against a real account: how
much it buys is unknown.

Nothing here was run against a real iCloud account yet: the test suite runs it against a
simulated one, and your account may differ (a managed Apple ID, a region where iCloud on the web is
served differently). If the login itself fails, check the pyicloud project's issues first.
