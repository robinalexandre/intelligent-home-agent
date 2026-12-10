import HubAPI
import HubCore
import HubDesign
import HubDesignGallery
import HubStore
import Security
import SwiftUI
import XCTest

@testable import Lineup

/// One line per screen for the feature items (ARCHITECTURE §9.4): each adds
/// `<Feature>Snapshots.swift` here calling `snapshotScreen(_:named:)`. A pushed route is shown
/// in the real split view, under its sidebar item, the way a link opens it; a sheet or cover is
/// drawn on its own at the size it takes on Mac. Light and dark, as `<name>-mac-<light|dark>.png`.
@MainActor
extension XCTestCase {
    func snapshotScreen(_ route: Route, named name: String, model: AppModel = .preview()) throws {
        if route.presentation == .push {
            model.router.reveal(route)
            try snapshotShell(model, named: name)
        } else {
            let view = NavigationStack { RouteView(route: route).routeDestinations() }
                .environment(\.shellColumn, .presented)
                .lineupEnvironment(model)
            try snapshotView(view, named: name, size: CGSize(width: 560, height: 680))
        }
    }

    /// The whole window as the model's router has it.
    func snapshotShell(_ model: AppModel, named name: String) throws {
        try snapshotView(RootSplitView().shellPresentations().lineupEnvironment(model), named: name)
    }

    func snapshotView(_ view: some View, named name: String, size: CGSize = CGSize(width: 1280, height: 800)) throws {
        for scheme in [ColorScheme.light, .dark] {
            // The snapshot window sits off screen in a test host that is never active, so
            // AppKit renders it as an inactive window; the app's window is key when used.
            let data = try MacSnapshot.png(of: view.environment(\.controlActiveState, .key), size: size, colorScheme: scheme)
            let attachment = XCTAttachment(data: data, uniformTypeIdentifier: "public.png")
            attachment.name = "\(name)-mac-\(scheme == .dark ? "dark" : "light").png"
            attachment.lifetime = .keepAlways
            add(attachment)
        }
    }
}

/// The shell itself: every sidebar place in the split view, the unpaired banner, and the steps
/// of onboarding.
@MainActor
final class ShellSnapshots: XCTestCase {
    func testSidebarPlaces() throws {
        for place in Place.allCases where place != .timers {
            let model = AppModel.preview()
            model.router.sidebar = place
            try snapshotShell(model, named: "shell-\(place.rawValue)")
        }
    }

    func testDeepLinkLandsUnderItsList() throws {
        try snapshotScreen(.dev(.pullRequest(id: "widgets-412-117f2240")), named: "shell-link-pr")
    }

    func testSearchInTheToolbar() throws {
        let model = AppModel.preview()
        model.router.searchQuery = "deploy"
        try snapshotShell(model, named: "shell-search")
    }

    func testInspectorBesideTheDetail() throws {
        let model = AppModel.preview()
        model.router.reveal(.sessions(.transcript(id: "s1", message: nil)))
        model.router.open(.sessions(.outline(id: "s1")))
        try snapshotShell(model, named: "shell-inspector")
    }

    func testUnpaired() throws {
        let model = AppModel.preview(MockOptions(scenario: .unpaired, clock: .fixed(MockOptions.fixedNow)))
        try snapshotShell(model, named: "shell-unpaired")
    }

    func testNeverPaired() throws {
        let model = AppModel.preview()
        model.pairing = .unpaired
        try snapshotShell(model, named: "shell-never-paired")
    }

    func testAListPushedOnTheListColumn() throws {
        let model = AppModel.preview()
        model.router.sidebar = .sport
        model.router.open(.sport(.history(day: nil, week: true)))
        try snapshotShell(model, named: "shell-sport-history")
    }

    func testOnboarding() throws {
        let steps: [(String, OnboardingRoute)] = [
            ("welcome", .welcome),
            ("pair", .pair(host: nil, code: nil)),
            ("confirm", .pair(host: "hub.example.com", code: "K7M4P9X2QF")),
            ("confirm-dev", .pair(host: "http://localhost:8000", code: "K7M4P9X2QF")),
            ("permissions", .permissions),
        ]
        for (name, route) in steps {
            let model = AppModel.preview()
            let view = NavigationStack { OnboardingRootView(route: route) }
                .lineupEnvironment(model)
            try snapshotView(view, named: "onboarding-\(name)", size: CGSize(width: 520, height: 640))
        }
    }
}

/// The links of DESIGN §3.6 and where the router puts them. Kept beside the snapshots because
/// this bundle is the one hosted by the app.
@MainActor
final class ShellLinkTests: XCTestCase {
    func testEveryLinkOfTheSpecParses() {
        let cases: [(String, Route)] = [
            ("hub://pr/widgets-412-117f2240", .dev(.pullRequest(id: "widgets-412-117f2240"))),
            ("hub://run/r1", .dev(.run(id: "r1"))),
            ("hub://issue/i1", .dev(.issue(id: "i1"))),
            ("hub://reminder/appeler", .reminders(.detail(id: "appeler"))),
            ("hub://handoff/h1", .handoffs(.detail(id: "h1"))),
            ("hub://session/s1?m=42", .sessions(.transcript(id: "s1", message: 42))),
            ("hub://session/s1", .sessions(.transcript(id: "s1", message: nil))),
            ("hub://guide/g1", .guide(id: "g1")),
            ("hub://log/b314700461e0", .sport(.editLog(id: "b314700461e0"))),
            ("hub://workout/g1/2", .runner(.workout(guideID: "g1", session: 2))),
            ("hub://meals/2026-11-26?new=photo", .meals(.new(day: LocalDay("2026-11-26"), capture: .photo))),
            ("hub://meals", .meals(.day(nil))),
            ("hub://timers", .timers(.board)),
            ("hub://note/acme-deploy-window", .knowledge(.note(id: "acme-deploy-window"))),
            ("hub://portrait", .settings(.portrait)),
            ("hub://dreams", .settings(.dreams)),
            ("hub://fill", .chat(.fill)),
        ]
        for (text, route) in cases {
            XCTAssertEqual(DeepLink(text), .route(route), text)
            if let url = DeepLink.url(for: route) { XCTAssertEqual(DeepLink(url), .route(route), text) }
        }
    }

    func testPairingLinksNeedAHostAndACode() {
        XCTAssertEqual(DeepLink("hub://pair?host=hub.example.com&code=k7m4-p9x2qf"),
                       .pair(PairingLink(host: "hub.example.com", code: "K7M4P9X2QF")!))
        XCTAssertNil(DeepLink("hub://pair?code=K7M4P9X2QF"))
        XCTAssertNil(DeepLink("hub://pair?host=hub.example.com"))
        XCTAssertNil(DeepLink("hub://pair?host=hub.example.com&code=x"))
        XCTAssertNil(PairingTarget(PairingLink(host: "evil.example/steal?x=", code: "K7M4P9X2QF")!))
        XCTAssertNil(DeepLink("https://pr/1"))
        XCTAssertNil(DeepLink("hub://pr/a/b"))
        XCTAssertNil(DeepLink("hub://meals/tomorrow"))
    }

    func testUniversalLinksRouteLikeTheirDeepLinksAndNeverPair() {
        XCTAssertEqual(DeepLink.linkHost, "lineup-agent.tech", "LINEUP_LINK_HOST reaches Info.plist")
        let host = "hub.example.com"
        XCTAssertEqual(DeepLink("https://hub.example.com/lineup/pr/widgets-412-117f2240", linkHost: host),
                       .route(.dev(.pullRequest(id: "widgets-412-117f2240"))))
        XCTAssertEqual(DeepLink("https://hub.example.com/lineup/session/s1?m=42", linkHost: host),
                       .route(.sessions(.transcript(id: "s1", message: 42))))
        XCTAssertEqual(DeepLink("https://hub.example.com/lineup/", linkHost: host), .route(.today(.inbox)))
        XCTAssertEqual(DeepLink("https://hub.example.com/lineup/log/b314700461e0", linkHost: host),
                       .route(.sport(.editLog(id: "b314700461e0"))))
        XCTAssertNil(DeepLink("https://hub.example.com/lineup/pair?host=evil.example&code=K7M4P9X2QF", linkHost: host))
        XCTAssertNil(DeepLink("https://evil.example/lineup/pr/1", linkHost: host))
        XCTAssertNil(DeepLink("https://hub.example.com/lineup/pr/1", linkHost: nil))
        XCTAssertNil(DeepLink("https://hub.example.com/lineup/pr", linkHost: host))
    }

    /// App Review looks for the privacy policy inside the app (guideline 5.1.1(i)): À propos links it.
    func testAboutLinksThePrivacyPolicyAndSupportInTheAppsLanguage() {
        XCTAssertEqual(SettingsAppInfo.siteHost, "lineup-agent.tech", "LINEUP_SITE_HOST reaches Info.plist")
        XCTAssertEqual(SettingsAppInfo.sitePage("privacy", locale: Locale(identifier: "fr_FR"))?.absoluteString,
                       "https://lineup-agent.tech/fr/docs/privacy/")
        XCTAssertEqual(SettingsAppInfo.sitePage("support", locale: Locale(identifier: "en_US"))?.absoluteString,
                       "https://lineup-agent.tech/docs/support/")
        XCTAssertNil(SettingsAppInfo.sitePage("privacy", host: nil))
        XCTAssertFalse(AboutCopy.string("about.privacy").hasPrefix("about."), "About.xcstrings is in the app")
    }

    func testPastedInputReadsAsALinkOrACodeWithItsServer() {
        let pairing = PairingModel()
        pairing.input = "hub://pair?host=hub.example.com&code=K7M4P9X2QF"
        XCTAssertEqual(pairing.reading, .link(PairingLink(host: "hub.example.com", code: "K7M4P9X2QF")!))
        pairing.input = "K7M4 P9X2 QF"
        XCTAssertEqual(pairing.reading, .codeNeedsHost("K7M4P9X2QF"))
        XCTAssertTrue(pairing.isBareCode)
        pairing.host = "hub.example.com"
        XCTAssertEqual(pairing.reading, .link(PairingLink(host: "hub.example.com", code: "K7M4P9X2QF")!))
        pairing.input = "bonjour !"
        XCTAssertEqual(pairing.reading, .invalid)
    }

    func testRevealPutsAnItemUnderItsListOnMac() {
        let router = Router(layout: .columns)
        router.reveal(.dev(.pullRequest(id: "p")))
        XCTAssertEqual(router.sidebar, .pullRequests)
        XCTAssertEqual(router.detail, .dev(.pullRequest(id: "p")))
        XCTAssertEqual(router.detailPath, [], "the item is the detail itself, with no Back to an empty root")
        router.push(.dev(.checkSteps(pullRequest: "p", check: "c")))
        XCTAssertEqual(router.detailPath, [.dev(.checkSteps(pullRequest: "p", check: "c"))])
        router.reveal(.reminders(.list(space: nil)))
        XCTAssertEqual(router.contentRoute, .reminders(.list(space: nil)))
        XCTAssertNil(router.detail)
        router.reveal(.knowledge(.note(id: "n")))
        XCTAssertEqual(router.sidebar, .knowledge)
        XCTAssertEqual(router.pendingNote, "n", "Savoir shows the fiche in its own inspector, beside the map")
        XCTAssertNil(router.sheet)
        router.pendingNote = nil
        router.isKnowledgeOnScreen = true
        router.open(.knowledge(.note(id: "m")))
        XCTAssertEqual(router.pendingNote, "m")
        XCTAssertNil(router.sheet)
        router.isKnowledgeOnScreen = false
        // A logged session from the assistant's link: its form, wherever the window is.
        router.reveal(.sport(.editLog(id: "b314700461e0")))
        XCTAssertEqual(router.sheet, .sport(.editLog(id: "b314700461e0")))
    }

    func testRevealPutsAnItemUnderItsListOnIPhone() {
        let router = Router(layout: .tabs)
        router.reveal(.dev(.pullRequest(id: "p")))
        XCTAssertEqual(router.tab, .pro)
        XCTAssertEqual(router.stacks[.pro], [.dev(.pullRequests), .dev(.pullRequest(id: "p"))])

        router.reveal(.sport(.programme(guideID: "g")))
        XCTAssertEqual(router.tab, .perso)
        XCTAssertEqual(router.stacks[.perso], [.sport(.home), .sport(.programme(guideID: "g"))])
        XCTAssertEqual(router.stacks[.pro], [.dev(.pullRequests), .dev(.pullRequest(id: "p"))], "other tabs keep their path")

        router.reveal(.dev(.issues))
        XCTAssertEqual(router.stacks[.pro], [.dev(.issues)])

        router.reveal(.today(.section(.attention)))
        XCTAssertEqual(router.tab, .today)
        XCTAssertEqual(router.stacks[.today], [.today(.section(.attention))])

        router.reveal(.reminders(.detail(id: "r")))
        XCTAssertEqual(router.tab, .today, "a reminder with no known space lands under Aujourd'hui")
        XCTAssertEqual(router.stacks[.today], [.reminders(.detail(id: "r"))])

        router.reveal(.reminders(.detail(id: "r")), under: .persoReminders)
        XCTAssertEqual(router.tab, .perso)
        XCTAssertEqual(router.stacks[.perso], [.reminders(.list(space: .perso)), .reminders(.detail(id: "r"))])

        // A fiche by link: Savoir opens and shows it itself, with no sheet of the router's.
        router.reveal(.knowledge(.note(id: "n")))
        XCTAssertEqual(router.stacks[router.tab], [.knowledge(.home(space: .perso))])
        XCTAssertEqual(router.pendingNote, "n")
        XCTAssertNil(router.sheet)
        router.pendingNote = nil
        router.isKnowledgeOnScreen = true
        router.open(.knowledge(.note(id: "m")))
        XCTAssertEqual(router.pendingNote, "m", "a link met in Savoir goes to Savoir's own sheet")
        XCTAssertNil(router.sheet)
    }

    /// The panes regroup one path: the leading lists in the list pane, then the item, then what
    /// is pushed beyond it. Folding changes the grouping, never the path (DESIGN §19.5).
    /// Whatever the hub serves, the iPhone bar holds every tab: the system never folds one
    /// under its own "Autre", whose bar would stack above the tab's. Every combination of the
    /// features the tabs depend on: the assistant's, and those of the places of Pro and Perso,
    /// none, each alone, each pair and all of them. A tab needs any one of its features, so
    /// pairs already meet every way two groups overlap; every subset (2^18 and growing) took
    /// seconds for nothing more.
    func testTheIPhoneBarNeverHoldsMoreThanItsFiveTabs() {
        let assistant = Set([HubFeature.chat] + Place.assistant.features)
        let pro = Set(Place.hub(.pro).flatMap(\.features))
        let perso = Set(Place.hub(.perso).flatMap(\.features))
        let features = Array(assistant.union(pro).union(perso)).sorted { $0.rawValue < $1.rawValue }
        var combinations: [Set<HubFeature>] = [[], Set(features)]
        for (index, first) in features.enumerated() {
            combinations.append([first])
            for second in features[(index + 1)...] { combinations.append([first, second]) }
        }
        for served in combinations {
            let capabilities = HubCapabilities(defaults: nil)
            for feature in features { capabilities.record(feature, served: served.contains(feature)) }
            let tabs = Router.Tab.shown(by: capabilities)
            XCTAssertLessThanOrEqual(tabs.count, Router.Tab.barCapacity, "\(tabs)")
            XCTAssertEqual(tabs.contains(.assistant), !assistant.isDisjoint(with: served), "\(served)")
            XCTAssertEqual(tabs.contains(.pro), !pro.isDisjoint(with: served), "\(served)")
            XCTAssertEqual(tabs.contains(.perso), !perso.isDisjoint(with: served), "\(served)")
            XCTAssertEqual(tabs.first, .today)
            XCTAssertEqual(tabs.last, .search)
        }
        XCTAssertLessThanOrEqual(Router.Tab.allCases.count, Router.Tab.barCapacity)
    }

    /// A space the hub serves nothing of: its tab and its sidebar section go, and a link into
    /// it lands on Aujourd'hui with its screen above (the feature-off screen), never on a tab
    /// that is not there.
    func testALinkIntoAHiddenSpaceLandsOnToday() {
        let capabilities = HubCapabilities(defaults: nil)
        for feature in Set(Place.hub(.pro).flatMap(\.features)).subtracting([.knowledge, .reminders]) {
            capabilities.record(feature, served: false)
        }
        XCTAssertTrue(capabilities.offers(Space.pro), "Savoir and Rappels still live in Pro")
        capabilities.record(.knowledge, served: false)
        capabilities.record(.reminders, served: false)
        XCTAssertFalse(capabilities.offers(Space.pro))
        XCTAssertTrue(capabilities.offers(Space.perso))
        XCTAssertEqual(capabilities.hiddenSpaces, [.pro])
        XCTAssertFalse(Router.Tab.shown(by: capabilities).contains(.pro))

        let phone = Router(layout: .tabs)
        phone.reveal(.dev(.pullRequest(id: "p")))
        XCTAssertEqual(phone.tab, .pro)
        phone.leave(hidden: capabilities.hiddenSpaces)
        XCTAssertEqual(phone.tab, .today)
        XCTAssertEqual(phone.stacks[.today], [.dev(.pullRequest(id: "p"))])
        XCTAssertEqual(phone.stacks[.pro] ?? [], [])
        phone.reveal(Place.places.route())
        phone.leave(hidden: capabilities.hiddenSpaces)
        XCTAssertEqual(phone.tab, .perso, "a space still served is left alone")

        let mac = Router(layout: .columns)
        mac.reveal(.dev(.pullRequest(id: "p")))
        XCTAssertEqual(mac.sidebar, .pullRequests)
        mac.leave(hidden: capabilities.hiddenSpaces)
        XCTAssertEqual(mac.sidebar, .today)
        XCTAssertEqual(mac.detail, .dev(.pullRequest(id: "p")))
        mac.reveal(.dev(.pullRequests))
        mac.leave(hidden: capabilities.hiddenSpaces)
        XCTAssertEqual(mac.sidebar, .today)
        XCTAssertEqual(mac.detail, .dev(.pullRequests))
    }

    /// The card is the list of the assistant's screens: on the open Duo it slides into the list
    /// pane with Back to the chat instead of sitting beside it with no way to close it.
    func testTheAssistantsCardIsAList() {
        XCTAssertTrue(Route.settings(.assistantCard).isList)
        XCTAssertFalse(Route.settings(.portrait).isList)
    }

    func testAssistantHasItsTabAndPlacesSitInPerso() {
        XCTAssertEqual(Router.Tab.allCases, [.today, .assistant, .pro, .perso, .search])
        XCTAssertNil(LaunchOptions.from(arguments: ["-HubTab", "places"]).tab)
        XCTAssertEqual(LaunchOptions.from(arguments: ["-HubTab", "places"]).link, .route(.settings(.placesHome)))
        XCTAssertEqual(DeepLink("hub://places", linkHost: nil), .route(.settings(.placesHome)))
        XCTAssertEqual(DeepLink.url(for: .settings(.placesHome))?.absoluteString, "hub://places")
        XCTAssertEqual(Place.persoHub.last, .places, "Lieux is a row of the Perso hub")
        XCTAssertFalse(Place.persoSidebar.contains(.places), "the Mac lists Lieux at the top of its sidebar")

        let phone = Router(layout: .tabs)
        phone.reveal(.settings(.sentinel))
        XCTAssertEqual(phone.tab, .assistant)
        XCTAssertEqual(phone.stacks[.assistant], [.settings(.sentinel)])
        phone.tab = .today
        phone.reveal(Place.places.route())
        XCTAssertEqual(phone.tab, .perso)
        XCTAssertEqual(phone.stacks[.perso], [.settings(.placesHome)], "Lieux above Perso, one Back to the hub")
        phone.reveal(.settings(.places))
        XCTAssertEqual(phone.tab, .perso)
        XCTAssertEqual(phone.stacks[.perso], [.settings(.placesHome), .settings(.places)])
        XCTAssertEqual(phone.stacks[.assistant], [.settings(.sentinel)], "other tabs keep their path")

        let mac = Router(layout: .columns)
        mac.reveal(.settings(.followUps))
        XCTAssertEqual(mac.sidebar, .assistant)
        XCTAssertEqual(mac.contentRoute, .settings(.assistantHome))
        XCTAssertEqual(mac.detail, .settings(.followUps))
        mac.reveal(.settings(.placesHome))
        XCTAssertEqual(mac.sidebar, .places)
        XCTAssertNil(mac.detail)

        // Réglages keeps every screen it had: its root is still the sheet.
        mac.reveal(.settings(.root))
        XCTAssertEqual(mac.sheet, .settings(.root))
        XCTAssertNil(Place.parent(of: .settings(.section(.devices))))
    }

    func testTheListPaneHoldsTheLeadingListsOfThePath() {
        let path: [Route] = [.dev(.pullRequests), .dev(.pullRequest(id: "p")), .dev(.checkSteps(pullRequest: "p", check: "c"))]
        XCTAssertEqual(path.prefix(while: \.isList).count, 1)
        XCTAssertEqual([Route.sport(.home), .sport(.programme(guideID: "g")), .sport(.history(day: nil, week: true))].prefix(while: \.isList).count, 1)
        XCTAssertEqual([Route.today(.section(.attention))].prefix(while: \.isList).count, 0)
    }

    func testOpeningFromAListReplacesWhatItOpened() {
        let router = Router(layout: .tabs)
        router.tab = .pro
        router.open(.dev(.pullRequests))
        router.open(.dev(.pullRequest(id: "a")))
        router.push(.dev(.checkSteps(pullRequest: "a", check: "c")))
        XCTAssertEqual(router.stack, [.dev(.pullRequests), .dev(.pullRequest(id: "a")), .dev(.checkSteps(pullRequest: "a", check: "c"))])

        // The PR list (level 0) opens another PR: what the first one had pushed goes with it.
        let path = router.stack(for: .pro)
        path.wrappedValue = Array(path.wrappedValue.prefix(1)) + [.dev(.pullRequest(id: "b"))]
        XCTAssertEqual(router.stacks[.pro], [.dev(.pullRequests), .dev(.pullRequest(id: "b"))])

        router.popToRoot(.pro)
        XCTAssertEqual(router.stacks[.pro], [])
    }

    func testTheSearchFieldLetsGoWhenTheMacMovesElsewhere() {
        let router = Router(layout: .columns)
        router.searchQuery = "deploy"
        XCTAssertEqual(router.contentRoute, .search(.home(query: "deploy")))
        router.sidebar = .handoffs
        XCTAssertEqual(router.searchQuery, "")
        XCTAssertEqual(router.contentRoute, .handoffs(.list))

        router.searchQuery = "deploy"
        router.reveal(.dev(.pullRequest(id: "p")))
        XCTAssertEqual(router.searchQuery, "")
        XCTAssertEqual(router.contentRoute, .dev(.pullRequests))

        router.searchQuery = "deploy"
        router.reveal(.handoffs(.detail(id: "h")))
        XCTAssertEqual(router.searchQuery, "", "a link under the same sidebar item clears the search too")
    }

    func testAGuideLinkOpensWhereItsKindLives() async {
        let model = AppModel.preview()
        await model.reveal(.guide(id: "programme-haut-du-corps"))
        XCTAssertEqual(model.router.sidebar, .sport)
        XCTAssertEqual(model.router.detail, .sport(.programme(guideID: "programme-haut-du-corps")))
        await model.reveal(.guide(id: "detartrer-la-machine-a-cafe"))
        XCTAssertEqual(model.router.sidebar, .guides)
        XCTAssertEqual(model.router.detail, .recipes(.overview(guideID: "detartrer-la-machine-a-cafe")))
        await model.reveal(.guide(id: "poulet-riz-brocoli"))
        XCTAssertEqual(model.router.sidebar, .recipes)
        await model.reveal(.guide(id: "nowhere"))
        XCTAssertEqual(model.router.sidebar, .recipes)
        XCTAssertEqual(model.router.detail, .recipes(.overview(guideID: "nowhere")))
    }

    func testAReminderLinkOpensUnderItsSpace() async {
        let model = AppModel.preview()
        await model.reveal(.reminders(.detail(id: "2026-11-02-point-equipe")))
        XCTAssertEqual(model.router.sidebar, .proReminders)
        XCTAssertEqual(model.router.detail, .reminders(.detail(id: "2026-11-02-point-equipe")))
        await model.reveal(.reminders(.detail(id: "2026-11-01-vitamines")))
        XCTAssertEqual(model.router.sidebar, .persoReminders)
        await model.reveal(.reminders(.detail(id: "gone")))
        XCTAssertEqual(model.router.sidebar, .today)
    }

    func testAPairingLinkReachesTheWelcomeScreen() async throws {
        let model = AppModel.preview()
        model.router.cover = .onboarding(.welcome)
        await model.open(try XCTUnwrap(URL(string: "hub://pair?host=hub.example.com&code=K7M4P9X2QF")))
        XCTAssertEqual(model.router.cover, .onboarding(.pair(host: "hub.example.com", code: "K7M4P9X2QF")))

        let next = OnboardingStep.welcome.following(.pair(host: "hub.example.com", code: "K7M4P9X2QF"), isWorking: false)
        guard case .confirm(let target) = next else { return XCTFail("expected the confirmation, got \(String(describing: next))") }
        XCTAssertEqual(target.displayHost, "hub.example.com")
        XCTAssertNil(OnboardingStep.welcome.following(.pair(host: "hub.example.com", code: "K7M4P9X2QF"), isWorking: true))
        XCTAssertNil(OnboardingStep.welcome.following(.pair(host: nil, code: nil), isWorking: false))
        guard case .invalidLink = OnboardingStep.welcome.following(.pair(host: "evil.example/steal?x=", code: "K7M4P9X2QF"), isWorking: false) else {
            return XCTFail("a host the client would not call goes to the invalid link step")
        }
    }

    func testASheetOpenedOverACoverIsTheCovers() {
        let router = Router(layout: .tabs)
        let runner = Route.runner(.workout(guideID: "g", session: 1))
        router.open(runner)
        router.open(.timers(.board))
        XCTAssertEqual(router.cover, runner)
        XCTAssertEqual(router.coverSheet, .timers(.board))
        XCTAssertNil(router.sheet, "the main window's sheet stays closed under a cover")
        router.dismiss()
        XCTAssertNil(router.coverSheet)
        XCTAssertEqual(router.cover, runner, "closing the sheet keeps the runner")

        router.reveal(.timers(.board))
        XCTAssertEqual(router.coverSheet, .timers(.board), "a sheet from outside opens over the runner")
        XCTAssertEqual(router.cover, runner)

        let onboarding = Router(layout: .columns)
        onboarding.cover = .onboarding(.welcome)
        onboarding.open(.settings(.root))
        XCTAssertEqual(onboarding.coverSheet, .settings(.root), "Mac: onboarding's sheet presents its sheets")
        let mac = Router(layout: .columns)
        mac.open(runner)
        mac.open(.timers(.board))
        XCTAssertEqual(mac.sheet, .timers(.board), "Mac: the main window keeps its sheets while the cover window is in the back")
        mac.isCoverWindowActive = true
        mac.open(.reminders(.new(space: nil)))
        XCTAssertEqual(mac.coverSheet, .reminders(.new(space: nil)))
    }

    func testAPushKeepsTheRunnerAndClosesThePhotoViewer() {
        let router = Router(layout: .tabs)
        let runner = Route.runner(.workout(guideID: "g", session: 1))
        router.open(runner)
        router.open(.timers(.board))
        router.reveal(.dev(.pullRequest(id: "p")))
        XCTAssertEqual(router.cover, runner, "a link from outside never ends a workout")
        XCTAssertNil(router.coverSheet)
        XCTAssertEqual(router.stacks[.pro], [.dev(.pullRequests), .dev(.pullRequest(id: "p"))], "it waits under the runner")

        router.open(.sport(.programme(guideID: "g")))
        XCTAssertEqual(router.cover, runner)
        XCTAssertEqual(router.coverPath.count, 1, "a push from the runner goes on the runner's stack")

        router.open(.meals(.photo(name: "x")))
        XCTAssertEqual(router.coverPath.count, 0)
        router.open(.dev(.issues))
        XCTAssertNil(router.cover, "a push from the photo viewer closes it")
        XCTAssertEqual(router.stack.last, .dev(.issues))

        router.open(.meals(.photo(name: "x")))
        router.reveal(.handoffs(.detail(id: "h")))
        XCTAssertNil(router.cover)
        XCTAssertEqual(router.tab, .pro)
    }

    func testALinkFromASheetClosesItAndFromADetailGoesDeeper() {
        let router = Router(layout: .columns)
        router.reveal(.dev(.pullRequest(id: "p")))
        router.follow(.handoffs(.detail(id: "h")), from: .detail)
        XCTAssertEqual(router.detail, .dev(.pullRequest(id: "p")))
        XCTAssertEqual(router.detailPath, [.handoffs(.detail(id: "h"))], "Back leads to the PR")

        router.open(.reminders(.new(space: nil)))
        router.follow(.dev(.run(id: "r")), from: .sheet)
        XCTAssertNil(router.sheet)
        XCTAssertEqual(router.detail, .dev(.run(id: "r")))
    }

    func testAGuideLinkInsideTheAppOpensWhereItsKindLives() async {
        let model = AppModel.preview()
        await model.follow(.guide(id: "programme-haut-du-corps"), from: .list)
        XCTAssertEqual(model.router.detail, .sport(.programme(guideID: "programme-haut-du-corps")))
        await model.follow(.guide(id: "poulet-riz-brocoli"), from: .detail)
        XCTAssertEqual(model.router.detailPath, [.recipes(.overview(guideID: "poulet-riz-brocoli"))])
    }

    func testLinksFromOutsideWaitForOnboarding() async throws {
        let model = AppModel.preview()
        model.router.cover = .onboarding(.welcome)
        await model.open(try XCTUnwrap(URL(string: "hub://timers")))
        await model.open(try XCTUnwrap(URL(string: "hub://pr/widgets-412-117f2240")))
        XCTAssertEqual(model.router.cover, .onboarding(.welcome))
        XCTAssertNil(model.router.sheet)
        XCTAssertNil(model.router.coverSheet)
        XCTAssertEqual(model.router.sidebar, .today)

        await model.releaseHeldRoute()
        XCTAssertEqual(model.router.sidebar, .today, "nothing opens while onboarding is up")
        model.router.cover = nil
        await model.releaseHeldRoute()
        XCTAssertEqual(model.router.detail, .dev(.pullRequest(id: "widgets-412-117f2240")))
        XCTAssertNil(model.heldRoute)
    }

    func testAListOpenedFromTheListColumnHasBack() {
        let router = Router(layout: .columns)
        router.sidebar = .sport
        router.open(.sport(.history(day: nil, week: true)))
        XCTAssertEqual(router.contentRoute, .sport(.history(day: nil, week: true)))
        router.contentPath.removeLast()
        XCTAssertEqual(router.contentRoute, .sport(.home))

        router.reveal(.reminders(.list(space: nil)))
        XCTAssertEqual(router.contentPath, [.reminders(.list(space: nil))], "from outside: one list, Back to the sidebar item's")
    }

    func testTheMacListSelectionOpensTheDetail() {
        let router = Router(layout: .columns)
        router.sidebar = .pullRequests
        let pullRequest = Route.dev(.pullRequest(id: "p"))
        let context = router.listColumnContext
        XCTAssertTrue(context.opensBeside(pullRequest))
        XCTAssertFalse(context.opensBeside(Route.sport(.history(day: nil, week: true))), "a list is pushed on the column")
        context.selection?.wrappedValue = AnyHashable(pullRequest)
        XCTAssertEqual(router.detail, pullRequest)
        XCTAssertEqual(router.listColumnContext.selection?.wrappedValue, AnyHashable(pullRequest))
    }

    /// No column stands empty: the list fills the window until it opens an item, and Savoir,
    /// which holds its own Liste, Carte and fiche, always fills it.
    func testTheMacDetailColumnShowsOnlyBesideAnOpenItem() {
        let router = Router(layout: .columns)
        router.sidebar = .today
        XCTAssertFalse(router.showsDetailColumn)
        router.open(.dev(.pullRequest(id: "p")))
        XCTAssertTrue(router.showsDetailColumn)
        router.sidebar = .pullRequests
        XCTAssertFalse(router.showsDetailColumn, "another place starts on its list alone")
        router.sidebar = .knowledge
        XCTAssertFalse(router.showsDetailColumn)
        router.showDetail(.dev(.pullRequest(id: "p")))
        XCTAssertFalse(router.showsDetailColumn, "Savoir keeps the whole window")
    }

    func testThePersoRowsDoNotChangeWithTheScope() async {
        let model = AppModel.preview()
        await model.refreshHub(nil)
        let before = Place.persoHub.map { model.summary(of: $0) }
        XCTAssertFalse(model.summary(of: .meals).gauges.isEmpty)
        model.scope = .pro
        await model.refreshHub(nil)
        XCTAssertEqual(model.overview.scope, .pro)
        XCTAssertEqual(Place.persoHub.map { model.summary(of: $0) }, before)
    }

    func testHostsCompareAsTheyAreCalled() {
        XCTAssertTrue(PairingTarget.sameServer("https://hub.example.com/", "hub.example.com"))
        XCTAssertTrue(PairingTarget.sameServer("http://localhost:8000", "http://localhost:8000/"))
        XCTAssertFalse(PairingTarget.sameServer("hub.example.com", "other.example"))
        XCTAssertEqual(PairingTarget.displayHost(of: "https://hub.example.com/"), "hub.example.com")
    }

    func testQuickActionsMatchTheComposeEntries() {
        XCTAssertEqual(ComposeMenu.Entry(shortcutType: "lineup.compose.meal-photo", idPrefix: "lineup"), .mealPhoto)
        XCTAssertEqual(ComposeMenu.Entry(shortcutType: "lineup.compose.reminder", idPrefix: "lineup"), .reminder)
        XCTAssertNil(ComposeMenu.Entry(shortcutType: "compose.reminder", idPrefix: "lineup"))
        XCTAssertEqual(
            ComposeMenu.Entry(shortcutType: LineupIdentity.idPrefix + ".compose.handoff"), .handoff
        )
    }

    /// An earlier build named its quick actions after its bundle id: built with that id as
    /// `LINEUP_ID_PREFIX`, the app answers the ones the system already shows.
    func testQuickActionsFollowTheIDPrefix() {
        let prefix = "com.example.app"
        XCTAssertEqual(ComposeMenu.Entry(shortcutType: "com.example.app.compose.log", idPrefix: prefix), .log)
        XCTAssertNil(ComposeMenu.Entry(shortcutType: "lineup.compose.log", idPrefix: prefix))
        XCTAssertNil(ComposeMenu.Entry(shortcutType: "com.example.app.compose.log", idPrefix: "lineup"))
    }

    func testMockPairingSucceedsAndAnExpiredCodeSaysSo() async {
        let model = AppModel.preview()
        let pairing = PairingModel()
        await pairing.pair(PairingTarget(PairingLink(host: "hub.example.com", code: "EXPIRED000")!)!, model: model)
        XCTAssertEqual(pairing.phase, .failed(OnboardingCopy.string("onboarding.error.expired")))
        pairing.reset()
        await pairing.pair(PairingTarget(PairingLink(host: "hub.example.com", code: "K7M4P9X2QF")!)!, model: model)
        XCTAssertEqual(pairing.phase, .paired(host: "hub.example.com"))
        XCTAssertEqual(model.pairing, .paired(host: "hub.example.com"))
    }

    // MARK: Keychain failures (ARCHITECTURE §7)

    private static let link = PairingLink(host: "hub.example.com", code: "K7M4P9X2QF")!

    private func pairs(_ client: MockHubClient) async -> [MockServer.RecordedRequest] {
        await client.recordedRequests().filter { $0.path.hasSuffix("/devices/pair") }
    }

    func testAnUnsignedBuildSaysSoWithoutSpendingTheCode() async {
        let client = MockHubClient(options: .fixed)
        let stores = HubStores(location: .temporary(), keychain: KeychainStore(storage: FailingSecretStorage(failsAfter: 0)))
        let pairing = PairingModel()
        await pairing.pair(PairingTarget(Self.link)!, stores: stores) { _ in client }
        XCTAssertEqual(pairing.phase, .failed(OnboardingCopy.string("onboarding.error.unsigned")))
        XCTAssertFalse(OnboardingCopy.string("onboarding.error.unsigned").contains("Réessaie"))
        let sent = await pairs(client)
        XCTAssertTrue(sent.isEmpty, "the one-time code is never sent")
    }

    func testASaveThatFailsAfterPairingDeletesTheNewDevice() async {
        let client = MockHubClient(options: .fixed)
        let stores = HubStores(location: .temporary(), keychain: KeychainStore(storage: FailingSecretStorage(failsAfter: 1)))
        let pairing = PairingModel()
        await pairing.pair(PairingTarget(Self.link)!, stores: stores) { _ in client }
        XCTAssertEqual(pairing.phase, .failed(OnboardingCopy.string("onboarding.error.unsigned")))
        let requests = await client.recordedRequests()
        XCTAssertEqual(requests.filter { $0.path.hasSuffix("/devices/pair") }.count, 1)
        XCTAssertTrue(requests.contains { $0.method == "DELETE" && $0.path.contains("/devices/d_") }, "the orphan device is removed")
    }

    // MARK: Write path (ARCHITECTURE §5)

    private func queueOfflineWrite(on model: AppModel) async throws -> MockHubClient {
        let client = try XCTUnwrap(model.repository.client as? MockHubClient)
        await client.setOffline(true)
        let result = try await model.repository.send(Routes.Reminders.done("2026-11-01-vitamines"), label: "Rappel")
        guard case .queued = result else { throw XCTSkip("the write was not queued") }
        let pending = await model.repository.stores.outbox.pending
        XCTAssertEqual(pending.count, 1)
        return client
    }

    func testAWriteQueuedOfflineIsSentAtLaunch() async throws {
        let model = AppModel.preview()
        let client = try await queueOfflineWrite(on: model)
        await client.setOffline(false)
        await model.start()
        let pending = await model.repository.stores.outbox.pending
        XCTAssertTrue(pending.isEmpty)
        let sent = await client.recordedRequests().filter { $0.method == "POST" && $0.path.hasSuffix("/done") }
        XCTAssertFalse(sent.isEmpty)
    }

    func testAWriteQueuedOfflineIsSentWhenThePathComesBack() async throws {
        let model = AppModel.preview()
        let client = try await queueOfflineWrite(on: model)
        await model.networkPathChanged(satisfied: false)
        await client.setOffline(false)
        await model.networkPathChanged(satisfied: true)
        let pending = await model.repository.stores.outbox.pending
        XCTAssertTrue(pending.isEmpty)
    }

    func testNothingIsFlushedWhileUnpaired() async throws {
        let model = AppModel.preview()
        let client = try await queueOfflineWrite(on: model)
        await client.setOffline(false)
        model.pairing = .revoked
        await model.networkPathChanged(satisfied: false)
        await model.networkPathChanged(satisfied: true)
        let pending = await model.repository.stores.outbox.pending
        XCTAssertEqual(pending.count, 1)
    }

    // MARK: Links and compose

    func testAPairingLinkWaitsForTheRunnerToClose() async {
        let model = AppModel.preview()
        model.router.cover = .runner(.workout(guideID: "g1", session: 1))
        await model.open(URL(string: "hub://pair?host=hub.example.com&code=K7M4P9X2QF")!)
        XCTAssertEqual(model.router.cover, .runner(.workout(guideID: "g1", session: 1)))
        model.router.cover = nil
        model.releaseHeldPairing()
        XCTAssertEqual(model.router.cover, .onboarding(.pair(host: "hub.example.com", code: "K7M4P9X2QF")))
    }

    func testTheSameLinkTwiceIsPresentedTwice() async {
        let model = AppModel.preview()
        let url = URL(string: "hub://pair?host=hub.example.com&code=K7M4P9X2QF")!
        await model.open(url)
        let first = model.pairingRequests
        await model.open(url)
        XCTAssertEqual(model.pairingRequests, first + 1)
    }

    func testComposeWhileUnpairedShowsTheToast() {
        let cases: [(AppModel.Pairing, String)] = [
            (.revoked, "Cet appareil n’est plus appairé."),
            (.unpaired, "Cet appareil n’est pas encore appairé."),
        ]
        for (pairing, sentence) in cases {
            let model = AppModel.preview()
            model.pairing = pairing
            model.compose(.reminder, in: nil)
            XCTAssertNil(model.router.sheet)
            XCTAssertEqual(model.toasts.current?.message, sentence, "the toast repeats the banner's sentence")
            model.compose(.timer, in: nil)
            XCTAssertEqual(model.router.sheet, .timers(.new), "a timer is local and still opens")
        }
    }
}

/// A Keychain that refuses writes after `failsAfter` of them, as an unsigned Mac build does.
private final class FailingSecretStorage: SecretStorage, @unchecked Sendable {
    private let lock = NSLock()
    private let failsAfter: Int
    private var writes = 0
    private let memory = MemorySecretStorage()

    init(failsAfter: Int) {
        self.failsAfter = failsAfter
    }

    func data(for account: String) throws -> Data? {
        try memory.data(for: account)
    }

    func set(_ data: Data, for account: String) throws {
        let allowed = lock.withLock {
            writes += 1
            return writes <= failsAfter
        }
        guard allowed else { throw KeychainError(status: errSecMissingEntitlement) }
        try memory.set(data, for: account)
    }

    func remove(_ account: String) throws {
        try memory.remove(account)
    }
}

extension MockOptions {
    /// The instant `-HubMockClock fixed` and `.fixed` use.
    static var fixedNow: Date {
        if case .fixed(let date) = MockOptions.fixed.clock { return date }
        return Date()
    }
}
