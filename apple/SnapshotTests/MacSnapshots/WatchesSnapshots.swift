import HubAPI
import HubCore
import HubDesign
import HubFixtures
import SwiftUI
import XCTest

@testable import Lineup

/// Veilles on Mac: the list under its sidebar item in Perso, a watch opened beside it, and the
/// whole detail at once (offers grouped across sites, the sites, the rules) on the mock's fixtures.
@MainActor
final class WatchesSnapshots: XCTestCase {
    override func setUp() async throws {
        if case .fixed(let now) = MockOptions.fixed.clock { HubClock.pin(at: now) }
    }

    override func tearDown() async throws {
        HubClock.reset()
    }

    private func firstWatchID() throws -> String {
        let page = try HubJSON.decode(WatchesPage.self, from: Fixtures.data("watches"))
        return try XCTUnwrap(page.watches.first?.id)
    }

    func testWatchesInTheShell() throws {
        try snapshotScreen(.watches(.list), named: "watches")
    }

    func testAWatchOpenBesideTheList() throws {
        try snapshotScreen(.watches(.detail(id: firstWatchID())), named: "watch")
    }

    func testTheWholeDetail() throws {
        let id = try firstWatchID()
        let view = NavigationStack { WatchDetailScreen(id: id) }
            .lineupEnvironment(.preview())
        try snapshotView(view, named: "watch-whole", size: CGSize(width: 620, height: 1300))
    }

    func testTheFormForAWatch() throws {
        let view = NavigationStack { WatchFormView(watch: nil, sites: [WatchCatalogSite(key: "any")]) { _ in } }
            .lineupEnvironment(.preview())
        try snapshotView(view, named: "watch-new", size: CGSize(width: 560, height: 1100))
    }

    func testTheRouteIsAPersoPlaceLinkedAndGated() {
        XCTAssertEqual(DeepLink("hub://watches", linkHost: nil), .route(.watches(.list)))
        XCTAssertEqual(DeepLink("hub://watch/w_13a8c044", linkHost: nil), .route(.watches(.detail(id: "w_13a8c044"))))
        XCTAssertEqual(DeepLink.url(for: .watches(.detail(id: "w_13a8c044")))?.absoluteString, "hub://watch/w_13a8c044")
        XCTAssertEqual(LaunchOptions.from(arguments: ["-HubTab", "watches"]).link, .route(.watches(.list)))
        XCTAssertEqual(Place.parent(of: .watches(.detail(id: "w_13a8c044"))), .watches)
        XCTAssertEqual(Place.watches.phoneHub, .perso)
        XCTAssertTrue(Place.persoHub.contains(.watches) && Place.persoSidebar.contains(.watches))
        XCTAssertEqual(Place.persoHub.last, .places)
        XCTAssertTrue(Route.watches(.list).isList)
        XCTAssertEqual(Route.watches(.list).features, [.watches])

        // A hub that lists its features without watches hides the screen.
        let capabilities = HubCapabilities(defaults: nil)
        capabilities.update(HubAbout(features: ["guides", "meals"]))
        XCTAssertFalse(capabilities.offers(Place.watches))
        capabilities.update(HubAbout(features: ["guides", "meals", "watches"]))
        XCTAssertTrue(capabilities.offers(Place.watches))
    }

    func testPricesAndChangesAreWrittenByTheApp() {
        XCTAssertNil(WatchesCopy.change(WatchChange(amount: 0, percent: 0), currency: "EUR"))
        XCTAssertNotNil(WatchesCopy.change(WatchChange(amount: -40, percent: -3.4), currency: "EUR"))
        XCTAssertEqual(WatchesCopy.price(nil, "EUR"), "–")
        XCTAssertEqual(WatchesCopy.every("fortnight", at: "09:00"), "fortnight")
        XCTAssertNil(WatchesCopy.status(.ok))
    }
}
