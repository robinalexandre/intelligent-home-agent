import Foundation

/// What a goal measures (docs/hub-api.md §30). A metric the app does not know decodes as `.unknown`.
public enum GoalMetric: String, LenientEnum, CaseIterable {
    case sessions, steps, unknown
    case activeMinutes = "active_minutes"
    case mealDays = "meal_days"
    case weightKg = "weight_kg"
    case fatPercent = "fat_percent"

    public static let unknownValue = GoalMetric.unknown
    /// The metrics the app can make a goal of, in the order it offers them.
    public static let offered: [GoalMetric] = [.sessions, .steps, .activeMinutes, .mealDays, .weightKg, .fatPercent]

    /// A target to reach from the latest reading: no period.
    public var isBody: Bool { self == .weightKg || self == .fatPercent }
}

public enum GoalPeriod: String, LenientEnum, CaseIterable {
    case week, month, year, unknown

    public static let unknownValue = GoalPeriod.unknown
    public static let offered: [GoalPeriod] = [.week, .month, .year]
}

/// Where a goal stands; a status the app does not know is `.unknown`, which shows no ring.
public enum GoalStatus: String, LenientEnum, CaseIterable {
    case done, behind, unknown
    case onTrack = "on_track"

    public static let unknownValue = GoalStatus.unknown
}

extension KeyedDecodingContainer {
    fileprivate func lenient<T: Decodable>(_ type: T.Type, _ key: Key) -> T? {
        (try? decodeIfPresent(type, forKey: key)) ?? nil
    }

    fileprivate func lenientList<T: Decodable>(_ type: T.Type, _ key: Key) -> [T] {
        guard let items = try? decodeIfPresent([GoalLenientItem<T>].self, forKey: key) else { return [] }
        return items.compactMap(\.value)
    }
}

private struct GoalLenientItem<T: Decodable>: Decodable {
    let value: T?

    init(from decoder: any Decoder) throws {
        value = try? T(from: decoder)
    }
}

/// The days a goal's period covers, `YYYY-MM-DD`.
public struct GoalSpan: Codable, Hashable, Sendable {
    public var first: String
    public var last: String

    public init(first: String, last: String) {
        self.first = first
        self.last = last
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        first = c.lenient(String.self, .first) ?? ""
        last = c.lenient(String.self, .last) ?? ""
    }

    enum CodingKeys: String, CodingKey { case first, last }
}

/// A goal's figure against its target. `value` and `fraction` are `nil` when no source gives them.
public struct GoalProgress: Codable, Hashable, Sendable {
    public var value: Double?
    public var target: Double
    public var unit: String
    public var fraction: Double?
    public var status: GoalStatus
    public var period: GoalSpan?
    public var elapsed: Double?
    /// The hub would say it unasked: it is behind, or just reached.
    public var mention: Bool

    public init(
        value: Double? = nil, target: Double, unit: String = "", fraction: Double? = nil, status: GoalStatus = .unknown,
        period: GoalSpan? = nil, elapsed: Double? = nil, mention: Bool = false
    ) {
        self.value = value
        self.target = target
        self.unit = unit
        self.fraction = fraction
        self.status = status
        self.period = period
        self.elapsed = elapsed
        self.mention = mention
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        value = c.lenient(Double.self, .value)
        target = c.lenient(Double.self, .target) ?? 0
        unit = c.lenient(String.self, .unit) ?? ""
        fraction = c.lenient(Double.self, .fraction)
        status = c.lenient(GoalStatus.self, .status) ?? .unknown
        period = c.lenient(GoalSpan.self, .period)
        elapsed = c.lenient(Double.self, .elapsed)
        mention = c.lenient(Bool.self, .mention) ?? false
    }

    enum CodingKeys: String, CodingKey { case value, target, unit, fraction, status, period, elapsed, mention }

    /// The ring's fill, 0 to 1; `nil` (no ring) when the status or the figure is unknown.
    public var ringFraction: Double? {
        guard status != .unknown, let fraction else { return nil }
        return min(max(fraction, 0), 1)
    }
}

public struct Goal: Codable, Hashable, Sendable, Identifiable {
    public var id: String
    public var metric: GoalMetric
    public var period: GoalPeriod?
    public var target: Double
    public var label: String?
    public var start: Double?
    public var createdAt: String?
    public var progress: GoalProgress?

    public init(
        id: String, metric: GoalMetric, period: GoalPeriod? = nil, target: Double, label: String? = nil,
        start: Double? = nil, createdAt: String? = nil, progress: GoalProgress? = nil
    ) {
        self.id = id
        self.metric = metric
        self.period = period
        self.target = target
        self.label = label
        self.start = start
        self.createdAt = createdAt
        self.progress = progress
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        metric = c.lenient(GoalMetric.self, .metric) ?? .unknown
        period = c.lenient(GoalPeriod.self, .period)
        target = c.lenient(Double.self, .target) ?? 0
        let text = c.lenient(String.self, .label)?.trimmingCharacters(in: .whitespacesAndNewlines)
        label = (text?.isEmpty ?? true) ? nil : text
        start = c.lenient(Double.self, .start)
        createdAt = c.lenient(String.self, .createdAt)
        progress = c.lenient(GoalProgress.self, .progress)
    }

    enum CodingKeys: String, CodingKey {
        case id, metric, period, target, label, start, progress
        case createdAt = "created_at"
    }

    public var status: GoalStatus { progress?.status ?? .unknown }
}

/// What a metric is measured in, whether it is a body target (no period) and whether a source
/// can measure it now: the app offers only those.
public struct GoalMetricInfo: Codable, Hashable, Sendable {
    public var unit: String
    public var body: Bool
    public var available: Bool

    public init(unit: String = "", body: Bool = false, available: Bool = false) {
        self.unit = unit
        self.body = body
        self.available = available
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        unit = c.lenient(String.self, .unit) ?? ""
        body = c.lenient(Bool.self, .body) ?? false
        available = c.lenient(Bool.self, .available) ?? false
    }

    enum CodingKeys: String, CodingKey { case unit, body, available }
}

/// `metrics` and `periods`, in `GET /goals` and `GET /activity`.
public struct GoalCatalog: Hashable, Sendable {
    public var metrics: [String: GoalMetricInfo]
    public var periods: [GoalPeriod]

    public init(metrics: [String: GoalMetricInfo] = [:], periods: [GoalPeriod] = GoalPeriod.offered) {
        self.metrics = metrics
        self.periods = periods
    }

    public func info(_ metric: GoalMetric) -> GoalMetricInfo? { metrics[metric.rawValue] }

    /// The metrics a new goal can be made of: known to the app and measurable now.
    public var offered: [GoalMetric] {
        GoalMetric.offered.filter { info($0)?.available == true }
    }
}

extension KeyedDecodingContainer {
    fileprivate func catalog(metrics: Key, periods: Key) -> GoalCatalog {
        let raw = lenient([String: GoalLenientItem<GoalMetricInfo>].self, metrics) ?? [:]
        let known = lenientList(GoalPeriod.self, periods).filter { $0 != .unknown }
        return GoalCatalog(
            metrics: raw.compactMapValues(\.value), periods: known.isEmpty ? GoalPeriod.offered : known)
    }
}

/// `GET /goals`.
public struct GoalsPage: Codable, Hashable, Sendable {
    public var goals: [Goal]
    public var catalog: GoalCatalog

    public init(goals: [Goal] = [], catalog: GoalCatalog = GoalCatalog()) {
        self.goals = goals
        self.catalog = catalog
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        goals = c.lenientList(Goal.self, .goals)
        catalog = c.catalog(metrics: .metrics, periods: .periods)
    }

    public func encode(to encoder: any Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encode(goals, forKey: .goals)
        try c.encode(catalog.metrics, forKey: .metrics)
        try c.encode(catalog.periods, forKey: .periods)
    }

    enum CodingKeys: String, CodingKey { case goals, metrics, periods }
}

/// `POST` and `PUT /goals…`'s answer.
public struct GoalResponse: Codable, Hashable, Sendable {
    public var goal: Goal

    public init(goal: Goal) {
        self.goal = goal
    }
}

/// One day of the week at a glance; a figure no source gave is `nil`, never zero.
public struct ActivityDay: Codable, Hashable, Sendable, Identifiable {
    public var date: String
    public var future: Bool
    public var sessions: Int?
    public var minutes: Double?
    public var steps: Double?
    public var activeMinutes: Double?

    public var id: String { date }

    public init(
        date: String, future: Bool = false, sessions: Int? = nil, minutes: Double? = nil, steps: Double? = nil,
        activeMinutes: Double? = nil
    ) {
        self.date = date
        self.future = future
        self.sessions = sessions
        self.minutes = minutes
        self.steps = steps
        self.activeMinutes = activeMinutes
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        date = try c.decode(String.self, forKey: .date)
        future = c.lenient(Bool.self, .future) ?? false
        sessions = c.lenient(Int.self, .sessions)
        minutes = c.lenient(Double.self, .minutes)
        steps = c.lenient(Double.self, .steps)
        activeMinutes = c.lenient(Double.self, .activeMinutes)
    }

    enum CodingKeys: String, CodingKey {
        case date, future, sessions, minutes, steps
        case activeMinutes = "active_minutes"
    }
}

/// This week, Monday to Sunday.
public struct ActivityWeek: Codable, Hashable, Sendable {
    public var first: String
    public var last: String
    public var today: String
    public var sessions: Int?
    public var days: [ActivityDay]

    public init(first: String = "", last: String = "", today: String = "", sessions: Int? = nil, days: [ActivityDay] = []) {
        self.first = first
        self.last = last
        self.today = today
        self.sessions = sessions
        self.days = days
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        first = c.lenient(String.self, .first) ?? ""
        last = c.lenient(String.self, .last) ?? ""
        today = c.lenient(String.self, .today) ?? ""
        sessions = c.lenient(Int.self, .sessions)
        days = c.lenientList(ActivityDay.self, .days)
    }

    enum CodingKeys: String, CodingKey { case first, last, today, sessions, days }
}

/// `GET /activity`: the week and every goal's progress in one answer.
public struct ActivityPage: Codable, Hashable, Sendable {
    public var week: ActivityWeek
    public var goals: [Goal]
    public var catalog: GoalCatalog

    public init(week: ActivityWeek = ActivityWeek(), goals: [Goal] = [], catalog: GoalCatalog = GoalCatalog()) {
        self.week = week
        self.goals = goals
        self.catalog = catalog
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        week = c.lenient(ActivityWeek.self, .week) ?? ActivityWeek()
        goals = c.lenientList(Goal.self, .goals)
        catalog = c.catalog(metrics: .metrics, periods: .periods)
    }

    public func encode(to encoder: any Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encode(week, forKey: .week)
        try c.encode(goals, forKey: .goals)
        try c.encode(catalog.metrics, forKey: .metrics)
        try c.encode(catalog.periods, forKey: .periods)
    }

    enum CodingKeys: String, CodingKey { case week, goals, metrics, periods }
}

extension ActivityPage {
    /// Whether any day of the week has a figure at all.
    public var hasWeekFigures: Bool {
        week.days.contains { $0.steps != nil || $0.activeMinutes != nil || $0.sessions != nil }
    }
}

/// What `POST /goals` and `PUT /goals/{id}` send; only the fields set are sent. A label of `""`
/// clears it.
public struct GoalInput: Codable, Hashable, Sendable {
    public var metric: GoalMetric?
    public var period: GoalPeriod?
    public var target: Double?
    public var label: String?

    public init(metric: GoalMetric? = nil, period: GoalPeriod? = nil, target: Double? = nil, label: String? = nil) {
        self.metric = metric
        self.period = period
        self.target = target
        self.label = label
    }
}
