# Chat channels

| | |
|---|---|
| **What it does** | A written conversation with the assistant in WhatsApp or Telegram: questions, files, voice messages, one-tap approvals; its briefings, tasks and alerts arrive there. |
| **What you need** | Telegram: a bot you create with @BotFather, nothing else. WhatsApp: a WAHA gateway you run (`compose/waha.yml`), an unofficial client that WhatsApp's terms don't allow. |
| **Settings** | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_IDS`; `WAHA_API_KEY`, `WHATSAPP_CHAT_ID`; `WHISPER_MODEL` for voice messages, `ELEVENLABS_API_KEY` to answer them aloud; the wizard's question on how you talk to it. All of them: [below](#settings). |
| **Check it works** | Write "hello" in the chat; the agent answers within a few seconds. The startup log says why a channel is off. |
| **Verified** | Run against the real service: WhatsApp, in an earlier form of this code (WAHA, `GOWS` engine). Not run: this version of the WhatsApp code (a simulated WAHA only), `compose/waha.yml`, and Telegram (voice replies included), written from the Bot API's documentation ([below](#not-run-against-telegram)). |

Talk to the assistant in writing from a messaging app: ask it things, send it files and
voice messages, approve what it proposes with a tap, and get its briefings and the tasks
it runs by itself there. The Lineup app has a chat of its own ([below](#the-lineup-app)),
which needs no messaging app at all. Two messaging apps are supported, both off until
configured, and both can run at once:

| | WhatsApp | Telegram |
|---|---|---|
| Goes through | [WAHA](https://github.com/devlikeapro/waha), a gateway you run that links to a number as WhatsApp Web does | a bot you create with @BotFather; the agent calls Telegram's Bot API |
| To run besides the agent | the WAHA container (`compose/waha.yml`) | nothing |
| Official? | no: an unofficial client, which WhatsApp's terms don't allow; an account can be banned | yes, the documented API for bots |
| Who reaches the agent | only the one chat it polls (yours) | only the private chats listed in `TELEGRAM_CHAT_IDS` |
| Its messages ring | no in your own chat; yes with a number of its own | yes |
| What waits for your go | a poll: tick, then "Go" | buttons under a message: tick, then "Go" |
| Files in and out | yes, 10 MB in | yes, 20 MB in (the Bot API's limit) |
| Voice messages | transcribed on the server, when set up | the same |
| Voice replies | a voice note (WAHA's `sendVoice`), when set up | a voice note (`sendVoice`), when set up |
| Reading your other chats | groups you list, on request | no |
| Run against the real service | an earlier form of this code, yes; this version, not yet (below) | **no** (below) |

`python3 scripts/setup.py` asks which one you want ("how will you talk to it?") and writes
the settings.

## What works the same in both

- Every message you write is a request; the agent answers in the same chat. While it
  works the chat shows it typing; a long request gets a short line now and then, and one
  still running after five minutes says so.
- **Replies and forwards.** A message that replies to another brings that one, quoted as
  data. Replying to one of the agent's own answers that read nothing of others' is your
  own request, and so is replying to a text you typed yourself in that chat (WhatsApp
  checks it: yours, not forwarded, no file). A reply to anything else, or a forwarded
  message, may carry someone else's words: what would write or act then waits for your go.
- **What waits for your go** (an email to file after reading it, a plan of several
  steps) is listed by the code as a choice right under the reply. Tick what you want,
  then "✅ Go": exactly those run, as shown; "❌ Cancel" drops the list. Ticking alone
  does nothing. You can also answer in writing ("yes", "yes except 2"). A line too long
  for an option is written out in the message and the option points to it. When the
  agent lists what waits again, a tick in the earlier choice still counts, and what you
  were shown keeps waiting for 14 days even once the conversation itself is over.
- **Questions with a few answers** come as a choice too (`ask_in_poll`): one tap
  answers, with `CHAT_VOTE_GRACE_SECONDS` (5 s) to change your mind before the agent
  acts on it.
- **A reaction** on one of the agent's messages answers it: 👍 is a yes to what it asked.
  A thanks or a feeling (🙏, ❤️, 👏...) on a message that asked nothing gets no answer.
- **A pairing link** (`hub://pair?...`) comes in a message of its own, so a long press
  copies it whole for the Lineup app: a chat app doesn't open it.
- **Files** you send (PDF, images, text, Word, Excel, PowerPoint, OpenDocument) are read
  with their caption. A file is content written by others, like an email: no home
  control or web search in that reply, and writes wait for your go. Files the agent
  makes (a PDF, a chart) are sent in the chat.
- **Voice messages** are transcribed on your machine by
  [faster-whisper](https://github.com/SYSTRAN/faster-whisper) when `WHISPER_MODEL` is set
  (`small` is a good start; the model, about 500 MB, is downloaded once into the data
  folder) and the `voice` extra is installed (`EXTRAS=documents,voice` in `.env` with
  Docker, then rebuild; `pip install ".[voice]"` without). Only the first five minutes
  are transcribed. Without it, a voice message gets a line asking you to write instead.
  A forwarded voice message is someone else's words: data, never a request.
- **Voice replies** (optional): with `ELEVENLABS_API_KEY` set as well, your voice message
  is answered by a voice note. [Below](#voice-replies).
- **The conversation** is kept for `CHAT_CONVERSATION_TTL_SECONDS` (12 h) and across
  restarts, with its files and what waits. Emails and pages read in a turn are not kept.
  Each channel has its own conversation (`chat-whatsapp`, `chat-telegram`;
  `POST /v1/reset?conversation_id=chat-whatsapp` forgets one).
- **Messages written while the agent was down** are not answered afterwards; one it was
  answering when it stopped gets a line asking you to send it again.
- **What the agent says by itself** goes to the main chats: the tasks it runs
  ([tasks.md](tasks.md)), the briefing and the recap at their hours, pet supplies
  and activity alerts, coding jobs' reports. There you can answer a report and approve what a task proposes. With several
  channels and nothing chosen, WhatsApp comes first, then Telegram, then the Lineup app's
  chat, then ntfy if the chat can't be reached. [Main chats](#main-chats) lets you pick
  several.
- **From elsewhere into the chat**: `POST /v1/ask`, `/v1/briefing` and `/v1/departure`
  take `"deliver": "chat"` (the first main chat) or a channel's name (`"whatsapp"`,
  `"telegram"`): the reply is also sent in the chat and the conversation goes on there.
  That is how a voice Shortcut's briefing can be answered in writing later.
- **The remote browser** ([browser.md](browser.md)): when a site asks you to log in, the
  link to the browser's page comes in the agent's reply, here a tap away; say it's done
  in the chat and it carries on. A capture it takes of a page (`browser_screenshot`) is
  kept by name for a draft, not sent in the chat by itself.
- Phone reminders can't be created from a chat (only a client on the phone can): the
  agent schedules a task instead when tasks are on, and the code says so otherwise.

## The Lineup app

With the hub on (`HUB_ENABLED`, [hub.md](hub.md)), the Lineup app (iPhone, Mac and the web
app) has a chat of its own, `HUB_CHAT` (on by default): the same assistant, the same rules,
the same voice messages and voice replies, and no messaging app to run. It is a channel
like the two above, named `lineup`, shared by every paired app: a message sent from the
iPhone shows on the Mac. Its contract is [hub-api.md §20](hub-api.md#20-chat).

- **What waits for your go** comes as a card under the reply: one line per action, ticked
  by default, with *Approve selected*, *Approve all* and *Decline*. Only that tap runs
  them, and only on the exact version shown: a typed "yes" never does here (a pasted text
  or a dictation could say anything). When the request had read someone else's content,
  the card says so; when that content spoke to an assistant (hidden text on a page), it
  warns in red.
- **Its words fit a card**: the line under the reply asks you to tick what you want done,
  never to "pick below" or answer "yes", and the assistant never speaks of a poll there.
  WhatsApp and Telegram keep their own words.
- **Dates** read as people say them, in your language and time zone ("tomorrow at 9:00",
  "samedi 28 nov. à 9 h"), in every chat: in replies, in what waits for your go and in
  what the code writes; the API's JSON keeps ISO 8601.
- **What waits in WhatsApp or Telegram** can be listed in the app and approved there too,
  only when you open that chat's list: the result goes to that chat, as if you had ticked
  its poll. While the app is a main chat beside them, a new list there also updates its
  count in the app at once, with a push ("2 actions wait for your go in WhatsApp") when no
  app has the chat open.
- **A question the assistant asks in WhatsApp or Telegram** (`ask_in_poll`) also shows in
  the app's chat while both are main chats, as buttons to tap, saying where it was asked:
  one tap answers it exactly as a tap in that poll, and the reply comes in that chat. The
  first answer, in either place, closes the other. The copy brings no push of its own.
  Only a question asked before the agent read anything of others' is copied, and none
  while writes wait for your go in that chat; the tap never approves those.
- **A tap on a choice is kept**: one taken just before a restart still runs after it
  (within ten minutes; a stopped one never does).
- **Replies** arrive as whole messages over an event stream, with a working indicator and
  the progress lines meanwhile; you can stop a running answer.
- **Pushes** (`chat.reply`, `chat.proposal`) come only when no app has the chat open;
  their text stays hidden for a Pro chat or through the relay, as every push's.
- With WhatsApp or Telegram set up too, they stay first for what the assistant says by
  itself unless you choose otherwise ([Main chats](#main-chats)); with the app alone, it
  all arrives in the app.
- **The assistant's card**: its name at the top of the chat opens it, as a contact's in a
  messaging app: what it knows of you (Portrait), its nights (Dreams), the follow-ups,
  what it watches (the sentinel) and what it does by itself (standing approvals), each with
  one line on what is there now, and talking to it with Siri on Apple. Only what the hub
  serves is listed; a dot on the name says something waits for you (a portrait to read,
  last night's thoughts, a follow-up to decide, a new device). The card reads the pages
  those screens already load; nothing new is asked of the hub.

Run against the real service: nothing yet; the routes, the turns and the end-to-end go
were tested with a fake model (`tests/test_hub_chat.py`).

## Main chats

The main chats are where the assistant writes to you by itself and asks its own
questions: task reports, the briefing, alerts, coding jobs' news, and the questions the
code asks (a standing approval, a follow-up, a new device on the network). Pick them in the
app (Settings › Main chat, shown when at least two chats are set up), or set
`MAIN_CHANNELS` (`lineup`, `whatsapp`, `telegram`, comma-separated, or `both` for WhatsApp
and the app, or `all`); the app's choice wins over the setting and applies at once.

- **Every main chat gets the message.** One that can't be reached never stops the others;
  ntfy only takes it when none of them could.
- **A question is answered once.** It is asked in every main chat, and the first answer,
  wherever you give it, is the one that counts: the other copies are closed (marked done,
  the app's choice shows the answer), and an answer given later in another chat changes
  nothing and says so.
- **What waits for your go** stays in the conversation it was parked in: a task runs in
  the first main chat (WhatsApp, then Telegram, then the app, among the ones chosen), and
  the app lists every chat's.
- **Your own messages** are answered in the chat you wrote them in, nowhere else.
- At least one main chat stays on, and only chats set up on the server can be chosen. Only
  the app's own paired devices can change it, never the assistant.

Run against the real service: nothing yet; tested with fake chats
(`tests/test_main_channels.py`).

## Voice replies

With `WHISPER_MODEL` and `ELEVENLABS_API_KEY` set, a voice message of yours is answered
by a voice note, in WhatsApp, Telegram and the Lineup app alike. The agent says the short spoken part
aloud through [ElevenLabs](https://elevenlabs.io)' text-to-speech REST API (Ogg Opus,
what both messaging apps play as a voice note; MP3 in the Lineup app, whose Apple player
cuts Ogg Opus short), and what reads better than it sounds (a list, a
link, a choice, figures or a code to copy, a command) follows in writing. Typed and
forwarded messages are still answered in writing.

- Before it is spoken, the text loses its formatting, emojis, links and list marks, and
  units are written out as said ("12 km/h" is "12 kilometers per hour"). With
  `LANGUAGE=fr`, times, dates and amounts are too ("18h30" is "18 heures 30", "22/08"
  "22 août", "1 240 €" "1240 euros").
- **The key**: on elevenlabs.io, Developers → API Keys, with the Text to Speech
  permission. The free plan works.
- **The voice** is `ELEVENLABS_VOICE_ID`, a premade voice by default (Sarah). Premade
  voices are English and keep their accent in other languages. On the free plan the
  Voice Library's voices can't be used through the API, but a voice of your own made
  with Voice Design can: Voices → My Voices → Add a new voice → Voice Design, describe it
  (the language and accent first: "Native Spanish from Spain, neutral accent, female,
  30–35, calm and friendly, short clear sentences"), write the preview text in your
  language, save the one that sounds right, then copy its voice ID (More actions → Copy
  voice ID) into `ELEVENLABS_VOICE_ID` and restart the agent. Each preview spends
  credits: keep its text short.
- **The model** is `ELEVENLABS_MODEL`, `eleven_flash_v2_5` by default: multilingual, and
  half the credits per character of `eleven_multilingual_v2`, whose voice sounds more
  natural (and is the one Voice Design's voices are made for).
- **The quota**: the free plan gives about 10,000 characters a month. Spoken parts stay
  to two or three sentences, and one longer than `ELEVENLABS_MAX_CHARS` (400) once
  prepared is sent in writing instead. The log shows the characters each voice note cost.
- Without a key, when ElevenLabs or the chat app fails, or once the month's quota is used
  up, the whole answer comes in writing, without an error. After a quota refusal no
  voice note is asked for six hours.
- The spoken part is what the model wrote: it leaves your machine for ElevenLabs, as the
  reply itself leaves it for the chat app. The key is never logged.

Run against the real service: ElevenLabs and WhatsApp's `sendVoice`, in an earlier,
WhatsApp-only form of this code. Not run: Telegram's `sendVoice` (a fake Bot API only).

## WhatsApp

```
your WhatsApp chat  ←→  WAHA (linked device)  ←→  the agent polls that one chat
```

WAHA runs WhatsApp as a linked device of a number, like WhatsApp Web. It is not an
official API: WhatsApp can ban an account that uses one, a new number driven only by a
client like this being the likeliest. Decide with that in mind; Telegram has no such risk.

Two ways to link it:

- **Your own number.** The conversation is your "Message yourself" chat. Nothing rings
  there (every message is from your own account), and the agent's messages start with a
  marker (`WHATSAPP_MARKER`, 🤖 by default) that tells them from yours.
- **A number of the agent's own.** It is then a contact like any other and its messages
  notify. Any number that can receive WhatsApp's code will do. Use it as a person would
  for a few days before linking it. Set `AGENT_WAHA_SESSION` to the session linked to
  that number: the agent then answers only what comes from `WHATSAPP_CHAT_ID`, your
  number; votes and reactions from anyone else who writes to it are ignored. Its
  messages carry no marker there: the account already tells them from yours. A message
  you quote that the agent no longer remembers sending (before a restart) is looked up in
  WAHA; only one the agent's account wrote counts as its own, anything else as yours.

### Setup

1. `python scripts/setup.py`, choose WhatsApp. With Docker it adds `compose/waha.yml` and
   generates `WAHA_API_KEY` and `WAHA_DASHBOARD_PASSWORD`. By hand:

   ```
   COMPOSE_FILE=docker-compose.yml:compose/waha.yml
   WAHA_API_KEY=<a long random value>
   WAHA_DASHBOARD_PASSWORD=<another one>
   WHATSAPP_CHAT_ID=15550100@c.us      # your number: country code and number, digits only
   ```

2. `scripts/dc up -d`, then open `http://127.0.0.1:3000/dashboard` on that machine
   (through an SSH tunnel from another: the port is not published). Log in as `admin`
   with `WAHA_DASHBOARD_PASSWORD`, give the API key, start the session `default` and
   scan its QR code with the phone (WhatsApp > Linked devices).
3. Write in the chat. The agent answers within `WHATSAPP_POLL_SECONDS` (5 s).

On the one-click Hostinger deploy there is nothing to write: turn WhatsApp on (setup page or
the app's Settings > Features), then scan the QR code the same screen of Lineup on the web
shows; the agent then talks in your "Message yourself" chat
([install.md](install.md#whatsapp-and-the-remote-browser)).

Without Docker, or with a WAHA you already run, set `WAHA_URL` and `WAHA_API_KEY`
yourself, and `WAHA_SESSION` when the session is not `default`. WAHA must keep the media
of incoming messages for the API (`WHATSAPP_DOWNLOAD_MEDIA=True`, as `compose/waha.yml`
sets it), and its engine must bring poll votes: the code was run with the `GOWS` engine.

Run against the real service: an earlier form of the WhatsApp code (WAHA, `GOWS`
engine), since reworked to fit any installation. Not run: this version, which has only
met a fake WAHA (`tests/test_whatsapp.py`), and `compose/waha.yml`, written from WAHA's
documentation and never started. If the
dashboard or a variable differs in your WAHA version, its own documentation wins.

### What the agent reads

Only the chat `WHATSAPP_CHAT_ID`, from WAHA's local store. Nothing else of the account
leaves WAHA, unless you list groups for summaries:

- `WHATSAPP_READABLE_CHATS`: ids of groups (`...@g.us`, from WAHA's
  `/api/<session>/groups`), comma-separated; a community's id brings its groups, those
  added later included. "Sum up the club's group since yesterday" then reads them
  (`read_whatsapp_chats`): 24 hours back by default, a week at most, 200 messages per
  group, the ten newest voice messages transcribed.
- What people wrote there is theirs: reading it closes the request to home control, web
  search and writes, as an email does. A message in a group can't make the agent act.
- "…and mark them as read" (`mark_whatsapp_chats_read`) sends the blue ticks to the
  group, only when you ask and, after a summary, only on your go. Messages that came
  between the summary and your go are reported, so none is marked read unseen.
- With a number of the agent's own, these groups are still read on your account
  (`WAHA_*`), the chat going through `AGENT_WAHA_*`: two sessions, so two WAHA
  instances or a WAHA edition that runs several.

The volume `waha_sessions` is the link to the account: whoever can read it can act as
that WhatsApp account. Keep the machine and its backups accordingly.

## Telegram

```
your chat with the bot  ←→  Telegram  ←→  the agent asks for news (getUpdates)
```

The agent calls Telegram; Telegram never calls the agent. No public address, no
webhook, nothing else to run.

### Setup

1. In Telegram, talk to **@BotFather**, send `/newbot` and follow it. It gives the bot's
   token: `TELEGRAM_BOT_TOKEN`.
2. Open your bot and send it any message. `python scripts/setup.py` then reads your
   chat's id from Telegram and asks you to confirm it. By hand: start the agent with the
   token and `TELEGRAM_CHAT_IDS=0`, write to the bot, and read the id in the agent's log
   ("Ignored a Telegram update from chat 4242 (not in TELEGRAM_CHAT_IDS)").

   ```
   TELEGRAM_BOT_TOKEN=123456:AA...
   TELEGRAM_CHAT_IDS=4242
   ```

3. Restart the agent and write to the bot.

### Who can talk to it

Anyone can find a bot by its name and write to it. The agent drops, before reading it,
everything that is not a **private chat listed in `TELEGRAM_CHAT_IDS`, written by that
chat's own user**: messages, taps on buttons, reactions. A group the bot is added to
reaches nothing, even with you in it. The bot never answers a stranger, not even to
refuse. Several ids (comma-separated) are several people, each with a conversation of
their own (`chat-telegram`, then `chat-telegram-<id>`), but one agent, one memory and one
home: list only people you would give the agent's token to. What the agent says by
itself goes to the first id.

The token is all it takes to read what is sent to the bot and to write as it: it stays
in `.env`, and the code keeps it out of the logs and of error messages.

### How it differs from WhatsApp

- Choices are buttons. A tap ticks a button (☑), another tap unticks it; what is ticked
  is kept in the message itself, so buttons still work after the agent restarts.
- `*bold*` in a reply is sent as real bold; no other formatting is interpreted, so no
  character of a reply can break a message. Long replies are split.
- The agent marks a message it failed on with 🤷, and a choice it acted on with 👍
  (Telegram lets bots use a fixed list of reactions).
- `/start`, which Telegram sends when you open a bot, is not a request and gets no answer.
- A bot that already has a webhook set elsewhere can't be polled (Telegram answers 409):
  use a bot made for the agent.
- `TELEGRAM_API_URL` points to another server speaking the Bot API (a self-hosted
  `telegram-bot-api`), if you run one.

### Not run against Telegram

The Telegram channel was **written from the Bot API's documentation and tested only
against a fake of that API** (`tests/test_telegram.py`). Nobody has run it against
Telegram itself yet. The calls it makes are `getUpdates`, `sendMessage`, `sendPhoto`,
`sendVideo`, `sendDocument`, `sendVoice`, `getFile`, `sendChatAction`, `answerCallbackQuery`,
`editMessageReplyMarkup` and `setMessageReaction`. Expect small surprises on first use
(a field named differently, a limit), and please report them. The security rule above
(who can talk to it) does not depend on any of that: it is checked on every update
before anything else looks at it.

## Settings

| Variable | Default | Purpose |
|---|---|---|
| `WAHA_URL`, `WAHA_API_KEY`, `WAHA_SESSION` | unset, unset, `default` | The WAHA gateway linked to your number (`compose/waha.yml` sets the URL). |
| `WHATSAPP_CHAT_ID` | unset | Your number as `<digits>@c.us`: the one chat the agent talks in. WhatsApp is on with this and WAHA. |
| `AGENT_WAHA_SESSION`, `AGENT_WAHA_URL`, `AGENT_WAHA_API_KEY` | unset | A session linked to a number of the agent's own; URL and key default to `WAHA_*`. |
| `WHATSAPP_MARKER` | `🤖` | What the agent's WhatsApp messages start with. |
| `WHATSAPP_POLL_SECONDS` | `5` | How often the chat is read. |
| `WHATSAPP_READABLE_CHATS` | empty | Groups and communities the agent may sum up on request. |
| `TELEGRAM_BOT_TOKEN` | unset | The bot's token from @BotFather. |
| `TELEGRAM_CHAT_IDS` | empty | The private chats that may talk to the bot. Telegram is on with both. |
| `TELEGRAM_API_URL` | `https://api.telegram.org` | Another Bot API server. |
| `CHAT_VOTE_GRACE_SECONDS` | `5` | How long a one-tap answer can still be changed. |
| `MAIN_CHANNELS` | empty | The [main chats](#main-chats); empty: the first chat set up. The app's choice wins. |
| `WHISPER_MODEL`, `WHISPER_LANGUAGES` | empty, `LANGUAGE` | Voice messages transcribed on this machine (`voice` extra); the languages you speak in them. |
| `ELEVENLABS_API_KEY` | unset | Voice messages answered by a voice note (ElevenLabs); needs `WHISPER_MODEL`. |
| `ELEVENLABS_VOICE_ID`, `ELEVENLABS_MODEL` | Sarah (`EXAVITQu4vr4xnSDxMaL`), `eleven_flash_v2_5` | The voice and the model. |
| `ELEVENLABS_MAX_CHARS` | `400` | A longer spoken part goes in writing instead. |

## Adding another app

A channel is a class with the methods of `ChatChannel` (`src/lineup_agent/chat.py`):
receive the user's messages with their files and the message they reply to, send text
and files, send a choice and report what is ticked, and optionally show typing and
marks. `chat_session.py` does the rest for every channel (the agent, what waits for a
go, votes, plans). Build yours in `main.build_channels`; `whatsapp.py` and `telegram.py`
are the two examples, and `tests/test_chat_session.py` shows a channel in twenty lines.
The one rule a channel must keep: only the user reaches the handler.
