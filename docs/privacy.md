# Privacy policy of the Lineup app

*This policy covers the Lineup app for iPhone and Mac as published on the App Store, its
Google and Microsoft sign-ins, and this site. Its publisher is the seller named on the app's
App Store page. Last change: 12 December 2026 (Apple Health).*

## In short

- Lineup has no account with us, no analytics, no advertising, no tracking and no
  third-party code that collects anything.
- Lineup talks to one server: your hub, the server you host yourself and pair the app
  with. We, the publisher, have no access to your hub or to anything on it.
- Your hub may pass what you ask it on to the services you set up there, such as the AI
  model provider you chose. That happens on your server, under your accounts.
- To deliver notifications, your hub goes through our push relay unless it has an Apple
  push key of its own. The relay never gets the text of a notification, and keeps only a
  fingerprint of your device's push token ([Notifications](#notifications)).
- A Google or Microsoft account you add signs in on Google's or Microsoft's own page, and
  what Lineup reads from it goes to your hub only: we never receive it, never sell it and
  never use it for advertising ([Google user data](#google-user-data),
  [Microsoft data](#microsoft-data)).
- On an iPhone or iPad, you may let the app read types of data from Apple Health, one by
  one. They go to your hub only, never to iCloud and never to us, and your hub forgets
  them when you turn the type off ([Apple Health](#apple-health)).
- The demo ("Try the demo" on the first screen) runs on sample data built into the app and
  sends nothing anywhere.

## What the app sends, and where

Everything Lineup shows and everything you write in it goes between the app and your hub
only: reminders, notes, pull requests and their checks, coding sessions, workouts, recipes,
meals and their photos, voice messages, chats with your assistant, the places you choose
and, only if you turn it on, your position near those places.

- **Pairing**: your hub gives the app a token, kept in your device's Keychain. Unpairing
  (Settings › About › Unpair this device) deletes the token, the app's offline copy and anything waiting
  to be sent.
- **Offline copy**: the app keeps the last data it received on your device, so it can show
  it without a connection.
- **Accounts** (Settings › Accounts): the password of a mailbox or calendar you add goes
  once to your hub, which keeps it; the app does not. Adding a Google account opens
  Google's own sign-in page in a secure browser window: what you type there goes to Google
  only, and the one-time code Google gives back goes to your hub. A Microsoft account is
  signed in on Microsoft's page with a code your hub shows. What each gives access to, and
  how to take it back: [Google user data](#google-user-data), [Microsoft data](#microsoft-data).
- **Nothing else**: apart from those sign-in pages, the app has no other server to call. Its only library outside Apple's
  own frameworks is Apple's open-source Markdown parser, which runs on the device. Crash
  reports reach the publisher only if you chose to share them with app developers in your
  device's settings, and come through Apple.

## What your hub does with it

Your hub is software you run, configured by you. What it stores, for how long, and which
services it calls is up to you:

- **The AI model**: your hub sends your questions, and the content they need, to the model
  provider you set it up with (for example Anthropic, OpenAI or Mistral), or to a model
  running on your own machine. Lineup itself never talks to a model provider.
- **Services you connect**: GitHub, your mail and calendar, your home devices and others
  receive what is needed to do what you ask.
- **Place names**: if your hub is set to name places, it sends a position outside your
  saved places to the map service it is set to.

The project's documentation says what each feature sends where
([settings.md](settings.md) lists every setting).

## Google user data

This section covers the data Lineup receives from Google APIs when you add a Google account
for your calendars in Settings › Accounts ("Sign in with Google").

**What Lineup accesses**, only after you allow it on Google's own consent page, and only
what the choices you make need:

- **your email address** (`openid`, `userinfo.email`): to label the account in the Accounts
  screen and tell your Google accounts apart;
- **the list of your calendars** (`calendar.calendarlist.readonly`): so you choose which
  calendars show in your agenda and which one new events go to;
- **your calendar events** (`calendar.events`): to show your agenda in the app and to your
  assistant, to check whether something is already in your calendar, and to create or change
  an event once you have approved it. Lineup asks you before it creates or changes an event,
  and waits for your yes.

These two scopes are always requested together, always the same. Events are requested with
edit permission even when you choose read-only: Lineup then never writes to your calendar,
which is Lineup's own choice and not a limit set by Google.

Lineup does not ask for your Gmail, contacts, Drive or any other Google data with this
sign-in. Gmail, if you add it, uses an app password over IMAP and not this sign-in.

**Where it goes and where it is kept.** The app opens Google's sign-in page in a secure
browser window: what you type there goes to Google only. Google hands the app a one-time
code, which the app passes straight to your own Lineup server (your hub) and does not keep.
Your hub exchanges that code with Google, keeps the resulting sign-in (a refresh token) in
its data folder (`accounts.json`, readable by the server's owner only), and reads your
calendars from Google directly. Your Google data stays on your server and on your devices.
We, the developer, run no server that receives it: it never reaches us, and it never goes
through our push relay, which only carries a generic text
([Notifications](#notifications)).

**How it is used and shared.** Only to provide the features above, which you see and use.
Your Google data is never sold, never used for advertising, never used to build a profile
of you, and no person reads it, apart from you and whoever runs your server. When you ask
your assistant something that needs your agenda, your hub sends the events it needs to the
AI model provider you set it up with (or to a model running on your own machine), only to
write that answer, under your own account with that provider. Lineup does not use Google
user data to develop, improve or train AI or machine-learning models, and the developer
never has it to do so.

**How long it is kept, and deleting it.** Your hub keeps the Google sign-in until you remove
the account. It reads events from Google when they are needed and keeps no separate copy of
your calendar; what remains is the app's offline copy on your device and what your hub keeps
of your own conversations with your assistant, both under your control. Removing the account
(Settings › Accounts, the account, **Remove the account**) deletes the sign-in from your hub at once and
revokes it at Google. Unpairing the app erases its offline copy.

**Taking the access back.** Remove the account in Lineup (above), or at any time at
[myaccount.google.com/permissions](https://myaccount.google.com/permissions): choose Lineup,
then remove its access. Your hub then stops reading your calendar, and the account's card
says **Sign in again**.

**Limited Use.** Lineup's use and transfer to any other app of information received from
Google APIs will adhere to the
[Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy),
including the Limited Use requirements.

## Microsoft data

When you add an Outlook.com, Hotmail or Microsoft 365 account, you sign in on Microsoft's own
page (microsoft.com/devicelogin) with a code your hub shows. Depending on what you choose to
use, Lineup asks for:

- **your name and email address** (`openid`, `profile`, `email`): to label the account;
- **your calendars** (`Calendars.Read`, or `Calendars.ReadWrite` when you let Lineup add
  events): to show your agenda and create the events you approve;
- **your mail** (`IMAP.AccessAsUser.All`): to read it and, if you allow writing, to draft,
  flag and file. Lineup never deletes an email, and never sends one by itself;
- **staying signed in** (`offline_access`).

The same rules as for Google apply: your hub keeps the sign-in (a refresh token) in its data
folder and talks to Microsoft directly; nothing of it reaches us or our push relay; it is
never sold, never used for advertising, and never used to train AI models; your hub sends
what a request needs to the AI model provider you chose, only to answer you. To take the
access back, remove the account in Settings › Accounts, which deletes the sign-in from your
hub, and remove Lineup's access in your Microsoft account
([account.live.com/consent/Manage](https://account.live.com/consent/Manage) for a personal
account; [myapps.microsoft.com](https://myapps.microsoft.com) or your administrator for a
work or school account).

## Apple Health

Only on an iPhone or iPad (Health does not exist on the Mac), only if you turn it on, and
only for what you choose. In Settings › Health you tick the types one by one: steps,
workouts, sleep, heart rate, resting heart rate, heart rate variability, weight and active
energy. Nothing is read from Health before you tick a type, and iOS asks for your permission
for each one, which you can withdraw at any time in Settings › Health › Data Access &
Devices.

- **Where it goes.** To your hub, the server you host and paired the app with, and nowhere
  else: not to iCloud, not to us (the publisher), not to our push relay, not to any
  analytics or advertising, and the app never uses it for advertising or marketing.
  Your hub keeps it with your other data, in a file of its own that only the hub reads, and
  uses it to answer you: your assistant reads it when you ask about your week, your sleep,
  your training or your weight, and when it writes a report you asked for. If you connect a
  Withings account to your hub, the two are merged on your hub.
- **What is sent.** The figures and their moments: for example an hour's steps, a night's
  sleep stages, a workout's sport, length, energy, distance and average heart rate, a
  weight. Never your name, your device's name, the app a figure came from, a location or a
  medical record.
- **In the background.** Once a type is ticked, iOS wakes the app when new data of that type
  arrives, and the app sends it to your hub, without you opening it.
- **Your hub and the AI model.** What your hub reads, including this data, may be passed on
  to the AI model provider you set up there when you ask a question that needs it
  ([What your hub does with it](#what-your-hub-does-with-it)). Lineup itself never sends it
  to a model provider.
- **Turning it off.** Unticking a type stops reading it and asks your hub to delete what it
  holds of that type; "Turn everything off and delete it from the hub" does it for all of
  them, and unpairing the device asks the hub to forget it too. What is in the Health app
  itself is never changed or deleted: Lineup only reads, and never writes to Health.
  If your hub cannot be reached at that moment, you can delete the data on the hub yourself
  ([Your rights and contact](#your-rights-and-contact)).

## Notifications

Apple only delivers notifications to the App Store app when they are signed with the
publisher's Apple push key, which your hub does not have. So your hub hands each
notification to the publisher's push relay (`lineup-agent.tech/relay/v1`), free for now,
which signs it and passes it to Apple. The app itself never talks to the relay: your hub
does. Your hub's operator can turn this off (`HUB_PUSH=off`); the app then refreshes when
you open it, and in the background when the system allows it.

**What passes through the relay, for each notification**, and is not kept once it is
handed to Apple:

- your device's push token (the address Apple gives the app for notifications) and
  whether it is a development or a store build;
- a generic text, the same for every notification ("Lineup" / "Something new for you");
- the kind of event, such as "a reminder is due" or "a pull request needs you", so that
  the right buttons show; the badge number; whether to play a sound;
- an opaque reference, which the app sends back to your hub to fetch the real title and
  text, and shows them in place of the generic text. If that fails, the generic text
  stays.

Never a title, a text, a name or anything else of your data. Your hub's secret for the
relay travels with each request, and the relay sees your hub's internet address (your
server's, not your phone's).

**What the relay keeps:**

- for your hub: a random identifier, the name "Home hub" (the same for every hub), a
  fingerprint (hash) of its secret, when it registered and the day of its last
  notification. A hub that has sent no notification 7 days after registering is deleted;
- for each device your hub registers: a fingerprint (SHA-256) of its push token, never
  the token itself, with your hub's identifier and the date. It is deleted when the device
  stops notifications from your hub, when Apple reports the token is no longer valid (it
  changes when the app is reinstalled), or with your hub's record; after 30 days without
  any notification from your hub, another hub may take it over;
- in its log: your hub's identifier and internet address when it registers, and, for a
  notification Apple refuses, your hub's identifier, the first characters of the token's
  fingerprint and Apple's answer. The log is rotated by size (30 MB at most) and erased
  each time the relay is redeployed. Per-address registration counts stay in memory for
  24 hours.

Nothing links these to you: there is no account, and the relay never learns who uses the
hub. To have your hub's record deleted at once, write to us (below) with its identifier
(`push-relay.json` in your hub's data folder). The technical details are in
[hub.md](hub.md#push-notifications).

## Permissions the app may ask for

All are optional, asked only when you use the feature, and can be changed at any time in
your device's settings.

- **Notifications and alarms**: to show what your hub sends and to ring your timers.
- **Camera**: to photograph a meal and to scan a pairing QR code.
- **Photos**: to attach a photo to a meal.
- **Microphone**: to record a voice message for your assistant. The recording goes to your
  hub only.
- **Face ID or Touch ID**: to lock parts of the app. The check happens on your device.
- **Location**: off by default. Once you turn it on, the app tells your hub when you arrive
  at or leave the places you chose, when you arrive somewhere and leave again, and roughly
  where you are. It follows your route only if you also turn on "Regular tracking", a
  second switch, off by default: then it sends a position about every 100 m in the
  background, with the battery level, so your history shows short trips and your hub knows
  where your phone last was. Positions go to your hub only. If your phone goes quiet with
  regular tracking on, your hub tells you so in your own chats, with that last position.
- **Health** (iPhone and iPad): to read, type by type, the data you tick in Settings ›
  Health, and send it to your hub only ([Apple Health](#apple-health)).
- **Local network**: to reach your hub when it runs at home, on your network.

## The demo

"Try the demo" on the first screen opens the app on sample data built into it: fictional
names, places and items. Nothing you do in the demo is sent anywhere. Leaving the demo
erases it.

## This site

This site sets no cookie and loads nothing from anywhere else. Its web server keeps an
ordinary access log (address, time, page asked for, answer) to keep the site running; the
pages that carry a hub's address in their path are not logged. Addresses under
`/relay/v1` are the push relay ([Notifications](#notifications)), not this site.

## Children

Lineup is not directed at children under 13.

## Your rights and contact

We hold no data about you as a user of the app, apart from what the push relay keeps
([Notifications](#notifications)): a fingerprint of your device's push token and your
hub's record, which we cannot tie to you. Your data is on your devices and on your hub,
where you can read, export and delete it.

For any question about this policy or your data, write to
[contact@lineup-agent.tech](mailto:contact@lineup-agent.tech), or open an issue on the
project's repository:
[github.com/robinalexandre/lineup/issues](https://github.com/robinalexandre/lineup/issues).
To report a security flaw, use the private form of [SECURITY.md](../SECURITY.md); only the
maintainer reads it. If you live in the European
Union, you can also complain to your data protection authority.

## Changes

When this policy changes, the new version is published at this address with its date, and
the repository's history keeps every earlier one. The [terms of use](terms.md) go with it.
