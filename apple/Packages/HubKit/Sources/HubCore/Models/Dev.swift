import Foundation

// Dev activity: pull requests, review requests, pipeline runs, issues (docs/hub-api.md §7).

/// GitHub, Azure DevOps (`ado`, read by the computers that reach it or with a token the hub
/// keeps), or GitLab (from API level 4, read by the hub).
public enum DevHost: String, LenientEnum, CaseIterable {
    case github
    case ado
    case gitlab
    case unknown

    public static let unknownValue = DevHost.unknown

    public var isWork: Bool { self == .ado }
}

public enum PRStatus: String, LenientEnum, CaseIterable {
    case open
    /// Azure DevOps' open.
    case active
    case merged
    /// Azure DevOps' merged.
    case completed
    case closed
    case abandoned
    case unknown

    public static let unknownValue = PRStatus.unknown

    public var isOpen: Bool { self == .open || self == .active }
    public var isMerged: Bool { self == .merged || self == .completed }
    public var isFinal: Bool { [.merged, .completed, .closed, .abandoned].contains(self) }
}

public enum CIState: String, LenientEnum, CaseIterable {
    case none
    case green
    case running
    case failed
    case unknown

    public static let unknownValue = CIState.unknown
}

public enum CheckState: String, LenientEnum, CaseIterable {
    case passed
    case failed
    case broken
    case expired
    case skipped
    case queued
    case running
    case unknown

    public static let unknownValue = CheckState.unknown
}

public struct Check: Codable, Hashable, Sendable, Identifiable {
    public var name: String
    public var state: CheckState
    public var required: Bool
    public var link: String?
    public var canRerun: Bool

    public init(name: String, state: CheckState, required: Bool = true, link: String? = nil, canRerun: Bool = false) {
        self.name = name
        self.state = state
        self.required = required
        self.link = link
        self.canRerun = canRerun
    }

    enum CodingKeys: String, CodingKey {
        case name, state, required, link
        case canRerun = "can_rerun"
    }

    /// A PR's checks have distinct names.
    public var id: String { name }
}

public enum VoteValue: String, LenientEnum, CaseIterable {
    case approved
    case approvedWithSuggestions = "approved with suggestions"
    case waitingForAuthor = "waiting for author"
    case rejected
    case changesRequested = "changes requested"
    case unknown

    public static let unknownValue = VoteValue.unknown
}

public struct Vote: Codable, Hashable, Sendable, Identifiable {
    public var reviewer: String
    public var vote: VoteValue

    public init(reviewer: String, vote: VoteValue) {
        self.reviewer = reviewer
        self.vote = vote
    }

    /// One vote per reviewer.
    public var id: String { reviewer }
}

public enum ChangeKind: String, LenientEnum, CaseIterable {
    case comment
    case vote
    case status
    case conflict
    case check
    case ciGreen = "ci_green"
    case unknown

    public static let unknownValue = ChangeKind.unknown
}

/// One line of what changed on a PR or an issue since it was last read. `excerpt` is text
/// written by someone else: shown as plain quoted text, never as markdown or live links.
public struct Change: Codable, Hashable, Sendable, Identifiable {
    public var kind: ChangeKind
    public var text: String
    public var author: String?
    public var bot: Bool
    public var file: String?
    public var excerpt: String?

    public init(
        kind: ChangeKind, text: String, author: String? = nil, bot: Bool = false, file: String? = nil,
        excerpt: String? = nil
    ) {
        self.kind = kind
        self.text = text
        self.author = author
        self.bot = bot
        self.file = file
        self.excerpt = excerpt
    }

    enum CodingKeys: String, CodingKey {
        case kind, text, author, bot, file, excerpt
    }

    /// pr-watch writes one line per change, so the line itself tells two changes apart.
    public var id: String { "\(kind.rawValue)|\(text)" }

    /// A comment by a person, which makes a PR need attention.
    public var isHumanComment: Bool { kind == .comment && !bot }
}

extension Change {
    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        kind = try c.decode(ChangeKind.self, forKey: .kind)
        text = try c.text(.text)
        author = try c.decodeIfPresent(String.self, forKey: .author)
        bot = try c.decodeIfPresent(Bool.self, forKey: .bot) ?? false
        file = try c.decodeIfPresent(String.self, forKey: .file)
        excerpt = try c.decodeIfPresent(String.self, forKey: .excerpt)
    }
}

/// A PR set aside. The server sends `nil` for an unreadable stamp and for a park without a
/// reason, the usual case.
public struct Parked: Codable, Hashable, Sendable {
    public var at: Date?
    public var why: String?

    public init(at: Date? = nil, why: String? = nil) {
        self.at = at
        self.why = why
    }
}

/// An acknowledgement: valid while the alert it silenced is unchanged and `until` has not
/// passed (the server sends `nil` once it lapses).
public struct Ack: Codable, Hashable, Sendable {
    /// `YYYY-MM-DD`, or `nil` for "until it changes".
    public var until: String?
    public var note: String
    /// `nil` when the record's stamp is missing or unreadable.
    public var at: Date?

    public init(until: String? = nil, note: String = "", at: Date? = nil) {
        self.until = until
        self.note = note
        self.at = at
    }

    public var untilDay: LocalDay? { until.flatMap { LocalDay($0) } }
}

public enum AutoTrack: String, LenientEnum, CaseIterable {
    case opened
    case assigned
    case approved
    case unknown

    public static let unknownValue = AutoTrack.unknown
}

public struct PullRequest: Codable, Hashable, Sendable, Identifiable, SpaceScoped {
    public var id: String
    public var space: Space
    public var host: DevHost
    public var url: String
    /// The repository's short name (`widgets`).
    public var repo: String
    public var number: Int
    public var title: String
    /// At most 1,500 characters, written by someone else.
    public var description: String
    public var status: PRStatus
    public var source: String
    public var target: String
    /// The PR this one is stacked on, merged first.
    public var after: Int?
    public var conflicts: Bool
    /// pr-watch's English words, the fallback when `waitingCode` is unknown.
    public var waiting: String
    public var waitingCode: WaitingCode
    public var waitingFor: Int?
    public var ci: String
    public var ciState: CIState
    public var checks: [Check]
    public var votes: [Vote]
    public var changes: [Change]
    public var unread: Int
    public var note: String?
    public var auto: AutoTrack?
    public var reviewed: Bool
    /// The user's review is requested on it too (`nil` from a hub that does not say).
    public var reviewRequested: Bool?
    public var parked: Parked?
    public var ack: Ack?
    public var attention: Bool
    public var tone: Tone
    public var canMerge: Bool
    /// Approve, merge and rerun are possible from the server (GitHub with a token only).
    public var hostActions: Bool
    public var updated: Date?
    public var checked: Date?

    public init(
        id: String, space: Space = .pro, host: DevHost = .github, url: String = "", repo: String, number: Int,
        title: String, description: String = "", status: PRStatus = .open, source: String = "",
        target: String = "main", after: Int? = nil, conflicts: Bool = false, waiting: String = "",
        waitingCode: WaitingCode = .unknown, waitingFor: Int? = nil, ci: String = "", ciState: CIState = .none,
        checks: [Check] = [], votes: [Vote] = [], changes: [Change] = [], unread: Int? = nil, note: String? = nil,
        auto: AutoTrack? = nil, reviewed: Bool = false, reviewRequested: Bool? = nil, parked: Parked? = nil, ack: Ack? = nil,
        attention: Bool = false, tone: Tone? = nil, canMerge: Bool = false, hostActions: Bool = false,
        updated: Date? = nil, checked: Date? = nil
    ) {
        self.id = id
        self.space = space
        self.host = host
        self.url = url
        self.repo = repo
        self.number = number
        self.title = title
        self.description = description
        self.status = status
        self.source = source
        self.target = target
        self.after = after
        self.conflicts = conflicts
        self.waiting = waiting
        self.waitingCode = waitingCode
        self.waitingFor = waitingFor
        self.ci = ci
        self.ciState = ciState
        self.checks = checks
        self.votes = votes
        self.changes = changes
        self.unread = unread ?? changes.count
        self.note = note
        self.auto = auto
        self.reviewed = reviewed
        self.reviewRequested = reviewRequested
        self.parked = parked
        self.ack = ack
        self.attention = attention
        self.tone = tone ?? (attention ? .attention : waitingCode.tone)
        self.canMerge = canMerge
        self.hostActions = hostActions
        self.updated = updated
        self.checked = checked
    }

    enum CodingKeys: String, CodingKey {
        case id, space, host, url, repo, number, title, description, status, source, target, after
        case conflicts, waiting, ci, checks, votes, changes, unread, note, auto, reviewed, parked, ack
        case attention, tone, updated, checked
        case waitingCode = "waiting_code"
        case waitingFor = "waiting_for"
        case ciState = "ci_state"
        case canMerge = "can_merge"
        case hostActions = "host_actions"
        case reviewRequested = "review_requested"
    }

    /// `widgets #412`, the monospaced ref of rows and titles.
    public var ref: String { "\(repo) #\(number)" }
    public var isUnread: Bool { unread > 0 }
    public var isWork: Bool { host.isWork }
    public var isStacked: Bool { after != nil }
    /// Its review is asked of the user, as a review request or as the reason it is followed.
    public var isReviewAsked: Bool { reviewRequested == true }
    public var failedChecks: [Check] { checks.filter { $0.state == .failed || $0.state == .broken } }
    public var approvals: Int {
        votes.filter { $0.vote == .approved || $0.vote == .approvedWithSuggestions }.count
    }
}

/// A review requested from the user.
public struct ReviewRequest: Codable, Hashable, Sendable, Identifiable, SpaceScoped {
    public var id: String
    public var space: Space
    public var host: DevHost
    public var url: String
    public var repo: String
    public var number: Int
    public var title: String
    public var author: String
    public var updated: Date?
    public var hostActions: Bool

    public init(
        id: String, space: Space = .pro, host: DevHost = .github, url: String = "", repo: String, number: Int,
        title: String, author: String = "", updated: Date? = nil, hostActions: Bool = false
    ) {
        self.id = id
        self.space = space
        self.host = host
        self.url = url
        self.repo = repo
        self.number = number
        self.title = title
        self.author = author
        self.updated = updated
        self.hostActions = hostActions
    }

    enum CodingKeys: String, CodingKey {
        case id, space, host, url, repo, number, title, author, updated
        case hostActions = "host_actions"
    }

    public var ref: String { "\(repo) #\(number)" }
}

public enum BuildStatus: String, LenientEnum, CaseIterable {
    case queued
    case running
    case succeeded
    case partiallySucceeded = "partially succeeded"
    case failed
    case canceled
    case unknown

    public static let unknownValue = BuildStatus.unknown

    public var isRunning: Bool { self == .queued || self == .running }
}

public enum BuildTrigger: String, LenientEnum, CaseIterable {
    case manual
    case push
    case unknown

    public static let unknownValue = BuildTrigger.unknown
}

/// A pipeline run.
public struct Build: Codable, Hashable, Sendable, Identifiable, SpaceScoped {
    public var id: String
    public var space: Space
    public var host: DevHost
    public var url: String
    public var repo: String
    public var pipeline: String
    public var number: String
    public var branch: String
    public var status: BuildStatus
    public var requestedBy: String
    public var trigger: BuildTrigger
    /// The commit's title.
    public var commit: String
    public var queued: Date?
    public var started: Date?
    public var ended: Date?
    /// Seen too long ago to be trusted: drawn "as last seen".
    public var stale: Bool
    public var ack: Ack?
    public var attention: Bool
    public var tone: Tone
    public var hasSteps: Bool

    public init(
        id: String, space: Space = .pro, host: DevHost = .github, url: String = "", repo: String,
        pipeline: String, number: String, branch: String = "main", status: BuildStatus,
        requestedBy: String = "", trigger: BuildTrigger = .push, commit: String = "", queued: Date? = nil,
        started: Date? = nil, ended: Date? = nil, stale: Bool = false, ack: Ack? = nil, attention: Bool = false,
        tone: Tone = .quiet, hasSteps: Bool = false
    ) {
        self.id = id
        self.space = space
        self.host = host
        self.url = url
        self.repo = repo
        self.pipeline = pipeline
        self.number = number
        self.branch = branch
        self.status = status
        self.requestedBy = requestedBy
        self.trigger = trigger
        self.commit = commit
        self.queued = queued
        self.started = started
        self.ended = ended
        self.stale = stale
        self.ack = ack
        self.attention = attention
        self.tone = tone
        self.hasSteps = hasSteps
    }

    enum CodingKeys: String, CodingKey {
        case id, space, host, url, repo, pipeline, number, branch, status, trigger, commit
        case queued, started, ended, stale, ack, attention, tone
        case requestedBy = "requested_by"
        case hasSteps = "has_steps"
    }

    /// From start to end, or to `now` while it runs.
    public func duration(now: Date = HubClock.now) -> TimeInterval? {
        guard let started else { return nil }
        return (ended ?? now).timeIntervalSince(started)
    }
}

public enum StepState: String, LenientEnum, CaseIterable {
    case succeeded
    /// Succeeded with warnings.
    case issues
    case failed
    case canceled
    case skipped
    case running
    /// Not started yet (a GitHub run read live).
    case queued
    case unknown

    public static let unknownValue = StepState.unknown
}

public struct BuildStep: Codable, Hashable, Sendable, Identifiable {
    public var name: String
    public var job: String
    public var state: StepState
    public var errors: [String]

    public init(name: String, job: String, state: StepState, errors: [String] = []) {
        self.name = name
        self.job = job
        self.state = state
        self.errors = errors
    }

    public var id: String { "\(job)/\(name)" }
}

/// `GET /dev/builds/{id}`: the steps a computer kept for an ended run, or those the hub
/// reads on GitHub (`live`) for a GitHub run, still going (`ended` false) or not kept yet.
public struct BuildDetail: Codable, Hashable, Sendable {
    public var build: Build
    public var steps: [BuildStep]
    public var stepsAvailable: Bool
    public var live: Bool?
    public var ended: Bool?
    /// When the hub read the steps on GitHub (`live` only).
    public var fetched: Date?
    /// Why the hub could not read them on GitHub.
    public var stepsError: String?

    public init(
        build: Build, steps: [BuildStep] = [], stepsAvailable: Bool? = nil, live: Bool? = nil,
        ended: Bool? = nil, fetched: Date? = nil, stepsError: String? = nil
    ) {
        self.build = build
        self.steps = steps
        self.stepsAvailable = stepsAvailable ?? !steps.isEmpty
        self.live = live
        self.ended = ended
        self.fetched = fetched
        self.stepsError = stepsError
    }

    enum CodingKeys: String, CodingKey {
        case build, steps, live, ended, fetched
        case stepsAvailable = "steps_available"
        case stepsError = "steps_error"
    }

    /// The steps by job, in the order the jobs first appear.
    public var jobs: [(job: String, steps: [BuildStep])] {
        var order: [String] = []
        var byJob: [String: [BuildStep]] = [:]
        for step in steps {
            if byJob[step.job] == nil { order.append(step.job) }
            byJob[step.job, default: []].append(step)
        }
        return order.map { ($0, byJob[$0] ?? []) }
    }
}

extension BuildDetail {
    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        build = try c.decode(Build.self, forKey: .build)
        steps = try c.list([BuildStep].self, .steps)
        stepsAvailable = try c.decodeIfPresent(Bool.self, forKey: .stepsAvailable) ?? !steps.isEmpty
        live = try c.decodeIfPresent(Bool.self, forKey: .live)
        ended = try c.decodeIfPresent(Bool.self, forKey: .ended)
        fetched = try c.decodeIfPresent(Date.self, forKey: .fetched)
        stepsError = try c.decodeIfPresent(String.self, forKey: .stepsError)
    }
}

/// A GitHub Actions job's or step's state (`GET /dev/prs/{id}/checks/{name}`).
public enum JobState: String, LenientEnum, CaseIterable {
    case passed
    case failed
    case canceled
    case skipped
    case running
    case queued
    case unknown

    public static let unknownValue = JobState.unknown

    public var isRunning: Bool { self == .running || self == .queued }
}

public struct JobStep: Codable, Hashable, Sendable, Identifiable {
    public var number: Int
    public var name: String
    public var state: JobState
    public var started: Date?
    public var completed: Date?

    public init(number: Int, name: String, state: JobState, started: Date? = nil, completed: Date? = nil) {
        self.number = number
        self.name = name
        self.state = state
        self.started = started
        self.completed = completed
    }

    public var id: Int { number }

    /// From start to end; nil until it ended.
    public var duration: TimeInterval? {
        guard let started, let completed else { return nil }
        return max(0, completed.timeIntervalSince(started))
    }
}

public struct ActionsJob: Codable, Hashable, Sendable {
    public var id: Int
    public var name: String
    public var state: JobState
    /// GitHub's own words: `completed`, `in_progress`, `queued`…
    public var status: String
    public var conclusion: String?
    public var started: Date?
    public var completed: Date?
    public var url: String?

    public init(
        id: Int, name: String, state: JobState, status: String = "completed", conclusion: String? = nil,
        started: Date? = nil, completed: Date? = nil, url: String? = nil
    ) {
        self.id = id
        self.name = name
        self.state = state
        self.status = status
        self.conclusion = conclusion
        self.started = started
        self.completed = completed
        self.url = url
    }

    public var duration: TimeInterval? {
        guard let started, let completed else { return nil }
        return max(0, completed.timeIntervalSince(started))
    }
}

/// The lines of a job's first failed step, redacted by the server: third-party text, shown as
/// plain monospaced text.
public struct JobLog: Codable, Hashable, Sendable {
    /// The step they come from; nil when the server kept the log's last lines.
    public var step: Int?
    public var text: String
    public var lines: Int
    /// Lines were left out (the excerpt keeps at most 150 lines and 16 KB).
    public var truncated: Bool

    public init(step: Int? = nil, text: String, lines: Int? = nil, truncated: Bool = false) {
        self.step = step
        self.text = text
        self.lines = lines ?? text.split(separator: "\n", omittingEmptySubsequences: false).count
        self.truncated = truncated
    }
}

/// `GET /dev/prs/{id}/checks/{name}`: a GitHub Actions check's job, its steps and, once it
/// failed, its failed step's log.
public struct CheckJob: Codable, Hashable, Sendable {
    public var check: Check
    public var job: ActionsJob
    public var steps: [JobStep]
    public var failedStep: Int?
    public var log: JobLog?
    /// Why the log could not be read (expired, GitHub down): the steps still show.
    public var logError: String?
    public var fetched: Date?

    public init(
        check: Check, job: ActionsJob, steps: [JobStep] = [], failedStep: Int? = nil, log: JobLog? = nil,
        logError: String? = nil, fetched: Date? = nil
    ) {
        self.check = check
        self.job = job
        self.steps = steps
        self.failedStep = failedStep
        self.log = log
        self.logError = logError
        self.fetched = fetched
    }

    enum CodingKeys: String, CodingKey {
        case check, job, steps, log, fetched
        case failedStep = "failed_step"
        case logError = "log_error"
    }
}

extension PullRequest {
    /// The hub reads this check's job from GitHub: a GitHub PR whose check links exactly to an
    /// Actions job of the PR's own repo (the server's rule, docs/hub-api.md §7.1). The server
    /// also refuses a commit status that links to one; the app cannot tell those apart.
    public func readsJob(of check: Check) -> Bool {
        guard host == .github, let link = check.link, let job = URLComponents(string: link),
              let pull = URLComponents(string: url),
              job.scheme == "https", job.host == "github.com", job.query == nil, job.fragment == nil
        else { return false }
        let parts = job.path.split(separator: "/", omittingEmptySubsequences: false).dropFirst().map(String.init)
        let repo = pull.path.split(separator: "/").prefix(2).map { $0.lowercased() }
        guard parts.count == 7, parts[2] == "actions", parts[3] == "runs", parts[5] == "job",
              [parts[4], parts[6]].allSatisfy({ !$0.isEmpty && $0.allSatisfy(\.isASCIIDigitCharacter) })
        else { return false }
        return parts[0...1].map { $0.lowercased() } == repo
    }
}

extension CheckJob {
    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        check = try c.decode(Check.self, forKey: .check)
        job = try c.decode(ActionsJob.self, forKey: .job)
        steps = try c.list([JobStep].self, .steps)
        failedStep = try c.decodeIfPresent(Int.self, forKey: .failedStep)
        log = try c.decodeIfPresent(JobLog.self, forKey: .log)
        logError = try c.decodeIfPresent(String.self, forKey: .logError)
        fetched = try c.decodeIfPresent(Date.self, forKey: .fetched)
    }
}

public enum IssueState: String, LenientEnum, CaseIterable {
    case open
    case closed
    case unknown

    public static let unknownValue = IssueState.unknown
}

/// A followed GitHub issue (`Issue` would clash with Swift Testing's `Issue`).
public struct TrackedIssue: Codable, Hashable, Sendable, Identifiable, SpaceScoped {
    public var id: String
    public var space: Space
    public var url: String
    public var owner: String
    public var repo: String
    public var number: Int
    public var title: String
    public var author: String
    public var state: IssueState
    /// `completed`, `not planned` or empty.
    public var reason: String
    public var labels: [String]
    public var comments: Int
    public var changes: [Change]
    public var unread: Int
    public var updated: Date?
    public var closed: Date?

    public init(
        id: String, space: Space = .pro, url: String = "", owner: String, repo: String, number: Int, title: String,
        author: String = "", state: IssueState = .open, reason: String = "", labels: [String] = [], comments: Int = 0,
        changes: [Change] = [], unread: Int? = nil, updated: Date? = nil, closed: Date? = nil
    ) {
        self.id = id
        self.space = space
        self.url = url
        self.owner = owner
        self.repo = repo
        self.number = number
        self.title = title
        self.author = author
        self.state = state
        self.reason = reason
        self.labels = labels
        self.comments = comments
        self.changes = changes
        self.unread = unread ?? changes.count
        self.updated = updated
        self.closed = closed
    }

    enum CodingKeys: String, CodingKey {
        case id, space, url, owner, repo, number, title, author, state, reason, labels, comments
        case changes, unread, updated, closed
    }

    /// `acme/widgets#9`
    public var ref: String { "\(owner)/\(repo)#\(number)" }
}

extension TrackedIssue {
    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        space = try c.decode(Space.self, forKey: .space)
        url = try c.decode(String.self, forKey: .url)
        owner = try c.decode(String.self, forKey: .owner)
        repo = try c.decode(String.self, forKey: .repo)
        number = try c.decode(Int.self, forKey: .number)
        title = try c.decode(String.self, forKey: .title)
        author = try c.text(.author)
        state = try c.decode(IssueState.self, forKey: .state)
        reason = try c.text(.reason)
        labels = try c.list([String].self, .labels)
        comments = try c.decodeIfPresent(Int.self, forKey: .comments) ?? 0
        changes = try c.list([Change].self, .changes)
        unread = try c.decodeIfPresent(Int.self, forKey: .unread) ?? 0
        updated = try c.decodeIfPresent(Date.self, forKey: .updated)
        closed = try c.decodeIfPresent(Date.self, forKey: .closed)
    }
}

/// A PR merged or closed lately (up to 8 per repo, 7 days).
public struct RecentPR: Codable, Hashable, Sendable, Identifiable, SpaceScoped {
    public var id: String
    public var space: Space
    public var host: DevHost
    public var url: String
    public var repo: String
    public var number: Int
    public var title: String
    public var status: PRStatus
    public var target: String
    public var reviewed: Bool
    public var ended: Date?

    public init(
        id: String, space: Space = .pro, host: DevHost = .github, url: String = "", repo: String, number: Int,
        title: String, status: PRStatus = .merged, target: String = "main", reviewed: Bool = false,
        ended: Date? = nil
    ) {
        self.id = id
        self.space = space
        self.host = host
        self.url = url
        self.repo = repo
        self.number = number
        self.title = title
        self.status = status
        self.target = target
        self.reviewed = reviewed
        self.ended = ended
    }

    public var ref: String { "\(repo) #\(number)" }
}

/// `GET /dev`: everything the Pro lists and the menu bar show, in one document.
public struct DevActivity: Codable, Hashable, Sendable {
    public var prs: [PullRequest]
    public var reviews: [ReviewRequest]
    public var builds: [Build]
    public var issues: [TrackedIssue]
    public var recent: [RecentPR]
    public var sources: Sources

    public init(
        prs: [PullRequest] = [], reviews: [ReviewRequest] = [], builds: [Build] = [], issues: [TrackedIssue] = [],
        recent: [RecentPR] = [], sources: Sources = Sources()
    ) {
        self.prs = prs
        self.reviews = reviews
        self.builds = builds
        self.issues = issues
        self.recent = recent
        self.sources = sources
    }
}

/// The answer of every write on one PR.
public struct PRResponse: Codable, Hashable, Sendable {
    public var pr: PullRequest

    public init(pr: PullRequest) {
        self.pr = pr
    }
}

/// `POST /dev/prs/ack-all`: the PRs it acknowledged.
public struct PRsResponse: Codable, Hashable, Sendable {
    public var prs: [PullRequest]

    public init(prs: [PullRequest]) {
        self.prs = prs
    }
}

/// Every write on one run; `POST /dev/builds/{id}/rerun` answers `202` with it.
public struct BuildResponse: Codable, Hashable, Sendable {
    public var build: Build

    public init(build: Build) {
        self.build = build
    }
}

public struct IssueResponse: Codable, Hashable, Sendable {
    public var issue: TrackedIssue

    public init(issue: TrackedIssue) {
        self.issue = issue
    }
}

/// `PUT /dev/prs/{id}/ack`
public struct AckRequest: Codable, Hashable, Sendable {
    public struct Remind: Codable, Hashable, Sendable {
        public var on: String

        public init(on: String) {
            self.on = on
        }
    }

    public var until: String?
    public var note: String?
    /// Also creates a reminder, in the repo's group.
    public var remind: Remind?

    public init(until: LocalDay? = nil, note: String? = nil, remindOn: LocalMoment? = nil) {
        self.until = until?.description
        self.note = note
        self.remind = remindOn.map { Remind(on: $0.description) }
    }
}

/// `PUT /dev/builds/{id}/ack`
public struct BuildAckRequest: Codable, Hashable, Sendable {
    public var note: String?

    public init(note: String? = nil) {
        self.note = note
    }
}

/// `POST /dev/prs/ack-all`
public struct AckAllRequest: Codable, Hashable, Sendable {
    public var repo: String
    /// Without it, the same-named repos of every host and owner are acked.
    public var host: DevHost?

    public init(repo: String, host: DevHost? = nil) {
        self.repo = repo
        self.host = host
    }

    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(repo, forKey: .repo)
        try container.encodeIfPresent(host, forKey: .host)
    }
}

/// `POST /dev/news/read`: the PR, issue and run rows of "Nouveautés" read at once, by their
/// overview `id`. A kind with no id is left out of the body.
public struct NewsReadRequest: Codable, Hashable, Sendable {
    /// The server reads at most this many ids of each kind.
    public static let limit = 100

    public var prs: [String]
    public var issues: [String]
    public var builds: [String]

    public init(prs: [String] = [], issues: [String] = [], builds: [String] = []) {
        self.prs = prs
        self.issues = issues
        self.builds = builds
    }

    public var isEmpty: Bool { prs.isEmpty && issues.isEmpty && builds.isEmpty }

    /// The ids cut into requests of at most `limit` of each kind.
    public static func batches(prs: [String], issues: [String], builds: [String]) -> [NewsReadRequest] {
        let count = max(prs.count, issues.count, builds.count)
        return stride(from: 0, to: count, by: limit).map { start in
            func slice(_ ids: [String]) -> [String] { Array(ids.dropFirst(start).prefix(limit)) }
            return NewsReadRequest(prs: slice(prs), issues: slice(issues), builds: slice(builds))
        }
    }

    private enum CodingKeys: String, CodingKey {
        case prs, issues, builds
    }

    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        prs = try container.decodeIfPresent([String].self, forKey: .prs) ?? []
        issues = try container.decodeIfPresent([String].self, forKey: .issues) ?? []
        builds = try container.decodeIfPresent([String].self, forKey: .builds) ?? []
    }

    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        if !prs.isEmpty { try container.encode(prs, forKey: .prs) }
        if !issues.isEmpty { try container.encode(issues, forKey: .issues) }
        if !builds.isEmpty { try container.encode(builds, forKey: .builds) }
    }
}

/// `POST /dev/news/read`: what it read; an unknown id is skipped.
public struct NewsReadResponse: Codable, Hashable, Sendable {
    public var prs: [PullRequest]
    public var issues: [TrackedIssue]
    public var builds: [Build]

    public init(prs: [PullRequest] = [], issues: [TrackedIssue] = [], builds: [Build] = []) {
        self.prs = prs
        self.issues = issues
        self.builds = builds
    }
}

/// `PUT /dev/prs/{id}/park`
public struct ParkRequest: Codable, Hashable, Sendable {
    public var why: String?

    public init(why: String? = nil) {
        self.why = why
    }
}

/// `POST /dev/prs/{id}/merge`
public struct MergeRequest: Codable, Hashable, Sendable {
    public enum Method: String, Codable, Sendable, CaseIterable {
        case squash, merge, rebase
    }

    public var method: Method?

    public init(method: Method? = nil) {
        self.method = method
    }
}

/// `POST /dev/prs/{id}/checks/rerun`
public struct RerunCheckRequest: Codable, Hashable, Sendable {
    public var name: String

    public init(name: String) {
        self.name = name
    }
}
