import Foundation
import HubCore
import HubIntents
import Observation

/// The sheet's state: what was shared, the words typed, and where the send stands. One
/// idempotency key per sheet, so "Réessayer" never doubles a message the hub did keep.
@MainActor @Observable
final class ShareModel {
    enum Phase: Equatable {
        case loading
        case ready
        case sending
        case sent
        /// Nothing can go from here: unpaired, or the chat off on the hub.
        case unavailable(String)
        /// The hub refused or was out of reach; the person may try again.
        case failed(String)
    }

    private(set) var items: [SharedItem] = []
    var message = ""
    private(set) var phase: Phase = .loading
    let assistantName: String

    private let send: ShareSend
    private let finish: @MainActor (Bool) -> Void
    private let key = UUID().uuidString.lowercased()

    /// - Parameter finish: ends the sheet, with whether the message left.
    init(send: ShareSend = .current(), finish: @escaping @MainActor (Bool) -> Void) {
        self.send = send
        self.finish = finish
        assistantName = send.assistantName
    }

    func load(_ inputs: [Any]) async {
        items = await ShareLoader.items(in: inputs)
        if let refused = send.availability {
            phase = .unavailable(ShareCopy.outcome(refused))
        } else {
            phase = .ready
        }
    }

    var draft: ShareDraft { ShareDraft(items: items, message: message) }

    /// Why the draft cannot go as it stands; `nothingToSend` only disables the button.
    var refusal: ShareDraft.Refusal? {
        do {
            try draft.check()
            return nil
        } catch {
            return error
        }
    }

    var canSend: Bool {
        switch phase {
        case .ready, .failed: refusal == nil
        case .loading, .sending, .sent, .unavailable: false
        }
    }

    func submit() {
        guard canSend, let outgoing = try? draft.chatMessage() else { return }
        phase = .sending
        Task {
            switch await send.send(outgoing, idempotencyKey: key) {
            case .sent:
                phase = .sent
                try? await Task.sleep(for: .milliseconds(700))
                finish(true)
            case .failed(let words):
                phase = .failed(words)
            case .notPaired, .chatOff:
                phase = .unavailable(ShareCopy.outcome(send.availability ?? .notPaired))
            }
        }
    }

    func cancel() {
        finish(false)
    }
}
