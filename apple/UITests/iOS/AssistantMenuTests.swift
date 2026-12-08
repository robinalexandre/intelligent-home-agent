import XCTest

/// The assistant's tab opens on the chat; its screens (Portrait, Rêves, Relances, Sentinelle,
/// Autorisations) sit in the bar's menu. Each one must open on top of the chat, with one Back
/// that leads to the chat again, whether the tab is reached from the tab bar, from "Autre" or
/// at launch.
final class AssistantMenuTests: XCTestCase {
    private let screens = ["Portrait", "Rêves", "Relances", "Sentinelle", "Autorisations"]

    override func setUp() {
        continueAfterFailure = false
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

    private func menu(_ app: XCUIApplication) -> XCUIElement {
        app.navigationBars.buttons["Ce qu’il sait et fait seul"].firstMatch
    }

    private func composer(_ app: XCUIApplication) -> XCUIElement {
        app.descendants(matching: .any).matching(identifier: "ChatComposer").firstMatch
    }

    private func snapshot(_ app: XCUIApplication, _ name: String) {
        let shot = XCTAttachment(screenshot: app.screenshot())
        shot.name = name
        shot.lifetime = .keepAlways
        add(shot)
    }

    /// Chooses the assistant's tab as a person does: in the tab bar, or under "Autre".
    private func chooseAssistantTab(_ app: XCUIApplication) {
        let inBar = app.tabBars.buttons["Assistant"].firstMatch
        if inBar.waitForExistence(timeout: 5), inBar.isHittable {
            inBar.tap()
        } else {
            app.tabBars.buttons["Autre"].firstMatch.tap()
            let row = app.cells.staticTexts["Assistant"].firstMatch
            XCTAssertTrue(row.waitForExistence(timeout: 10), app.debugDescription)
            row.tap()
        }
    }

    private func checkChatOnTop(_ app: XCUIApplication, _ step: String, file: StaticString = #filePath, line: UInt = #line) {
        XCTAssertTrue(menu(app).waitForExistence(timeout: 10), "\(step): no menu", file: file, line: line)
        XCTAssertTrue(menu(app).isHittable, "\(step): the chat's menu is covered", file: file, line: line)
        XCTAssertTrue(composer(app).waitForExistence(timeout: 10), "\(step): no composer", file: file, line: line)
    }

    /// Opens every screen of the menu, checks it is the one on screen with one Back, then Back.
    private func openEveryScreen(_ app: XCUIApplication, _ label: String, file: StaticString = #filePath, line: UInt = #line) {
        checkChatOnTop(app, "\(label) at first", file: file, line: line)
        for screen in screens {
            menu(app).tap()
            let item = app.buttons[screen].firstMatch
            XCTAssertTrue(item.waitForExistence(timeout: 10), "\(label): no \(screen) in the menu", file: file, line: line)
            item.tap()
            let bar = app.navigationBars[screen]
            XCTAssertTrue(bar.waitForExistence(timeout: 10), "\(label): \(screen) did not open", file: file, line: line)
            snapshot(app, "\(label) \(screen)")
            XCTAssertTrue(bar.isHittable, "\(label): \(screen) is not on top", file: file, line: line)
            XCTAssertFalse(composer(app).exists && composer(app).isHittable, "\(label): the chat covers \(screen)", file: file, line: line)
            XCTAssertEqual(app.navigationBars.count, 1, "\(label) \(screen): \(app.navigationBars.debugDescription)", file: file, line: line)
            let back = bar.buttons["BackButton"]
            XCTAssertTrue(back.exists, "\(label): \(screen) has no Back", file: file, line: line)
            back.tap()
            XCTAssertTrue(bar.waitForNonExistence(timeout: 10), "\(label): \(screen) did not close", file: file, line: line)
            checkChatOnTop(app, "\(label) back from \(screen)", file: file, line: line)
        }
    }

    func testEveryScreenOpensOnTopAtLaunch() {
        let app = launch(tab: "assistant")
        openEveryScreen(app, "launch")
    }

    func testEveryScreenOpensOnTopOnceTheTabIsChosen() {
        let app = launch(tab: "today")
        chooseAssistantTab(app)
        openEveryScreen(app, "chosen")
    }

    /// Chosen from "Autre", the tab used to leave the router on the tab shown before, so the
    /// screen was pushed onto Aujourd'hui, out of sight.
    func testAScreenNeverLandsOnAnotherTab() {
        let app = launch(tab: "today")
        chooseAssistantTab(app)
        checkChatOnTop(app, "chosen")
        menu(app).tap()
        app.buttons["Portrait"].firstMatch.tap()
        XCTAssertTrue(app.navigationBars["Portrait"].waitForExistence(timeout: 10))
        app.tabBars.buttons["Aujourd’hui"].firstMatch.tap()
        XCTAssertTrue(app.navigationBars["Portrait"].waitForNonExistence(timeout: 10), app.navigationBars.debugDescription)
        snapshot(app, "Aujourd’hui after Portrait")
    }

    func testEveryScreenOpensOnTopAfterAnotherTab() {
        let app = launch(tab: "assistant")
        app.tabBars.buttons["Aujourd’hui"].firstMatch.tap()
        chooseAssistantTab(app)
        openEveryScreen(app, "again")
    }
}
