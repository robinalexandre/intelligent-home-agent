import HubAPI
import HubCore
import HubDesignGallery
import HubFixtures
import SwiftUI
import XCTest

@testable import Lineup

/// Réglages › Fonctionnalités: the demo hub in the settings window, then the list drawn from the
/// hub's own answer, and from a hub that serves its features without letting the app switch
/// them (no feature it serves may read as one to set up).
@MainActor
final class FeaturesSnapshots: XCTestCase {
    override func setUp() async throws {
        if case .fixed(let now) = MockOptions.fixed.clock { HubClock.pin(at: now) }
    }

    override func tearDown() async throws {
        HubClock.reset()
    }

    func testTheScreenInTheSettingsWindow() throws {
        try snapshot(SettingsRootView(route: .section(.features)), named: "settings-features", size: SettingsSnapshots.window)
    }

    func testTheListFromTheHub() throws {
        let hub = try Fixtures.decode(FeatureList.self, from: "features")
        let toConnect = try Fixtures.decode(ToConnectList.self, from: "to-connect").items
        try snapshot(
            list(hub.features, toConnect, restart: hub.restart), named: "settings-features-list",
            size: CGSize(width: 640, height: 2400))
    }

    /// Where the proof of the Configure sheets starts: a group with switches, Configure, and
    /// what waits for the restart.
    func testTheSwitchesAndConfigure() throws {
        let hub = try Fixtures.decode(FeatureList.self, from: "features")
        let view = list(hub.features, [], isOpen: { .constant($0 == "talk" || $0 == "home_car") }, restart: hub.restart)
        try snapshot(view, named: "mac-features", size: CGSize(width: 640, height: 1500))
    }

    func testTheConfigureSheetWithASecretSet() throws {
        let sheet = try Fixtures.decode(FeatureSheetAnswer.self, from: "feature-settings-home-assistant").settings
        try snapshot(form(SheetDraft(sheet: sheet), title: "Home Assistant"), named: "mac-configure-secret", size: CGSize(width: 520, height: 560))
    }

    func testAFieldTheServerRefused() throws {
        let sheet = try Fixtures.decode(FeatureSheetAnswer.self, from: "feature-settings-home-assistant").settings
        var draft = SheetDraft(sheet: sheet)
        draft.set("HA_URL", .string("http://127.0.0.1:8123"))
        draft.set("HA_TOKEN", .string("new-token"))
        let refused = APIError.invalid(
            field: "HA_URL", detail: "127.0.0.1 est une adresse que le serveur n'appelle jamais (la sienne, ou celle du cloud).")
        try snapshot(
            form(draft, title: "Home Assistant", error: refused, replacing: ["HA_TOKEN"]), named: "mac-validation",
            size: CGSize(width: 520, height: 600))
    }

    func testAListAndAListOfForms() throws {
        let telegram = try Fixtures.decode(FeatureSheetAnswer.self, from: "feature-settings-telegram").settings
        var draft = SheetDraft(sheet: telegram)
        draft.set("TELEGRAM_CHAT_IDS", .array([.number(42), .number(1_234_567)]))
        try snapshot(form(draft, title: "Telegram", showProblems: true), named: "settings-configure-telegram", size: CGSize(width: 520, height: 560))
        let connectors = try Fixtures.decode(FeatureSheetAnswer.self, from: "feature-settings-connectors").settings
        var servers = SheetDraft(sheet: connectors)
        servers.set("MCP_SERVERS", .array([.object(["name": .string("bank"), "label": .string("Qonto"), "url": .string("https://mcp.qonto.com/mcp")])]))
        try snapshot(form(servers, title: "Connecteurs"), named: "settings-configure-connectors", size: CGSize(width: 520, height: 560))
    }

    func testTheGroupsFoldedAsTheyStart() throws {
        let features = try Fixtures.decode(FeatureList.self, from: "features").features
        let toConnect = try Fixtures.decode(ToConnectList.self, from: "to-connect").items
        let view = list(features, toConnect, isOpen: { .constant($0 == "money") })
        try snapshot(view, named: "settings-features-folded", size: CGSize(width: 640, height: 1100))
    }

    func testASearchOpensTheGroupsItFindsIn() throws {
        let features = try Fixtures.decode(FeatureList.self, from: "features").features
        let toConnect = try Fixtures.decode(ToConnectList.self, from: "to-connect").items
        let view = list(features, toConnect, query: "notif", isOpen: { _ in .constant(true) })
        try snapshot(view, named: "settings-features-search", size: CGSize(width: 640, height: 900))
    }

    func testAHubThatLetsTheAppSwitchNothing() throws {
        let features = try Fixtures.decode(FeatureList.self, from: "features-compat").features
        XCTAssertTrue(features.filter(\.served).allSatisfy { $0.kind == .on || $0.kind == .onEachDevice })
        try snapshot(list(features, []), named: "settings-features-compat", size: CGSize(width: 640, height: 1500))
    }

    func testTheWordsOfTheList() {
        XCTAssertEqual(FeaturesList.toConnectTitle(1), "1 chose à connecter")
        XCTAssertEqual(FeaturesList.toConnectTitle(3), "3 choses à connecter")
        XCTAssertEqual(FeaturesList.stateText(.on), "Activé")
        XCTAssertEqual(FeaturesList.stateText(.off), "Désactivé")
        XCTAssertEqual(FeaturesList.stateText(.toConnect), "À connecter")
        XCTAssertEqual(FeaturesList.stateText(.onEachDevice), "Sur ce Mac")
        XCTAssertEqual(FeaturesList.countText(total: 6, on: 1), "6 fonctions, 1 activée")
        XCTAssertEqual(FeaturesList.countText(total: 1, on: 0), "1 fonction, 0 activée")
    }

    private func list(
        _ features: [FeatureState], _ toConnect: [ToConnect], query: String = "",
        isOpen: @escaping (String) -> Binding<Bool> = { _ in .constant(true) }, restart: FeatureRestart? = nil
    ) -> some View {
        NavigationStack {
            Form {
                FeaturesList(
                    features: features, toConnect: toConnect, assistant: "Sam", query: .constant(query), isOpen: isOpen,
                    isOn: { .constant($0.on) }, restart: restart)
            }
            .formStyle(.grouped)
        }
    }

    private func form(
        _ draft: SheetDraft, title: String, error: APIError? = nil, replacing: Set<String> = [], showProblems: Bool = false
    ) -> some View {
        NavigationStack {
            Form {
                FeatureSheetForm(
                    draft: .constant(draft), showProblems: showProblems || error != nil, serverError: error,
                    replacing: .constant(replacing))
            }
            .formStyle(.grouped)
            .navigationTitle(title)
        }
    }

    private func snapshot(_ view: some View, named name: String, size: CGSize) throws {
        let hosted = view.lineupEnvironment(.preview())
        for scheme in [ColorScheme.light, .dark] {
            let data = try MacSnapshot.png(of: hosted, size: size, colorScheme: scheme, settle: 1.6)
            let attachment = XCTAttachment(data: data, uniformTypeIdentifier: "public.png")
            attachment.name = "\(name)-mac-\(scheme == .dark ? "dark" : "light").png"
            attachment.lifetime = .keepAlways
            add(attachment)
        }
    }
}
