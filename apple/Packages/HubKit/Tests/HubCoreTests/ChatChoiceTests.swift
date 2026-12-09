import Foundation
import Testing
@testable import HubCore

/// A question of the assistant's asked in WhatsApp too, shown in the app's chat (API §20.6).
struct ChatChoiceTests {
    @Test func aCopyOfAnotherChatsQuestionSaysWhereItWasAsked() throws {
        let json = Data(#"""
        {"id": "c_1", "question": "Tuesday or Thursday?", "options": ["Tuesday", "Thursday"],
         "multiple": false, "answered": null, "thread": "whatsapp"}
        """#.utf8)
        let choice = try HubJSON.decoder().decode(ChatChoice.self, from: json)
        #expect(choice.thread == "whatsapp")
        #expect(choice.threadLabel == "WhatsApp")
        #expect(choice.options == ["Tuesday", "Thursday"])
    }

    @Test func anOlderHubsChoiceHasNoOtherChat() throws {
        let json = Data(#"{"id": "c_2", "question": "Which?", "options": ["A", "B"], "multiple": true}"#.utf8)
        let choice = try HubJSON.decoder().decode(ChatChoice.self, from: json)
        #expect(choice.thread == nil && choice.threadLabel == nil && choice.answered == nil)
        #expect(ChatChoice(id: "c_3", question: "?", options: ["A"], thread: "signal").threadLabel == "Signal")
    }
}
