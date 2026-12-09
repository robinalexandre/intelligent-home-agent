import Foundation
import HubCore
import HubFixtures

/// The mock's idea of now, and the local-time arithmetic of the server's time zone.
struct MockClock: Sendable {
    let mode: MockOptions.Clock
    let calendar: Calendar

    init(_ mode: MockOptions.Clock) {
        self.mode = mode
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "Europe/Paris")!
        calendar.locale = Locale(identifier: "fr_FR")
        calendar.firstWeekday = 2
        self.calendar = calendar
    }

    var now: Date {
        switch mode {
        case .live: Date()
        case .fixed(let date): date
        }
    }

    /// How far the fixtures move: instants by the exact gap, local days by whole days.
    var instantShift: TimeInterval { now.timeIntervalSince(Fixtures.now) }

    var dayShift: Int {
        let from = calendar.startOfDay(for: Fixtures.now)
        let to = calendar.startOfDay(for: now)
        return calendar.dateComponents([.day], from: from, to: to).day ?? 0
    }

    var today: String { day(of: now) }

    func day(of date: Date) -> String {
        let parts = calendar.dateComponents([.year, .month, .day], from: date)
        return String(format: "%04d-%02d-%02d", parts.year!, parts.month!, parts.day!)
    }

    func time(of date: Date) -> String {
        let parts = calendar.dateComponents([.hour, .minute], from: date)
        return String(format: "%02d:%02d", parts.hour!, parts.minute!)
    }

    func stamp(of date: Date) -> String { "\(day(of: date)) \(time(of: date))" }

    var nowStamp: String { stamp(of: now) }

    /// `YYYY-MM-DD` (start of the day) or `YYYY-MM-DD HH:MM`, local.
    func date(local text: String) -> Date? {
        let pieces = text.split(separator: " ")
        let dayParts = pieces.first?.split(separator: "-").compactMap { Int($0) } ?? []
        guard dayParts.count == 3 else { return nil }
        var components = DateComponents(year: dayParts[0], month: dayParts[1], day: dayParts[2], hour: 0, minute: 0)
        if pieces.count > 1 {
            let timeParts = pieces[1].split(separator: ":").compactMap { Int($0) }
            if timeParts.count == 2 {
                components.hour = timeParts[0]
                components.minute = timeParts[1]
            }
        }
        return calendar.date(from: components)
    }

    func day(_ text: String, plus days: Int) -> String {
        guard let date = date(local: text), let moved = calendar.date(byAdding: .day, value: days, to: date) else {
            return text
        }
        return day(of: moved)
    }

    /// A local stamp (`YYYY-MM-DD HH:MM`) moved back to now when it lies in the future.
    func notAfterNow(_ stamp: String) -> String {
        guard stamp.count > 10, let date = date(local: stamp), date > now else { return stamp }
        return nowStamp
    }

    // MARK: Schedules, as the hub reads them (`hub_notes.schedule_state`, `next_time`, `is_due`)

    /// The `state` and `next` of a reminder or task that is not closed, read against now. As the
    /// hub, only a repeating one has a `next` (docs §6.1); `upcoming` also gives a one-off's `on`
    /// while it lies ahead (a bare day at 00:00), which the overview orders "later today" by.
    func schedule(
        on: String, until: String?, every: String?, times: [String]?, done: String?
    ) -> (state: ReminderState, next: String?, upcoming: String?) {
        let rule = every.map { $0.lowercased().split(whereSeparator: \.isWhitespace).joined(separator: " ") } ?? ""
        let upcoming = rule.isEmpty
            ? (Self.stamp(on) > nowStamp ? Self.stamp(on) : nil)
            : nextTime(on: on, until: until, every: rule, times: times, done: done)
        let next = rule.isEmpty ? nil : upcoming
        if let until, until < today { return (.expired, nil, nil) }
        if isDue(on: on, every: rule, times: times, done: done) { return (.due, next, upcoming) }
        if !rule.isEmpty { return upcoming == nil ? (.expired, nil, nil) : (.later, next, upcoming) }
        if let until, String(on.prefix(10)) > until { return (.expired, nil, nil) }
        return (.later, next, upcoming)
    }

    /// When a reminder or task comes next, one-offs included (`hub_overview.next_time`).
    func upcoming(on: String, until: String?, every: String?, times: [String]?, done: String?) -> String? {
        schedule(on: on, until: until, every: every, times: times, done: done).upcoming
    }

    /// The first of the times a repeating one runs at (`min(times_of)`).
    func firstTime(on: String, times: [String]?) -> String { runTimes(on: on, times: times).first ?? "09:00" }

    /// `next_time`: the first time after now on a day the rule names, skipping the day it was done.
    func nextTime(on: String, until: String?, every rule: String, times: [String]?, done: String?) -> String? {
        let start = on.isEmpty ? nil : date(local: String(on.prefix(10)))
        if !on.isEmpty && start == nil { return nil }
        if let match = rule.wholeMatch(of: /(\d+)\s*days?/), Int(match.output.1) == 0 { return nil }
        let clock = time(of: now)
        guard let todayStart = date(local: today) else { return nil }
        let first = max(todayStart, start ?? todayStart)
        let hours = runTimes(on: on, times: times)
        for offset in 0..<400 {
            guard let date = calendar.date(byAdding: .day, value: offset, to: first) else { return nil }
            let day = day(of: date)
            if let until, day > until { return nil }
            if day == done || !runs(rule, start: start, on: date) { continue }
            for hour in hours where day > today || hour > clock {
                return "\(day) \(hour)"
            }
        }
        return nil
    }

    private func isDue(on: String, every rule: String, times: [String]?, done: String?) -> Bool {
        guard !rule.isEmpty else { return on.isEmpty || Self.stamp(on) <= nowStamp }
        let start = on.isEmpty ? nil : date(local: String(on.prefix(10)))
        if !on.isEmpty && start == nil { return false }
        guard let todayStart = date(local: today) else { return false }
        return (start.map { $0 <= todayStart } ?? true) && done != today && runs(rule, start: start, on: todayStart)
            && (runTimes(on: on, times: times).first ?? "00:00") <= time(of: now)
    }

    /// Each of `times`, else `on`'s time, else 09:00; sorted.
    private func runTimes(on: String, times: [String]?) -> [String] {
        let listed = Set((times ?? []).map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty })
        if !listed.isEmpty { return listed.sorted() }
        return [on.count > 10 ? String(on.dropFirst(11).prefix(5)) : "09:00"]
    }

    /// `runs_on`: `day`, `weekday`, `month` (on `on`'s day, or the last day of a shorter month),
    /// `"N days"` from `on`, or weekday names separated by commas (their first three letters).
    private func runs(_ rule: String, start: Date?, on date: Date) -> Bool {
        if rule == "month" || rule == "monthly" {
            let day = calendar.component(.day, from: date)
            guard let start else { return day == 1 }
            let last = calendar.range(of: .day, in: .month, for: date)?.count ?? 31
            return day == min(calendar.component(.day, from: start), last)
        }
        if let match = rule.wholeMatch(of: /(\d+)\s*days?/), let step = Int(match.output.1) {
            guard step > 0 else { return false }
            guard let start else { return true }
            let days = calendar.dateComponents([.day], from: start, to: date).day ?? 0
            return days % step == 0
        }
        var weekdays = Set<Int>()
        for word in rule.split(separator: ",").map({ $0.trimmingCharacters(in: .whitespaces) }) {
            switch word {
            case "day", "daily": weekdays.formUnion(1...7)
            case "weekday", "weekdays": weekdays.formUnion(1...5)
            default: if let number = Self.isoWeekdays[String(word.prefix(3))] { weekdays.insert(number) }
            }
        }
        let isoWeekday = (calendar.component(.weekday, from: date) + 5) % 7 + 1
        return weekdays.contains(isoWeekday)
    }

    private static let isoWeekdays = ["mon": 1, "tue": 2, "wed": 3, "thu": 4, "fri": 5, "sat": 6, "sun": 7]

    func settle(_ reminder: inout Reminder) {
        guard reminder.state != .past else { return }
        let read = schedule(
            on: reminder.on, until: reminder.until, every: reminder.every, times: reminder.times, done: reminder.done)
        reminder.state = read.state
        reminder.next = read.next
    }

    /// A task is `due` or `later`: the hub shows an expired one as `later` with no `next`.
    func settle(_ task: inout AssistantTask) {
        guard task.state != .past else { return }
        let read = schedule(on: task.on, until: task.until, every: task.every, times: task.times, done: task.done)
        task.state = read.state == .due ? .due : .later
        task.next = read.next
    }

    /// `YYYY-MM-DD` → `YYYY-MM-DD 00:00`, so stamps compare as text.
    private static func stamp(_ on: String) -> String { on.count == 10 ? "\(on) 00:00" : on }

    /// The Monday that starts the week of `day`.
    func weekStart(of day: String) -> String {
        guard let date = date(local: day) else { return day }
        let weekday = calendar.component(.weekday, from: date)
        let back = (weekday + 5) % 7
        return self.day(day, plus: -back)
    }

    /// Moves every instant of a fixture written at `fixtureNow` so that its "now" is this clock's
    /// now; local days (a trip's dates) stay as they are.
    func shift(instants text: String, since fixtureNow: Date) -> String {
        let seconds = now.timeIntervalSince(fixtureNow)
        guard seconds != 0 else { return text }
        return text.replacing(/"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z)"/) { match in
            guard let date = Instant.parse(String(match.output.1)) else { return String(match.output.0) }
            return "\"\(Instant.format(date.addingTimeInterval(seconds)))\""
        }
    }

    /// Moves every instant and local day of a fixture so that its "now" is this clock's now.
    func shift(json text: String) -> String {
        let seconds = instantShift
        let days = dayShift
        guard seconds != 0 || days != 0 else { return text }
        var result = text.replacing(/"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z)"/) { match in
            guard let date = Instant.parse(String(match.output.1)) else { return String(match.output.0) }
            return "\"\(Instant.format(date.addingTimeInterval(seconds)))\""
        }
        guard days != 0 else { return result }
        result = result.replacing(/"(\d{4}-\d{2}-\d{2})((?: \d{2}:\d{2})?)"/) { match in
            "\"\(day(String(match.output.1), plus: days))\(match.output.2)\""
        }
        return result
    }
}
