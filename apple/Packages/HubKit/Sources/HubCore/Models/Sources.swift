import Foundation

// Freshness (docs/hub-api.md §4), the shared settings (§3) and `POST /refresh`.

/// When a source was last read and by whom. GitHub and Azure DevOps (`ado`) come from the
/// computers' pr-watch runs, `notes` is the server's copy of the config repo, `kb` the
/// knowledge base.
public struct SourceFreshness: Codable, Hashable, Sendable {
    public var refreshedAt: Date?
    /// The computer (`mac`, `windows`), or what made the server read (`webhook`, `poll`,
    /// `startup`, `write`, `manual`, `kb`).
    public var refreshedBy: String?
    /// The server's own judgement; the app applies DESIGN §4.4's finer thresholds.
    public var stale: Bool
    /// GitHub and Azure DevOps only: the computer refreshes less often on battery.
    public var lowPower: Bool?
    public var errors: [String]
    /// `notes` only: the short sha of the config repo commit read.
    public var commit: String?
    /// `kb` only: how many notes the index holds.
    public var notes: Int?

    public init(
        refreshedAt: Date?, refreshedBy: String?, stale: Bool, lowPower: Bool? = nil,
        errors: [String] = [], commit: String? = nil, notes: Int? = nil
    ) {
        self.refreshedAt = refreshedAt
        self.refreshedBy = refreshedBy
        self.stale = stale
        self.lowPower = lowPower
        self.errors = errors
        self.commit = commit
        self.notes = notes
    }

    enum CodingKeys: String, CodingKey {
        case stale, errors, commit, notes
        case refreshedAt = "refreshed_at"
        case refreshedBy = "refreshed_by"
        case lowPower = "low_power"
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        refreshedAt = try c.decodeIfPresent(Date.self, forKey: .refreshedAt)
        refreshedBy = try c.decodeIfPresent(String.self, forKey: .refreshedBy)
        stale = try c.decodeIfPresent(Bool.self, forKey: .stale) ?? (refreshedAt == nil)
        lowPower = try c.decodeIfPresent(Bool.self, forKey: .lowPower)
        errors = try c.list([String].self, .errors)
        commit = try c.decodeIfPresent(String.self, forKey: .commit)
        notes = try c.decodeIfPresent(Int.self, forKey: .notes)
    }

    public var isLowPower: Bool { lowPower == true }
    public var hasErrors: Bool { !errors.isEmpty }
}

public struct SessionUploads: Codable, Hashable, Sendable {
    public struct Machine: Codable, Hashable, Sendable, Identifiable {
        public var machine: String
        public var lastUploadAt: Date?

        public init(machine: String, lastUploadAt: Date? = nil) {
            self.machine = machine
            self.lastUploadAt = lastUploadAt
        }

        enum CodingKeys: String, CodingKey {
            case machine
            case lastUploadAt = "last_upload_at"
        }

        public var id: String { machine }
    }

    public var machines: [Machine]

    public init(machines: [Machine] = []) {
        self.machines = machines
    }
}

/// The `sources` object of a route: only the sources the route shows are present.
public struct Sources: Codable, Hashable, Sendable {
    public var github: SourceFreshness?
    public var ado: SourceFreshness?
    public var notes: SourceFreshness?
    public var kb: SourceFreshness?
    public var sessions: SessionUploads?
    /// GitLab, which the hub reads itself (API level 4).
    public var gitlab: SourceFreshness?

    public init(
        github: SourceFreshness? = nil, ado: SourceFreshness? = nil, notes: SourceFreshness? = nil,
        kb: SourceFreshness? = nil, sessions: SessionUploads? = nil, gitlab: SourceFreshness? = nil
    ) {
        self.github = github
        self.ado = ado
        self.notes = notes
        self.kb = kb
        self.sessions = sessions
        self.gitlab = gitlab
    }

    public subscript(source: Source) -> SourceFreshness? {
        switch source {
        case .github: github
        case .ado: ado
        case .notes: notes
        case .kb: kb
        case .unknown: nil
        }
    }
}

/// A source the app can show a `FreshnessChip` for, or ask `POST /refresh` to read.
public enum Source: String, LenientEnum, CaseIterable {
    case github
    case ado
    case notes
    case kb
    /// Named by a newer server: never sent back, shown with no chip.
    case unknown

    public static let unknownValue = Source.unknown

    /// The sources `POST /refresh` can be asked for.
    public static var known: [Source] { allCases.filter { $0 != .unknown } }

    /// DESIGN §4.4: under `aging` the chip is plain, from `aging` to `stale` it is amber,
    /// past `stale` a banner shows. The knowledge base uses the notes' thresholds.
    public var thresholds: (aging: TimeInterval, stale: TimeInterval) {
        switch self {
        case .github: (30 * 60, 2 * 3600)
        case .ado: (4 * 3600, 24 * 3600)
        case .notes, .kb, .unknown: (15 * 60, 2 * 3600)
        }
    }
}

public enum FreshnessLevel: Sendable, Hashable {
    case fresh
    case aging
    case stale
    /// Never read.
    case unknown
}

extension SourceFreshness {
    public func level(for source: Source, at now: Date = HubClock.now) -> FreshnessLevel {
        guard let refreshedAt else { return .unknown }
        let age = now.timeIntervalSince(refreshedAt)
        let limits = source.thresholds
        if age >= limits.stale { return .stale }
        if age >= limits.aging { return .aging }
        return .fresh
    }
}

/// `GET /settings`, `PUT /settings`
public struct HubSettings: Codable, Hashable, Sendable {
    /// Reminder groups that make a reminder Pro, lower-cased (seeded with `work`).
    public var proGroups: [String]
    public var timezone: String
    /// The topic lists that give a knowledge fiche its space (§14.3); absent before B15.
    public var kbProTopics: [String]?
    public var kbPersoTopics: [String]?
    /// The kinds of items that are always Pro (`HUB_PRO_KINDS`, §3); absent on older hubs.
    public var proKinds: [String]?
    /// The confidential work (`HUB_PRO_HOSTS`, `HUB_PRO_REPOS`, `HUB_PRO_MACHINES`): items that
    /// name one of them are Pro. Absent on a hub that predates them.
    public var proHosts: [String]?
    public var proRepos: [String]?
    public var proMachines: [String]?

    public init(
        proGroups: [String], timezone: String, kbProTopics: [String]? = nil, kbPersoTopics: [String]? = nil,
        proKinds: [String]? = nil, proHosts: [String]? = nil, proRepos: [String]? = nil, proMachines: [String]? = nil
    ) {
        self.proGroups = proGroups
        self.timezone = timezone
        self.kbProTopics = kbProTopics
        self.kbPersoTopics = kbPersoTopics
        self.proKinds = proKinds
        self.proHosts = proHosts
        self.proRepos = proRepos
        self.proMachines = proMachines
    }

    /// Whether the hub answers the three confidential lists.
    public var hasConfidential: Bool { proHosts != nil && proRepos != nil && proMachines != nil }

    enum CodingKeys: String, CodingKey {
        case timezone
        case proGroups = "pro_groups"
        case proKinds = "pro_kinds"
        case proHosts = "pro_hosts"
        case proRepos = "pro_repos"
        case proMachines = "pro_machines"
        case kbProTopics = "kb_pro_topics"
        case kbPersoTopics = "kb_perso_topics"
    }

    public var timeZone: TimeZone? { TimeZone(identifier: timezone) }
}

/// `PUT /settings`: `pro_groups` is always sent (the server answers `422` without it); the
/// topic lists left `nil` stay as they are.
public struct SettingsUpdate: Codable, Hashable, Sendable {
    public var proGroups: [String]
    public var kbProTopics: [String]?
    public var kbPersoTopics: [String]?
    public var proHosts: [String]?
    public var proRepos: [String]?
    public var proMachines: [String]?

    public init(
        proGroups: [String], kbProTopics: [String]? = nil, kbPersoTopics: [String]? = nil,
        proHosts: [String]? = nil, proRepos: [String]? = nil, proMachines: [String]? = nil
    ) {
        self.proGroups = proGroups
        self.kbProTopics = kbProTopics
        self.kbPersoTopics = kbPersoTopics
        self.proHosts = proHosts
        self.proRepos = proRepos
        self.proMachines = proMachines
    }

    enum CodingKeys: String, CodingKey {
        case proHosts = "pro_hosts"
        case proRepos = "pro_repos"
        case proMachines = "pro_machines"
        case proGroups = "pro_groups"
        case kbProTopics = "kb_pro_topics"
        case kbPersoTopics = "kb_perso_topics"
    }
}

/// `POST /refresh`
public struct RefreshRequest: Codable, Hashable, Sendable {
    public var sources: [Source]

    public init(sources: [Source]) {
        self.sources = sources
    }
}

/// Why a source was not read: `pc_only` (Azure DevOps is read by the Windows PC only),
/// `not_configured`, `not_available`.
public enum RefreshSkip: String, LenientEnum, CaseIterable {
    case pcOnly = "pc_only"
    case notConfigured = "not_configured"
    case notAvailable = "not_available"
    case unknown

    public static let unknownValue = RefreshSkip.unknown
}

/// `202` of `POST /refresh`: what is read now, what was skipped and why, what is still
/// being read after the server's short wait, and the freshness of what was read.
public struct RefreshResponse: Codable, Hashable, Sendable {
    public var refreshing: [Source]
    public var skipped: [String: RefreshSkip]
    public var pending: [Source]
    public var sources: Sources?

    public init(
        refreshing: [Source] = [], skipped: [String: RefreshSkip] = [:], pending: [Source] = [], sources: Sources? = nil
    ) {
        self.refreshing = refreshing
        self.skipped = skipped
        self.pending = pending
        self.sources = sources
    }

    enum CodingKeys: String, CodingKey {
        case refreshing, skipped, pending, sources
    }

    public func skip(for source: Source) -> RefreshSkip? {
        skipped[source.rawValue]
    }
}

extension RefreshResponse {
    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        refreshing = try c.list([Source].self, .refreshing)
        skipped = try c.decodeIfPresent([String: RefreshSkip].self, forKey: .skipped) ?? [:]
        pending = try c.list([Source].self, .pending)
        sources = try c.decodeIfPresent(Sources.self, forKey: .sources)
    }
}
