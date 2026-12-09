import Foundation
import HubCore

// The Activity screen (§30): the goals the user sets and this week at a glance. The week is
// written around the mock's today; a goal made here starts at zero.
extension MockServer {
    static let goalLimit = 20

    func goalsRoute(_ request: MockRequest, parts: [String]) throws(APIError) -> MockResponse {
        switch (request.method, Self.shape(parts, words: ["goals", "activity"])) {
        case ("GET", "goals"):
            return .json(GoalsPage(goals: db.goals, catalog: db.goalCatalog))

        case ("GET", "activity"):
            return .json(ActivityPage(week: activityWeek(), goals: db.goals, catalog: db.goalCatalog))

        case ("POST", "goals"):
            let input = try request.decode(GoalInput.self)
            guard db.goals.count < Self.goalLimit else {
                throw .invalid(field: "goals", detail: "At most \(Self.goalLimit) goals: delete one first.")
            }
            let goal = try newGoal(input)
            db.goals.append(goal)
            return .json(GoalResponse(goal: goal), status: 201)

        case ("PUT", "goals/*"):
            guard let index = db.goals.firstIndex(where: { $0.id == parts[1] }) else { throw .notFound }
            let input = try request.decode(GoalInput.self)
            var goal = db.goals[index]
            if let metric = input.metric, metric != goal.metric {
                throw .invalid(field: "metric", detail: "A goal's metric cannot change: make another goal.")
            }
            if let period = input.period {
                guard !goal.metric.isBody else {
                    throw .invalid(field: "period", detail: "\(goal.metric.rawValue) is a target to reach: it has no period.")
                }
                guard GoalPeriod.offered.contains(period) else {
                    throw .invalid(field: "period", detail: "period must be one of week, month, year.")
                }
                goal.period = period
            }
            if let target = input.target { goal.target = try Self.checked(target, for: goal.metric) }
            if let label = input.label { goal.label = Self.cleaned(label) }
            goal.progress = Self.progress(of: goal, from: db.goals[index].progress)
            db.goals[index] = goal
            return .json(GoalResponse(goal: goal))

        case ("DELETE", "goals/*"):
            guard db.goals.contains(where: { $0.id == parts[1] }) else { throw .notFound }
            db.goals.removeAll { $0.id == parts[1] }
            return .noContent

        default:
            throw .notFound
        }
    }

    private func newGoal(_ input: GoalInput) throws(APIError) -> Goal {
        guard let metric = input.metric, GoalMetric.offered.contains(metric) else {
            throw .invalid(field: "metric", detail: "metric must be one of sessions, steps, active_minutes, meal_days, weight_kg, fat_percent.")
        }
        let period: GoalPeriod?
        if metric.isBody {
            guard input.period == nil else {
                throw .invalid(field: "period", detail: "\(metric.rawValue) is a target to reach: it has no period.")
            }
            period = nil
        } else {
            guard let asked = input.period, GoalPeriod.offered.contains(asked) else {
                throw .invalid(field: "period", detail: "period must be one of week, month, year.")
            }
            period = asked
        }
        guard let target = input.target else { throw .invalid(field: "target", detail: "target is a number.") }
        var goal = Goal(
            id: "g\(db.nextHex(12))", metric: metric, period: period, target: try Self.checked(target, for: metric),
            label: input.label.flatMap(Self.cleaned), createdAt: Instant.format(db.clock.now))
        goal.progress = Self.progress(of: goal, from: nil)
        return goal
    }

    private static func checked(_ target: Double, for metric: GoalMetric) throws(APIError) -> Double {
        let range: ClosedRange<Double> =
            switch metric {
            case .sessions: 1...1000
            case .steps: 500...100_000
            case .activeMinutes: 5...100_000
            case .mealDays: 1...366
            case .weightKg: 20...400
            case .fatPercent: 3...70
            case .unknown: 0...0
            }
        guard range.contains(target) else {
            throw .invalid(field: "target", detail: "target must be between \(Int(range.lowerBound)) and \(Int(range.upperBound)).")
        }
        return metric.isBody ? target : target.rounded()
    }

    private static func cleaned(_ label: String) -> String? {
        let text = label.split(whereSeparator: \.isWhitespace).joined(separator: " ")
        return text.isEmpty ? nil : String(text.prefix(80))
    }

    /// The figure a goal made or changed here starts from: what it had, else nothing measured yet.
    private static func progress(of goal: Goal, from old: GoalProgress?) -> GoalProgress {
        let value = old?.value
        let fraction = value.map { goal.target > 0 ? $0 / goal.target : 0 }
        let status: GoalStatus =
            if let fraction { fraction >= 1 ? .done : .onTrack } else { .unknown }
        return GoalProgress(
            value: value, target: goal.target, unit: old?.unit ?? "", fraction: fraction.map { min($0, 1) },
            status: status, period: old?.period, elapsed: old?.elapsed)
    }

    private func activityWeek() -> ActivityWeek {
        let today = db.clock.today
        let first = db.clock.weekStart(of: today)
        let figures: [(sessions: Int, minutes: Double, steps: Double, active: Double?)] = [
            (1, 45, 9400, 52), (0, 0, 6100, 24), (1, 30, 11_200, 61), (0, 0, 7300, 38), (1, 50, 8800, nil),
            (0, 0, 12_400, 74), (0, 0, 5200, 19),
        ]
        let days = figures.enumerated().map { offset, figure in
            let date = db.clock.day(first, plus: offset)
            guard date <= today else { return ActivityDay(date: date, future: true) }
            return ActivityDay(
                date: date, sessions: figure.sessions, minutes: figure.minutes, steps: figure.steps,
                activeMinutes: figure.active)
        }
        return ActivityWeek(
            first: first, last: db.clock.day(first, plus: 6), today: today,
            sessions: days.compactMap(\.sessions).reduce(0, +), days: days)
    }
}
