import XCTest

/// Sport's planned sessions: with none, the section says Aujourd'hui shows no session; a slot
/// added from its sheet is listed.
final class PlannedSessionsTests: XCTestCase {
    override func setUp() {
        continueAfterFailure = false
    }

    private func reveal(_ element: XCUIElement, in app: XCUIApplication, file: StaticString = #filePath, line: UInt = #line) {
        for _ in 0..<6 where !element.isHittable {
            app.swipeUp()
        }
        XCTAssertTrue(element.waitForExistence(timeout: 5), "\(element) not found", file: file, line: line)
    }

    func testASlotAddedOnSportIsListed() {
        let app = XCUIApplication()
        app.launchArguments = [
            "-HubMock", "1", "-HubMockClock", "fixed", "-HubMockWorkoutSchedule", "none", "-HubFeature", "sport",
            "-AppleLanguages", "(fr)", "-AppleLocale", "fr_FR",
        ]
        app.launch()

        let empty = app.staticTexts["sport.schedule.empty"]
        XCTAssertTrue(empty.waitForExistence(timeout: 15), "the planned sessions did not load")
        reveal(empty, in: app)
        let add = app.buttons["sport.schedule.add"]
        reveal(add, in: app)
        add.tap()

        let save = app.buttons["sport.schedule.save"]
        XCTAssertTrue(save.waitForExistence(timeout: 5), "the sheet did not open: \(app.debugDescription)")
        XCTAssertTrue(app.staticTexts["Ajouter un créneau"].exists || app.navigationBars["Ajouter un créneau"].exists)
        save.tap()

        let slot = app.descendants(matching: .any)
            .matching(NSPredicate(format: "identifier BEGINSWITH %@", "sport.schedule.slot.")).firstMatch
        XCTAssertTrue(slot.waitForExistence(timeout: 10), "the slot is not listed")
        XCTAssertTrue(slot.label.hasSuffix("· 18:00"), slot.label)
        XCTAssertTrue(empty.waitForNonExistence(timeout: 5))
    }
}
