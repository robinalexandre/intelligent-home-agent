import HubCore
import XCTest

@testable import Lineup

/// Projects and the one Sport and activity line, as the hub's `/about` decides them: an older
/// hub that does not list `projects` shows no Projects row, and the line stays while either the
/// guides or the goals are served.
@MainActor
final class ProjectsGatingTests: XCTestCase {
    private func capabilities(_ features: [String]?) -> HubCapabilities {
        let model = HubCapabilities(defaults: nil)
        model.update(HubAbout(features: features))
        return model
    }

    func testAnOlderHubShowsNoProjectsRow() {
        let older = capabilities(["dev", "reminders", "guides", "goals"])
        XCTAssertFalse(older.offers(.persoProjects))
        XCTAssertFalse(older.offers(.proProjects))
        XCTAssertNotNil(older.missingFeature(for: .projects(.list(space: .perso))))
    }

    func testANewerHubShowsProjectsInBothSpaces() {
        let newer = capabilities(["dev", "reminders", "projects"])
        XCTAssertTrue(newer.offers(.persoProjects) && newer.offers(.proProjects))
        XCTAssertNil(newer.missingFeature(for: .projects(.plan(id: "p1", space: .pro))))
        XCTAssertTrue(Place.persoHub.contains(.persoProjects) && Place.persoSidebar.contains(.persoProjects))
        XCTAssertTrue(Place.proHub.contains(.proProjects) && Place.proSidebar.contains(.proProjects))
    }

    func testSportAndActivityAreOneLineThatStaysWithEitherFeature() {
        XCTAssertFalse(Place.persoHub.contains(.activity) || Place.persoSidebar.contains(.activity))
        XCTAssertTrue(capabilities(["guides"]).offers(.sport))
        XCTAssertTrue(capabilities(["goals"]).offers(.sport))
        XCTAssertFalse(capabilities(["dev"]).offers(.sport))
        XCTAssertEqual(Place.parent(of: .activity), .sport)
    }

    func testAPlanLinkOpensThePlanInItsSpace() {
        XCTAssertEqual(DeepLink("hub://project/p0123?space=pro"), .route(.projects(.plan(id: "p0123", space: .pro))))
        XCTAssertEqual(DeepLink("hub://project/p0123"), .route(.projects(.plan(id: "p0123", space: .perso))))
        XCTAssertEqual(
            DeepLink.url(for: .projects(.plan(id: "p0123", space: .pro)))?.absoluteString, "hub://project/p0123?space=pro")
    }

    func testAProjectsRouteBelongsToTheListItWasOpenedFrom() {
        XCTAssertEqual(Place.parent(of: .projects(.list(space: .pro))), .proProjects)
        XCTAssertEqual(Place.parent(of: .projects(.plan(id: "p1", space: .perso))), .persoProjects)
        XCTAssertEqual(Place.persoProjects.route(), .projects(.list(space: .perso)))
    }
}
