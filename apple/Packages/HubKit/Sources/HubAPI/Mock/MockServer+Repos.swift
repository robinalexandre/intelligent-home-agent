import Foundation
import HubCore

/// A device sign-in waiting for the user: done once `pollsLeft` polls have come.
struct MockSignIn: Sendable {
    var pollsLeft: Int
    var write: Bool
}

extension MockDatabase {
    /// What each account reaches: the GitHub one from its fixture (without the `followed` the
    /// mock fills in on the way out), the GitLab one written here.
    static func seedProviderRepos(github: [ProviderRepo]) -> [String: [ProviderRepo]] {
        func unfollowed(_ repos: [ProviderRepo]) -> [ProviderRepo] {
            repos.map { repo in
                var copy = repo
                copy.followed = nil
                return copy
            }
        }
        let gitlab = [
            ProviderRepo(
                path: "acme/mobile/widgets", url: "https://gitlab.example.com/acme/mobile/widgets", isPrivate: true,
                description: "The widgets app for phones."),
            ProviderRepo(
                path: "acme/mobile/gears", url: "https://gitlab.example.com/acme/mobile/gears", isPrivate: true,
                description: "Gears for phones."),
            ProviderRepo(path: "sam/widgets-notes", url: "https://gitlab.example.com/sam/widgets-notes"),
        ]
        return ["github-github.com": unfollowed(github), "gitlab-gitlab.example.com": gitlab]
    }
}

extension MockServer {
    /// `/dev/accounts…` and `/dev/repos…` (§29). Tokens are checked and dropped: the mock keeps
    /// none, as the app never reads one back.
    func followedReposRoute(_ request: MockRequest, parts: [String]) throws(APIError) -> MockResponse {
        switch (request.method, Self.shape(parts, words: ["accounts", "device", "poll", "repos"])) {
        case ("GET", "accounts"):
            return .json(DevAccountsPage(providers: db.repoProviders, later: ["bitbucket", "gitea"], accounts: db.repoAccounts.map(account)))

        case ("POST", "accounts"):
            return try addAccount(request)

        case ("PUT", "accounts/*"):
            let index = try accountIndex(parts[1])
            let body = try request.decode([String: JSONValue].self)
            if let paused = try Self.flag(body, "paused") { db.repoAccounts[index].paused = paused }
            if let everything = try Self.flag(body, "everything") { db.repoAccounts[index].everything = everything }
            if let write = try Self.flag(body, "write") { db.repoAccounts[index].write = write }
            if let localNetwork = try Self.flag(body, "local_network") {
                let found = db.repoAccounts[index]
                let provider = db.repoProviders.first { $0.kind == found.provider }
                guard found.isCustomHost(of: provider) || !localNetwork else {
                    throw .invalid(field: "local_network", detail: "Only a server of your own can be on your local network.")
                }
                try checkReachable(found.host, localNetwork: localNetwork)
                db.repoAccounts[index].localNetwork = localNetwork
            }
            if let value = body["token"] {
                guard case .string(let token) = value else { throw .invalid(field: "token", detail: "token is required.") }
                try checkToken(token, provider: db.repoAccounts[index].provider)
                db.repoAccounts[index].hasToken = true
                db.repoAccounts[index].error = nil
                db.repoAccounts[index].login = db.repoAccounts[index].login ?? "sam"
            }
            return .json(DevAccountResponse(account: account(db.repoAccounts[index])))

        case ("DELETE", "accounts/*"):
            let id = parts[1]
            db.repoAccounts.removeAll { $0.id == id }
            db.followedRepos.removeAll { $0.account == id }
            db.signIns[id] = nil
            return .noContent

        case ("POST", "accounts/*/device"):
            let index = try accountIndex(parts[1])
            let body = (try? request.decode([String: JSONValue].self)) ?? [:]
            let write = try Self.flag(body, "write") ?? db.repoAccounts[index].write
            let device = try startSignIn(at: index, write: write)
            return .json(DeviceSignInStarted(device: device, account: account(db.repoAccounts[index])))

        case ("POST", "accounts/*/device/poll"):
            let index = try accountIndex(parts[1])
            let id = db.repoAccounts[index].id
            guard var flow = db.signIns[id] else {
                let state: DeviceSignInState = db.repoAccounts[index].hasToken ? .done : .none
                return .json(DeviceSignInPoll(state: state, account: account(db.repoAccounts[index])))
            }
            flow.pollsLeft -= 1
            guard flow.pollsLeft <= 0 else {
                db.signIns[id] = flow
                return .json(DeviceSignInPoll(state: .pending, account: account(db.repoAccounts[index])))
            }
            db.signIns[id] = nil
            let provider = db.repoProviders.first { $0.kind == db.repoAccounts[index].provider }
            db.repoAccounts[index].hasToken = true
            db.repoAccounts[index].signingIn = false
            db.repoAccounts[index].error = nil
            db.repoAccounts[index].login = "sam"
            db.repoAccounts[index].scopes = (provider?.readScopes ?? []) + (flow.write ? provider?.writeScopes ?? [] : [])
            return .json(DeviceSignInPoll(state: .done, account: account(db.repoAccounts[index])))

        case ("GET", "accounts/*/repos"):
            let index = try accountIndex(parts[1])
            let found = db.repoAccounts[index]
            if found.isThroughComputers { throw .hostUnreachable }
            if found.error == .signedOut || !found.hasToken {
                throw .server(status: 409, code: "signed_out", detail: "Sign in again to list the repositories.")
            }
            if found.error == .tokenRefused {
                throw .server(status: 409, code: "token_refused", detail: "The host refused the token.")
            }
            let words = (request.value("q") ?? "").lowercased().split(separator: " ").map(String.init)
            let reached = (db.providerRepos[found.id] ?? []).map { repo in
                var copy = repo
                copy.followed = db.followedRepos.first { $0.account == found.id && $0.path.lowercased() == repo.path.lowercased() }
                    .map(repoOut)
                return copy
            }
            let matching = reached.filter { repo in words.allSatisfy { repo.path.lowercased().contains($0) } }
            let rest = reached.filter { repo in !words.allSatisfy { repo.path.lowercased().contains($0) } }
            return .json(ProviderReposPage(repos: Array((matching + rest).prefix(300)), account: account(found)))

        case ("GET", "repos"):
            return .json(FollowedReposPage(repos: db.followedRepos.map(repoOut), accounts: db.repoAccounts.map(account)))

        case ("PUT", "repos"):
            let form = try request.decode(FollowRepoRequest.self)
            let owner = try accountIndex(form.account, field: "account")
            let path = form.path.trimmingCharacters(in: .whitespacesAndNewlines).trimmingCharacters(in: CharacterSet(charactersIn: "/"))
            guard path.contains("/"), path.count <= 300, !path.contains(" ") else {
                throw .invalid(field: "path", detail: "path is owner/name, or org/project/repository on Azure DevOps.")
            }
            if let index = db.followedRepos.firstIndex(where: { $0.account == form.account && $0.path.lowercased() == path.lowercased() }) {
                if let follow = form.follow { db.followedRepos[index].follow = follow }
                if let paused = form.paused { db.followedRepos[index].paused = paused }
                return .json(FollowedRepoResponse(repo: repoOut(db.followedRepos[index])))
            }
            let host = db.repoAccounts[owner].host
            let repo = FollowedRepo(
                id: "r_\(db.nextHex(10))", account: form.account, provider: db.repoAccounts[owner].provider, path: path,
                url: form.url ?? "https://\(host)/\(path)", follow: form.follow ?? .standard, paused: form.paused ?? false,
                added: db.clock.now)
            db.followedRepos.append(repo)
            return .json(FollowedRepoResponse(repo: repoOut(repo)), status: 201)

        case ("PUT", "repos/*"):
            guard let index = db.followedRepos.firstIndex(where: { $0.id == parts[1] }) else { throw .notFound }
            let update = try request.decode(FollowedRepoUpdate.self)
            if let follow = update.follow { db.followedRepos[index].follow = follow }
            if let paused = update.paused { db.followedRepos[index].paused = paused }
            return .json(FollowedRepoResponse(repo: repoOut(db.followedRepos[index])))

        case ("DELETE", "repos/*"):
            db.followedRepos.removeAll { $0.id == parts[1] }
            return .noContent

        default:
            throw .notFound
        }
    }

    private func addAccount(_ request: MockRequest) throws(APIError) -> MockResponse {
        let body = try request.decode([String: JSONValue].self)
        guard case .string(let raw) = body["provider"], let kind = DevProviderKind(rawValue: raw), kind != .unknown,
            let provider = db.repoProviders.first(where: { $0.kind == kind })
        else { throw .invalid(field: "provider", detail: "provider is one of github, gitlab, ado.") }
        let auth: DevAccountAuth
        if case .string(let value) = body["auth"] {
            guard let known = DevAccountAuth(rawValue: value), known != .unknown else {
                throw .invalid(field: "auth", detail: "auth is one of device, token, computers, server.")
            }
            auth = known
        } else {
            auth = provider.deviceFlow ? .device : .token
        }
        var host = provider.defaultHost
        if case .string(let value) = body["host"] {
            let cleaned = value.lowercased().replacing("https://", with: "").trimmingCharacters(in: CharacterSet(charactersIn: "/ "))
            if !cleaned.isEmpty { host = cleaned }
        }
        guard host.contains("."), !host.contains("/"), !host.contains(" ") else {
            throw .invalid(field: "host", detail: "host is a name such as git.example.com.")
        }
        let customHost = host != provider.defaultHost && kind != .ado
        let localNetwork = try Self.flag(body, "local_network") ?? false
        if localNetwork && !customHost {
            throw .invalid(field: "local_network", detail: "Only a server of your own can be on your local network.")
        }
        var port = 443
        switch body["port"] {
        case nil, .null?:
            break
        case .number(let value)? where customHost && (value == 443 || value == 8443):
            port = Int(value)
        default:
            throw .invalid(field: "port", detail: "Only ports 443 and 8443 are allowed, for a server of your own.")
        }
        try checkReachable(host, localNetwork: localNetwork)
        var org: String?
        if provider.needsOrg {
            guard case .string(let value) = body["org"], !value.trimmingCharacters(in: .whitespaces).isEmpty, !value.contains(" ") else {
                throw .invalid(field: "org", detail: "org is the organization's name.")
            }
            org = value.trimmingCharacters(in: .whitespaces)
        }
        switch auth {
        case .server where !(provider.serverToken && kind == .github && host == provider.defaultHost):
            throw .invalid(field: "auth", detail: "Only GitHub uses the server's own token.")
        case .computers where !provider.viaComputers:
            throw .invalid(field: "auth", detail: "\(provider.label) is not followed through your computers.")
        case .device where !provider.deviceFlow && provider.oauthHosts.isEmpty:
            throw .invalid(field: "auth", detail: "\(provider.label) has no device sign-in: use a token.")
        default:
            break
        }
        var token: String?
        if auth == .token {
            guard case .string(let value) = body["token"], !value.trimmingCharacters(in: .whitespaces).isEmpty else {
                throw .invalid(field: "token", detail: "token is required.")
            }
            try checkToken(value, provider: kind)
            token = value
        }
        let id = Self.accountID(kind, host: host, org: org)
        if db.repoAccounts.contains(where: { $0.id == id }) {
            throw .server(status: 409, code: "exists", detail: "This account is already added.")
        }
        let label = host == provider.defaultHost ? provider.label : "\(provider.label) (\(host))"
        let write = try Self.flag(body, "write") ?? false
        let everything = try Self.flag(body, "everything") ?? false
        let created = DevAccount(
            id: id, provider: kind, host: host, org: org, label: label, auth: auth, login: token == nil ? nil : "sam",
            hasToken: token != nil || auth == .server, write: write, everything: everything,
            scopes: token == nil ? [] : provider.readScopes, added: db.clock.now, localNetwork: localNetwork, port: port)
        db.repoAccounts.append(created)
        let index = db.repoAccounts.count - 1
        var device: DeviceSignIn?
        if auth == .device {
            do {
                device = try startSignIn(at: index, write: created.write)
            } catch {
                db.repoAccounts.remove(at: index)
                throw error
            }
        }
        return .json(DevAccountCreated(account: account(db.repoAccounts[index]), device: device), status: 201)
    }

    private func startSignIn(at index: Int, write: Bool) throws(APIError) -> DeviceSignIn {
        let found = db.repoAccounts[index]
        guard let provider = db.repoProviders.first(where: { $0.kind == found.provider }), found.provider != .ado else {
            throw .server(status: 409, code: "no_device_flow", detail: "This provider has no device sign-in.")
        }
        guard provider.signsIn(on: found.host) else {
            throw .server(status: 409, code: "no_oauth_app", detail: "No OAuth application is set for \(found.host): use a token instead.")
        }
        db.signIns[found.id] = MockSignIn(pollsLeft: 6, write: write)
        db.repoAccounts[index].signingIn = true
        let page = found.provider == .github ? "https://\(found.host)/login/device" : "https://\(found.host)/oauth/device"
        return DeviceSignIn(userCode: "WDJB-MJHT", verificationURI: page, verificationURIComplete: nil, interval: 5, expiresIn: 900)
    }

    /// A token whose first letters are `bad` is refused by the host; every other is taken.
    private func checkToken(_ token: String, provider: DevProviderKind) throws(APIError) {
        let trimmed = token.trimmingCharacters(in: .whitespaces)
        guard !trimmed.isEmpty, !trimmed.contains(" "), trimmed.count <= 400 else {
            throw .invalid(field: "token", detail: "That does not look like a token.")
        }
        if trimmed.lowercased().hasPrefix("bad") {
            let label = db.repoProviders.first { $0.kind == provider }?.label ?? provider.rawValue
            throw .invalid(field: "token", detail: "\(label) did not accept this token.")
        }
    }

    /// The hosts the server's owner allowed on the local network (`DEV_LOCAL_HOSTS`).
    static let localHosts: Set<String> = ["git.lan", "gitlab.example.com"]

    /// Stands in for the server's address check (`host_not_allowed`): the local network only for
    /// a host its owner listed; a name under `.lan`, `.local` or `.internal`, or a private
    /// address, only on the local network; the computer itself and link-local addresses never.
    private func checkReachable(_ host: String, localNetwork: Bool) throws(APIError) {
        if localNetwork && !Self.localHosts.contains(host) {
            throw .invalid(field: "local_network", detail: "Add \(host) to DEV_LOCAL_HOSTS on your server to reach it on your local network.")
        }
        let refused = "\(host) is on an address your hub does not reach."
        let octets = host.split(separator: ".").compactMap { Int($0) }
        let isAddress = octets.count == 4 && octets.allSatisfy { (0...255).contains($0) }
        if host == "localhost" || (isAddress && (octets[0] == 127 || octets[0] == 0 || (octets[0] == 169 && octets[1] == 254))) {
            throw .invalid(field: "host", detail: refused)
        }
        let isPrivate = isAddress
            ? octets[0] == 10 || (octets[0] == 192 && octets[1] == 168) || (octets[0] == 172 && (16...31).contains(octets[1]))
            : [".lan", ".local", ".internal", ".home.arpa"].contains { host.hasSuffix($0) }
        if isPrivate && !localNetwork {
            throw .invalid(field: "host", detail: "\(refused) If it is inside your home or office network, say so.")
        }
    }

    private func accountIndex(_ id: String, field: String? = nil) throws(APIError) -> Int {
        guard let index = db.repoAccounts.firstIndex(where: { $0.id == id }) else {
            if let field { throw .invalid(field: field, detail: "No such account.") }
            throw .notFound
        }
        return index
    }

    /// An account as the hub answers it: what it follows counted, `write_needs_sign_in` worked out.
    private func account(_ value: DevAccount) -> DevAccount {
        var copy = value
        copy.followed = db.followedRepos.filter { $0.account == value.id && !$0.paused && $0.follow != .nothing }.count
        let writeScopes = db.repoProviders.first { $0.kind == value.provider }?.writeScopes ?? []
        copy.writeNeedsSignIn = value.write && value.auth == .device && !Set(writeScopes).isSubset(of: Set(value.scopes))
        return copy
    }

    /// A repository is paused while its account is.
    private func repoOut(_ repo: FollowedRepo) -> FollowedRepo {
        var copy = repo
        copy.paused = repo.paused || db.repoAccounts.first { $0.id == repo.account }?.paused == true
        return copy
    }

    private static func flag(_ body: [String: JSONValue], _ key: String) throws(APIError) -> Bool? {
        switch body[key] {
        case nil, .null?: return nil
        case .bool(let value)?: return value
        default: throw .invalid(field: key, detail: "\(key) must be true or false.")
        }
    }

    static func accountID(_ kind: DevProviderKind, host: String, org: String?) -> String {
        let raw = "\(kind.rawValue)-\(org ?? host)".lowercased()
        let allowed = Set("abcdefghijklmnopqrstuvwxyz0123456789_.-")
        return String(String(raw.map { allowed.contains($0) ? $0 : "-" }).trimmingCharacters(in: CharacterSet(charactersIn: "-")).prefix(80))
    }
}
