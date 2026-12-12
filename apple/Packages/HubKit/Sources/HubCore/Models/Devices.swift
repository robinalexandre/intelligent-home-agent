import Foundation

// Pairing and devices (docs/hub-api.md §2) and push registration (§11.1).

public enum DeviceKind: String, LenientEnum, CaseIterable {
    case app
    case uploader
    case unknown

    public static let unknownValue = DeviceKind.unknown
}

public enum DevicePlatform: String, LenientEnum, CaseIterable {
    case ios
    case macos
    case windows
    case linux
    case unknown

    public static let unknownValue = DevicePlatform.unknown
}

public enum PushEnvironment: String, LenientEnum, CaseIterable {
    case sandbox
    case production
    case unknown

    public static let unknownValue = PushEnvironment.unknown
}

public struct Device: Codable, Hashable, Sendable, Identifiable {
    public struct Push: Codable, Hashable, Sendable {
        public var registered: Bool
        public var environment: PushEnvironment?

        public init(registered: Bool = false, environment: PushEnvironment? = nil) {
            self.registered = registered
            self.environment = environment
        }
    }

    public var id: String
    public var name: String
    public var kind: DeviceKind
    public var platform: DevicePlatform
    /// The computer's sync name (`mac`, `windows`); `nil` on an iPhone.
    public var machine: String?
    public var appVersion: String?
    public var createdAt: Date
    public var lastSeenAt: Date?
    public var revokedAt: Date?
    /// The device that minted the code this one paired with, or `agent` (the assistant, the
    /// pairing tool).
    public var pairedBy: String?
    public var push: Push
    public var isMe: Bool

    public init(
        id: String, name: String, kind: DeviceKind = .app, platform: DevicePlatform, machine: String? = nil,
        appVersion: String? = nil, createdAt: Date, lastSeenAt: Date? = nil, revokedAt: Date? = nil,
        pairedBy: String? = nil, push: Push = Push(), isMe: Bool = false
    ) {
        self.pairedBy = pairedBy
        self.id = id
        self.name = name
        self.kind = kind
        self.platform = platform
        self.machine = machine
        self.appVersion = appVersion
        self.createdAt = createdAt
        self.lastSeenAt = lastSeenAt
        self.revokedAt = revokedAt
        self.push = push
        self.isMe = isMe
    }

    enum CodingKeys: String, CodingKey {
        case id, name, kind, platform, machine, push
        case appVersion = "app_version"
        case createdAt = "created_at"
        case lastSeenAt = "last_seen_at"
        case revokedAt = "revoked_at"
        case pairedBy = "paired_by"
        case isMe = "is_me"
    }

    public var isRevoked: Bool { revokedAt != nil }
}

/// `GET /devices`
public struct DevicesResponse: Codable, Hashable, Sendable {
    public var devices: [Device]

    public init(devices: [Device] = []) {
        self.devices = devices
    }
}

/// `GET /devices/me`, `PATCH /devices/me`, `PUT /devices/me/push`
public struct DeviceResponse: Codable, Hashable, Sendable {
    public var device: Device
    /// `PUT /devices/me/push` on a hub that pushes through the relay (§19): its relay id.
    public var relayHub: String?

    public init(device: Device, relayHub: String? = nil) {
        self.device = device
        self.relayHub = relayHub
    }

    enum CodingKeys: String, CodingKey {
        case device
        case relayHub = "relay_hub"
    }
}

/// `POST /pairing-codes`
public struct PairingCodeRequest: Codable, Hashable, Sendable {
    public var kind: DeviceKind
    public var name: String?

    public init(kind: DeviceKind = .app, name: String? = nil) {
        self.kind = kind
        self.name = name
    }
}

public struct PairingCode: Codable, Hashable, Sendable {
    public var code: String
    public var expiresAt: Date
    /// `hub://pair?host=<host>&code=<code>`, for a QR code or a link.
    public var pairURL: String

    public init(code: String, expiresAt: Date, pairURL: String) {
        self.code = code
        self.expiresAt = expiresAt
        self.pairURL = pairURL
    }

    enum CodingKeys: String, CodingKey {
        case code
        case expiresAt = "expires_at"
        case pairURL = "pair_url"
    }
}

/// `POST /devices/pair`
public struct PairRequest: Codable, Hashable, Sendable {
    public var code: String
    public var name: String
    public var platform: DevicePlatform
    public var machine: String?
    public var appVersion: String?

    public init(code: String, name: String, platform: DevicePlatform, machine: String? = nil, appVersion: String? = nil) {
        self.code = code
        self.name = name
        self.platform = platform
        self.machine = machine
        self.appVersion = appVersion
    }

    enum CodingKeys: String, CodingKey {
        case code, name, platform, machine
        case appVersion = "app_version"
    }
}

public struct PairResponse: Codable, Hashable, Sendable {
    public var device: Device
    /// `hub_<43 url-safe characters>`, shown once: it goes straight to the Keychain.
    public var token: String

    public init(device: Device, token: String) {
        self.device = device
        self.token = token
    }
}

/// A field of a partial update: left as it is, cleared (`null`), or set.
public enum FieldChange<Value: Hashable & Sendable>: Hashable, Sendable {
    case keep
    case clear
    case set(Value)
}

/// `PATCH /devices/me`: only the fields set are sent; `machine` can also be cleared.
public struct DeviceUpdate: Encodable, Hashable, Sendable {
    public var name: String?
    public var machine: FieldChange<String>
    public var appVersion: String?

    public init(name: String? = nil, machine: FieldChange<String> = .keep, appVersion: String? = nil) {
        self.name = name
        self.machine = machine
        self.appVersion = appVersion
    }

    enum CodingKeys: String, CodingKey {
        case name, machine
        case appVersion = "app_version"
    }

    public func encode(to encoder: any Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encodeIfPresent(name, forKey: .name)
        switch machine {
        case .keep: break
        case .clear: try c.encodeNil(forKey: .machine)
        case .set(let value): try c.encode(value, forKey: .machine)
        }
        try c.encodeIfPresent(appVersion, forKey: .appVersion)
    }
}

/// The notification categories a device subscribes to (§11.1).
public enum PushCategory: String, Codable, CaseIterable, Sendable {
    case prAttention = "pr_attention"
    case prComment = "pr_comment"
    case prReady = "pr_ready"
    case prFinal = "pr_final"
    case reviewRequested = "review_requested"
    case runFailed = "run_failed"
    /// A GitHub deployment waits for the user's review (§7.5).
    case deployWaiting = "deploy_waiting"
    case issueUpdated = "issue_updated"
    case handoffNew = "handoff_new"
    case handoffNeedsYou = "handoff_needs_you"
    case handoffDone = "handoff_done"
    case reminderDue = "reminder_due"
    case mealEstimated = "meal_estimated"
    /// The assistant wrote in the app's chat while no app had it open (§20.7).
    case chatReply = "chat_reply"
    /// Actions wait for the user's go in the app's chat (§20.7).
    case chatProposal = "chat_proposal"

    /// On by default, except the meal estimates (§11.1's example).
    public var isOnByDefault: Bool { self != .mealEstimated }
}

/// What the app badge counts. Only ever sent, never read back: no lenient fallback.
public enum BadgeCount: String, Codable, CaseIterable, Sendable {
    case pro
    case all
    case none
}

/// `PUT /devices/me/push`
public struct PushRegistration: Encodable, Hashable, Sendable {
    public var apnsToken: String
    public var environment: PushEnvironment
    public var bundleID: String
    public var locale: String
    public var categories: [PushCategory: Bool]
    public var hideWorkTitles: Bool
    public var badge: BadgeCount

    public init(
        apnsToken: String, environment: PushEnvironment, bundleID: String = "org.example.lineup",
        locale: String = "fr-FR",
        categories: [PushCategory: Bool] = Dictionary(uniqueKeysWithValues: PushCategory.allCases.map { ($0, $0.isOnByDefault) }),
        hideWorkTitles: Bool = true, badge: BadgeCount = .pro
    ) {
        self.apnsToken = apnsToken
        self.environment = environment
        self.bundleID = bundleID
        self.locale = locale
        self.categories = categories
        self.hideWorkTitles = hideWorkTitles
        self.badge = badge
    }

    enum CodingKeys: String, CodingKey {
        case environment, locale, categories, badge
        case apnsToken = "apns_token"
        case bundleID = "bundle_id"
        case hideWorkTitles = "hide_work_titles"
    }

    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(apnsToken, forKey: .apnsToken)
        try container.encode(environment, forKey: .environment)
        try container.encode(bundleID, forKey: .bundleID)
        try container.encode(locale, forKey: .locale)
        let byName = Dictionary(uniqueKeysWithValues: categories.map { ($0.key.rawValue, $0.value) })
        try container.encode(byName, forKey: .categories)
        try container.encode(hideWorkTitles, forKey: .hideWorkTitles)
        try container.encode(badge, forKey: .badge)
    }
}

/// What a push is about (§11.3), its `aps.category` and `hub.kind`.
public enum PushKind: String, LenientEnum, CaseIterable {
    case prAttention = "pr.attention"
    case prComment = "pr.comment"
    case prReady = "pr.ready"
    case prFinal = "pr.final"
    case reviewRequested = "review.requested"
    case runFailed = "run.failed"
    /// A GitHub deployment waits for the user's review; its url is `hub://deployment/<id>`.
    case deployWaiting = "deploy.waiting"
    case issueUpdated = "issue.updated"
    case handoffNew = "handoff.new"
    case handoffNeedsYou = "handoff.needs_you"
    case handoffDone = "handoff.done"
    case reminderDue = "reminder.due"
    case mealEstimated = "meal.estimated"
    case chatReply = "chat.reply"
    case chatProposal = "chat.proposal"
    case unknown

    public static let unknownValue = PushKind.unknown

    /// A push about the app's chat, which opens `hub://chat`.
    public var isChat: Bool { self == .chatReply || self == .chatProposal }

    /// The registration category that turns this kind on or off.
    public var category: PushCategory? {
        PushCategory(rawValue: rawValue.replacingOccurrences(of: ".", with: "_"))
    }

    /// The resource a tap opens.
    public var attentionKind: AttentionKind {
        switch self {
        case .prAttention, .prComment, .prReady, .prFinal: .pr
        case .reviewRequested: .review
        case .runFailed, .deployWaiting: .build
        case .issueUpdated: .issue
        case .handoffNew, .handoffNeedsYou, .handoffDone: .handoff
        case .reminderDue: .reminder
        case .mealEstimated, .chatReply, .chatProposal, .unknown: .unknown
        }
    }
}

/// The `hub` object of an alert push (§11.2). A push whose text the hub withholds (a Pro item,
/// a device that hides titles) carries the notification's id alone, `{"n": …}`: the
/// Notification Service Extension and a tap read the rest with `GET /notifications/{n}`.
public struct PushPayload: Codable, Hashable, Sendable {
    /// The notification's id, `n_…`.
    public var notificationID: String
    /// `.unknown` on a withheld push until its text is read.
    public var kind: PushKind
    public var id: String?
    /// `.pro` on a withheld push until its text is read.
    public var space: Space
    /// `hub://pr/<id>`…
    public var url: String?
    /// The push named neither its kind nor its space.
    public var withheld: Bool

    public init(
        notificationID: String, kind: PushKind, id: String? = nil, space: Space, url: String? = nil,
        withheld: Bool = false
    ) {
        self.notificationID = notificationID
        self.kind = kind
        self.id = id
        self.space = space
        self.url = url
        self.withheld = withheld
    }

    enum CodingKeys: String, CodingKey {
        case kind, id, space, url
        case notificationID = "n"
    }

    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        let kind = try container.decodeIfPresent(PushKind.self, forKey: .kind)
        let space = try container.decodeIfPresent(Space.self, forKey: .space)
        self.init(
            notificationID: try container.decode(String.self, forKey: .notificationID),
            kind: kind ?? .unknown,
            id: try container.decodeIfPresent(String.self, forKey: .id),
            space: space ?? .pro,
            url: try container.decodeIfPresent(String.self, forKey: .url),
            withheld: kind == nil && space == nil)
    }

    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(notificationID, forKey: .notificationID)
        if !withheld {
            try container.encode(kind, forKey: .kind)
            try container.encode(space, forKey: .space)
        }
        try container.encodeIfPresent(id, forKey: .id)
        try container.encodeIfPresent(url, forKey: .url)
    }

    public var isWork: Bool { id == nil }

    /// The `hub` object of a notification's `userInfo`; `nil` for another app's push.
    public init?(userInfo: [AnyHashable: Any]) {
        guard let found = try? Self.hubObject(userInfo, as: PushPayload.self) else { return nil }
        self = found
    }

    static func hubObject<T: Decodable>(_ userInfo: [AnyHashable: Any], as type: T.Type) throws -> T? {
        guard let hub = userInfo["hub"], JSONSerialization.isValidJSONObject(hub) else { return nil }
        return try HubJSON.decode(type, from: JSONSerialization.data(withJSONObject: hub))
    }
}

/// The `hub` object of a silent push: the lists to fetch again and the notifications to
/// remove, read or handled on another device.
public struct SilentRefresh: Codable, Hashable, Sendable {
    /// `dev`, `reminders`, `handoffs`, `meals`…
    public var changed: [String]
    /// Notification ids, `n_…`.
    public var cleared: [String]

    public init(changed: [String] = [], cleared: [String] = []) {
        self.changed = changed
        self.cleared = cleared
    }

    public init?(userInfo: [AnyHashable: Any]) {
        guard let found = try? PushPayload.hubObject(userInfo, as: SilentRefresh.self) else { return nil }
        self = found
    }
}

/// A whole alert push as APNs delivers it, for the tests and the Notification Service
/// Extension's previews.
public struct AlertPush: Codable, Hashable, Sendable {
    public struct APS: Codable, Hashable, Sendable {
        public struct Alert: Codable, Hashable, Sendable {
            public var title: String
            public var subtitle: String?
            public var body: String?

            public init(title: String, subtitle: String? = nil, body: String? = nil) {
                self.title = title
                self.subtitle = subtitle
                self.body = body
            }
        }

        public var alert: Alert
        /// Absent on a withheld push (see `PushPayload`).
        public var category: PushKind?
        public var threadID: String?
        public var interruptionLevel: String?
        /// 1 on an Azure DevOps push the extension may rewrite.
        public var mutableContent: Int?
        public var badge: Int?
        public var sound: String?

        public init(
            alert: Alert, category: PushKind?, threadID: String? = nil, interruptionLevel: String? = nil,
            mutableContent: Int? = nil, badge: Int? = nil, sound: String? = nil
        ) {
            self.alert = alert
            self.category = category
            self.threadID = threadID
            self.interruptionLevel = interruptionLevel
            self.mutableContent = mutableContent
            self.badge = badge
            self.sound = sound
        }

        enum CodingKeys: String, CodingKey {
            case alert, category, badge, sound
            case threadID = "thread-id"
            case interruptionLevel = "interruption-level"
            case mutableContent = "mutable-content"
        }
    }

    public var aps: APS
    public var hub: PushPayload

    public init(aps: APS, hub: PushPayload) {
        self.aps = aps
        self.hub = hub
    }
}

/// A whole silent push: `{"aps": {"content-available": 1}, "hub": SilentRefresh}`.
public struct SilentPush: Codable, Hashable, Sendable {
    public struct APS: Codable, Hashable, Sendable {
        public var contentAvailable: Int

        public init(contentAvailable: Int = 1) {
            self.contentAvailable = contentAvailable
        }

        enum CodingKeys: String, CodingKey {
            case contentAvailable = "content-available"
        }
    }

    public var aps: APS
    public var hub: SilentRefresh

    public init(aps: APS = APS(), hub: SilentRefresh) {
        self.aps = aps
        self.hub = hub
    }
}

/// `GET /notifications/{n}`: the real text of an Azure DevOps notification, for the Notification
/// Service Extension.
public struct NotificationText: Codable, Hashable, Sendable {
    public var title: String
    public var subtitle: String
    public var body: String
    public var kind: PushKind
    public var id: String
    public var space: Space

    public init(title: String, subtitle: String = "", body: String = "", kind: PushKind, id: String, space: Space = .pro) {
        self.title = title
        self.subtitle = subtitle
        self.body = body
        self.kind = kind
        self.id = id
        self.space = space
    }
}
