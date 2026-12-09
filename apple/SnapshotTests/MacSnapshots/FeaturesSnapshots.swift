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
        let features = try Fixtures.decode(FeatureList.self, from: "features").features
        let toConnect = try Fixtures.decode(ToConnectList.self, from: "to-connect").items
        try snapshot(list(features, toConnect), named: "settings-features-list", size: CGSize(width: 640, height: 2200))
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
        isOpen: @escaping (String) -> Binding<Bool> = { _ in .constant(true) }
    ) -> some View {
        NavigationStack {
            Form {
                FeaturesList(
                    features: features, toConnect: toConnect, assistant: "Sam", query: .constant(query), isOpen: isOpen,
                    isOn: { .constant($0.on) })
            }
            .formStyle(.grouped)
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
