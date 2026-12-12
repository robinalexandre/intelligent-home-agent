# Everything Lineup can do

Everything Lineup can do for you, one line each, sorted by category. **Built in** works
from the start; **Optional** stays off until you turn it on, and says what it needs.
Whatever you turn on, the same [rules](../README.md#security-model) protect you: the
assistant never acts on what it reads in an email or a web page without asking you, and
you see everything before it happens.

## It gets to know you

<!-- category: learns -->

Over time it learns how you live and work, does more before you ask and asks you less: a thought each morning, habits it checks against what you really did, ideas, small jobs it offers to do by itself once you keep saying yes, a portrait of you that you read and adopt or drop. All of it stays on your computer.

- **A night to think it over**: each night it goes back over your day and keeps one thought for the morning: a link with an older day, a hunch, a question, a suggestion; sometimes a fact worth remembering, kept only if you say yes. _Optional: turned on in the settings._ [More](dreams.md) <!-- hub: dreams -->
- **It learns your habits**: each night it guesses what you will ask the next day, then checks against what you really did; the kinds of guesses that come true are kept, the others dropped. _Optional: the night thoughts above._ [More](foresight.md#guesses-checked) <!-- hub: foresight -->
- **Ready before you ask**: once its guesses have proved right often enough, the morning briefing gets ready what you usually need (the weather for your afternoon outing) and offers it in one line; a guess never makes it act. _Optional: the habits above._ [More](foresight.md#silent-until-they-prove-right)
- **An idea some mornings**: a task it could run for you, a habit it could take over, a link between two of your projects, asked as a question; nothing starts before you say so. _Optional: the habits above._ [More](foresight.md#ideas) <!-- tools: foresight -->
- **Your portrait**: once a week it writes how it sees you (how you work, how you decide, what matters to you now, your rhythms); you read it whole, then adopt it or drop it, and it only uses it once adopted. _Optional: the habits above._ [More](foresight.md#the-portrait) <!-- tools: foresight -->
- **"How well do you know me?"**: it tells you how many of its recent guesses came true. _Optional: the habits above._ [More](foresight.md#guesses-checked) <!-- tools: foresight -->
- **It asks you less and less**: once you have approved the same small job a few times (an email filed in the same folder, a flag, a reminder ticked in the same list), it asks once whether to do it by itself from now on; you can also ask for that yourself. Only small jobs you can undo, that send nothing out. _Optional: turned on, mail or Apple Reminders, a chat._ [More](standing-approvals.md) <!-- tools: standing_approvals; hub: autonomy -->
- **Taken back any time**: "what do you do without asking me?" lists them with how often each ran; one sentence, or a tap in the app, takes one back. _Optional: the above._ [More](standing-approvals.md#how-a-rule-is-made) <!-- hub: autonomy -->
- **What it read still needs your yes**: such a permission covers its exact folder or list and nothing else; whatever an email or a page might push it to do still waits for you. _Built in._ [More](standing-approvals.md#where-a-rule-applies)
- **What it knows of you, on one screen**: in the app, the portrait line by line, the facts it remembers with the day each was kept, the ones a night would keep and how well its guesses do; adopt, reword or forget each line with a tap. _Optional: the memory or the portrait above._ [More](hub-api.md#21-portrait) <!-- hub: portrait -->
- **Its nights, in the app**: last night's thought and the nights before; say whether a thought or an idea was useful, which only steers the next nights, or turn it into a reminder you save; a fact it would keep goes to its memory only on your tap, and nothing needs an answer. _Optional: the night thoughts above._ [More](hub-api.md#22-dreams) <!-- hub: dreams -->
- **What it learns stays yours**: kept in files on your own computer, never used to train an AI; the portrait is yours to read, adopt or drop, the memory a text file you can edit. _Built in._ [More](foresight.md)
- **Topics it never raises**: name the subjects it must leave alone; the night, its ideas, the meals' advice and every reply stay off them until you bring them up. _Optional: set in the night dreams' settings._ [More](dreams.md#rules) <!-- hub: dreams -->

## It remembers, and you see it all

<!-- category: memory -->

It remembers what you tell it, keeps track of your past conversations and searches your own notes before it says it doesn't know. Everything it knows sits in files you can read and tidy, and in the app as a map.

- **It remembers what you tell it**: "remember that my sister's birthday is in May", one dated line in a plain text file you can read, change or clear; "forget…" takes it out. _Built in._ [More](memory.md#facts-memorymd) <!-- tools: memory -->
- **Things that hold for a while**: a guest this week, a trip, a temporary address: it stops using the fact after its last day. _Built in._ [More](memory.md#facts-memorymd) <!-- tools: memory -->
- **Nothing planted behind your back**: an email or a web page can never make it remember or forget something; after reading one, it shows you the exact words and waits for your yes. Passwords and keys are refused. _Built in._ [More](memory.md#facts-memorymd) <!-- tools: memory -->
- **How it did things that worked**: the steps of a job that went well, found again next time instead of searching again. _Built in._ [More](memory.md#procedures-proceduresmd) <!-- tools: procedures -->
- **Past conversations**: a journal of what you asked and what it answered, searched and read back by day. _Built in._ [More](memory.md#past-conversations) <!-- tools: past_conversations -->
- **Alerts you turned down**: an alert you don't want any more stays quiet until you bring it back. _Built in._ [More](memory.md#alerts-you-turned-down) <!-- tools: turned_down -->
- **Your own notes**: your notes searched by words, by meaning and by the links between them before it says it doesn't know; the meaning is worked out on your own machine, nothing sent away. The notes are kept on your server with their history; a Git repository is optional. _Optional: the knowledge base, on by default._ [More](knowledge.md) <!-- tools: knowledge; hub: kb -->
- **Everything it knows, as a map**: your notes and what it remembers about you drawn as a map in the app, with each note's links and look-alikes, a list and a search. _Optional: the knowledge base._ [More](hub.md#the-knowledge-base) <!-- hub: kb -->
- **What it remembers, filed by subject**: each fact and each procedure becomes a note on the map, filed under one to three subjects beside your own notes. _Optional: the knowledge base, on by default with it._ [More](memory-notes.md) <!-- tools: memory_notes; hub: memory_notes -->
- **Work and home kept apart**: notes placed in the Pro or Perso space by their subjects, so a computer that asks for one space never gets a note of the other. _Optional: the knowledge base and the app._ [More](hub.md#pro-and-perso)
- **Lessons into your notes**: what the nightly review learnt becomes notes of your knowledge base. _Optional: the nightly review and the curation extra._ [More](review.md#lessons-for-your-knowledge-base-optional)
- **Your documents too**: your drives and the files you send it are read and searched by what they say (see Files & drives). _Optional: a drive._ [More](drives.md#search-inside-the-files)
- **Kept where you choose**: the memory in files on your computer or in a private GitHub repository of yours, one change at a time, a local copy when GitHub is down. _Optional: a GitHub token for the repository._ [More](memory.md#where-the-two-files-live-memory_store) <!-- tools: memory -->
- **Encrypted repositories**: memory, notes and tasks read and written in a repository encrypted with git-crypt. _Optional: the repository's key._ [More](memory.md#optional-a-repository-encrypted-with-git-crypt)

## Talk to it

<!-- category: talk -->

A chat in the app, Siri, WhatsApp, Telegram, Home Assistant Assist, Google Home and Alexa, voice notes understood and answered aloud, push notifications, a morning briefing, your own client.

- **Questions in plain words**: ask anything and follow up on the answer; replies are written to be spoken, shown as a notification or read in a chat. _Built in._ [More](setup.md#5-talking-to-it)
- **English, French, Spanish and Chinese**: the assistant answers in your language, and the apps and the words its code writes itself (notifications, briefings, buttons, the setup page) speak all four. _Built in._ [More](settings.md)
- **What can you do?**: it lists what it can really do right now, from the tools you turned on, and what runs by itself. _Built in._ [More](setup.md#6-check-update-back-up) <!-- tools: capabilities -->
- **Morning briefing and evening recap**: the first appointment and when to leave, emails waiting for an answer, pull requests to review, reminders, the weather and outdoor windows, the night's thought; the sections are yours to pick. _Built in._ [More](tasks.md#the-briefing-and-the-recap-by-themselves)
- **Siri and Shortcuts**: ask from an iPhone, a HomePod, a Mac or CarPlay; Siri keeps listening after each reply until you say "no thanks", and a Mac builds the Shortcuts for you. _Optional: the agent reachable from your phone._ [More](siri-shortcut.md)
- **Ready-made Shortcuts**: the briefing when your alarm is stopped, one Shortcut per question you ask often, a "leaving home" check. _Optional: Siri Shortcuts and a Mac to build them._ [More](siri-shortcut.md#ready-made-shortcuts-macos)
- **Home Assistant Assist**: talk to it from voice satellites, the companion app on Android and watches. _Optional: Home Assistant._ [More](integrations.md#home-assistant-assist)
- **The briefing on a speaker**: a Home Assistant automation speaks the briefing on any speaker, at a time, when the alarm goes off or when someone comes home. _Optional: Home Assistant._ [More](integrations.md#briefing-on-a-speaker-from-home-assistant)
- **Google Home and Alexa**: the briefing through a Home Assistant routine; free questions need a skill of your own. _Optional: Home Assistant and a routine._ [More](integrations.md#google-home--google-assistant)
- **A chat in WhatsApp**: write to it, send files and voice messages, approve what it proposes with a tap; its briefings and alerts arrive there, in your "message yourself" chat or on a number of its own. _Optional: a WAHA gateway you run (an unofficial WhatsApp client)._ [More](chat.md#whatsapp) <!-- hub: whatsapp -->
- **A chat in Telegram**: the same conversation with a bot of your own, for one person or several, each with their own conversation. _Optional: a Telegram bot._ [More](chat.md#telegram) <!-- hub: telegram -->
- **One-tap approvals**: what waits for your go arrives as a poll you tick; "yes", "yes except 2" or a thumbs-up on its message work too. _Built in._ [More](chat.md#what-works-the-same-in-both) <!-- tools: proposals -->
- **Questions as a choice**: when it needs your pick it offers a few answers to tap, with a few seconds to change your mind. _Optional: a chat._ [More](chat.md#what-works-the-same-in-both) <!-- tools: proposals -->
- **News while it works**: it shows it is typing, says a short line now and then on a long request, and tells you when one is still running. _Optional: a chat._ [More](chat.md#what-works-the-same-in-both)
- **Voice messages understood**: talk instead of typing; your voice is turned into text at home and never leaves it. _Optional: the voice extra (a local Whisper model)._ [More](chat.md) <!-- hub: voice_messages -->
- **Spoken replies**: a voice message gets a voice note back. _Optional: voice messages understood and an ElevenLabs key._ [More](chat.md#voice-replies) <!-- hub: voice_replies -->
- **Your other WhatsApp chats**: reads the chats you listed on demand (a family group, a club) and marks them read when you ask. _Optional: the WhatsApp chat above._ [More](chat.md) <!-- tools: whatsapp_chats -->
- **Chats that survive a restart**: a chat's conversation, what waits for your go and the files you exchanged are kept across restarts, then forgotten. _Built in._ [More](memory.md#a-chat-across-restarts)
- **Replies sent to your chat**: a question asked by voice or a briefing can land in your chat instead, to answer later in writing. _Optional: a chat._ [More](chat.md#what-works-the-same-in-both)
- **Main chats**: where it writes to you by itself and asks its own questions, the app, WhatsApp or Telegram, several at once if you like, chosen in the app's settings; a question asked in each is answered once, wherever you answer first. _Optional: two chats or more._ [More](chat.md#main-chats)
- **Push notifications**: briefings, task reports and alerts on any phone or desktop. _Optional: an ntfy topic._ [More](integrations.md#phone-and-desktop-notifications-ntfy) <!-- hub: ntfy -->
- **Your own programs**: a web address that a script, Home Assistant or a timer can call to ask a question, get the briefing, send a file or fetch the latest reports. _Built in (an HTTP API)._ [More](integrations.md)
- **A chat in the app**: write or talk to the assistant right in the Lineup app, on the iPhone, the Mac or the web, no messaging app needed; what it proposes comes as a card you tick, and only your tap approves it; its name at the top opens its card, what it knows and does by itself, with a dot when something waits for you. _Optional: the Lineup app connected (on with it by default)._ [More](chat.md#the-lineup-app) <!-- hub: chat -->

## The Lineup app

<!-- category: app -->

iPhone, Mac and the web: Today, reminders, handoffs, the assistant's tasks, Pro and Perso spaces, widgets, Live Activities, Shortcuts, search, notifications, a demo with no server, in English, French, Spanish and Simplified Chinese.

- **Connecting the app**: tap the link the assistant sends you, type a code or scan a QR code; each phone or computer gets its own key, which you can take back. _Optional: the hub on, the agent reachable over HTTPS._ [More](hub.md#pairing-the-first-device) <!-- tools: hub_pairing -->
- **Your devices**: which device paired which, another device paired from one already paired, a device revoked with those it paired. _Optional: the hub._ [More](hub.md#pairing-the-first-device)
- **Today**: one screen with what matters now, sections you reorder, a sentence that sums up the day. _Optional: the hub._ [More](hub.md#today-the-overview)
- **Pro and Perso spaces**: work and home kept apart by rules you set; a Focus filter shows only one. _Optional: the hub._ [More](hub.md#pro-and-perso)
- **Confidential work off the lock screen**: name your work's hosts, repositories and computers; a PR, a run, a note or a reply that names one is Pro, and its text never travels in a notification. _Optional: the hub._ [More](hub.md#pro-and-perso)
- **Reminders in the app**: added, edited, snoozed, closed, restored and deleted, never overwriting a change made on a computer. _Optional: a notes repository._ [More](hub.md#the-notes) <!-- hub: reminders -->
- **Handoff notes in the app**: written, edited, answered, closed and restored; a run that came back asking is answered from the phone. _Optional: a notes repository._ [More](hub.md#the-notes) <!-- hub: handoffs -->
- **The assistant's tasks**: what it will run, skipped, cancelled or moved between Pro and Perso; the tasks of your other assistants beside them. _Optional: a notes repository._ [More](hub.md#the-notes) <!-- hub: tasks -->
- **Requests to the assistant**: hand something to the assistant from the app; it answers in your chat. _Optional: the hub and a chat._ [More](hub.md#handing-things-to-the-assistant) <!-- hub: requests -->
- **Hand it to a coding job**: a handoff note, a pull request, a failed run or a session turned into a job's brief (fix, review, diagnose, continue), its answers back under the note. _Optional: the hub and coding jobs._ [More](hub.md#handing-things-to-the-assistant) <!-- hub: jobs -->
- **The assistant's switches**: follow-ups waiting, the sentinel's rules and the devices it knows, your standing approvals, from the app. _Optional: the hub and those features._ [More](hub.md#the-agents-own-switches)
- **Notifications**: a push when something needs you, with actions on it (done, snooze, merge, reply); categories, badge and hidden titles chosen per device. _Optional: the hub; pushes go through the published app's free relay, or your own Apple key._ [More](hub.md#push-notifications) <!-- hub: push -->
- **Widgets, controls and Live Activities**: what needs you, reminders, meals and the workout on the Home and Lock Screen; a workout and timers in the Dynamic Island. _Optional: the native app._ [More](hub.md)
- **"Ask Lineup" with Siri**: "Hey Siri, ask Lineup", then your request: Siri says the reply and the exchange lands in the app's chat, with no Shortcut to build; what it proposes is never approved by voice. _Optional: the native app and the app's chat._ [More](siri-shortcut.md)
- **Shortcuts, Spotlight and quick actions**: complete or snooze a reminder, log a meal, start a workout or a timer from Siri, Spotlight or the Home Screen. _Optional: the native app._ [More](hub.md)
- **Search and the Mac palette**: one search over everything the hub serves; on the Mac, a palette, a menu bar extra and a global shortcut. _Optional: the native app._ [More](hub.md)
- **Pro lock**: the Pro space behind Face ID or Touch ID. _Optional: the native app._ [More](hub.md#pro-and-perso)
- **Works offline**: what you write without a connection waits in an outbox and leaves when the hub answers; the data screen shows how fresh each source is. _Optional: the native app._ [More](hub.md)
- **Light, dark and your density**: the system's look or your own, denser lists on the Mac. _Optional: the native app._ [More](hub.md)
- **Try without a hub**: a demo on sample data, every feature shown, no server needed. _Optional: the native app._ [More](../README.md#the-native-lineup-app)
- **Lineup on the web**: the same screens in a browser, installable as a web app, served by your agent. _Optional: the hub, HTTPS._ [More](lineup-web.md)
- **Links that open in the app**: the links the assistant sends open the right screen, through your own domain for a build you sign, or lineup-agent.tech once the app is published. _Optional: the hub._ [More](hub.md#universal-links)
- **Features switched from the app**: Settings › Features lists everything the server can do, by category, with a search; it turns any feature on or off for every device, its data kept, and sets it up there: a key, a token or an address in its Configure sheet, tested before it is saved, secrets kept on the server only. _Optional: the hub._ [More](hub.md#turning-features-off-and-on-from-the-app)

## Mail & calendar

<!-- category: mail -->

Any IMAP mailbox read, searched, drafted and filed, a draft sent only on your tap on it, CalDAV calendars, birthdays, follow-ups, parcels, when to leave.

- **Mail read and searched**: recent emails, a search, a whole message, several accounts; folders opened read-only and nothing marked read. _Optional: an IMAP mailbox with an app password._ [More](mail-calendar.md#mail) <!-- tools: mail -->
- **Drafts, flags and filing**: email drafts written and edited, flags, new folders, messages moved, even to another account; it never deletes an email, and never sends one by itself. _Optional: write access turned on for that mailbox._ [More](mail-calendar.md#mail) <!-- tools: mail -->
- **Sent on your tap, never by itself**: ask it to send an email and it shows you the draft whole (from, to, cc, bcc, subject, text, files); it leaves only when you tap Send on that exact email, one tap per email, with a few seconds to cancel; a draft changed after your tap is not sent, an hourly limit applies, and every send is listed in the app. Never under a standing approval, never on a "yes" in words. _Optional: sending turned on for that mailbox, and its SMTP server._ [More](mail-calendar.md#sending-an-email) <!-- tools: mail_send; hub: mail_send -->
- **Every provider's quirks**: Gmail's labels and All Mail, folder names in six languages, special folders found by themselves. _Optional: an IMAP mailbox._ [More](mail-calendar.md#what-differs-between-providers-and-how-it-is-handled) <!-- tools: mail -->
- **Follow-ups**: when nobody answered an email you sent, it asks in the chat and drafts the reminder on your tap. _Optional: a mailbox with write access and a chat._ [More](mail-calendar.md#follow-ups) <!-- hub: followups -->
- **New mail as it arrives**: your mail server tells it the moment an email lands, and only what matters reaches you, within a minute; anything it suggests waits for your yes, and nothing is said when nothing matters. _Optional: a mailbox and a chat or ntfy (on by default)._ [More](mail-calendar.md#new-mail-as-it-arrives) <!-- hub: mail_realtime -->
- **Folder suggestions**: when you read an email, it proposes the folder where you keep that sender's emails, or a new one next to similar ones; it moves only on your tap, and a sender you dismiss is left alone for a month. _Optional: a mailbox with write access (on by default)._ [More](mail-calendar.md#folder-suggestions) <!-- hub: mail_folders -->
- **What it does to your mail by itself**: a Mails screen lists your filing and flag rules ("emails from Sam are filed in Tenants/Sam"), pauses or deletes one, and shows what they did in the last 30 days with an Undo; accept the same folder for a sender twice and it offers that sender's rule. _Optional: standing approvals and a mailbox with write access._ [More](standing-approvals.md#the-mails-screen) <!-- hub: mail_automations -->
- **Calendar**: your day and your week across calendars, and new events when you allow it. _Optional: a CalDAV calendar (iCloud, Fastmail, Nextcloud…)._ [More](mail-calendar.md#calendar) <!-- tools: calendar -->
- **Every account in one list**: an Accounts screen adds iCloud, Google, Outlook / Microsoft 365, Fastmail or any IMAP host, ticks what to use (mail, calendars, birthdays), pauses or removes one, with no restart; Google and Microsoft sign in with OAuth, Gmail and Outlook mail with XOAUTH2. _Optional: the hub, and for Google or Microsoft the server owner's OAuth client._ [More](accounts.md) <!-- tools: calendar_google, calendar_microsoft ; hub: accounts -->
- **Contacts' birthdays**: birthdays in the agenda and the briefing. _Optional: CardDAV contacts, same login._ [More](mail-calendar.md#contacts-birthdays) <!-- tools: contacts -->
- **When to leave**: the driving time to an appointment and when to set off, with a margin, from OpenStreetMap. _Built in._ [More](mail-calendar.md) <!-- tools: travel -->
- **Parcels**: deliveries noted from shipping emails and listed until they arrive. _Optional: a mailbox._ [More](mail-calendar.md) <!-- tools: deliveries -->
- **Already done?**: before proposing a write it looks at what you already did: the appointment in any calendar, the email already sent or drafted, the reminder already there, the document already filed. _Built in._ [More](mail-calendar.md#what-you-already-did) <!-- tools: likeness -->

## Files & drives

<!-- category: files -->

Google Drive, iCloud Drive, OneDrive, Dropbox, your NAS, S3 and many more through rclone, searched by name and content; PDFs written, forms filled, drawings and generated pictures.

- **Google Drive and Google Photos**: your Drive browsed, searched, read and filed; Google Photos for what you add. _Optional: a browser login once._ [More](drives.md#which-services) <!-- tools: drives; hub: drives -->
- **iCloud Drive**: the same on Apple's drive, its login renewed in one command when Apple asks. _Optional: your Apple account's password and code once._ [More](drives.md#password-and-code-icloud-drive) <!-- tools: drives -->
- **OneDrive and SharePoint**: personal, business and SharePoint libraries. _Optional: a browser login once._ [More](drives.md#which-services) <!-- tools: drives -->
- **Dropbox, Box, MEGA, pCloud, Proton Drive and more**: Yandex Disk, Jottacloud, HiDrive, Koofr, Zoho WorkDrive, put.io and the other services rclone speaks. _Optional: a login to the service._ [More](drives.md#which-services) <!-- tools: drives -->
- **Your NAS or your own server**: the shared folders of a NAS at home, Nextcloud, ownCloud, Seafile. _Optional: its address and a password or key (WebDAV, SMB, SFTP or FTP)._ [More](drives.md#password-or-key) <!-- tools: drives -->
- **Object storage**: Amazon S3 and compatibles (Cloudflare R2, MinIO, Wasabi, Scaleway, DigitalOcean Spaces), Backblaze B2, Google Cloud Storage, Azure Blob Storage. _Optional: an access key._ [More](drives.md#which-services) <!-- tools: drives -->
- **Search by name and by content**: a file found by its name or by the words inside it, kept in a fresh index; what changed lately; a folder's size. _Optional: a drive._ [More](drives.md#search-inside-the-files) <!-- tools: drives -->
- **Scanned papers read**: a scanned letter or bill on a drive read by the AI, a few an hour, so you can find it by what it says. _Optional: a drive and Anthropic's API._ [More](drives.md#search-inside-the-files)
- **Read and filed, never overwritten**: files read, copied, moved, renamed into folders it creates; nothing is ever replaced. _Optional: a drive._ [More](drives.md#what-the-agent-does) <!-- tools: drives -->
- **A safety copy of what it deletes**: a deletion needs your own message and keeps a copy for 30 days, which you can list, put back or empty. _Optional: a drive._ [More](drives.md#what-the-agent-does) <!-- tools: drive_trash -->
- **Only the folders you share**: a drive limited to some folders, joined with another, encrypted, or read-only. _Optional: a drive._ [More](drives.md#sharing-only-some-folders-and-other-wrappers)
- **Mail and drives together**: a drive's file attached to an email draft, an email's document filed into a drive. _Optional: a drive and a mailbox with write access._ [More](drives.md#what-the-agent-does) <!-- tools: drives -->
- **Files you send**: PDFs, photos, text, Word, Excel, PowerPoint, OpenDocument and iWork files read in the conversation. _Built in._ [More](documents.md)
- **PDFs written**: a letter, a summary or a table as a PDF, handed to you and kept to send again. _Built in (with Docker)._ [More](documents.md) <!-- tools: documents -->
- **Forms filled, pages taken out, PDFs merged**: a PDF form filled in, pages extracted, several PDFs put together. _Built in (with Docker)._ [More](documents.md#pages) <!-- tools: pdf_forms, pdf_pages -->
- **Diagrams, drawings and animations**: a plan or a diagram drawn, an animation as a video or a GIF. _Built in (with Docker)._ [More](documents.md) <!-- tools: illustrations -->
- **Pictures and clips made for you**: drawn by an AI from what you describe. _Optional: a Google or OpenAI key._ [More](documents.md) <!-- tools: generation; hub: pictures -->
- **Sums and tables worked out**: the calculation runs in a sealed box at the AI's provider, never on your computer. _Optional: Anthropic's API._ [More](documents.md) <!-- tools: code_runner -->

## Home & devices

<!-- category: home -->

Two ways, alone or together: Hue, Nuki, Netatmo, PetKit, Devialet, Google TV, Apple TV, Aqara and RTSP cameras, your router, each driven directly with no hub to install, or whatever your Home Assistant controls; a check when you leave, and a sentinel that alerts and never acts.

- **Philips Hue**: lights and scenes, without Home Assistant. _Optional: a Hue bridge._ [More](home-devices.md#philips-hue) <!-- tools: hue; hub: home_devices -->
- **Devialet speaker**: volume, play, pause, next, an input chosen, what is playing. _Optional: a Devialet Phantom._ [More](home-devices.md#devialet-phantom) <!-- tools: devialet; hub: home_devices -->
- **Google TV and Android TV**: on, off, apps, live channels, and "play the latest episode of that series" found on screen. _Optional: a Google TV or Android TV device, paired once._ [More](home-devices.md#google-tv--android-tv) <!-- tools: android_tv, tv_navigator, adb; hub: home_devices -->
- **Apple TV and HomePods**: what is playing, play, pause, volume. _Optional: an Apple TV or a HomePod, paired once._ [More](home-devices.md#apple-tv-and-homepods) <!-- tools: apple_media; hub: home_devices -->
- **Smart lock**: the Nuki lock's state and log, locked on request. _Optional: a Nuki lock._ [More](home-devices.md#nuki-smart-lock) <!-- tools: nuki; hub: home_devices -->
- **A door opens with proof**: the six digits of your authenticator app or letters of a secret phrase, never the model's word. _Optional: a lock and unlock codes set up._ [More](home-devices.md#unlock-codes) <!-- tools: unlock_codes -->
- **Netatmo**: the cameras' state and who they recognise at home, the weather station and the thermostat's measures; monitoring turned off only on your yes. _Optional: a Netatmo account._ [More](home-devices.md#netatmo-cameras-weather-station-thermostat) <!-- tools: netatmo; hub: home_devices -->
- **A picture from the cameras now**: "what's happening in the garden?" gets a fresh picture and a line describing it. _Optional: a Netatmo camera or almost any security camera (RTSP)._ [More](home-devices.md#cameras) <!-- tools: cameras; hub: cameras -->
- **An Aqara camera woken and turned**: woken for the picture, turned towards what you ask, put back to sleep. _Optional: an Aqara camera (an unofficial API)._ [More](home-devices.md#an-aqara-camera-woken-and-turned-unofficial) <!-- tools: aqara -->
- **A camera event kept**: the picture or the short clip a camera recorded of an event, kept and sent to you. _Optional: Netatmo cameras._ [More](home-devices.md#cameras) <!-- tools: cameras -->
- **Pet feeder and litter box**: their state, a meal now, a cleaning now, and a push when food or litter runs low. _Optional: PetKit devices._ [More](home-devices.md#petkit-feeder-and-litter-box) <!-- tools: petkit; hub: home_devices -->
- **Who is home**: the devices on your network and whose phone is there, read-only. _Optional: a supported router (an Orange Livebox so far)._ [More](home-devices.md#router) <!-- tools: router, livebox; hub: router -->
- **Home Assistant, the other way**: whatever your Home Assistant controls, found, read and driven through services, instead of the direct devices or beside them (each device under one of the two); locks, alarms and covers need your yes in a later message. _Optional: Home Assistant._ [More](home-devices.md#2-home-assistant) <!-- tools: home_assistant; hub: home_assistant -->
- **The home reached from anywhere**: even when Lineup runs on a server far away, it reaches your devices at home through a Tailscale subnet router there (an Apple TV, a Raspberry Pi). _Optional: Tailscale or a VPN._ [More](home-devices.md#reaching-the-home-network) <!-- tools: tunnel -->
- **Leaving home**: what is still unlocked, on or playing when you leave, fixed on your yes; a light you had it turn on lately, for the cat or to look lived in, is left alone. _Optional: a device above or Home Assistant, and a phone automation._ [More](home-devices.md#leaving-home) <!-- hub: departure_check -->
- **Leaving home, by itself**: the same check when the app leaves your home zone or your phone leaves the Wi-Fi. _Optional: the location feature or the router._ [More](home-devices.md#leaving-home) <!-- hub: leaving_home, leaving_home_wifi -->
- **The sentinel**: a new device on the network, motion while you are away with the picture and a line describing it, low batteries, devices offline; it alerts and never acts. _Optional: turned on, a router, Netatmo or Nuki, and a chat or push; motion while away also needs Lineup's location, the Wi-Fi departure watch or a Home Assistant presence._ [More](home-devices.md#the-sentinel) <!-- hub: sentinel -->
- **The sentinel from the chat**: "what does the sentinel watch?", a rule turned off or on, a device marked as known. _Optional: the sentinel._ [More](home-devices.md#the-sentinel)

## Car

<!-- category: car -->

Its state and position, locked or warmed up on your yes, unlocked only with proof, and what you left open (an Audi so far).

- **The car's state**: locked or not, doors and windows, fuel or charge, range, mileage, service due; an old report is said as such, and the car can be woken for a fresh one. _Optional: a supported car (an Audi so far, through an unofficial API)._ [More](home-devices.md#car) <!-- tools: car, audi; hub: car -->
- **Where it is parked**: the car's last position. _Optional: a supported car._ [More](home-devices.md#car) <!-- tools: car -->
- **Lock and heating**: lock it, warm it up before you leave. _Optional: a supported car and its PIN._ [More](home-devices.md#car) <!-- tools: car -->
- **Unlock with proof**: the car opens only with a code from your authenticator app or letters of your secret phrase. _Optional: a supported car and unlock codes._ [More](home-devices.md#car) <!-- tools: car, unlock_codes -->
- **Leaving the car**: what is left unlocked or open when your phone lets go of the car, without mistaking a switch to CarPlay for leaving. _Optional: a supported car and phone automations._ [More](siri-shortcut.md#leaving-the-car)

## Places & travel

<!-- category: places -->

Where you are and where you were, tasks when you arrive or leave, travel time, a home that moves, Find My.

- **Where am I?**: your position, "where is my phone?", in words when you want street names. _Optional: the location feature and Lineup on your phone._ [More](location.md) <!-- tools: location, place_names; hub: location, place_names -->
- **Where was I?**: the days you choose kept as stays and moves, short trips too with regular tracking, "where was I yesterday around 3 pm?", behind Face ID in the app and a passkey on the web. _Optional: the location feature._ [More](location.md) <!-- tools: location -->
- **Lost phone**: with regular tracking, a word from the assistant when the phone goes quiet for hours, with its last position and battery. _Optional: the location feature and Lineup on your phone._ [More](location.md#a-lost-phone)
- **Places and tasks on arrival**: your places (home, spots in season, those you name) and a task that runs when you arrive or leave. _Optional: the location feature, and tasks kept in GitHub to edit them in the app._ [More](location.md#tasks-on-arrival-or-departure)
- **Travel time**: how long the drive from home takes, from OpenStreetMap, no account needed. _Built in._ [More](mail-calendar.md) <!-- tools: travel -->
- **A home that moves**: your next homes with their dates; the weather, activities and alerts follow you. _Optional: your next homes in the settings._ [More](outdoor.md#ridexp-optional)
- **Find My**: your devices and, on request, your family's, with a map link; a sound played on a lost one; its login kept alive. _Optional: an iCloud login._ [More](apple.md) <!-- tools: find_my; hub: icloud -->

## Weather & outdoors

<!-- category: outdoors -->

Weather anywhere, wind per spot, surf per beach, dry windows for a ride or a hike, the wind measured now, tides, and a message when a good window is coming.

- **Weather**: at home or anywhere, today and the days ahead, from Open-Meteo with no key. _Built in._ [More](outdoor.md) <!-- tools: weather -->
- **Wind sports per spot**: wingfoil, kitesurf, windsurf and sailing, the wind per spot and per hour. _Optional: your spots._ [More](outdoor.md#activities) <!-- tools: weather, outdoor; hub: outdoor -->
- **Surf per beach**: waves, period and wind per beach, and the tides. _Optional: your beaches._ [More](outdoor.md#spots) <!-- tools: surf; hub: outdoor -->
- **Land and mountain**: a dry window for cycling, running, hiking, climbing or golf; snow and UV for skiing. _Optional: your activities._ [More](outdoor.md#activities) <!-- tools: outdoor; hub: outdoor -->
- **Spots in season**: a spot watched only in its months. _Optional: your spots._ [More](outdoor.md#spots)
- **Wind measured now**: Pioupiou beacons, airport reports worldwide, official stations in France. _Optional: a spot, a free id for Météo-France._ [More](outdoor.md#wind-measured-now) <!-- tools: live_wind -->
- **Alerts for a good window**: a message when the conditions you like are coming, once a day at most, quiet hours kept. _Optional: a chat or push._ [More](outdoor.md#alerts)
- **"Tell me when it actually blows"**: the measured wind checked every ten minutes until it does. _Optional: a measured-wind source and a chat or push._ [More](outdoor.md#alerts)
- **RideXP forecasts and tides**: the spots' wind, waves and harbour tide tables from RideXP instead of Open-Meteo. _Optional: turned on in the settings._ [More](outdoor.md#ridexp-optional) <!-- tools: ridexp -->

## Food & health

<!-- category: health -->

A food journal from a photo, workout programmes and their runner, recipes with timers, Withings weight, sleep, heart and sport, all kept on your server.

- **Food journal**: meals noted with a photo or a few words, or told in the chat, estimated by the model, with the day's totals against your targets and a word on its balance. _Optional: turned on in Features (off by default), and a model that reads pictures._ [More](meals.md) <!-- tools: meals; hub: meals -->
- **Estimates you can correct**: your own figures win; ask again for an estimate or for advice, which may point to one of your recipes. _Optional: the meals feature._ [More](meals.md#estimates-and-advice) <!-- tools: meals -->
- **A recipe as a meal**: the portions you ate of a recipe noted in one tap, estimated from its ingredients. _Optional: the meals and guides features._ [More](meals.md)
- **A push when the day is estimated**: the count, the protein and the advice's headline, on the devices that ask for it. _Optional: the meals feature and notifications._ [More](meals.md#estimates-and-advice)
- **Workout programmes**: programmes the assistant writes, followed in the app; your sessions read back so the next ones progress. _Optional: the guides feature._ [More](guides.md) <!-- tools: guides; hub: guides -->
- **The workout runner and its review**: the session played exercise by exercise, then what was done and how it felt, round by round; the history by day and week. _Optional: the guides feature._ [More](guides.md#workout-history)
- **Sessions told in the chat**: "I did session A at 7, all rounds" is logged, never twice. _Optional: the guides feature._ [More](guides.md#what-the-assistant-does-with-it) <!-- tools: guides -->
- **Recipes and step-by-step guides**: ingredients ticked off, then steps one at a time with timers; edited in the app, a deleted one restored within 30 days. _Optional: the guides feature._ [More](guides.md#kinds-of-guides) <!-- tools: guides -->
- **Timers**: several at once with one-tap durations, in the app, the Dynamic Island and the Now bar. _Optional: the guides feature._ [More](guides.md#kinds-of-guides)
- **Exercise pictures**: photos of each exercise from a public-domain bank. _Optional: exercise photos turned on._ [More](documents.md) <!-- tools: illustrations -->
- **The week's sport**: Withings activities and the sessions logged in the app, merged with totals by day and by sport. _Optional: Withings or the guides feature._ [More](health.md#workouts) <!-- tools: workouts; hub: workouts -->
- **Goals and the Activity view**: a few long-term goals (sessions, steps, active minutes, a weight you choose) with a progress ring each, and this week's days at a glance; the briefing says a word only when one is behind or reached. _Optional: turned on in Features (on at first only when sport data exists); sessions, Withings or the food journal to measure._ [More](goals.md) <!-- tools: goals; hub: goals -->
- **Apple Health**: steps, workouts, sleep, heart rate, resting heart rate, HRV, weight and active energy from your iPhone or iPad, sent in the background to your server only, type by type as you allow it, and merged with Withings without counting a walk twice. _Optional: turned on in Features; the Lineup app on an iPhone or iPad._ [More](apple-health.md) <!-- hub: apple_health -->
- **Weight, sleep and activity**: weigh-ins, steps, sleep and how they changed, said only when you ask. _Optional: Withings devices or Apple Health._ [More](health.md) <!-- tools: withings, withings_health -->
- **Projects**: plan any long task (holidays, a route, hotels, a move) in dated steps the assistant drafts and you validate, each one a reminder, with a hand on each step when it comes up; it never books or pays. Your goals show there too. _Optional: turned on in Features; a notes repository for the reminders._ [More](projects.md) <!-- tools: projects; hub: projects -->
- **Heart and other measures**: heart rate, blood pressure, oxygen, temperature, VO2 max, ECG and AFib results, vascular age. _Optional: Withings devices that measure them._ [More](health.md) <!-- tools: withings_health -->
- **Withings reconnected from the phone**: a one-time link to Withings' login, no computer needed. _Optional: Withings and the agent reachable over HTTPS._ [More](health.md#reconnect-from-the-phone) <!-- tools: withings -->

## Reminders & tasks

<!-- category: tasks -->

Scheduled tasks that stay quiet when there is nothing new, reminders on your phone, in a repository or in Apple Reminders.

- **Reminders on your phone**: "remind me at six" from Siri becomes a reminder on the device. _Built in._ [More](integrations.md) <!-- tools: general -->
- **Scheduled tasks**: "remind me tomorrow at ten", "every Monday tell me…", until a date, silent when there is nothing new; a watch on the news starts clean each time. _Optional: a chat or push._ [More](tasks.md) <!-- tools: scheduled_tasks -->
- **Tasks folded into the briefing**: a daily check said in the morning briefing instead of its own message. _Optional: a chat or push._ [More](tasks.md#a-task-file)
- **Tasks kept in GitHub**: the tasks as files in a repository of yours, editable from any computer. _Optional: a notes repository._ [More](tasks.md#where-tasks-are-kept-tasks_store)
- **Task reports for a client**: the last reports fetched by Home Assistant or a script, to read them aloud. _Optional: tasks on._ [More](tasks.md#what-it-needs)
- **Reminders and handoff notes**: reminders and notes for your coding sessions in a repository of yours, read and written by the assistant. _Optional: a notes repository on GitHub._ [More](tasks.md#the-notes-repository) <!-- tools: assistant_notes, assistant_reminders -->
- **Apple Reminders**: read, added, changed and ticked. _Optional: an iCloud login._ [More](apple.md) <!-- tools: reminders; hub: icloud -->

## Web & browser

<!-- category: web -->

Search with any model, pages read from site to site, hostile pages caught, investigations, and a real Chrome for the sites behind your login.

- **Web search**: answers from the web with any model: Claude's own search, DuckDuckGo, Brave or Tavily. _Built in._ [More](web.md#search) <!-- tools: web -->
- **Your own search engine**: a SearXNG container next to the agent. _Optional: Docker._ [More](web.md#search)
- **Web pages**: public pages and documents read, from site to site. _Built in._ [More](web.md#reading-pages) <!-- tools: web_pages; hub: web_pages -->
- **Hostile pages caught**: a page that speaks to an assistant ends free navigation; your country's public-service sites stay open after a private read. _Built in._ [More](web.md#reading-pages) <!-- tools: web_pages -->
- **Investigations**: a photo's or a document's metadata, a reverse image search, when and with whom a domain was registered and its archives, a place found on the map. _Optional: turned on in the settings._ [More](web.md#investigations) <!-- tools: osint; hub: investigations -->
- **Public data**: France's open data platform, read-only, when you live in France. _Optional: home in France._ [More](web.md) <!-- tools: data_gouv; connectors: data_gouv -->
- **Watches**: a search or a price followed across sites (a flat, an object, a car, a trip, a hotel), told only on a new match, a drop, a price under a threshold or a return in stock; every offer, grouped across sites with its price history, in Lineup. _Optional: the watches feature._ [More](watches.md) <!-- hub: watches -->
- **Watches with a cost cap**: "any site" searches the web and reads the pages it finds, within a number of calls per run and per month; product pages, feeds and eBay's API cost none. _Optional: the watches feature and web search._ [More](watches.md#cost-cap)
- **Sites behind your login**: a real Chrome you log into from a link; it then opens pages, clicks, types and downloads a statement or an invoice. _Optional: the browser container._ [More](browser.md) <!-- tools: browser; hub: browser -->
- **Files sent to a site**: a file the conversation kept goes into an upload field of the open page, hidden fields and drop zones included. The file you attached or named in full in your message goes at once on a site you named or a tab already open; any other case waits for your go, which shows the file and the site. _Optional: the browser container._ [More](browser.md#what-the-agent-does-with-it)
- **Modern pages, screenshots, your tabs**: pages that only work in a real browser, a capture kept for a draft, a tab you left open taken over. _Optional: the browser container._ [More](browser.md#what-the-agent-does-with-it) <!-- tools: browser -->
- **Robot checks left to you**: a bot check comes back to you to pass in the browser's page; the browser clicks and types as a hand does. _Optional: the browser container._ [More](browser.md#robot-checks-and-what-a-check-sees)
- **The browser from a phone**: its page usable on an iPhone, with a native field that fills from your keychain. _Optional: the browser container._ [More](browser.md#from-a-phone)
- **Logins from your passwords**: your phone's AutoFill fills a login into the remote browser, only on the site you were shown, and sessions last across restarts. _Optional: the browser container._ [More](browser.md#logins-from-your-phones-passwords) <!-- hub: password_fill -->
- **Logins from a password vault**: a dedicated Bitwarden, Vaultwarden or 1Password vault the browser signs in from, the assistant never seeing a login. _Optional: the browser and a vault, off by default._ [More](browser.md#logins-from-a-password-vault) <!-- tools: vault_fill; hub: vault_bitwarden, vault_onepassword -->
- **A login page in front of it**: a passkey, or a password and a one-time code, or your tailnet only. _Optional: the browser and Caddy, Traefik or Tailscale._ [More](browser.md#with-caddy-or-traefik-behind-a-login-page)
- **Seen from another country**: pages and prices as a visitor from elsewhere sees them. _Optional: the browser and a VPN subscription._ [More](browser.md#seen-from-another-country-optional) <!-- tools: vpn -->
- **Sites that refuse a server**: sent through your VPN or your home connection. _Optional: the browser, and a VPN or a machine at home._ [More](browser.md#sites-that-refuse-a-server) <!-- tools: home_exit -->
- **A browser on your own computer**: for the few sites that refuse even that, only the sites you list. _Optional: a computer on your tailnet._ [More](private-bridge.md) <!-- connectors: private_bridge -->

## Work & code

<!-- category: code -->

For people who code: pull requests and repositories, coding jobs that end in a pull request, a security watch, your Claude Code sessions, handoffs that run by themselves, your servers.

- **Pull requests waiting for you**: on GitHub, in the briefing or when you ask. _Optional: a GitHub token._ [More](tasks.md#the-notes-repository) <!-- tools: github -->
- **Your repositories read**: listed, browsed and searched. _Optional: a GitHub token and repository reading turned on._ [More](tasks.md#reading-your-repositories) <!-- tools: repos -->
- **Flawed dependencies found**: lockfiles of npm, pnpm, Composer, Poetry, uv, Pipfile or pinned requirements checked against OSV.dev. _Optional: repository reading._ [More](tasks.md#reading-your-repositories) <!-- tools: vulnerabilities -->
- **Coding jobs**: a fix or a feature on one of your repositories, done by Claude Code or Codex, ending in a pull request; asked, followed and stopped from the chat. _Optional: a GitHub token and a Claude plan, a ChatGPT plan or Anthropic's API._ [More](jobs.md) <!-- tools: jobs -->
- **The right model per job**: a model picked by how hard the job is, progress lines if you want them, a spending cap on Anthropic's runner. _Optional: coding jobs._ [More](jobs.md#how-it-works)
- **Tasks allowed to start jobs**: a scheduled task you allowed starts jobs on the repositories you named, a few per run. _Optional: coding jobs._ [More](jobs.md#tasks-allowed-to-start-jobs)
- **Security watch**: a dependency with a critical, high or malicious flaw upgraded to OSV.dev's fix, one pull request per repository. _Optional: coding jobs, repository reading and a task allowed to start jobs._ [More](jobs.md#tasks-allowed-to-start-jobs) <!-- tools: vulnerabilities -->
- **The coder's sessions followed and answered**: every Claude Code session of the coder container, where it stands, its questions and permission prompts asked in your chat, your answer passed on. _Optional: coding jobs with the coder container._ [More](jobs.md#every-session-of-the-coder-followed-and-answered-through-the-agent)
- **Remote Control**: the coder as your own Claude Code, opened from claude.ai or the Claude app on your plan, your repositories kept cloned there. _Optional: the coder container and a full Claude login._ [More](jobs.md#remote-control-the-coder-as-your-own-claude-code)
- **A coder that cleans up**: worktrees, clones and caches swept every hour. _Optional: the coder container._ [More](jobs.md#claude-code-on-your-subscription-claude_code)
- **Claude Code sessions in the app**: your sessions from every computer listed, read and searched, with the open ones marked; secrets masked before they leave. On the computers you turn on, talk to a session or start one in a repository and a branch, and answer its permission prompts and questions from the app. _Optional: the sessions feature and an uploader on each computer; a runner beside it to talk from the app._ [More](sessions.md) <!-- hub: sessions -->
- **Dev activity**: pull requests, review requests, pipeline runs and followed issues in the app, with a push when one needs you; approve, merge and re-run if you allow it; send a failed check, a review comment or a conflict to the session working on the branch, on your tap. _Optional: the dev activity feature, a GitHub token and the pr-watch skill's notes._ [More](dev-activity.md) <!-- hub: dev -->
- **Followed repositories**: you pick the repositories on GitHub, GitLab or Azure DevOps, and for each its pull requests, runs, issues, security watch or coding jobs; pause, add or remove them from the app, sign in with a code or a token typed in the app, read-only unless you allow actions. _Optional: dev activity._ [More](dev-activity.md#followed-repositories)
- **GitHub in seconds, GitLab and Azure DevOps too**: GitHub's webhook makes the app follow within seconds; GitLab and Azure DevOps read by the server with a token, or Azure DevOps from what your computers wrote. _Optional: dev activity._ [More](dev-activity.md#webhooks)
- **Handoffs that run by themselves**: a note written in the app runs on one of your computers with no one there, signed by the hub's key, and reports back. _Optional: handoff signing and the handoff runner on your computers._ [More](hub.md#handoffs-that-run-by-themselves) <!-- hub: handoff_signing -->
- **A run answered, re-scoped or copied**: a run that asks is answered, run again with another scope, repository or branch, or copied for another repository, from the app or the chat. _Optional: handoff signing._ [More](hub.md#handoffs-that-run-by-themselves) <!-- tools: handoff_runs -->
- **Your computers woken for it**: a computer at home is woken when a handoff is due on it or its browser is needed, or when you ask: Wake-on-LAN, Home Assistant or a Mac's sleep proxy. _Optional: the computers to wake._ [More](wake.md) <!-- tools: wake; hub: wake -->
- **Nightly review**: a pull request that fixes what made the agent fail the day before. _Optional: coding jobs and a private copy of this repository._ [More](review.md)
- **Your servers**: state, metrics, backups, firewalls, a malware scan, Docker projects and their logs at Hostinger or Hetzner Cloud; a restart, a snapshot or a deployment on your yes. _Optional: a hosting API token._ [More](hosting.md) <!-- tools: hosting; hub: hosting -->

## Money

<!-- category: money -->

Your investments, read-only, Qonto and its paperwork, your rentals, and any bank or accounting tool that has an MCP server.

- **Investments**: positions, gains, cash, the value's history and transactions; never an order or a transfer. _Optional: a Trade Republic account (an unofficial API)._ [More](investments.md) <!-- tools: trade_republic; hub: investments -->
- **Connected from the chat**: "connect Trade Republic", confirmed in its app or with a code; the session kept encrypted. _Optional: a Trade Republic account._ [More](investments.md#connecting) <!-- tools: trade_republic -->
- **Startup reviews**: a deal's deck and data room checked on the web by a separate analyst run, then a verdict and a PDF memo in the chat; deals compared and a budget split. _Optional: turned on in the settings._ [More](startup-reviews.md) <!-- tools: startups; hub: startup_reviews -->
- **A bank or an accounting tool**: any service that offers a connector for AI assistants, read freely and changed only on your yes. _Optional: the service's connector (an MCP server)._ [More](connectors.md) <!-- tools: connectors; hub: connectors -->
- **Your Qonto accounts**: one or several Qonto business accounts, each under its own name: balances, transactions across every account, invoices, quotes and clients, read through Qonto's own connector; it never pays or transfers. _Optional: a Qonto account and its connector signed in once._ [More](qonto.md) <!-- tools: qonto; hub: connectors; connectors: qonto -->
- **Qonto paperwork on your yes**: a receipt attached to its payment (never a PDF the agent wrote), a client invoice drafted with every line shown, finalized only when you ask and its PDF shared, marked paid. _Optional: a Qonto connector with writes on._ [More](qonto.md#what-the-agent-may-do) <!-- tools: qonto -->
- **Your rentals**: properties, leases, tenants, rents and receipts in Rentila, read freely; a change or a deletion only on your yes, and a deletion never by a task alone. _Optional: Rentila's connector and its API credentials._ [More](connectors.md#rentila) <!-- tools: connectors; hub: connectors; connectors: rentila -->

## Apps & services

<!-- category: apps -->

Apple Notes and the iCloud login, any service with an MCP server.

- **Apple Notes**: searched and read. _Optional: an iCloud login._ [More](apple.md) <!-- tools: apple_notes; hub: icloud -->
- **iCloud login from the chat**: when Apple ends the session, the login is redone from a one-time page, never in the chat. _Optional: an iCloud login._ [More](apple.md#when-the-login-expires)
- **Connectors**: any service that offers a connector for AI assistants (a cloud provider, a rental tool…), logged in once: read freely, a change always shown first, or read-only. _Optional: the service's connector (an MCP server) and a login._ [More](connectors.md) <!-- tools: connectors, mcp_client; hub: connectors -->

## Security

<!-- category: security -->

Enforced in the code, whatever the model is told: what it reads can't make it act, every write is shown first, word for word, and locks, deletes and the outside world wait for your yes.

- **What it reads can't make it act**: once a request read something written by others, every tool that acts or writes is held back for the rest of it. _Built in._ [More](../README.md#security-model)
- **Your go, on exactly what you were shown**: a held-back action is parked with its exact arguments and listed under the reply, written by the code; it runs only on your yes. _Built in._ [More](../README.md#security-model) <!-- tools: proposals -->
- **Plans approved once**: a job of several steps shown whole and approved once; what waits can be listed or dropped. _Built in._ [More](chat.md#what-works-the-same-in-both) <!-- tools: proposals -->
- **Some actions always wait**: a connector's write, a deployment, a door, a camera's monitoring, a plan of several steps; locks and alarms need your yes in a later message. _Built in._ [More](../README.md#security-model)
- **Deletes and later runs**: what destroys only happens on your own message; a task is scheduled only from a request that read nothing. _Built in._ [More](../README.md#security-model)
- **What leaves the house**: after private content was read, a search waits; a query that repeats a number, an address or a token from the request is refused; only public addresses are ever opened. _Built in._ [More](../README.md#security-model)
- **What is kept**: after reading something written by others, only your question and its answer are kept, never what was read; secrets are refused from the memory and masked in what is kept. _Built in._ [More](../README.md#security-model)
- **Home Assistant on a leash**: only the entity domains you expose, never a denylisted one, and a service only on its own domain. _Optional: Home Assistant._ [More](../README.md#security-model)
- **Tokens for every client**: the API needs a token compared in constant time; each paired device and each uploader has its own, stored as a hash; the few open addresses are listed. _Built in._ [More](../README.md#security-model)
- **Codes stay out of the logs**: a one-time code, a password or any argument a tool marks secret is masked in the server's log and the journal. _Built in._ [More](../README.md#security-model)
- **Mail servers you type stay outside**: a mail or calendar server typed in the app is called only on its usual ports and only when every address it resolves to is public, never your server's own network. _Built in._ [More](accounts.md)
- **A per-feature table**: what each feature may and may not do, on its own page. _Built in._ [More](../README.md#security-model)
- **Updates on your yes**: each new release proposed in your chat with what's new, in your language; installed on your tap (or by itself, if you chose), checked, and rolled back if it fails. _Optional: a server of the install script or the Hostinger link (on by default there)._ [More](updates.md) <!-- tools: server_update -->

## Self-hosting

<!-- category: hosting -->

A wizard, any model or your Claude subscription, Docker anywhere, Tailscale or your own domain, secrets in Doppler, updates and backups in one command.

- **Installed in one command**: on a new Debian or Ubuntu server, one command (or one block pasted when the server is made, or one click at Hostinger) installs Docker and Lineup, opens a setup page in your browser for the questions, and starts it at every boot. _Built in._ [More](install.md)
- **Setup wizard**: a few questions, then one menu of optional features; run it again to add one. _Built in._ [More](setup.md)
- **Tested on a clean machine**: the quick start followed word for word on a fresh computer, as a newcomer would, with what stopped it fixed and written down. _Built in._ [More](clean-install.md)
- **Any model**: Claude, OpenAI, Mistral, Gemini, Groq, OpenRouter, a local model with Ollama or LM Studio, any OpenAI-compatible server. _Built in._ [More](setup.md#2-the-model)
- **A local model next to it**: Ollama in a container beside the agent, nothing leaving the machine. _Optional: Docker and enough memory._ [More](setup.md#2-the-model)
- **Your Claude subscription**: Claude answers on your own plan through Claude Code instead of the API. _Optional: a Claude plan._ [More](subscription.md)
- **Your ChatGPT subscription**: ChatGPT answers on your own plan through Codex instead of the API, signed in from the chat. _Optional: a ChatGPT plan._ [More](chatgpt-subscription.md)
- **Runs anywhere**: Docker Compose or plain Python, on a home server, a Raspberry Pi, a NAS or a VPS. _Built in._ [More](deployment.md)
- **Reach it safely**: the home network, Tailscale or Tailscale Funnel, Cloudflare Tunnel, or your own domain behind Caddy or Traefik. _Optional: one of them._ [More](setup.md#4-reaching-the-agent)
- **Secrets in a manager**: the settings in Doppler or another secrets manager instead of a file in clear. _Optional: a secrets manager._ [More](secrets.md)
- **A ready-made image**: each release published ready to run, for usual computers and a Raspberry Pi 4 or 5, with a record of how it was built and what it contains, so a small machine skips the build. _Optional: Docker Compose 2.24 or later and a release checked out._ [More](setup.md#a-prebuilt-image)
- **Only the libraries you use**: optional extras and system packages added to the image by a setting. _Built in._ [More](settings.md#docker-compose)
- **Update in one command**: pull and rebuild, the coder left running unless it changed. _Built in._ [More](setup.md#6-check-update-back-up)
- **Any app with any server**: the apps update by themselves and your server when you say so, so a new app works with an older server and a new server with an older app; what a server lacks is simply not shown. _Built in._ [More](compat.md)
- **Health checks**: the agent's and Home Assistant's health, and a startup log listing the tools and why a feature is off. _Built in._ [More](setup.md#6-check-update-back-up)
- **Recovers from a hang**: a stuck process logs what it was doing and restarts by itself. _Built in._ [More](deployment.md)
- **Backups**: the hub's data in one archive, taken while it runs. _Optional: the hub._ [More](hub.md#backing-it-up)
- **A script per device**: pairing and login scripts for the TV, Apple devices, the car, the cameras, Withings, unlock codes, connectors and the private bridge; a drive's login renewed in one command. _Optional: the device._ [More](home-devices.md)
- **What leaves your server**: every flow listed, to whom and why. _Built in._ [More](deployment.md#data-that-leaves-the-server)
- **Free software**: AGPL-3.0, no account to create, nothing to buy. _Built in._ [More](../README.md#license)
