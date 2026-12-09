import Foundation

// The days and times the user plans their workout sessions (docs/hub-api.md §9.1,
// `GET`/`PUT /workouts/schedule`, and `today.workout_schedule` of the overview).

/// "Every Tuesday at 14:00": `weekday` 1 (Monday) to 7 (Sunday), `time` local.
public struct WorkoutSlot: Codable, Hashable, Sendable, Comparable, Identifiable {
    public var weekday: Int
    public var time: LocalTime

    public init(weekday: Int, time: LocalTime) {
        self.weekday = weekday
        self.time = time
    }

    public var id: String { "\(weekday)-\(time)" }

    public static func < (lhs: WorkoutSlot, rhs: WorkoutSlot) -> Bool {
        (lhs.weekday, lhs.time.minutesSinceMidnight) < (rhs.weekday, rhs.time.minutesSinceMidnight)
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        weekday = try c.decode(Int.self, forKey: .weekday)
        time = try c.decode(LocalTime.self, forKey: .time)
        guard (1...7).contains(weekday) else {
            throw DecodingError.dataCorruptedError(forKey: .weekday, in: c, debugDescription: "Not a weekday: \(weekday)")
        }
    }

    /// The weekday as `Calendar` counts it (1 is Sunday).
    public var calendarWeekday: Int { weekday % 7 + 1 }

    /// The API's weekday (1 is Monday) of a `Calendar` weekday (1 is Sunday).
    public static func weekday(fromCalendar value: Int) -> Int { (value + 5) % 7 + 1 }
}

/// When Aujourd'hui offers the next session: from two hours before a planned one to the end of
/// its day, or until a session is logged for it.
public struct WorkoutWindow: Codable, Hashable, Sendable {
    public var day: LocalDay?
    public var weekday: Int
    public var time: LocalTime?
    public var from: Date
    public var until: Date

    public init(day: LocalDay? = nil, weekday: Int = 1, time: LocalTime? = nil, from: Date, until: Date) {
        self.day = day
        self.weekday = weekday
        self.time = time
        self.from = from
        self.until = until
    }

    public func contains(_ now: Date) -> Bool { from <= now && now < until }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        day = try? c.decodeIfPresent(LocalDay.self, forKey: .day)
        weekday = (try? c.decodeIfPresent(Int.self, forKey: .weekday)) ?? 1
        time = try? c.decodeIfPresent(LocalTime.self, forKey: .time)
        from = try c.decode(Date.self, forKey: .from)
        until = try c.decode(Date.self, forKey: .until)
    }
}

/// `WorkoutSchedule`: the planned slots, their zone, and the window open now or next.
public struct WorkoutSchedule: Codable, Hashable, Sendable {
    public var slots: [WorkoutSlot]
    public var tz: String
    public var window: WorkoutWindow?

    public init(slots: [WorkoutSlot] = [], tz: String = TimeZone.current.identifier, window: WorkoutWindow? = nil) {
        self.slots = slots
        self.tz = tz
        self.window = window
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        let raw = (try? c.decodeIfPresent([JSONValue].self, forKey: .slots)) ?? []
        slots = raw.compactMap { try? $0.decode(as: WorkoutSlot.self) }.sorted()
        tz = (try? c.decodeIfPresent(String.self, forKey: .tz)) ?? ""
        window = try? c.decodeIfPresent(WorkoutWindow.self, forKey: .window)
    }
}

/// The body of `PUT /workouts/schedule`: the slots whole, and the phone's zone.
public struct WorkoutScheduleIn: Encodable, Hashable, Sendable {
    public var slots: [WorkoutSlot]
    public var tz: String

    public init(slots: [WorkoutSlot], tz: String = TimeZone.current.identifier) {
        self.slots = slots
        self.tz = tz
    }
}

/// Whether the hero may offer the next session: always on a server that does not plan
/// sessions (no `workout_schedule` in the overview), else only inside a planned window.
public enum SessionGate: Hashable, Sendable {
    case always
    case scheduled(WorkoutWindow?)

    public func allows(at now: Date) -> Bool {
        switch self {
        case .always: true
        case .scheduled(let window): window?.contains(now) ?? false
        }
    }
}
