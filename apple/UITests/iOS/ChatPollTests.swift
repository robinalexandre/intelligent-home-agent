import XCTest

/// A question the assistant asked in WhatsApp shows in the app's chat as buttons to tap, saying
/// where the reply comes; one tap answers it (the demo's plumber question).
final class ChatPollTests: XCTestCase {
    override func setUp() {
        continueAfterFailure = false
        XCUIDevice.shared.orientation = .portrait
    }

    func testAQuestionAskedInWhatsAppIsAnsweredByOneTapInTheChat() {
        let app = XCUIApplication()
        app.launchArguments = [
            "-HubMock", "1", "-HubMockClock", "fixed", "-HubTab", "assistant",
            "-AppleLanguages", "(fr)", "-AppleLocale", "fr_FR",
        ]
        app.launch()
        let thursday = app.buttons["Jeudi"].firstMatch
        XCTAssertTrue(thursday.waitForExistence(timeout: 15), "no Jeudi button in the chat")
        for _ in 0..<6 where !thursday.isHittable {
            app.swipeDown()
        }
        XCTAssertTrue(thursday.isHittable, "the question never came into view")
        let elsewhere = app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH %@", "Demandé aussi dans WhatsApp"))
        XCTAssertTrue(elsewhere.firstMatch.exists, "the question does not say it was asked in WhatsApp")
        snapshot("chat-poll")

        thursday.tap()
        let answered = app.staticTexts.matching(NSPredicate(format: "label CONTAINS %@", "Jeudi")).matching(
            NSPredicate(format: "label BEGINSWITH %@", "Répondu"))
        XCTAssertTrue(answered.firstMatch.waitForExistence(timeout: 10), "the tap did not answer the question")
        snapshot("chat-poll-answered")
    }

    private func snapshot(_ name: String) {
        let shot = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        shot.name = name
        shot.lifetime = .keepAlways
        add(shot)
    }
}
