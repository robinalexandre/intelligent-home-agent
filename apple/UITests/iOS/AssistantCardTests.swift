import XCTest

/// The assistant's tab opens on the chat; the chat's title opens the assistant's card, as a
/// contact's in a messaging app, and the card lists its screens (Portrait, Rêves, Relances,
/// Sentinelle, Autorisations). The card opens on top of the chat and each screen on top of the
/// card, one Back leading to the card then to the chat, whether the tab is reached from the tab
/// bar, after another tab or at launch, and held upright or on its side.
final class AssistantCardTests: XCTestCase {
    /// Each row's identifier on the card, and the title of the screen it opens.
    private let screens = [
        ("portrait", "Portrait"), ("dreams", "Rêves"), ("followUps", "Relances"), ("sentinel", "Sentinelle"),
        ("approvals", "Autorisations"), ("mailSend", "Envoi des mails"),
    ]
    private let cardTitle = "Fiche d’Assistant"

    override func setUp() {
        continueAfterFailure = false
        XCUIDevice.shared.orientation = .portrait
    }

    override func tearDown() {
        XCUIDevice.shared.orientation = .portrait
    }

    private func launch(tab: String) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = [
            "-HubMock", "1", "-HubMockClock", "fixed", "-HubTab", tab,
            "-AppleLanguages", "(fr)", "-AppleLocale", "fr_FR",
        ]
        app.launch()
        return app
    }

    private func title(_ app: XCUIApplication) -> XCUIElement {
        app.buttons["AssistantCardTitle"].firstMatch
    }

    private func composer(_ app: XCUIApplication) -> XCUIElement {
        app.descendants(matching: .any).matching(identifier: "ChatComposer").firstMatch
    }

    private func snapshot(_ app: XCUIApplication, _ name: String) {
        let shot = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        shot.name = name
        shot.lifetime = .keepAlways
        add(shot)
    }

    /// Chooses the assistant's tab as a person does, in the tab bar, which holds every tab.
    private func chooseAssistantTab(_ app: XCUIApplication) {
        let inBar = app.tabBars.buttons["Assistant"].firstMatch
        XCTAssertTrue(inBar.waitForExistence(timeout: 10), app.tabBars.debugDescription)
        XCTAssertTrue(inBar.isHittable, "the assistant's tab is not in the bar")
        inBar.tap()
    }

    private func checkChatOnTop(_ app: XCUIApplication, _ step: String, file: StaticString = #filePath, line: UInt = #line) {
        XCTAssertTrue(title(app).waitForExistence(timeout: 10), "\(step): no title to open the card", file: file, line: line)
        XCTAssertTrue(title(app).isHittable, "\(step): the chat's title is covered", file: file, line: line)
        XCTAssertTrue(composer(app).waitForExistence(timeout: 10), "\(step): no composer", file: file, line: line)
    }

    private func openCard(_ app: XCUIApplication, _ step: String, file: StaticString = #filePath, line: UInt = #line) {
        title(app).tap()
        let bar = app.navigationBars[cardTitle]
        XCTAssertTrue(bar.waitForExistence(timeout: 10), "\(step): the card did not open", file: file, line: line)
        XCTAssertFalse(composer(app).exists && composer(app).isHittable, "\(step): the chat covers the card", file: file, line: line)
        XCTAssertEqual(app.navigationBars.count, 1, "\(step): \(app.navigationBars.debugDescription)", file: file, line: line)
    }

    /// Opens the card, then every screen from it: each on top with one Back to the card; then
    /// Back from the card to the chat.
    private func openEveryScreen(_ app: XCUIApplication, _ label: String, file: StaticString = #filePath, line: UInt = #line) {
        checkChatOnTop(app, "\(label) at first", file: file, line: line)
        openCard(app, label, file: file, line: line)
        snapshot(app, "\(label) card")
        for (id, screen) in screens {
            let row = app.buttons["AssistantCard.\(id)"].firstMatch
            XCTAssertTrue(row.waitForExistence(timeout: 10), "\(label): no \(screen) on the card", file: file, line: line)
            row.tap()
            let bar = app.navigationBars[screen]
            XCTAssertTrue(bar.waitForExistence(timeout: 10), "\(label): \(screen) did not open", file: file, line: line)
            XCTAssertTrue(bar.isHittable, "\(label): \(screen) is not on top", file: file, line: line)
            XCTAssertEqual(app.navigationBars.count, 1, "\(label) \(screen): \(app.navigationBars.debugDescription)", file: file, line: line)
            let back = bar.buttons["BackButton"]
            XCTAssertTrue(back.exists, "\(label): \(screen) has no Back", file: file, line: line)
            back.tap()
            XCTAssertTrue(bar.waitForNonExistence(timeout: 10), "\(label): \(screen) did not close", file: file, line: line)
            XCTAssertTrue(app.navigationBars[cardTitle].waitForExistence(timeout: 10), "\(label): Back from \(screen) did not lead to the card", file: file, line: line)
        }
        app.navigationBars[cardTitle].buttons["BackButton"].tap()
        XCTAssertTrue(app.navigationBars[cardTitle].waitForNonExistence(timeout: 10), "\(label): the card did not close", file: file, line: line)
        checkChatOnTop(app, "\(label) back from the card", file: file, line: line)
    }

    func testEveryScreenOpensFromTheCardAtLaunch() {
        let app = launch(tab: "assistant")
        openEveryScreen(app, "launch")
    }

    func testEveryScreenOpensFromTheCardOnceTheTabIsChosen() {
        let app = launch(tab: "today")
        chooseAssistantTab(app)
        openEveryScreen(app, "chosen")
    }

    func testEveryScreenOpensFromTheCardAfterAnotherTab() {
        let app = launch(tab: "assistant")
        app.tabBars.buttons["Aujourd’hui"].firstMatch.tap()
        chooseAssistantTab(app)
        openEveryScreen(app, "again")
    }

    /// A screen opened from the card stays on the assistant's tab: Aujourd'hui shows its own.
    func testAScreenNeverLandsOnAnotherTab() {
        let app = launch(tab: "today")
        chooseAssistantTab(app)
        checkChatOnTop(app, "chosen")
        openCard(app, "chosen")
        app.buttons["AssistantCard.portrait"].firstMatch.tap()
        XCTAssertTrue(app.navigationBars["Portrait"].waitForExistence(timeout: 10))
        app.tabBars.buttons["Aujourd’hui"].firstMatch.tap()
        XCTAssertTrue(app.navigationBars["Portrait"].waitForNonExistence(timeout: 10), app.navigationBars.debugDescription)
        snapshot(app, "Aujourd’hui after Portrait")
    }

    /// Wide enough for two panes (the open Duo, an iPad window), the card used to open in the
    /// detail pane beside the chat, with no Back and nothing to close it. It now takes the list
    /// pane with Back to the chat, and a screen it opens shows beside it.
    func testTheCardClosesInAWideWindow() throws {
        let app = launch(tab: "assistant")
        checkChatOnTop(app, "wide")
        guard widen(app) else { throw XCTSkip("this device has no window two panes wide: \(app.windows.firstMatch.frame)") }
        checkChatOnTop(app, "widened")
        snapshot(app, "wide chat")
        title(app).tap()
        let card = app.navigationBars[cardTitle]
        XCTAssertTrue(card.waitForExistence(timeout: 10), "the card did not open")
        XCTAssertTrue(card.buttons["BackButton"].waitForExistence(timeout: 5), "the card has no Back: \(app.navigationBars.debugDescription)")
        XCTAssertFalse(composer(app).exists && composer(app).isHittable, "the chat still shows beside the card")
        snapshot(app, "wide card")
        app.buttons["AssistantCard.portrait"].firstMatch.tap()
        XCTAssertTrue(app.navigationBars["Portrait"].waitForExistence(timeout: 10), "Portrait did not open")
        XCTAssertTrue(card.exists && card.isHittable, "the card left the list pane")
        snapshot(app, "wide card and Portrait")
        card.buttons["BackButton"].tap()
        XCTAssertTrue(card.waitForNonExistence(timeout: 10), "Back did not close the card")
        XCTAssertTrue(app.navigationBars["Portrait"].waitForNonExistence(timeout: 10), "Portrait stayed open")
        checkChatOnTop(app, "back from the card")
    }

    /// Two panes wide: the iPhone held on its side, as the open Duo is in both poses. `false`
    /// where the window stays narrow (an iPad runs this iPhone app in a narrow window).
    private func widen(_ app: XCUIApplication) -> Bool {
        let wide: CGFloat = 600  // PaneSplit.splitWidth
        if app.windows.firstMatch.frame.width >= wide { return true }
        XCUIDevice.shared.orientation = .landscapeLeft
        let deadline = Date().addingTimeInterval(10)
        while app.windows.firstMatch.frame.width < wide, Date() < deadline {
            RunLoop.current.run(until: Date().addingTimeInterval(0.3))
        }
        return app.windows.firstMatch.frame.width >= wide
    }

    /// The demo's hub has a portrait to read and last night's thoughts unanswered: the title says
    /// so to VoiceOver and shows its dot, and the card's row says what waits.
    func testTheTitleSaysWhenSomethingWaits() {
        let app = launch(tab: "assistant")
        checkChatOnTop(app, "launch")
        let deadline = Date().addingTimeInterval(10)
        while title(app).value as? String != "Quelque chose t’attend", Date() < deadline {
            RunLoop.current.run(until: Date().addingTimeInterval(0.3))
        }
        XCTAssertEqual(title(app).value as? String, "Quelque chose t’attend")
        XCTAssertEqual(title(app).label, cardTitle)
        snapshot(app, "chat with the dot")
        openCard(app, "launch")
        let portrait = app.buttons["AssistantCard.portrait"].firstMatch
        XCTAssertTrue(portrait.waitForExistence(timeout: 10))
        XCTAssertTrue(portrait.label.contains("à valider"), portrait.label)
        snapshot(app, "card")
    }
}
