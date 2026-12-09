import XCTest

/// Réglages › Fonctionnalités on the demo hub: what is left to connect on top, then the setup's
/// groups, folded under their headings, each feature with its own line and one state. A screen
/// of the app is a switch, push opens the notification settings, an account still missing says
/// what and where; a search finds a feature and opens its group.
final class FeaturesTests: XCTestCase {
    override func setUp() {
        continueAfterFailure = false
        XCUIDevice.shared.orientation = .portrait
    }

    /// `open`: the groups this device keeps open, pinned for the run (`""`: all folded, as on a
    /// first visit); `nil` leaves what earlier runs stored, for a test that taps the headings.
    private func launch(open: String? = "") -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = [
            "-HubMock", "1", "-HubMockClock", "fixed", "-HubSheet", "settings", "-SettingsOpen", "features",
            "-AppleLanguages", "(fr)", "-AppleLocale", "fr_FR",
        ]
        if let open { app.launchArguments += ["-settings.features.open", open] }
        app.launch()
        return app
    }

    private func snapshot(_ name: String) {
        let shot = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        shot.name = name
        shot.lifetime = .keepAlways
        add(shot)
    }

    /// Swipes up until `element` is on screen: the list only builds the rows it shows.
    private func reveal(_ element: XCUIElement, in app: XCUIApplication) {
        for _ in 0..<12 where !(element.exists && element.isHittable) {
            app.swipeUp()
        }
        XCTAssertTrue(element.exists, app.debugDescription)
    }

    private func row(_ name: String, in app: XCUIApplication) -> XCUIElement {
        app.descendants(matching: .any)["feature.\(name)"].firstMatch
    }

    private func heading(_ group: String, in app: XCUIApplication) -> XCUIElement {
        app.descendants(matching: .any)["feature-group.\(group)"].firstMatch
    }

    func testTheGroupsStartFolded() {
        let app = launch()
        XCTAssertTrue(app.staticTexts["3 choses à connecter"].waitForExistence(timeout: 15), app.debugDescription)
        XCTAssertTrue(app.staticTexts["Mails, nouveaux mails et relances"].exists)
        XCTAssertTrue(heading("talk", in: app).exists, app.debugDescription)
        XCTAssertEqual(heading("talk", in: app).value as? String, "Replié")
        XCTAssertFalse(row("push", in: app).exists)
        snapshot("features-iphone-light")
    }

    func testAHeadingFoldsAndOpensItsGroup() {
        let app = launch(open: nil)
        XCTAssertTrue(app.staticTexts["3 choses à connecter"].waitForExistence(timeout: 15), app.debugDescription)
        let learns = heading("learns", in: app)
        reveal(learns, in: app)
        let wasOpen = learns.value as? String == "Déplié"
        learns.tap()
        XCTAssertEqual(learns.value as? String, wasOpen ? "Replié" : "Déplié")
        // Its first row, right under the heading (the list only builds the rows it shows).
        let first = row("autonomy", in: app)
        let shown = expectation(for: NSPredicate(format: "exists == %@", NSNumber(value: !wasOpen)), evaluatedWith: first)
        wait(for: [shown], timeout: 5)
        learns.tap()
        XCTAssertEqual(learns.value as? String, wasOpen ? "Déplié" : "Replié")
    }

    func testTheFeaturesReadAtAGlance() {
        let app = launch(open: "talk,home_car,work_code")
        XCTAssertTrue(app.staticTexts["3 choses à connecter"].waitForExistence(timeout: 15), app.debugDescription)
        XCTAssertFalse(app.staticTexts["À mettre en place sur le serveur"].exists)

        // Push is set on this phone.
        reveal(row("push", in: app), in: app)
        XCTAssertTrue(app.staticTexts["Sur ce téléphone"].exists)
        snapshot("features-iphone-talk-light")

        // An account still missing says what and where, with its guide.
        reveal(row("car", in: app), in: app)
        XCTAssertTrue(app.staticTexts["À connecter"].exists)
        snapshot("features-iphone-home-light")

        // A screen of the app is a switch, with its own line.
        let reminders = app.switches["Rappels"].firstMatch
        reveal(reminders, in: app)
        XCTAssertEqual(reminders.value as? String, "1")
        XCTAssertTrue(app.staticTexts["Tes rappels, ajoutés, reportés et terminés depuis l'app."].exists)
        snapshot("features-iphone-work-light")
    }

    func testASearchFindsAFeatureAndOpensItsGroup() {
        let app = launch()
        XCTAssertTrue(app.staticTexts["3 choses à connecter"].waitForExistence(timeout: 15), app.debugDescription)
        let field = app.textFields["features.search"].firstMatch
        XCTAssertTrue(field.exists, app.debugDescription)
        field.tap()
        field.typeText("reves")
        // Found without its accent, its group opened, the others gone.
        XCTAssertTrue(app.staticTexts["Rêves de la nuit"].waitForExistence(timeout: 5), app.debugDescription)
        XCTAssertFalse(heading("work_code", in: app).exists)
        snapshot("features-iphone-search-light")
        // A group's name finds all of it.
        app.buttons["Effacer la recherche"].firstMatch.tap()
        field.tap()
        field.typeText("argent")
        XCTAssertTrue(row("connectors", in: app).waitForExistence(timeout: 5), app.debugDescription)
        XCTAssertTrue(row("investments", in: app).exists)
        snapshot("features-iphone-search-group-light")
        // Nothing found: no group left.
        app.buttons["Effacer la recherche"].firstMatch.tap()
        field.tap()
        field.typeText("zzz")
        XCTAssertFalse(heading("money", in: app).exists)
    }

    func testPushOpensTheNotificationSettings() {
        let app = launch(open: "talk")
        XCTAssertTrue(app.staticTexts["3 choses à connecter"].waitForExistence(timeout: 15), app.debugDescription)
        let push = row("push", in: app)
        reveal(push, in: app)
        push.tap()
        XCTAssertTrue(app.navigationBars["Notifications"].waitForExistence(timeout: 10), app.debugDescription)
    }
}
