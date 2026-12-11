import Foundation
import HubAPI
import HubCore
import HubDesign
import HubStore

/// The share sheet's message sent to the app's chat (hub-api.md §20.3), on the paired hub's
/// pairing read from the shared Keychain (`IntentRuntime`), or the fixtures in demo mode. Like
/// the composer, and unlike a widget's write, it goes now or not at all: the sheet shows the
/// failure and offers to try again, since nobody would see an outbox from there.
public struct ShareSend: Sendable {
    public enum Outcome: Sendable, Hashable {
        case sent
        /// No pairing in the shared Keychain (or none this process can read).
        case notPaired
        /// The hub does not serve the chat, or the user turned it off (hub-api.md §2.5).
        case chatOff
        /// The hub refused or could not be reached; the message as the error screens word it.
        case failed(String)
    }

    let runtime: IntentRuntime

    public init(runtime: IntentRuntime) {
        self.runtime = runtime
    }

    /// The runtime of this process: the shared Keychain's pairing, or the demo the app recorded.
    public static func current() -> ShareSend {
        ShareSend(runtime: .current())
    }

    /// Whether anything can be sent from here, before the person types a word.
    public var availability: Outcome? {
        guard runtime.isConnected else { return .notPaired }
        guard runtime.offers(.chat) else { return .chatOff }
        return nil
    }

    /// The assistant's name as the hub gave it, for the sheet's title.
    public var assistantName: String { AssistantName.saved }

    public func send(_ message: ChatMessageIn, idempotencyKey: String = UUID().uuidString.lowercased()) async -> Outcome {
        if let refused = availability { return refused }
        do {
            _ = try await runtime.repository.client.send(Routes.Chat.send(message, idempotencyKey: idempotencyKey))
            return .sent
        } catch {
            return .failed(ErrorCopy.message(for: ErrorCase(notificationError: error)))
        }
    }
}
