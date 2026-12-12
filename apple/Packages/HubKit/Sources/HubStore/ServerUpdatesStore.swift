import Foundation
import HubAPI
import HubCore
import Observation

/// Réglages › Mises à jour and the offer of a new release (hub-api.md §24, docs/updates.md): what
/// the server runs and the release waiting, the mode, the install and its live status, the look
/// for a release when the app comes back, and "Pas maintenant" remembered per version.
///
/// A server without the routes (`404 not_found`) is "not on this server": the section hides.
/// `POST /updates/check` is newer than the rest: its `404` falls back to `GET /updates`.
@Observable @MainActor
public final class ServerUpdatesStore {
    public enum Presence: Hashable, Sendable {
        case unknown
        /// The server has no updates routes: an older one, or one that does not follow releases.
        case absent
        case present
    }

    /// What a write or a look could not do, for the screen to say in its words.
    public enum Problem: Hashable, Sendable {
        /// Another release came out, or this one is already running: it was read again.
        case notLatest
        /// This server is updated by hand.
        case notSetUp
        /// An update is already under way.
        case busy
        /// The server could not write the install request.
        case refused
        case error(APIError)
    }

    public private(set) var updates: ServerUpdates?
    public private(set) var presence: Presence = .unknown
    /// A read, a look or a choice of mode is on its way.
    public private(set) var isWorking = false
    public private(set) var problem: Problem?
    /// The release the app offers on its own (the sheet), until the person answers.
    public private(set) var proposal: ServerRelease?
    public private(set) var declined: Set<String>
    /// The end of an install this app followed: news whatever its date.
    private var finishedHere: UpdateStatus?
    /// The server version that answered `404` to `POST /updates/check`.
    private var dailyOnlyVersion: String?

    /// Told once when an install ends, whatever its end (`done`, `rolled_back`, `failed`, `broken`).
    @ObservationIgnored public var onFinish: (@MainActor (UpdateStatus) -> Void)?

    @ObservationIgnored private let client: any HubClientProtocol
    @ObservationIgnored private let isOffered: @MainActor () -> Bool
    @ObservationIgnored private let proposes: Bool
    @ObservationIgnored private let defaults: UserDefaults
    @ObservationIgnored private let now: @Sendable () -> Date
    @ObservationIgnored private let pollInterval: Duration
    @ObservationIgnored private let installDeadline: Duration
    @ObservationIgnored private var following: Task<Void, Never>?
    @ObservationIgnored private var followID = 0

    nonisolated static let declinedKey = "lineup.updates.declined"
    nonisolated static let checkedKey = "lineup.updates.checked-at"
    nonisolated static let dailyOnlyKey = "lineup.updates.daily-only"
    nonisolated static let resultIsNewsFor: TimeInterval = 24 * 3600

    /// - Parameters:
    ///   - isOffered: whether the hub's `/about` says it has the updates (API level 2).
    ///   - proposes: whether a release found in the foreground is offered on its own (the sheet);
    ///     off on the demo hub, which always has one waiting, unless a test asks for it.
    public init(
        client: any HubClientProtocol, isOffered: @escaping @MainActor () -> Bool, proposes: Bool = true,
        defaults: UserDefaults = .standard, now: @escaping @Sendable () -> Date = { Date() },
        pollInterval: Duration = .seconds(3), installDeadline: Duration = .seconds(15 * 60)
    ) {
        self.client = client
        self.isOffered = isOffered
        self.proposes = proposes
        self.defaults = defaults
        self.now = now
        self.pollInterval = pollInterval
        self.installDeadline = installDeadline
        declined = Set(defaults.stringArray(forKey: Self.declinedKey) ?? [])
        dailyOnlyVersion = defaults.string(forKey: Self.dailyOnlyKey)
    }

    /// The section shows: the hub says it has updates and has not answered `404 not_found`.
    public var isAvailable: Bool { presence != .absent && isOffered() }

    /// An install is under way: its state, the first one before the server says more.
    public var installState: UpdateStatus.State? {
        guard let updates, updates.isInstalling else { return nil }
        if let state = updates.status?.state, !state.isFinal, state != .unknown { return state }
        return .fetching
    }

    /// How the last install ended, while it is news: the server keeps its last status for good.
    /// Shown when this app followed it to its end, when the server wrote it less than a day ago,
    /// or, for an install that did not end in `done`, while that release is still the one offered.
    public var lastResult: UpdateStatus? {
        guard let status = updates?.status, status.state.isFinal, installState == nil else { return nil }
        if status == finishedHere || status.isRecent(now: now(), window: Self.resultIsNewsFor) { return status }
        if status.state != .done, let version = status.version, version == updates?.latest?.version { return status }
        return nil
    }

    /// The server answered `404` to `POST /updates/check`: it looks once a day only, so the screen
    /// says so instead of offering a search. Tied to the version it was seen on: an update brings
    /// the search back.
    public var checksOnlyDaily: Bool {
        guard let current = updates?.current, !current.isEmpty else { return false }
        return dailyOnlyVersion == current
    }

    public var lastChecked: Date? {
        let seconds = defaults.double(forKey: Self.checkedKey)
        return seconds > 0 ? Date(timeIntervalSince1970: seconds) : nil
    }

    // MARK: Reading

    public func load() async {
        guard isOffered() else { return }
        isWorking = true
        defer { isWorking = false }
        await read()
        resumeFollowing()
    }

    /// "Rechercher une mise à jour": the server looks now (at most every 15 minutes, else it
    /// answers what it knows). A server without that route is read as usual, and nothing counts
    /// as searched: the screen says it looks once a day instead (`checksOnlyDaily`).
    public func check() async {
        guard isOffered() else { return }
        isWorking = true
        defer { isWorking = false }
        problem = nil
        do {
            accept(try await client.send(Routes.Updates.check()))
            markChecked()
            noteDailyOnly(false)
        } catch where error.isNotOnThisServer {
            await read()
            if presence == .present { noteDailyOnly(true) }
        } catch {
            problem = .error(error)
        }
        resumeFollowing()
    }

    private func read() async {
        problem = nil
        do {
            accept(try await client.send(Routes.Updates.get()))
        } catch where error.isNotOnThisServer {
            presence = .absent
            updates = nil
        } catch {
            problem = .error(error)
        }
    }

    private func accept(_ answer: ServerUpdates) {
        presence = .present
        updates = answer
    }

    private func markChecked() {
        defaults.set(now().timeIntervalSince1970, forKey: Self.checkedKey)
    }

    private func noteDailyOnly(_ dailyOnly: Bool) {
        let version = dailyOnly ? updates?.current : nil
        guard version != dailyOnlyVersion else { return }
        dailyOnlyVersion = version
        defaults.set(version, forKey: Self.dailyOnlyKey)
    }

    // MARK: Choosing and installing

    public func setMode(_ mode: UpdateMode) async {
        guard let before = updates, before.mode != mode else { return }
        updates?.mode = mode
        problem = nil
        do {
            accept(try await client.send(Routes.Updates.setMode(mode)))
        } catch {
            updates = before
            problem = error.isNotOnThisServer ? nil : .error(error)
            if error.isNotOnThisServer { presence = .absent }
        }
    }

    /// Installs the release found. Every `409` is said by what it means and the state read again,
    /// so the screen shows what the server holds.
    public func install() async {
        guard let latest = updates?.latest, updates?.canInstall == true else { return }
        proposal = nil
        problem = nil
        let before = updates?.status?.at
        do {
            accept(try await client.send(Routes.Updates.install(latest.version)))
            follow(version: latest.version, previousStamp: before)
        } catch {
            let refusal: Problem
            switch error.updateRefusal {
            case .notLatest: refusal = .notLatest
            case .notSetUp: refusal = .notSetUp
            case .busy: refusal = .busy
            case .refused: refusal = .refused
            case nil:
                problem = error.isNotOnThisServer ? nil : .error(error)
                if error.isNotOnThisServer { presence = .absent }
                return
            }
            await read()
            problem = refusal
            if refusal == .busy { resumeFollowing() }
        }
    }

    // MARK: Following an install

    private func resumeFollowing() {
        guard following == nil, let updates, updates.isInstalling else { return }
        follow(version: updates.status?.version ?? updates.latest?.version, previousStamp: nil)
    }

    /// Reads the status until the install ends. The server restarts in the middle, so a read
    /// that fails is waited out, not shown; the screen keeps the last state it knew.
    private func follow(version: String?, previousStamp: String?) {
        following?.cancel()
        followID += 1
        let id = followID
        let interval = pollInterval
        let deadline = ContinuousClock.now.advanced(by: installDeadline)
        following = Task { [weak self] in
            while !Task.isCancelled, ContinuousClock.now < deadline {
                try? await Task.sleep(for: interval)
                guard let self, !Task.isCancelled else { return }
                if await self.poll(version: version, previousStamp: previousStamp) { break }
            }
            if let self, self.followID == id { self.following = nil }
        }
    }

    /// One read; `true` when the install has ended.
    private func poll(version: String?, previousStamp: String?) async -> Bool {
        let answer: ServerUpdates
        do {
            answer = try await client.send(Routes.Updates.get())
        } catch where error.isNotOnThisServer {
            presence = .absent
            return true
        } catch {
            return false
        }
        accept(answer)
        if let status = answer.status, status.state.isFinal,
            version == nil || status.version == version, previousStamp == nil || status.at != previousStamp
        {
            // The server clears its own "asked for" a moment later; the screen need not wait.
            updates?.installing = false
            finishedHere = status
            onFinish?(status)
            return true
        }
        return !answer.isInstalling
    }

    public func stopFollowing() {
        following?.cancel()
        following = nil
    }

    // MARK: Coming back to the app

    /// Back in the foreground: at most every few hours, read the updates, let the server look
    /// unless the person chose Never, and offer a release that is newer, installable and not
    /// declined.
    public func foregroundCheck() async {
        guard isOffered(), presence != .absent else { return }
        guard UpdateCheckSchedule.isDue(lastChecked: lastChecked, now: now()) else { return }
        isWorking = true
        defer { isWorking = false }
        await read()
        if presence == .present, updates?.mode != .never {
            do {
                accept(try await client.send(Routes.Updates.check()))
                noteDailyOnly(false)
            } catch where error.isNotOnThisServer {
                // An older server: what `read` found is all there is.
                noteDailyOnly(true)
            } catch {
                return
            }
        }
        guard presence == .present else { return }
        markChecked()
        propose()
        resumeFollowing()
    }

    private func propose() {
        guard proposes, updates?.mode == .ask, let release = updates?.offer(declined: declined), proposal?.version != release.version else { return }
        proposal = release
    }

    /// "Pas maintenant": not offered again, this version; a newer one is.
    public func decline(_ version: String) {
        declined.insert(version)
        defaults.set(declined.sorted(), forKey: Self.declinedKey)
        if proposal?.version == version { proposal = nil }
    }

    /// Forgets everything of this server (unpairing).
    public func forget() {
        stopFollowing()
        updates = nil
        presence = .unknown
        problem = nil
        proposal = nil
        declined = []
        finishedHere = nil
        dailyOnlyVersion = nil
        defaults.removeObject(forKey: Self.declinedKey)
        defaults.removeObject(forKey: Self.checkedKey)
        defaults.removeObject(forKey: Self.dailyOnlyKey)
    }
}
