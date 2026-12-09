import Foundation

/// A connector signed in from the app, as an item of the connectors' sheet says it
/// (`"signed_in"`, hub-api.md §2.10): who, since when, and whether the service revokes it. The
/// sign-in itself (its tokens) never leaves the server.
public struct ConnectorSignedIn: Codable, Hashable, Sendable {
    public static let key = "signed_in"

    public var account: String?
    /// ISO 8601, as the server wrote it.
    public var at: String?
    public var revocable: Bool

    public init(account: String? = nil, at: String? = nil, revocable: Bool = false) {
        self.account = account
        self.at = at
        self.revocable = revocable
    }

    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        let raw = try? container.decodeIfPresent(String.self, forKey: .account)
        account = raw.flatMap { $0.isEmpty ? nil : $0 }
        at = try? container.decodeIfPresent(String.self, forKey: .at)
        revocable = (try? container.decodeIfPresent(Bool.self, forKey: .revocable)) ?? false
    }

    /// An item's sign-in, `nil` when it has none (or the hub predates it).
    public init?(item: JSONValue) {
        guard case .object(let object) = item, let raw = object[Self.key], case .object = raw,
            let found = try? raw.decode(as: ConnectorSignedIn.self)
        else { return nil }
        self = found
    }
}

/// `POST /features/connectors/sign-in`: what the user typed, and where the service sends the
/// browser back.
public struct ConnectorSignInStart: Codable, Hashable, Sendable {
    public var name: String
    public var url: String
    public var label: String?
    public var scope: String?
    public var clientID: String?
    public var writes: String
    public var redirectURI: String

    public init(
        name: String, url: String, label: String? = nil, scope: String? = nil, clientID: String? = nil,
        writes: String = "off", redirectURI: String
    ) {
        func text(_ value: String?) -> String? {
            let trimmed = value?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
            return trimmed.isEmpty ? nil : trimmed
        }
        self.name = name.trimmingCharacters(in: .whitespacesAndNewlines)
        self.url = url.trimmingCharacters(in: .whitespacesAndNewlines)
        self.label = text(label)
        self.scope = text(scope)
        self.clientID = text(clientID)
        self.writes = writes
        self.redirectURI = redirectURI
    }

    enum CodingKeys: String, CodingKey {
        case name, url, label, scope, writes
        case clientID = "client_id"
        case redirectURI = "redirect_uri"
    }

    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(name, forKey: .name)
        try container.encode(url, forKey: .url)
        try container.encodeIfPresent(label, forKey: .label)
        try container.encodeIfPresent(scope, forKey: .scope)
        try container.encodeIfPresent(clientID, forKey: .clientID)
        try container.encode(writes, forKey: .writes)
        try container.encode(redirectURI, forKey: .redirectURI)
    }
}

/// A sign-in the server started: the login page to open, as it is.
public struct ConnectorSignInStarted: Codable, Hashable, Sendable {
    public var signIn: Started

    public init(signIn: Started) {
        self.signIn = signIn
    }

    enum CodingKeys: String, CodingKey {
        case signIn = "sign_in"
    }

    public struct Started: Codable, Hashable, Sendable {
        public var id: String
        public var authorizeURL: String
        public var redirectURI: String
        public var expiresAt: String?

        public init(id: String, authorizeURL: String, redirectURI: String, expiresAt: String? = nil) {
            self.id = id
            self.authorizeURL = authorizeURL
            self.redirectURI = redirectURI
            self.expiresAt = expiresAt
        }

        enum CodingKeys: String, CodingKey {
            case id
            case authorizeURL = "authorize_url"
            case redirectURI = "redirect_uri"
            case expiresAt = "expires_at"
        }
    }
}

/// `POST /features/connectors/sign-in/complete`: what the browser came back with, in the body.
public struct ConnectorSignInCompletion: Codable, Hashable, Sendable {
    public var state: String
    public var code: String?
    public var error: String?

    public init(state: String, code: String? = nil, error: String? = nil) {
        self.state = state
        self.code = code
        self.error = error
    }

    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(state, forKey: .state)
        try container.encodeIfPresent(code, forKey: .code)
        try container.encodeIfPresent(error, forKey: .error)
    }
}

/// How the sign-in ended, with the feature and its sheet as they stand.
public struct ConnectorSignInCompleted: Codable, Hashable, Sendable {
    public var signIn: Outcome
    public var feature: FeatureState
    public var settings: FeatureSheet

    public init(signIn: Outcome, feature: FeatureState, settings: FeatureSheet) {
        self.signIn = signIn
        self.feature = feature
        self.settings = settings
    }

    enum CodingKeys: String, CodingKey {
        case signIn = "sign_in"
        case feature, settings
    }

    public struct Outcome: Codable, Hashable, Sendable {
        public var status: Status
        public var name: String
        public var account: String?

        public init(status: Status, name: String, account: String? = nil) {
            self.status = status
            self.name = name
            self.account = account
        }
    }

    public enum Status: String, LenientEnum {
        case connected, declined, unknown
        public static let unknownValue = Status.unknown
    }
}

/// `DELETE /features/connectors/sign-in/{name}`: whether the service revoked it.
public struct ConnectorDisconnected: Codable, Hashable, Sendable {
    public var revoked: Bool
    public var feature: FeatureState
    public var settings: FeatureSheet

    public init(revoked: Bool, feature: FeatureState, settings: FeatureSheet) {
        self.revoked = revoked
        self.feature = feature
        self.settings = settings
    }
}
