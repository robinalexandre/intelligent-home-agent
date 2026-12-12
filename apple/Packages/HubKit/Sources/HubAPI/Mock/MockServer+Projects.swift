import Foundation
import HubCore

// Projects (§33): the plans of dated steps the user makes here, and the goals as measured
// projects. Validating a step gives it a reminder id; the mock does not write the reminder.
extension MockServer {
    static let planLimit = 20
    static let stepLimit = 40

    func projectsRoute(_ request: MockRequest, parts: [String]) throws(APIError) -> MockResponse {
        switch (request.method, Self.shape(parts, words: ["projects", "validate", "steps", "done"])) {
        case ("GET", "projects"):
            return .json(ProjectsPage(plans: db.plans.map(Self.shown), goals: db.goals))

        case ("POST", "projects"):
            let input = try request.decode(PlanInput.self)
            guard input.kind == nil || input.kind == "plan" else {
                throw .invalid(field: "kind", detail: "kind must be plan here.")
            }
            guard db.plans.count < Self.planLimit else {
                throw .invalid(field: "body", detail: "At most \(Self.planLimit) plans.")
            }
            let plan = ProjectPlan(
                id: "p\(db.nextHex(12))", title: try Self.title(input.title), notes: Self.notes(input.notes),
                space: input.space, steps: try drafts(input.steps ?? [], keeping: []))
            db.plans.append(plan)
            return .json(PlanResponse(project: Self.shown(plan)), status: 201)

        case ("PUT", "projects/*"):
            guard let index = db.plans.firstIndex(where: { $0.id == parts[1] }) else { throw .notFound }
            let input = try request.decode(PlanInput.self)
            var plan = db.plans[index]
            if input.title != nil { plan.title = try Self.title(input.title) }
            if let notes = input.notes { plan.notes = Self.notes(notes) }
            if let space = input.space { plan.space = space }
            if let steps = input.steps {
                let kept = plan.steps.filter { $0.state != .draft }
                plan.steps = try drafts(steps, keeping: kept)
            }
            plan.progress = ProjectPlan.progress(of: plan.steps)
            db.plans[index] = plan
            return .json(PlanResponse(project: Self.shown(plan)))

        case ("DELETE", "projects/*"):
            guard db.plans.contains(where: { $0.id == parts[1] }) else { throw .notFound }
            db.plans.removeAll { $0.id == parts[1] }
            return .noContent

        case ("POST", "projects/*/validate"):
            guard let index = db.plans.firstIndex(where: { $0.id == parts[1] }) else { throw .notFound }
            let input = try request.decode(ValidateInput.self)
            var plan = db.plans[index]
            guard !input.stepIds.isEmpty else {
                throw .invalid(field: "step_ids", detail: "step_ids is a list of the step ids to validate.")
            }
            if !Set(input.stepIds).isSubset(of: Set(plan.steps.map(\.id))) {
                throw .invalid(field: "step_ids", detail: "One of the steps is not in this project.")
            }
            let todo = plan.steps.indices.filter { i in
                plan.steps[i].state == .draft && input.stepIds.contains(plan.steps[i].id)
            }
            guard !todo.isEmpty else { throw .invalid(field: "step_ids", detail: "No draft step to validate.") }
            let changed =
                (input.digests.map { digests in todo.contains { digests[plan.steps[$0].id] != Self.digest(plan.steps[$0]) } } ?? false)
                || (input.planDigest.map { $0 != Self.digest(plan) } ?? false)
            if changed {
                throw .server(
                    status: 409, code: "steps_changed",
                    detail: "The steps changed since they were shown: nothing was made.")
            }
            for i in todo {
                plan.steps[i].state = .validated
                plan.steps[i].reminder = "\(db.clock.today)-\(db.nextHex(6))"
            }
            plan.progress = ProjectPlan.progress(of: plan.steps)
            db.plans[index] = plan
            return .json(PlanResponse(project: Self.shown(plan)))

        case ("POST", "projects/*/steps/*/done"):
            guard let index = db.plans.firstIndex(where: { $0.id == parts[1] }) else { throw .notFound }
            let done = (try? request.decode(StepDoneInput.self))?.done ?? true
            var plan = db.plans[index]
            guard let step = plan.steps.firstIndex(where: { $0.id == parts[3] }), plan.steps[step].state != .draft else {
                throw .invalid(field: "step", detail: "Only a validated step can be marked done.")
            }
            plan.steps[step].state = done ? .done : .validated
            plan.progress = ProjectPlan.progress(of: plan.steps)
            db.plans[index] = plan
            return .json(PlanResponse(project: Self.shown(plan)))

        default:
            throw .notFound
        }
    }

    /// What the hub's digests stand for, in the clear: what the user is shown of a step.
    static func digest(_ step: ProjectStep) -> String { "\(step.title)|\(step.on)|\(step.details)" }

    static func digest(_ plan: ProjectPlan) -> String { "\(plan.title)|\(plan.notes)|\(plan.space?.rawValue ?? "")" }

    /// A plan as the hub answers it: each step and the plan carry the digest of what is shown.
    static func shown(_ plan: ProjectPlan) -> ProjectPlan {
        var plan = plan
        plan.digest = digest(plan)
        for i in plan.steps.indices { plan.steps[i].digest = digest(plan.steps[i]) }
        return plan
    }

    private static func title(_ text: String?) throws(APIError) -> String {
        let clean = (text ?? "").split(whereSeparator: \.isWhitespace).joined(separator: " ")
        guard !clean.isEmpty else { throw .invalid(field: "title", detail: "title is required.") }
        guard clean.count <= 80 else { throw .invalid(field: "title", detail: "title is too long (at most 80 characters).") }
        return clean
    }

    private static func notes(_ text: String?) -> String { String((text ?? "").trimmingCharacters(in: .whitespacesAndNewlines).prefix(2000)) }

    /// The drafts wanted, after the steps already validated or done, sorted by day.
    private func drafts(_ inputs: [StepInput], keeping kept: [ProjectStep]) throws(APIError) -> [ProjectStep] {
        var steps = kept
        for input in inputs {
            if let id = input.id, kept.contains(where: { $0.id == id }) { continue }
            let title = input.title.split(whereSeparator: \.isWhitespace).joined(separator: " ")
            guard !title.isEmpty else { throw .invalid(field: "title", detail: "title is required.") }
            guard input.on.wholeMatch(of: /\d{4}-\d{2}-\d{2}( \d{2}:\d{2})?/) != nil else {
                throw .invalid(field: "on", detail: "on must be \"YYYY-MM-DD\" or \"YYYY-MM-DD HH:MM\".")
            }
            steps.append(
                ProjectStep(
                    id: input.id ?? "s\(db.nextHex(8))", title: title, on: input.on,
                    details: (input.details ?? "").trimmingCharacters(in: .whitespacesAndNewlines)))
        }
        guard steps.count <= Self.stepLimit else { throw .invalid(field: "steps", detail: "At most \(Self.stepLimit) steps.") }
        return steps.sorted { ($0.on, $0.id) < ($1.on, $1.id) }
    }
}
