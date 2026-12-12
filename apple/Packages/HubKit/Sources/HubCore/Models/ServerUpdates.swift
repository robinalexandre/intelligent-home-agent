import Foundation

/// How the server treats a new release (hub-api.md §24): ask each time, install by itself, or
/// never look. A value a later server adds reads as `ask`, the default.
public enum UpdateMode: String, CaseIterable, LenientEnum {
    case ask
    case auto
    case never

    public static var unknownValue: UpdateMode { .ask }
}

/// The newest later release of the server's major version, with its notes in the language asked.
public struct ServerRelease: Codable, Hashable, Sendable {
    public var version: String
    public var publishedAt: Date?
    public var notes: [String]

    public init(version: String, publishedAt: Date? = nil, notes: [String] = []) {
        self.version = version
        self.publishedAt = publishedAt
        self.notes = notes
    }

    enum CodingKeys: String, CodingKey {
        case version, notes
        case publishedAt = "published_at"
    }

    public init(from decoder: any Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        version = try values.decode(String.self, forKey: .version)
        publishedAt = try? values.decodeIfPresent(Date.self, forKey: .publishedAt)
        notes = (try? values.decodeIfPresent([String].self, forKey: .notes)) ?? []
    }
}

/// How the last install went, or where the one under way is.
public struct UpdateStatus: Codable, Hashable, Sendable {
    public enum State: String, LenientEnum {
        case fetching
        case restarting
        case checking
        case done
        case rolledBack = "rolled_back"
        case failed
        case broken
        case unknown

        public static var unknownValue: State { .unknown }

        public var isFinal: Bool {
            switch self {
            case .done, .rolledBack, .failed, .broken: true
            case .fetching, .restarting, .checking, .unknown: false
            }
        }
    }

    public var state: State
    public var version: String?
    public var from: String?
    /// `download`, `unhealthy`, `refused` or `busy` when the install did not end in `done`.
    public var reason: String?
    public var at: String?

    public init(state: State, version: String? = nil, from: String? = nil, reason: String? = nil, at: String? = nil) {
        self.state = state
        self.version = version
        self.from = from
        self.reason = reason
        self.at = at
    }

    /// When the server's root side wrote it; nil when the server left it empty or unreadable.
    public var date: Date? { at.flatMap(Instant.parse) }

    /// Written less than `window` ago, or ahead of this device's clock. Without a date, never.
    public func isRecent(now: Date, window: TimeInterval) -> Bool {
        guard let date else { return false }
        return now.timeIntervalSince(date) < window
    }
}

/// `GET /updates`: what runs, the release to install, and how the last install went.
public struct ServerUpdates: Codable, Hashable, Sendable {
    public var mode: UpdateMode
    public var defaultMode: UpdateMode
    public var current: String
    public var latest: ServerRelease?
    /// `false`: this server is updated by hand, so there is no Install.
    public var installable: Bool
    /// An install asked for and not finished yet.
    public var installing: Bool
    public var status: UpdateStatus?
    public var checkedAt: Date?

    public init(
        mode: UpdateMode = .ask, defaultMode: UpdateMode = .ask, current: String, latest: ServerRelease? = nil,
        installable: Bool = true, installing: Bool = false, status: UpdateStatus? = nil, checkedAt: Date? = nil
    ) {
        self.mode = mode
        self.defaultMode = defaultMode
        self.current = current
        self.latest = latest
        self.installable = installable
        self.installing = installing
        self.status = status
        self.checkedAt = checkedAt
    }

    enum CodingKeys: String, CodingKey {
        case mode, current, latest, installable, installing, status
        case defaultMode = "default_mode"
        case checkedAt = "checked_at"
    }

    /// A field of a shape this app does not know is left out, never a failure (docs/compat.md).
    public init(from decoder: any Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        mode = (try? values.decodeIfPresent(UpdateMode.self, forKey: .mode)) ?? .ask
        defaultMode = (try? values.decodeIfPresent(UpdateMode.self, forKey: .defaultMode)) ?? .ask
        current = (try? values.decodeIfPresent(String.self, forKey: .current)) ?? ""
        latest = try? values.decodeIfPresent(ServerRelease.self, forKey: .latest)
        installable = (try? values.decodeIfPresent(Bool.self, forKey: .installable)) ?? false
        installing = (try? values.decodeIfPresent(Bool.self, forKey: .installing)) ?? false
        status = try? values.decodeIfPresent(UpdateStatus.self, forKey: .status)
        checkedAt = try? values.decodeIfPresent(Date.self, forKey: .checkedAt)
    }

    /// An install is under way: the server says so, or its status is not at an end.
    public var isInstalling: Bool {
        installing || (status.map { !$0.state.isFinal && $0.state != .unknown } ?? false)
    }

    /// Install shows for a release later than the one running, on a server that can install it,
    /// while no install is under way.
    public var canInstall: Bool {
        guard let latest, installable, !isInstalling else { return false }
        return ServerVersion.isNewer(latest.version, than: current)
    }

    /// The release to propose on its own (the banner): installable, not already declined.
    public func offer(declined: Set<String>) -> ServerRelease? {
        guard canInstall, let latest, !declined.contains(latest.version) else { return nil }
        return latest
    }

    /// The same with this release's install just asked for, before the server answers again.
    public func starting(_ version: String) -> ServerUpdates {
        var copy = self
        copy.installing = true
        copy.status = UpdateStatus(state: .fetching, version: version, from: current)
        return copy
    }
}

/// `POST /updates/install`.
public struct UpdateInstallRequest: Codable, Hashable, Sendable {
    public var version: String

    public init(version: String) {
        self.version = version
    }
}

/// `PUT /updates`.
public struct UpdateModeRequest: Codable, Hashable, Sendable {
    public var mode: UpdateMode

    public init(mode: UpdateMode) {
        self.mode = mode
    }
}

/// `MAJOR.MINOR.PATCH`, as the releases are named.
public enum ServerVersion {
    public static func parse(_ text: String) -> [Int]? {
        let parts = text.split(separator: ".", omittingEmptySubsequences: false)
        guard parts.count == 3 else { return nil }
        let numbers = parts.compactMap { Int($0) }
        return numbers.count == 3 ? numbers : nil
    }

    /// `false` when either is not a version: nothing is offered on a guess.
    public static func isNewer(_ candidate: String, than current: String) -> Bool {
        guard let new = parse(candidate), let old = parse(current) else { return false }
        return new.lexicographicallyPrecedes(old) == false && new != old
    }
}

/// When the app looks for a release by itself: back in the foreground, at most every few hours.
public enum UpdateCheckSchedule {
    public static let interval: TimeInterval = 6 * 3600

    public static func isDue(lastChecked: Date?, now: Date) -> Bool {
        guard let lastChecked else { return true }
        return now.timeIntervalSince(lastChecked) >= interval || lastChecked > now
    }
}

/// Why `POST /updates/install` was refused with a `409`.
public enum UpdateInstallRefusal: String, Sendable, Hashable {
    /// Another release came out, or this one is already running: look again.
    case notLatest = "not_latest"
    /// This server is updated by hand.
    case notSetUp = "not_set_up"
    /// An update is already under way.
    case busy
    /// The server could not write the request.
    case refused
}
