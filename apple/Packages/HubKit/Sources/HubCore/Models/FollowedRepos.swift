import Foundation

// Followed repositories (docs/hub-api.md §29): which repositories the dev activity follows, on
// which provider, for what. Every answer is read leniently: an unknown value falls back, a
// field of the wrong shape is left out, and one entry that does not decode is dropped alone.
// A token is only ever sent, never read back: an account says `has_token` and nothing more.

/// The Git hosts a hub follows repositories on. One this build does not know is `unknown`,
/// and the app shows none of those.
public enum DevProviderKind: String, LenientEnum, CaseIterable {
    case github
    case gitlab
    case ado
    case unknown

    public static let unknownValue = DevProviderKind.unknown

    public static var known: [DevProviderKind] { [.github, .gitlab, .ado] }
}

/// How the hub reads an account: a device sign-in, a token typed once, the computers that reach
/// it (Azure DevOps through pr-watch), or the server's own `GITHUB_TOKEN`.
public enum DevAccountAuth: String, LenientEnum, CaseIterable {
    case device
    case token
    case computers
    case server
    case unknown

    public static let unknownValue = DevAccountAuth.unknown
}

/// Why the hub cannot read an account now: the host refused the token, or the sign-in ended.
public enum DevAccountProblem: String, LenientEnum, CaseIterable {
    case tokenRefused = "token_refused"
    case signedOut = "signed_out"
    case unknown

    public static let unknownValue = DevAccountProblem.unknown
}

/// What a followed repository is followed for.
public enum FollowKind: String, LenientEnum, CaseIterable {
    case prs
    case ci
    case issues
    case security
    case jobs
    case unknown

    public static let unknownValue = FollowKind.unknown

    public static var known: [FollowKind] { [.prs, .ci, .issues, .security, .jobs] }
}

/// Where a device sign-in stands, polled every `interval` seconds while `pending`.
public enum DeviceSignInState: String, LenientEnum, CaseIterable {
    case pending
    case done
    case expired
    case denied
    case none
    case unknown

    public static let unknownValue = DeviceSignInState.unknown

    /// Nothing more will come of this sign-in: stop polling.
    public var isFinal: Bool { self != .pending }
}

/// A provider the hub can follow repositories on, and what it offers there.
public struct DevProvider: Codable, Hashable, Sendable, Identifiable {
    public var kind: DevProviderKind
    public var label: String
    public var defaultHost: String
    /// The server has an OAuth application for `defaultHost`: the user signs in on the host.
    public var deviceFlow: Bool
    /// Every host the server has an OAuth application for (a self-managed GitLab among them).
    public var oauthHosts: [String]
    /// Azure DevOps: an account is an organization.
    public var needsOrg: Bool
    /// May be followed through the computers' pr-watch, with no token on the server.
    public var viaComputers: Bool
    /// GitHub: the server's own token may be used.
    public var serverToken: Bool
    /// What a repository there may be followed for.
    public var follows: [FollowKind]
    public var readScopes: [String]
    public var writeScopes: [String]
    /// Where the user makes a token, and which scopes it needs for reading and for actions.
    public var tokenURL: String?
    public var tokenRead: String?
    public var tokenWrite: String?

    public var id: String { kind.rawValue }

    public init(
        kind: DevProviderKind, label: String, defaultHost: String, deviceFlow: Bool = false, oauthHosts: [String] = [],
        needsOrg: Bool = false, viaComputers: Bool = false, serverToken: Bool = false,
        follows: [FollowKind] = [.prs, .ci, .issues], readScopes: [String] = [], writeScopes: [String] = [],
        tokenURL: String? = nil, tokenRead: String? = nil, tokenWrite: String? = nil
    ) {
        self.kind = kind
        self.label = label
        self.defaultHost = defaultHost
        self.deviceFlow = deviceFlow
        self.oauthHosts = oauthHosts
        self.needsOrg = needsOrg
        self.viaComputers = viaComputers
        self.serverToken = serverToken
        self.follows = follows
        self.readScopes = readScopes
        self.writeScopes = writeScopes
        self.tokenURL = tokenURL
        self.tokenRead = tokenRead
        self.tokenWrite = tokenWrite
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        kind = c.lenient(DevProviderKind.self, .kind) ?? .unknown
        label = c.lenient(String.self, .label) ?? kind.rawValue
        defaultHost = c.lenient(String.self, .defaultHost) ?? ""
        deviceFlow = c.lenient(Bool.self, .deviceFlow) ?? false
        oauthHosts = c.lenientList(String.self, .oauthHosts)
        needsOrg = c.lenient(Bool.self, .needsOrg) ?? false
        viaComputers = c.lenient(Bool.self, .viaComputers) ?? false
        serverToken = c.lenient(Bool.self, .serverToken) ?? false
        follows = c.lenientList(FollowKind.self, .follows)
        readScopes = c.lenientList(String.self, .readScopes)
        writeScopes = c.lenientList(String.self, .writeScopes)
        tokenURL = c.lenient(String.self, .tokenURL)
        tokenRead = c.lenient(String.self, .tokenRead)
        tokenWrite = c.lenient(String.self, .tokenWrite)
    }

    /// Whether a sign-in on the host is possible there: an OAuth application for that host, or
    /// for the default one when no host is given.
    public func signsIn(on host: String?) -> Bool {
        let host = host?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() ?? ""
        if host.isEmpty || host == defaultHost.lowercased() { return deviceFlow || oauthHosts.contains(defaultHost) }
        return oauthHosts.contains { $0.lowercased() == host }
    }

    /// What a repository there may be followed for, in the app's order, unknown ones left out.
    public var followKinds: [FollowKind] {
        FollowKind.known.filter(follows.contains)
    }

    enum CodingKeys: String, CodingKey {
        case kind, label, follows
        case defaultHost = "default_host"
        case deviceFlow = "device_flow"
        case oauthHosts = "oauth_hosts"
        case needsOrg = "needs_org"
        case viaComputers = "via_computers"
        case serverToken = "server_token"
        case readScopes = "read_scopes"
        case writeScopes = "write_scopes"
        case tokenURL = "token_url"
        case tokenRead = "token_read"
        case tokenWrite = "token_write"
    }
}

/// An account the hub reads a provider with. It never holds a token: `hasToken` says one is kept.
public struct DevAccount: Codable, Hashable, Sendable, Identifiable {
    public var id: String
    public var provider: DevProviderKind
    public var host: String
    /// Azure DevOps: the organization.
    public var org: String?
    public var label: String
    public var auth: DevAccountAuth
    public var login: String?
    public var hasToken: Bool
    /// A device sign-in waits for the user on the host.
    public var signingIn: Bool
    /// The hub may act on the host for this account (approve, merge, rerun): off by default.
    public var write: Bool
    /// `write` is on but the sign-in lacks its scopes: sign in again to allow actions.
    public var writeNeedsSignIn: Bool
    /// Nothing of the account is asked or shown; its repositories are kept.
    public var paused: Bool
    /// Every repository the account reaches is followed, except those listed with their own choice.
    public var everything: Bool
    public var scopes: [String]
    public var followed: Int
    public var error: DevAccountProblem?
    public var added: Date?
    /// A self-managed host inside the user's home or office network, which the hub may reach
    /// only when told so.
    public var localNetwork: Bool
    public var port: Int

    public init(
        id: String, provider: DevProviderKind, host: String, org: String? = nil, label: String, auth: DevAccountAuth = .device,
        login: String? = nil, hasToken: Bool = false, signingIn: Bool = false, write: Bool = false,
        writeNeedsSignIn: Bool = false, paused: Bool = false, everything: Bool = false, scopes: [String] = [],
        followed: Int = 0, error: DevAccountProblem? = nil, added: Date? = nil, localNetwork: Bool = false, port: Int = 443
    ) {
        self.localNetwork = localNetwork
        self.port = port
        self.id = id
        self.provider = provider
        self.host = host
        self.org = org
        self.label = label
        self.auth = auth
        self.login = login
        self.hasToken = hasToken
        self.signingIn = signingIn
        self.write = write
        self.writeNeedsSignIn = writeNeedsSignIn
        self.paused = paused
        self.everything = everything
        self.scopes = scopes
        self.followed = followed
        self.error = error
        self.added = added
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        provider = c.lenient(DevProviderKind.self, .provider) ?? .unknown
        host = c.lenient(String.self, .host) ?? ""
        org = c.lenient(String.self, .org)
        label = c.lenient(String.self, .label) ?? provider.rawValue
        auth = c.lenient(DevAccountAuth.self, .auth) ?? .unknown
        login = c.lenient(String.self, .login)
        hasToken = c.lenient(Bool.self, .hasToken) ?? false
        signingIn = c.lenient(Bool.self, .signingIn) ?? false
        write = c.lenient(Bool.self, .write) ?? false
        writeNeedsSignIn = c.lenient(Bool.self, .writeNeedsSignIn) ?? false
        paused = c.lenient(Bool.self, .paused) ?? false
        everything = c.lenient(Bool.self, .everything) ?? false
        scopes = c.lenientList(String.self, .scopes)
        followed = c.lenient(Int.self, .followed) ?? 0
        error = c.lenient(DevAccountProblem.self, .error)
        added = c.lenient(Date.self, .added)
        localNetwork = c.lenient(Bool.self, .localNetwork) ?? false
        port = c.lenient(Int.self, .port).flatMap { (1...65_535).contains($0) ? $0 : nil } ?? 443
    }

    /// Read through the computers: no list of repositories to pick from, paths are typed.
    public var isThroughComputers: Bool { auth == .computers }

    /// The user must sign in again (or give a new token) before the hub reads anything.
    public var needsSignIn: Bool { error == .signedOut || error == .tokenRefused }

    enum CodingKeys: String, CodingKey {
        case id, provider, host, org, label, auth, login, write, paused, everything, scopes, followed, error, added, port
        case hasToken = "has_token"
        case signingIn = "signing_in"
        case writeNeedsSignIn = "write_needs_sign_in"
        case localNetwork = "local_network"
    }
}

extension DevAccount {
    /// A host the user typed (GitHub Enterprise, a self-managed GitLab), not the provider's own.
    public func isCustomHost(of provider: DevProvider?) -> Bool {
        guard let provider, provider.kind != .ado else { return false }
        return host.lowercased() != provider.defaultHost.lowercased()
    }
}

/// A device sign-in under way: the code the user types on the host's page. The device code
/// itself stays on the hub.
public struct DeviceSignIn: Codable, Hashable, Sendable {
    public var userCode: String
    public var verificationURI: String
    /// The page with the code filled in, when the host gives one.
    public var verificationURIComplete: String?
    /// Seconds between two polls.
    public var interval: Int
    public var expiresIn: Int

    public init(userCode: String, verificationURI: String, verificationURIComplete: String? = nil, interval: Int = 5, expiresIn: Int = 900) {
        self.userCode = userCode
        self.verificationURI = verificationURI
        self.verificationURIComplete = verificationURIComplete
        self.interval = interval
        self.expiresIn = expiresIn
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        userCode = try c.decode(String.self, forKey: .userCode)
        verificationURI = c.lenient(String.self, .verificationURI) ?? ""
        verificationURIComplete = c.lenient(String.self, .verificationURIComplete)
        interval = max(c.lenient(Int.self, .interval) ?? 5, 1)
        expiresIn = c.lenient(Int.self, .expiresIn) ?? 900
    }

    /// The page to open: the one with the code filled in when there is one.
    public var pageURL: URL? {
        [verificationURIComplete, verificationURI].compactMap { $0 }.compactMap(URL.init(string:))
            .first { $0.scheme?.lowercased() == "https" }
    }

    enum CodingKeys: String, CodingKey {
        case interval
        case userCode = "user_code"
        case verificationURI = "verification_uri"
        case verificationURIComplete = "verification_uri_complete"
        case expiresIn = "expires_in"
    }
}

/// What a followed repository is followed for.
public struct RepoFollow: Codable, Hashable, Sendable {
    public var prs: Bool
    public var ci: Bool
    public var issues: Bool
    public var security: Bool
    public var jobs: Bool

    /// What a repository added without a choice follows.
    public static let standard = RepoFollow(prs: true, ci: true, issues: true)
    public static let nothing = RepoFollow(prs: false, ci: false, issues: false)

    public init(prs: Bool = true, ci: Bool = true, issues: Bool = true, security: Bool = false, jobs: Bool = false) {
        self.prs = prs
        self.ci = ci
        self.issues = issues
        self.security = security
        self.jobs = jobs
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        prs = c.lenient(Bool.self, .prs) ?? true
        ci = c.lenient(Bool.self, .ci) ?? true
        issues = c.lenient(Bool.self, .issues) ?? true
        security = c.lenient(Bool.self, .security) ?? false
        jobs = c.lenient(Bool.self, .jobs) ?? false
    }

    public subscript(kind: FollowKind) -> Bool {
        get {
            switch kind {
            case .prs: prs
            case .ci: ci
            case .issues: issues
            case .security: security
            case .jobs: jobs
            case .unknown: false
            }
        }
        set {
            switch kind {
            case .prs: prs = newValue
            case .ci: ci = newValue
            case .issues: issues = newValue
            case .security: security = newValue
            case .jobs: jobs = newValue
            case .unknown: break
            }
        }
    }

    /// The kinds turned on, among those given.
    public func on(among kinds: [FollowKind]) -> [FollowKind] { kinds.filter { self[$0] } }

    enum CodingKeys: String, CodingKey {
        case prs, ci, issues, security, jobs
    }
}

/// A repository the hub follows.
public struct FollowedRepo: Codable, Hashable, Sendable, Identifiable {
    public var id: String
    /// The account's id.
    public var account: String
    public var provider: DevProviderKind
    /// `owner/name` on GitHub, the full path on GitLab, `org/project/repository` on Azure DevOps.
    public var path: String
    public var name: String
    public var url: String
    public var follow: RepoFollow
    /// Also true while its account is paused.
    public var paused: Bool
    public var added: Date?

    public init(
        id: String, account: String, provider: DevProviderKind, path: String, name: String? = nil, url: String = "",
        follow: RepoFollow = .standard, paused: Bool = false, added: Date? = nil
    ) {
        self.id = id
        self.account = account
        self.provider = provider
        self.path = path
        self.name = name ?? path.split(separator: "/").last.map(String.init) ?? path
        self.url = url
        self.follow = follow
        self.paused = paused
        self.added = added
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        account = c.lenient(String.self, .account) ?? ""
        provider = c.lenient(DevProviderKind.self, .provider) ?? .unknown
        path = try c.decode(String.self, forKey: .path)
        name = c.lenient(String.self, .name) ?? path
        url = c.lenient(String.self, .url) ?? ""
        follow = c.lenient(RepoFollow.self, .follow) ?? .standard
        paused = c.lenient(Bool.self, .paused) ?? false
        added = c.lenient(Date.self, .added)
    }

    enum CodingKeys: String, CodingKey {
        case id, account, provider, path, name, url, follow, paused, added
    }
}

/// A repository an account reaches, and the followed one it is, if any.
public struct ProviderRepo: Codable, Hashable, Sendable, Identifiable {
    public var path: String
    public var name: String
    public var url: String
    public var isPrivate: Bool
    public var description: String?
    public var archived: Bool
    public var pushedAt: Date?
    public var followed: FollowedRepo?

    public var id: String { path }

    public init(
        path: String, name: String? = nil, url: String = "", isPrivate: Bool = false, description: String? = nil,
        archived: Bool = false, pushedAt: Date? = nil, followed: FollowedRepo? = nil
    ) {
        self.path = path
        self.name = name ?? path.split(separator: "/").last.map(String.init) ?? path
        self.url = url
        self.isPrivate = isPrivate
        self.description = description
        self.archived = archived
        self.pushedAt = pushedAt
        self.followed = followed
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        path = try c.decode(String.self, forKey: .path)
        name = c.lenient(String.self, .name) ?? path
        url = c.lenient(String.self, .url) ?? ""
        isPrivate = c.lenient(Bool.self, .isPrivate) ?? false
        description = c.lenient(String.self, .description)
        archived = c.lenient(Bool.self, .archived) ?? false
        pushedAt = c.lenient(Date.self, .pushedAt)
        followed = c.lenient(FollowedRepo.self, .followed)
    }

    enum CodingKeys: String, CodingKey {
        case path, name, url, description, archived, followed
        case isPrivate = "private"
        case pushedAt = "pushed_at"
    }
}

// MARK: Answers

/// `GET /dev/accounts`: the providers, those planned, and the accounts.
public struct DevAccountsPage: Codable, Hashable, Sendable {
    public var providers: [DevProvider]
    /// Providers planned (`bitbucket`, `gitea`): not shown.
    public var later: [String]
    public var accounts: [DevAccount]

    public init(providers: [DevProvider] = [], later: [String] = [], accounts: [DevAccount] = []) {
        self.providers = providers
        self.later = later
        self.accounts = accounts
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        providers = c.lenientList(DevProvider.self, .providers)
        later = c.lenientList(String.self, .later)
        accounts = c.lenientList(DevAccount.self, .accounts)
    }

    /// The providers this build knows, in the hub's order.
    public var knownProviders: [DevProvider] { providers.filter { $0.kind != .unknown } }

    /// The accounts of a provider this build knows.
    public var knownAccounts: [DevAccount] { accounts.filter { $0.provider != .unknown } }

    public func provider(_ kind: DevProviderKind) -> DevProvider? { providers.first { $0.kind == kind } }

    enum CodingKeys: String, CodingKey {
        case providers, later, accounts
    }
}

/// `POST /dev/accounts`: the account, and the sign-in when it started one.
public struct DevAccountCreated: Codable, Hashable, Sendable {
    public var account: DevAccount
    public var device: DeviceSignIn?

    public init(account: DevAccount, device: DeviceSignIn? = nil) {
        self.account = account
        self.device = device
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        account = try c.decode(DevAccount.self, forKey: .account)
        device = c.lenient(DeviceSignIn.self, .device)
    }

    enum CodingKeys: String, CodingKey {
        case account, device
    }
}

/// `PUT /dev/accounts/{id}`.
public struct DevAccountResponse: Codable, Hashable, Sendable {
    public var account: DevAccount

    public init(account: DevAccount) { self.account = account }
}

/// `POST /dev/accounts/{id}/device`: a new sign-in.
public struct DeviceSignInStarted: Codable, Hashable, Sendable {
    public var device: DeviceSignIn
    public var account: DevAccount

    public init(device: DeviceSignIn, account: DevAccount) {
        self.device = device
        self.account = account
    }
}

/// `POST /dev/accounts/{id}/device/poll`.
public struct DeviceSignInPoll: Codable, Hashable, Sendable {
    public var state: DeviceSignInState
    public var account: DevAccount

    public init(state: DeviceSignInState, account: DevAccount) {
        self.state = state
        self.account = account
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        state = c.lenient(DeviceSignInState.self, .state) ?? .unknown
        account = try c.decode(DevAccount.self, forKey: .account)
    }

    enum CodingKeys: String, CodingKey {
        case state, account
    }
}

/// `GET /dev/accounts/{id}/repos?q=`: what the account reaches, 300 at most.
public struct ProviderReposPage: Codable, Hashable, Sendable {
    public var repos: [ProviderRepo]
    public var account: DevAccount

    public init(repos: [ProviderRepo] = [], account: DevAccount) {
        self.repos = repos
        self.account = account
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        repos = c.lenientList(ProviderRepo.self, .repos)
        account = try c.decode(DevAccount.self, forKey: .account)
    }

    enum CodingKeys: String, CodingKey {
        case repos, account
    }
}

/// `GET /dev/repos`.
public struct FollowedReposPage: Codable, Hashable, Sendable {
    public var repos: [FollowedRepo]
    public var accounts: [DevAccount]

    public init(repos: [FollowedRepo] = [], accounts: [DevAccount] = []) {
        self.repos = repos
        self.accounts = accounts
    }

    public init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        repos = c.lenientList(FollowedRepo.self, .repos)
        accounts = c.lenientList(DevAccount.self, .accounts)
    }

    enum CodingKeys: String, CodingKey {
        case repos, accounts
    }
}

/// `PUT /dev/repos` and `PUT /dev/repos/{id}`.
public struct FollowedRepoResponse: Codable, Hashable, Sendable {
    public var repo: FollowedRepo

    public init(repo: FollowedRepo) { self.repo = repo }
}

// MARK: Requests

/// `POST /dev/accounts`. The token, when there is one, is sent once and never kept here:
/// its description never shows it.
public struct NewDevAccount: Codable, Hashable, Sendable, CustomStringConvertible, CustomDebugStringConvertible {
    public var provider: DevProviderKind
    public var host: String?
    public var org: String?
    public var auth: DevAccountAuth?
    public var token: String?
    public var write: Bool?
    public var everything: Bool?
    /// Only for a host the user typed; the server refuses a private address without it.
    public var localNetwork: Bool?
    public var port: Int?

    public init(
        provider: DevProviderKind, host: String? = nil, org: String? = nil, auth: DevAccountAuth? = nil, token: String? = nil,
        write: Bool? = nil, everything: Bool? = nil, localNetwork: Bool? = nil, port: Int? = nil
    ) {
        self.provider = provider
        self.host = host
        self.org = org
        self.auth = auth
        self.token = token
        self.write = write
        self.everything = everything
        self.localNetwork = localNetwork
        self.port = port
    }

    public var description: String {
        "NewDevAccount(\(provider.rawValue), host: \(host ?? "-"), port: \(port.map(String.init) ?? "-"), org: \(org ?? "-"), auth: \(auth?.rawValue ?? "-"), local network: \(localNetwork.map(String.init) ?? "-"), token: \(token == nil ? "none" : "hidden"))"
    }

    public var debugDescription: String { description }

    enum CodingKeys: String, CodingKey {
        case provider, host, org, auth, token, write, everything, port
        case localNetwork = "local_network"
    }
}

/// `PUT /dev/accounts/{id}`: only what changes. A new token is checked with the host first.
public struct DevAccountUpdate: Codable, Hashable, Sendable, CustomStringConvertible, CustomDebugStringConvertible {
    public var paused: Bool?
    public var write: Bool?
    public var everything: Bool?
    public var token: String?
    public var localNetwork: Bool?

    public init(paused: Bool? = nil, write: Bool? = nil, everything: Bool? = nil, token: String? = nil, localNetwork: Bool? = nil) {
        self.paused = paused
        self.write = write
        self.everything = everything
        self.token = token
        self.localNetwork = localNetwork
    }

    public var description: String {
        "DevAccountUpdate(paused: \(paused.map(String.init) ?? "-"), write: \(write.map(String.init) ?? "-"), everything: \(everything.map(String.init) ?? "-"), local network: \(localNetwork.map(String.init) ?? "-"), token: \(token == nil ? "none" : "hidden"))"
    }

    public var debugDescription: String { description }

    enum CodingKeys: String, CodingKey {
        case paused, write, everything, token
        case localNetwork = "local_network"
    }
}

/// `POST /dev/accounts/{id}/device`: with `write`, the sign-in asks the write scopes too.
public struct DeviceSignInRequest: Codable, Hashable, Sendable {
    public var write: Bool?

    public init(write: Bool? = nil) { self.write = write }
}

/// `PUT /dev/repos`: follows a repository, or changes the one already followed.
public struct FollowRepoRequest: Codable, Hashable, Sendable {
    public var account: String
    public var path: String
    public var url: String?
    public var follow: RepoFollow?
    public var paused: Bool?

    public init(account: String, path: String, url: String? = nil, follow: RepoFollow? = nil, paused: Bool? = nil) {
        self.account = account
        self.path = path
        self.url = url
        self.follow = follow
        self.paused = paused
    }
}

/// `PUT /dev/repos/{id}`.
public struct FollowedRepoUpdate: Codable, Hashable, Sendable {
    public var follow: RepoFollow?
    public var paused: Bool?

    public init(follow: RepoFollow? = nil, paused: Bool? = nil) {
        self.follow = follow
        self.paused = paused
    }
}

extension HubAbout {
    /// The followed repositories' routes exist on this hub (docs/compat.md, level 4) and the dev
    /// activity is on there. A hub that lists no features is taken as serving it.
    public var followsRepositories: Bool {
        level >= 4 && (features.map { $0.contains(HubFeature.dev.rawValue) } ?? true)
    }
}

// MARK: Lenient reading

/// One entry of a list that may not decode: dropped alone rather than failing the answer.
private struct Lossy<Value: Decodable>: Decodable {
    let value: Value?

    init(from decoder: any Decoder) throws {
        value = try? Value(from: decoder)
    }
}

extension KeyedDecodingContainer {
    /// The value, or nil when it is absent, null or of another shape.
    fileprivate func lenient<T: Decodable>(_ type: T.Type, _ key: Key) -> T? {
        (try? decodeIfPresent(type, forKey: key)) ?? nil
    }

    /// The entries that decode; an absent list or one of another shape is empty.
    fileprivate func lenientList<T: Decodable>(_ type: T.Type, _ key: Key) -> [T] {
        ((try? decodeIfPresent([Lossy<T>].self, forKey: key)) ?? nil)?.compactMap(\.value) ?? []
    }
}
