import Foundation
import HubCore
import HubFixtures
import Testing

@testable import HubAPI

@Suite("Followed repositories (hub-api.md §29)")
struct FollowedReposTests {
    @Test("Providers, accounts and followed repositories decode from the fixtures")
    func decoding() throws {
        let page = try Fixtures.decode(DevAccountsPage.self, from: "dev-accounts")
        #expect(page.knownProviders.map(\.kind) == [.github, .gitlab, .ado])
        let github = try #require(page.provider(.github))
        #expect(github.followKinds == FollowKind.known && github.signsIn(on: nil) && github.signsIn(on: "github.com"))
        let gitlab = try #require(page.provider(.gitlab))
        #expect(gitlab.followKinds == [.prs, .ci, .issues] && gitlab.signsIn(on: "gitlab.example.com"))
        #expect(!gitlab.signsIn(on: "git.elsewhere.example"))
        let ado = try #require(page.provider(.ado))
        #expect(ado.needsOrg && ado.viaComputers && !ado.signsIn(on: nil) && ado.followKinds == [.prs, .ci])
        #expect(page.later == ["bitbucket", "gitea"])

        #expect(page.accounts.map(\.id) == ["github-github.com", "gitlab-gitlab.example.com", "ado-acme"])
        let lab = page.accounts[1]
        #expect(lab.paused && lab.write && lab.writeNeedsSignIn && lab.login == "sam" && lab.org == nil)
        let work = page.accounts[2]
        #expect(work.isThroughComputers && work.org == "acme" && work.everything && !work.hasToken)

        let repos = try Fixtures.decode(FollowedReposPage.self, from: "dev-repos")
        #expect(repos.repos.map(\.name) == ["widgets", "gears", "widgets", "gears"])
        #expect(repos.repos[1].follow.on(among: FollowKind.known) == [.prs, .ci])
        #expect(repos.repos[2].paused && repos.repos[3].added == nil)

        let reached = try Fixtures.decode(ProviderReposPage.self, from: "dev-account-repos")
        #expect(reached.repos.compactMap(\.followed).map(\.id) == ["r_3f9a1c2b4d", "r_8b21d0e7aa"])
        #expect(reached.repos.last?.archived == true && reached.repos.last?.pushedAt == nil)
        #expect(reached.repos.first?.isPrivate == true)

        let created = try Fixtures.decode(DevAccountCreated.self, from: "dev-account-created")
        #expect(created.account.signingIn && created.device?.userCode == "WDJB-MJHT")
        #expect(created.device?.pageURL?.absoluteString == "https://gitlab.com/oauth/device?user_code=WDJB-MJHT")
        #expect(created.device?.interval == 5)
    }

    @Test("A newer server: unknown values fall back, a bad field is left out, one bad entry is dropped alone")
    func newerServer() throws {
        let page = try Fixtures.decode(DevAccountsPage.self, from: "dev-accounts-newer")
        #expect(page.providers.map(\.kind) == [.github, .unknown])
        #expect(page.knownProviders.map(\.kind) == [.github])
        let github = try #require(page.provider(.github))
        #expect(github.follows == [.prs, .ci, .unknown, .issues])
        #expect(github.followKinds == [.prs, .ci, .issues])
        #expect(!github.serverToken)
        #expect(page.later == ["gitea", "forgejo"])

        #expect(page.accounts.map(\.id) == ["github-github.com", "bitbucket-bitbucket.org"])
        #expect(page.knownAccounts.map(\.id) == ["github-github.com"])
        let account = page.accounts[0]
        #expect(account.auth == .unknown && account.error == .unknown)
        #expect(!account.paused && account.followed == 0 && account.added == nil)
        #expect(account.scopes == ["repo"] && account.login == "sam")
    }

    @Test("A server of your own: local network and port decode with defaults, are sent, and a refused host says why")
    func localNetwork() async throws {
        let page = try Fixtures.decode(DevAccountsPage.self, from: "dev-accounts")
        let lab = page.accounts[1]
        #expect(lab.localNetwork && lab.port == 8443 && lab.isCustomHost(of: page.provider(.gitlab)))
        #expect(!page.accounts[0].isCustomHost(of: page.provider(.github)) && !page.accounts[2].isCustomHost(of: page.provider(.ado)))

        let older = try HubJSON.decode(DevAccount.self, from: Data(#"{"id": "a", "provider": "gitlab", "host": "git.example.com"}"#.utf8))
        #expect(!older.localNetwork && older.port == 443)
        let odd = try HubJSON.decode(
            DevAccount.self, from: Data(#"{"id": "a", "provider": "gitlab", "host": "git.example.com", "local_network": "yes", "port": 70000}"#.utf8))
        #expect(!odd.localNetwork && odd.port == 443)

        let add = Routes.FollowedRepos.addAccount(
            NewDevAccount(provider: .gitlab, host: "git.lan", auth: .token, token: "glpat-x", localNetwork: true, port: 8443))
        #expect(bodyObject(add.body)["local_network"] as? Bool == true && bodyObject(add.body)["port"] as? Int == 8443)
        let plain = Routes.FollowedRepos.addAccount(NewDevAccount(provider: .github))
        #expect(bodyObject(plain.body)["local_network"] == nil && bodyObject(plain.body)["port"] == nil)
        let update = Routes.FollowedRepos.updateAccount("gitlab-git.lan", DevAccountUpdate(localNetwork: false))
        #expect(bodyObject(update.body).keys.sorted() == ["local_network"])

        let refused = APIError.from(
            status: 422, body: Data(#"{"code": "host_not_allowed", "field": "local_network", "detail": "Add it to DEV_LOCAL_HOSTS."}"#.utf8),
            retryAfter: nil)
        #expect(refused.problem(on: "local_network") == "Add it to DEV_LOCAL_HOSTS." && refused.problem(on: "host") == nil)
        let bare = APIError.from(status: 422, body: Data(#"{"code": "host_not_allowed", "detail": "Not reachable."}"#.utf8), retryAfter: nil)
        #expect(bare.problem(on: "host") == "Not reachable.")

        let mock = fixedMock()
        let home = NewDevAccount(provider: .gitlab, host: "git.lan", auth: .token, token: "glpat-x")
        await #expect(throws: APIError.invalid(field: "host", detail: "git.lan is on an address your hub does not reach. If it is inside your home or office network, say so.")) {
            try await mock.send(Routes.FollowedRepos.addAccount(home))
        }
        var oddPort = home
        oddPort.localNetwork = true
        oddPort.port = 3000
        await #expect(throws: APIError.invalid(field: "port", detail: "Only ports 443 and 8443 are allowed, for a server of your own.")) {
            try await mock.send(Routes.FollowedRepos.addAccount(oddPort))
        }
        let unlisted = NewDevAccount(provider: .gitlab, host: "git.office.lan", auth: .token, token: "glpat-x", localNetwork: true)
        await #expect(throws: APIError.invalid(field: "local_network", detail: "Add git.office.lan to DEV_LOCAL_HOSTS on your server to reach it on your local network.")) {
            try await mock.send(Routes.FollowedRepos.addAccount(unlisted))
        }
        var allowed = home
        allowed.localNetwork = true
        allowed.port = 8443
        let created = try await mock.send(Routes.FollowedRepos.addAccount(allowed)).account
        #expect(created.localNetwork && created.port == 8443)
        let loopback = NewDevAccount(provider: .gitlab, host: "127.0.0.1", auth: .token, token: "glpat-x")
        await #expect(throws: APIError.self) { try await mock.send(Routes.FollowedRepos.addAccount(loopback)) }
        let github = NewDevAccount(provider: .github, auth: .token, token: "ghp_x", localNetwork: true)
        await #expect(throws: APIError.invalid(field: "local_network", detail: "Only a server of your own can be on your local network.")) {
            try await mock.send(Routes.FollowedRepos.addAccount(github))
        }
        await #expect(throws: APIError.self) {
            try await mock.send(Routes.FollowedRepos.updateAccount(created.id, DevAccountUpdate(localNetwork: false)))
        }
    }

    @Test("A device code only opens an https page")
    func devicePage() throws {
        let plain = try HubJSON.decode(
            DeviceSignIn.self,
            from: Data(#"{"user_code": "ABCD-1234", "verification_uri": "http://git.example.com/device", "interval": 0}"#.utf8))
        #expect(plain.pageURL == nil && plain.interval == 1 && plain.expiresIn == 900)
        let page = try HubJSON.decode(
            DeviceSignIn.self, from: Data(#"{"user_code": "ABCD-1234", "verification_uri": "https://git.example.com/device"}"#.utf8))
        #expect(page.pageURL?.host() == "git.example.com")
    }

    @Test("A dev item of a host this build reads as GitLab, an unknown one neutrally")
    func gitlabItems() throws {
        let dev = try Fixtures.decode(DevActivity.self, from: "dev-gitlab")
        #expect(dev.prs.first?.host == .gitlab && dev.builds.first?.host == .gitlab)
        #expect(dev.sources.gitlab?.refreshedBy == "assistant")
        let newer = Data(#"{"prs": [], "reviews": [], "builds": [], "issues": [], "recent": [], "sources": {}}"#.utf8)
        _ = try HubJSON.decode(DevActivity.self, from: newer)
        #expect(DevHost(rawValue: "bitbucket") == nil)
        let host = try HubJSON.decode([DevHost].self, from: Data(#"["gitlab", "gitea"]"#.utf8))
        #expect(host == [.gitlab, .unknown])
    }

    @Test("Only a hub at level 4 with the dev activity follows repositories")
    func featureDetection() {
        #expect(HubAbout(features: ["dev"], apiLevel: 4).followsRepositories)
        #expect(!HubAbout(features: ["dev"], apiLevel: 3).followsRepositories)
        #expect(!HubAbout(features: ["reminders"], apiLevel: 4).followsRepositories)
        #expect(!HubAbout().followsRepositories)
        #expect(MockServer.about.followsRepositories)
    }

    @Test("An older server answers 404: not on this server")
    func olderServer() async {
        let mock = MockHubClient(options: MockOptions(failures: [MockFailure("GET /dev/accounts", .notFound)]))
        await #expect(throws: APIError.notFound) { try await mock.send(Routes.FollowedRepos.accounts()) }
        let transport = StubTransport([
            .init(status: 404, json: #"{"code": "not_found", "detail": "Not Found"}"#),
        ])
        await #expect(throws: APIError.notFound) { try await makeClient(transport).send(Routes.FollowedRepos.repos()) }
    }

    @Test("The routes: paths, the search, the token sent once in the body")
    func routes() throws {
        #expect(Routes.FollowedRepos.accounts().routeDescription == "GET /dev/accounts")
        let search = Routes.FollowedRepos.providerRepos(account: "github-github.com", query: "  wid ")
        #expect(search.routeDescription == "GET /dev/accounts/github-github.com/repos" && query(search)["q"] == "wid")
        #expect(Routes.FollowedRepos.providerRepos(account: "a", query: " ").query.isEmpty)
        #expect(Routes.FollowedRepos.pollSignIn(account: "gitlab-gitlab.com").routeDescription == "POST /dev/accounts/gitlab-gitlab.com/device/poll")
        #expect(Routes.FollowedRepos.unfollow("r_1").routeDescription == "DELETE /dev/repos/r_1")

        let add = Routes.FollowedRepos.addAccount(NewDevAccount(provider: .gitlab, host: "gitlab.example.com", auth: .token, token: "glpat-secret"))
        #expect(add.idempotencyKey != nil)
        #expect(bodyObject(add.body)["token"] as? String == "glpat-secret")
        let account = NewDevAccount(provider: .gitlab, auth: .token, token: "glpat-secret")
        #expect(!"\(account)".contains("glpat") && !String(reflecting: account).contains("glpat"))
        #expect(!"\(DevAccountUpdate(token: "glpat-secret"))".contains("glpat"))
        let pause = Routes.FollowedRepos.updateAccount("ado-acme", DevAccountUpdate(paused: true))
        #expect(bodyObject(pause.body).keys.sorted() == ["paused"])
        let follow = Routes.FollowedRepos.follow(FollowRepoRequest(account: "ado-acme", path: "acme/Gears/gears"))
        #expect(bodyObject(follow.body).keys.sorted() == ["account", "path"])
    }

    @Test("Mock: add with a device sign-in, poll until done, pick, follow, change, pause and remove")
    func mockFlow() async throws {
        let mock = fixedMock()
        let page = try await mock.send(Routes.FollowedRepos.accounts())
        #expect(page.accounts.map(\.followed) == [2, 0, 1])

        await #expect(throws: APIError.server(status: 409, code: "exists", detail: "This account is already added.")) {
            try await mock.send(Routes.FollowedRepos.addAccount(NewDevAccount(provider: .github)))
        }
        let created = try await mock.send(Routes.FollowedRepos.addAccount(NewDevAccount(provider: .gitlab)))
        #expect(created.account.id == "gitlab-gitlab.com" && created.account.signingIn)
        #expect(created.device?.userCode == "WDJB-MJHT" && created.device?.verificationURI == "https://gitlab.com/oauth/device")
        var poll = try await mock.send(Routes.FollowedRepos.pollSignIn(account: "gitlab-gitlab.com"))
        #expect(poll.state == .pending)
        for _ in 0..<5 { poll = try await mock.send(Routes.FollowedRepos.pollSignIn(account: "gitlab-gitlab.com")) }
        #expect(poll.state == .done && poll.account.hasToken && !poll.account.signingIn && poll.account.login == "sam")

        let reached = try await mock.send(Routes.FollowedRepos.providerRepos(account: "github-github.com", query: "site"))
        #expect(reached.repos.first?.path == "acme/widgets-site" && reached.repos.first?.followed == nil)
        #expect(reached.repos.first { $0.path == "acme/widgets" }?.followed?.id == "r_3f9a1c2b4d")
        await #expect(throws: APIError.hostUnreachable) {
            try await mock.send(Routes.FollowedRepos.providerRepos(account: "ado-acme"))
        }

        let added = try await mock.send(Routes.FollowedRepos.follow(FollowRepoRequest(account: "github-github.com", path: "acme/widgets-site"))).repo
        #expect(added.follow == .standard && added.name == "widgets-site" && added.url == "https://github.com/acme/widgets-site")
        let again = try await mock.send(Routes.FollowedRepos.follow(FollowRepoRequest(account: "github-github.com", path: "ACME/widgets-site"))).repo
        #expect(again.id == added.id)
        var follow = added.follow
        follow.jobs = true
        follow.issues = false
        let changed = try await mock.send(Routes.FollowedRepos.updateRepo(added.id, FollowedRepoUpdate(follow: follow))).repo
        #expect(changed.follow.on(among: FollowKind.known) == [.prs, .ci, .jobs])
        let typed = try await mock.send(Routes.FollowedRepos.follow(FollowRepoRequest(account: "ado-acme", path: "acme/Widgets/widgets"))).repo
        #expect(typed.provider == .ado)

        let paused = try await mock.send(Routes.FollowedRepos.updateAccount("github-github.com", DevAccountUpdate(paused: true))).account
        #expect(paused.paused)
        let list = try await mock.send(Routes.FollowedRepos.repos())
        let githubRepos = list.repos.filter { $0.account == "github-github.com" }
        #expect(!githubRepos.isEmpty && !githubRepos.contains { !$0.paused })
        let allowed = try await mock.send(Routes.FollowedRepos.updateAccount("github-github.com", DevAccountUpdate(paused: false, write: true))).account
        #expect(allowed.write && allowed.writeNeedsSignIn && allowed.followed == 3)

        _ = try await mock.send(Routes.FollowedRepos.unfollow(added.id))
        _ = try await mock.send(Routes.FollowedRepos.removeAccount("ado-acme"))
        let after = try await mock.send(Routes.FollowedRepos.repos())
        #expect(!after.repos.contains { $0.id == added.id || $0.account == "ado-acme" })
        #expect(!after.accounts.contains { $0.id == "ado-acme" })
    }

    @Test("Mock: a refused token is not kept; a token, Azure DevOps through the computers")
    func mockTokens() async throws {
        let mock = fixedMock()
        await #expect(throws: APIError.invalid(field: "token", detail: "GitLab did not accept this token.")) {
            try await mock.send(Routes.FollowedRepos.addAccount(NewDevAccount(provider: .gitlab, host: "git.example.org", auth: .token, token: "bad-token")))
        }
        let accounts = try await mock.send(Routes.FollowedRepos.accounts()).accounts
        #expect(!accounts.contains { $0.host == "git.example.org" })
        let taken = try await mock.send(
            Routes.FollowedRepos.addAccount(NewDevAccount(provider: .gitlab, host: "git.example.org", auth: .token, token: "glpat-x"))).account
        #expect(taken.hasToken && taken.label == "GitLab (git.example.org)" && taken.login == "sam")
        await #expect(throws: APIError.server(status: 409, code: "no_oauth_app", detail: "No OAuth application is set for git.example.org: use a token instead.")) {
            try await mock.send(Routes.FollowedRepos.signIn(account: taken.id, write: true))
        }
        let work = try await mock.send(Routes.FollowedRepos.addAccount(NewDevAccount(provider: .ado, org: "contoso", auth: .computers))).account
        #expect(work.id == "ado-contoso" && work.isThroughComputers && work.org == "contoso")
        await #expect(throws: APIError.invalid(field: "org", detail: "org is the organization's name.")) {
            try await mock.send(Routes.FollowedRepos.addAccount(NewDevAccount(provider: .ado, auth: .computers)))
        }
        let sent = await mock.recordedRequests().filter { $0.path == "/dev/accounts" && $0.method == "GET" }
        #expect(sent.allSatisfy { $0.body == nil })
    }
}
