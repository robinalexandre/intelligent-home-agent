import Foundation
import Testing
@testable import HubCore

@Suite("Unread messages of the chat")
struct ChatUnreadTests {
    private func message(_ seq: Int, role: ChatRole = .assistant, kind: ChatMessageKind = .text) -> ChatMessage {
        ChatMessage(id: "m_\(seq)", seq: seq, role: role, kind: kind, text: "text \(seq)", createdAt: Date(timeIntervalSince1970: 0))
    }

    @Test("Only what came after the last message seen counts")
    func countsWhatCameAfter() {
        let thread = (1...5).map { message($0) }
        #expect(thread.unread(after: 3) == 2)
        #expect(thread.unread(after: 5) == 0)
    }

    @Test("Nothing is unread before the end was seen once")
    func nothingSeenYet() {
        #expect((1...10).map { message($0) }.unread(after: nil) == 0)
    }

    @Test("Older history and a reload never add to the count")
    func historyAndReload() {
        #expect((1...60).map { message($0) }.unread(after: 60) == 0)
        #expect((41...60).map { message($0) }.unread(after: 60) == 0)
    }

    @Test("Progress lines and the user's own words are not unread messages")
    func progressAndOwnWords() {
        let thread = [message(1), message(2, role: .user)] + (3...12).map { message($0, kind: .progress) } + [message(13)]
        #expect(thread.unread(after: 1) == 1)
    }
}
