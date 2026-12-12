import Foundation
import HubAPI
import HubCore
import HubStore
import Observation

/// What became of a write once sent.
enum DevWriteOutcome: Sendable {
    case sent
    /// In the outbox, replayed when the hub can be reached ("En attente d'envoi").
    case queued
}

/// A write applied to the screen at once and sent later: when its undo toast expires, or right
/// away for a write that has no toast. `revert` takes back what it changed.
@MainActor
struct DevWrite {
    let commit: @MainActor () async throws(APIError) -> DevWriteOutcome
    let revert: @MainActor () -> Void
}

/// Pull requests, review requests, pipelines and issues (docs/hub-api.md §7).
///
/// Sync-repo writes (§7.2) are optimistic and go to the outbox when the hub cannot be reached;
/// host actions (§7.3) are sent at once, after the view's confirmation dialog, and never queued.
///
/// What the screen shows is the hub's last answer with the optimistic changes still in flight
/// laid over it, so a refresh during an undo window, or while a write waits in the outbox,
/// never puts a row back in its old state. The changes of writes queued before a relaunch are
/// rebuilt from their outbox entries.
///
/// The shell calls `reconcileOutbox()` after each outbox flush (or `refresh()`, which does it
/// too): a replayed write's change is dropped only once the hub's new answer is loaded, and a
/// write the hub refused is reported in `refused` for a toast.
@Observable @MainActor
final class DevStore {
    private(set) var state: Loadable<DevActivity> = .empty
    /// Items with a write waiting in the outbox ("En attente d'envoi").
    private(set) var pending: Set<String> = []
    /// `GET /dev/builds/{id}`, by run.
    private(set) var runDetails: [String: Loadable<BuildDetail>] = [:]
    /// `GET /dev/prs/{id}/checks/{name}`, by `checkJobKey`.
    private(set) var checkJobs: [String: Loadable<CheckJob>] = [:]
    /// `GET /dev/prs/{id}/files`, by PR.
    private(set) var pullRequestFiles: [String: Loadable<PullRequestFiles>] = [:]
    /// `GET /dev/prs/{id}/conversation`, by PR.
    private(set) var conversations: [String: Loadable<PullRequestConversation>] = [:]
    /// `GET /dev/deployments`: the GitHub deployments waiting for a review, once Pipelines asked.
    private(set) var deployments: Loadable<DeploymentsResponse> = .empty
    private(set) var isRefreshing = false
    /// The last proposal for each request, so the handoff sheet reopens on its text at once.
    private(set) var drafts: [HandoffDraftRequest: HandoffDraft] = [:]
    /// The labels of queued writes the hub refused on replay, until a screen has said so
    /// (`clearRefused()`). Their change is already taken back; the entry stays in the outbox's
    /// failure report (Réglages › Données).
    private(set) var refused: [String] = []

    private let repository: Repository
    /// The hub's answers, before the optimistic changes.
    private var base: Loadable<DevActivity> = .empty
    private var overlays: [Overlay] = []
    /// Items named by the outbox's pending entries, also those queued before a relaunch.
    private var queuedInOutbox: Set<String> = []

    private struct Overlay {
        let id = UUID()
        let item: String
        let label: String
        /// The outbox entry, once the write is queued.
        var entry: String?
        let apply: @MainActor (inout DevActivity) -> Void
    }

    init(repository: Repository) {
        self.repository = repository
    }

    var activity: DevActivity? { state.value }

    func refresh() async {
        await loadBase()
        await reconcileOutbox(reloadsWhenReplayed: false)
        // Read again with the list once a screen asked for them on a hub that has them.
        if deployments.value != nil { await loadDeployments() }
    }

    /// Pull to refresh and ⌘R: asks the hub to read GitHub again, then reloads. Azure DevOps is never
    /// refreshed from the app (DESIGN §4.4); the answer says so in `skipped`.
    @discardableResult
    func refreshNow() async -> RefreshResponse? {
        isRefreshing = true
        defer { isRefreshing = false }
        let answer = try? await repository.client.send(Routes.refresh([.github]))
        await refresh()
        return answer
    }

    /// Matches "En attente d'envoi" and the optimistic changes with the outbox. A write that
    /// left it was replayed or refused: the hub's answer is reloaded first, then its change is
    /// dropped, so the row never flashes back to its old state; a refused one is reported in
    /// `refused`. Writes queued before a relaunch get their change back.
    func reconcileOutbox(reloadsWhenReplayed: Bool = true) async {
        let outbox = repository.stores.outbox
        let entries = await outbox.pending
        let failed = Set(await outbox.failed.map(\.id))
        let live = Set(entries.map(\.id))

        let held = Set(overlays.compactMap(\.entry))
        for entry in entries where !held.contains(entry.id) {
            guard let change = Self.change(replaying: entry) else { continue }
            overlays.append(Overlay(item: change.item, label: entry.label, entry: entry.id, apply: change.apply))
        }

        let gone = overlays.filter { overlay in overlay.entry.map { !live.contains($0) } ?? false }
        if !gone.isEmpty && reloadsWhenReplayed {
            await loadBase()
        }
        let goneIDs = Set(gone.map(\.id))
        overlays.removeAll { goneIDs.contains($0.id) }
        refused += gone.filter { overlay in overlay.entry.map(failed.contains) ?? false }.map(\.label)
        queuedInOutbox = Set(entries.compactMap { Self.item(inPath: $0.path) })
        recompute()
    }

    /// A screen showed the refusals.
    func clearRefused() {
        refused = []
    }

    func loadRun(_ id: String) async {
        await repository.load(Routes.Dev.build(id), current: runDetails[id] ?? .empty) { self.runDetails[id] = $0 }
    }

    /// How often an open GitHub run still going is read again: the hub keeps a read 10 s.
    static let liveRunPoll: Duration = .seconds(15)

    /// Whether a GitHub run's steps may still change: the hub reads them live until it ended.
    func runStepsMove(_ id: String) -> Bool {
        guard let run = run(id), run.host == .github else { return false }
        if let detail = runDetails[id]?.value, detail.live == true {
            return detail.ended != true
        }
        return run.status.isRunning
    }

    /// A GitHub Actions check's job, steps and failed step's log, read by the hub on GitHub.
    func loadCheckJob(pr id: String, check name: String) async {
        let key = Self.checkJobKey(pr: id, check: name)
        await repository.load(Routes.Dev.checkJob(pr: id, check: name), current: checkJobs[key] ?? .empty) {
            self.checkJobs[key] = $0
        }
    }

    func checkJob(pr id: String, check name: String) -> Loadable<CheckJob> {
        checkJobs[Self.checkJobKey(pr: id, check: name)] ?? .empty
    }

    private static func checkJobKey(pr id: String, check name: String) -> String { "\(id)\n\(name)" }

    /// A GitHub PR's changed files and hunks, read by the hub on GitHub at the PR's head.
    func loadFiles(pr id: String) async {
        await repository.load(Routes.Dev.files(pr: id), current: pullRequestFiles[id] ?? .empty) {
            self.pullRequestFiles[id] = $0
        }
    }

    func files(pr id: String) -> Loadable<PullRequestFiles> {
        pullRequestFiles[id] ?? .empty
    }

    /// A GitHub PR's conversation as GitHub shows it now, with the head every action sends back.
    func loadConversation(pr id: String) async {
        await repository.load(Routes.Dev.conversation(pr: id), current: conversations[id] ?? .empty) {
            self.conversations[id] = $0
        }
    }

    func conversation(pr id: String) -> Loadable<PullRequestConversation> {
        conversations[id] ?? .empty
    }

    /// The GitHub deployments waiting for a review (§7.5), as GitHub shows them now.
    func loadDeployments() async {
        await repository.load(Routes.Dev.deployments(), current: deployments) { self.deployments = $0 }
    }

    func deployment(_ id: String) -> Deployment? { deployments.value?.deployment(id) }

    /// Approve or reject at the head shown, never queued. `key` is the sheet's own, so a second
    /// tap sends once. Whatever the answer, the list is read again: a refusal (`head_moved`,
    /// `not_waiting`) means it changed on GitHub.
    func review(deployment id: String, _ request: DeploymentReviewRequest, key: String) async throws(APIError) {
        do throws(APIError) {
            _ = try await repository.client.send(Routes.Dev.reviewDeployment(id, request, idempotencyKey: key))
        } catch {
            if case .server(409, _, _) = error { await loadDeployments() }
            throw error
        }
        // The run goes on: the pipelines are read again, and the deployments with them.
        await refresh()
        if deployments.value == nil { await loadDeployments() }
    }

    // MARK: Lookups

    func pullRequest(_ id: String) -> PullRequest? { activity?.prs.first { $0.id == id } }
    func review(_ id: String) -> ReviewRequest? { activity?.reviews.first { $0.id == id } }
    /// The list's run first: it carries the acks and the latest status; the detail's copy only
    /// stands in when the list does not hold the run.
    func run(_ id: String) -> Build? { activity?.builds.first { $0.id == id } ?? runDetails[id]?.value?.build }
    func issue(_ id: String) -> TrackedIssue? { activity?.issues.first { $0.id == id } }
    func recent(_ id: String) -> RecentPR? { activity?.recent.first { $0.id == id } }

    // MARK: Writes to the sync repo (§7.2)

    func markRead(pr id: String) -> DevWrite {
        write(id, Routes.Dev.markRead(pr: id), label: label(pr: id), change: Change.markRead(pr: id)) {
            (answer: PRResponse, activity) in activity.replace(answer.pr)
        }
    }

    func acknowledge(pr id: String, until: LocalDay?, note: String?, remindOn: LocalMoment?) -> DevWrite {
        let request = AckRequest(until: until, note: note, remindOn: remindOn)
        return write(id, Routes.Dev.ack(pr: id, request), label: label(pr: id), change: Change.acknowledge(pr: id, request, at: HubClock.now)) {
            (answer: PRResponse, activity) in activity.replace(answer.pr)
        }
    }

    func unacknowledge(pr id: String) -> DevWrite {
        write(id, Routes.Dev.unack(pr: id), label: label(pr: id), change: Change.unacknowledge(pr: id)) {
            (answer: PRResponse, activity) in activity.replace(answer.pr)
        }
    }

    func park(pr id: String, why: String?) -> DevWrite {
        write(id, Routes.Dev.park(pr: id, why: why), label: label(pr: id), change: Change.park(pr: id, why: why, at: HubClock.now)) {
            (answer: PRResponse, activity) in activity.replace(answer.pr)
        }
    }

    func unpark(pr id: String) -> DevWrite {
        write(id, Routes.Dev.unpark(pr: id), label: label(pr: id), change: Change.unpark(pr: id)) {
            (answer: PRResponse, activity) in activity.replace(answer.pr)
        }
    }

    /// Acks every PR of `repo` on `host` that needs attention.
    func acknowledgeAll(repo: String, host: DevHost) -> DevWrite {
        write(
            repo, Routes.Dev.ackAll(repo: repo, host: host), label: repo,
            change: Change.acknowledgeAll(repo: repo, host: host, at: HubClock.now)
        ) { answer, activity in
            for pr in answer.prs { activity.replace(pr) }
        }
    }

    func stopWatching(pr id: String) -> DevWrite {
        write(id, Routes.Dev.stopWatching(pr: id), label: label(pr: id), change: Change.stopWatching(pr: id)) { _, activity in
            activity.prs.removeAll { $0.id == id }
        }
    }

    /// "Suivre cette PR": the review becomes a watched PR.
    func track(review id: String) -> DevWrite {
        write(id, Routes.Dev.track(review: id), label: review(id)?.ref ?? id, change: Change.track(review: id)) { answer, activity in
            activity.reviews.removeAll { $0.id == id }
            activity.replace(answer.pr)
        }
    }

    func acknowledge(run id: String, note: String?) -> DevWrite {
        write(id, Routes.Dev.ack(build: id, note: note), label: runLabel(id), change: Change.acknowledge(run: id, note: note, at: HubClock.now)) {
            answer, activity in activity.replace(answer.build)
        }
    }

    func unacknowledge(run id: String) -> DevWrite {
        write(id, Routes.Dev.unack(build: id), label: runLabel(id), change: Change.unacknowledge(run: id)) { answer, activity in
            activity.replace(answer.build)
        }
    }

    func markRead(issue id: String) -> DevWrite {
        write(id, Routes.Dev.markRead(issue: id), label: issue(id)?.ref ?? id, change: Change.markRead(issue: id)) { answer, activity in
            activity.replace(answer.issue)
        }
    }

    func dismiss(issue id: String) -> DevWrite {
        write(id, Routes.Dev.dismiss(issue: id), label: issue(id)?.ref ?? id, change: Change.dismiss(issue: id)) { _, activity in
            activity.issues.removeAll { $0.id == id }
        }
    }

    /// `repo` is `owner/name`.
    func dismissIssues(repo: String) -> DevWrite {
        write(repo, Routes.Dev.dismissIssues(repo: repo), label: repo, change: Change.dismissIssues(repo: repo)) { _, activity in
            activity.issues.removeAll { $0.devRepoPath == repo }
        }
    }

    // MARK: Host actions (§7.3), GitHub only, never queued

    func approve(pr id: String) async throws(APIError) {
        let answer = try await repository.client.send(Routes.Dev.approve(pr: id))
        edit { $0.replace(answer.pr) }
    }

    func merge(pr id: String, method: MergeRequest.Method? = nil) async throws(APIError) {
        let answer = try await repository.client.send(Routes.Dev.merge(pr: id, method: method))
        edit { $0.replace(answer.pr) }
    }

    func rerun(check name: String, pr id: String) async throws(APIError) {
        let answer = try await repository.client.send(Routes.Dev.rerun(check: name, pr: id))
        edit { $0.replace(answer.pr) }
    }

    func rerun(run id: String) async throws(APIError) {
        let answer = try await repository.client.send(Routes.Dev.rerun(build: id))
        edit { $0.replace(answer.build) }
        if let detail = runDetails[id]?.value {
            runDetails[id] = .fresh(BuildDetail(build: answer.build, steps: [], stepsAvailable: detail.stepsAvailable), at: HubClock.now)
        }
    }

    // MARK: A PR's conversation and its actions (§7.4), GitHub only, never queued

    // Each names the head commit shown; a push in between answers `409 head_moved`, nothing is
    // done, and the conversation is read again. After a success, the list is read again too.

    /// `key` is the comment sheet's own, so a second tap on the same text posts once.
    func comment(pr id: String, _ request: PullRequestCommentRequest, key: String) async throws(APIError) {
        do throws(APIError) {
            _ = try await repository.client.send(Routes.Dev.comment(pr: id, request, idempotencyKey: key))
        } catch {
            await reloadAfterRefusal(pr: id, error)
            throw error
        }
        await reloadAfterAction(pr: id)
    }

    func react(pr id: String, head: String, on target: String, _ reaction: PullRequestReaction) async throws(APIError) {
        do throws(APIError) {
            _ = try await repository.client.send(
                Routes.Dev.react(pr: id, PullRequestReactionRequest(head: head, on: target, content: reaction)))
        } catch {
            await reloadAfterRefusal(pr: id, error)
            throw error
        }
        await loadConversation(pr: id)
    }

    /// `draft` false: ready for review; true: back to draft.
    func setDraft(pr id: String, head: String, draft: Bool) async throws(APIError) {
        let answer: PRResponse
        do throws(APIError) {
            answer = try await repository.client.send(Routes.Dev.ready(pr: id, PullRequestReadyRequest(head: head, draft: draft)))
        } catch {
            await reloadAfterRefusal(pr: id, error)
            throw error
        }
        edit { $0.replace(answer.pr) }
        await reloadAfterAction(pr: id)
    }

    func setState(pr id: String, head: String, _ state: PullRequestStateRequest.State) async throws(APIError) {
        let answer: PRResponse
        do throws(APIError) {
            answer = try await repository.client.send(Routes.Dev.state(pr: id, PullRequestStateRequest(head: head, state: state)))
        } catch {
            await reloadAfterRefusal(pr: id, error)
            throw error
        }
        edit { $0.replace(answer.pr) }
        await reloadAfterAction(pr: id)
    }

    private func reloadAfterAction(pr id: String) async {
        await loadConversation(pr: id)
        await refresh()
    }

    /// A push came in between: what the screen shows is read again, the files too.
    private func reloadAfterRefusal(pr id: String, _ error: APIError) async {
        guard Self.isHeadMoved(error) else { return }
        await loadConversation(pr: id)
        if pullRequestFiles[id] != nil { await loadFiles(pr: id) }
    }

    /// `409 head_moved`: the PR got a push after the head the app sent.
    static func isHeadMoved(_ error: APIError) -> Bool {
        if case .server(_, "head_moved"?, _) = error { return true }
        return false
    }

    // MARK: The handoff sheet (docs/hub-api.md §6.2)

    /// The server's proposed note; nothing is written.
    func draft(_ request: HandoffDraftRequest) async throws(APIError) -> HandoffDraft {
        let draft = try await repository.client.send(Routes.Handoffs.draft(request))
        drafts[request] = draft
        return draft
    }

    /// Writes the unsigned note. `true` when it went out at once, `false` when it waits in the
    /// outbox.
    func createHandoff(_ handoff: NewHandoff) async throws(APIError) -> Bool {
        switch try await repository.send(Routes.Handoffs.create(handoff), label: handoff.title) {
        case .sent: true
        case .queued: false
        }
    }

    // MARK: The send-to-session sheet (docs/hub-api.md §8.4)

    /// The hub's message for the item's session and where it would go; nothing is queued.
    func sessionDraft(_ request: SessionMessageDraftRequest) async throws(APIError) -> SessionMessageDraft {
        try await repository.client.send(Routes.SessionMessages.draft(request))
    }

    /// The user's tap: the message to the session, or a new session started for it. Never
    /// through the outbox (a message waiting on the phone would reach the session late and
    /// unseen); `key` is the sheet's own, so a second tap queues nothing more. `permissionMode`
    /// is the draft's, sent as is (`plan` for a question about a hunk).
    func sendToSession(
        _ text: String, to target: SessionMessageDraft.Target, key: String, permissionMode: String? = nil
    ) async throws(APIError) -> SessionMessageQueued? {
        switch target {
        case .session(let session):
            try await repository.client.send(
                Routes.SessionMessages.send(
                    SessionMessageSend(sessionID: session.id, text: text, permissionMode: permissionMode), idempotencyKey: key))
        case .start(let start):
            try await repository.client.send(
                Routes.SessionMessages.start(
                    SessionMessageStart(
                        machine: start.machine, repo: start.repo, branch: start.branch, text: text, permissionMode: permissionMode),
                    idempotencyKey: key))
        case .nowhere:
            nil
        }
    }

    // MARK: Plumbing

    private func loadBase() async {
        await repository.load(.dev, Routes.Dev.activity(), current: base) { value in
            self.base = value
            self.recompute()
        }
    }

    /// Folds a hub answer into the last answer.
    private func edit(_ change: (inout DevActivity) -> Void) {
        base = base.map { value in
            var copy = value
            change(&copy)
            return copy
        }
        recompute()
    }

    private func recompute() {
        let overlays = overlays
        state = base.map { value in
            var copy = value
            for overlay in overlays { overlay.apply(&copy) }
            return copy
        }
        pending = queuedInOutbox.union(overlays.filter { $0.entry != nil }.map(\.item))
    }

    private func label(pr id: String) -> String { pullRequest(id)?.ref ?? id }
    private func runLabel(_ id: String) -> String { run(id)?.runTitle ?? id }

    /// An optimistic change, its write, and how the hub's answer folds back in.
    private func write<Response: Sendable>(
        _ item: String, _ endpoint: Endpoint<Response>, label: String,
        change: @escaping @MainActor (inout DevActivity) -> Void,
        merge: @escaping @MainActor (Response, inout DevActivity) -> Void
    ) -> DevWrite {
        let overlay = Overlay(item: item, label: label, apply: change)
        overlays.append(overlay)
        recompute()
        return DevWrite { [self] () async throws(APIError) -> DevWriteOutcome in
            switch try await repository.send(endpoint, label: label) {
            case .sent(let answer):
                overlays.removeAll { $0.id == overlay.id }
                edit { merge(answer, &$0) }
                return .sent
            case .queued(let entry):
                if let index = overlays.firstIndex(where: { $0.id == overlay.id }) {
                    overlays[index].entry = entry.id
                }
                recompute()
                return .queued
            }
        } revert: { [self] in
            overlays.removeAll { $0.id == overlay.id }
            recompute()
        }
    }

    /// `/dev/prs/<id>/ack` → `<id>`; the repo-wide writes name no item.
    static func item(inPath path: String) -> String? {
        let parts = path.split(separator: "/", omittingEmptySubsequences: true)
        guard parts.count >= 3, parts[0] == "dev", ["prs", "reviews", "builds", "issues"].contains(parts[1]) else { return nil }
        let id = String(parts[2])
        guard id != "ack-all" else { return nil }
        return id.removingPercentEncoding ?? id
    }

    /// The optimistic change of a queued write, read back from its outbox entry after a
    /// relaunch. `item` names what "En attente d'envoi" marks (the repo for repo-wide writes).
    static func change(replaying entry: Outbox.Entry) -> (item: String, apply: @MainActor (inout DevActivity) -> Void)? {
        let parts = entry.path.split(separator: "/", omittingEmptySubsequences: true).map { String($0).removingPercentEncoding ?? String($0) }
        guard parts.count >= 2, parts[0] == "dev" else { return nil }
        let decoder = HubJSON.decoder()
        func body<Body: Decodable>(_ type: Body.Type) -> Body? { entry.body.flatMap { try? decoder.decode(type, from: $0) } }
        let at = entry.createdAt
        switch (entry.method, parts.dropFirst().joined(separator: "/")) {
        case (.post, "prs/ack-all"):
            guard let request = body(AckAllRequest.self) else { return nil }
            return (request.repo, Change.acknowledgeAll(repo: request.repo, host: request.host, at: at))
        case (.delete, "issues"):
            guard let repo = entry.query.first(where: { $0.name == "repo" })?.value else { return nil }
            return (repo, Change.dismissIssues(repo: repo))
        default:
            break
        }
        guard parts.count >= 3 else { return nil }
        let id = parts[2]
        let action = parts.count > 3 ? parts[3] : nil
        let apply: (@MainActor (inout DevActivity) -> Void)? =
            switch (entry.method, parts[1], action) {
            case (.post, "prs", "read"): Change.markRead(pr: id)
            case (.put, "prs", "ack"): Change.acknowledge(pr: id, body(AckRequest.self) ?? AckRequest(), at: at)
            case (.delete, "prs", "ack"): Change.unacknowledge(pr: id)
            case (.put, "prs", "park"): Change.park(pr: id, why: body(ParkRequest.self)?.why, at: at)
            case (.delete, "prs", "park"): Change.unpark(pr: id)
            case (.delete, "prs", nil): Change.stopWatching(pr: id)
            case (.post, "reviews", "track"): Change.track(review: id)
            case (.put, "builds", "ack"): Change.acknowledge(run: id, note: body(BuildAckRequest.self)?.note, at: at)
            case (.delete, "builds", "ack"): Change.unacknowledge(run: id)
            case (.post, "issues", "read"): Change.markRead(issue: id)
            case (.delete, "issues", nil): Change.dismiss(issue: id)
            default: nil
            }
        return apply.map { (id, $0) }
    }

    /// What each sync-repo write changes on screen before the hub answers.
    private enum Change {
        static func pr(_ id: String, _ change: @escaping @MainActor (inout PullRequest) -> Void) -> @MainActor (inout DevActivity) -> Void {
            { activity in
                guard let index = activity.prs.firstIndex(where: { $0.id == id }) else { return }
                change(&activity.prs[index])
            }
        }

        static func run(_ id: String, _ change: @escaping @MainActor (inout Build) -> Void) -> @MainActor (inout DevActivity) -> Void {
            { activity in
                guard let index = activity.builds.firstIndex(where: { $0.id == id }) else { return }
                change(&activity.builds[index])
            }
        }

        static func markRead(pr id: String) -> @MainActor (inout DevActivity) -> Void {
            pr(id) { pr in
                pr.unread = 0
                pr.settle()
            }
        }

        static func acknowledge(pr id: String, _ request: AckRequest, at: Date) -> @MainActor (inout DevActivity) -> Void {
            let ack = Ack(until: request.until, note: request.note ?? "", at: at)
            return pr(id) { pr in
                pr.ack = ack
                pr.settle()
            }
        }

        static func unacknowledge(pr id: String) -> @MainActor (inout DevActivity) -> Void {
            pr(id) { pr in
                pr.ack = nil
                pr.settle()
            }
        }

        static func park(pr id: String, why: String?, at: Date) -> @MainActor (inout DevActivity) -> Void {
            let parked = Parked(at: at, why: why)
            return pr(id) { pr in
                pr.parked = parked
                pr.settle()
            }
        }

        static func unpark(pr id: String) -> @MainActor (inout DevActivity) -> Void {
            pr(id) { pr in
                pr.parked = nil
                pr.settle()
            }
        }

        static func acknowledgeAll(repo: String, host: DevHost?, at: Date) -> @MainActor (inout DevActivity) -> Void {
            let ack = Ack(note: "", at: at)
            return { activity in
                for index in activity.prs.indices
                where activity.prs[index].repo == repo && activity.prs[index].attention
                    && (host == nil || activity.prs[index].host == host) {
                    activity.prs[index].ack = ack
                    activity.prs[index].settle()
                }
            }
        }

        static func stopWatching(pr id: String) -> @MainActor (inout DevActivity) -> Void {
            { $0.prs.removeAll { $0.id == id } }
        }

        static func track(review id: String) -> @MainActor (inout DevActivity) -> Void {
            { $0.reviews.removeAll { $0.id == id } }
        }

        static func acknowledge(run id: String, note: String?, at: Date) -> @MainActor (inout DevActivity) -> Void {
            let ack = Ack(note: note ?? "", at: at)
            return run(id) { run in
                run.ack = ack
                run.attention = false
                run.tone = .quiet
            }
        }

        static func unacknowledge(run id: String) -> @MainActor (inout DevActivity) -> Void {
            run(id) { run in
                run.ack = nil
                run.attention = run.status == .failed
                run.tone = run.status == .failed ? .attention : run.tone
            }
        }

        static func markRead(issue id: String) -> @MainActor (inout DevActivity) -> Void {
            { activity in
                guard let index = activity.issues.firstIndex(where: { $0.id == id }) else { return }
                activity.issues[index].unread = 0
            }
        }

        static func dismiss(issue id: String) -> @MainActor (inout DevActivity) -> Void {
            { $0.issues.removeAll { $0.id == id } }
        }

        static func dismissIssues(repo: String) -> @MainActor (inout DevActivity) -> Void {
            { $0.issues.removeAll { $0.devRepoPath == repo } }
        }
    }
}

extension DevActivity {
    mutating func replace(_ pr: PullRequest) {
        if let index = prs.firstIndex(where: { $0.id == pr.id }) {
            prs[index] = pr
        } else {
            prs.append(pr)
        }
    }

    mutating func replace(_ build: Build) {
        if let index = builds.firstIndex(where: { $0.id == build.id }) { builds[index] = build }
    }

    mutating func replace(_ issue: TrackedIssue) {
        if let index = issues.firstIndex(where: { $0.id == issue.id }) { issues[index] = issue }
    }
}

extension PullRequest {
    /// The attention, merge and tone rules of docs/hub-api.md §7.1, applied to an optimistic
    /// change until the hub's answer replaces the PR.
    mutating func settle(today: LocalDay = HubClock.today(in: .current)) {
        let humanComment = unread > 0 && changes.contains { $0.isHumanComment }
        let acked = ack.map { ack in ack.untilDay.map { $0 >= today } ?? true } ?? false
        attention = (waitingCode.isOurs || conflicts || humanComment) && parked == nil && !acked && !reviewed && !status.isFinal
        canMerge = waitingCode == .merge && !conflicts && !status.isFinal
        if status.isFinal || parked != nil || acked {
            tone = .quiet
        } else if attention {
            tone = .attention
        } else if canMerge {
            tone = .ok
        } else {
            tone = waitingCode.tone
        }
    }
}
