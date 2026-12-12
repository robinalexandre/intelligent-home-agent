# App Privacy answers

What to answer in App Store Connect > App Privacy for Lineup, and why. Apple asks what
*the developer or its partners* collect: data sent off the device in a way that lets them
read it for longer than it takes to serve the request. The privacy manifests
(`App/Shared/Resources/PrivacyInfo.xcprivacy`, and one per extension) say the same thing.

**The publisher's push relay runs** (`https://lineup-agent.tech/relay/v1`, the default of
every hub without its own APNs key: `HUB_PUSH` unset, docs/hub.md "Push notifications"),
so the answer is "Recommended answers with a relay" below: Identifiers › Device ID, as
docs/app-store.md ("App Privacy"), docs/privacy.md and `PrivacyInfo.xcprivacy` say.

## Where the data goes

| Data | Goes to | Who can read it |
|---|---|---|
| Everything the app shows and writes (PRs, reminders, notes, workouts, meals and their photos, places, positions, sessions) | The user's own hub, the server they host and pair with | The user. The publisher has no access to any hub |
| The pairing token | The device's Keychain and the user's hub | The user |
| The APNs device token, the notification categories and the device's name | The user's hub (`PUT /devices/me/push`) | The user |
| A notification: the device token and its environment, a generic alert, a badge, a category (the kind of event) and an opaque `ref` | Only when the user's hub has no Apple push key of its own: the hub sends it to the publisher's push relay (`hub_relay.py`), which forwards it to Apple. The app's Notification Service Extension fetches the real text from the hub (`GET /notifications/{n}`) | Nobody: the relay keeps nothing about a push |
| The SHA-256 of the APNs device token | The push relay's database, with the id of the hub that registered it and the date | The publisher, as an opaque hash |
| Demo mode | Nowhere: sample data bundled in the app | Nobody |

The app has no analytics, no advertising, no crash SDK, no third-party SDK that collects
anything (its one package, swift-markdown, is Apple's and runs on the device). Crash reports
come from Apple's own opt-in sharing, which the developer does not declare.

### What the push relay keeps

The publisher's relay, as it runs today (keep docs/privacy.md in step when it changes):

- **Per hub**: a random id, the name the hub sent (`Home hub` from every public hub), the
  SHA-256 of its secret, when it registered, the day of its last push. A hub that has not
  pushed 7 days after registering is deleted with its devices.
- **Per device**: the SHA-256 of the APNs device token, the hub that registered it, when.
  Released when the device unregisters from the hub's pushes or Apple answers that the
  token is gone; another hub may take it once its hub has not pushed for 30 days. The token
  travels in request bodies only, never in a URL, and is not stored.
- **Per push**: nothing beyond the request.
- **Logs** (rotated by size, 3 × 10 MB, erased on each redeploy): a hub's id and address at
  registration; for a push Apple refused, the hub's id, the first 12 hex of the token's
  hash and Apple's answer. Per-address registration counts stay in memory for 24 hours.
  The address a relay sees is the hub's server, never the user's iPhone or Mac: the app
  never talks to the relay.

## Recommended answers with a relay

**Do you or your third-party partners collect data from this app?** Yes, one type:

| Data type | Collected | Linked to the user's identity | Used for tracking | Purposes |
|---|---|---|---|---|
| Identifiers > Device ID | Yes (the hash of the APNs token, on the push relay) | No | No | App Functionality |

Every other type: **not collected**. In particular Location, Photos, Health and Fitness,
User Content, Contacts, Browsing and Search History, Usage Data and Diagnostics are not
collected: they go to the user's own server only, which the publisher cannot reach.
Health and Fitness is read on the iPhone and iPad (Settings › Health, type by type, with
the HealthKit entitlements) but goes to the user's own hub only, never to the publisher,
never to iCloud: not collected in Apple's sense, like Location. The privacy policy has an
"Apple Health" section, `NSHealthShareUsageDescription` says it, and the app writes nothing
to Health. `NSHealthUpdateUsageDescription` is there only because App Store Connect requires
it with the HealthKit entitlement (ITMS-90683), and it says the app never writes.
Location includes regular tracking (a position about every 100 m in the background, with the
battery level, `LocationService.swift`): every request goes through the paired hub's client,
none to the publisher, the relay included. The hub's silent pushes that ask the phone to
report (a quiet phone, a departure off the Wi-Fi it is unsure of) carry the word `location`
or a random request id (`loc_…`) only, never a position; the answer goes to the hub alone.

Why declare the device ID at all: the relay keeps a hash of the token longer than serving
one request. A hash of a push token is pseudonymous, not anonymous, so it is declared. It is
not linked to an identity: there is no account, and the hub's name is the same `Home hub`
for every public hub.

What passes through the relay with each push (the generic alert, the category, the badge,
`ref`) is not declared: it is not kept beyond handing it to Apple, which is what Apple
calls serving the request in real time.

**Without a relay**, or with one that keeps no hash beyond a request: "Data Not Collected".
Change the App Store answer, docs/privacy.md and `NSPrivacyCollectedDataTypes` in
`App/Shared/Resources/PrivacyInfo.xcprivacy` together.

## Required-reason APIs (privacy manifests)

| Category | Reason | Where | Targets |
|---|---|---|---|
| UserDefaults | `CA92.1`: the app's own defaults (device settings, the Pro lock, the demo choice) | `App/Shared/Stores/SettingsStore.swift`, `Packages/HubKit/Sources/HubStore/DemoMode.swift`, features' screenshot hooks | App |
| UserDefaults | `1C8F.1`: the App Group shared with the widgets, the notification extension and the share extension | `HubIntents` (`IntentRuntime`, `HubLinks`, `SpaceFocusFilter`, `WidgetLoader`) | App, widgets, notification service, share sheet |
| File timestamp | `C617.1`: modification dates of the app's own cache files, in its container and App Group | `Packages/HubKit/Sources/HubStore/StorageLocation.swift` | App, widgets, notification service, share sheet |

Not used: system boot time, disk space, active keyboards. Search `App/`, `Extensions/` and
`Packages/HubKit/Sources/` again when a feature reads file dates, free space or uptime.
