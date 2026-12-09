import Foundation
import HubCore
import HubDesign

/// The words of the Watches screen (`Watches.xcstrings`). The hub sends data only: every word
/// here is the app's, every title and place an offer carries is the site's.
enum WatchesCopy {
    static func string(_ key: String.LocalizationValue) -> String {
        String(localized: key, table: "Watches", bundle: Bundle.main.inAppLanguage, locale: .hub)
    }

    /// "1 450 €", "$642", or the bare number when the site gave no currency.
    static func price(_ value: Double?, _ currency: String) -> String {
        guard let value else { return "–" }
        let digits = value == value.rounded() ? 0 : 2
        if currency.count == 3 {
            return value.formatted(.currency(code: currency).locale(.hub).precision(.fractionLength(digits)))
        }
        return value.formatted(.number.locale(.hub).precision(.fractionLength(digits)))
    }

    static func price(_ price: WatchPrice?) -> String {
        guard let price else { return "–" }
        return self.price(price.price, price.currency)
    }

    /// "−38 € since the last look", "+12 €…", nil when it did not move.
    static func change(_ change: WatchChange?, currency: String) -> String? {
        guard let change, change.amount != 0 else { return nil }
        let amount = price(abs(change.amount), currency)
        let percent = abs(change.percent).formatted(.number.locale(.hub).precision(.fractionLength(0...1)))
        return change.amount < 0
            ? string("watches.change.down \(amount) \(percent)")
            : string("watches.change.up \(amount) \(percent)")
    }

    static func status(_ status: WatchStatus) -> String? {
        switch status {
        case .pending: string("watches.status.pending")
        case .needsComputer: string("watches.status.needs_computer")
        case .budgetReached: string("watches.status.budget_reached")
        case .failing: string("watches.status.failing")
        case .paused: string("watches.status.paused")
        case .ok, .unknown: nil
        }
    }

    static func statusSymbol(_ status: WatchStatus) -> String {
        switch status {
        case .pending: "hourglass"
        case .needsComputer: "laptopcomputer.trianglebadge.exclamationmark"
        case .budgetReached: "gauge.with.needle"
        case .failing: "exclamationmark.triangle"
        case .paused: "pause.circle"
        case .ok, .unknown: "binoculars"
        }
    }

    static func kind(_ kind: WatchKind) -> String {
        switch kind {
        case .object: string("watches.kind.object")
        case .property: string("watches.kind.property")
        case .car: string("watches.kind.car")
        case .trip: string("watches.kind.trip")
        case .hotel: string("watches.kind.hotel")
        case .other, .unknown: string("watches.kind.other")
        }
    }

    static func kindSymbol(_ kind: WatchKind) -> String {
        switch kind {
        case .object: "shippingbox"
        case .property: "house"
        case .car: "car"
        case .trip: "airplane"
        case .hotel: "bed.double"
        case .other, .unknown: "binoculars"
        }
    }

    static func condition(_ condition: WatchCondition) -> String {
        switch condition {
        case .any: string("watches.condition.any")
        case .new: string("watches.condition.new")
        case .used: string("watches.condition.used")
        }
    }

    /// "Every day at 08:00", "Every 6 hours"; an unknown value as the hub wrote it.
    static func every(_ every: String, at: String) -> String {
        switch every {
        case "hour": string("watches.every.hour")
        case "3 hours": string("watches.every.3_hours")
        case "6 hours": string("watches.every.6_hours")
        case "12 hours": string("watches.every.12_hours")
        case "day": string("watches.every.day \(at)")
        case "3 days": string("watches.every.3_days \(at)")
        case "week": string("watches.every.week \(at)")
        default: every
        }
    }

    /// A choice of the form, without its time of day.
    static func everyChoice(_ every: String) -> String {
        switch every {
        case "day": string("watches.every.choice.day")
        case "3 days": string("watches.every.choice.3_days")
        case "week": string("watches.every.choice.week")
        default: self.every(every, at: "")
        }
    }

    static func site(_ site: WatchSite) -> String {
        site.source == "any" ? string("watches.site.any") : site.label
    }

    static func siteStatus(_ status: WatchSiteStatus) -> String {
        switch status {
        case .ready, .unknown: string("watches.site.ready")
        case .needsSetup: string("watches.site.needs_setup")
        case .needsComputer: string("watches.site.needs_computer")
        case .failed: string("watches.site.failed")
        case .budgetReached: string("watches.site.budget_reached")
        }
    }

    static func how(_ how: WatchSiteHow) -> String? {
        switch how {
        case .page: string("watches.how.page")
        case .feed: string("watches.how.feed")
        case .api: string("watches.how.api")
        case .search: string("watches.how.search")
        case .computer: string("watches.how.computer")
        case .unknown: nil
        }
    }

    /// "Up to 1 800 € · used · Lyon, 30 km · 3 Apr → 17 Apr".
    static func criteria(_ criteria: WatchCriteria) -> [String] {
        var lines: [String] = []
        if let top = criteria.maxPrice { lines.append(string("watches.criteria.max \(price(top, criteria.currency))")) }
        if criteria.condition != .any { lines.append(condition(criteria.condition)) }
        if !criteria.place.isEmpty {
            lines.append(criteria.radiusKm.map { string("watches.criteria.place.radius \(criteria.place) \($0)") } ?? criteria.place)
        }
        if !criteria.dateFrom.isEmpty || !criteria.dateTo.isEmpty {
            lines.append(string("watches.criteria.dates \(day(criteria.dateFrom)) \(day(criteria.dateTo))"))
        }
        return lines
    }

    static func alerts(_ alerts: WatchAlerts, currency: String) -> [String] {
        var lines: [String] = []
        if alerts.new { lines.append(string("watches.alert.new")) }
        if let drop = alerts.dropPercent {
            lines.append(string("watches.alert.drop \(drop.formatted(.number.locale(.hub).precision(.fractionLength(0...1))))"))
        }
        if let below = alerts.below { lines.append(string("watches.alert.below \(price(below, currency))")) }
        if alerts.backInStock { lines.append(string("watches.alert.stock")) }
        return lines
    }

    /// "3 Apr" from "2027-04-03"; the text as it is when it is no day.
    static func day(_ text: String) -> String {
        guard !text.isEmpty else { return "…" }
        guard let day = LocalDay(text) else { return text }
        return Formatters.shortDay(day, withMonth: true)
    }
}
