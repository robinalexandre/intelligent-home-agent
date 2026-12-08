import Testing
@testable import HubCore

@Suite("French elision before the assistant's name")
struct FrenchTests {
    @Test("que, de, le and la elide before Iris, Hugo and Élise, never before Sam")
    func elision() {
        #expect(French.before(.que, "Iris") == "qu’Iris")
        #expect(French.before(.que, "Sam") == "que Sam")
        #expect(French.before(.que, "Hugo") == "qu’Hugo")
        #expect(French.before(.que, "Élise") == "qu’Élise")
        #expect(French.before(.de, "Iris") == "d’Iris")
        #expect(French.before(.de, "Sam") == "de Sam")
        #expect(French.before(.de, "Élise") == "d’Élise")
        #expect(French.before(.le, "Hugo") == "l’Hugo")
        #expect(French.before(.la, "Élise") == "l’Élise")
        #expect(French.before(.la, "Sam") == "la Sam")
        #expect(French.before(.que, "Assistant") == "qu’Assistant")
    }
}
