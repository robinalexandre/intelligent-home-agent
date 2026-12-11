import AppKit
import UniformTypeIdentifiers
import XCTest

@testable import Lineup

/// What ⌘V in the chat attaches from the Mac's clipboard, and what it leaves to the field.
@MainActor
final class ClipboardFilesTests: XCTestCase {
    private let pasteboard = NSPasteboard.withUniqueName()

    override func tearDown() async throws {
        pasteboard.releaseGlobally()
    }

    func testFilesCopiedInTheFinder() throws {
        let url = FileManager.default.temporaryDirectory.appending(path: "offer.pdf")
        pasteboard.clearContents()
        XCTAssertTrue(pasteboard.writeObjects([url as NSURL]))
        guard case .urls(let urls) = ClipboardFiles.read(pasteboard) else { return XCTFail("no file read") }
        XCTAssertEqual(urls.map(\.lastPathComponent), ["offer.pdf"])
    }

    func testACapture() throws {
        pasteboard.clearContents()
        pasteboard.setData(Data([1, 2, 3]), forType: .png)
        guard case .data(let data, let type) = ClipboardFiles.read(pasteboard) else { return XCTFail("no image read") }
        XCTAssertEqual(data, Data([1, 2, 3]))
        XCTAssertEqual(type, .png)
    }

    func testTextIsLeftToTheField() {
        pasteboard.clearContents()
        pasteboard.setString("Total 12", forType: .string)
        pasteboard.setData(Data([1, 2, 3]), forType: .png)
        XCTAssertNil(ClipboardFiles.read(pasteboard))
    }
}
