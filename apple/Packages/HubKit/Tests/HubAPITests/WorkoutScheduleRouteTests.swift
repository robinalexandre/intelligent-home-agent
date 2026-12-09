import Foundation
import HubCore
import HubFixtures
import Testing
@testable import HubAPI

@Suite("Planned sessions: the routes and the mock")
struct WorkoutScheduleRouteTests {
    @Test("The schedule is a GET, and a PUT of the slots in the phone's zone")
    func routes() throws {
        let read = Routes.Guides.schedule()
        #expect(read.method == .get)
        #expect(read.path == "/workouts/schedule")
        let write = Routes.Guides.setSchedule(
            WorkoutScheduleIn(slots: [WorkoutSlot(weekday: 2, time: LocalTime(hour: 14, minute: 0))], tz: "Europe/Paris"))
        #expect(write.method == .put)
        #expect(write.path == "/workouts/schedule")
        let body = try #require(write.body.flatMap { String(data: $0, encoding: .utf8) })
        #expect(body == #"{"slots":[{"time":"14:00","weekday":2}],"tz":"Europe/Paris"}"#)
    }

    @Test("The demo plans a session an hour from now: Aujourd'hui offers it")
    func demoPlansASession() async throws {
        let mock = fixedMock()
        let schedule = try await mock.send(Routes.Guides.schedule())
        #expect(schedule.slots.count == 1)
        let window = try #require(schedule.window)
        #expect(window.contains(Fixtures.now))
        let today = try await mock.send(Routes.overview(space: .perso)).today
        #expect(today.plansSessions && today.workoutSchedule == schedule)
        #expect(today.sessionGate.allows(at: Fixtures.now))
        let pro = try await mock.send(Routes.overview(space: .pro)).today
        #expect(pro.plansSessions && pro.workoutSchedule == nil)
    }

    @Test("A slot added is kept and sorted; an empty list plans nothing")
    func putReplacesTheSlots() async throws {
        let mock = fixedMock()
        let tuesday = WorkoutSlot(weekday: 2, time: LocalTime(hour: 14, minute: 0))
        let friday = WorkoutSlot(weekday: 5, time: LocalTime(hour: 7, minute: 30))
        let saved = try await mock.send(Routes.Guides.setSchedule(WorkoutScheduleIn(slots: [friday, tuesday, friday])))
        #expect(saved.slots == [tuesday, friday])
        #expect(try await mock.send(Routes.Guides.schedule()).slots == [tuesday, friday])
        let none = try await mock.send(Routes.Guides.setSchedule(WorkoutScheduleIn(slots: [])))
        #expect(none.slots.isEmpty && none.window == nil)
        #expect(try await mock.send(Routes.overview(space: .perso)).today.sessionGate == .scheduled(nil))
    }

    @Test("-HubMockWorkoutSchedule none starts with nothing planned")
    func launchArgument() async throws {
        guard case .mock(var options) = HubMode.resolve(arguments: ["-HubMock", "1", "-HubMockWorkoutSchedule", "none"]).mode
        else {
            Issue.record("expected mock mode")
            return
        }
        options.clock = .fixed(Fixtures.now)
        options.latency = .zero
        let schedule = try await MockHubClient(options: options).send(Routes.Guides.schedule())
        #expect(schedule.slots.isEmpty && schedule.window == nil)
        #expect(HubMode.resolve(arguments: ["-HubMock", "1", "-HubMockWorkoutSchedule", "later"]).warnings
            == ["-HubMockWorkoutSchedule later: expected soon or none"])
    }
}
