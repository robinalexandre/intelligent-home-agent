import Foundation

/// Where a step of a plan stands (docs/hub-api.md §33). A state the app does not know is a draft.
public enum ProjectStepState: String, LenientEnum, CaseIterable {
    case draft, validated, done

    public static let unknownValue = ProjectStepState.draft
}

/// One dated step of a plan. `on` is `YYYY-MM-DD` or `YYYY-MM-DD HH:MM`; `reminder` is the id of
/// the reminder written when the step was validated.
public struct ProjectStep: Codable, Hashable, Sendable, Identifiable {
    public var id: String
    public var title: String
    public var on: String
    public var details: String
    public var state: ProjectStepState
    public var reminder: String?
    /// What the user is shown of the step (title, day, details), sent back with the go.
    public var digest: String?

    public init(
        id: String, title: String, on: String, details: String = "", state: ProjectStepState = .draft, reminder: String? = nil,
        digest: String? = nil
    ) {
        self.digest = digest
        self.id = id
        self.title = title
        self.on = on
        self.details = details
        self.state = state
        self.reminder = reminder
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        title = (try? c.decodeIfPresent(String.self, forKey: .title)) ?? ""
        on = (try? c.decodeIfPresent(String.self, forKey: .on)) ?? ""
        details = (try? c.decodeIfPresent(String.self, forKey: .details)) ?? ""
        state = (try? c.decodeIfPresent(ProjectStepState.self, forKey: .state)) ?? .draft
        reminder = (try? c.decodeIfPresent(String.self, forKey: .reminder)) ?? nil
        digest = (try? c.decodeIfPresent(String.self, forKey: .digest)) ?? nil
    }

    enum CodingKeys: String, CodingKey { case id, title, on, details, state, reminder, digest }

    /// The day of the step, `YYYY-MM-DD`.
    public var day: String { String(on.prefix(10)) }

    /// The hour of the step (`HH:MM`), when it has one.
    public var time: String? { on.count > 10 ? String(on.suffix(5)) : nil }
}

/// How far along a plan is.
public struct PlanProgress: Codable, Hashable, Sendable {
    public var steps: Int
    public var drafts: Int
    public var validated: Int
    public var done: Int
    public var next: String?

    public init(steps: Int = 0, drafts: Int = 0, validated: Int = 0, done: Int = 0, next: String? = nil) {
        self.steps = steps
        self.drafts = drafts
        self.validated = validated
        self.done = done
        self.next = next
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        steps = (try? c.decodeIfPresent(Int.self, forKey: .steps)) ?? 0
        drafts = (try? c.decodeIfPresent(Int.self, forKey: .drafts)) ?? 0
        validated = (try? c.decodeIfPresent(Int.self, forKey: .validated)) ?? 0
        done = (try? c.decodeIfPresent(Int.self, forKey: .done)) ?? 0
        next = (try? c.decodeIfPresent(String.self, forKey: .next)) ?? nil
    }

    enum CodingKeys: String, CodingKey { case steps, drafts, validated, done, next }
}

/// A project of kind `plan`: dated steps the assistant drafts, the user validates, and each
/// validated step is a reminder. A `space` of `nil` shows in both spaces.
public struct ProjectPlan: Codable, Hashable, Sendable, Identifiable {
    public var id: String
    public var title: String
    public var notes: String
    public var space: Space?
    public var steps: [ProjectStep]
    public var progress: PlanProgress
    /// What the user is shown of the plan itself (title, notes, space), sent back with the go.
    public var digest: String?

    public init(
        id: String, title: String, notes: String = "", space: Space? = nil, steps: [ProjectStep] = [],
        progress: PlanProgress? = nil, digest: String? = nil
    ) {
        self.digest = digest
        self.id = id
        self.title = title
        self.notes = notes
        self.space = space
        self.steps = steps
        self.progress = progress ?? ProjectPlan.progress(of: steps)
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        title = (try? c.decodeIfPresent(String.self, forKey: .title)) ?? ""
        notes = (try? c.decodeIfPresent(String.self, forKey: .notes)) ?? ""
        space = (try? c.decodeIfPresent(Space.self, forKey: .space)) ?? nil
        let items = (try? c.decodeIfPresent([LenientStep].self, forKey: .steps)) ?? []
        steps = items.compactMap(\.value)
        progress = (try? c.decodeIfPresent(PlanProgress.self, forKey: .progress)) ?? ProjectPlan.progress(of: steps)
        digest = (try? c.decodeIfPresent(String.self, forKey: .digest)) ?? nil
    }

    enum CodingKeys: String, CodingKey { case id, title, notes, space, steps, progress, digest }

    /// What the plan's steps say, for a plan built here (the hub counts its own).
    public static func progress(of steps: [ProjectStep]) -> PlanProgress {
        PlanProgress(
            steps: steps.count, drafts: steps.filter { $0.state == .draft }.count,
            validated: steps.filter { $0.state == .validated }.count, done: steps.filter { $0.state == .done }.count,
            next: steps.first { $0.state != .done }?.on)
    }

    /// The steps still to validate.
    public var drafts: [ProjectStep] { steps.filter { $0.state == .draft } }

    /// Whether a project of this space shows in it: a plan for neither space shows in both.
    public func shows(in space: Space) -> Bool { self.space == nil || self.space == space }
}

private struct LenientStep: Decodable {
    let value: ProjectStep?

    init(from decoder: any Decoder) throws {
        value = try? ProjectStep(from: decoder)
    }
}

/// `GET /projects`: the plans, and the goals as measured projects. A kind this app does not know
/// is left out, never an error.
public struct ProjectsPage: Codable, Hashable, Sendable {
    public var plans: [ProjectPlan]
    public var goals: [Goal]
    /// Whether a validated step can become a reminder on this hub (it has a notes repository).
    public var remindersAvailable: Bool

    public init(plans: [ProjectPlan] = [], goals: [Goal] = [], remindersAvailable: Bool = true) {
        self.plans = plans
        self.goals = goals
        self.remindersAvailable = remindersAvailable
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        let items = (try? c.decodeIfPresent([ProjectItem].self, forKey: .projects)) ?? []
        plans = items.compactMap(\.plan)
        goals = items.compactMap(\.goal)
        remindersAvailable = (try? c.decodeIfPresent(Bool.self, forKey: .reminders)) ?? true
    }

    public func encode(to encoder: any Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encode(goals.map { ProjectOut(kind: "measured", value: $0) } + plans.map { ProjectOut(kind: "plan", value: $0) }, forKey: .projects)
        try c.encode(remindersAvailable, forKey: .reminders)
    }

    enum CodingKeys: String, CodingKey { case projects, reminders }

    /// What the list of a space shows: its plans, and in Perso the goals.
    public func plans(in space: Space) -> [ProjectPlan] { plans.filter { $0.shows(in: space) } }
}

/// A project as the hub writes it: its own fields and its `kind`.
private struct ProjectOut: Encodable {
    let kind: String
    let value: any Encodable

    func encode(to encoder: any Encoder) throws {
        try value.encode(to: encoder)
        var c = encoder.container(keyedBy: ProjectItem.Keys.self)
        try c.encode(kind, forKey: .kind)
    }
}

private struct ProjectItem: Decodable {
    var plan: ProjectPlan?
    var goal: Goal?

    init(from decoder: any Decoder) throws {
        let kind = try? decoder.container(keyedBy: Keys.self).decodeIfPresent(String.self, forKey: .kind)
        switch kind {
        case "plan": plan = try? ProjectPlan(from: decoder)
        case "measured": goal = try? Goal(from: decoder)
        default: break
        }
    }

    enum Keys: String, CodingKey { case kind }
}

/// What `POST /projects` sends for a plan, and `PUT /projects/{id}` for a change: only the
/// fields set are sent. `steps`, when sent, is the list of drafts wanted.
public struct PlanInput: Codable, Hashable, Sendable {
    public var kind: String?
    public var title: String?
    public var notes: String?
    public var space: Space?
    public var steps: [StepInput]?

    public init(
        kind: String? = nil, title: String? = nil, notes: String? = nil, space: Space? = nil, steps: [StepInput]? = nil
    ) {
        self.kind = kind
        self.title = title
        self.notes = notes
        self.space = space
        self.steps = steps
    }

    /// A new plan.
    public static func new(title: String, notes: String, space: Space?, steps: [StepInput]) -> PlanInput {
        PlanInput(kind: "plan", title: title, notes: notes, space: space, steps: steps)
    }
}

public struct StepInput: Codable, Hashable, Sendable {
    public var id: String?
    public var title: String
    public var on: String
    public var details: String?

    public init(id: String? = nil, title: String, on: String, details: String? = nil) {
        self.id = id
        self.title = title
        self.on = on
        self.details = details
    }

    public init(_ step: ProjectStep) {
        self.init(id: step.id, title: step.title, on: step.on, details: step.details)
    }
}

/// What the writes on a plan answer.
public struct PlanResponse: Codable, Hashable, Sendable {
    public var project: ProjectPlan

    public init(project: ProjectPlan) {
        self.project = project
    }
}

/// What `POST /projects/{id}/validate` sends: the drafts to make reminders of, all when `nil`.
public struct ValidateInput: Codable, Hashable, Sendable {
    public var stepIds: [String]
    /// Each step's digest as the screen displayed it: a step changed since is refused (`409`).
    public var digests: [String: String]?
    public var planDigest: String?

    public init(stepIds: [String], digests: [String: String]? = nil, planDigest: String? = nil) {
        self.stepIds = stepIds
        self.digests = digests
        self.planDigest = planDigest
    }

    /// The go on exactly these steps of this plan, as displayed.
    public init(validating steps: [ProjectStep], of plan: ProjectPlan) {
        self.init(
            stepIds: steps.map(\.id),
            digests: Dictionary(uniqueKeysWithValues: steps.compactMap { step in step.digest.map { (step.id, $0) } }),
            planDigest: plan.digest)
    }

    enum CodingKeys: String, CodingKey {
        case stepIds = "step_ids"
        case digests
        case planDigest = "plan_digest"
    }
}

public struct StepDoneInput: Codable, Hashable, Sendable {
    public var done: Bool

    public init(done: Bool = true) {
        self.done = done
    }
}
