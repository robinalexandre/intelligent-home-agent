import Testing
import UniformTypeIdentifiers
@testable import HubCore

@Suite("Files pasted in the chat")
struct PastedFileTests {
    @Test("A screenshot, a photo or a document is a file")
    func files() {
        #expect(PastedFile.type(of: ["public.png"]) == .png)
        #expect(PastedFile.type(of: ["public.heic", "public.jpeg"]) == .heic)
        #expect(PastedFile.type(of: ["com.adobe.pdf"]) == .pdf)
        #expect(PastedFile.type(of: ["com.adobe.pdf", "public.tiff"]) == .tiff)
    }

    @Test("Text stays text, styled or with a picture of itself")
    func text() {
        #expect(PastedFile.type(of: []) == nil)
        #expect(PastedFile.type(of: ["public.utf8-plain-text"]) == nil)
        #expect(PastedFile.type(of: ["public.url"]) == nil)
        #expect(PastedFile.type(of: ["public.html", "public.rtf", "com.apple.flat-rtfd", "com.apple.webarchive"]) == nil)
        #expect(PastedFile.type(of: ["public.html", "public.utf8-plain-text", "public.tiff"], text: "Total 12") == nil)
    }

    @Test("An image copied in a browser is the image, not its address")
    func browserImage() {
        #expect(PastedFile.type(of: ["public.html", "public.tiff"]) == .tiff)
        #expect(
            PastedFile.type(of: ["public.tiff", "public.url", "public.utf8-plain-text"], text: "https://example.com/a.png") == .tiff)
    }

    @Test("A text file copied from Files is a file")
    func namedText() {
        #expect(PastedFile.type(of: ["public.plain-text"], name: "notes.txt") == .plainText)
        #expect(PastedFile.type(of: ["public.comma-separated-values-text"], name: "list.csv") == .commaSeparatedText)
    }

    @Test("A file keeps its name, with an extension")
    func names() {
        #expect(PastedFile.name("offer.pdf", type: .pdf) == "offer.pdf")
        #expect(PastedFile.name("offer", type: .pdf) == "offer.pdf")
        #expect(PastedFile.name(nil, type: .pdf) == "document.pdf")
    }
}
