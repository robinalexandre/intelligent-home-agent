import XCTest

/// An email the assistant drafted goes only on its own tap: the demo's email waits on its card
/// with Envoyer and Ne pas envoyer; Envoyer starts the seconds to cancel, Annuler l’envoi sends
/// nothing. Envoi des mails opens from the assistant's card.
final class MailSendTests: XCTestCase {
    override func setUp() {
        continueAfterFailure = false
        XCUIDevice.shared.orientation = .portrait
    }

    private func launch() -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = [
            "-HubMock", "1", "-HubMockClock", "fixed", "-HubTab", "assistant",
            "-AppleLanguages", "(fr)", "-AppleLocale", "fr_FR",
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

    func testAnEmailGoesOnlyOnItsOwnTapAndCanBeCancelled() {
        let app = launch()
        let send = app.buttons["EmailSend"].firstMatch
        XCTAssertTrue(send.waitForExistence(timeout: 15), "no Envoyer on the demo's email")
        XCTAssertTrue(app.buttons["EmailDontSend"].firstMatch.exists)
        // Written from what others wrote, its folded text is unfolded before Envoyer works.
        XCTAssertFalse(send.isEnabled, "Envoyer works on a folded text others wrote")
        XCTAssertTrue(app.staticTexts["EmailUnfoldFirst"].firstMatch.exists, "no line saying why Envoyer waits")
        snapshot("send-card-folded")
        let more = app.buttons["EmailMore"].firstMatch
        XCTAssertTrue(more.exists, "no Tout afficher")
        more.tap()
        XCTAssertTrue(send.waitForEnabled(timeout: 5), "Envoyer still waits once the text is unfolded")
        XCTAssertFalse(app.staticTexts["EmailUnfoldFirst"].firstMatch.exists)
        snapshot("send-card")

        send.tap()
        let cancel = app.buttons["EmailCancel"].firstMatch
        XCTAssertTrue(cancel.waitForExistence(timeout: 10), "no countdown after Envoyer")
        snapshot("send-undo")

        cancel.tap()
        XCTAssertTrue(cancel.waitForNonExistence(timeout: 10), "the countdown stayed after Annuler")
        let cancelled = app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS %@", "rien n’a été envoyé"))
        XCTAssertTrue(cancelled.firstMatch.waitForExistence(timeout: 10), "the card does not say nothing was sent")
        snapshot("send-cancelled")
    }

    func testSendingEmailsOpensFromTheAssistantsCard() {
        let app = launch()
        let title = app.buttons["AssistantCardTitle"].firstMatch
        XCTAssertTrue(title.waitForExistence(timeout: 15))
        title.tap()
        let row = app.buttons["AssistantCard.mailSend"].firstMatch
        XCTAssertTrue(row.waitForExistence(timeout: 10), "no Envoi des mails on the card")
        row.tap()
        XCTAssertTrue(app.navigationBars["Envoi des mails"].waitForExistence(timeout: 10))
        XCTAssertTrue(app.switches.firstMatch.waitForExistence(timeout: 10), "no mailbox switch")
        snapshot("send-settings")
    }
}

private extension XCUIElement {
    func waitForEnabled(timeout: TimeInterval) -> Bool {
        let enabled = XCTNSPredicateExpectation(predicate: NSPredicate(format: "isEnabled == true"), object: self)
        return XCTWaiter.wait(for: [enabled], timeout: timeout) == .completed
    }
}
