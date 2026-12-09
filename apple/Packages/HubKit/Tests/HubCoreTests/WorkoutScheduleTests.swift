import Foundation
import HubFixtures
import Testing
@testable import HubCore

@Suite("Planned sessions: the schedule, and when Aujourd'hui offers the next session")
struct WorkoutScheduleTests {
    let now = Fixtures.now
    let next = PersoHeroChoice.NextSession(guideID: "g", guideTitle: "Haut du corps", session: 1, sessionName: "Séance B")

    private func today(_ json: String) throws -> TodayBlock {
        try HubJSON.decode(TodayBlock.self, from: Data(json.utf8))
    }

    private func roundTrip(_ block: TodayBlock) throws -> TodayBlock {
        try HubJSON.decode(TodayBlock.self, from: HubJSON.encode(block))
    }

    private let base = #""reminders_later": [], "tasks": [], "meals": null, "last_workout": null"#

    private var schedule: String {
        #"{"slots": [{"weekday": 2, "time": "14:00"}, {"weekday": 9, "time": "14:00"}, {"weekday": 5, "time": "7:30"}, "x"], "tz": "Europe/Paris", "window": {"day": "2026-11-26", "weekday": 4, "time": "18:00", "from": "2026-11-26T15:00:00Z", "until": "2026-11-26T23:00:00Z"}}"#
    }

    @Test func anOlderServerSendsNoScheduleAndKeepsOfferingTheSession() throws {
        let block = try today("{\(base)}")
        #expect(!block.plansSessions)
        #expect(block.sessionGate == .always)
        #expect(try roundTrip(block).sessionGate == .always)
        let encoded = try #require(String(data: HubJSON.encode(block), encoding: .utf8))
        #expect(!encoded.contains("workout_schedule"))
    }

    @Test func aNullScheduleMeansNothingPlanned() throws {
        let block = try today(#"{\#(base), "workout_schedule": null}"#)
        #expect(block.plansSessions)
        #expect(block.workoutSchedule == nil)
        #expect(block.sessionGate == .scheduled(nil))
        let back = try roundTrip(block)
        #expect(back.plansSessions && back.workoutSchedule == nil)
    }

    @Test func aScheduleIsReadLeniently() throws {
        let block = try today(#"{\#(base), "workout_schedule": \#(schedule)}"#)
        let read = try #require(block.workoutSchedule)
        // A weekday out of range and an item that is no slot are left out; 7:30 is a time.
        #expect(read.slots == [
            WorkoutSlot(weekday: 2, time: LocalTime(hour: 14, minute: 0)),
            WorkoutSlot(weekday: 5, time: LocalTime(hour: 7, minute: 30)),
        ])
        #expect(read.tz == "Europe/Paris")
        #expect(read.window?.from == Instant.parse("2026-11-26T15:00:00Z"))
        #expect(try roundTrip(block) == block)
    }

    @Test func aScheduleOfAnUnexpectedShapeNeverFailsTheOverview() throws {
        let block = try today(#"{\#(base), "workout_schedule": {"slots": 3, "window": {"from": "soon"}}}"#)
        #expect(block.plansSessions)
        #expect(block.workoutSchedule?.slots == [])
        #expect(block.workoutSchedule?.window == nil)
        let odd = try today(#"{\#(base), "workout_schedule": "tuesday"}"#)
        #expect(odd.plansSessions && odd.workoutSchedule == nil)
    }

    @Test func theGateFollowsTheWindow() {
        let window = WorkoutWindow(from: now.addingTimeInterval(-600), until: now.addingTimeInterval(3600))
        #expect(SessionGate.always.allows(at: now))
        #expect(SessionGate.scheduled(window).allows(at: now))
        #expect(!SessionGate.scheduled(window).allows(at: now.addingTimeInterval(-601)))
        #expect(!SessionGate.scheduled(window).allows(at: now.addingTimeInterval(3600)))
        #expect(!SessionGate.scheduled(nil).allows(at: now))
    }

    @Test func theHeroOffersTheNextSessionOnlyWhenTheGateAllows() {
        let afternoon = LocalTime(hour: 16, minute: 0)
        let inside = WorkoutWindow(from: now.addingTimeInterval(-60), until: now.addingTimeInterval(60))
        let later = WorkoutWindow(from: now.addingTimeInterval(3600), until: now.addingTimeInterval(7200))
        func choose(_ gate: SessionGate) -> PersoHeroChoice? {
            PersoHeroChoice.choose(.init(localTime: afternoon, mealsLogged: [], nextSession: next, sessionGate: gate, now: now))
        }
        #expect(choose(.always) == .nextSession(next))
        #expect(choose(.scheduled(inside)) == .nextSession(next))
        #expect(choose(.scheduled(later)) == nil)
        #expect(choose(.scheduled(nil)) == nil)
        // A run to resume still leads, planned or not.
        let run = PersoHeroChoice.SavedRun(guideID: "g", session: 0, sessionName: "A", step: 2, steps: 9, updated: now)
        #expect(PersoHeroChoice.choose(.init(savedRun: run, localTime: afternoon, sessionGate: .scheduled(nil), now: now)) == .resumeRun(run))
    }

    @Test func weekdaysMapToTheCalendars() {
        for weekday in 1...7 {
            let slot = WorkoutSlot(weekday: weekday, time: LocalTime(hour: 9, minute: 0))
            #expect(WorkoutSlot.weekday(fromCalendar: slot.calendarWeekday) == weekday)
        }
        #expect(WorkoutSlot(weekday: 1, time: LocalTime(hour: 9, minute: 0)).calendarWeekday == 2)
        #expect(WorkoutSlot(weekday: 7, time: LocalTime(hour: 9, minute: 0)).calendarWeekday == 1)
    }

    @Test func theBodyIsTheSlotsAndTheZone() throws {
        let body = WorkoutScheduleIn(slots: [WorkoutSlot(weekday: 2, time: LocalTime(hour: 14, minute: 0))], tz: "Europe/Paris")
        let json = try #require(String(data: HubJSON.encode(body), encoding: .utf8))
        #expect(json == #"{"slots":[{"time":"14:00","weekday":2}],"tz":"Europe/Paris"}"#)
    }
}
