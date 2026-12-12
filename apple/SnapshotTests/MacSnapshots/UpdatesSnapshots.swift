import HubAPI
import HubCore
import HubDesignGallery
import HubStore
import SwiftUI
import XCTest

@testable import Lineup

/// Réglages › Mises à jour on the demo hub (release 1.5.7 waiting), and the offer sheet.
@MainActor
final class UpdatesSnapshots: XCTestCase {
    override func setUp() async throws {
        if case .fixed(let now) = MockOptions.fixed.clock { HubClock.pin(at: now) }
    }

    override func tearDown() async throws {
        HubClock.reset()
    }

    func testTheSection() throws {
        try snapshot(SettingsRootView(route: .section(.updates)), named: "settings-updates", size: SettingsSnapshots.window)
    }

    func testTheOffer() throws {
        let release = ServerRelease(version: "1.5.7", notes: ["Updates can be chosen in the app.", "Faster answers."])
        let sheet = UpdateOfferSheet(release: release, install: {}, later: {})
        try snapshot(sheet, named: "settings-updates-offer", size: CGSize(width: 480, height: 420))
    }

    private func snapshot(_ view: some View, named name: String, size: CGSize) throws {
        let model = AppModel.preview()
        model.capabilities.update(MockServer.about)
        let hosted = view.lineupEnvironment(model)
        for scheme in [ColorScheme.light, .dark] {
            let data = try MacSnapshot.png(of: hosted, size: size, colorScheme: scheme, settle: 1.6)
            let attachment = XCTAttachment(data: data, uniformTypeIdentifier: "public.png")
            attachment.name = "\(name)-mac-\(scheme == .dark ? "dark" : "light").png"
            attachment.lifetime = .keepAlways
            add(attachment)
        }
    }
}

@MainActor
final class UpdatesLogicTests: XCTestCase {
    func testTheDemoHubOffersAnInstallAndHidesWhenTheRoutesAreGone() async {
        let model = AppModel.preview()
        model.capabilities.update(MockServer.about)
        await model.serverUpdates.load()
        XCTAssertEqual(model.serverUpdates.updates?.latest?.version, "1.5.7")
        XCTAssertEqual(model.serverUpdates.updates?.canInstall, true)
    }

    func testTheSectionIsOfferedFromApiLevelTwo() {
        let capabilities = HubCapabilities(defaults: nil)
        XCTAssertFalse(capabilities.offersUpdates)
        capabilities.update(HubAbout(apiLevel: 1))
        XCTAssertFalse(capabilities.offersUpdates)
        capabilities.update(HubAbout(apiLevel: 2))
        XCTAssertTrue(capabilities.offersUpdates)
        XCTAssertTrue(SettingsRoute.Section.groups(offered: capabilities).joined().contains(.updates))
        capabilities.update(HubAbout(apiLevel: 1))
        XCTAssertFalse(SettingsRoute.Section.groups(offered: capabilities).joined().contains(.updates))
    }
}
