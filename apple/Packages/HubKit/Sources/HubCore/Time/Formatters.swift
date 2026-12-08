import Foundation

/// Durations, clocks and French dates, as the guides web app wrote them.
public enum Formatters {
    /// `0:00`, `11:00`, `1:02:05`. Fractions round up, so `0:01` shows until the end.
    public static func clock(_ seconds: Double) -> String {
        let total = seconds.isFinite ? Int(min(max(0, seconds), 1e9).rounded(.up)) : 0
        let hours = total / 3600
        let minutes = (total % 3600) / 60
        let rest = total % 60
        return hours > 0
            ? String(format: "%d:%02d:%02d", hours, minutes, rest)
            : String(format: "%d:%02d", minutes, rest)
    }

    /// `45 s`, `1 min 30`, `2 min`, `1 h 05`, `2 h`.
    public static func duration(_ seconds: Int) -> String {
        let seconds = max(0, seconds)
        if seconds < 60 { return CoreText.string("core.duration.seconds \(seconds)") }
        let minutes = seconds / 60
        let rest = seconds % 60
        if minutes < 60 {
            return rest > 0
                ? CoreText.string("core.duration.minutes-seconds \(minutes) \(rest)")
                : CoreText.string("core.duration.minutes \(minutes)")
        }
        let hours = minutes / 60
        return minutes % 60 > 0
            ? CoreText.string("core.duration.hours-minutes \(hours) \(minutes % 60)")
            : CoreText.string("core.duration.hours \(hours)")
    }

    /// `18 h 30`, `9 h 05`.
    public static func time(_ time: LocalTime) -> String {
        CoreText.string("core.time.hours-minutes \(time.hour) \(time.minute)")
    }

    /// "Aujourd'hui", "Hier", "Mardi 24 novembre", and the year outside today's.
    public static func dayTitle(_ day: LocalDay, today: LocalDay) -> String {
        if day == today { return CoreText.string("core.day.today") }
        if day == today.adding(days: -1) { return CoreText.string("core.day.yesterday") }
        let style = Date.FormatStyle.dateTime.weekday(.wide).day().month(.wide)
        let text = format(day, day.year == today.year ? style : style.year())
        return text.prefix(1).uppercased() + text.dropFirst()
    }

    /// "mar. 24", or "lun. 23 nov." with the month.
    public static func shortDay(_ day: LocalDay, withMonth: Bool = false) -> String {
        withMonth
            ? format(day, .dateTime.weekday(.abbreviated).day().month(.abbreviated))
            : format(day, .dateTime.weekday(.abbreviated).day())
    }

    /// "17 nov.", and the year when `today` is given and the day is not in its year.
    public static func dayAndMonth(_ day: LocalDay, today: LocalDay? = nil) -> String {
        let style = Date.FormatStyle.dateTime.day().month(.abbreviated)
        let sameYear = today.map { $0.year == day.year } ?? true
        return format(day, sameYear ? style : style.year())
    }

    /// "24 novembre", and the year when the day is not in `today`'s.
    public static func longDay(_ day: LocalDay, today: LocalDay) -> String {
        let style = Date.FormatStyle.dateTime.day().month(.wide)
        return format(day, day.year == today.year ? style : style.year())
    }

    /// The end of a sentence: "aujourd’hui", "hier", "le 24 novembre" ("Retenu hier").
    public static func onDay(_ day: LocalDay, today: LocalDay) -> String {
        if day == today { return CoreText.string("core.on.today") }
        if day == today.adding(days: -1) { return CoreText.string("core.on.yesterday") }
        return CoreText.string("core.on.day \(longDay(day, today: today))")
    }

    /// A night, named by the evening it starts: "Cette nuit" for last night, "Nuit de samedi à
    /// dimanche" within the week, "Nuit du 24 novembre" before.
    public static func nightTitle(_ night: LocalDay, today: LocalDay) -> String {
        if night >= today.adding(days: -1) { return CoreText.string("core.night.last") }
        if night >= today.adding(days: -6) {
            let weekday = Date.FormatStyle.dateTime.weekday(.wide)
            return CoreText.string("core.night.week \(format(night, weekday)) \(format(night.adding(days: 1), weekday))")
        }
        return CoreText.string("core.night.of \(longDay(night, today: today))")
    }

    /// "Cette semaine", "Semaine dernière", "Semaine du 17 nov.", and the year outside today's.
    public static func weekTitle(_ start: LocalDay, today: LocalDay) -> String {
        let current = today.weekStart
        if start == current { return CoreText.string("core.week.this") }
        if start == current.adding(days: -7) { return CoreText.string("core.week.last") }
        return CoreText.string("core.week.of \(dayAndMonth(start, today: today))")
    }

    private static func format(_ day: LocalDay, _ style: Date.FormatStyle) -> String {
        var style = style
        style.locale = CoreText.french
        style.timeZone = .gmt
        style.calendar = .gregorianGMT
        return day.noon(in: .gmt).formatted(style)
    }
}
