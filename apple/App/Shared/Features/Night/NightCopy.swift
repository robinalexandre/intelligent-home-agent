import Foundation
import HubAPI
import HubCore
import HubDesign

/// The words of Portrait and Rêves (`Night.xcstrings`). Dates are said in words, from the
/// shared `Formatters` ("hier", "le 24 novembre", "Cette nuit").
enum NightCopy {
    static func string(_ key: String.LocalizationValue) -> String {
        String(localized: key, table: "Night", locale: .hub)
    }

    static var portraitTitle: String { string("night.portrait.title") }
    static var dreamsTitle: String { string("night.dreams.title") }

    /// The user's day, for the dates of Portrait.
    static var today: LocalDay { HubClock.today(in: .current) }

    /// The end of a sentence: "hier", "le 24 novembre".
    static func onDay(_ day: LocalDay, today: LocalDay = today) -> String {
        Formatters.onDay(day, today: today)
    }

    /// "Écrit cette nuit, …", "Écrit hier, …": a night's work is done by the next morning.
    static func written(_ night: LocalDay, today: LocalDay = today) -> String {
        let when = night >= today.adding(days: -1)
            ? string("night.waiting.last_night")
            : Formatters.onDay(night.adding(days: 1), today: today)
        return string("night.waiting.written \(when)")
    }

    /// « Retenu le 2 octobre · jusqu’au 30 novembre »
    static func factDates(_ fact: MemoryFact, today: LocalDay = today) -> String? {
        let parts = [
            fact.since.map { string("night.memory.since \(Formatters.onDay($0, today: today))") },
            fact.until.map { string("night.memory.until \(Formatters.longDay($0, today: today))") },
        ].compactMap(\.self)
        return parts.isEmpty ? nil : parts.joined(separator: " · ")
    }

    /// How likely a habit guessed for today is, in words rather than a number.
    static func likelihood(_ confidence: Double) -> String {
        switch confidence {
        case 0.7...: string("night.guesses.very_likely")
        case 0.4..<0.7: string("night.guesses.likely")
        default: string("night.guesses.possible")
        }
    }

    /// « Raconté aujourd’hui à 07:05 »
    static func told(_ date: Date, today: LocalDay) -> String {
        let ages = RelativeAge()
        let day = LocalDay(date, in: ages.calendar.timeZone)
        return string("night.dreams.told \(Formatters.onDay(day, today: today)) \(ages.clock(date))")
    }

    /// Kept or dropped, in the gender of what was answered (a dream, an idea).
    static func answered(_ answer: NightAnswer?, feminine: Bool) -> String? {
        switch answer {
        case .kept: string(feminine ? "night.answer.kept.f" : "night.answer.kept.m")
        case .dropped: string(feminine ? "night.answer.dropped.f" : "night.answer.dropped.m")
        case .unknown, nil: nil
        }
    }

    /// What a failure of these screens says: the refusals the hub words itself first, then
    /// the screens of the assistant's own messages.
    @MainActor static func message(_ error: APIError, off: String) -> String? {
        switch error {
        case .changedElsewhere: string("night.error.changed")
        case .server(409, "nothing_waiting"?, _): string("night.error.nothing_waiting")
        case .server(409, "answered"?, _): string("night.error.answered")
        case .server(409, "not_set_up"?, _): string("night.error.no_memory")
        case .invalid: string("night.error.invalid")
        default: AssistantErrorRow.message(error, off: off)
        }
    }
}
