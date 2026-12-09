import Foundation
import HubFixtures
import Testing

@testable import HubCore

@Suite("Goals and activity")
struct GoalsTests {
    @Test("A metric, status or period the app does not know decodes as unknown")
    func unknownValues() throws {
        let json = """
            {"goals": [{"id": "g1", "metric": "swim_km", "period": "decade", "target": 4,
                        "progress": {"value": 1, "target": 4, "unit": "km", "fraction": 0.25, "status": "thriving"}}],
             "metrics": {"swim_km": {"unit": "km", "body": false, "available": true}, "steps": "odd"},
             "periods": ["week", "fortnight"]}
            """
        let page = try HubJSON.decode(GoalsPage.self, from: Data(json.utf8))
        let goal = try #require(page.goals.first)
        #expect(goal.metric == .unknown && goal.period == .unknown && goal.status == .unknown)
        #expect(goal.progress?.ringFraction == nil)
        #expect(page.catalog.periods == [.week] && page.catalog.offered.isEmpty)
        #expect(page.catalog.info(.steps) == nil)
    }

    @Test("A figure no source gives stays nil, never zero")
    func nilFigures() throws {
        let activity = try Fixtures.decode(ActivityPage.self, from: "activity")
        let today = try #require(activity.week.days.first { $0.date == activity.week.today })
        #expect(today.activeMinutes == nil && today.steps == 3800)
        let future = try #require(activity.week.days.last)
        #expect(future.future && future.steps == nil && future.sessions == nil && future.minutes == nil)

        let goals = try Fixtures.decode(GoalsPage.self, from: "goals")
        let unknown = try #require(goals.goals.last)
        #expect(unknown.progress?.value == nil && unknown.progress?.fraction == nil && unknown.status == .unknown)
        #expect(unknown.progress?.ringFraction == nil)
    }

    @Test("The ring follows the fraction, held between 0 and 1")
    func ring() {
        #expect(GoalProgress(value: 4, target: 3, fraction: 1.3, status: .done).ringFraction == 1)
        #expect(GoalProgress(value: 1, target: 3, fraction: 0.333, status: .behind).ringFraction == 0.333)
        #expect(GoalProgress(value: nil, target: 3, status: .onTrack).ringFraction == nil)
    }

    @Test("A body goal has no period and the catalog offers only what a source can measure")
    func catalog() throws {
        let page = try Fixtures.decode(GoalsPage.self, from: "goals")
        let weight = try #require(page.goals.first { $0.metric == .weightKg })
        #expect(weight.period == nil && weight.metric.isBody && page.catalog.info(.weightKg)?.body == true)
        #expect(!page.catalog.offered.contains(.fatPercent) && page.catalog.offered.contains(.sessions))
    }

    @Test("A goal is sent with only the fields set")
    func input() throws {
        let data = try HubJSON.encode(GoalInput(metric: .activeMinutes, period: .week, target: 150))
        let sent = try HubJSON.decode(JSONValue.self, from: data)
        #expect(sent == .object(["metric": .string("active_minutes"), "period": .string("week"), "target": .number(150)]))
    }

    @Test("The goals feature is read from the root paths and the feature list")
    func feature() throws {
        #expect(HubFeature(rootPath: "/goals") == .goals && HubFeature(rootPath: "/activity") == .goals)
        let list = try Fixtures.decode(FeatureList.self, from: "features")
        #expect(list.features.first { $0.name == "goals" }?.feature == .goals)
    }
}
