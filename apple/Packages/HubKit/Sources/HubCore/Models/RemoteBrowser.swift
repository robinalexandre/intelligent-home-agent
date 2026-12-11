import Foundation

/// The login field focused in the remote browser's page, as `GET /browser/login-field` says
/// (hub-api.md, "Fill a login from the phone"). Read leniently: an older or newer hub never
/// costs the sheet its answer.
public struct LoginField: Codable, Hashable, Sendable {
    public enum Kind: String, LenientEnum {
        case username
        case password
        case unknown

        public static let unknownValue = Kind.unknown
    }

    /// `nil` when no login field has the focus.
    public var field: Kind?
    /// The page's top-level origin (`https://www.example.com`): what the fill is bound to.
    public var origin: String?
    /// Its registrable domain (`example.com`), what the user reads.
    public var site: String?
    /// The focus is inside a frame: the hub refuses to fill there.
    public var inFrame: Bool
    /// The server-side vaults on (`bitwarden`, `onepassword`), in the hub's order.
    public var vaults: [String]
    /// The page asks a two-factor code (absent from an older hub: false).
    public var code: Bool

    public init(field: Kind?, origin: String?, site: String?, inFrame: Bool = false, vaults: [String] = [], code: Bool = false) {
        self.field = field
        self.origin = origin
        self.site = site
        self.inFrame = inFrame
        self.vaults = vaults
        self.code = code
    }

    enum CodingKeys: String, CodingKey {
        case field, origin, site, vaults, code
        case inFrame = "in_frame"
    }

    public init(from decoder: any Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        field = try? values.decodeIfPresent(Kind.self, forKey: .field)
        origin = try? values.decodeIfPresent(String.self, forKey: .origin)
        site = try? values.decodeIfPresent(String.self, forKey: .site)
        inFrame = (try? values.decodeIfPresent(Bool.self, forKey: .inFrame)) ?? false
        vaults = (try? values.decodeIfPresent([String].self, forKey: .vaults)) ?? []
        code = (try? values.decodeIfPresent(Bool.self, forKey: .code)) ?? false
    }

    /// A field the sheet can fill: a known kind, in the page itself, on a web origin.
    public var canFill: Bool {
        guard let field, field != .unknown, !inFrame, let origin else { return false }
        return origin.hasPrefix("https://") || origin.hasPrefix("http://")
    }

    /// A code field the sheet can fill: the page asks a code, on a web origin, not in a frame.
    public var canEnterCode: Bool {
        guard code, !inFrame, let origin else { return false }
        return origin.hasPrefix("https://") || origin.hasPrefix("http://")
    }

    /// The site to show: the hub's, else the origin's host.
    public var shownSite: String {
        if let site, !site.isEmpty { return site }
        return origin.flatMap { URL(string: $0)?.host } ?? ""
    }
}

/// What the sheet sends once (`POST /browser/fill`): the origin the user was shown, and the
/// values AutoFill gave. Never kept: the sheet drops its copy as soon as the request is built.
public struct PasswordFill: Encodable, Sendable {
    public var origin: String
    public var username: String?
    public var password: String?
    /// `"chat"`: the chat's fill link, for the tab the assistant asked the login on.
    public var from: String?
    /// Send the login form once filled (the chat's fill: the user never sees the page).
    public var submit: Bool?
    /// A two-factor code, alone (never with a username or a password), its spaces taken out.
    public var code: String?

    public init(origin: String, username: String?, password: String?, fromChat: Bool = false, code: String? = nil) {
        self.origin = origin
        self.username = username.flatMap { $0.isEmpty ? nil : $0 }
        self.password = password.flatMap { $0.isEmpty ? nil : $0 }
        self.code = code.map { $0.replacingOccurrences(of: " ", with: "") }.flatMap { $0.isEmpty ? nil : $0 }
        if fromChat {
            from = "chat"
        }
        if fromChat || self.code != nil {
            submit = true
        }
    }

    /// At least one value, each on one line and at most `limit` characters (the hub's own rule);
    /// a code goes alone and is at most `codeLimit` long.
    public var isSendable: Bool {
        if let code {
            return username == nil && password == nil && code.count <= Self.codeLimit && !code.contains(where: \.isNewline)
        }
        let values = [username, password].compactMap { $0 }
        return !values.isEmpty && values.allSatisfy { $0.count <= Self.limit && !$0.contains(where: \.isNewline) }
    }

    public static let limit = 1024
    public static let codeLimit = 32

    /// No value ever shows in a log line or a debug print.
    public var description: String { "PasswordFill(origin: \(origin))" }
}

extension PasswordFill: CustomStringConvertible, CustomDebugStringConvertible, CustomReflectable {
    public var debugDescription: String { description }
    public var customMirror: Mirror { Mirror(self, children: ["origin": origin]) }
}

/// `POST /browser/vault-fill`: the vault on the server looks the login up; nothing reaches the phone.
public struct VaultFill: Codable, Hashable, Sendable {
    public var origin: String
    public var from: String?
    public var submit: Bool?

    public init(origin: String, fromChat: Bool = false) {
        self.origin = origin
        if fromChat {
            from = "chat"
            submit = true
        }
    }
}

/// What a fill answers: which fields were typed, and from which vault.
public struct FillAnswer: Codable, Hashable, Sendable {
    public var status: String
    public var filled: [String]
    public var vault: String?
    /// This hub can take a code once the password is in (absent from an older hub: false, and
    /// the app then never looks for a code).
    public var codeStep: Bool

    public init(status: String = "filled", filled: [String], vault: String? = nil, codeStep: Bool = false) {
        self.status = status
        self.filled = filled
        self.vault = vault
        self.codeStep = codeStep
    }

    public init(from decoder: any Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        status = (try? values.decodeIfPresent(String.self, forKey: .status)) ?? "filled"
        filled = (try? values.decodeIfPresent([String].self, forKey: .filled)) ?? []
        vault = try? values.decodeIfPresent(String.self, forKey: .vault)
        codeStep = (try? values.decodeIfPresent(Bool.self, forKey: .codeStep)) ?? false
    }

    enum CodingKeys: String, CodingKey {
        case status, filled, vault
        case codeStep = "code_step"
    }
}

/// `POST /browser/door`: a link that opens the remote browser's page once.
public struct BrowserDoorLink: Codable, Hashable, Sendable {
    public var link: String
    public var expiresIn: Int?

    public init(link: String, expiresIn: Int? = nil) {
        self.link = link
        self.expiresIn = expiresIn
    }

    enum CodingKeys: String, CodingKey {
        case link
        case expiresIn = "expires_in"
    }

    /// Only a web address opens in the browser screen.
    public var url: URL? {
        guard let url = URL(string: link), ["https", "http"].contains(url.scheme?.lowercased() ?? "") else { return nil }
        return url
    }
}

/// Why the hub refused a fill (the envelope's `code`), for a plain sentence.
public enum FillRefusal: String, Sendable, Hashable, CaseIterable {
    /// The page moved to another origin since the sheet opened: nothing was typed.
    case originChanged = "origin_changed"
    /// The focus is in a frame of the page.
    case inFrame = "in_frame"
    /// No login field has the focus.
    case noField = "no_field"
    /// The vault holds no login for this site.
    case noLogin = "no_login"
    /// The vault holds several logins for this site.
    case severalLogins = "several_logins"
    /// The page is not served over https: logins are never filled there.
    case insecure
    /// `403`: this device was paired with a code a browser made, so it never fills a login.
    case untrustedPairing = "untrusted_pairing"
    /// `403`: a browser's own device needs a passkey check first (never a native app's).
    case passkeyRequired = "passkey_required"
    /// `403`: a browser's own device with no passkey.
    case noPasskey = "no_passkey"

    /// The status the hub answers this refusal with.
    public var status: Int {
        switch self {
        case .untrustedPairing, .passkeyRequired, .noPasskey: 403
        default: 409
        }
    }
}

/// The vaults a hub may fill from, by their name in `vaults`.
public enum PasswordVault {
    /// The product's own name, which is the same in every language.
    public static func name(_ key: String) -> String {
        switch key {
        case "bitwarden": "Bitwarden"
        case "onepassword": "1Password"
        default: key
        }
    }

    /// The names a hub lists in `/about` and `GET /features` for them.
    public static let features = ["vault_bitwarden", "vault_onepassword"]
    /// Filling from the phone's own passwords.
    public static let fillFeature = "password_fill"
}
