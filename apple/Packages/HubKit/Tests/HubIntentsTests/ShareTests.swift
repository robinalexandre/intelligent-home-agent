import CoreGraphics
import Foundation
import HubAPI
import HubCore
import HubFixtures
import HubStore
import ImageIO
import Testing
import UniformTypeIdentifiers

@testable import HubIntents

/// The share sheet (ARCHITECTURE §12): what another app hands over, the message it becomes,
/// the chat's limits, and the send.
@Suite("Share sheet")
struct ShareTests {
    private static let pdf = SharedItem.file(name: "invoice.pdf", mimetype: "application/pdf", data: Data("pdf".utf8))

    @Test("A provider is read as a link, words or a file by the types it registers")
    func kinds() {
        #expect(SharedItem.kind(conformingTo: [.url, .plainText]) == .link)
        #expect(SharedItem.kind(conformingTo: [.fileURL, .url]) == .file)
        #expect(SharedItem.kind(conformingTo: [.utf8PlainText]) == .text)
        #expect(SharedItem.kind(conformingTo: [.jpeg]) == .file)
        #expect(SharedItem.kind(conformingTo: [.heic, .image]) == .file)
        #expect(SharedItem.kind(conformingTo: [.pdf]) == .file)
        #expect(SharedItem.kind(conformingTo: [.rtf]) == .file)
        #expect(SharedItem.kind(conformingTo: []) == nil)
    }

    @Test("The MIME type comes from the type, else the name, else the catch-all")
    func mimetypes() {
        #expect(SharedItem.mimetype(for: .pdf, name: "x") == "application/pdf")
        #expect(SharedItem.mimetype(for: nil, name: "notes.txt") == "text/plain")
        #expect(SharedItem.mimetype(for: nil, name: "blob") == "application/octet-stream")
    }

    @Test("The words typed come first, then the links, then the shared texts")
    func text() throws {
        let draft = ShareDraft(
            items: [.text("  Un article à lire.\nDeuxième ligne  "), .link(URL(string: "https://example.com/a")!), Self.pdf],
            message: " Garde ça ")
        #expect(draft.text == "Garde ça\nhttps://example.com/a\nUn article à lire.\nDeuxième ligne")
        #expect(draft.files.map(\.name) == ["invoice.pdf"])
        let message = try draft.chatMessage()
        #expect(message.text == draft.text && message.files?.count == 1 && message.locked == nil)
        #expect(SharedItem.link(URL(string: "https://example.com/a")!).label == "example.com")
        #expect(SharedItem.text("Première\nSeconde").label == "Première")
    }

    @Test("A long text is cut at the chat's limit, after the links")
    func cut() {
        let draft = ShareDraft(items: [.link(URL(string: "https://example.com")!), .text(String(repeating: "a", count: 5000))])
        #expect(draft.text.count == ChatMessageIn.textLimit)
        #expect(draft.text.hasPrefix("https://example.com\n") && draft.text.hasSuffix("…"))
    }

    @Test("What cannot go is refused before anything is sent")
    func refusals() {
        #expect(throws: ShareDraft.Refusal.nothingToSend) { try ShareDraft(items: [.text("  ")], message: " ").check() }
        let five = Array(repeating: Self.pdf, count: 5)
        #expect(throws: ShareDraft.Refusal.tooManyFiles(limit: 4)) { try ShareDraft(items: five).check() }
        let big = SharedItem.file(name: "big.bin", mimetype: "application/octet-stream", data: Data(count: ChatUpload.maxBytes + 1))
        #expect(throws: ShareDraft.Refusal.fileTooLarge(name: "big.bin", limitBytes: ChatUpload.maxBytes)) {
            try ShareDraft(items: [big]).check()
        }
        let eight = SharedItem.file(name: "a.bin", mimetype: "application/octet-stream", data: Data(count: 8 * 1024 * 1024))
        #expect(throws: ShareDraft.Refusal.tooLargeTogether(limitBytes: ChatUpload.maxTotalBytes)) {
            try ShareDraft(items: [eight, eight]).check()
        }
        let note = SharedItem.file(name: "memo.m4a", mimetype: "audio/mp4", data: Data("a".utf8))
        #expect(throws: ShareDraft.Refusal.voiceGoesAlone) { try ShareDraft(items: [note], message: "Écoute").check() }
        #expect(throws: ShareDraft.Refusal.voiceGoesAlone) { try ShareDraft(items: [note, Self.pdf]).check() }
        #expect(throws: Never.self) { try ShareDraft(items: [note]).check() }
        #expect(throws: Never.self) { try ShareDraft(items: [Self.pdf]).check() }
    }

    @Test("A picture the hub reads goes as it is; a HEIC or a TIFF becomes a JPEG")
    func pictures() throws {
        let png = try #require(Self.picture(width: 40, height: 30, type: .png))
        let kept = SharedItem.file(name: "shot.png", mimetype: "image/png", data: png)
        #expect(ShareImage.fitted(kept) == kept)

        let tiff = try #require(Self.picture(width: 40, height: 30, type: .tiff))
        let converted = ShareImage.fitted(.file(name: "scan.tiff", mimetype: "image/tiff", data: tiff))
        guard case .file(let name, let mimetype, let data)? = converted else { Issue.record("not a file: \(String(describing: converted))"); return }
        #expect(name == "scan.jpg" && mimetype == "image/jpeg")
        #expect(ShareImage.thumbnail(data, maxPixelSize: 4096)?.width == 40)

        // Over the size limit: re-encoded and shrunk to the long side.
        let shrunk = ShareImage.fitted(kept, maxBytes: 10, longSide: 20)
        guard case .file(_, let shrunkType, let shrunkData)? = shrunk else { Issue.record("not shrunk"); return }
        #expect(shrunkType == "image/jpeg")
        #expect(ShareImage.thumbnail(shrunkData, maxPixelSize: 4096)?.width == 20)

        #expect(ShareImage.fitted(.file(name: "x.heic", mimetype: "image/heic", data: Data("nope".utf8))) == nil)
        #expect(ShareImage.fitted(Self.pdf) == Self.pdf)
        #expect(ShareImage.renamed("IMG_0042.HEIC", extension: "jpg") == "IMG_0042.jpg")
        #expect(ShareImage.renamed("", extension: "jpg") == "image.jpg")
    }

    @Test("The message reaches the chat with its files, once")
    func sends() async throws {
        let runtime = IntentRuntime.demo()
        let send = ShareSend(runtime: runtime)
        #expect(send.availability == nil)
        let draft = ShareDraft(items: [Self.pdf, .link(URL(string: "https://example.com/doc")!)], message: "Lis ça")
        let message = try draft.chatMessage()
        #expect(await send.send(message, idempotencyKey: "share-1") == .sent)
        let mock = try #require(runtime.repository.client as? MockHubClient)
        let posted = await mock.recordedRequests().filter { $0.method == "POST" && $0.path == "/chat/messages" }
        #expect(posted.count == 1)
        let body = try #require(posted.first?.body.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] })
        #expect(body["text"] as? String == "Lis ça\nhttps://example.com/doc")
        let files = try #require(body["files"] as? [[String: Any]])
        #expect(files.count == 1 && files.first?["name"] as? String == "invoice.pdf")
        #expect(files.first?["data"] as? String == Data("pdf".utf8).base64EncodedString())
    }

    @Test("Unpaired, the sheet says so and sends nothing")
    func unpaired() async {
        var options = MockOptions.fixed
        options.scenario = .unpaired
        let send = ShareSend(runtime: IntentRuntime.demo(options))
        #expect(send.availability == .notPaired)
        #expect(await send.send(ChatMessageIn(text: "Bonjour")) == .notPaired)
    }

    @Test("The chat turned off on the hub refuses; a hub that fails is said in words")
    func refusedByTheHub() async throws {
        let saved = FeatureAvailability.missing
        defer { FeatureAvailability.missing = saved }
        FeatureAvailability.missing = [.chat]
        let demo = IntentRuntime.demo()
        #expect(ShareSend(runtime: demo).availability == nil)
        let paired = IntentRuntime(repository: demo.repository, connection: .paired, pendingWrites: demo.pendingWrites)
        if FeatureAvailability.missing == [.chat] {  // No App Group in this process otherwise.
            #expect(ShareSend(runtime: paired).availability == .chatOff)
        }
        FeatureAvailability.missing = saved

        var options = MockOptions.fixed
        options.failures = [MockFailure("POST /chat/messages", .tooLarge)]
        let failing = IntentRuntime(
            repository: Repository(client: MockHubClient(options: options), stores: demo.stores), connection: .paired,
            pendingWrites: demo.pendingWrites)
        let outcome = await ShareSend(runtime: failing).send(ChatMessageIn(text: "Bonjour"))
        guard case .failed(let words) = outcome else { Issue.record("not failed: \(outcome)"); return }
        #expect(!words.isEmpty)
    }

    /// A flat picture of one colour, encoded as `type`.
    private static func picture(width: Int, height: Int, type: UTType) -> Data? {
        guard let context = CGContext(
            data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: 0,
            space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
        else { return nil }
        context.setFillColor(CGColor(red: 0.2, green: 0.4, blue: 0.8, alpha: 1))
        context.fill(CGRect(x: 0, y: 0, width: width, height: height))
        guard let image = context.makeImage() else { return nil }
        let output = NSMutableData()
        guard let destination = CGImageDestinationCreateWithData(output, type.identifier as CFString, 1, nil) else { return nil }
        CGImageDestinationAddImage(destination, image, nil)
        guard CGImageDestinationFinalize(destination) else { return nil }
        return output as Data
    }
}
