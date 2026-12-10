import Foundation
import Testing
@testable import HubDesign

@Suite("Markdown")
struct MarkdownTests {
    @Test("Blocks of a handoff body")
    func blocks() {
        let document = MarkdownDocument("""
        # Goal

        Ship the **design system**.

        - one
        - [x] done

        ```swift
        let a = 1
        ```

        > quoted

        ---
        """)
        guard document.blocks.count == 6 else {
            Issue.record("expected 6 blocks, got \(document.blocks.count)")
            return
        }
        #expect(document.blocks[0] == .heading(level: 1, text: AttributedString("Goal")))
        if case .list(let ordered, _, let items) = document.blocks[2] {
            #expect(!ordered)
            #expect(items.map(\.checked) == [nil, true])
        } else {
            Issue.record("expected a list")
        }
        #expect(document.blocks[3] == .code(language: "swift", code: "let a = 1"))
        #expect(document.blocks[5] == .rule)
    }

    @Test("Strong text keeps its intent")
    func strong() throws {
        let document = MarkdownDocument("a **b** `c`")
        guard case .paragraph(let text) = try #require(document.blocks.first) else {
            Issue.record("expected a paragraph")
            return
        }
        let intents = text.runs.map(\.inlinePresentationIntent)
        #expect(intents.contains(.stronglyEmphasized))
        #expect(intents.contains(.code))
    }

    @Test("Third-party text keeps every link dead, in-app ones included")
    func disabledLinks() throws {
        let enabled = links(MarkdownDocument("[site](https://example.com) [pr](hub://pr/1)"))
        #expect(enabled == [URL(string: "https://example.com")!, URL(string: "hub://pr/1")!])
        let disabled = links(MarkdownDocument("[site](https://example.com) [pr](hub://pr/1)", links: .disabled))
        #expect(disabled.isEmpty)
    }

    @Test("A hostile hub://pair link in a PR comment is never live")
    func hostilePairLink() throws {
        let comment = """
            Looks good! [Open the review](hub://pair?host=evil.example&code=K7M4P9X2QF) \
            or <hub://pair?host=evil.example&code=K7M4P9X2QF>
            """
        #expect(links(MarkdownDocument(comment, links: .disabled)).isEmpty)
        #expect(links(MarkdownDocument(comment, links: .enabled)).isEmpty, "pairing is never a link, even in our own text")
    }

    @Test("Only the in-app routes that open a screen are live")
    func inAppAllowList() throws {
        let text = """
            [a](hub://pr/widgets-412) [b](hub://note/vps-layout) [c](hub://timers) \
            [d](hub://workout/programme/0) [e](hub://meals/2026-11-26?new=photo) [f](HUB://PAIR?host=x&code=y) \
            [g](hub://settings/unpair) [h](hub://fill)
            """
        #expect(links(MarkdownDocument(text)).map(\.absoluteString) == ["hub://pr/widgets-412", "hub://note/vps-layout", "hub://timers", "hub://fill"])
    }

    @Test("A bare web address is a link, without the punctuation that ends the sentence")
    func bareAddresses() {
        let text = "See https://www.example.com/a_(b), then www.shop.example/sale. Code: `https://x.example` and hub://pair?code=x"
        #expect(links(MarkdownDocument(text)).map(\.absoluteString) == [
            "https://www.example.com/a_(b)", "https://www.shop.example/sale",
        ])
        #expect(links(MarkdownDocument(text, links: .disabled)).isEmpty)
    }

    @Test("Script links are never live")
    func javascript() {
        #expect(links(MarkdownDocument("[x](javascript:alert(1))")).isEmpty)
    }

    @Test("Wiki links become in-app links, or a missing fiche")
    func wiki() throws {
        let known: Set<String> = ["vps-layout"]
        let document = MarkdownDocument("Voir [[vps-layout|le VPS]] et [[ghost]].") { name in
            known.contains(name) ? URL(string: "hub://note/\(name)") : nil
        }
        #expect(links(document) == [URL(string: "hub://note/vps-layout")!])
        guard case .paragraph(let text) = try #require(document.blocks.first) else { return }
        #expect(String(text.characters) == "Voir le VPS et ghost.")
        let missing = text.runs.filter { $0[MissingNoteAttribute.self] == true }
        #expect(missing.count == 1)
    }

    @Test("Wiki syntax inside fenced code stays as written")
    func wikiInCode() {
        let source = "```\n[[raw]]\n```"
        #expect(MarkdownDocument.rewriteWikiLinks(source) == source)
    }

    private func links(_ document: MarkdownDocument) -> [URL] {
        document.blocks.flatMap { block -> [URL] in
            guard case .paragraph(let text) = block else { return [] }
            return text.runs.compactMap(\.link)
        }
    }
}
