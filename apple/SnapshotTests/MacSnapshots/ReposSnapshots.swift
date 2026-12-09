import HubAPI
import HubCore
import HubDesign
import SwiftUI
import XCTest

@testable import Lineup

/// The followed repositories on Mac: under the last item of the Pro group, the whole screen on
/// the mock's accounts, and the gate that keeps them off an older hub.
@MainActor
final class ReposSnapshots: XCTestCase {
    override func setUp() async throws {
        if case .fixed(let now) = MockOptions.fixed.clock { HubClock.pin(at: now) }
    }

    override func tearDown() async throws {
        HubClock.reset()
    }

    func testReposInTheShell() throws {
        try snapshotScreen(.dev(.repos(nil)), named: "repos")
    }

    func testTheWholeScreen() throws {
        let view = NavigationStack { FollowedReposScreen() }
            .lineupEnvironment(.preview())
        try snapshotView(view, named: "repos-whole", size: CGSize(width: 620, height: 2200))
    }

    func testTheRouteIsAProPlaceLinkedAndGated() {
        XCTAssertEqual(DeepLink("hub://repos", linkHost: nil), .route(.dev(.repos(nil))))
        XCTAssertEqual(
            DeepLink("hub://repos/github-github.com?q=wid", linkHost: nil),
            .route(.dev(.repos(.pick(account: "github-github.com", query: "wid")))))
        XCTAssertEqual(
            DeepLink("hub://repos/add?provider=gitlab", linkHost: nil), .route(.dev(.repos(.add(provider: "gitlab", signIn: false)))))
        XCTAssertEqual(LaunchOptions.from(arguments: ["-HubTab", "repos"]).link, .route(.dev(.repos(nil))))
        XCTAssertEqual(LaunchOptions.from(arguments: ["-HubSheet", "follow-repos"]).sheet?.route, .onboarding(.followRepos))
        XCTAssertEqual(Place.parent(of: .dev(.repos(nil))), .repos)
        XCTAssertTrue(Route.dev(.repos(nil)).isList)
        XCTAssertEqual(Place.repos.phoneHub, .pro)
        XCTAssertEqual(Place.proHub.last, .repos)
        XCTAssertEqual(Place.proSidebar.last, .repos)

        // Only a hub at API level 4 with the dev activity offers them.
        let capabilities = HubCapabilities(defaults: nil)
        capabilities.update(HubAbout(features: ["dev"], apiLevel: 3))
        XCTAssertFalse(capabilities.offers(Place.repos))
        XCTAssertTrue(capabilities.offers(Place.pullRequests))
        capabilities.update(HubAbout(features: ["reminders"], apiLevel: 4))
        XCTAssertFalse(capabilities.offers(Place.repos))
        capabilities.update(HubAbout(features: ["dev"], apiLevel: 4))
        XCTAssertTrue(capabilities.offers(Place.repos))
    }

    func testGitLabItemsAreNamed() {
        XCTAssertEqual(DevCopy.capsules(.gitlab), [DevCopy.gitlab])
        XCTAssertEqual(DevCopy.capsules(.github), [])
        XCTAssertEqual(DevCopy.capsules(.unknown), [])
        XCTAssertEqual(DevCopy.host(.gitlab), "GitLab")
    }
}
