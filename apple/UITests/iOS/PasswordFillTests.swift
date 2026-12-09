import XCTest

/// "Fill from my passwords" on the demo hub: the remote browser's row opens the sheet for the
/// field in focus, the site is shown large, AutoFill's two fields take a login, Fill sends it and
/// the sheet comes back empty. Only made-up values are typed.
final class PasswordFillTests: XCTestCase {
    override func setUp() {
        continueAfterFailure = false
        XCUIDevice.shared.orientation = .portrait
    }

    /// French, the demo hub's own language, so the rows read as one.
    private func launch(language: String = "fr", locale: String = "fr_FR") -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = [
            "-HubMock", "1", "-HubMockClock", "fixed", "-HubSheet", "settings", "-SettingsOpen", "features",
            "-AppleLanguages", "(\(language))", "-AppleLocale", locale, "-settings.features.open", "web_browser",
        ]
        app.launch()
        return app
    }

    private func snapshot(_ name: String) {
        let shot = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        shot.name = name
        shot.lifetime = .keepAlways
        add(shot)
    }

    private func reveal(_ element: XCUIElement, in app: XCUIApplication) {
        for _ in 0..<14 where !(element.exists && element.isHittable) {
            app.swipeUp()
        }
        XCTAssertTrue(element.exists, app.debugDescription)
    }

    /// The list has drawn its first group; "The web" is the last one, further down.
    private func waitForTheList(_ app: XCUIApplication) {
        let first = app.descendants(matching: .any)["feature-group.learns"].firstMatch
        XCTAssertTrue(first.waitForExistence(timeout: 15), app.debugDescription)
    }

    func testTheSheetShowsTheSiteFillsOnceAndForgets() {
        let app = launch()
        // The row's identifier covers its buttons: this one by its label.
        let open = app.buttons["Remplir depuis mes mots de passe"].firstMatch
        waitForTheList(app)
        reveal(open, in: app)
        open.tap()

        let site = app.descendants(matching: .any)["fill.site"].firstMatch
        XCTAssertTrue(site.waitForExistence(timeout: 10), app.debugDescription)
        XCTAssertTrue(site.label.contains("example.com"), site.label)
        XCTAssertTrue(app.staticTexts["fill.origin"].firstMatch.label.contains("https://www.example.com"))

        let send = app.buttons["fill.send"].firstMatch
        XCTAssertFalse(send.isEnabled)
        let username = app.textFields["fill.username"].firstMatch
        let password = app.secureTextFields["fill.password"].firstMatch
        XCTAssertTrue(username.exists && password.exists, app.debugDescription)
        username.tap()
        username.typeText("sam@example.com")
        password.tap()
        password.typeText("not-a-real-password")
        snapshot("iphone-fill-sheet")
        XCTAssertTrue(send.isEnabled)
        send.tap()

        // Filled: the sheet closes, and opened again it holds nothing of what was typed.
        XCTAssertTrue(site.waitForNonExistence(timeout: 10), app.debugDescription)
        XCTAssertFalse(app.staticTexts["sam@example.com"].exists)
        open.tap()
        XCTAssertTrue(site.waitForExistence(timeout: 10), app.debugDescription)
        // Empty: no value, or only the placeholder.
        let left = username.value as? String ?? ""
        XCTAssertTrue(left.isEmpty || left == username.placeholderValue, left)
        XCTAssertFalse(left.contains("sam@example.com"))
        XCTAssertFalse(app.buttons["fill.send"].firstMatch.isEnabled)
    }

    /// The proof of the Features screen: the fill and both vaults in "The web".
    func testTheWebGroupListsTheFillAndTheVaults() {
        let app = launch()
        let bitwarden = app.descendants(matching: .any)["feature.vault_bitwarden"].firstMatch
        waitForTheList(app)
        reveal(bitwarden, in: app)
        reveal(app.descendants(matching: .any)["feature.vault_onepassword"].firstMatch, in: app)
        XCTAssertTrue(app.descendants(matching: .any)["feature.password_fill"].firstMatch.exists, app.debugDescription)
        snapshot("iphone-features-vaults")
    }
}
