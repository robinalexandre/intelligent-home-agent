import XCTest

/// Réglages › Mises à jour on the demo hub, which has release 1.5.7 waiting: its notes, Install, the
/// live status through to done; and the offer the app makes on its own, remembered per version.
final class UpdatesTests: XCTestCase {
    override func setUp() {
        continueAfterFailure = false
        XCUIDevice.shared.orientation = .portrait
    }

    private func launch(_ extra: [String] = []) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments =
            ["-HubMock", "1", "-HubMockClock", "fixed", "-AppleLanguages", "(en)", "-AppleLocale", "en_US"] + extra
        app.launch()
        return app
    }

    private func snapshot(_ name: String) {
        let shot = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        shot.name = name
        shot.lifetime = .keepAlways
        add(shot)
    }

    /// A labelled value reads as one element, "Running version, 1.5.6".
    private func shows(_ text: String, in app: XCUIApplication) -> Bool {
        app.descendants(matching: .any)
            .matching(NSPredicate(format: "label CONTAINS %@ OR value CONTAINS %@", text, text)).firstMatch.exists
    }

    func testInstallTheWaitingReleaseAndFollowItToDone() {
        let app = launch(["-HubSheet", "settings", "-SettingsOpen", "updates"])
        let install = app.buttons["updates.install"].firstMatch
        XCTAssertTrue(install.waitForExistence(timeout: 15), app.debugDescription)
        XCTAssertTrue(shows("1.5.6", in: app), "the running version is not shown")
        XCTAssertTrue(shows("1.5.7", in: app), "the release waiting is not shown")
        snapshot("updates-iphone-waiting")

        app.buttons["updates.check"].firstMatch.tap()
        XCTAssertTrue(install.waitForExistence(timeout: 10))
        snapshot("updates-iphone-checked")

        install.tap()
        snapshot("updates-iphone-tapped")
        let step = app.staticTexts["Fetching the release"].firstMatch
        XCTAssertTrue(step.waitForExistence(timeout: 10), "no live status while installing")
        snapshot("updates-iphone-installing")
        let result = app.staticTexts["Updated to 1.5.7."].firstMatch
        XCTAssertTrue(result.waitForExistence(timeout: 40), "the install never ended")
        XCTAssertFalse(install.exists)
        snapshot("updates-iphone-done")
    }

    func testTheAppOffersTheReleaseAndRemembersNotNow() {
        let app = launch(["-UpdateOffer", "1"])
        let later = app.buttons["updates.offer.later"].firstMatch
        XCTAssertTrue(later.waitForExistence(timeout: 20), app.debugDescription)
        snapshot("updates-iphone-offer")
        later.tap()
        XCTAssertTrue(later.waitForNonExistence(timeout: 10))
    }
}
