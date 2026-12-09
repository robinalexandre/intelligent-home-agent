# Releasing Lineup on the App Store

What a public release of Lineup on the App Store needs, for iOS and macOS: what is in this
folder, the build's identity and the Xcode Cloud workflows. The checklist for the
submission itself (the review audit, the texts to paste, the questionnaires, the steps in
App Store Connect) is [docs/app-store.md](../../docs/app-store.md). Building a signed copy
for your own devices or TestFlight needs none of this: see ARCHITECTURE §0 and §9.6.

## What is in this folder

| Path | What |
|---|---|
| `metadata/<locale>/*.txt` | The store texts, one file per field, in fastlane deliver's layout. French (`fr-FR`), English (`en-US`), Spanish (`es-ES`) and Chinese (`zh-Hans`), the languages the app speaks; a new locale is a new folder. docs/app-store.md shows them ready to paste (`--write-docs` copies them there) |
| `metadata/<locale>/name_options.txt` | The store names to try, best first, each with its subtitle |
| `metadata/review_information/notes.txt` | The notes for App Review: how to use the demo mode |
| `metadata/primary_category.txt`, `secondary_category.txt`, `copyright.txt` | Productivity, Utilities, the copyright line |
| `check_metadata.py` | Checks every locale folder it finds against Apple's limits, the keywords against the name, French spacing for `fr` locales, the words of `forbidden_words.txt` (plus a gitignored `forbidden_words.local.txt` for names you would rather not commit), and that docs/app-store.md shows the files as they are. `--release` also fails on a `{{PLACEHOLDER}}` left in the texts. Run by CI (`tests/test_store_metadata.py`) |
| `forbidden_words.txt` | Third-party marks and draft words that must not reach the store |
| `privacy-labels.md` | The App Privacy answers, and why |
| `screenshots.sh`, `pick_mac_shots.py` | Take the iPhone 6.9", iPhone Duo, iPad 13" and Mac screenshots on sample data, headless |

The two pages the store links to are pages of the project's site: the privacy policy
([docs/privacy.md](../../docs/privacy.md)) and the support page
([docs/support.md](../../docs/support.md)), in English and French. Someone else who
publishes their own build writes their own, with their own contact and push relay.
`python3 apple/AppStore/check_metadata.py --release` passes: no placeholder is left.

## The build's identity

The store build is the generic code with the publisher's identifiers, set in
`Config/Signing.xcconfig` (gitignored) or in the Xcode Cloud environment
(`ci_scripts/ci_post_clone.sh`): `LINEUP_BUNDLE_ID`, `LINEUP_APP_GROUP`,
`LINEUP_KEYCHAIN_SERVICE`, `LINEUP_ID_PREFIX` and, for universal links, `LINEUP_LINK_HOST`
with `LINEUP_UNIVERSAL_LINKS = YES`. ARCHITECTURE §0 lists each one and what it keeps.

- The bundle id cannot change once the App Store record exists; no user sees it.
- A publisher who already had a build of their own on their devices (TestFlight, Xcode) and
  wants the store build to install over it keeping its pairing, cache, widgets and controls
  uses that build's values for all five (ARCHITECTURE §0, "Installing over an existing
  build").
- The store build keeps the default universal-link host, `lineup-agent.tech`: leave
  `LINEUP_LINK_HOST` out of its workflow and set `LINEUP_UNIVERSAL_LINKS = YES`; one
  person's host there would be every user's (docs/app-store.md, "Before you submit").
  The default universal-link host is `lineup-agent.tech`. It must serve an
  `apple-app-site-association` naming the store build's team and bundle id before
  `LINEUP_UNIVERSAL_LINKS = YES` is shipped; without it, links open in Safari and the app
  still works through `lineup://`.

## In App Store Connect (by hand)

The name, the questionnaires (age rating, App Privacy), the texts, the screenshots and the
steps of a submission are in [docs/app-store.md](../../docs/app-store.md). What follows is
what the build itself already declares.

- **The name**: the store name is the first line of `metadata/<locale>/name_options.txt`;
  the home-screen name stays "Lineup" (`CFBundleDisplayName` in `project.yml`): Apple allows
  a display name shorter than the store name. If a name is refused, take the next line, with
  its subtitle, and put both in `name.txt` and `subtitle.txt`.

### Export compliance

Already declared in the binary: `ITSAppUsesNonExemptEncryption` is `NO` in
`App/iOS/Info.plist` and `App/macOS/Info.plist`. The app uses Apple's HTTPS and Keychain, and
CryptoKit only for a SHA-256, all exempt. App Store Connect then asks no encryption question
for each build.

### The Mac

The Mac app has the same bundle id as the iPhone app, so it is one purchase for both
(universal purchase). In App Store Connect add the **macOS** platform to the same record
(the "+" next to the platforms), then give it its own screenshots and build.

### Screenshots

`sh apple/AppStore/screenshots.sh` takes the iPhone 6.9" pictures (1320 × 2868, iPhone 18
Pro Max simulator), the iPhone Duo ones (2853 × 2007, the unfolded phone in landscape, iPhone
Duo simulator), the iPad 13" ones (2752 × 2064, landscape, iPad Pro 13-inch (M5) simulator)
and the Mac ones (from the Mac snapshot tests), on the demo data, into
`apple/build/appstore-screenshots/` (gitignored). `LINEUP_SHOT_LANGUAGE=en` takes them in
English; `LINEUP_SHOT_SETS=duo` (or `iphone`, `ipad`, `mac`, several with spaces) takes only
those.

### The iPad

The iOS app is also the iPad app (`TARGETED_DEVICE_FAMILY: "1,2"`, the widgets and the
notification service too), in all four orientations, so the iPad comes with the same
record and the same build: it needs only its 13" screenshots. Held on its side it shows a list
beside its item, as the unfolded iPhone Duo does (DESIGN §19.3).

## The release build in Xcode Cloud

A TestFlight workflow archives `Lineup-iOS` and hands the build to testers (ARCHITECTURE
§9.6). A store release needs a second workflow, made by hand in Xcode Cloud (Xcode >
Integrate > Manage Workflows, or App Store Connect > Xcode Cloud):

| | TestFlight | App Store |
|---|---|---|
| Start | every push to `main` touching the app | a tag `lineup/v<version>` (or by hand) |
| Archives | `Lineup-iOS` | `Lineup-iOS` **and** `Lineup-macOS`, one archive action each |
| Distribution | TestFlight internal testing | **"TestFlight and App Store"**, then TestFlight internal as a last check. A build archived "TestFlight (Internal Testing Only)" can never be submitted for review |
| Environment | `LINEUP_TEAM_ID` (secret), and the identity variables of `ci_post_clone.sh` | the same, with `LINEUP_ASSISTANT_NAME` left out: it would make one person's assistant name a Siri name of the app for everyone |
| Version | build number from Xcode Cloud | the same, and `MARKETING_VERSION` in `Config/Base.xcconfig` raised before tagging |
| Notes | `TestFlight/WhatToTest.fr-FR.txt` | `metadata/<locale>/release_notes.txt` |

Nothing else differs: `Config/Release.xcconfig` registers for APNs production, both builds
use the Release configuration, and Xcode Cloud signs with its cloud-managed distribution
certificate at export. The Mac archive needs `LINEUP_SIGNED = YES`, which
`ci_post_clone.sh` sets.

**Set the identity before the first run.** A workflow without `LINEUP_BUNDLE_ID` would build
the generic `org.example.lineup`, archive it for minutes, then fail at export with
"Automatic signing cannot register bundle identifier org.example.lineup".
`ci_post_clone.sh` stops such a build at once and says what to set in the workflow's
environment: `LINEUP_BUNDLE_ID`, `LINEUP_APP_GROUP`, `LINEUP_KEYCHAIN_SERVICE`,
`LINEUP_ID_PREFIX` and, optionally, `LINEUP_LINK_HOST` (what each keeps:
[ARCHITECTURE §0](../ARCHITECTURE.md#0-names)).

## Review readiness

The audit against the App Review Guidelines, guideline by guideline, is in
[docs/app-store.md](../../docs/app-store.md#review-audit). Run it again before each
submission.
