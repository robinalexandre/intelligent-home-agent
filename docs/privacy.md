# Privacy policy of the Lineup app

*This policy covers the Lineup app for iPhone and Mac as published on the App Store, and
this site. Its publisher is the seller named on the app's App Store page. Last change:
9 December 2026 (the push relay, the Accounts screen).*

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
  signed in on Microsoft's page with a code your hub shows.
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

For any question about this policy, open an issue on the project's repository:
[github.com/robinalexandre/lineup/issues](https://github.com/robinalexandre/lineup/issues).
For something you would rather not write in public, use the private form of
[SECURITY.md](../SECURITY.md); only the maintainer reads it. If you live in the European
Union, you can also complain to your data protection authority.

## Changes

When this policy changes, the new version is published at this address with its date, and
the repository's history keeps every earlier one.
