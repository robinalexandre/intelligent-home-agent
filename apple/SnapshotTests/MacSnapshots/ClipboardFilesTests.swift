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

    func testCommandVGoesToTheComposerOrToNoField() throws {
        let window = NSWindow(contentRect: CGRect(x: 0, y: 0, width: 200, height: 100), styleMask: .titled, backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        let reader = PasteKeyReader.ReaderView()
        let otherField = NSTextView()
        window.contentView?.addSubview(reader)
        window.contentView?.addSubview(otherField)
        reader.onPaste = { true }
        XCTAssertTrue(reader.handle(try key("v", in: window)))
        XCTAssertFalse(reader.handle(try key("c", in: window)))

        XCTAssertTrue(window.makeFirstResponder(otherField))
        XCTAssertFalse(reader.handle(try key("v", in: window)))
        reader.isComposing = true
        XCTAssertTrue(reader.handle(try key("v", in: window)))
        reader.onPaste = { false }
        XCTAssertFalse(reader.handle(try key("v", in: window)))
    }

    private func key(_ character: String, in window: NSWindow) throws -> NSEvent {
        try XCTUnwrap(
            NSEvent.keyEvent(
                with: .keyDown, location: .zero, modifierFlags: .command, timestamp: 0, windowNumber: window.windowNumber,
                context: nil, characters: character, charactersIgnoringModifiers: character, isARepeat: false, keyCode: 9))
    }
}
