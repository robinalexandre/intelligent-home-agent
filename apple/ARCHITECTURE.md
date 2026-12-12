# Lineup app architecture

How the native app, **Lineup** (iPhone, iPhone Duo and Mac), is built. The design is in
`apple/DESIGN.md`, the API in `docs/hub-api.md`. The app talks only to `/hub/v1`.

## 0. Names

| Thing | Value |
|---|---|
| Product and display name | **Lineup** |
| Xcode project | `Lineup` (`apple/Lineup.xcodeproj`, generated, never committed) |
| App targets and schemes | `Lineup-iOS`, `Lineup-macOS` (both build `Lineup.app`) |
| Bundle id | `$(LINEUP_BUNDLE_ID)`, default `org.example.lineup` (both platforms) |
| Extension bundle ids | `$(LINEUP_BUNDLE_ID).widgets`, `$(LINEUP_BUNDLE_ID).notifications`, `$(LINEUP_BUNDLE_ID).share` |
| App group | `$(LINEUP_APP_GROUP)`, default `group.org.example.lineup` |
| Keychain service | `$(LINEUP_KEYCHAIN_SERVICE)`, default the bundle id; access group `$(AppIdentifierPrefix)$(LINEUP_BUNDLE_ID)` |
| Widget and control kinds, quick action types, Spotlight index | `$(LINEUP_ID_PREFIX).<name>` (`lineup.attention`, `lineup.control.timer`, `lineup.compose.reminder`), index `$(LINEUP_ID_PREFIX)`; default prefix `lineup` |
| Background task id | `$(LINEUP_BUNDLE_ID).refresh` |
| URL schemes | `hub://` and `lineup://` (the same links) |
| Universal links host | `$(LINEUP_LINK_HOST)`, default `lineup-agent.tech`; the entitlement only with `LINEUP_UNIVERSAL_LINKS = YES` (off by default) |
| Siri synonym of the app's name | `$(LINEUP_ASSISTANT_NAME)`, empty by default: written as `INAlternativeAppNames` by `Config/assistant-name.sh` only when set |
| Deployment targets | iOS 27.0, macOS 27.0 |
| Toolchain | Xcode 27.2 or later, iOS 27.2 SDK |

**Identifiers come from the build configuration.** `Config/Base.xcconfig` holds the generic
defaults above; a computer that builds its own signed copy copies
`Config/Signing.example.xcconfig` to `Config/Signing.xcconfig` (gitignored, read last) and sets
its team, bundle id and App Group there. The app reads the App Group, the Keychain service and
the id prefix from its Info.plist (`LineupAppGroup`, `LineupKeychainService`, `LineupIDPrefix`,
`HubStore.LineupIdentity`), so the app and its extensions always agree; tests and previews use
the defaults. Strings the system does not keep (log subsystems, in-process notification
names) use a plain `lineup.` prefix.

**Installing over an existing build.** A build installed over another one (same bundle id,
from TestFlight, Xcode or the App Store) keeps the device's data only when each identifier
below has the value the installed build used. Set them in `Config/Signing.xcconfig` (or the
Xcode Cloud environment, §9.6), never in the repository:

| Setting | What it keeps | How to read it from the installed build |
|---|---|---|
| `LINEUP_BUNDLE_ID` | the app itself (a new id is a second app), its standard defaults (device settings, Pro lock, demo mode, recent searches) | `PRODUCT_BUNDLE_IDENTIFIER` of the build it came from; on a Mac, `defaults read <Lineup.app>/Contents/Info.plist CFBundleIdentifier` |
| `LINEUP_APP_GROUP` | `Cache/` and `State/` (snapshots, images, outbox, local state, preferences) and the App Group defaults the widgets read | `codesign -d --entitlements - <Lineup.app>`, `com.apple.security.application-groups` |
| `LINEUP_KEYCHAIN_SERVICE` | the pairing (host, token, device id): without it the device must pair again | that build's `LINEUP_KEYCHAIN_SERVICE`, else its bundle id (an earlier build may have hard-coded it as its bundle id) |
| `LINEUP_ID_PREFIX` | the widgets and controls placed on the Home Screen, the Lock Screen and in Control Center, the Home Screen quick actions (`<prefix>.compose.<entry>`), and the Spotlight index an unpairing clears | the part before `.attention` of its widget kinds; an earlier build that hard-coded them used its bundle id |
| `LINEUP_LINK_HOST`, `LINEUP_UNIVERSAL_LINKS` | the links that open the app instead of Safari | its `com.apple.developer.associated-domains` entitlement |

The rest is fixed in code and the same in every build: the Keychain account (`pairing`), the
App Group's file names, the defaults keys (`lineup.*`), the App Intent and entity type names
(saved Shortcuts keep working), the notification category and action identifiers, the
Live Activity attribute types and the `hub://` scheme. `State/preferences.json` written by an
earlier build that named the work-titles key after its work host (`hide_<name>_titles`) is
read as `hide_work_titles` (`Preferences.legacyHideTitles`). `apple/PARITY.md` lists every
store and surface.

"Hub" stays where it is a code name and not something a person reads: the package
`HubKit` and its targets (`HubCore`, `HubAPI`, `HubStore`, `HubDesign`, `HubIntents`, and `HubHealth` for the iPhone and iPad's Apple Health sync),
type prefixes (`HubClient`, `HubImage`), the extension targets (`HubWidgets-iOS`,
`HubNotificationService`), the URL scheme `hub://`, the API path `/hub/v1`, and the
launch argument `-HubMock 1`. Older text that says "Hub" for the app means Lineup.

## 1. Choices

| Topic | Choice | Why |
|---|---|---|
| UI | SwiftUI, one codebase for iOS 27.0 and macOS 27.0, built with the iOS 27.2 SDK | One user, a Mac and an iPhone Duo; system components carry the design, and only an app built with the 27.1 SDK or later gets the Duo's system layout (DESIGN §19) |
| Language | Swift 6, strict concurrency | Actors for the network, the cache and the outbox |
| Project file | XcodeGen (`apple/project.yml`); the `.xcodeproj` is generated and not committed | Text diffs, no merge conflicts between agents |
| Shared code | A local Swift package, `HubKit`, with six library targets | `swift test` runs the logic on a Mac without a simulator; app and extensions share it |
| State | Observation (`@Observable`), one store per domain, injected with `@Environment` | No third-party architecture library |
| Offline cache | **A file cache of Codable snapshots**, not SwiftData | See §5 |
| Networking | `URLSession` with async/await, one `actor HubClient` | No dependency |
| Secrets | Keychain, shared access group | Token readable by the widget and notification extensions |
| Markdown | `swift-markdown` (Apple) parsed into native views | The only third-party package. No web view anywhere |
| Charts | Swift Charts | System |
| Tests | Swift Testing for `HubKit`; a small XCUITest smoke suite per platform | |

No web view, no JavaScript bridge: the timeline, effort and meal logic of the PWA's
`plan.js` is ported to Swift in `HubCore` with the same test cases.

## 2. Folder structure

```
apple/
  DESIGN.md
  ARCHITECTURE.md
  project.yml                      XcodeGen spec
  build/                           gitignored: DerivedData and screenshots (§9)
  Branding/                        the app icon sources (§3.1)
    Lineup.icon/                   Icon Composer document (icon.json, Assets/apex.svg, line.svg)
    lineup-ios-light-1024.png  lineup-ios-dark-1024.png  lineup-ios-tinted-1024.png
    lineup-macos-1024.png          flat 1024 px masters
    lineup_icon.swift              the script that drew all of the above
  Config/
    Base.xcconfig                  bundle ids, team, versions
    Debug.xcconfig  Release.xcconfig
    Lineup.entitlements  LineupMac.entitlements  Extensions.entitlements
  Packages/HubKit/
    Package.swift
    Sources/
      HubCore/                     no UI, no network
        Models/                    Codable types of docs/hub-api.md, one file per resource
        Workout/                   Timeline, Estimate, LogDraft, Effort, RunState
        Meals/                     Moment, Gauge
        Time/                      WeekStart, Formatters (duration, clock, French dates)
        Timers/                    KitchenTimer model and rules
        Space.swift  Attention.swift  WaitingCode.swift
      HubAPI/                      HubClient, Endpoint, APIError, per-resource requests, MockHubClient
      HubStore/                    CacheStore, Outbox, KeychainStore, Preferences, LocalState, ImageStore
      HubDesign/                   Tokens, Assets.xcassets, components of DESIGN.md §12.4, AdaptivePanes,
                                   Common.xcstrings (shared words and ErrorCopy only, §10)
      HubIntents/                  App Intents and entities shared by the app, widgets and controls
    Tests/
      HubCoreTests/  HubAPITests/  HubStoreTests/  HubDesignTests/
      Fixtures/                    JSON samples of every API response
  App/
    Shared/                        compiled into both app targets
      LineupApp.swift              @main, scenes
      AppModel.swift               scope, router, pairing state, stores
      Navigation/                  Router, DeepLink, Route, FeatureRegistry (§4.1)
      Stores/                      one @Observable store per domain
      Features/                    one folder per feature; each owns <Feature>.xcstrings (§10)
        Today/  Dev/  Reminders/  Handoffs/  Tasks/  Sessions/
        Sport/  Runner/  Recipes/  Timers/  Meals/  Knowledge/
        Search/  Onboarding/  Settings/
      Services/                    AudioCues, Speech, Haptics, WorkoutEngine, TimerEngine,
                                   Notifications, BackgroundRefresh, Spotlight, AppLock
    iOS/                           RootTabView, NowBar, Info.plist, launch screen
    macOS/                         RootSplitView, Commands, CommandPalettePanel, MenuBarExtra, Info.plist
  Extensions/
    Widgets/                       widgets, controls, WorkoutActivity, TimersActivity (ActivityKit, iOS)
    NotificationService/           fetches the text of an Azure DevOps notification
    Share/                         the share sheet: what another app shares, sent to the chat (§12)
  UITests/
    HubUITests/                    smoke flows against MockHubClient
  SnapshotTests/
    MacSnapshots/                  renders every screen of the Mac app to PNG files (§9.4)
```

A feature folder holds its views and view-specific helpers only. Anything two features
need goes down into `HubKit`. This keeps each build item in its own folder.

## 3. XcodeGen layout (`apple/project.yml`)

```yaml
name: Lineup
options:
  bundleIdPrefix: org.example
  deploymentTarget: { iOS: "27.0", macOS: "27.0" }
  createIntermediateGroups: true
settings:
  base:
    SWIFT_VERSION: "6.0"
    SWIFT_STRICT_CONCURRENCY: complete
configFiles: { Debug: Config/Debug.xcconfig, Release: Config/Release.xcconfig }
packages:
  HubKit: { path: Packages/HubKit }
targets:
  Lineup-iOS:
    type: application
    platform: iOS
    sources: [App/Shared, App/iOS, Branding/Lineup.icon]
    dependencies:
      - { package: HubKit, product: HubCore }
      - { package: HubKit, product: HubAPI }
      - { package: HubKit, product: HubStore }
      - { package: HubKit, product: HubDesign }
      - { package: HubKit, product: HubIntents }
      - { target: HubWidgets-iOS }
      - { target: HubNotificationService }
    settings:
      base:
        PRODUCT_NAME: Lineup
        PRODUCT_BUNDLE_IDENTIFIER: org.example.lineup
        INFOPLIST_KEY_CFBundleDisplayName: Lineup
        ASSETCATALOG_COMPILER_APPICON_NAME: Lineup
  Lineup-macOS:
    type: application
    platform: macOS
    sources: [App/Shared, App/macOS, Branding/Lineup.icon]
    dependencies: [same five products, { target: HubWidgets-macOS }]
    settings: { base: { same four settings } }
  HubWidgets-iOS:
    type: app-extension
    platform: iOS
    sources: [Extensions/Widgets]
    settings: { base: { PRODUCT_BUNDLE_IDENTIFIER: org.example.lineup.widgets } }
  HubWidgets-macOS:
    type: app-extension
    platform: macOS
    sources:
      - path: Extensions/Widgets
        excludes: ["LiveActivities/**"]
    settings: { base: { PRODUCT_BUNDLE_IDENTIFIER: org.example.lineup.widgets } }
  HubNotificationService:
    type: app-extension
    platform: iOS
    sources: [Extensions/NotificationService]
    settings: { base: { PRODUCT_BUNDLE_IDENTIFIER: org.example.lineup.notifications } }
  HubUITests-iOS: { type: bundle.ui-testing, platform: iOS, sources: [UITests/HubUITests] }
  HubUITests-macOS: { type: bundle.ui-testing, platform: macOS, sources: [UITests/HubUITests] }
  MacSnapshots: { type: bundle.unit-test, platform: macOS, sources: [SnapshotTests/MacSnapshots], dependencies: [{ target: Lineup-macOS }] }
schemes:
  Lineup-iOS: { build: { targets: { Lineup-iOS: all } }, test: { targets: [HubUITests-iOS] } }
  Lineup-macOS: { build: { targets: { Lineup-macOS: all } }, test: { targets: [HubUITests-macOS] } }
  Lineup-macOS-Snapshots: { build: { targets: { Lineup-macOS: all } }, test: { targets: [MacSnapshots] } }
```

The file in the repository follows this layout as the targets arrive: A1 wrote the two app
targets, `MacSnapshots` and their schemes; the widget, notification and UI test targets are
added by the items that bring their code (A18, A19, A23), since an extension target cannot
build empty. Builds are unsigned by default (`CODE_SIGN_IDENTITY = -`, no team), which is
what simulators, CI and the snapshot tests need. A computer that signs adds a gitignored
`Config/Signing.xcconfig` with `DEVELOPMENT_TEAM`, `CODE_SIGN_STYLE = Automatic` and
`LINEUP_SIGNED = YES`. An unsigned Mac build takes `LineupMacLocal.entitlements` (sandbox,
network, camera, photos), because an App Group or a Keychain group needs a provisioning
profile on macOS; a signed one takes `LineupMac.entitlements` with every capability.
Associated Domains is the one capability that depends on a setting: with
`LINEUP_UNIVERSAL_LINKS = YES` (and `LINEUP_LINK_HOST` set) the build takes
`LineupLinks.entitlements` on iOS and `LineupMacLinks.entitlements` on a signed Mac, which add
`applinks:$(LINEUP_LINK_HOST)`; by default no build asks for it.

### 3.1 App icon

The sources are in `apple/Branding/`, copied from the icon work of 2026-11-26:
`Lineup.icon` (the layered Icon Composer document: an orange apex and a white line on
an indigo gradient, with dark and tinted variants), four flat 1024 px masters, and
`lineup_icon.swift`, which regenerates all of them
(`DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer swift apple/Branding/lineup_icon.swift`).

Item A1 wires the icon this way:

1. **`Lineup.icon` is a source of both app targets** (`Branding/Lineup.icon` in
   `sources`, as above) and `ASSETCATALOG_COMPILER_APPICON_NAME` is `Lineup`, the
   document's name without its extension. Xcode compiles it into every size and
   appearance (light, dark, tinted, clear) for iOS and macOS. This is the preferred
   route: one document, the system's own glass and tints.
2. **If XcodeGen does not add the `.icon` folder as one file** (it must appear in the
   project as a single resource, not as a group holding `icon.json` and two SVGs), add
   it explicitly with `- path: Branding/Lineup.icon` and `type: file`, `buildPhase:
   resources`.
3. **Fallback, only if the document does not compile**: an `AppIcon.appiconset` in
   `App/Shared/Assets.xcassets` built from the masters (`lineup-ios-light-1024.png` as
   the default, `-dark-` and `-tinted-` as the iOS appearance variants,
   `lineup-macos-1024.png` scaled to the macOS sizes with `sips`), and
   `ASSETCATALOG_COMPILER_APPICON_NAME: AppIcon`. A1 says in its report which route it
   took.

A1 checks the result on the simulator's Home Screen (light and dark) and in the built
Mac app's `Contents/Resources`. The widget extensions need no icon of their own.

Capabilities (in the entitlements files): App Group `group.org.example.lineup`,
Keychain access group, Push Notifications, Time Sensitive Notifications, Live Activities
(`NSSupportsLiveActivities`), AlarmKit usage, background modes `remote-notification`,
`audio` and `fetch`, camera and photo usage strings, Face ID usage string, Focus filter.
The Mac app is sandboxed with outgoing network access.

Live Activities are part of the iOS widget extension (`Extensions/Widgets/LiveActivities`),
as ActivityKit requires.

## 4. State and data flow

```
SwiftUI views ── read ──▶ @Observable stores ── load / mutate ──▶ Repository functions
                                                      │
                          ┌───────────────────────────┼─────────────────────────┐
                          ▼                           ▼                         ▼
                    CacheStore (actor)          HubClient (actor)          Outbox (actor)
                    App Group files             URLSession                 App Group file
```

- **`AppModel`** (`@Observable`, `@MainActor`): `scope`, `Router` (one ordered path per
  tab on iPhone; on Mac the sidebar item, the list column, the detail item and what is
  pushed beyond it), `pairing` state, and the stores. It is created
  once in `LineupApp` and injected with `.environment`.
- **Stores** (`@Observable`, `@MainActor`), one per domain: `OverviewStore`, `DevStore`,
  `RemindersStore`, `HandoffsStore`, `TasksStore`, `SessionsStore`, `GuidesStore`,
  `LogsStore`, `MealsStore`, `DevicesStore`. Each exposes
  `state: Loadable<Value>` (`.empty`, `.cached(value, at)`, `.fresh(value, at)`,
  `.failed(error, lastValue)`), `refresh()` and its mutations.
- **Read path**: a store first publishes the cached snapshot, then calls the API with
  the snapshot's ETag. `304` only updates the "checked at" time. Views never wait for
  the network to show content.
- **Write path**: optimistic. The store applies the change to its value, then sends it.
  Reversible writes go through `ToastCenter` (`HubDesign`), which holds them for 5 seconds
  (the undo toast) and sends them when the toast expires, is replaced or leaves. Every
  write then goes through `Repository.send`. Order holds per item (§5, "Who flushes, and
  in which order"): a write on an item that has a queued write flushes the queue first and
  is queued behind it while any remain, so two changes to one item keep their order after
  an offline spell; a write on another item goes out at once. A failure reverts the value and surfaces an `APIError`; a
  network failure moves the request to the outbox instead. Stores decide with
  `APIError.queuesWrite` (offline, timed out, transport, or a bare proxy answer such as
  `502` or `503` while the agent restarts); `isConnectivity` only drives the offline
  banner.
- **Local-only engines** (`App/Shared/Services`): `WorkoutEngine` (the runner's state
  machine over `HubCore.Timeline`, driven by a monotonic clock) and `TimerEngine`
  (kitchen timers by end instant). Both persist through `LocalState` and drive the Live
  Activities, the Now bar and the local notifications.
- Views contain no networking and no persistence code. A view model is added only where
  a screen has real local logic (runner, log form, reminder form, palette).

### 4.1 The shell predefines every entry

The feature items run in parallel after A7, one agent per feature, and two agents must
never edit the same file. So A7 writes, once, everything that names a feature from the
outside, and each feature item only fills its own folder.

- **`Route`** (`Navigation/Route.swift`) already holds every case of the app: every
  list, detail, sheet and cover of DESIGN §3.1, §6, §7 (Savoir and its fiche included),
  §8 and §9. **`DeepLink`** already parses every link of DESIGN §3.6, `hub://note/<id>`
  included. The iPhone tabs, the rows of the two hubs, and every Mac sidebar item are
  already in `RootTabView`, the hub screens and `RootSplitView`.
- **`RouteView`** (`Navigation/RouteView.swift`, the feature registry) maps each route to
  the root view of the feature that owns it, one view per feature folder, created before
  the wave and filled by the feature's item:

  ```swift
  // App/Shared/Features/Reminders/RemindersRootView.swift, filled by A10
  struct RemindersRootView: View {
      let route: RemindersRoute
      var body: some View { FeaturePlaceholder(.reminders, route: .reminders(route)) }
  }
  ```

  There is one per feature folder (`TodayRootView`, `DevRootView`, `RemindersRootView`,
  `HandoffsRootView`, `TasksRootView`, `SessionsRootView`, `SportRootView`,
  `RunnerRootView`, `RecipesRootView`, `TimersRootView`, `MealsRootView`,
  `KnowledgeRootView`, `SearchRootView`, `OnboardingRootView`, `SettingsRootView`), each
  showing `FeaturePlaceholder`: the screen's title, its SF Symbol, "Bientôt." and the
  route, so the whole app can be walked, and captured on every device, before any feature
  exists. Until A7's tab and split views land, `PlaceholderShell` lists them all and
  `-HubFeature <name>` (`today`, `dev`, `reminders`… as in `Feature`) opens one directly.
- A feature reads its store and the engines with `@Environment(RemindersStore.self)` and
  the like (`lineupEnvironment(_:)` in `AppModel.swift` puts them all there), navigates
  with `NavigationLink(value: Route…)` or `Router.open(_:)` (the route's `presentation`
  says push, sheet or cover), shows toasts through `ToastCenter`, and publishes what the
  focused row can do with `.focusedSceneValue(\.itemActions, …)` for A17's menus.
  Previews use `.previewEnvironment()` (the fixtures on the fixed clock); Mac snapshots
  add `SnapshotTests/MacSnapshots/<Feature>Snapshots.swift` calling
  `snapshotScreen(_:named:)`.
- A feature item replaces the body of its own `<Name>RootView` (keeping `init(route:)`)
  and adds files to its folder. It does not touch `Route`, `DeepLink`, `Router`, the tab view, the split
  view, the hubs, another feature's folder or `HubDesign/Common.xcstrings`. If it needs
  a route that A7 forgot, it says so in its report instead of adding it, and the
  merge adds it once.
- The same holds for the stores: every store of the list above, plus `SettingsStore`
  (`GET`/`PUT /settings`) and `KnowledgeStore`, exists with its `Loadable` state and
  `refresh()` on `HubStore.Repository`; a feature item adds mutations to the store it
  owns (§4.2) only. An item that needs more from a store it does not own adds an
  `extension` in its own folder (computed values and methods, no stored property).
- **Panes (the rule every list follows).** The shell owns the panes; a feature never
  nests its own `AdaptivePanes`. On iPhone each tab is one `AdaptivePanes` over one
  ordered path held by the router (`Router.stacks[tab]`: everything the tab's root
  opened, in order). Its leading lists sit in the list pane, which therefore always
  shows the deepest list (the hub, then the section's list with Back to the hub); the
  first item after them is the detail pane; the rest is pushed on the detail pane's
  stack. With one pane, the whole path is one stack, so folding only regroups the same
  path (DESIGN §19.5). `Route.isList` says which routes are lists. On the Mac the list
  column is the list and the detail column the item. So, in a feature:
  - a list screen draws its rows in a **`PaneList`** (in place of `List`, styled the
    same way): a plain `List` on iPhone, and on the Mac list column
    `List(selection:)` over the column's selection, so the rows get the native
    highlight, focus, ↑ ↓ and Return (DESIGN §3.4), and A17's J / K drive the same
    selection;
  - a row of a **list** that opens something is a `PaneLink(value: Route…)`: it opens
    the value one level below that list (in the detail pane beside it when that list is
    the list pane, pushed otherwise, in the Mac's detail column). It highlights and
    drops its chevron only when its value lands in the detail beside the list; a value
    that is itself a list (a hub row, "Tout voir") slides into the same pane and keeps
    its chevron. On the Mac, inside a `PaneList`, a row whose value opens in the detail
    is a tagged row of the list's selection, and a row that opens a list stays a button
    (arrow keys never push a list). `PaneLink` works in every list the shell draws, the
    hub and a section's list alike;
  - on the Mac a list opened from the list column (Historique from Sport, the reminders
    of both spaces) is pushed on the column's stack (`Router.contentPath`), Back leading
    to the sidebar item's list; Recherche keeps one identity whatever the query and gets
    the query as a new `SearchRoute` value, so it never rebuilds while typing;
  - a **detail** goes deeper with `NavigationLink(value: Route…)` or
    `Router.push(_:)`; a sheet or a cover with `Router.open(_:)`;
  - nothing reads the device, the screen size or the pose. `\.paneContext.isDetailPane`
    and `\.shellColumn` say where a view is drawn when a layout must differ.
- **Sheets and covers (the rule every presentation follows).** One view presents one
  sheet, so the router holds three: `sheet` over the main window, `cover` (the runner,
  the cooking stepper, the photo viewer, onboarding) and `coverSheet`, a sheet opened
  while a cover is up, which the cover presents itself. A feature only calls
  `Router.open(_:)` and `dismiss()`; the router picks the slot:
  - a **sheet** opened while a cover is up is the cover's (Ingrédients from the stepper,
    Minuteurs or the outline from the runner, edit from the photo viewer), on iPhone
    always, on the Mac when the cover's window is the key window (else the main
    window's), and over onboarding's sheet. A cover closing takes its sheet with it;
    `dismiss()` closes the cover's sheet, then the cover, then the main sheet;
  - a **cover** opened over a sheet sits above it; the sheet is there when it closes;
  - a **push** never ends a workout or a recipe in progress. From inside the runner or
    the stepper (a link in a step, the Bilan) it goes on the cover's own stack
    (`Router.coverPath`), Back leading to the step; from outside (a notification, a
    widget, a link) it lands in its place under the cover, where it is when the cover
    closes. The **photo viewer** is the only cover a push closes. On the Mac a cover is
    its own window and a push always goes to the main window;
  - a **link followed inside the app** (`InAppLinks`, `Router.follow(_:from:)`): from a
    sheet the sheet closes first, from a detail it goes one step deeper with Back to that
    detail, elsewhere as `open(_:)` says. `hub://guide/<id>` opens the programme, guide
    or recipe its kind says, as from outside;
  - during **onboarding** nothing from outside opens: links and quick actions wait until
    it closes (`AppModel.heldRoute`), so no route escapes a flow that cannot be closed.
    A pairing link still reaches its confirmation.

### 4.2 Ownership

The items below are built at the same time, each in its own worktree. Paths are under
`apple/`; `App/Shared/` is shortened to `Shared/` and `Packages/HubKit/Sources/` to `Kit/`.
An item writes only the paths of its row. Anything else it needs goes in its report.

| Item | Owns |
|---|---|
| **A5** Store layer | `Kit/HubStore/**` (`CacheStore`, `Outbox`, `KeychainStore`, `Preferences`, `LocalState`, `ImageStore`, `Loadable`, `Repository`), `Packages/HubKit/Tests/HubStoreTests/**`. Public signatures stay; bodies may change |
| **A7** App shell and pairing | The write path's triggers (§5): `Outbox.flush` at launch, when `NWPathMonitor` reports a path and after any successful request, and `CacheStore.applyRetention` at launch, all from `AppModel`. The pairing screen shows a Keychain failure (§7) instead of failing silently. `Shared/LineupApp.swift`, `Shared/AppModel.swift`, `Shared/Navigation/**` (`Route`, `Router`, `RouteView`, `Feature`, `FeaturePlaceholder`, `ItemActions`, `ShellCopy`, `Shell.xcstrings`, `DeepLink`; deletes `PlaceholderShell`), `Shared/Features/Onboarding/**`, `App/iOS/` except `NowBar/` (`RootTabView`, the two hubs, the unpaired banner), `App/macOS/` except `MenuBarExtra/` and `Commands/` (`RootSplitView`), `SnapshotTests/MacSnapshots/ScreenSnapshot.swift` and `GallerySnapshots.swift`. The wiring of every `<Name>RootView`, `NowBar`, `PersoHero`, `CommandPalettePanel`, `LineupCommands` and `LineupMenuBarExtra` into the tabs, sidebar and scenes. `Info.plist` files of the app |
| **A8** Aujourd'hui | `Shared/Features/Today/**` (with `PersoHero`), `Shared/Stores/OverviewStore.swift`, `Kit/HubCore/Today/**` (the sentence, shared with widgets and the menu bar) |
| **A9** Dev activity | `Shared/Features/Dev/**` (with the "Confier à Claude" sheet for every `HandoffDraftRequest.AboutKind`), `Shared/Stores/DevStore.swift` |
| **A10** Rappels | `Shared/Features/Reminders/**`, `Shared/Stores/RemindersStore.swift` |
| **A11** Handoffs, tâches | `Shared/Features/Handoffs/**`, `Shared/Features/Tasks/**`, `Shared/Stores/HandoffsStore.swift`, `Shared/Stores/TasksStore.swift` |
| **A12** Sessions | `Shared/Features/Sessions/**`, `Shared/Stores/SessionsStore.swift` |
| **A13** Sport | `Shared/Features/Sport/**`, `Shared/Stores/GuidesStore.swift`, `Shared/Stores/LogsStore.swift` |
| **A14** Runner, Bilan | `Shared/Features/Runner/**`, `Shared/Services/WorkoutEngine/**`, `AudioCues/**`, `Speech/**`, `Haptics/**`, `Kit/HubDesign/Components/Workout/**` (`EffortPill`, `EffortTrack`, `FeelingPicker`, `PhaseRing`, the effort sheet), a `Workout.xcstrings` table in `Kit/HubDesign/Resources/` if those need words |
| **A15** Recettes, minuteurs, Now bar | `Shared/Features/Recipes/**`, `Shared/Features/Timers/**`, `Shared/Services/TimerEngine/**`, `App/iOS/NowBar/**`, `Kit/HubDesign/Components/Timers/**` (`TimerRing`) |
| **A16** Journal alimentaire | `Shared/Features/Meals/**`, `Shared/Stores/MealsStore.swift`, `Kit/HubDesign/Components/Meals/**` (`BandGauge`) |
| **A24** Savoir | `Shared/Features/Knowledge/**`, `Shared/Stores/KnowledgeStore.swift`, `Kit/HubCore/Knowledge/**`, `Kit/HubDesign/Components/Knowledge/**`, the `map.*` / `kb.*` colours in a `Knowledge/` folder of `Kit/HubDesign/Resources/Assets.xcassets/`, its fixtures (`kb-*.json`) and tests. The model and the three endpoints already exist |
| **A17** Recherche, palette, clavier | `Shared/Features/Search/**`, `App/macOS/Commands/**` (`LineupCommands`, `CommandPalettePanel`, the palette engine if it stays app-side) |
| **A18** Notifications | `Shared/Services/Notifications/**`, `Extensions/NotificationService/**`, `Kit/HubIntents/Notifications/**` (the action intents), its own `HubNotificationService` target block in `project.yml` |
| **A19** Intents, widgets, contrôles | `Kit/HubIntents/**` except `LiveActivities/` and `Notifications/`, `Extensions/Widgets/**` except `LiveActivities/` (with the `@main` bundle, which lists `WorkoutActivity()` and `TimersActivity()` under `#if os(iOS)`), `Shared/Services/Spotlight/**`, its own `HubWidgets-iOS` / `HubWidgets-macOS` target blocks in `project.yml` |
| **A20** Live Activities | `Extensions/Widgets/LiveActivities/**` (`WorkoutActivity`, `TimersActivity`), `Kit/HubIntents/LiveActivities/**` (the attributes and `LiveActivityIntent`s), `Shared/Services/LiveActivities/**` (drives the activities from the two engines' state). Its `project.yml` lines (`NSSupportsLiveActivities`) in a separate block |
| **A21** Menu bar extra | `App/macOS/MenuBarExtra/**`. A `project.yml` block only if the hotkey needs one |
| **A22** Réglages | `Shared/Features/Settings/**`, `Shared/Stores/DevicesStore.swift`, `Shared/Stores/SettingsStore.swift`, `Shared/Services/AppLock/**`, `Shared/Services/BackgroundRefresh/**` (which also flushes the outbox and applies the cache retention on each background run). The outbox screen of Réglages › Données ("Réessayer", "Abandonner") |

Shared files:

- **Strings**: each item writes only its own table (`Features/<X>/<X>.xcstrings`, all created
  empty; `Shell.xcstrings` is A7's). `HubDesign/Common.xcstrings` and `HubCore/Core.xcstrings`
  are closed; a missing shared word stays in the item's own table and is named in its report.
- **`project.yml`**: edited only by A18, A19, A20 and A21, each for its own target or keys,
  in a separate block, never by moving another block. Source folders are picked up as they
  are, so adding files never needs an edit.
- **`Package.swift`**: closed. `HubIntents` already exists and is linked into both apps.
- **Stores and engines**: one owner each (table above). Another item reads them from the
  environment and adds an `extension` in its own folder; the public API of the placeholder
  services and components (`WorkoutEngine`, `TimerEngine`, `Notifications`, `AppLock`,
  `LiveActivities`, `PhaseRing`, `TimerRing`, `BandGauge`, …) keeps its signatures, and a
  change is named in the owner's report.
- **`Route`**: A7's. A route an item misses goes in its report.

## 5. Offline cache: files, not SwiftData

The app caches **server-owned snapshots** that are replaced whole (a list of PRs, a day
of meals, a guide) and reads them back by key. It never queries across them: the only
real query, full-text search over sessions, runs on the server.

A file cache fits this better than SwiftData:

- No schema or migrations to maintain while the API is still moving: a snapshot that no
  longer decodes is dropped and fetched again.
- It is shared with the widget and notification extensions through the App Group with
  plain atomic file writes; SwiftData across processes means a shared SQLite store and
  its contention.
- It is trivially testable in `swift test` and easy to wipe ("Vider le cache", unpair).
- Volumes are small: a few megabytes of JSON, plus images.

Layout, under the App Group container:

```
Cache/
  snapshots/<key>.json          {"etag", "fetched_at", "body"}; keys: overview-all, dev, reminders,
                                handoffs, tasks, guides, guide-<id>, logs-<week start>, meals-<date>,
                                sessions-list, session-<id>, session-<id>-messages-<page>,
                                kb-graph, kb-note-<id>
  images/<sha256>.<ext>         guide images and meal photos (immutable, named by hash)
State/
  outbox.json                   pending writes
  outbox/<id>.body              a pending write's body over 64 KB (a meal photo)
  outbox.corrupt.json           an outbox.json that no longer parsed, moved aside
  local.json                    run:<guideId>, check:<guideId>, cook:<guideId>, timers, pending effort queue
  preferences.json              scope, launch_scope, sound, voice, voice_identifier, voice_rate,
                                haptics, sounds_when_silenced, keep_screen_on, live_activities,
                                notification_categories, hide_work_titles, badge, lock_pro,
                                show_automations, appearance, list_density
```

- Files are written atomically with file protection "complete until first user
  authentication". `CacheStore` is an actor and the only writer.
- A snapshot's `body` is the answer as the server sent it (`Fetched.modified`'s `body`),
  never the decoded model encoded again: re-encoding would drop the fields and enum values
  an older build does not know, and the `304`s that follow would keep them dropped after
  the app is updated.
- Retention: logs 8 weeks, meals 30 days, transcripts and fiches opened in the last 30
  days (LRU, 200 MB cap for images, transcripts and fiches together).
- **Outbox**: an ordered list of `{id, idempotency_key, method, path, body, created_at,
  attempts, label}`. It is flushed at launch, when `NWPathMonitor` reports a path, and
  after any successful request. `4xx` answers other than `408` and `429` stop retrying
  and mark the entry failed, with "Réessayer" and "Abandonner" in Réglages › Données.
  Only an answer carrying the hub's error envelope `code` counts as the hub's: a bare
  `404`, `502` or `503` is the reverse proxy while the agent is down or restarting, so
  the entry stays queued, and a bare `401` does not revoke the pairing.
  Entries carry a French `label` ("Séance du 24 nov.", "Repas de 12:40") for that
  screen. A body over 64 KB (a meal photo) is kept in `State/outbox/<id>.body`, named by
  the entry's `body_file`, and deleted when the entry is sent or abandoned; a body file no
  entry names (a process killed between the two writes) is swept by
  `HubStores.maintain` once it is an hour old. A body file that is gone fails its entry
  (`invalid`); one that cannot be read now stops the flush. An entry this build cannot
  decode stays in the file untouched, at its place in the queue; a file that does not
  parse is moved to `State/outbox.corrupt.json` before the next write
  (`Outbox.hasCorruptCopy`, for Réglages › Données), and one that exists but cannot be
  read makes the write throw instead of replacing it.
- A refused entry does not hold back the later writes on its item: they are sent.
  "Réessayer" puts the entry at the end of the queue, so it is sent after them, as the
  outbox screen shows (a refused "done" retried after a "restore" ends as done).
- **`local.json` and `preferences.json`** that exist but cannot be read now (before the
  first unlock) are never taken for empty ones: the stores keep the value read last, and
  a change throws `SharedStateError.unreadable` instead of writing over the file. Every
  change is a read-modify-write of the file: a caller changes one timer or one run with
  `LocalState.updateTimers` and `updateRun(for:)`, never by saving the board or run it
  held, which would undo another process's write (a timer cancelled from a widget).
- **Seeing another process's writes**: every write to `outbox.json`, `local.json` or
  `preferences.json` posts the Darwin notification
  `group.org.example.lineup.changed.<file name>` (a location outside the App Group
  container, mock mode and tests, uses a name of its own); `Outbox`, `LocalState` and
  `PreferencesStore` re-read on it and publish through their `updates()` streams. A
  suspended app does not get it, so the app reads the three stores again when its scene
  becomes active and after an App Intent ran.
- **Who flushes, and in which order**: only the app sends the outbox. A widget or
  notification extension that cannot reach the hub queues its write in the shared file,
  and that write waits for the app's next run (launch, network path, or any successful
  request). Order holds per item (`/reminders/<id>`, `/dev/prs/<id>`): a write on an
  item with a queued write waits behind it, a write on another item goes out at once.
  A first try still in flight is not ordered: a store serialises its own writes on one
  item.
- "Vider le cache" removes `Cache/` only: the outbox and `local.json` stay. Unpairing
  removes the cache, the outbox and `local.json`; `preferences.json` stays.
- What only the app reads stays out of the shared files: `DeviceSettings`, in the app's
  `UserDefaults` (`lineup.device-settings`; a throwaway suite in mock mode, previews and
  tests). It holds `today_sections`, the order of Aujourd'hui's sections and the hidden
  ones, per scope (`HubCore.TodaySectionOrder`, applied by `TodayLayout`): saved as ids, an
  id this build does not know is dropped and a section the saved order lacks shows at its
  default place.
- The PWA's local keys map to `local.json`: `sound` → preferences, `run:<guideId>`
  (valid 6 hours), `pending-logs` → the outbox, `check:<guideId>`, `cook:<guideId>`,
  `timers`.

## 6. Networking

- `actor HubClient`: base URL from the pairing (`https://<host>/hub/v1`), bearer token
  from the Keychain, `Accept-Encoding: gzip`, 20 s timeout (60 s for meal uploads).
- `Endpoint<Response>` values describe each route of `docs/hub-api.md`; requests and
  responses are the `HubCore` models. JSON uses snake_case keys and ISO 8601 dates.
- Conditional requests: `If-None-Match` from the snapshot, `If-Match` with the item's
  `rev` on note edits, `Idempotency-Key` on every creating `POST`.
- `APIError` mirrors the API's `code`s (`unauthorized`, `changedElsewhere(current)`,
  `invalid(field, detail)`, `hostUnreachable`, `upstream`, …) plus `offline`. The French
  copy for each lives in `HubDesign` (`ErrorCopy`), not in views.
- A `401` flips `AppModel.pairing` to `.revoked`, which shows the banner and stops
  background work.
- Images: `ImageStore` fetches `/images/<name>` and `/meal-photos/<name>` with the
  bearer token and stores them by name; `HubImage` is the view. `AsyncImage` is not
  used because it cannot send the header.
- `HubClientProtocol` has two implementations: the real one and `MockHubClient`, which
  serves `Tests/Fixtures`. The app starts on the mock with the launch argument
  `-HubMock 1`, which is how UI tests, previews and screenshots run without a server.
- **Mock mode and the fixtures ship in Release on purpose**: they are the demo mode for
  TestFlight, App Review and anyone without a hub. "Essayer la démo" (Try the demo) on
  the welcome screen turns it on (`HubStore.DemoMode`, kept in the app's own defaults, so it
  lasts across launches): `MockOptions.demo`, the fixtures moved to now, every feature shown
  (the mock `/about` lists none to hide, the mock `/features` has them all on), a banner over
  every list, and "Quitter la démo" (Leave the demo) in Réglages and in the banner, back to
  the welcome screen. A pairing link received in the demo leaves it first. `mode.isDemo`
  tells it from `-HubMock 1`, which stays unlabelled for screenshots. Its device settings
  live in their own defaults domain, wiped when the demo starts and ends. `HubAPI` depends on
  `HubFixtures`, so the fixture JSON and images are in the app bundle. The component
  gallery is different: `HubDesignGallery` is linked in every configuration (XcodeGen has
  no per-configuration package product), but `LineupApp` imports it and honours the
  `-Gallery…` arguments in Debug only; its `MacSnapshot` helper (and its `dlsym` lookup)
  compiles in Debug only, so a store build does not carry it.
- **Privacy manifests**: `App/Shared/Resources/PrivacyInfo.xcprivacy` and one in each
  extension (`Extensions/Widgets`, `Extensions/NotificationService`) declare the required-
  reason APIs used (UserDefaults `CA92.1`, `1C8F.1`; file timestamps `C617.1`). The app's
  manifest declares one collected type: the hash of the push token the publisher's push
  relay keeps, as a Device ID, not linked, not tracking, for App Functionality
  (`AppStore/privacy-labels.md`). The extensions collect nothing.

## 7. Keychain and security

- `KeychainStore` holds the device token and the server host: service
  `$(LINEUP_KEYCHAIN_SERVICE)` (default the bundle id), account `pairing`, accessible after first unlock, this device only, never
  synchronised, in the shared access group so the extensions can call the API. The app
  shell decides paired or unpaired from the throwing `pairing()`: an error (a background
  launch before the first unlock, a missing entitlement) is not "unpaired". `token()`,
  which reads every error as `nil`, is for the request path only.
- **A Mac build must be signed with the team to pair.** The items live in the data
  protection keychain (`kSecUseDataProtectionKeychain`), which needs a keychain group or an
  application identifier. The default local Mac build (`LINEUP_SIGNED = NO`, ad hoc,
  `LineupMacLocal.entitlements`) has neither: checked on 2026-11-28, `SecItemAdd` from an ad
  hoc signed binary returns `errSecMissingEntitlement` (-34018). That build runs in mock
  mode only; `KeychainError.isMissingEntitlement` lets the pairing screen say "build
  non signée : impossible d’enregistrer l’appairage" instead of failing silently.
- **Onboarding** (`Features/Onboarding`): Bienvenue, then **the hub's address**, then the
  pairing, the permissions and the first space. The address step takes an https address
  (`http://` is refused, except a loopback development server) and checks it is a hub before
  anything else: `GET /hub/v1/about` (no token) answers with the assistant's name, or, on a hub
  without that route, any answer in the hub's error envelope proves it, and
  `POST /devices/pair` with an empty body (`422 invalid`, which costs no pairing attempt) is
  the last probe (`PairingModel.probe`). A hub found becomes the server a bare code pairs
  with. "J’ai déjà un lien d’appairage" skips the step: a link carries its own host.
- Pairing: `lineup://pair?host=&code=` or `hub://pair?host=&code=` (QR, link or pasted) →
  confirmation showing the host → `POST /devices/pair` → token stored → first sync. Both
  schemes are registered by every build, so a pairing link works for any hub and any bundle
  id. Unpairing deletes the token, the cache and the local state, and calls
  `DELETE /devices/{me}`.
- **What the hub serves.** `HubCapabilities` (app side) keeps `GET /about`'s
  `assistant_name` (shown on the assistant's tab, sidebar item and Réglages section; default
  "Assistant"; sentences in the catalogs say "l’assistant") and which feature groups the hub
  serves. When `/about` lists `features`, the rest are hidden; otherwise a feature's root list
  answered `404 not_found` by the hub itself (`FeatureWatchingClient`, `HubFeature`) hides
  its places, tabs and sidebar items until it answers again. A bare `404` from a proxy hides
  nothing. Mock mode serves every feature.
- **Features turned off on the hub** (hub-api.md §2.5). The user turns an optional feature
  off and on again in Réglages › Fonctionnalités (`FeaturesSettings`, `GET /features`,
  `PUT /features/{name}`); `/about` then leaves it out. `/about` is read again at launch, back
  in the foreground, after a switch and on a silent push naming `features`. A missing feature
  hides everything of it: `Route.features` sends any screen of it (tab, link, notification,
  intent) to `FeatureOffView` ("turned off on your hub", with "Rallumer" when switchable);
  Aujourd'hui filters the overview (`Overview.offered`) and the hero; the compose menu, the
  palette, the Go menu, the Réglages sections and the row actions (send to the assistant, a
  coding job, add as a meal) drop it; its notifications keep no button
  (`NotificationCategory.actions(offering:)`). The missing set is written to the App Group
  (`FeatureAvailability`) so the widgets show "Coupée sur ton hub" and the intents refuse with
  `IntentFailure.turnedOff`; demo mode shows everything. Static Home Screen quick actions and
  App Shortcuts cannot be removed at run time: they land on `FeatureOffView` or the refusal.
- `AppLock`: optional Face ID / Touch ID gate on the Pro space (LocalAuthentication),
  re-armed after 5 minutes in the background.
- « Mes positions » (`Features/Settings/PositionHistoryView.swift`, docs/hub-api.md §15):
  its own gate (`PositionsGate`), always on, asked each time the screen opens and each
  time the app comes back to the front; the stays stay in the view's memory only, never
  in `CacheStore`. The map is an MKMapView (`StayMapView.swift`), for MapKit's clustering
  that SwiftUI's `Map` lacks; annotations change by difference as pages arrive.
- Text from PRs, issues and transcripts is shown as plain text or parsed markdown with
  links disabled for third-party content. Nothing from the server is evaluated.
- Widgets mark Pro titles `privacySensitive`.

### 7.1 Deep links and universal links

- **One parser.** `DeepLink` (`Navigation/DeepLink.swift`) reads the `hub://` links of
  DESIGN §3.6 and the universal links the assistant sends,
  `https://<LINEUP_LINK_HOST>/lineup/<kind>/<rest>?<query>`: `UniversalLink.hubURL(for:host:)`
  (`HubCore`, tested in `UniversalLinkTests`) turns the second into the first, and
  `/lineup` alone is `hub://today`. The Lineup web app (`web/lineup/`, served at
  `/lineup/`) uses the same paths, so a link the assistant sends opens this app on the iPhone and
  the Mac and the web app on any other computer.
- **What is refused.** Another host (only `LINEUP_LINK_HOST`, read from Info.plist
  `LineupLinkHost`), `http`, a port other than 443, a user or password, a path outside
  `/lineup`, a kind that is not plain letters. A universal link never pairs: `/lineup/pair`
  is refused whatever its case, and anything that would read as `.pair` is dropped, so
  only `hub://pair` from the system reaches the confirmation screen (§7, `AppModel.open`).
- **The shared link host.** The published app cannot be associated with each user's own
  hub, so its build sets `LINEUP_LINK_HOST` to the project's shared host (lineup-agent.tech,
  docs/site.md) and the hubs send `https://<LINEUP_LINK_HOST>/h/<hub host>/<kind>/<rest>`
  (`LINEUP_LINK_HOST` on the server, docs/hub.md). `UniversalLink.hubURL(forShared:host:pairedHost:)`
  reads it as the hub's own `https://<hub host>/lineup/<kind>/<rest>`, then as above, only
  when `<hub host>` is the paired hub (`AppModel.open` passes `savedHost`); any other hub's
  link is dropped. Pairing stays refused.
- **Where they arrive.** `ShellRoot` takes them in `onContinueUserActivity
  (NSUserActivityTypeBrowsingWeb)` and `onOpenURL`, on both platforms, and hands them to
  `AppModel.open(_:)` like any link from outside (held during onboarding). Inside the app
  (`InAppLinks`) a universal link to a screen opens in place; any other `https` link goes
  to the browser.
- **Optional.** The entitlement is off unless the build sets `LINEUP_UNIVERSAL_LINKS = YES`.
  `LINEUP_LINK_HOST` defaults to `lineup-agent.tech`, the published app's host, which must
  serve an `apple-app-site-association` naming the store build's team and bundle id; a
  self-built copy sets its own host or an empty one. With no host, `DeepLink` refuses every
  `https` link; either way the app works through `lineup://` / `hub://` alone.
- **The entitlement.** `com.apple.developer.associated-domains` = `applinks:$(LINEUP_LINK_HOST)`,
  in `LineupLinks.entitlements` and `LineupMacLinks.entitlements`, used only when universal
  links are on; the unsigned Mac build (`LineupMacLocal.entitlements`) has none, as an ad hoc
  signature cannot carry it. The App ID needs the Associated Domains capability, which
  automatic signing with `-allowProvisioningUpdates` adds, and the hub must serve an
  `apple-app-site-association` naming the build's team and bundle id.

## 8. Background refresh and notifications

- **Silent push** (`content-available`): `LineupApp` refreshes the resources named in
  `hub.changed`, removes the notifications in `hub.cleared`, then reloads the widget
  timelines.
- **iOS**: `BGAppRefreshTask` (`$(LINEUP_BUNDLE_ID).refresh`) refreshes the overview
  and reschedules itself. **macOS**: a 5-minute timer while the app or the menu bar
  extra runs, plus `NSBackgroundActivityScheduler`.
- **Foreground**: refresh on activation when the snapshot is older than 60 seconds, and
  on pull to refresh or ⌘R (`POST /refresh`, then reload).
- **Remote notifications**: registration sends the APNs token, the environment (sandbox
  for debug builds, production for TestFlight and release) and the category preferences
  with `PUT /devices/me/push`. Categories and their actions are declared in
  `Services/Notifications`; an action runs an App Intent that calls the API without
  opening the app (Fait, Acquitter, Répondre with text input).
- **Who sends the pushes.** The app always registers its APNs token with its own hub, with
  its bundle id (the APNs topic) and the environment of the build (`development` for Debug,
  `production` for Release, `LINEUP_APS_ENVIRONMENT`); nothing else changes app-side.
  - **A copy you build and sign yourself** gets pushes from your hub with **your own** APNs
    key (an `.p8` of your Apple developer team, set on the hub), for your bundle id.
  - **The published app** (built and signed by its publisher) can only receive pushes signed
    with the publisher's key, which no hub operator holds: the hub hands those pushes to the
    **push relay hosted by the publisher** (`https://lineup-agent.tech/relay/v1`, the hub's
    default when it has no key of its own), which signs and forwards them to APNs. The relay
    sees the device token and a relayed payload: a generic alert, the event's category, a
    badge, and `ref`; never a title, a body or an item (docs/hub-api.md §11.4).
  The hub's side (which key, or the relay's address) is the hub's setting, not the app's.
- **Notification Service Extension**: for an Azure DevOps notification it calls
  `GET /notifications/{n}` and replaces the generic text, unless the device hides Azure DevOps
  titles. On any failure the generic text stays. A push the hub sent through the push relay
  (docs/hub-api.md §11.4) carries `relay_hub` and `ref` instead of `hub`
  (`HubIntents.PushSource`): it is the paired hub's only when `relay_hub` equals the id kept
  with the pairing (`KeychainStore.Pairing.relayHub`, from the answer to
  `PUT /devices/me/push`, or `GET /about` sent with the device token, asked again once when
  a push names another id; kept only when the paired host is https). Then `ref` is fetched
  like `n`, and the `hub` object is written into the notification so a tap and the buttons
  work as for a direct push. Another hub's push shows a fixed line with no sound, badge or
  buttons (the extension cannot hide it without the filtering entitlement), is not
  presented while the app is in front, and its silent pushes are ignored; a relayed silent
  push from the paired hub refreshes every list.
- **Local notifications**: timers (AlarmKit when authorised, else a time-sensitive
  notification at the end instant) and workout phase changes while backgrounded. Both
  are rescheduled on pause, resume and cancel.
- **Live Activities**: started and updated locally by `WorkoutEngine` and `TimerEngine`;
  their buttons are App Intents (`LiveActivityIntent`). Countdowns use system timer
  text, so no push is needed.
- **Location** (iOS, `Services/Location/LocationService`): off by default, turned on in
  Réglages › Appareils › Position. `CLLocationManager` significant location changes and
  region monitoring over the hub's zones (`GET /location/zones`, 20 at most) only, never
  continuous updates: both relaunch the app in the background, which sends `PUT /location`
  or `POST /location/transitions` and goes back to sleep. The toggle asks When in use, then
  "Toujours" (`NSLocationWhenInUseUsageDescription` and
  `NSLocationAlwaysAndWhenInUseUsageDescription` in `App/iOS/Info.plist`; nothing in the
  entitlements). Neither service needs the `location` background mode, which is only for
  continuous updates in the background: App Review rejects a declared mode the app does not
  use (guideline 2.5.4), so it stays out of `UIBackgroundModes`. Turning it off calls
  `DELETE /location`. `DeviceSettings.shareLocation` holds the choice, app-only.
  Every report goes through `HubCore.LocationOutbox`, kept in the app's defaults: a
  failed one stays queued and is sent again at the next event, when the app becomes
  active, or after 30 s to 15 min while it runs (a `422` is dropped), each flush under a
  background task. Crossings come from region states (`didDetermineState`, compared with
  the state last seen per zone, the first one only recorded), and a region already
  monitored with the same centre and radius is never registered again, which would reset
  its state. A fix not newer than the last one sent (the cached fix iOS hands out when
  monitoring starts) is not sent. That cached fix can be hours old and significant changes
  stay silent until the iPhone moves several hundred metres, so whenever the app comes to
  the front (at most every 5 minutes) it asks for one current fix (`requestLocation()`,
  sent with `source: "manual"`). Réglages shows the last success, the count waiting and
  the failure, with « Réessayer ».
  Lieux, the last row of the Perso hub (iPhone) and a sidebar item (Mac), and Réglages ›
  Appareils › Lieux surveillés (`Features/Settings/PlacesSettings`, iOS and macOS; Lieux puts
  the Position section of Réglages › Appareils, `LocationSharingSection`, above it) list the
  zones with the tasks waiting for each, add, change and delete the app's own places (a
  map to move under the pin, a radius) and the tasks (arriving or leaving, one place or
  several, title, what the assistant does), and start a task at once to try it (`/location/zones`, `/location/tasks`, `POST /location/tasks/{id}/run`). Each row has
  its switch (`PUT /location/tasks/{id}/enabled`, flipped at once and put back when the hub
  refuses); a task of several places shows under each. The hub's departure check
  (`builtin`) sits under home with its switch only. After a change of the places the
  iPhone re-reads the zones it watches.
- **Assistant** (the assistant's tab on iPhone and sidebar item on Mac, `AssistantHome`, and Réglages › Assistant,
  iOS and macOS, a section of its own between Perso and Sécurité): three screens that read
  and write the hub directly, like Lieux surveillés, with no store and no cache. `Features/Settings/FollowUpsSettings` (Relances,
  `/followups` and `/followups/settings`: the switch, the default wait, each follow-up with
  its status, its day moved, or dropped), `SentinelSettings` (Sentinelle, `/sentinel` and
  `/sentinel/devices`: the rules' switches and what each lacks, the latest alerts read
  only, the devices marked known or unknown, renamed or forgotten) and
  `ApprovalsSettings` (Autorisations, `/autonomy`: the switch and threshold, the grants
  revoked, what is counted, declined patterns granted with an `Idempotency-Key`), and, while
  the hub serves `mail_send`, `MailSendSettings` (Envoi des mails, `/mail/send/accounts` and
  `/mail/send/activity`: each mailbox's switch, the sends). Models in
  `HubCore/Models/FollowUps.swift`, `Sentinel.swift`, `Autonomy.swift`, `MailSend.swift`; routes in
  `Routes.FollowUps`, `Routes.Sentinel`, `Routes.Autonomy`, `Routes.MailSend`; the mock in
  `MockServer+Assistant.swift` and `MockServer+MailSend.swift`. An email to send is a proposal
  approved alone (`Features/Chat/EmailProposal.swift`): its own tap, never a selection, then
  `POST /mail/send/holds/{hold}/cancel` while the hub holds it. The go names the card's
  `digest` as the item's `email` (`ChatProposalSelection`; a decline never does); an email
  that decodes to `nil` (no valid digest, a field missing, any file unreadable) is never
  approved from the app, only declined. Switches and steppers answer at once and are put back on a
  refusal. Names, subjects, device names and the rules' folder names come from outside and
  are shown with `Text(String)`, never as Markdown. `AssistantErrorRow` says « off on the hub »
  for a `404` or `503 disabled`, and words `409 closed`, `409 too_many`, `503 storage` and
  a `422` in French. `-SettingsOpen followups|sentinel|approvals|mailsend` opens one in mock mode.
- **Audio**: `AVAudioSession` category `.playback` with `.duckOthers` while a workout
  runs; `AVSpeechSynthesizer` for cues; Core Haptics for patterns.

## 9. Commands

Requirements: Xcode 27.2 at `/Applications/Xcode.app`, `brew install xcodegen`.

**Every `xcodebuild`, `xcrun` and `swift` command runs with
`DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer`.** Another Xcode may be the
selected one on this Mac, and an app built with an SDK older than 27.1 does not get the
iPhone Duo's system layout. Export it once per shell; the blocks below assume it.

Everything is done from the command line. Nobody is at the Mac during an agent's run:
no Device Hub window, no Simulator window, no screen recording permission.

### 9.1 Build and test

```sh
export DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer
cd apple                                   # in the agent's own worktree
DD="$PWD/build/DerivedData"                # per worktree, so per agent; gitignored

# Logic, API client, cache and design tokens, on the Mac, no simulator
swift test --package-path Packages/HubKit

# Generate the Xcode project (never commit Lineup.xcodeproj)
xcodegen generate

# iOS (Simulator) and macOS
xcodebuild -project Lineup.xcodeproj -scheme Lineup-iOS \
  -destination "platform=iOS Simulator,id=$DUO" -derivedDataPath "$DD" build
xcodebuild -project Lineup.xcodeproj -scheme Lineup-macOS \
  -destination 'platform=macOS' -derivedDataPath "$DD" build

# The iPhone shell driven as a user would (UITests/iOS, on the mock): one Back per screen,
# under the system's "Autre" tab too; on an iPhone and an iPad clone (§9.2)
xcodebuild -project Lineup.xcodeproj -scheme Lineup-iOS-UITests \
  -destination "platform=iOS Simulator,id=$IPHONE" -destination "platform=iOS Simulator,id=$IPAD" \
  -derivedDataPath "$DD" test
```

- **DerivedData is `<worktree>/apple/build/DerivedData`**, always passed with
  `-derivedDataPath`. Agents work in parallel, each in its own worktree: a shared
  DerivedData would make them overwrite each other's build. The built apps are
  `$DD/Build/Products/Debug-iphonesimulator/Lineup.app` and
  `$DD/Build/Products/Debug/Lineup.app`.
- `apple/build/` is in `.gitignore` (and so is the generated `apple/Lineup.xcodeproj`).
  An agent deletes its `DerivedData` when it finishes; it is several gigabytes.
- Disk: if `df -h /System/Volumes/Data` shows under 8 GB free, stop building and report.

### 9.2 Simulators

Two device types matter, both on the iOS 27.2 runtime:

| Role | Device | How an agent gets one |
|---|---|---|
| iPhone Duo, both layouts | "iPhone Duo", base simulator `5283BDD0-6488-4F58-91F5-32267BFBBC6D` | `xcrun simctl clone 5283BDD0-6488-4F58-91F5-32267BFBBC6D lineup-<id>` |
| A plain iPhone, to check nothing depends on the Duo | "iPhone 18 Pro" | `xcrun simctl create lineup-<id>-18pro "iPhone 18 Pro" com.apple.CoreSimulator.SimRuntime.iOS-27-2` |

An agent never boots the base simulator or another agent's: it clones, uses its clone
by UDID, and deletes it at the end (`xcrun simctl shutdown <udid>; xcrun simctl delete
<udid>`). `clone` prints the new UDID; keep it in `$DUO`. The first boot of a clone
takes about 30 seconds (`xcrun simctl bootstatus "$DUO" -b` waits for it and may print
"Data Migration Failed": the clone works anyway).

```sh
DUO=$(xcrun simctl clone 5283BDD0-6488-4F58-91F5-32267BFBBC6D lineup-a9)
xcrun simctl boot "$DUO"; xcrun simctl bootstatus "$DUO" -b
xcrun simctl install "$DUO" "$DD/Build/Products/Debug-iphonesimulator/Lineup.app"
xcrun simctl launch "$DUO" org.example.lineup -HubMock 1
```

`-HubMock 1` starts the app on `MockHubClient` (§6). A screen deep in the app is
reached with the launch arguments the shell reads in mock mode, since nothing can tap
from the command line: `-HubRoute <deep link>` to start on a route
(`-HubRoute hub://pr/widgets-412-117f2240`, the ids are the fixtures'), `-HubSheet <name>`
to start with a sheet presented, `-HubFeature <name>` for a feature's list. Do not use
`xcrun simctl openurl`: on this runtime it raises a system "Open in Lineup?" prompt that
nothing can confirm without a tap, and that stays over every later capture.
The mock moves its fixtures to the real now by default, so ages and "today" depend on
the hour of the run; screenshots meant to be compared add `-HubMockClock fixed`
(Thursday 26 November 2026, 15:30 in Paris). The error states of DESIGN §10 come from
`-HubMockScenario offline|failing|unpaired|empty`, or per route from `-HubMockFail` with
an optional API code or bare status per pattern:
`-HubMockFail "PUT /reminders/*=changed_elsewhere,POST /meals=too_large,GET /dev=rate_limited,GET /overview=503"`
(no code means `502 upstream`; an injected `changed_elsewhere` carries the item as it is
now). An unknown mock value, a key with no value and a key in the wrong case
(`-hubmock`) are logged and ignored.
The fixtures are written part in French, part in English, as the tests read them.
`-HubMockLanguage fr|en|es|zh-Hans` serves them in one language, and `-HubMockLanguage app`
in the app's own, which is what the App Store screenshots and the demo a person chooses
use: each shown string is swapped for its line in `Tests/Fixtures/demo-words/<language>.json`,
ids and API values stay as written. A string added to the fixtures, or a sentence the mock
writes itself (`words("…")`), needs its line in every table; `MockWordsTests` checks that
the tables agree.

### 9.3 Folded and unfolded on the iPhone Duo simulator

What was found on 2026-11-27 (Xcode 27.2, `simctl` and `devicectl`):

- The Duo simulator has two built-in displays: **display 1** (`LCD`, 1398 × 2034 px,
  the cover display) and **display 3** (`LCD-1`, 2007 × 2853 px, the inner display).
  `xcrun simctl io "$DUO" enumerate` and `xcrun devicectl device info displays
  --device "$DUO"` list them.
- **A clone boots folded**: display 1 is the active one and display 3 stays black.
- **There is no command to fold or unfold.** `simctl` has no fold, pose or hinge
  subcommand; `simctl io … screenConfig --display=3 power on` turns the panel on
  without moving the system to it (and leaves the simulator hung until it is rebooted:
  do not use it); `devicectl device orientation set` only rotates; `devicectl` can
  read the hinge angle of a device but not set it. Poses are set by hand in the Device
  Hub window, which an agent does not have.
- **`simctl io … screenshot` needs `--display`** on this device. Without it the command
  fails with "Cannot choose between 2 displays".

So the two layouts are captured this way:

```sh
SHOTS="$PWD/build/screenshots/<id>"; mkdir -p "$SHOTS"

# FOLDED: the real cover display of the Duo clone
xcrun simctl ui "$DUO" appearance light        # or dark
xcrun simctl io "$DUO" screenshot --display=1 "$SHOTS/today-folded-light.png"

# UNFOLDED (stand-in): a resizable app session at the size of the inner display.
# It moves the frontmost app to the simulator's "Resizable" display (display 5)
# and keeps running until it is interrupted.
xcrun devicectl device appResize start --device "$DUO" --preferred-size 626x890 &
RESIZE=$!; sleep 7
xcrun simctl io "$DUO" screenshot --display=5 "$SHOTS/today-unfolded-light.png"
kill -INT $RESIZE; sleep 2                     # the app goes back to the cover display

# UNFOLDED, landscape: the two-pane layout. Start a new session at that size.
xcrun devicectl device appResize start --device "$DUO" --preferred-size 890x626 &
RESIZE=$!; sleep 7
xcrun simctl io "$DUO" screenshot --display=5 "$SHOTS/today-unfolded-landscape-light.png"
kill -INT $RESIZE; sleep 2
```

- The app must be in the foreground before `appResize start`, which otherwise fails
  with "There is no foreground application to move to the resizable display". Launch,
  wait a few seconds, then start the session.
- Start a new session for each size. `appResize set` on a running session gave a
  screenshot of the wrong size.
- The expected sizes are 1398 × 2034 px (folded), 1878 × 2670 px (unfolded) and
  2670 × 1878 px (unfolded, landscape); check them with `sips -g pixelWidth -g
  pixelHeight`. A black or wrongly sized picture is a failed capture, not a result.
- **What the stand-in is and is not.** It gives the app the inner display's size and
  the system's horizontal bars, and `ArrangementView` splits in landscape as it should.
  It has no status bar and no hinge, it reports a compact horizontal size class, and
  it cannot show the half-folded pose or anything the system does only on the real
  inner display. Those points are listed in DESIGN §19.6 and wait for the device.
- Text size: `xcrun simctl ui "$DUO" content_size accessibility-large` (and back to
  `large`). Dark mode: `xcrun simctl ui "$DUO" appearance dark`.
- An "iPhone 18 Pro" simulator is not a stand-in for the folded Duo: it has no side
  strip. It is used once per screen to check the plain iPhone layout
  (`xcrun simctl io <udid> screenshot <file>`, no `--display` needed).

### 9.4 Mac screenshots

`screencapture` and window capture need the screen recording permission, which nobody
can grant during a run. The Mac app is captured from a test target instead.

- `SnapshotTests/MacSnapshots` is a unit-test bundle hosted by `Lineup-macOS`. For each
  screen it builds the same root view the app shows (sidebar, list, detail, on
  `MockHubClient`), renders it with `MacSnapshot` at 1280 × 800 pt, scale 2, in the
  light and the dark colour scheme, and adds the PNG to the test as an attachment
  named `<screen>-mac-<light|dark>.png`.
- The app is sandboxed, so the test cannot write into the worktree. The pictures are
  taken out of the result bundle:

```sh
rm -rf "$PWD/build/mac-snapshots.xcresult"
xcodebuild -project Lineup.xcodeproj -scheme Lineup-macOS-Snapshots \
  -destination 'platform=macOS' -derivedDataPath "$DD" \
  -resultBundlePath "$PWD/build/mac-snapshots.xcresult" test
xcrun xcresulttool export attachments \
  --path "$PWD/build/mac-snapshots.xcresult" --output-path "$SHOTS"
```

- The helper is `MacSnapshot.png(of:size:colorScheme:settle:)` (`HubDesignGallery`); A7
  wrote the first snapshots, so feature items only add one line per screen. It throws
  instead of returning a doubtful picture.
- **Route, as run on 2026-11-28 (macOS 27.2).** The view is hosted in an `NSHostingView`
  inside a titled window with a unified toolbar, placed off every screen, run for
  `settle` seconds (1.2 by default; scripted demos pass more), then read back from the
  window server with `CGWindowListCreateImage` for that one window. An app may always
  read its own windows, so no permission is needed; the Swift overlay marks the function
  unavailable, so the helper loads the C symbol, and throws `compositorUnavailable` if a
  later macOS drops it. `ImageRenderer` (`route: .imageRenderer`) and
  `cacheDisplay(in:to:)` were dropped for screens: they leave the glass and vibrant layers
  blank, which gave a white pill for the selected toolbar segment, a white strip above the
  sidebar in dark and an empty white sidebar.
- **Known artifact: the window is drawn as a background window.** An unattended run cannot
  activate the app while another app is frontmost (cooperative activation since macOS 14:
  `activate()`, `activate(ignoringOtherApps:)` and `NSRunningApplication.activate` are all
  refused), so the window never becomes key. Traffic lights are grey, the selected
  sidebar row and the selected segment are grey instead of tinted, and a prominent button
  takes the system's inactive look. That is also how the Mac app looks most of the day
  beside other apps, so a screen must read well in it. Tests that are run by someone at
  the Mac can pass `requireKeyWindow: true` to get the active look or a failure.
- The gallery test opens each page on each of its anchors and fails when two anchors of a
  page give the same picture. Pages that are lists start at the anchor's group instead of
  scrolling to it (a list's scroll does not reliably take effect before the capture).

### 9.5 Where screenshots go, and what is required

`<worktree>/apple/build/screenshots/<agent id>/<screen>-<folded|unfolded|mac>-<light|dark>.png`
(`-unfolded-landscape-` for the two-pane layout, and a `-ax` suffix for the large text
size). Every screen an item adds is captured folded, unfolded and on the Mac, in light
and dark, and the agent looks at each picture before calling the screen done.

### 9.6 CI and release

CI: `.github/workflows/apple.yml`, triggered only by changes under `apple/`, runs on
GitHub's `macos-latest` runner: it picks the newest Xcode there, then runs `swift test`,
`xcodegen generate` and the two unsigned `xcodebuild … build` commands. The app needs Xcode
27.2 (the iOS and macOS 27 SDKs); while the runner image has an older one (26.6 on
2026-12-05) the job skips the build with a warning, so CI does not compile the app yet.

A signed build for your own devices or TestFlight: set `Config/Signing.xcconfig` (§0) and
archive `Lineup-iOS` in Xcode, or use Xcode Cloud. `ci_scripts/ci_post_clone.sh` makes what
the repository does not hold for Xcode Cloud: it installs XcodeGen, writes
`Config/Signing.xcconfig` from the workflow's environment variables (`LINEUP_TEAM_ID`
required; `LINEUP_BUNDLE_ID`, `LINEUP_APP_GROUP`, `LINEUP_KEYCHAIN_SERVICE`, `LINEUP_ID_PREFIX`,
`LINEUP_LINK_HOST` and `LINEUP_UNIVERSAL_LINKS` optional, §0), generates
the project and copies HubKit's `Package.resolved` into it, since Xcode Cloud resolves no
package by itself. No key lives in the repository. The testers' "What to test" comes from
`apple/TestFlight/WhatToTest.fr-FR.txt` (Xcode Cloud reads `TestFlight/` next to the
project); TestFlight drops notes over 1,000 bytes.

## 10. Coding conventions

- English everywhere in code, comments, commits and docs. French only in user-facing
  strings, never typed inline in a view. Plurals use the catalog.
- **One string table per feature.** `Features/<X>/` owns `<X>.xcstrings`
  (`Features/Reminders/Reminders.xcstrings`, `Features/Knowledge/Knowledge.xcstrings`)
  and reads it with `String(localized: "reminders.empty", table: "Reminders")`, or
  `Text("reminders.empty", tableName: "Reminders")`. Keys are lower-case, dotted, and
  start with the feature's name. A feature agent edits its own table only, so two
  agents never merge the same catalog. `HubDesign/Common.xcstrings` (table `Common`,
  in the package's bundle) holds only what several features share: the status words,
  "Annuler", "Enregistrer", "Réessayer", relative ages, and `ErrorCopy`. It is written
  by A6 and closed after A7; a feature that misses a shared word keeps it in its own
  table and says so in its report. Extensions have their own tables
  (`Widgets.xcstrings`, `NotificationService.xcstrings`, `Share.xcstrings`). `HubCore/Resources/Core.xcstrings`
  (table `Core`, written by A3) holds the words of the ported logic (durations, phases,
  efforts, feelings, moments, day titles); it is read through a wrapper, so every entry is
  marked `"extractionState": "manual"`, and `Package.swift` carries
  `defaultLocalization: "fr"` and `resources: [.process("Resources")]` on `HubCore`.
- Duo APIs (`ArrangementView`, `toolbarVerticalEdge`, `toolbarVerticalBehavior`,
  `presentationPlacement`, `axisBehavior`) exist from iOS 27.1 while the deployment
  target is 27.0. They are used behind `#available(iOS 27.1, *)` in `HubDesign` only
  (`AdaptivePanes`, the `ScopePicker` placement, `inspectorSheet()`); a feature view
  never writes the check itself.
- A screen that lays itself out from its own size reads it through `MeasuredWidth` and
  `.measuresWidth(_:)` (`HubDesign`): the width alone, a gap around each breakpoint, applied
  after the layout pass and held while it keeps flipping. Never `onGeometryChange` into the
  screen's own state, nor a width compared with the height: on the unfolded Duo the height
  moves with the bars, and the layout then loops until the watchdog kills the app.
  `LayoutLoopsGuardTests` fails on a new `onGeometryChange` outside its short list.
- Comments only where the logic is hard to follow. Types and functions explain
  themselves.
- No colour literal, font size or spacing number in a feature view: use `HubDesign`
  tokens (`Color.hub.tint`, `Font.hub.rowTitle`, `Spacing.m`). SF Symbols only.
- Views are small and take values, not stores, below the screen level. Every screen has
  a preview built on `MockHubClient` fixtures, in light and dark.
- Every toolbar item is a `Label` with a title and an SF Symbol, in a semantic
  placement, so the system can move it into the Duo's side strip (DESIGN §19.2).
- Every interactive element has an accessibility label; rows expose their swipe actions
  as accessibility custom actions; text uses system text styles only.
- `HubCore` has no `import SwiftUI`, `HubAPI` no `import HubStore`. Dependencies point
  one way: `HubDesign → HubCore`; `HubAPI → HubCore`; `HubStore → HubCore, HubAPI`;
  `HubIntents → all four`; app and extensions → everything.
- Concurrency: UI state on `@MainActor`; `HubClient`, `CacheStore`, `Outbox` are actors;
  models are `Sendable` structs. No completion handlers, no Combine.
- Tests: every ported `plan.js` function keeps its JavaScript test cases; every model
  decodes its fixture; every store has a test with the mock client (cached, fresh,
  failed, offline write).
- Commits: Conventional Commits, scope `hub` (`feat(hub): workout runner`). Branches:
  `feat/hub/<short-description>`.

## 11. Languages

The app speaks French, English, Spanish and Simplified Chinese (`HubLanguage.supported`:
`fr`, `en`, `es`, `zh-Hans`). Every catalog keeps
`sourceLanguage: fr` and has an entry for each supported language, the App Intents'
`Localizable.xcstrings`, the Siri phrases' `AppShortcuts.xcstrings` and each app's
`InfoPlist.xcstrings` included; `CatalogTests` fails on a key missing a language or whose
arguments differ from French.

- **Which language.** `HubLanguage` (HubCore) takes the one `Bundle.main` picked from the
  person's languages, so Settings › Lineup › Language works, and English when none of theirs
  is offered (`developmentLanguage: en`). Every lookup reads `Bundle.inAppLanguage`, the
  bundle's `.lproj` for that language, so the package's tables always agree with the app's.
- **Formats.** `Locale.hub` is the app's language with the person's region: dates, numbers,
  plurals and lists come from the platform (`formatted(.list(type: .and))`, not "et"). Only
  French keeps its own clock times ("18 h 30", `Formatters.time`); elsewhere they are the
  locale's ("6:30 PM"). Scenes, widgets and Live Activities set `.environment(\.locale, .hub)`.
- **Grammar.** `French.before` (« d’Alma », « qu’Alma ») is French only; copy that puts the
  assistant's name after a word goes through `AssistantName.of`/`.that`, which give "Alma’s"
  in English and the bare name in other languages, as the web's `assistantPossessive` does.
- **Hub.** The app sends its language as `?lang=` (features, main channels) and as the push
  registration's `locale`; text the hub writes stays in the hub's language.
- **Tests.** A process with no catalog of the app's (`swift test`) speaks French, the
  language the tests were written in; `HubLanguage.$pinned.withValue("en") { … }` reads
  another one in a test. The snapshot and UI test schemes run in French (`language: fr`).
- **Not translated.** The palette's and the menu bar's quick reminders ("rappel demain 9h")
  parse French words only; the other languages' placeholders do not promise them.

## 12. Share extension

Lineup is in the system's share sheet (Photos, Files, Safari, Mail, the Finder…): `HubShare-iOS`
and `HubShare-macOS` (`Extensions/Share`, bundle id `$(LINEUP_BUNDLE_ID).share`, extension point
`com.apple.share-services`), embedded in each app like the widgets. What is shared goes to the
app's chat as the composer's import button sends it (hub-api.md §20.3), with a small field for a
word with it.

- **What it takes** (`Support/Info.plist`, `NSExtensionActivationRule`): text, one web link, up
  to four pictures or files, four attachments in all. The hub's limits apply before anything is
  sent (`ShareDraft.check`: 4 files, 10 MiB each, 15 MiB together, a voice message alone); a
  refused draft says why under the field and the button stays grey.
- **How it reads them** (`ShareLoader`): each `NSItemProvider` is a link, words or a file by the
  types it registers (`SharedItem.kind`, `HubIntents/Share`): a file URL is a file whatever else
  it says, a web address a link even when it also comes as text, plain text words, anything
  else a file. A picture in a format the hub and the model do not read (HEIC from Photos, a
  TIFF), or over the size limit, is re-encoded as JPEG, 2048 px on the long side (`ShareImage`,
  as the meal photos are). Every value crosses from the provider's callback as a String, a URL
  or Data.
- **What leaves** (`ShareDraft`): the words typed, then each link, then each shared text on its
  own line, cut at the chat's limit after the links; the files as the message's uploads. One
  `POST /chat/messages` with one idempotency key per sheet, so "Réessayer" never doubles a
  message the hub kept. Like the composer and unlike a widget's write, it goes now or not at
  all (`ShareSend`): nothing of it enters an outbox nobody would see from the sheet.
- **Pairing.** The extension reads the pairing from the shared Keychain and the App Group
  through `IntentRuntime.current()`, as the widgets and the notification service do: the same
  `Config/Extensions.entitlements` on iOS (App Group, Keychain access group), `ShareMac` or
  `ShareMacLocal.entitlements` on the Mac by `LINEUP_SIGNED`. No secret is written anywhere;
  the sheet says "not paired" when the Keychain holds none (or cannot be read, an unsigned Mac
  build), "chat turned off" when the hub does not serve `chat` (`FeatureAvailability`), and
  sends to the fixtures in demo mode. The assistant's name comes from `AssistantName.saved`.
- **Signing.** The `.share` App ID needs the App Groups and Keychain Sharing capabilities, as
  the `.widgets` and `.notifications` ones do; automatic signing registers it on the first
  signed build (`-allowProvisioningUpdates`, Xcode or Xcode Cloud). A manual profile needs one
  more for it.
- **Words** in `Extensions/Share/Share.xcstrings` (table `Share`, `ShareCopy`), four languages,
  checked by `CatalogTests`. The logic is tested in `HubIntentsTests/ShareTests`; the sheet
  itself was not run on a device from this repository yet.
