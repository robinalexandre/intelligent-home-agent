import Foundation

// The Accounts screen (docs/hub-api.md §28): every personal account the assistant reads, its
// services (mail, calendar, contacts) and the sign-ins that add one. Secrets only ever go to the
// hub, in a request body: nothing here decodes a password or a token.

/// The provider an account is at. A provider added later reads as `unknown`, shown by its name.
public enum AccountProviderID: String, LenientEnum, CaseIterable {
    case icloud, google, microsoft, fastmail, hostinger, ovh, other, unknown

    public static let unknownValue = AccountProviderID.unknown
}

/// How an account signs in: an app password, or the provider's own sign-in page.
public enum AccountAuth: String, LenientEnum, CaseIterable {
    case password, oauth, unknown

    public static let unknownValue = AccountAuth.unknown
}

/// What an account can offer the assistant.
public enum AccountService: String, LenientEnum, CaseIterable {
    case mail, calendar, contacts, unknown

    public static let unknownValue = AccountService.unknown
}

/// Read only, or read and write (drafts, flags and filing for mail; new events for a calendar).
/// An unknown value reads as `read`, the safer of the two.
public enum AccountAccess: String, LenientEnum, CaseIterable {
    case read, write

    public static let unknownValue = AccountAccess.read
}

public enum AccountStatus: String, LenientEnum, CaseIterable {
    case ok, paused, error, unknown
    case needsSignIn = "needs_sign_in"

    public static let unknownValue = AccountStatus.unknown
}

/// `server`: set in the hub's `.env`, its login kept there.
public enum AccountSource: String, LenientEnum, CaseIterable {
    case app, server, unknown

    public static let unknownValue = AccountSource.unknown
}

public enum AccountOAuthKind: String, LenientEnum, CaseIterable {
    case pkce, unknown
    case deviceCode = "device_code"

    public static let unknownValue = AccountOAuthKind.unknown
}

/// A mail server's address, preset by the provider or typed for "other".
public struct AccountHost: Codable, Hashable, Sendable {
    public var host: String
    public var port: Int?

    public init(host: String, port: Int? = nil) {
        self.host = host
        self.port = port
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        host = try c.decodeIfPresent(String.self, forKey: .host) ?? ""
        port = try? c.decodeIfPresent(Int.self, forKey: .port)
    }

    enum CodingKeys: String, CodingKey {
        case host, port
    }
}

/// What the Apple app needs to open Google's sign-in itself (PKCE, no secret).
public struct AccountOAuthApp: Codable, Hashable, Sendable {
    public var clientID: String
    public var authorizeURL: URL?
    public var redirectURI: String
    /// `base`, `mail`, `calendar_read`, `calendar_write`: space-separated scopes.
    public var scopes: [String: String]

    public init(clientID: String, authorizeURL: URL?, redirectURI: String, scopes: [String: String]) {
        self.clientID = clientID
        self.authorizeURL = authorizeURL
        self.redirectURI = redirectURI
        self.scopes = scopes
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        clientID = try c.decodeIfPresent(String.self, forKey: .clientID) ?? ""
        authorizeURL = url(try? c.decodeIfPresent(String.self, forKey: .authorizeURL))
        redirectURI = try c.decodeIfPresent(String.self, forKey: .redirectURI) ?? ""
        scopes = (try? c.decodeIfPresent([String: String].self, forKey: .scopes)) ?? [:]
    }

    public func encode(to encoder: any Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encode(clientID, forKey: .clientID)
        try c.encodeIfPresent(authorizeURL?.absoluteString, forKey: .authorizeURL)
        try c.encode(redirectURI, forKey: .redirectURI)
        try c.encode(scopes, forKey: .scopes)
    }

    /// The redirect URI's scheme, which `ASWebAuthenticationSession` waits for.
    public var callbackScheme: String? {
        URL(string: redirectURI)?.scheme ?? redirectURI.split(separator: ":").first.map(String.init)
    }

    enum CodingKeys: String, CodingKey {
        case scopes
        case clientID = "client_id"
        case authorizeURL = "authorize_url"
        case redirectURI = "redirect_uri"
    }
}

public struct AccountOAuth: Codable, Hashable, Sendable {
    public var kind: AccountOAuthKind
    /// Google with `GOOGLE_IOS_CLIENT_ID` on the hub; nil otherwise.
    public var app: AccountOAuthApp?
    /// The web app's sign-in works on this hub.
    public var web: Bool

    public init(kind: AccountOAuthKind, app: AccountOAuthApp? = nil, web: Bool = false) {
        self.kind = kind
        self.app = app
        self.web = web
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        kind = try c.decodeIfPresent(AccountOAuthKind.self, forKey: .kind) ?? .unknown
        app = try? c.decodeIfPresent(AccountOAuthApp.self, forKey: .app)
        web = (try? c.decodeIfPresent(Bool.self, forKey: .web)) ?? false
    }

    enum CodingKeys: String, CodingKey {
        case kind, app, web
    }
}

/// One provider an account may be added at, as this hub can sign in to it.
public struct AccountProvider: Codable, Hashable, Identifiable, Sendable {
    public var id: AccountProviderID
    /// The raw id, kept for a provider this build does not know.
    public var rawID: String
    public var name: String
    public var auth: [AccountAuth]
    public var services: [AccountService]
    /// With a password, when that offers fewer services than the sign-in (Google: mail only).
    public var passwordServices: [AccountService]?
    /// With the sign-in, when narrower (Google: the calendar; Gmail stays on an app password).
    public var oauthServices: [AccountService]?
    public var helpURL: URL?
    /// What the password form asks for: `imap`, `smtp`, `caldav_url`, `carddav_url`.
    public var fields: [String]
    public var imap: AccountHost?
    public var smtp: AccountHost?
    public var oauth: AccountOAuth?

    public init(
        id: AccountProviderID, name: String, auth: [AccountAuth], services: [AccountService],
        passwordServices: [AccountService]? = nil, oauthServices: [AccountService]? = nil, helpURL: URL? = nil, fields: [String] = [],
        imap: AccountHost? = nil, smtp: AccountHost? = nil, oauth: AccountOAuth? = nil
    ) {
        self.id = id
        self.rawID = id.rawValue
        self.name = name
        self.auth = auth
        self.services = services
        self.passwordServices = passwordServices
        self.oauthServices = oauthServices
        self.helpURL = helpURL
        self.fields = fields
        self.imap = imap
        self.smtp = smtp
        self.oauth = oauth
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        rawID = try c.decodeIfPresent(String.self, forKey: .id) ?? ""
        id = AccountProviderID(rawValue: rawID) ?? .unknown
        name = try c.decodeIfPresent(String.self, forKey: .name) ?? rawID
        auth = ((try? c.decodeIfPresent([AccountAuth].self, forKey: .auth)) ?? []).filter { $0 != .unknown }
        services = ((try? c.decodeIfPresent([AccountService].self, forKey: .services)) ?? []).filter { $0 != .unknown }
        passwordServices = (try? c.decodeIfPresent([AccountService].self, forKey: .passwordServices))?.filter { $0 != .unknown }
        oauthServices = (try? c.decodeIfPresent([AccountService].self, forKey: .oauthServices))?.filter { $0 != .unknown }
        helpURL = url(try? c.decodeIfPresent(String.self, forKey: .helpURL))
        fields = (try? c.decodeIfPresent([String].self, forKey: .fields)) ?? []
        imap = try? c.decodeIfPresent(AccountHost.self, forKey: .imap)
        smtp = try? c.decodeIfPresent(AccountHost.self, forKey: .smtp)
        oauth = try? c.decodeIfPresent(AccountOAuth.self, forKey: .oauth)
    }

    public func encode(to encoder: any Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encode(rawID, forKey: .id)
        try c.encode(name, forKey: .name)
        try c.encode(auth, forKey: .auth)
        try c.encode(services, forKey: .services)
        try c.encodeIfPresent(passwordServices, forKey: .passwordServices)
        try c.encodeIfPresent(oauthServices, forKey: .oauthServices)
        try c.encodeIfPresent(helpURL?.absoluteString, forKey: .helpURL)
        try c.encode(fields, forKey: .fields)
        try c.encodeIfPresent(imap, forKey: .imap)
        try c.encodeIfPresent(smtp, forKey: .smtp)
        try c.encodeIfPresent(oauth, forKey: .oauth)
    }

    /// Something this app can sign in with: a password form, Google's page or Microsoft's code.
    public var canSignIn: Bool { takesPassword || signsInWithGoogle || signsInWithCode }
    public var takesPassword: Bool { auth.contains(.password) }
    /// Google's page, opened by this app with the hub's iOS client id.
    public var signsInWithGoogle: Bool { auth.contains(.oauth) && oauth?.kind == .pkce && oauth?.app != nil }
    /// Microsoft's device code: a code typed on the provider's page, the hub waiting for it.
    public var signsInWithCode: Bool { auth.contains(.oauth) && oauth?.kind == .deviceCode }

    /// What a password account of this provider can offer.
    public var servicesWithPassword: [AccountService] { passwordServices ?? services }
    /// What a signed-in account of this provider can offer; a hub that does not say keeps
    /// Gmail's mail out, as every hub does unless its own Google client opts in.
    public var servicesWithSignIn: [AccountService] {
        oauthServices ?? services.filter { id != .google || $0 != .mail }
    }

    enum CodingKeys: String, CodingKey {
        case id, name, auth, services, fields, imap, smtp, oauth
        case passwordServices = "password_services"
        case oauthServices = "oauth_services"
        case helpURL = "help_url"
    }
}

// MARK: Services of an account

public struct AccountMail: Codable, Hashable, Sendable {
    public var on: Bool
    public var paused: Bool
    public var access: AccountAccess
    /// New mail as it arrives.
    public var realtime: Bool
    /// Sending a draft on the user's tap: this mailbox's switch, shown while the hub can send.
    public var send: Bool
    public var sendAvailable: Bool
    /// Why this mailbox can't send whatever its switch says (read only, no SMTP...).
    public var sendWhy: String?

    public init(on: Bool = true, paused: Bool = false, access: AccountAccess = .read, realtime: Bool = true, send: Bool = false, sendAvailable: Bool = false, sendWhy: String? = nil) {
        self.on = on
        self.paused = paused
        self.access = access
        self.realtime = realtime
        self.send = send
        self.sendAvailable = sendAvailable
        self.sendWhy = sendWhy
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        on = (try? c.decodeIfPresent(Bool.self, forKey: .on)) ?? false
        paused = (try? c.decodeIfPresent(Bool.self, forKey: .paused)) ?? false
        access = (try? c.decodeIfPresent(AccountAccess.self, forKey: .access)) ?? .read
        realtime = (try? c.decodeIfPresent(Bool.self, forKey: .realtime)) ?? true
        send = (try? c.decodeIfPresent(Bool.self, forKey: .send)) ?? false
        sendAvailable = (try? c.decodeIfPresent(Bool.self, forKey: .sendAvailable)) ?? false
        sendWhy = (try? c.decodeIfPresent(String.self, forKey: .sendWhy)).flatMap { $0.isEmpty ? nil : $0 }
    }

    enum CodingKeys: String, CodingKey {
        case on, paused, access, realtime, send
        case sendAvailable = "send_available"
        case sendWhy = "send_why"
    }
}

public struct AccountCalendar: Codable, Hashable, Identifiable, Sendable {
    public var id: String
    public var name: String
    /// `#rrggbb`, as the provider colours it.
    public var color: String?
    /// In the agenda.
    public var show: Bool
    /// New events may go there.
    public var write: Bool
    public var canWrite: Bool
    /// Where new events go, among every account's calendars.
    public var isDefault: Bool

    public init(id: String, name: String, color: String? = nil, show: Bool = true, write: Bool = false, canWrite: Bool = true, isDefault: Bool = false) {
        self.id = id
        self.name = name
        self.color = color
        self.show = show
        self.write = write
        self.canWrite = canWrite
        self.isDefault = isDefault
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        name = try c.decodeIfPresent(String.self, forKey: .name) ?? id
        color = try? c.decodeIfPresent(String.self, forKey: .color)
        show = (try? c.decodeIfPresent(Bool.self, forKey: .show)) ?? true
        write = (try? c.decodeIfPresent(Bool.self, forKey: .write)) ?? false
        canWrite = (try? c.decodeIfPresent(Bool.self, forKey: .canWrite)) ?? false
        isDefault = (try? c.decodeIfPresent(Bool.self, forKey: .isDefault)) ?? false
    }

    enum CodingKeys: String, CodingKey {
        case id, name, color, show, write
        case canWrite = "can_write"
        case isDefault = "default"
    }
}

public struct AccountCalendars: Codable, Hashable, Sendable {
    public var on: Bool
    public var paused: Bool
    public var access: AccountAccess
    public var calendars: [AccountCalendar]

    public init(on: Bool = true, paused: Bool = false, access: AccountAccess = .read, calendars: [AccountCalendar] = []) {
        self.on = on
        self.paused = paused
        self.access = access
        self.calendars = calendars
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        on = (try? c.decodeIfPresent(Bool.self, forKey: .on)) ?? false
        paused = (try? c.decodeIfPresent(Bool.self, forKey: .paused)) ?? false
        access = (try? c.decodeIfPresent(AccountAccess.self, forKey: .access)) ?? .read
        calendars = (try? c.decodeIfPresent([Lenient<AccountCalendar>].self, forKey: .calendars))?.compactMap(\.value) ?? []
    }

    enum CodingKeys: String, CodingKey {
        case on, paused, access, calendars
    }
}

public struct AccountContacts: Codable, Hashable, Sendable {
    public var on: Bool
    public var paused: Bool

    public init(on: Bool = true, paused: Bool = false) {
        self.on = on
        self.paused = paused
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        on = (try? c.decodeIfPresent(Bool.self, forKey: .on)) ?? false
        paused = (try? c.decodeIfPresent(Bool.self, forKey: .paused)) ?? false
    }

    enum CodingKeys: String, CodingKey {
        case on, paused
    }
}

/// `nil`: the provider does not offer that service.
public struct AccountServices: Codable, Hashable, Sendable {
    public var mail: AccountMail?
    public var calendar: AccountCalendars?
    public var contacts: AccountContacts?

    public init(mail: AccountMail? = nil, calendar: AccountCalendars? = nil, contacts: AccountContacts? = nil) {
        self.mail = mail
        self.calendar = calendar
        self.contacts = contacts
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        mail = try? c.decodeIfPresent(AccountMail.self, forKey: .mail)
        calendar = try? c.decodeIfPresent(AccountCalendars.self, forKey: .calendar)
        contacts = try? c.decodeIfPresent(AccountContacts.self, forKey: .contacts)
    }

    enum CodingKeys: String, CodingKey {
        case mail, calendar, contacts
    }
}

/// One account: one sign-in at one provider.
public struct Account: Codable, Hashable, Identifiable, Sendable {
    public var id: String
    public var provider: AccountProviderID
    /// The name the assistant uses for it.
    public var label: String
    public var address: String
    public var auth: AccountAuth
    public var source: AccountSource
    /// Nothing is called while paused.
    public var paused: Bool
    public var status: AccountStatus
    public var error: String?
    public var addedAt: Date?
    public var services: AccountServices

    public init(
        id: String, provider: AccountProviderID, label: String, address: String, auth: AccountAuth = .password,
        source: AccountSource = .app, paused: Bool = false, status: AccountStatus = .ok, error: String? = nil,
        addedAt: Date? = nil, services: AccountServices = AccountServices()
    ) {
        self.id = id
        self.provider = provider
        self.label = label
        self.address = address
        self.auth = auth
        self.source = source
        self.paused = paused
        self.status = status
        self.error = error
        self.addedAt = addedAt
        self.services = services
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        provider = (try? c.decodeIfPresent(AccountProviderID.self, forKey: .provider)) ?? .unknown
        address = (try? c.decodeIfPresent(String.self, forKey: .address)) ?? ""
        label = (try? c.decodeIfPresent(String.self, forKey: .label)).flatMap { $0 } ?? address
        auth = (try? c.decodeIfPresent(AccountAuth.self, forKey: .auth)) ?? .unknown
        source = (try? c.decodeIfPresent(AccountSource.self, forKey: .source)) ?? .unknown
        paused = (try? c.decodeIfPresent(Bool.self, forKey: .paused)) ?? false
        status = (try? c.decodeIfPresent(AccountStatus.self, forKey: .status)) ?? (paused ? .paused : .unknown)
        error = try? c.decodeIfPresent(String.self, forKey: .error)
        addedAt = try? c.decodeIfPresent(Date.self, forKey: .addedAt)
        services = (try? c.decodeIfPresent(AccountServices.self, forKey: .services)) ?? AccountServices()
    }

    /// The services the provider offers on this account, in the screen's order.
    public var offered: [AccountService] {
        var found: [AccountService] = []
        if services.mail != nil { found.append(.mail) }
        if services.calendar != nil { found.append(.calendar) }
        if services.contacts != nil { found.append(.contacts) }
        return found
    }

    /// Ticked and not paused, the account itself not paused.
    public func runs(_ service: AccountService) -> Bool {
        guard !paused else { return false }
        switch service {
        case .mail: return services.mail.map { $0.on && !$0.paused } ?? false
        case .calendar: return services.calendar.map { $0.on && !$0.paused } ?? false
        case .contacts: return services.contacts.map { $0.on && !$0.paused } ?? false
        case .unknown: return false
        }
    }

    enum CodingKeys: String, CodingKey {
        case id, provider, label, address, auth, source, paused, status, error, services
        case addedAt = "added_at"
    }
}

/// `GET /accounts`.
public struct AccountsPage: Codable, Hashable, Sendable {
    public var providers: [AccountProvider]
    public var accounts: [Account]

    public init(providers: [AccountProvider] = [], accounts: [Account] = []) {
        self.providers = providers
        self.accounts = accounts
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        providers = (try? c.decodeIfPresent([Lenient<AccountProvider>].self, forKey: .providers))?.compactMap(\.value) ?? []
        accounts = (try? c.decodeIfPresent([Lenient<Account>].self, forKey: .accounts))?.compactMap(\.value) ?? []
    }

    enum CodingKeys: String, CodingKey {
        case providers, accounts
    }
}

public struct AccountResponse: Codable, Hashable, Sendable {
    public var account: Account

    public init(account: Account) {
        self.account = account
    }
}

// MARK: Sign-ins

public enum SignInFlowStatus: String, LenientEnum, CaseIterable {
    case waiting, done, expired, declined, failed, unknown

    public static let unknownValue = SignInFlowStatus.unknown

    /// Nothing more will come of it: stop reading it.
    public var isOver: Bool { self != .waiting }
}

/// A sign-in the hub follows: Google's from the web app, Microsoft's device code.
public struct SignInFlow: Codable, Hashable, Identifiable, Sendable {
    public var id: String
    public var provider: AccountProviderID
    public var status: SignInFlowStatus
    public var expiresAt: Date?
    public var authorizeURL: URL?
    public var userCode: String?
    public var verificationURI: URL?
    /// Seconds between two reads worth making.
    public var interval: Int
    public var account: Account?
    public var error: String?

    public init(
        id: String, provider: AccountProviderID, status: SignInFlowStatus = .waiting, expiresAt: Date? = nil,
        authorizeURL: URL? = nil, userCode: String? = nil, verificationURI: URL? = nil, interval: Int = 5,
        account: Account? = nil, error: String? = nil
    ) {
        self.id = id
        self.provider = provider
        self.status = status
        self.expiresAt = expiresAt
        self.authorizeURL = authorizeURL
        self.userCode = userCode
        self.verificationURI = verificationURI
        self.interval = interval
        self.account = account
        self.error = error
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        provider = (try? c.decodeIfPresent(AccountProviderID.self, forKey: .provider)) ?? .unknown
        status = (try? c.decodeIfPresent(SignInFlowStatus.self, forKey: .status)) ?? .unknown
        expiresAt = try? c.decodeIfPresent(Date.self, forKey: .expiresAt)
        authorizeURL = url(try? c.decodeIfPresent(String.self, forKey: .authorizeURL))
        userCode = try? c.decodeIfPresent(String.self, forKey: .userCode)
        verificationURI = url(try? c.decodeIfPresent(String.self, forKey: .verificationURI))
        interval = max(1, (try? c.decodeIfPresent(Int.self, forKey: .interval)).flatMap { $0 } ?? 5)
        account = try? c.decodeIfPresent(Account.self, forKey: .account)
        error = try? c.decodeIfPresent(String.self, forKey: .error)
    }

    public func encode(to encoder: any Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encode(id, forKey: .id)
        try c.encode(provider, forKey: .provider)
        try c.encode(status, forKey: .status)
        try c.encodeIfPresent(expiresAt, forKey: .expiresAt)
        try c.encodeIfPresent(authorizeURL?.absoluteString, forKey: .authorizeURL)
        try c.encodeIfPresent(userCode, forKey: .userCode)
        try c.encodeIfPresent(verificationURI?.absoluteString, forKey: .verificationURI)
        try c.encode(interval, forKey: .interval)
        try c.encodeIfPresent(account, forKey: .account)
        try c.encodeIfPresent(error, forKey: .error)
    }

    enum CodingKeys: String, CodingKey {
        case id, provider, status, interval, account, error
        case expiresAt = "expires_at"
        case authorizeURL = "authorize_url"
        case userCode = "user_code"
        case verificationURI = "verification_uri"
    }
}

public struct SignInFlowResponse: Codable, Hashable, Sendable {
    public var flow: SignInFlow

    public init(flow: SignInFlow) {
        self.flow = flow
    }
}

// MARK: Requests

/// One service ticked before a sign-in.
public struct AccountServiceChoice: Codable, Hashable, Sendable {
    public var on: Bool
    public var access: AccountAccess?

    public init(on: Bool, access: AccountAccess? = nil) {
        self.on = on
        self.access = access
    }
}

/// What to use from the account, chosen before the sign-in.
public struct AccountChoices: Codable, Hashable, Sendable {
    public var mail: AccountServiceChoice?
    public var calendar: AccountServiceChoice?
    public var contacts: AccountServiceChoice?

    public init(mail: AccountServiceChoice? = nil, calendar: AccountServiceChoice? = nil, contacts: AccountServiceChoice? = nil) {
        self.mail = mail
        self.calendar = calendar
        self.contacts = contacts
    }

    public var isEmpty: Bool {
        mail?.on != true && calendar?.on != true && contacts?.on != true
    }
}

/// `POST /accounts`: an account signed in with a password. The password is sent once.
public struct PasswordAccountForm: Codable, Hashable, Sendable {
    public var provider: String
    public var address: String
    public var password: String
    public var username: String?
    public var label: String?
    public var imap: AccountHost?
    public var smtp: AccountHost?
    public var caldavURL: String?
    public var carddavURL: String?
    public var services: AccountChoices

    public init(
        provider: String, address: String, password: String, username: String? = nil, label: String? = nil,
        imap: AccountHost? = nil, smtp: AccountHost? = nil, caldavURL: String? = nil, carddavURL: String? = nil,
        services: AccountChoices
    ) {
        self.provider = provider
        self.address = address
        self.password = password
        self.username = username
        self.label = label
        self.imap = imap
        self.smtp = smtp
        self.caldavURL = caldavURL
        self.carddavURL = carddavURL
        self.services = services
    }

    enum CodingKeys: String, CodingKey {
        case provider, address, password, username, label, imap, smtp, services
        case caldavURL = "caldav_url"
        case carddavURL = "carddav_url"
    }
}

/// `POST /accounts/oauth/google/app`: what Google gave back, exchanged by the hub.
public struct GoogleAppSignIn: Codable, Hashable, Sendable {
    public var code: String
    public var codeVerifier: String
    public var redirectURI: String
    public var services: AccountChoices

    public init(code: String, codeVerifier: String, redirectURI: String, services: AccountChoices) {
        self.code = code
        self.codeVerifier = codeVerifier
        self.redirectURI = redirectURI
        self.services = services
    }

    enum CodingKeys: String, CodingKey {
        case code, services
        case codeVerifier = "code_verifier"
        case redirectURI = "redirect_uri"
    }
}

/// `POST /accounts/oauth/google/web` and `/microsoft`.
public struct SignInFlowStart: Codable, Hashable, Sendable {
    public var services: AccountChoices

    public init(services: AccountChoices) {
        self.services = services
    }
}

public struct AccountMailChange: Codable, Hashable, Sendable {
    public var on: Bool?
    public var paused: Bool?
    public var access: AccountAccess?
    public var realtime: Bool?
    public var send: Bool?

    public init(on: Bool? = nil, paused: Bool? = nil, access: AccountAccess? = nil, realtime: Bool? = nil, send: Bool? = nil) {
        self.on = on
        self.paused = paused
        self.access = access
        self.realtime = realtime
        self.send = send
    }
}

public struct AccountCalendarPick: Codable, Hashable, Sendable {
    public var id: String
    public var show: Bool?
    public var write: Bool?
    public var isDefault: Bool?

    public init(id: String, show: Bool? = nil, write: Bool? = nil, isDefault: Bool? = nil) {
        self.id = id
        self.show = show
        self.write = write
        self.isDefault = isDefault
    }

    enum CodingKeys: String, CodingKey {
        case id, show, write
        case isDefault = "default"
    }
}

public struct AccountCalendarChange: Codable, Hashable, Sendable {
    public var on: Bool?
    public var paused: Bool?
    public var access: AccountAccess?
    public var calendars: [AccountCalendarPick]?

    public init(on: Bool? = nil, paused: Bool? = nil, access: AccountAccess? = nil, calendars: [AccountCalendarPick]? = nil) {
        self.on = on
        self.paused = paused
        self.access = access
        self.calendars = calendars
    }
}

public struct AccountContactsChange: Codable, Hashable, Sendable {
    public var on: Bool?
    public var paused: Bool?

    public init(on: Bool? = nil, paused: Bool? = nil) {
        self.on = on
        self.paused = paused
    }
}

public struct AccountServiceChanges: Codable, Hashable, Sendable {
    public var mail: AccountMailChange?
    public var calendar: AccountCalendarChange?
    public var contacts: AccountContactsChange?

    public init(mail: AccountMailChange? = nil, calendar: AccountCalendarChange? = nil, contacts: AccountContactsChange? = nil) {
        self.mail = mail
        self.calendar = calendar
        self.contacts = contacts
    }
}

/// `PATCH /accounts/{id}`: only what changes.
public struct AccountChanges: Codable, Hashable, Sendable {
    public var label: String?
    public var paused: Bool?
    public var services: AccountServiceChanges?

    public init(label: String? = nil, paused: Bool? = nil, services: AccountServiceChanges? = nil) {
        self.label = label
        self.paused = paused
        self.services = services
    }
}

/// A link of the answer; one that is not a URL is left out, never the whole answer.
private func url(_ text: String??) -> URL? {
    guard let text = text ?? nil, !text.isEmpty else { return nil }
    return URL(string: text)
}

/// One element of a list read alone: a malformed one is skipped, never the whole answer.
struct Lenient<Value: Decodable>: Decodable {
    let value: Value?

    init(from decoder: any Decoder) throws {
        value = try? Value(from: decoder)
    }
}
