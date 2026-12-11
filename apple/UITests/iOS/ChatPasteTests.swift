import UIKit
import XCTest

/// The Paste menu of the chat's field attaches an image or a document, and still pastes text.
final class ChatPasteTests: XCTestCase {
    override func setUp() {
        continueAfterFailure = false
        XCUIDevice.shared.orientation = .portrait
    }

    func testAnImageIsAttached() {
        UIPasteboard.general.image = UIGraphicsImageRenderer(size: CGSize(width: 40, height: 40)).image { context in
            UIColor.red.setFill()
            context.fill(CGRect(x: 0, y: 0, width: 40, height: 40))
        }
        let app = paste()
        XCTAssertTrue(app.buttons["Retirer photo-1.jpg"].waitForExistence(timeout: 10), app.debugDescription)
    }

    func testADocumentIsAttached() {
        UIPasteboard.general.setData(Data("%PDF-1.4".utf8), forPasteboardType: "com.adobe.pdf")
        let app = paste()
        XCTAssertTrue(app.buttons["Retirer document.pdf"].waitForExistence(timeout: 10), app.debugDescription)
    }

    func testTextIsPasted() {
        UIPasteboard.general.string = "Bonjour"
        let app = paste()
        let field = app.descendants(matching: .any)["ChatComposer"].firstMatch
        let pasted = expectation(for: NSPredicate(format: "value == %@", "Bonjour"), evaluatedWith: field)
        wait(for: [pasted], timeout: 10)
        XCTAssertFalse(app.buttons["Retirer photo-1.jpg"].exists)
    }

    private func paste() -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = [
            "-HubMock", "1", "-HubMockClock", "fixed", "-HubTab", "assistant",
            "-AppleLanguages", "(fr)", "-AppleLocale", "fr_FR",
        ]
        app.launch()
        let field = app.descendants(matching: .any)["ChatComposer"].firstMatch
        XCTAssertTrue(field.waitForExistence(timeout: 15), "no composer")
        field.tap()
        field.press(forDuration: 1.2)
        let item = app.menuItems["Coller"].firstMatch
        XCTAssertTrue(item.waitForExistence(timeout: 10), app.debugDescription)
        item.tap()
        return app
    }
}
