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

    /// Telegram is not set up: its switch opens its sheet, where the bot's token is typed once and
    /// a chat id added; saved, the switch is on and the token never shows again.
    func testASwitchOpensTheSheetOfWhatIsNotSetUp() {
        let app = launch(open: "talk")
        XCTAssertTrue(app.staticTexts["3 choses à connecter"].waitForExistence(timeout: 15), app.debugDescription)
        let telegram = app.switches["Telegram"].firstMatch
        reveal(telegram, in: app)
        XCTAssertEqual(telegram.value as? String, "0")
        reveal(app.buttons["Configurer Telegram"].firstMatch, in: app)
        snapshot("iphone-features")
        telegram.coordinate(withNormalizedOffset: CGVector(dx: 0.9, dy: 0.5)).tap()

        let token = app.secureTextFields["configure.secret.TELEGRAM_BOT_TOKEN"].firstMatch
        XCTAssertTrue(token.waitForExistence(timeout: 10), app.debugDescription)
        XCTAssertFalse(app.buttons["configure.save"].isEnabled)
        token.tap()
        token.typeText("123456:telegram-secret-token")
        let chat = app.textFields["configure.add.TELEGRAM_CHAT_IDS"].firstMatch
        chat.tap()
        chat.typeText("42\n")
        XCTAssertTrue(app.staticTexts["42"].waitForExistence(timeout: 5), app.debugDescription)
        app.buttons["configure.save"].tap()

        XCTAssertTrue(telegram.waitForExistence(timeout: 10), app.debugDescription)
        let on = expectation(for: NSPredicate(format: "value == '1'"), evaluatedWith: telegram)
        wait(for: [on], timeout: 10)
        XCTAssertFalse(app.staticTexts["123456:telegram-secret-token"].exists)
    }

    /// Home Assistant set up from the app: its token reads "•••• enregistrée" with Replace and
    /// Remove (Remove off, it is required); an address the server never calls is refused under
    /// the field, in the app's language.
    func testASecretShowsAsSetAndTheServerSaysWhatItRefuses() {
        let app = launch(open: "home_car")
        XCTAssertTrue(app.staticTexts["3 choses à connecter"].waitForExistence(timeout: 15), app.debugDescription)
        let configure = app.buttons["Configurer Home Assistant"].firstMatch
        reveal(configure, in: app)
        configure.tap()

        let state = app.staticTexts["configure.secret_state.HA_TOKEN"].firstMatch
        XCTAssertTrue(state.waitForExistence(timeout: 10), app.debugDescription)
        // The token itself is never on screen, only that one is set.
        XCTAssertTrue(state.label.hasSuffix("•••• enregistrée"), state.label)
        XCTAssertTrue(app.buttons["configure.replace.HA_TOKEN"].exists, app.debugDescription)
        XCTAssertFalse(app.buttons["configure.remove.HA_TOKEN"].isEnabled)
        snapshot("iphone-configure-secret")

        let url = app.textFields["configure.field.HA_URL"].firstMatch
        url.tap()
        url.typeText(String(repeating: XCUIKeyboardKey.delete.rawValue, count: 40) + "http://127.0.0.1:8123")
        // A new address asks the token again.
        let token = app.secureTextFields["configure.secret.HA_TOKEN"].firstMatch
        XCTAssertTrue(token.waitForExistence(timeout: 5), app.debugDescription)
        token.tap()
        token.typeText("new-long-lived-token")
        app.buttons["configure.save"].tap()
        let refused = app.descendants(matching: .any)["configure.problem.HA_URL"].firstMatch
        XCTAssertTrue(refused.waitForExistence(timeout: 10), app.debugDescription)
        XCTAssertTrue(refused.label.contains("127.0.0.1"), refused.label)
        snapshot("iphone-validation")
    }

    /// The cameras' video is not in the server's image: "Ajouter au serveur" asks first, saying
    /// what it adds and downloads, and once confirmed the row follows the supervisor's steps until
    /// the part is in.
    func testAPartIsAddedToTheServerOnlyOnceConfirmed() {
        let app = launch(open: "home_car")
        XCTAssertTrue(app.staticTexts["3 choses à connecter"].waitForExistence(timeout: 15), app.debugDescription)
        // A row's identifier names its buttons too: the button is found by what it says.
        let add = app.buttons["Ajouter au serveur : Photos des caméras"].firstMatch
        reveal(add, in: app)
        add.tap()

        // Cancel is a visible button and asks nothing of the server.
        let alert = app.alerts["Ajouter au serveur ?"]
        XCTAssertTrue(alert.waitForExistence(timeout: 5), app.debugDescription)
        let cancel = alert.buttons["Annuler"].firstMatch
        XCTAssertTrue(cancel.exists, alert.debugDescription)
        wait(for: [expectation(for: NSPredicate(format: "isHittable == true"), evaluatedWith: cancel)], timeout: 5)
        cancel.tap()
        XCTAssertTrue(alert.waitForNonExistence(timeout: 5), app.debugDescription)
        XCTAssertFalse(app.descendants(matching: .any)["server-job.cameras"].exists)
        XCTAssertTrue(add.waitForExistence(timeout: 2), app.debugDescription)
        add.tap()

        XCTAssertTrue(alert.waitForExistence(timeout: 5), app.debugDescription)
        let message = alert.staticTexts.containing(NSPredicate(format: "label CONTAINS %@", "environ 300 Mo à télécharger")).firstMatch
        XCTAssertTrue(message.exists, app.debugDescription)
        XCTAssertTrue(message.label.contains("le serveur redémarre"), message.label)
        XCTAssertTrue(alert.buttons["Annuler"].firstMatch.exists, alert.debugDescription)
        // Nothing is asked of the server before the confirmation.
        XCTAssertFalse(app.descendants(matching: .any)["server-job.cameras"].exists)
        snapshot("iphone-server-add-confirm")
        alert.buttons["Ajouter"].firstMatch.tap()

        let progress = app.descendants(matching: .any)["server-job.cameras"].firstMatch
        XCTAssertTrue(progress.waitForExistence(timeout: 10), app.debugDescription)
        XCTAssertTrue(progress.label.contains("Sur le serveur"), progress.label)
        XCTAssertFalse(add.exists)
        // The screen brings the progress well inside the visible area, clear of the bottom edge.
        let screen = app.windows.firstMatch.frame
        let shown = NSPredicate { _, _ in
            progress.frame.minY > screen.minY + 120 && progress.frame.maxY < screen.maxY - 120
        }
        wait(for: [expectation(for: shown, evaluatedWith: nil)], timeout: 5)
        XCTAssertTrue(progress.frame.maxY < screen.maxY - 120, "\(progress.frame) in \(screen)")
        snapshot("iphone-server-add-progress")
        let done = app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS %@", "Terminé")).firstMatch
        XCTAssertTrue(done.waitForExistence(timeout: 20), app.debugDescription)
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
