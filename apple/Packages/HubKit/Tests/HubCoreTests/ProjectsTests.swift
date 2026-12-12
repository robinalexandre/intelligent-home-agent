import Foundation
import HubFixtures
import Testing

@testable import HubCore

@Suite("Projects")
struct ProjectsTests {
    @Test("A page splits into plans and measured goals, and leaves a kind it does not know out")
    func kinds() throws {
        let page = try Fixtures.decode(ProjectsPage.self, from: "projects")
        #expect(page.plans.map(\.id) == ["p0123456789ab", "p0123456789ac", "p0123456789ad"])
        #expect(page.goals.map(\.id) == ["g0123456789ab"])
        #expect(page.remindersAvailable)
    }

    @Test("A plan shows in its own space, and a plan for neither in both")
    func spaces() throws {
        let page = try Fixtures.decode(ProjectsPage.self, from: "projects")
        #expect(page.plans(in: .perso).map(\.title) == ["Week in Lisbon", "Winter clear-out"])
        #expect(page.plans(in: .pro).map(\.title) == ["Office move", "Winter clear-out"])
    }

    @Test("A step reads its day and its hour, and a state it does not know is a draft")
    func steps() throws {
        let page = try Fixtures.decode(ProjectsPage.self, from: "projects")
        let steps = try #require(page.plans.first).steps
        #expect(steps.map(\.state) == [.validated, .draft])
        #expect(steps[1].day == "2026-12-20" && steps[1].time == "18:00" && steps[0].time == nil)
        let odd = try HubJSON.decode(ProjectStep.self, from: Data(#"{"id": "s1", "title": "x", "on": "2026-12-01", "state": "paused"}"#.utf8))
        #expect(odd.state == .draft)
        #expect(page.plans[0].progress == PlanProgress(steps: 2, drafts: 1, validated: 1, done: 0, next: "2026-12-18"))
    }

    @Test("A plan with no figures of its own counts its steps")
    func counted() throws {
        let plan = try HubJSON.decode(
            ProjectPlan.self,
            from: Data(#"{"id": "p1", "title": "T", "steps": [{"id": "s1", "title": "a", "on": "2026-12-01", "state": "done"}, {"id": "s2", "title": "b", "on": "2026-12-02"}]}"#.utf8))
        #expect(plan.progress.steps == 2 && plan.progress.done == 1 && plan.progress.drafts == 1 && plan.progress.next == "2026-12-02")
        #expect(plan.drafts.map(\.id) == ["s2"])
    }

    @Test("A page written by the mock reads back the same")
    func roundTrip() throws {
        let page = try Fixtures.decode(ProjectsPage.self, from: "projects")
        let data = try HubJSON.encoder().encode(page)
        let again = try HubJSON.decode(ProjectsPage.self, from: data)
        #expect(again == page)
    }

    @Test("The go carries the ids, the digest of each step shown and the plan's own")
    func validating() throws {
        var plan = try #require(try Fixtures.decode(ProjectsPage.self, from: "projects").plans.first)
        plan.digest = "plan-digest"
        plan.steps[1].digest = "step-digest"
        let input = ValidateInput(validating: plan.drafts, of: plan)
        let json = try #require(String(data: HubJSON.encoder().encode(input), encoding: .utf8))
        #expect(input.stepIds == ["s0000002"] && input.digests == ["s0000002": "step-digest"])
        #expect(json.contains("\"plan_digest\":\"plan-digest\"") && json.contains("\"step_ids\""))
    }

    @Test("The route and the feature a hub lists")
    func feature() {
        #expect(HubFeature(rootPath: "/projects") == .projects && HubFeature(rawValue: "projects") == .projects)
    }
}
