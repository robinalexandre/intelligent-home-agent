import Foundation
import HubCore

/// Every route the app calls (`docs/hub-api.md` §13), one function each.
///
/// Creating `POST`s carry a fresh `Idempotency-Key`; pass `idempotencyKey:` to reuse the outbox's.
/// Writes on a config-repo note take the item's `rev` for `If-Match`; `nil` applies the write to
/// whatever is there (one-tap actions such as "done").
public enum Routes {
    // MARK: The hub itself, before pairing

    public enum Hub {
        /// `GET /about`, no token: the assistant's name, the languages and, when the hub lists
        /// them, its features. A hub without the route answers `404`.
        public static func about() -> Endpoint<HubAbout> {
            Endpoint(method: .get, path: "/about", requiresAuth: false, timeout: .seconds(10), decode: Endpoint.jsonDecoder)
        }

        /// `GET /about` sent with the device's token, for a paired device: the relay id it
        /// keeps is read only from an answer to its own token (hub-api.md §2.4).
        public static func aboutAsDevice() -> Endpoint<HubAbout> {
            Endpoint(method: .get, path: "/about", requiresAuth: true, timeout: .seconds(10), decode: Endpoint.jsonDecoder)
        }

        /// `POST /devices/pair` with an empty body: a hub answers `422 invalid` in its error
        /// envelope, which costs no pairing attempt (§2.2). Used only to tell a hub from any other
        /// server when `GET /about` is missing.
        public static func pairingProbe() -> Endpoint<NoContent> {
            .send(.post, "/devices/pair", body: [String: String](), requiresAuth: false, timeout: .seconds(10))
        }
    }

    // MARK: Pairing and devices (§2)

    public enum Devices {
        public static func pairingCode(kind: DeviceKind, name: String? = nil) -> Endpoint<PairingCode> {
            .send(.post, "/pairing-codes", body: PairingCodeRequest(kind: kind, name: name))
        }

        public static func pair(_ request: PairRequest) -> Endpoint<PairResponse> {
            .send(.post, "/devices/pair", body: request, requiresAuth: false)
        }

        public static func list() -> Endpoint<DevicesResponse> { .get("/devices") }

        public static func me() -> Endpoint<DeviceResponse> { .get("/devices/me") }

        public static func updateMe(_ update: DeviceUpdate) -> Endpoint<DeviceResponse> {
            .send(.patch, "/devices/me", body: update)
        }

        /// Revokes a device. With the device's own id, this unpairs. `cascade` also revokes the
        /// devices it paired (`paired_by`), and the ones those paired.
        public static func delete(id: String, cascade: Bool = false) -> Endpoint<NoContent> {
            .send(.delete, "/devices/\(segment(id))", query: cascade ? [QueryItem("cascade", "true")] : [])
        }

        public static func registerPush(_ registration: PushRegistration) -> Endpoint<DeviceResponse> {
            .send(.put, "/devices/me/push", body: registration)
        }

        public static func unregisterPush() -> Endpoint<NoContent> { .send(.delete, "/devices/me/push") }
    }

    // MARK: Optional features (§2.5)

    public enum Features {
        /// Every optional feature, its labels and notes in French (the app's language).
        public static func list() -> Endpoint<FeatureList> {
            .get("/features", query: [QueryItem("lang", HubLanguage.code)])
        }

        /// Turns a feature on or off for every device; its data stays.
        public static func turn(_ name: String, on: Bool) -> Endpoint<FeatureAnswer> {
            .send(.put, "/features/\(segment(name))", body: FeatureSwitch(on: on), query: [QueryItem("lang", HubLanguage.code)])
        }

        /// What was chosen at setup and still needs an account, a key or a login (§2.6).
        public static func toConnect() -> Endpoint<ToConnectList> {
            .get("/to-connect", query: [QueryItem("lang", HubLanguage.code)])
        }

        /// A feature's Configure sheet (§2.8, API level 5).
        public static func settings(_ name: String) -> Endpoint<FeatureSheetAnswer> {
            .get("/features/\(segment(name))/settings", query: [QueryItem("lang", HubLanguage.code)])
        }

        /// Sets what changed in the sheet; a secret is sent once, never read back.
        public static func saveSettings(_ name: String, _ change: FeatureSheetChange) -> Endpoint<FeatureSheetSaved> {
            .send(.put, "/features/\(segment(name))/settings", body: change, query: [QueryItem("lang", HubLanguage.code)])
        }

        /// Tries the connection with what the sheet holds, not saved yet.
        public static func test(_ name: String, values: [String: JSONValue]) -> Endpoint<FeatureTestResult> {
            .send(
                .post, "/features/\(segment(name))/test", body: FeatureTestRequest(values: values),
                query: [QueryItem("lang", HubLanguage.code)], timeout: .seconds(30))
        }

        /// Restarts the server, for what waits for its next start (`202`).
        public static func restart() -> Endpoint<RestartAnswer> {
            .send(.post, "/restart", body: [String: String](), query: [QueryItem("lang", HubLanguage.code)])
        }

        /// What root's supervisor may add to this server, and its last job (§2.9, level 6).
        public static func serverParts() -> Endpoint<ServerParts> {
            .get("/server/bricks", query: [QueryItem("lang", HubLanguage.code)])
        }

        /// Adds one part from the list, once the owner confirmed (`202` with the job).
        public static func addServerPart(_ part: ServerAdd) -> Endpoint<ServerJobAnswer> {
            .send(.post, "/server/bricks", body: ServerPartRequest(part), query: [QueryItem("lang", HubLanguage.code)])
        }
    }

    /// A connector signed in from the app (§2.10, API level 7): the server runs the service's
    /// login and keeps the tokens; the app opens the page and hands back what came back.
    public enum Connectors {
        public static func startSignIn(_ start: ConnectorSignInStart) -> Endpoint<ConnectorSignInStarted> {
            .send(.post, "/features/connectors/sign-in", body: start, query: [QueryItem("lang", HubLanguage.code)], timeout: .seconds(45))
        }

        /// The code and the state, in the body: never a URL.
        public static func completeSignIn(_ completion: ConnectorSignInCompletion) -> Endpoint<ConnectorSignInCompleted> {
            .send(
                .post, "/features/connectors/sign-in/complete", body: completion,
                query: [QueryItem("lang", HubLanguage.code)], timeout: .seconds(45))
        }

        /// Revokes where the service allows it, and removes the connector.
        public static func disconnect(_ name: String) -> Endpoint<ConnectorDisconnected> {
            .send(.delete, "/features/connectors/sign-in/\(segment(name))", query: [QueryItem("lang", HubLanguage.code)], timeout: .seconds(30))
        }
    }

    /// Asking a computer to run what the hub signs (§6.2, API level 7). Only the computer
    /// approves; the app asks, reads, and withdraws what still waits.
    public enum HandoffTrust {
        public static func get() -> Endpoint<HubCore.HandoffTrust> {
            .get("/handoff-trust", query: [QueryItem("lang", HubLanguage.code)])
        }

        public static func ask(_ computer: String, idempotencyKey: String? = nil) -> Endpoint<TrustAnswer> {
            Endpoint.send(
                .post, "/handoff-trust/requests", body: TrustAsk(computer: computer),
                query: [QueryItem("lang", HubLanguage.code)], creating: true
            ).reusing(idempotencyKey)
        }

        public static func withdraw(_ requestID: String) -> Endpoint<TrustAnswer> {
            .send(.delete, "/handoff-trust/requests/\(segment(requestID))", query: [QueryItem("lang", HubLanguage.code)])
        }
    }

    /// The remote browser: its page opened once from a link, and a login filled from the
    /// phone's passwords or from a vault on the server (hub-api.md §2.5, "Fill a login").
    public enum Browser {
        /// A link that opens the browser's page once (`404` where the page has a login of its own).
        public static func door() -> Endpoint<BrowserDoorLink> {
            .send(.post, "/browser/door", body: [String: String](), query: [QueryItem("lang", HubLanguage.code)])
        }

        /// The exits and the rule of each site (hub-api.md §31); `404` on a hub without them.
        public static func exits() -> Endpoint<BrowserExits> {
            .get("/browser/exits", query: [QueryItem("lang", HubLanguage.code)])
        }

        /// Replaces the exits and the rules; the answer is what `exits()` now says.
        public static func saveExits(_ update: BrowserExitsUpdate) -> Endpoint<BrowserExits> {
            .send(.put, "/browser/exits", body: update, query: [QueryItem("lang", HubLanguage.code)], timeout: .seconds(30))
        }

        /// The login field focused in the page now, its origin and the vaults on.
        /// `fromChat`: the chat's fill link, for the tab the assistant asked a login on.
        /// `expectCode`: the caller waits for a code field, so the hub never clicks the page's
        /// way in to look for one.
        public static func loginField(fromChat: Bool = false, expectCode: Bool = false) -> Endpoint<LoginField> {
            var query = [QueryItem("lang", HubLanguage.code)]
            if fromChat { query.append(QueryItem("from", "chat")) }
            if expectCode { query.append(QueryItem("expect", "code")) }
            // From the chat the hub may first click the page's own "Log in" for the user.
            return .get("/browser/login-field", query: query, timeout: .seconds(fromChat ? 30 : 10))
        }

        /// Types the values into the page, only while it is still on `fill.origin`. Sent once,
        /// never retried by an outbox: a value is never kept to be sent again.
        public static func fill(_ fill: PasswordFill) -> Endpoint<FillAnswer> {
            // A login in two steps waits for its next screen on the hub.
            .send(.post, "/browser/fill", body: fill, query: [QueryItem("lang", HubLanguage.code)], timeout: .seconds(45))
        }

        /// The server's vault looks the login up for the page's site and types it.
        public static func vaultFill(origin: String, fromChat: Bool = false) -> Endpoint<FillAnswer> {
            .send(
                .post, "/browser/vault-fill", body: VaultFill(origin: origin, fromChat: fromChat),
                query: [QueryItem("lang", HubLanguage.code)])
        }
    }

    /// Where the assistant writes by itself and asks its questions (hub-api.md, main channels).
    public enum MainChannels {
        /// Every chat the hub knows, and which are main; what they need in French.
        public static func get() -> Endpoint<HubCore.MainChannels> {
            .get("/main-channels", query: [QueryItem("lang", HubLanguage.code)])
        }

        /// The main chats, for every device: at least one, among the configured ones.
        public static func set(_ main: [String]) -> Endpoint<HubCore.MainChannels> {
            .send(.put, "/main-channels", body: MainChannelsUpdate(main: main), query: [QueryItem("lang", HubLanguage.code)])
        }
    }

    /// The server's updates (hub-api.md §24, API level 2). `check` is newer than the rest: an
    /// older server answers it `404 not_found`, and the app reads `get` instead.
    public enum Updates {
        /// The release notes come in the app's language: the server knows `zh-Hans`, not `zh`.
        private static var lang: [QueryItem] { [QueryItem("lang", HubLanguage.current)] }

        public static func get() -> Endpoint<ServerUpdates> {
            .get("/updates", query: lang)
        }

        /// Looks for a release now; the server does so at most every 15 minutes.
        public static func check() -> Endpoint<ServerUpdates> {
            .send(.post, "/updates/check", query: lang, timeout: .seconds(30))
        }

        public static func setMode(_ mode: UpdateMode) -> Endpoint<ServerUpdates> {
            .send(.put, "/updates", body: UpdateModeRequest(mode: mode), query: lang)
        }

        /// Installs the newest release found: `202` with the updates, or a `409`
        /// (`UpdateInstallRefusal`).
        public static func install(_ version: String) -> Endpoint<ServerUpdates> {
            .send(.post, "/updates/install", body: UpdateInstallRequest(version: version), query: lang)
        }
    }

    // MARK: Settings, overview, freshness (§3 to §5)

    public static func settings() -> Endpoint<HubSettings> { .get("/settings") }

    public static func updateSettings(_ update: SettingsUpdate) -> Endpoint<HubSettings> {
        .send(.put, "/settings", body: update)
    }

    public static func overview(space: Scope = .all) -> Endpoint<Overview> {
        .get("/overview", query: [QueryItem("space", space.rawValue)])
    }

    public static func refresh(_ sources: [Source]) -> Endpoint<RefreshResponse> {
        .send(.post, "/refresh", body: RefreshRequest(sources: sources))
    }

    public static func notification(_ id: String) -> Endpoint<NotificationText> {
        .get("/notifications/\(segment(id))")
    }

    // MARK: Reminders (§6.1)

    public enum Reminders {
        public static func list(space: Scope = .all, includePast: Bool = false) -> Endpoint<RemindersResponse> {
            var query = [QueryItem("space", space.rawValue)]
            if includePast { query.append(QueryItem("include", "past")) }
            return .get("/reminders", query: query)
        }

        public static func get(_ id: String) -> Endpoint<ReminderResponse> { .get("/reminders/\(segment(id))") }

        public static func create(_ draft: ReminderForm, idempotencyKey: String? = nil) -> Endpoint<ReminderResponse> {
            Endpoint.send(.post, "/reminders", body: draft, creating: true).reusing(idempotencyKey)
        }

        public static func update(_ id: String, _ draft: ReminderForm, rev: String?) -> Endpoint<ReminderResponse> {
            Endpoint.send(.put, "/reminders/\(segment(id))", body: draft).ifMatch(rev)
        }

        public static func done(_ id: String, stop: Bool = false) -> Endpoint<ReminderResponse> {
            .send(.post, "/reminders/\(segment(id))/done", body: ReminderDone(stop: stop))
        }

        /// `on` is `YYYY-MM-DD` or `YYYY-MM-DD HH:MM`.
        public static func snooze(_ id: String, until on: String) -> Endpoint<ReminderResponse> {
            .send(.post, "/reminders/\(segment(id))/snooze", body: ReminderSnooze(on: on))
        }

        public static func restore(_ id: String) -> Endpoint<ReminderResponse> {
            .send(.post, "/reminders/\(segment(id))/restore")
        }

        public static func delete(_ id: String) -> Endpoint<NoContent> { .send(.delete, "/reminders/\(segment(id))") }
    }

    // MARK: Handoffs (§6.2)

    public enum Handoffs {
        public static func list(includeDone: Bool = false) -> Endpoint<HandoffsResponse> {
            .get("/handoffs", query: includeDone ? [QueryItem("include", "done")] : [])
        }

        public static func get(_ id: String) -> Endpoint<HandoffResponse> { .get("/handoffs/\(segment(id))") }

        public static func create(_ handoff: NewHandoff, idempotencyKey: String? = nil) -> Endpoint<HandoffResponse> {
            Endpoint.send(.post, "/handoffs", body: handoff, creating: true).reusing(idempotencyKey)
        }

        public static func update(_ id: String, _ edit: HandoffEdit, rev: String?) -> Endpoint<HandoffResponse> {
            Endpoint.send(.put, "/handoffs/\(segment(id))", body: edit).ifMatch(rev)
        }

        /// The computer a note is for, and whether it runs there by itself now or later (the hub
        /// signs it). Made against the version shown, so a run a computer started is never moved.
        public static func launch(_ id: String, _ launch: HandoffLaunch, rev: String?) -> Endpoint<HandoffResponse> {
            Endpoint.send(.post, "/handoffs/\(segment(id))/launch", body: launch).ifMatch(rev)
        }

        /// Runs a note that came back asking again with another scope, repo or branch (the hub
        /// signs it again; another checkout goes on under a new id, `replaces` naming the old
        /// one). Made against the version shown, so the go answers the report the user read.
        public static func rescope(_ id: String, _ rescope: HandoffRescope, rev: String?) -> Endpoint<HandoffResponse> {
            Endpoint.send(.post, "/handoffs/\(segment(id))/scope", body: rescope).ifMatch(rev)
        }

        /// The note again for another repo, written as a new one.
        public static func copy(_ id: String, _ copy: HandoffCopy, idempotencyKey: String? = nil) -> Endpoint<HandoffResponse> {
            Endpoint.send(.post, "/handoffs/\(segment(id))/copy", body: copy, creating: true).reusing(idempotencyKey)
        }

        /// The repos a handoff may work in: the user's GitHub ones first, then the notes'.
        public static func repos() -> Endpoint<ReposResponse> { .get("/repos") }

        public static func done(_ id: String) -> Endpoint<HandoffResponse> { .send(.post, "/handoffs/\(segment(id))/done") }

        public static func cancel(_ id: String) -> Endpoint<HandoffResponse> {
            .send(.post, "/handoffs/\(segment(id))/cancel")
        }

        public static func restore(_ id: String) -> Endpoint<HandoffResponse> {
            .send(.post, "/handoffs/\(segment(id))/restore")
        }

        /// Carries an `Idempotency-Key`, so a reply the outbox sends again is written once.
        public static func reply(_ id: String, text: String, idempotencyKey: String? = nil) -> Endpoint<HandoffResponse> {
            Endpoint.send(.post, "/handoffs/\(segment(id))/reply", body: HandoffReply(text: text), creating: true)
                .reusing(idempotencyKey)
        }

        public static func delete(_ id: String) -> Endpoint<NoContent> { .send(.delete, "/handoffs/\(segment(id))") }

        /// "Envoyer à l’assistant": a coding job starts on the note at once. Carries an
        /// `Idempotency-Key`, so a tap sent again never starts a second job; starting one can
        /// take a while, hence the longer timeout.
        public static func sendToAssistant(_ id: String, idempotencyKey: String? = nil) -> Endpoint<HandoffAssistantResponse> {
            Endpoint.send(.post, "/handoffs/\(segment(id))/assistant", creating: true, timeout: .seconds(60))
                .reusing(idempotencyKey)
        }

        /// "Confier à Claude": the server proposes a note; nothing is written.
        public static func draft(_ request: HandoffDraftRequest) -> Endpoint<HandoffDraft> {
            .send(.post, "/handoffs/draft", body: request)
        }
    }

    // MARK: Assistant tasks (§6.3)

    public enum Tasks {
        public static func list(includePast: Bool = false) -> Endpoint<TasksResponse> {
            .get("/tasks", query: includePast ? [QueryItem("include", "past")] : [])
        }

        public static func skip(_ id: String) -> Endpoint<TaskResponse> { .send(.post, "/tasks/\(segment(id))/skip") }

        public static func cancel(_ id: String) -> Endpoint<TaskResponse> {
            .send(.post, "/tasks/\(segment(id))/cancel")
        }

        public static func setSpace(_ id: String, _ space: Space) -> Endpoint<TaskResponse> {
            .send(.put, "/tasks/\(segment(id))/space", body: SpaceChange(space: space))
        }
    }

    // MARK: Dev activity (§7)

    public enum Dev {
        public static func activity() -> Endpoint<DevActivity> { .get("/dev") }

        public static func build(_ id: String) -> Endpoint<BuildDetail> { .get("/dev/builds/\(segment(id))") }

        /// A GitHub Actions check's job, steps and failed step's log. The name is one segment,
        /// a `/` in it encoded.
        public static func checkJob(pr id: String, check name: String) -> Endpoint<CheckJob> {
            .get("/dev/prs/\(segment(id))/checks/\(segment(name))")
        }

        /// A GitHub PR's changed files and their hunks, read at its head (feature `dev_pr_files`).
        public static func files(pr id: String) -> Endpoint<PullRequestFiles> {
            .get("/dev/prs/\(segment(id))/files")
        }

        public static func markRead(pr id: String) -> Endpoint<PRResponse> { .send(.post, "/dev/prs/\(segment(id))/read") }

        /// Carries an `Idempotency-Key`: an ack with `reply` writes a handoff reply once.
        public static func ack(
            pr id: String, _ request: AckRequest = AckRequest(), idempotencyKey: String? = nil
        ) -> Endpoint<PRResponse> {
            Endpoint.send(.put, "/dev/prs/\(segment(id))/ack", body: request, creating: true).reusing(idempotencyKey)
        }

        public static func unack(pr id: String) -> Endpoint<PRResponse> { .send(.delete, "/dev/prs/\(segment(id))/ack") }

        /// Acks every PR of `repo` on `host` that needs attention. Answers the PRs it changed.
        /// Without a host, the same-named repos of every host and owner are acked.
        public static func ackAll(repo: String, host: DevHost? = nil) -> Endpoint<PRsResponse> {
            .send(.post, "/dev/prs/ack-all", body: AckAllRequest(repo: repo, host: host))
        }

        public static func park(pr id: String, why: String? = nil) -> Endpoint<PRResponse> {
            .send(.put, "/dev/prs/\(segment(id))/park", body: ParkRequest(why: why))
        }

        public static func unpark(pr id: String) -> Endpoint<PRResponse> { .send(.delete, "/dev/prs/\(segment(id))/park") }

        /// Stops watching: the record goes and its URL is dismissed.
        public static func stopWatching(pr id: String) -> Endpoint<NoContent> { .send(.delete, "/dev/prs/\(segment(id))") }

        public static func track(review id: String) -> Endpoint<PRResponse> {
            .send(.post, "/dev/reviews/\(segment(id))/track")
        }

        public static func ack(build id: String, note: String? = nil) -> Endpoint<BuildResponse> {
            .send(.put, "/dev/builds/\(segment(id))/ack", body: BuildAckRequest(note: note))
        }

        public static func unack(build id: String) -> Endpoint<BuildResponse> {
            .send(.delete, "/dev/builds/\(segment(id))/ack")
        }

        public static func markRead(issue id: String) -> Endpoint<IssueResponse> {
            .send(.post, "/dev/issues/\(segment(id))/read")
        }

        public static func dismiss(issue id: String) -> Endpoint<NoContent> { .send(.delete, "/dev/issues/\(segment(id))") }

        /// "Tout marquer lu" in "Nouveautés": reads the PRs and issues and acks the runs named,
        /// at most `NewsReadRequest.limit` of each. Answers what it read.
        public static func markNewsRead(_ request: NewsReadRequest) -> Endpoint<NewsReadResponse> {
            .send(.post, "/dev/news/read", body: request)
        }

        /// `repo` is `owner/name`.
        public static func dismissIssues(repo: String) -> Endpoint<NoContent> {
            .send(.delete, "/dev/issues", query: [QueryItem("repo", repo)])
        }

        // Host actions (§7.3): GitHub only, always behind a confirmation dialog.

        public static func approve(pr id: String) -> Endpoint<PRResponse> { .send(.post, "/dev/prs/\(segment(id))/approve") }

        public static func merge(pr id: String, method: MergeRequest.Method? = nil) -> Endpoint<PRResponse> {
            .send(.post, "/dev/prs/\(segment(id))/merge", body: MergeRequest(method: method))
        }

        public static func rerun(check name: String, pr id: String) -> Endpoint<PRResponse> {
            .send(.post, "/dev/prs/\(segment(id))/checks/rerun", body: RerunCheckRequest(name: name))
        }

        public static func rerun(build id: String) -> Endpoint<BuildResponse> {
            .send(.post, "/dev/builds/\(segment(id))/rerun")
        }
    }

    // MARK: Followed repositories (§29)

    /// Which repositories the dev activity follows, on which provider, for what. Only on a hub at
    /// API level 4 with `dev` on (`HubAbout.followsRepositories`); an older one answers `404`.
    /// Writes go straight to the hub, never through the outbox: a token is sent once and kept nowhere
    /// on the device.
    public enum FollowedRepos {
        public static func accounts() -> Endpoint<DevAccountsPage> { .get("/dev/accounts") }

        /// A device sign-in starts at once where the provider has one; a token is checked with the host.
        public static func addAccount(_ account: NewDevAccount, idempotencyKey: String? = nil) -> Endpoint<DevAccountCreated> {
            Endpoint.send(.post, "/dev/accounts", body: account, creating: true).reusing(idempotencyKey)
        }

        /// Pause or resume, allow actions, follow everything, or a new token.
        public static func updateAccount(_ id: String, _ update: DevAccountUpdate) -> Endpoint<DevAccountResponse> {
            .send(.put, "/dev/accounts/\(segment(id))", body: update)
        }

        /// The account, its token and its followed repositories go.
        public static func removeAccount(_ id: String) -> Endpoint<NoContent> { .send(.delete, "/dev/accounts/\(segment(id))") }

        /// A new sign-in: to allow actions (`write`), or after the token was refused.
        public static func signIn(account id: String, write: Bool? = nil) -> Endpoint<DeviceSignInStarted> {
            .send(.post, "/dev/accounts/\(segment(id))/device", body: DeviceSignInRequest(write: write))
        }

        /// Asked every `interval` seconds while the state is `pending`.
        public static func pollSignIn(account id: String) -> Endpoint<DeviceSignInPoll> {
            .send(.post, "/dev/accounts/\(segment(id))/device/poll", body: [String: String]())
        }

        /// What the account reaches, `query`'s words in the path first.
        public static func providerRepos(account id: String, query: String? = nil) -> Endpoint<ProviderReposPage> {
            let words = query?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
            return .get(
                "/dev/accounts/\(segment(id))/repos", query: words.isEmpty ? [] : [QueryItem("q", String(words.prefix(200)))],
                timeout: .seconds(30))
        }

        public static func repos() -> Endpoint<FollowedReposPage> { .get("/dev/repos") }

        /// `201` when added, `200` when it was followed already.
        public static func follow(_ request: FollowRepoRequest) -> Endpoint<FollowedRepoResponse> {
            .send(.put, "/dev/repos", body: request)
        }

        public static func updateRepo(_ id: String, _ update: FollowedRepoUpdate) -> Endpoint<FollowedRepoResponse> {
            .send(.put, "/dev/repos/\(segment(id))", body: update)
        }

        /// With the account's `everything` on, the repository is then followed as everything else is.
        public static func unfollow(_ id: String) -> Endpoint<NoContent> { .send(.delete, "/dev/repos/\(segment(id))") }
    }

    // MARK: Sessions (§8.3)

    public enum Sessions {
        public struct Filter: Sendable, Hashable {
            public var kind: SessionKindFilter
            public var repo: String?
            public var machine: String?
            public var branch: String?
            /// Local days, `YYYY-MM-DD`.
            public var from: String?
            public var to: String?

            public init(
                kind: SessionKindFilter = .interactive, repo: String? = nil, machine: String? = nil,
                branch: String? = nil, from: String? = nil, to: String? = nil
            ) {
                self.kind = kind
                self.repo = repo
                self.machine = machine
                self.branch = branch
                self.from = from
                self.to = to
            }

            var query: [QueryItem] {
                var items = [QueryItem("kind", kind.rawValue)]
                if let repo { items.append(QueryItem("repo", repo)) }
                if let machine { items.append(QueryItem("machine", machine)) }
                if let branch { items.append(QueryItem("branch", branch)) }
                if let from { items.append(QueryItem("from", from)) }
                if let to { items.append(QueryItem("to", to)) }
                return items
            }
        }

        public enum Anchor: Sendable, Hashable {
            case after(Int)
            case before(Int)
            case around(Int)
        }

        public enum SearchScope: String, Sendable, Hashable {
            case all, titles, messages
        }

        public static func list(_ filter: Filter = Filter(), limit: Int = 50, cursor: String? = nil) -> Endpoint<SessionsPage> {
            var query = filter.query.filter { $0.name != "branch" }
            query.append(QueryItem("limit", String(clamp(limit, 1, 200))))
            if let cursor { query.append(QueryItem("cursor", cursor)) }
            return .get("/sessions", query: query)
        }

        public static func facets() -> Endpoint<SessionFacets> { .get("/sessions/facets") }

        public static func get(_ id: String) -> Endpoint<SessionDetail> { .get("/sessions/\(segment(id))") }

        public static func messages(
            _ id: String, stream: String = "main", anchor: Anchor? = nil, limit: Int = 100
        ) -> Endpoint<MessagesPage> {
            var query = [QueryItem("stream", stream)]
            switch anchor {
            case .after(let index): query.append(QueryItem("after", String(index)))
            case .before(let index): query.append(QueryItem("before", String(index)))
            case .around(let index): query.append(QueryItem("around", String(index)))
            case nil: break
            }
            query.append(QueryItem("limit", String(clamp(limit, 1, 500))))
            return .get("/sessions/\(segment(id))/messages", query: query)
        }

        public static func search(
            _ text: String, in scope: SearchScope = .all, filter: Filter = Filter(kind: .all), limit: Int = 20,
            cursor: String? = nil
        ) -> Endpoint<SessionSearch> {
            var query = [QueryItem("q", String(text.prefix(200))), QueryItem("in", scope.rawValue)]
            query += filter.query
            query.append(QueryItem("limit", String(clamp(limit, 1, 200))))
            if let cursor { query.append(QueryItem("cursor", cursor)) }
            return .get("/sessions/search", query: query)
        }

        /// What the latest run from the app may do in its folder (§8.4); `rights: null` before one reported.
        public static func rights(_ id: String) -> Endpoint<SessionRightsReport> { .get("/sessions/\(segment(id))/rights") }
    }

    // MARK: Talking to a session from the app (§8.4)

    /// Feature `sessions_remote`. Sending, starting, answering and turning a computer on need a
    /// trusted app (`403 untrusted_pairing`, `no_passkey`, `passkey_required` otherwise).
    public enum SessionsRemote {
        public static func overview() -> Endpoint<RemoteOverview> { .get("/sessions/remote") }

        public static func setMachine(_ machine: String, enabled: Bool) -> Endpoint<RemoteMachineAnswer> {
            .send(.put, "/sessions/remote/machines/\(segment(machine))", body: RemoteMachineSwitch(enabled: enabled))
        }

        /// `201`; `409 remote_off`, `no_runner`, `computer_off`.
        public static func send(_ message: RemoteSend) -> Endpoint<RemoteCommandAnswer> {
            .send(.post, "/sessions/remote/send", body: message, creating: true)
        }

        /// `201`, the new session listed at once; `409 no_repo`, `remote_off`, `no_runner`, `computer_off`.
        public static func start(_ session: RemoteStart) -> Endpoint<RemoteCommandAnswer> {
            .send(.post, "/sessions/remote/start", body: session, creating: true)
        }

        public static func commands(
            sessionID: String? = nil, machine: String? = nil, active: Bool = false, limit: Int = 50
        ) -> Endpoint<RemoteCommandsPage> {
            var query: [QueryItem] = []
            if let sessionID { query.append(QueryItem("session_id", sessionID)) }
            if let machine { query.append(QueryItem("machine", machine)) }
            query.append(QueryItem("active", active ? "true" : "false"))
            query.append(QueryItem("limit", String(clamp(limit, 1, 200))))
            return .get("/sessions/remote/commands", query: query)
        }

        public static func command(_ id: String) -> Endpoint<RemoteCommandAnswer> {
            .get("/sessions/remote/commands/\(segment(id))")
        }

        /// A queued one ends `canceled`; a running one gets `stop_requested`; `409 finished` otherwise.
        public static func cancel(_ id: String) -> Endpoint<RemoteCommandAnswer> {
            .send(.post, "/sessions/remote/commands/\(segment(id))/cancel")
        }

        public static func prompts(state: RemotePromptState? = .pending, sessionID: String? = nil) -> Endpoint<RemotePromptsPage> {
            var query: [QueryItem] = []
            if let state, state != .unknown { query.append(QueryItem("state", state.rawValue)) }
            if let sessionID { query.append(QueryItem("session_id", sessionID)) }
            return .get("/sessions/remote/prompts", query: query)
        }

        /// `409 answered`, `expired` or `canceled` once it is no longer pending.
        public static func answer(_ id: String, _ answer: RemoteAnswer) -> Endpoint<RemotePromptAnswer> {
            .send(.post, "/sessions/remote/prompts/\(segment(id))/answer", body: answer)
        }
    }

    // MARK: Guides, logs, exercise history (§9.1)

    public enum Guides {
        public static func list() -> Endpoint<GuidesResponse> { .get("/guides") }

        public static func get(_ id: String) -> Endpoint<GuideResponse> { .get("/guides/\(segment(id))") }

        /// A recipe whole, on the `rev` its editor started from (`412` with the current one).
        public static func update(_ id: String, _ edit: RecipeEdit, rev: String?) -> Endpoint<GuideSaved> {
            Endpoint.send(.put, "/guides/\(segment(id))", body: edit).ifMatch(rev)
        }

        /// Moves the guide to the server's trash for 30 days; `restore` takes it back.
        public static func delete(_ id: String, rev: String? = nil) -> Endpoint<NoContent> {
            Endpoint.send(.delete, "/guides/\(segment(id))").ifMatch(rev)
        }

        public static func restore(_ id: String) -> Endpoint<GuideSaved> { .send(.post, "/guides/\(segment(id))/restore") }

        public static func addLog(guide id: String, _ log: LogIn, idempotencyKey: String? = nil) -> Endpoint<LogResponse> {
            Endpoint.send(.post, "/guides/\(segment(id))/logs", body: log, creating: true).reusing(idempotencyKey)
        }

        /// `from` defaults to `to` on the server; the two are at most 62 days apart.
        public static func logs(from: String? = nil, to: String) -> Endpoint<LogsPeriod> {
            var query = [QueryItem("to", to)]
            if let from { query.insert(QueryItem("from", from), at: 0) }
            return .get("/logs", query: query)
        }

        public static func log(_ id: String) -> Endpoint<LogDetail> { .get("/logs/\(segment(id))") }

        public static func updateLog(_ id: String, _ log: LogIn) -> Endpoint<LogResponse> {
            .send(.put, "/logs/\(segment(id))", body: log)
        }

        public static func deleteLog(_ id: String) -> Endpoint<NoContent> { .send(.delete, "/logs/\(segment(id))") }

        public static func exerciseHistory(name: String, guideId: String? = nil, limit: Int = 20) -> Endpoint<ExerciseHistory> {
            var query = [QueryItem("name", name)]
            if let guideId { query.append(QueryItem("guide_id", guideId)) }
            query.append(QueryItem("limit", String(max(1, limit))))
            return .get("/exercises/history", query: query)
        }

        /// The planned sessions; `404` on a server that does not plan them.
        public static func schedule() -> Endpoint<WorkoutSchedule> { .get("/workouts/schedule") }

        /// Replaces the planned sessions whole, in the phone's zone.
        public static func setSchedule(_ schedule: WorkoutScheduleIn) -> Endpoint<WorkoutSchedule> {
            .send(.put, "/workouts/schedule", body: schedule)
        }
    }

    // MARK: Meals (§9.2). Uploads get 60 s (ARCHITECTURE §6).

    public enum Meals {
        public static func day(_ date: String) -> Endpoint<MealsDay> { .get("/meals", query: [QueryItem("date", date)]) }

        /// A meal without a photo sends `"photo": ""`, as the API writes it; `.keep` only means
        /// something on `PUT`.
        public static func create(_ meal: MealIn, idempotencyKey: String? = nil) -> Endpoint<MealResponse> {
            var body = meal
            if case .keep = body.photo { body.photo = .empty }
            return Endpoint.send(.post, "/meals", body: body, creating: true, timeout: .seconds(60)).reusing(idempotencyKey)
        }

        public static func update(_ id: String, _ meal: MealIn) -> Endpoint<MealResponse> {
            .send(.put, "/meals/\(segment(id))", body: meal, timeout: .seconds(60))
        }

        public static func delete(_ id: String) -> Endpoint<NoContent> { .send(.delete, "/meals/\(segment(id))") }

        public static func estimate(_ id: String) -> Endpoint<MealResponse> {
            .send(.post, "/meals/\(segment(id))/estimate")
        }

        public static func correctEstimate(_ id: String, _ correction: EstimateCorrection) -> Endpoint<MealResponse> {
            .send(.put, "/meals/\(segment(id))/estimate", body: correction)
        }

        /// A new advice on the day (`202`); the one it has stays until the new one is written.
        public static func advise(_ date: String) -> Endpoint<MealAdviceResponse> {
            .send(.post, "/meals/advice", query: [QueryItem("date", date)])
        }
    }

    // MARK: Requests to the assistant (§9.5)

    public enum Assistant {
        /// The user's own words; the assistant answers in WhatsApp. Carries an `Idempotency-Key`, so a
        /// request sent again from the outbox is asked once.
        public static func send(_ text: String, idempotencyKey: String? = nil) -> Endpoint<AssistantRequestResponse> {
            Endpoint.send(.post, "/assistant/requests", body: AssistantRequestIn(text: text), creating: true).reusing(idempotencyKey)
        }

        public static func get(_ id: String) -> Endpoint<AssistantRequestResponse> { .get("/assistant/requests/\(segment(id))") }
    }

    // MARK: Chat (§20)

    public enum Chat {
        /// The app's thread and the other chats set up, with what waits in each.
        public static func overview() -> Endpoint<ChatOverview> { .get("/chat") }

        /// The latest `limit` messages, or the page before `before`, or what came after `after`;
        /// oldest first.
        public static func messages(before: Int? = nil, after: Int? = nil, limit: Int = 50) -> Endpoint<ChatMessagesPage> {
            var query = [QueryItem("limit", String(min(100, max(1, limit))))]
            if let before { query.append(QueryItem("before", String(before))) }
            if let after { query.append(QueryItem("after", String(after))) }
            return .get("/chat/messages", query: query)
        }

        /// The user's own words and files. Never through the outbox: a message the user sees go
        /// out is sent now or stays in the composer.
        public static func send(_ message: ChatMessageIn, idempotencyKey: String? = nil) -> Endpoint<ChatSent> {
            Endpoint.send(.post, "/chat/messages", body: message, creating: true, timeout: .seconds(60)).reusing(idempotencyKey)
        }

        public static func turn(_ id: String) -> Endpoint<ChatTurnResponse> { .get("/chat/turns/\(segment(id))") }

        public static func cancel(turn id: String) -> Endpoint<ChatTurnResponse> {
            .send(.post, "/chat/turns/\(segment(id))/cancel")
        }

        /// What waits for the user's go: `lineup`, another thread, or `all`.
        public static func proposals(thread: String = ChatThread.lineup) -> Endpoint<ChatProposalsResponse> {
            .get("/chat/proposals", query: [QueryItem("thread", thread)])
        }

        public static func approve(_ selection: ChatProposalSelection, idempotencyKey: String? = nil) -> Endpoint<ChatOutcomeResponse> {
            Endpoint.send(.post, "/chat/proposals/approve", body: selection, creating: true).reusing(idempotencyKey)
        }

        public static func decline(_ selection: ChatProposalSelection, idempotencyKey: String? = nil) -> Endpoint<ChatOutcomeResponse> {
            Endpoint.send(.post, "/chat/proposals/decline", body: selection.declining, creating: true).reusing(idempotencyKey)
        }

        public static func choose(_ id: String, selected: [String]) -> Endpoint<ChatChoiceResponse> {
            .send(.post, "/chat/choices/\(segment(id))", body: ChatChoiceAnswer(selected: selected))
        }

        public static func file(_ sha256: String) -> Endpoint<Data> {
            Endpoint(method: .get, path: "/chat/files/\(segment(sha256))", timeout: .seconds(60), accept: "*/*", decode: { $0 })
        }

        /// `GET /chat/events`: kept open, read line by line (`HubClientProtocol.lines`).
        public static func events(after seq: Int?) -> RequestDescriptor {
            RequestDescriptor(
                method: .get, path: "/chat/events", query: seq.map { [QueryItem("after", String($0))] } ?? [],
                timeoutSeconds: 3600, accept: "text/event-stream")
        }
    }

    // MARK: Images (§9.4), fetched with the bearer token and stored by `ImageStore`.

    public enum Images {
        /// `name` as the guide holds it: `images/<sha256>.<ext>` or the bare file name.
        public static func guide(_ name: String) -> Endpoint<Data> {
            let file = name.hasPrefix("images/") ? String(name.dropFirst("images/".count)) : name
            return .raw("/images/\(segment(file))")
        }

        public static func mealPhoto(_ name: String) -> Endpoint<Data> { .raw("/meal-photos/\(segment(name))") }
    }

    // MARK: Knowledge base (§14.4)

    public enum Knowledge {
        /// The app always asks for `all` and filters on the device.
        public static func graph(space: Scope = .all) -> Endpoint<KBGraphResponse> {
            .get("/kb/graph", query: [QueryItem("space", space.rawValue)])
        }

        public static func note(_ id: String) -> Endpoint<KBNoteDetail> { .get("/kb/notes/\(segment(id))") }

        public static func search(
            _ text: String, limit: Int = 12, space: Scope = .all, types: [String] = [],
            includeExpired: Bool = false, mode: KBSearchMode = .auto
        ) -> Endpoint<KBSearchResults> {
            var query = [
                QueryItem("q", String(text.prefix(200))), QueryItem("limit", String(clamp(limit, 1, 30))),
                QueryItem("space", space.rawValue),
            ]
            query += types.map { QueryItem("type", $0) }
            query.append(QueryItem("expired", includeExpired ? "1" : "0"))
            query.append(QueryItem("mode", mode.rawValue))
            return .get("/kb/search", query: query)
        }
    }
}

public enum SessionKindFilter: String, Sendable, Hashable {
    case interactive, automation, all
}

extension Endpoint {
    fileprivate func reusing(_ key: String?) -> Endpoint {
        guard let key else { return self }
        return idempotencyKey(key)
    }
}

private func clamp(_ value: Int, _ low: Int, _ high: Int) -> Int { min(max(value, low), high) }

// Where the user is (§15): what the iPhone sends, never read back by the app; the places
// and the tasks waiting for them, which the app lists and changes.
extension Routes {
    public enum Location {
        public static func zones() -> Endpoint<LocationZonesResponse> { .get("/location/zones") }
        public static func update(_ fix: LocationFix) -> Endpoint<LocationResponse> { .send(.put, "/location", body: fix) }
        public static func transition(_ transition: ZoneTransitionIn) -> Endpoint<LocationResponse> {
            .send(.post, "/location/transitions", body: transition)
        }
        public static func forget() -> Endpoint<NoContent> { .send(.delete, "/location") }
        /// The last known position and the latest crossings, for « Dernière position connue »
        /// only: never cached. An older hub answers `404` or `405`.
        public static func current() -> Endpoint<LocationResponse> { .get("/location") }
        /// A page of stays, newest first, for « Mes positions » only: never cached. Without a
        /// period, the last three days.
        public static func history(from: Date? = nil, to: Date? = nil, limit: Int? = nil) -> Endpoint<LocationHistoryPage> {
            var query: [QueryItem] = []
            if let from { query.append(QueryItem("from", Instant.format(from))) }
            if let to { query.append(QueryItem("to", Instant.format(to))) }
            if let limit { query.append(QueryItem("limit", String(limit))) }
            return .get("/location/history", query: query)
        }
        public static func historySettings() -> Endpoint<LocationHistorySettings> { .get("/location/settings") }
        public static func setHistorySettings(days: Int) -> Endpoint<LocationHistorySettings> {
            .send(.put, "/location/settings", body: LocationHistorySettingsForm(historyDays: days))
        }
        /// After how many hours of silence a phone on regular tracking is said lost; 0: never.
        public static func setLostPhoneHours(_ hours: Int) -> Endpoint<LocationHistorySettings> {
            .send(.put, "/location/settings", body: LocationHistorySettingsForm(lostPhoneHours: hours))
        }

        public static func addZone(_ place: LocationPlaceForm, idempotencyKey: String? = nil) -> Endpoint<LocationZoneResponse> {
            Endpoint.send(.post, "/location/zones", body: place, creating: true).reusing(idempotencyKey)
        }

        public static func updateZone(_ id: String, _ place: LocationPlaceForm) -> Endpoint<LocationZoneResponse> {
            .send(.put, "/location/zones/\(segment(id))", body: place)
        }

        public static func deleteZone(_ id: String) -> Endpoint<NoContent> { .send(.delete, "/location/zones/\(segment(id))") }

        public static func tasks() -> Endpoint<ZoneTasksResponse> { .get("/location/tasks") }

        public static func addTask(_ task: ZoneTaskForm, idempotencyKey: String? = nil) -> Endpoint<ZoneTaskResponse> {
            Endpoint.send(.post, "/location/tasks", body: task, creating: true).reusing(idempotencyKey)
        }

        public static func updateTask(_ id: String, _ task: ZoneTaskForm, rev: String?) -> Endpoint<ZoneTaskResponse> {
            Endpoint.send(.put, "/location/tasks/\(segment(id))", body: task).ifMatch(rev)
        }

        /// Turns a task, or the hub's departure check, on or off without changing it.
        public static func setTaskEnabled(_ id: String, _ enabled: Bool) -> Endpoint<ZoneTaskResponse> {
            .send(.put, "/location/tasks/\(segment(id))/enabled", body: ZoneTaskSwitch(enabled: enabled))
        }

        /// Starts the task now, as if its place had just been entered or left: to try it.
        public static func runTask(_ id: String) -> Endpoint<ZoneTaskRunResponse> {
            .send(.post, "/location/tasks/\(segment(id))/run")
        }

        public static func deleteTask(_ id: String, rev: String?) -> Endpoint<NoContent> {
            Endpoint.send(.delete, "/location/tasks/\(segment(id))").ifMatch(rev)
        }
    }
}

// What the assistant does by herself, set in Réglages › Assistant: the emails she follows up, the home
// sentinel, and the standing approvals. Their writes are safe to repeat (`PATCH`, `PUT`,
// `DELETE`): only a new grant carries an `Idempotency-Key`, and none takes `If-Match`.
extension Routes {
    public enum FollowUps {
        public static func list() -> Endpoint<FollowUpsResponse> { .get("/followups") }

        public static func settings() -> Endpoint<FollowUpSettings> { .get("/followups/settings") }

        public static func updateSettings(_ update: FollowUpSettingsUpdate) -> Endpoint<FollowUpSettings> {
            .send(.put, "/followups/settings", body: update)
        }

        public static func change(_ id: String, _ change: FollowUpChange) -> Endpoint<FollowUpResponse> {
            .send(.patch, "/followups/\(segment(id))", body: change)
        }
    }

    public enum Sentinel {
        public static func overview() -> Endpoint<SentinelOverview> { .get("/sentinel") }

        public static func setRule(_ id: String, enabled: Bool) -> Endpoint<SentinelRuleResponse> {
            .send(.patch, "/sentinel/rules/\(segment(id))", body: SentinelRuleSwitch(enabled: enabled))
        }

        public static func devices() -> Endpoint<NetworkDevicesResponse> { .get("/sentinel/devices") }

        public static func updateDevice(_ mac: String, _ update: NetworkDeviceUpdate) -> Endpoint<NetworkDeviceResponse> {
            .send(.patch, "/sentinel/devices/\(segment(mac))", body: update)
        }

        /// Its next sighting is a new device again, alerted.
        public static func forgetDevice(_ mac: String) -> Endpoint<NoContent> {
            .send(.delete, "/sentinel/devices/\(segment(mac))")
        }
    }

    public enum Autonomy {
        public static func overview() -> Endpoint<AutonomyOverview> { .get("/autonomy") }

        public static func settings() -> Endpoint<AutonomySettings> { .get("/autonomy/settings") }

        public static func updateSettings(_ update: AutonomySettingsUpdate) -> Endpoint<AutonomySettings> {
            .send(.put, "/autonomy/settings", body: update)
        }

        /// `201` with the new grant, `200` with the one already there.
        public static func grant(_ form: GrantForm, idempotencyKey: String? = nil) -> Endpoint<GrantResponse> {
            Endpoint.send(.post, "/autonomy/grants", body: form, creating: true).reusing(idempotencyKey)
        }

        /// The assistant asks every time again, and never asks about that pattern again.
        public static func revoke(_ id: String) -> Endpoint<NoContent> { .send(.delete, "/autonomy/grants/\(segment(id))") }
    }

    /// The Mails screen (§25): the mail rules, the offers, what they did and its undo. The hub
    /// writes the sentences (`rule`, `question`, `done`) in the app's language.
    public enum MailAutomations {
        private static let language = [QueryItem("lang", "fr")]

        public static func rules() -> Endpoint<MailRulesPage> { .get("/mail/automations/rules", query: language) }

        /// Paused, a rule is kept and applies to nothing.
        public static func setEnabled(_ id: String, _ enabled: Bool) -> Endpoint<MailRuleResponse> {
            .send(.patch, "/mail/automations/rules/\(segment(id))", body: MailRuleSwitch(enabled: enabled), query: language)
        }

        /// Taken back for good: never offered again. `204`, also when it is gone already.
        public static func delete(_ id: String) -> Endpoint<NoContent> { .send(.delete, "/mail/automations/rules/\(segment(id))") }

        /// Yes makes the sender's rule (the one already there when it was), no declines it for good.
        public static func answer(offer id: String, accept: Bool, idempotencyKey: String? = nil) -> Endpoint<MailOfferResult> {
            Endpoint.send(
                .post, "/mail/automations/offers/\(segment(id))", body: MailOfferAnswer(accept: accept), query: language,
                creating: true
            ).reusing(idempotencyKey)
        }

        public static func activity() -> Endpoint<MailActivityPage> { .get("/mail/automations/activity", query: language) }

        /// The email filed goes back where it came from, the flag comes off; nothing is deleted.
        public static func undo(_ id: String) -> Endpoint<MailActionResponse> {
            .send(.post, "/mail/automations/activity/\(segment(id))/undo", body: [String: String](), query: language)
        }
    }

    /// The Activity screen (§30): long-term goals and this week at a glance.
    public enum Goals {
        public static func list() -> Endpoint<GoalsPage> { .get("/goals") }

        public static func activity() -> Endpoint<ActivityPage> { .get("/activity") }

        /// Carries an `Idempotency-Key`, so a retry makes it once.
        public static func create(_ input: GoalInput, idempotencyKey: String? = nil) -> Endpoint<GoalResponse> {
            Endpoint.send(.post, "/goals", body: input, creating: true).reusing(idempotencyKey)
        }

        /// Only the fields sent change; the metric never does.
        public static func update(_ id: String, _ input: GoalInput) -> Endpoint<GoalResponse> {
            .send(.put, "/goals/\(segment(id))", body: input)
        }

        public static func delete(_ id: String) -> Endpoint<NoContent> { .send(.delete, "/goals/\(segment(id))") }
    }

    /// Apple Health (§32): what the app reads from Health on an iPhone or iPad, type by type as the
    /// person allows it, sent to this hub only. A sample is kept under its id, so every write here
    /// is safe to send again.
    public enum Health {
        public static func page() -> Endpoint<HealthPage> { .get("/health") }

        /// At most `HealthPage.maxBatch` samples; `{"stored": n}` whether they were new or not.
        public static func samples(_ batch: HealthSampleBatch) -> Endpoint<HealthStored> {
            .send(.post, "/health/samples", body: batch, timeout: .seconds(60))
        }

        /// The samples the person deleted in Health; an id the hub never had is ignored.
        public static func deleted(_ ids: HealthDeleted) -> Endpoint<HealthDeletedCount> {
            .send(.post, "/health/deleted", body: ids)
        }

        /// What the hub holds of these types is gone for good (all of them without `types`): the
        /// person turned them off.
        public static func forget(_ types: [HealthDataType] = []) -> Endpoint<NoContent> {
            let query = types.isEmpty ? [] : [QueryItem("types", types.map(\.rawValue).joined(separator: ","))]
            return .send(.delete, "/health", query: query)
        }
    }

    /// Projects (§33): plans of dated steps, and the goals as measured projects.
    public enum Projects {
        public static func list() -> Endpoint<ProjectsPage> { .get("/projects") }

        /// Carries an `Idempotency-Key`, so a retry makes it once.
        public static func create(_ input: PlanInput, idempotencyKey: String? = nil) -> Endpoint<PlanResponse> {
            Endpoint.send(.post, "/projects", body: input, creating: true).reusing(idempotencyKey)
        }

        /// Only the fields sent change; `steps` is the list of drafts wanted.
        public static func update(_ id: String, _ input: PlanInput) -> Endpoint<PlanResponse> {
            .send(.put, "/projects/\(segment(id))", body: input)
        }

        public static func delete(_ id: String) -> Endpoint<NoContent> { .send(.delete, "/projects/\(segment(id))") }

        /// The drafts named become reminders; the digests bind the go to what was displayed
        /// (`409 steps_changed` when a step changed since). Carries an `Idempotency-Key`.
        public static func validate(_ id: String, _ input: ValidateInput, idempotencyKey: String? = nil)
            -> Endpoint<PlanResponse>
        {
            Endpoint.send(.post, "/projects/\(segment(id))/validate", body: input, creating: true).reusing(idempotencyKey)
        }

        public static func finishStep(_ id: String, step: String, done: Bool = true) -> Endpoint<PlanResponse> {
            .send(.post, "/projects/\(segment(id))/steps/\(segment(step))/done", body: StepDoneInput(done: done))
        }
    }

    /// The Watches screen (§26): searches and prices followed across sites. The hub sends data
    /// only; the app writes the words.
    public enum Watches {
        public static func list() -> Endpoint<WatchesPage> { .get("/watches") }

        public static func detail(_ id: String) -> Endpoint<WatchResponse> { .get("/watches/\(segment(id))") }

        /// Its first look runs within a minute. Carries an `Idempotency-Key`, so a retry makes it once.
        public static func create(_ input: WatchInput, idempotencyKey: String? = nil) -> Endpoint<WatchResponse> {
            Endpoint.send(.post, "/watches", body: input, creating: true).reusing(idempotencyKey)
        }

        /// Only the fields sent change; `paused` alone pauses or resumes.
        public static func update(_ id: String, _ input: WatchInput) -> Endpoint<WatchResponse> {
            .send(.patch, "/watches/\(segment(id))", body: input)
        }

        public static func setPaused(_ id: String, _ paused: Bool) -> Endpoint<WatchResponse> {
            update(id, WatchInput(paused: paused))
        }

        /// Gone for good with its offers; `204`, also when it is gone already.
        public static func delete(_ id: String) -> Endpoint<NoContent> { .send(.delete, "/watches/\(segment(id))") }

        /// The user opened it: none of its offers is new any more.
        public static func seen(_ id: String) -> Endpoint<WatchSummaryResponse> {
            .send(.post, "/watches/\(segment(id))/seen", body: [String: String]())
        }
    }

    /// Sending emails (`mail_send`): the mailboxes' switches, the sends, and the cancel of a send
    /// held after its tap. The send itself is a proposal approved alone (`Routes.Chat.approve`).
    public enum MailSend {
        public static func accounts() -> Endpoint<MailSendAccounts> { .get("/mail/send/accounts") }

        /// Off by default; `409 cannot_send` for a mailbox with no way to send.
        public static func setSend(_ account: String, _ on: Bool) -> Endpoint<MailSendAccountResponse> {
            .send(.put, "/mail/send/accounts/\(segment(account))", body: MailSendSwitch(send: on))
        }

        public static func activity() -> Endpoint<MailSendActivity> { .get("/mail/send/activity") }

        /// Nothing is sent; `409 too_late` once it went.
        public static func cancel(hold id: String) -> Endpoint<MailSendHoldResponse> {
            .send(.post, "/mail/send/holds/\(segment(id))/cancel", body: [String: String]())
        }
    }

    /// The Accounts screen (§28): every account the assistant reads and its services. A password
    /// or an authorization code goes to the hub once, in a body; no answer carries a secret.
    public enum Accounts {
        /// Checking a login (IMAP, CalDAV) or exchanging a code takes the hub a few round trips.
        private static let signIn = Duration.seconds(60)

        public static func list() -> Endpoint<AccountsPage> { .get("/accounts") }

        /// `422 sign_in_failed` when the provider refuses the login, `409 exists` when it is listed.
        public static func add(_ form: PasswordAccountForm, idempotencyKey: String? = nil) -> Endpoint<AccountResponse> {
            Endpoint.send(.post, "/accounts", body: form, creating: true, timeout: signIn).reusing(idempotencyKey)
        }

        /// The code Google sent back to this app, exchanged by the hub with its iOS client id.
        public static func addGoogle(_ signIn: GoogleAppSignIn, idempotencyKey: String? = nil) -> Endpoint<AccountResponse> {
            Endpoint.send(.post, "/accounts/oauth/google/app", body: signIn, creating: true, timeout: Self.signIn)
                .reusing(idempotencyKey)
        }

        /// Google's sign-in followed by the hub, for a browser (the web app's).
        public static func startGoogleWeb(_ choices: AccountChoices) -> Endpoint<SignInFlowResponse> {
            .send(.post, "/accounts/oauth/google/web", body: SignInFlowStart(services: choices))
        }

        /// Microsoft's device code: the hub answers the code to type and waits for it.
        public static func startMicrosoft(_ choices: AccountChoices) -> Endpoint<SignInFlowResponse> {
            .send(.post, "/accounts/oauth/microsoft", body: SignInFlowStart(services: choices))
        }

        public static func flow(_ id: String) -> Endpoint<SignInFlowResponse> { .get("/accounts/flows/\(segment(id))") }

        /// The sign-in is given up.
        public static func cancelFlow(_ id: String) -> Endpoint<NoContent> { .send(.delete, "/accounts/flows/\(segment(id))") }

        /// `409 reauthorize` when it needs a permission the sign-in did not give.
        public static func update(_ id: String, _ changes: AccountChanges) -> Endpoint<AccountResponse> {
            .send(.patch, "/accounts/\(segment(id))", body: changes)
        }

        public static func refreshCalendars(_ id: String) -> Endpoint<AccountResponse> {
            .send(.post, "/accounts/\(segment(id))/calendars/refresh", body: [String: String](), timeout: signIn)
        }

        /// Its services stop at once. `204`, also when it is gone already.
        public static func remove(_ id: String) -> Endpoint<NoContent> { .send(.delete, "/accounts/\(segment(id))") }
    }
}

// What the assistant learned about the user (§21) and what it thought about at night (§22).
// Every write answers the whole page (or the night) as it is now, takes no `If-Match` and no
// `Idempotency-Key`: adopting carries the `rev` of the text shown instead, and the rest is
// safe to repeat or answers `404`/`409` once done.
extension Routes {
    public enum Portrait {
        public static func page() -> Endpoint<PortraitPage> { .get("/portrait") }

        /// The waiting portrait, read whole, becomes the one every request reads.
        public static func adopt(_ adoption: PortraitAdoption) -> Endpoint<PortraitPage> {
            .send(.post, "/portrait/adopt", body: adoption)
        }

        /// The waiting portrait is refused.
        public static func drop(rev: String) -> Endpoint<PortraitPage> {
            .send(.post, "/portrait/drop", body: PortraitRev(rev: rev))
        }

        /// No portrait read by the requests any more; one that waits stays.
        public static func forgetAdopted() -> Endpoint<PortraitPage> { .send(.delete, "/portrait/adopted") }

        public static func rewordLine(_ id: String, text: String) -> Endpoint<PortraitPage> {
            .send(.patch, "/portrait/items/\(segment(id))", body: NightText(text: text))
        }

        public static func forgetLine(_ id: String) -> Endpoint<PortraitPage> {
            .send(.delete, "/portrait/items/\(segment(id))")
        }

        public static func rewordFact(_ id: String, text: String) -> Endpoint<PortraitPage> {
            .send(.patch, "/portrait/facts/\(segment(id))", body: NightText(text: text))
        }

        public static func forgetFact(_ id: String) -> Endpoint<PortraitPage> {
            .send(.delete, "/portrait/facts/\(segment(id))")
        }
    }

    public enum Dreams {
        /// `days`: how far back, 1 to 90.
        public static func page(days: Int = 30) -> Endpoint<DreamsPage> {
            .get("/dreams", query: [QueryItem("days", String(days))])
        }

        public static func answerDream(_ night: LocalDay, _ answer: NightAnswer) -> Endpoint<NightResponse> {
            .send(.post, "/dreams/\(night)/answer", body: NightAnswerForm(answer: answer))
        }

        /// `kept`: the memory remembers the fact, with its own guards; `dropped`: never asked again.
        public static func answerFact(_ night: LocalDay, _ id: String, _ answer: NightAnswer) -> Endpoint<NightResponse> {
            .send(.post, "/dreams/\(night)/facts/\(segment(id))", body: NightAnswerForm(answer: answer))
        }

        /// The idea of the morning after `night`.
        public static func answerIdea(_ night: LocalDay, _ answer: NightAnswer) -> Endpoint<NightResponse> {
            .send(.post, "/dreams/\(night)/idea", body: NightAnswerForm(answer: answer))
        }
    }
}
