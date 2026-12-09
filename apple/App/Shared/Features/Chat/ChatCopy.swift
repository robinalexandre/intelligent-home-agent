import Foundation
import HubAPI
import HubCore
import HubDesign

/// The chat's words (`Chat.xcstrings`).
enum ChatCopy {
    static func string(_ key: String) -> String {
        String(localized: String.LocalizationValue(key), table: "Chat", bundle: Bundle.main.inAppLanguage, locale: .hub)
    }

    /// A key with arguments, plurals included.
    static func text(_ key: String.LocalizationValue) -> String {
        String(localized: key, table: "Chat", bundle: Bundle.main.inAppLanguage, locale: .hub)
    }

    static func status(_ status: ChatItemStatus) -> String {
        switch status {
        case .pending, .unknown: string("chat.card.status.pending")
        case .running: string("chat.card.status.running")
        case .done: string("chat.card.status.done")
        case .failed: string("chat.card.status.failed")
        case .declined: string("chat.card.status.declined")
        case .expired: string("chat.card.status.expired")
        }
    }

    /// "Aujourd’hui · 14:32", "Hier · 09:12", "24 nov. · 18:40".
    static func moment(_ date: Date, now: Date = HubClock.now) -> String {
        let ages = RelativeAge()
        let calendar = ages.calendar
        let clock = ages.clock(date)
        if calendar.isDate(date, inSameDayAs: now) { return text("chat.moment.today \(clock)") }
        if let yesterday = calendar.date(byAdding: .day, value: -1, to: now), calendar.isDate(date, inSameDayAs: yesterday) {
            return text("chat.moment.yesterday \(clock)")
        }
        return "\(ages.shortDate(date, now: now)) · \(clock)"
    }

    /// "0:42", "1:05": a voice note's length.
    static func duration(_ seconds: TimeInterval) -> String {
        let whole = max(0, Int(seconds.rounded()))
        return String(format: "%d:%02d", whole / 60, whole % 60)
    }

    static func fileSize(_ bytes: Int) -> String {
        ByteCountFormatter.string(fromByteCount: Int64(bytes), countStyle: .file)
    }

    /// The message of DESIGN §10 for a failure of the chat, with its own words for what only the
    /// chat says (a turn queue full, the hub busy approving).
    static func failure(_ error: APIError) -> String {
        switch error {
        case .server(409, "busy"?, _): string("chat.card.busy")
        case .server(409, "proposal_changed"?, _), .server(409, "answered"?, _): string("chat.card.changed")
        case .server(409, "card_unseen"?, _): string("chat.email.unseen")
        case .notFound: string("chat.off")
        default: ErrorCopy.message(for: SessionsCopy.errorCase(error))
        }
    }
}
