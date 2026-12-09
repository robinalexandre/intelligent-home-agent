import Foundation
import HubCore

// `GET`/`PUT /workouts/schedule` (`docs/hub-api.md` §9.1) and the overview's
// `today.workout_schedule`, with the window rules of `workout_schedule.py`.

extension MockServer {
    static let maxWorkoutSlots = 14

    func workoutScheduleRoute(_ request: MockRequest, parts: [String]) throws(APIError) -> MockResponse {
        guard parts == ["workouts", "schedule"] else { throw .notFound }
        switch request.method {
        case "GET":
            return .json(workoutSchedule())
        case "PUT":
            let body = try request.decode(WorkoutScheduleBody.self)
            guard let slots = body.slots else { throw .invalid(field: "slots", detail: "slots must be a list of {weekday, time}.") }
            for (index, slot) in slots.enumerated() {
                guard (1...7).contains(slot.weekday) else {
                    throw .invalid(field: "slots[\(index)].weekday", detail: "weekday must be 1 (Monday) to 7 (Sunday).")
                }
                guard LocalTime(slot.time) != nil, slot.time.count == 5 else {
                    throw .invalid(field: "slots[\(index)].time", detail: "time must be HH:MM.")
                }
            }
            let kept = Set(slots.compactMap { slot in LocalTime(slot.time).map { WorkoutSlot(weekday: slot.weekday, time: $0) } })
            guard kept.count <= Self.maxWorkoutSlots else {
                throw .invalid(field: "slots", detail: "At most \(Self.maxWorkoutSlots) planned sessions.")
            }
            if let tz = body.tz {
                guard TimeZone(identifier: tz) != nil else {
                    throw .invalid(field: "tz", detail: "tz must be an IANA time zone, such as Europe/Paris.")
                }
                db.workoutZone = tz
            }
            db.workoutSlots = kept.sorted()
            return .json(workoutSchedule())
        default:
            throw .notFound
        }
    }

    /// `schedule_out`: the slots, their zone and the window open now or next.
    func workoutSchedule() -> WorkoutSchedule {
        WorkoutSchedule(slots: db.workoutSlots, tz: db.workoutZone, window: workoutWindow())
    }

    /// From two hours before a planned session to the end of its day; a slot a logged session
    /// of that day counts for (the nearest one) is done.
    private func workoutWindow() -> WorkoutWindow? {
        let clock = db.clock
        var calendar = clock.calendar
        calendar.timeZone = TimeZone(identifier: db.workoutZone) ?? clock.calendar.timeZone
        let now = clock.now
        let today = calendar.startOfDay(for: now)
        var found: WorkoutWindow?
        for offset in -1...7 {
            guard let day = calendar.date(byAdding: .day, value: offset, to: today),
                  let next = calendar.date(byAdding: .day, value: 1, to: day)
            else { continue }
            let weekday = WorkoutSlot.weekday(fromCalendar: calendar.component(.weekday, from: day))
            let ofDay = db.workoutSlots.filter { $0.weekday == weekday }
            let parts = calendar.dateComponents([.year, .month, .day], from: day)
            let dayText = String(format: "%04d-%02d-%02d", parts.year!, parts.month!, parts.day!)
            var done: Set<WorkoutSlot> = []
            for log in db.logs where log.day.description == dayText && !ofDay.isEmpty {
                let at = LocalTime(log.time)?.minutesSinceMidnight
                let nearest = at.map { minutes in
                    ofDay.min { abs($0.time.minutesSinceMidnight - minutes) < abs($1.time.minutesSinceMidnight - minutes) }!
                } ?? ofDay[0]
                done.insert(nearest)
            }
            for slot in ofDay where !done.contains(slot) {
                guard let planned = calendar.date(bySettingHour: slot.time.hour, minute: slot.time.minute, second: 0, of: day)
                else { continue }
                let opens = planned.addingTimeInterval(-2 * 3600)
                guard next > now else { continue }
                if found.map({ opens < $0.from }) ?? true {
                    found = WorkoutWindow(day: LocalDay(dayText), weekday: weekday, time: slot.time, from: opens, until: next)
                }
            }
        }
        return found
    }
}

/// `PUT /workouts/schedule` as sent, read loosely so the route names the wrong field.
struct WorkoutScheduleBody: Decodable {
    struct Slot: Decodable {
        var weekday: Int
        var time: String
    }

    var slots: [Slot]?
    var tz: String?
}

extension MockDatabase {
    /// The demo plans a session on the hour an hour from now, so Aujourd'hui shows how a planned
    /// session is offered.
    static func soonSlot(clock: MockClock) -> WorkoutSlot {
        let later = clock.now.addingTimeInterval(3600)
        let weekday = WorkoutSlot.weekday(fromCalendar: clock.calendar.component(.weekday, from: later))
        return WorkoutSlot(weekday: weekday, time: LocalTime(hour: clock.calendar.component(.hour, from: later), minute: 0))
    }
}
