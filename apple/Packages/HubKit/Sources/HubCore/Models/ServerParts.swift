import Foundation

/// What root's supervisor may add to the server for a feature (hub-api.md §2.9, API level 6): a
/// container next to the agent (`brick`) or a part of the agent's image (`extra`). The row of
/// Réglages › Fonctionnalités offers "Add to the server" with it; `confirm` is shown first.
public struct ServerAdd: Codable, Hashable, Sendable {
    public var kind: Kind
    public var name: String
    /// What is added, in the app's language.
    public var label: String
    public var downloadMB: Int
    /// What it adds, downloads and restarts, said before anything is asked.
    public var confirm: String

    public init(kind: Kind, name: String, label: String, downloadMB: Int, confirm: String) {
        self.kind = kind
        self.name = name
        self.label = label
        self.downloadMB = downloadMB
        self.confirm = confirm
    }

    enum CodingKeys: String, CodingKey {
        case kind, name, label, confirm
        case downloadMB = "download_mb"
    }

    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        kind = (try? container.decodeIfPresent(Kind.self, forKey: .kind)) ?? .unknown
        name = try container.decode(String.self, forKey: .name)
        label = (try? container.decodeIfPresent(String.self, forKey: .label)) ?? name
        downloadMB = (try? container.decodeIfPresent(Int.self, forKey: .downloadMB)) ?? 0
        confirm = (try? container.decodeIfPresent(String.self, forKey: .confirm)) ?? ""
    }

    public enum Kind: String, LenientEnum {
        case brick
        case extra
        case unknown

        public static let unknownValue = Kind.unknown
    }

    /// The part to ask for: only a kind this app knows.
    public var isAskable: Bool { kind != .unknown && !name.isEmpty }
}

/// The supervisor's last job (`GET /server/bricks`): its step and, once it ended, how and why.
public struct ServerJob: Codable, Hashable, Sendable, Identifiable {
    public var id: String
    public var kind: String?
    public var name: String?
    public var label: String?
    public var on: Bool
    public var state: State
    /// The step, in the app's language.
    public var stateLabel: String
    public var isFinal: Bool
    public var reason: String?
    /// Why it ended so, in the app's language.
    public var reasonText: String?
    public var steps: [String]
    public var startedAt: String?
    public var at: String?

    public init(
        id: String, kind: String? = nil, name: String? = nil, label: String? = nil, on: Bool = true, state: State,
        stateLabel: String, isFinal: Bool? = nil, reason: String? = nil, reasonText: String? = nil, steps: [String] = []
    ) {
        self.id = id
        self.kind = kind
        self.name = name
        self.label = label
        self.on = on
        self.state = state
        self.stateLabel = stateLabel
        self.isFinal = isFinal ?? state.isFinal
        self.reason = reason
        self.reasonText = reasonText
        self.steps = steps
    }

    enum CodingKeys: String, CodingKey {
        case id, kind, name, label, on, state, reason, steps, at
        case stateLabel = "state_label"
        case isFinal = "final"
        case reasonText = "reason_text"
        case startedAt = "started_at"
    }

    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        id = (try? container.decodeIfPresent(String.self, forKey: .id)) ?? ""
        kind = try? container.decodeIfPresent(String.self, forKey: .kind)
        name = try? container.decodeIfPresent(String.self, forKey: .name)
        label = try? container.decodeIfPresent(String.self, forKey: .label)
        on = (try? container.decodeIfPresent(Bool.self, forKey: .on)) ?? true
        state = (try? container.decodeIfPresent(State.self, forKey: .state)) ?? .unknown
        stateLabel = (try? container.decodeIfPresent(String.self, forKey: .stateLabel)) ?? ""
        isFinal = (try? container.decodeIfPresent(Bool.self, forKey: .isFinal)) ?? state.isFinal
        reason = try? container.decodeIfPresent(String.self, forKey: .reason)
        reasonText = try? container.decodeIfPresent(String.self, forKey: .reasonText)
        steps = (try? container.decodeIfPresent([String].self, forKey: .steps)) ?? []
        startedAt = try? container.decodeIfPresent(String.self, forKey: .startedAt)
        at = try? container.decodeIfPresent(String.self, forKey: .at)
    }

    public enum State: String, LenientEnum {
        case preparing, pulling, building, starting, checking, done, failed
        case rolledBack = "rolled_back"
        case broken
        case unknown

        public static let unknownValue = State.unknown

        public var isFinal: Bool { [.done, .failed, .rolledBack, .broken].contains(self) }
    }

    /// How far it went, from 0 to 1, over its steps (a build counts as the download).
    public var progress: Double {
        let order: [State] = [.preparing, .pulling, .starting, .checking, .done]
        let step = state == .building ? .pulling : state
        guard let at = order.firstIndex(of: step) else { return isFinal ? 1 : 0 }
        return Double(at) / Double(order.count - 1)
    }

    public var succeeded: Bool { isFinal && state == .done }

    /// The job of this part (`kind`, `name`).
    public func isFor(_ part: ServerAdd) -> Bool { kind == part.kind.rawValue && name == part.name }
}

/// `GET /server/bricks`: what may be added here, and the last job.
public struct ServerParts: Codable, Hashable, Sendable {
    /// `supervisor` where root's supervisor answers; `manual`, `not_docker`, `one_click` or
    /// `unreachable` otherwise.
    public var mode: String
    public var available: Bool
    public var items: [Item]
    public var job: ServerJob?
    public var busy: Bool
    /// On a server that does not run in Docker: it is done by hand.
    public var manual: String?

    public init(mode: String, available: Bool, items: [Item] = [], job: ServerJob? = nil, busy: Bool = false, manual: String? = nil) {
        self.mode = mode
        self.available = available
        self.items = items
        self.job = job
        self.busy = busy
        self.manual = manual
    }

    enum CodingKeys: String, CodingKey {
        case mode, available, items, job, busy, manual
    }

    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        mode = (try? container.decodeIfPresent(String.self, forKey: .mode)) ?? "unknown"
        available = (try? container.decodeIfPresent(Bool.self, forKey: .available)) ?? false
        // One item of a shape this app does not know is left out, never the list.
        let raw = (try? container.decodeIfPresent([Lenient<Item>].self, forKey: .items)) ?? []
        items = raw.compactMap(\.value)
        job = try? container.decodeIfPresent(ServerJob.self, forKey: .job)
        busy = (try? container.decodeIfPresent(Bool.self, forKey: .busy)) ?? false
        manual = try? container.decodeIfPresent(String.self, forKey: .manual)
    }

    /// As the hub answers it: `job` and `manual` say `null` when there is none.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(mode, forKey: .mode)
        try container.encode(available, forKey: .available)
        try container.encode(items, forKey: .items)
        try container.encode(job, forKey: .job)
        try container.encode(busy, forKey: .busy)
        try container.encode(manual, forKey: .manual)
    }

    public struct Item: Codable, Hashable, Sendable, Identifiable {
        public var part: ServerAdd
        public var on: Bool
        public var addable: Bool
        public var features: [String]

        public var id: String { "\(part.kind.rawValue).\(part.name)" }

        public init(part: ServerAdd, on: Bool, addable: Bool = true, features: [String] = []) {
            self.part = part
            self.on = on
            self.addable = addable
            self.features = features
        }

        enum CodingKeys: String, CodingKey { case on, addable, features }

        public init(from decoder: any Decoder) throws {
            part = try ServerAdd(from: decoder)
            let container = try decoder.container(keyedBy: CodingKeys.self)
            on = (try? container.decodeIfPresent(Bool.self, forKey: .on)) ?? false
            addable = (try? container.decodeIfPresent(Bool.self, forKey: .addable)) ?? true
            features = (try? container.decodeIfPresent([String].self, forKey: .features)) ?? []
        }

        public func encode(to encoder: any Encoder) throws {
            try part.encode(to: encoder)
            var container = encoder.container(keyedBy: CodingKeys.self)
            try container.encode(on, forKey: .on)
            try container.encode(addable, forKey: .addable)
            try container.encode(features, forKey: .features)
        }
    }

    /// Decodes a value, or keeps `nil` when it has another shape.
    struct Lenient<Value: Decodable>: Decodable {
        let value: Value?
        init(from decoder: any Decoder) throws { value = try? Value(from: decoder) }
    }
}

/// `POST /server/bricks`: one part of the list, once the owner confirmed in the app.
public struct ServerPartRequest: Codable, Hashable, Sendable {
    public var kind: String
    public var name: String
    public var on: Bool
    public var confirmed: Bool

    public init(_ part: ServerAdd, on: Bool = true) {
        self.kind = part.kind.rawValue
        self.name = part.name
        self.on = on
        self.confirmed = true
    }
}

/// The supervisor's answer to a part asked for (`202`): the job it started.
public struct ServerJobAnswer: Codable, Hashable, Sendable {
    public var job: ServerJob?

    public init(job: ServerJob?) {
        self.job = job
    }

    enum CodingKeys: String, CodingKey { case job }

    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        job = try? container.decodeIfPresent(ServerJob.self, forKey: .job)
    }
}
