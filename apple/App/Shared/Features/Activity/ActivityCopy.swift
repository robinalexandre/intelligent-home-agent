import Foundation
import HubCore
import HubDesign

/// The words of the Activity screen (`Activity.xcstrings`). The hub sends figures and statuses
/// only; every word, and the sentence that says what a goal is, is the app's.
enum ActivityCopy {
    static func string(_ key: String.LocalizationValue) -> String {
        String(localized: key, table: "Activity", bundle: Bundle.main.inAppLanguage, locale: .hub)
    }

    static func number(_ value: Double) -> String {
        value.formatted(.number.locale(.hub).precision(.fractionLength(0...1)))
    }

    static func metric(_ metric: GoalMetric) -> String {
        switch metric {
        case .sessions: string("activity.metric.sessions")
        case .steps: string("activity.metric.steps")
        case .activeMinutes: string("activity.metric.active_minutes")
        case .mealDays: string("activity.metric.meal_days")
        case .weightKg: string("activity.metric.weight")
        case .fatPercent: string("activity.metric.fat")
        case .unknown: string("activity.metric.unknown")
        }
    }

    static func metricSymbol(_ metric: GoalMetric) -> String {
        switch metric {
        case .sessions: "figure.strengthtraining.traditional"
        case .steps: "figure.walk"
        case .activeMinutes: "flame"
        case .mealDays: "fork.knife"
        case .weightKg: "scalemass"
        case .fatPercent: "percent"
        case .unknown: "target"
        }
    }

    /// A figure with its unit, as the person reads it: "150 min", "72 kg", "18 %", "3".
    static func figure(_ value: Double, _ metric: GoalMetric) -> String {
        switch metric {
        case .activeMinutes: string("activity.figure.minutes \(number(value))")
        case .weightKg: string("activity.figure.kg \(number(value))")
        case .fatPercent: string("activity.figure.percent \(number(value))")
        default: number(value)
        }
    }

    static func period(_ period: GoalPeriod?) -> String? {
        switch period {
        case .week: string("activity.period.week")
        case .month: string("activity.period.month")
        case .year: string("activity.period.year")
        case .unknown, nil: nil
        }
    }

    /// What the goal asks, in one sentence: "3 sport sessions, this week", "72 kg".
    static func sentence(_ goal: Goal) -> String {
        let target = figure(goal.target, goal.metric)
        guard let period = period(goal.period) else {
            return string("activity.sentence.body \(metric(goal.metric)) \(target)")
        }
        return string("activity.sentence.period \(metric(goal.metric)) \(target) \(period)")
    }

    /// The title of a goal's row: the name the person gave it, else the sentence.
    static func title(_ goal: Goal) -> String { goal.label ?? metric(goal.metric) }

    /// "2 of 3", or the sentence alone while no source gives a figure.
    static func standing(_ goal: Goal) -> String {
        guard let value = goal.progress?.value else { return sentence(goal) }
        return string("activity.standing \(figure(value, goal.metric)) \(figure(goal.target, goal.metric))")
            + " · " + (period(goal.period) ?? string("activity.standing.to_reach"))
    }

    static func status(_ status: GoalStatus) -> String {
        switch status {
        case .done: string("activity.status.done")
        case .onTrack: string("activity.status.on_track")
        case .behind: string("activity.status.behind")
        case .unknown: string("activity.status.unknown")
        }
    }

    /// The first letter of a day's name, from its date.
    static func weekday(_ date: String) -> String {
        guard let day = LocalDay(date)?.noon(in: .current) else { return "" }
        return day.formatted(.dateTime.weekday(.narrow).locale(.hub))
    }

    static func weekdayName(_ date: String) -> String {
        guard let day = LocalDay(date)?.noon(in: .current) else { return date }
        return day.formatted(.dateTime.weekday(.wide).locale(.hub))
    }
}
