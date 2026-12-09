import XCTest

/// On the demo hub (API level 7): a connector signed in from the app reads "Connecté en tant que …"
/// with Déconnecter, a service signs in from a short form (the demo's service takes any code,
/// no page opens), and the computers asked to run what the hub signs say where each one stands;
/// the app only asks.
final class ConnectorSignInTests: XCTestCase {
    override func setUp() {
        continueAfterFailure = false
        XCUIDevice.shared.orientation = .portrait
    }

    private func snapshot(_ name: String) {
        let shot = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        shot.name = name
        shot.lifetime = .keepAlways
        add(shot)
    }

    private func reveal(_ element: XCUIElement, in app: XCUIApplication) {
        for _ in 0..<12 where !(element.exists && element.isHittable) {
            app.swipeUp()
        }
        XCTAssertTrue(element.exists, app.debugDescription)
    }

    func testAConnectorSignsInAndAComputerIsOnlyAsked() {
        let app = XCUIApplication()
        app.launchArguments = [
            "-HubMock", "1", "-HubMockClock", "fixed", "-HubSheet", "settings", "-SettingsOpen", "features",
            "-AppleLanguages", "(fr)", "-AppleLocale", "fr_FR", "-settings.features.open", "money,work_code",
        ]
        app.launch()
        XCTAssertTrue(app.staticTexts["3 choses à connecter"].waitForExistence(timeout: 15), app.debugDescription)

        // The connectors' sheet: Qonto signed in, Disconnect, and the sign-in of another service.
        // The row's own identifier covers its buttons: found by their label.
        let configure = app.buttons["Configurer Connecteurs (MCP) : ta banque, tes outils"].firstMatch
        reveal(configure, in: app)
        configure.tap()
        let qonto = app.staticTexts["connector.signed_in.qonto"].firstMatch
        XCTAssertTrue(qonto.waitForExistence(timeout: 10), app.debugDescription)
        XCTAssertEqual(qonto.label, "Connecté en tant que alex@example.com")
        XCTAssertTrue(app.buttons["connector.disconnect.qonto"].exists)
        snapshot("iphone-connectors-signed-in")

        let signIn = app.buttons["connector.sign_in"].firstMatch
        reveal(signIn, in: app)
        signIn.tap()
        let label = app.textFields["connector.form.label"].firstMatch
        XCTAssertTrue(label.waitForExistence(timeout: 10), app.debugDescription)
        label.tap()
        label.typeText("Ma banque")
        let url = app.textFields["connector.form.url"].firstMatch
        url.tap()
        url.typeText("https://mcp.banque.example/mcp")
        XCTAssertEqual(app.textFields["connector.form.name"].firstMatch.value as? String, "ma_banque")
        snapshot("iphone-connector-sign-in-form")
        app.buttons["connector.form.go"].firstMatch.tap()
        XCTAssertTrue(app.staticTexts["connector.signed_in.ma_banque"].waitForExistence(timeout: 10), app.debugDescription)
        app.buttons["Annuler"].firstMatch.tap()

        // The computers: the Mac waits with the line to run there, the PC said yes; asking the
        // third only makes it wait.
        let computers = app.buttons["Ordinateurs"].firstMatch
        reveal(computers, in: app)
        computers.tap()
        let mac = app.staticTexts["computer.status.mac"].firstMatch
        XCTAssertTrue(mac.waitForExistence(timeout: 10), app.debugDescription)
        XCTAssertEqual(mac.label, "En attente de validation sur mac")
        XCTAssertEqual(app.staticTexts["computer.status.windows"].firstMatch.label, "Validé sur windows")
        XCTAssertEqual(
            app.staticTexts["computer.where.mac"].firstMatch.label,
            "Valide-le sur mac\u{202F}: sa liste de passations montre cette demande à la prochaine session.")
        // The line to copy is built by the app from a fixed template, never taken from the server.
        XCTAssertTrue(app.staticTexts["computer.approve.mac"].firstMatch.label.contains("handoff.sh trust lineup 'SHA256:"))
        XCTAssertFalse(app.buttons["computer.ask.windows"].exists)
        snapshot("iphone-computers")
        let ask = app.buttons["computer.ask.linux"].firstMatch
        reveal(ask, in: app)
        ask.tap()
        let linux = app.staticTexts["computer.status.linux"].firstMatch
        let waits = expectation(for: NSPredicate(format: "label == 'En attente de validation sur linux'"), evaluatedWith: linux)
        wait(for: [waits], timeout: 10)
    }
}
