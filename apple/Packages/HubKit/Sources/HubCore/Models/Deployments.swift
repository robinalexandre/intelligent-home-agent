import Foundation

/// A protected environment a waiting GitHub Actions run deploys to (hub-api.md §7.5).
public struct DeploymentEnvironment: Codable, Hashable, Sendable, Identifiable {
    public var id: Int
    public var name: String
    public var url: String?
    /// GitHub's `current_user_can_approve`: the server's account is one of its reviewers.
    public var canApprove: Bool
    /// Minutes GitHub waits once it is approved.
    public var waitTimer: Int
    /// Users, and teams as `team:<slug>`.
    public var reviewers: [String]

    public init(
        id: Int, name: String, url: String? = nil, canApprove: Bool = false, waitTimer: Int = 0, reviewers: [String] = []
    ) {
        self.id = id
        self.name = name
        self.url = url
        self.canApprove = canApprove
        self.waitTimer = waitTimer
        self.reviewers = reviewers
    }

    enum CodingKeys: String, CodingKey {
        case id, name, url, reviewers
        case canApprove = "can_approve"
        case waitTimer = "wait_timer"
    }

    public init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        id = try values.decode(Int.self, forKey: .id)
        name = (try? values.decodeIfPresent(String.self, forKey: .name)) ?? ""
        url = (try? values.decodeIfPresent(String.self, forKey: .url))?.flatMap { $0.isEmpty ? nil : $0 }
        canApprove = (try? values.decodeIfPresent(Bool.self, forKey: .canApprove)) ?? false
        waitTimer = max(0, (try? values.decodeIfPresent(Int.self, forKey: .waitTimer)) ?? 0)
        reviewers = ((try? values.decodeIfPresent([Lenient<String>].self, forKey: .reviewers)) ?? [])
            .compactMap(\.value).filter { !$0.isEmpty }
    }
}

/// A GitHub Actions run waiting for a review before it deploys (hub-api.md §7.5, feature
/// `dev_deployments`). GitHub only.
public struct Deployment: Codable, Hashable, Sendable, Identifiable {
    /// `d_` and 8 hex characters.
    public var id: String
    public var space: Space
    /// The run on GitHub.
    public var url: String
    public var owner: String
    public var repo: String
    public var run: Int
    public var workflow: String
    public var number: Int?
    public var branch: String?
    /// The head commit's first line.
    public var commit: String
    /// The head commit's sha, sent back with a review.
    public var head: String
    public var actor: String?
    public var event: String?
    public var created: Date?
    /// The user may review at least one of its environments.
    public var canApprove: Bool
    public var environments: [DeploymentEnvironment]

    public init(
        id: String, space: Space = .pro, url: String = "", owner: String = "", repo: String = "", run: Int = 0,
        workflow: String = "", number: Int? = nil, branch: String? = nil, commit: String = "", head: String = "",
        actor: String? = nil, event: String? = nil, created: Date? = nil, canApprove: Bool = false,
        environments: [DeploymentEnvironment] = []
    ) {
        self.id = id
        self.space = space
        self.url = url
        self.owner = owner
        self.repo = repo
        self.run = run
        self.workflow = workflow
        self.number = number
        self.branch = branch
        self.commit = commit
        self.head = head
        self.actor = actor
        self.event = event
        self.created = created
        self.canApprove = canApprove
        self.environments = environments
    }

    enum CodingKeys: String, CodingKey {
        case id, space, url, owner, repo, run, workflow, number, branch, commit, head, actor, event, created, environments
        case canApprove = "can_approve"
    }

    public init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        func text(_ key: CodingKeys) -> String? {
            (try? values.decodeIfPresent(String.self, forKey: key))?.flatMap { $0.isEmpty ? nil : $0 }
        }
        id = try values.decode(String.self, forKey: .id)
        space = (try? values.decodeIfPresent(Space.self, forKey: .space)) ?? .pro
        url = text(.url) ?? ""
        owner = text(.owner) ?? ""
        repo = text(.repo) ?? ""
        run = (try? values.decodeIfPresent(Int.self, forKey: .run)) ?? 0
        workflow = text(.workflow) ?? ""
        number = try? values.decodeIfPresent(Int.self, forKey: .number)
        branch = text(.branch)
        commit = text(.commit) ?? ""
        head = text(.head) ?? ""
        actor = text(.actor)
        event = text(.event)
        created = try? values.decodeIfPresent(Date.self, forKey: .created)
        environments = ((try? values.decodeIfPresent([Lenient<DeploymentEnvironment>].self, forKey: .environments)) ?? [])
            .compactMap(\.value)
        // Without a head nothing can be sent back, and without an environment there is nothing to review.
        canApprove = ((try? values.decodeIfPresent(Bool.self, forKey: .canApprove)) ?? false)
            && !head.isEmpty && environments.contains(where: \.canApprove)
    }

    /// "deploy #31", or the workflow alone.
    public var title: String {
        let name = workflow.isEmpty ? repo : workflow
        return number.map { "\(name) #\($0)" } ?? name
    }

    /// `acme/widgets`.
    public var repoPath: String { owner.isEmpty ? repo : "\(owner)/\(repo)" }

    /// The head as a confirmation names it.
    public var shortHead: String { String(head.prefix(7)) }

    /// The environments the user may review: what a review sends.
    public var reviewable: [DeploymentEnvironment] { environments.filter(\.canApprove) }

    /// Who may review it, each once, in the order the environments name them.
    public var reviewers: [String] {
        var seen = Set<String>()
        return environments.flatMap(\.reviewers).filter { seen.insert($0).inserted }
    }
}

/// `GET /dev/deployments` (hub-api.md §7.5).
public struct DeploymentsResponse: Codable, Hashable, Sendable {
    public var deployments: [Deployment]
    /// The server's actions switch: without it, nothing can be reviewed from the app.
    public var canAct: Bool
    /// The repositories asked.
    public var repos: Int
    /// The repositories GitHub refused or did not answer, as the server words them.
    public var errors: [String]
    public var fetched: Date?

    public init(deployments: [Deployment] = [], canAct: Bool = false, repos: Int = 0, errors: [String] = [], fetched: Date? = nil) {
        self.deployments = deployments
        self.canAct = canAct
        self.repos = repos
        self.errors = errors
        self.fetched = fetched
    }

    enum CodingKeys: String, CodingKey {
        case deployments, repos, errors, fetched
        case canAct = "can_act"
    }

    public init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        deployments = ((try? values.decodeIfPresent([Lenient<Deployment>].self, forKey: .deployments)) ?? []).compactMap(\.value)
        canAct = (try? values.decodeIfPresent(Bool.self, forKey: .canAct)) ?? false
        repos = (try? values.decodeIfPresent(Int.self, forKey: .repos)) ?? 0
        errors = ((try? values.decodeIfPresent([Lenient<String>].self, forKey: .errors)) ?? []).compactMap(\.value)
        fetched = try? values.decodeIfPresent(Date.self, forKey: .fetched)
    }

    public func deployment(_ id: String) -> Deployment? { deployments.first { $0.id == id } }
}

/// `POST /dev/deployments/{id}/review`: approve or reject, at the head shown, for the
/// environments the user may review.
public struct DeploymentReviewRequest: Codable, Hashable, Sendable {
    public enum State: String, Codable, Hashable, Sendable {
        case approved, rejected
    }

    /// The hub's limit on a review's comment, in Unicode scalars.
    public static let commentLimit = 1000

    public var head: String
    public var state: State
    public var comment: String
    public var environments: [Int]

    public init(head: String, state: State, comment: String = "", environments: [Int]) {
        self.head = head
        self.state = state
        self.comment = Self.clip(comment)
        self.environments = environments
    }

    /// What the user may send for `deployment`: its head, and each environment they may review.
    public init(_ deployment: Deployment, state: State, comment: String = "") {
        self.init(head: deployment.head, state: state, comment: comment, environments: deployment.reviewable.map(\.id))
    }

    public static func clip(_ text: String) -> String {
        guard text.unicodeScalars.count > commentLimit else { return text }
        var scalars = String.UnicodeScalarView()
        scalars.append(contentsOf: text.unicodeScalars.prefix(commentLimit))
        return String(scalars)
    }
}

/// The answer to a review: the state sent and the environments it covered.
public struct DeploymentReviewResponse: Decodable, Hashable, Sendable {
    public var state: String?
    public var environments: [Int]

    public init(state: String? = nil, environments: [Int] = []) {
        self.state = state
        self.environments = environments
    }

    enum CodingKeys: String, CodingKey { case state, environments }

    public init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        state = try? values.decodeIfPresent(String.self, forKey: .state)
        environments = ((try? values.decodeIfPresent([Lenient<Int>].self, forKey: .environments)) ?? []).compactMap(\.value)
    }
}
