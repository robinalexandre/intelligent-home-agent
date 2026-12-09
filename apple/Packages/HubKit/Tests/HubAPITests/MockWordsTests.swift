import Foundation
import HubCore
import HubFixtures
import Testing
@testable import HubAPI

@Suite("MockWords")
struct MockWordsTests {
    private struct Table: Decodable {
        var text: [String: String]
        var topics: [String: String]
    }

    private func table(_ language: String) throws -> Table {
        let data = try #require(Fixtures.demoWords(language))
        return try JSONDecoder().decode(Table.self, from: data)
    }

    @Test func everyLanguageSaysEveryString() throws {
        #expect(Fixtures.demoLanguages == ["en", "es", "fr", "zh-Hans"])
        let english = try table("en")
        for language in Fixtures.demoLanguages {
            let other = try table(language)
            #expect(Set(other.text.keys) == Set(english.text.keys), "\(language)")
            #expect(Set(other.topics.keys) == Set(english.topics.keys), "\(language)")
            for (source, said) in other.text {
                #expect(source.components(separatedBy: "%@").count == said.components(separatedBy: "%@").count, "\(language): \(source)")
            }
        }
    }

    /// The app reads a handoff's runs and replies from these headings, whatever the language.
    @Test func theHeadingsTheAppReadsStayAsWritten() throws {
        let read = ["## Run on ", "## Reply", "## Replies"]
        for language in Fixtures.demoLanguages {
            for (source, said) in try table(language).text {
                for line in source.split(separator: "\n") where read.contains(where: { line.hasPrefix($0) }) {
                    #expect(said.split(separator: "\n").contains(line), "\(language): \(line)")
                }
            }
        }
    }

    @Test func withoutALanguageTheFixturesAreServedAsWritten() {
        let db = MockDatabase(clock: MockClock(.fixed(Fixtures.now)), empty: false)
        #expect(db.handoffs.contains { $0.title == "Fix the statement importer" })
        #expect(db.guides.contains { $0.title == "Programme haut du corps" })
        #expect(MockWords(language: "de").isAsWritten)
    }

    @Test func theDemoSpeaksOneLanguage() throws {
        let english = MockDatabase(clock: MockClock(.fixed(Fixtures.now)), empty: false, words: MockWords(language: "en"))
        let workout = try #require(english.guides.first { $0.kind == .workout })
        #expect(workout.title == "Upper body programme")
        #expect(workout.sessions.map(\.name) == ["Session A", "Session B"])
        #expect(english.logs.first?.session == "Session A" || english.logs.first?.session == "Session B")
        #expect(english.meals.contains { $0.text == "Roast chicken, brown rice and green beans" })

        let french = MockDatabase(clock: MockClock(.fixed(Fixtures.now)), empty: false, words: MockWords(language: "fr"))
        let importer = try #require(french.handoffs.first { $0.id == "2026-11-26-fix-the-importer" })
        #expect(importer.title == "Corriger l'import des relevés")
        #expect(importer.body.hasPrefix("## Objectif"))
        #expect(french.dev.prs.contains { $0.title == "feat(export): export CSV des relevés" })
        #expect(french.graph?.graph.clusters.contains { $0.label == "sécurité · infra" } == true)
        #expect(french.graph?.graph.nodes.allSatisfy { node in node.topics.allSatisfy { !$0.contains(" ") } } == true)
    }

    @Test func idsAndEnumsStayAsWritten() throws {
        let written = MockDatabase(clock: MockClock(.fixed(Fixtures.now)), empty: false)
        let chinese = MockDatabase(clock: MockClock(.fixed(Fixtures.now)), empty: false, words: MockWords(language: "zh-Hans-CN"))
        #expect(!chinese.words.isAsWritten)
        #expect(chinese.handoffs.map(\.id) == written.handoffs.map(\.id))
        #expect(chinese.handoffs.map(\.status) == written.handoffs.map(\.status))
        #expect(chinese.dev.prs.map(\.id) == written.dev.prs.map(\.id))
        #expect(chinese.graph?.graph.nodes.map(\.id) == written.graph?.graph.nodes.map(\.id))
    }

    @Test func theDayAdviceStillReadsTheMeals() {
        let written = MockDatabase(clock: MockClock(.fixed(Fixtures.now)), empty: false)
        let spanish = MockDatabase(clock: MockClock(.fixed(Fixtures.now)), empty: false, words: MockWords(language: "es"))
        #expect(spanish.advice.mapValues(\.balanced) == written.advice.mapValues(\.balanced))
        #expect(spanish.advice.values.map(\.suggestions.count).sorted() == written.advice.values.map(\.suggestions.count).sorted())
    }

    @Test func theLaunchArgumentPicksTheLanguage() {
        guard case .mock(let options) = HubMode.from(arguments: ["-HubMock", "1", "-HubMockLanguage", "app"]) else {
            Issue.record("expected the mock")
            return
        }
        #expect(options.resolvingLanguage(app: "es").language == "es")
        #expect(MockOptions.preview.resolvingLanguage(app: "es").language == nil)
        #expect(MockOptions.demo.resolvingLanguage(app: "zh-Hans").language == "zh-Hans")
    }
}
