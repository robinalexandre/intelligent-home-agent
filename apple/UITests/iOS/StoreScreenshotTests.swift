import XCTest

/// Not a check: `AppStore/screenshots.sh` runs it to turn the iPad simulator on its side
/// before it takes the iPad pictures, since no simctl command rotates a simulator. The
/// device stays in landscape once the test ends. Skipped in every other run.
final class StoreScreenshotTests: XCTestCase {
    func testTurnTheDeviceToLandscape() throws {
        try XCTSkipUnless(ProcessInfo.processInfo.environment["LINEUP_STORE_SHOTS"] == "1")
        XCUIDevice.shared.orientation = .landscapeLeft
        XCTAssertEqual(XCUIDevice.shared.orientation, .landscapeLeft)
    }
}
