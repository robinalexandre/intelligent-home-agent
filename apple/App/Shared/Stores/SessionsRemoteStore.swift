import Foundation
import HubAPI
import HubCore
import HubStore
import Observation

/// Talking to a Claude Code session from the app (API §8.4, DESIGN §6.7): the computers'
/// switches, the messages sent to a session and their states, the prompts waiting for the user,
/// and the rights a run had. Nothing is cached: a computer's state and a prompt are only worth
/// what the hub says now. On a hub without `sessions_remote` every read answers `404` and the
/// store says `isAbsent`, which hides all of it.
@Observable @MainActor
final class SessionsRemoteStore {
    private(set) var overview: RemoteOverview?
    private(set) var overviewError: APIError?
    /// Every prompt waiting for the user, newest first: the badge on Sessions.
    private(set) var pending: [RemotePrompt] = []
    private(set) var commands: [String: [RemoteCommand]] = [:]
    private(set) var rights: [String: Loadable<SessionRightsReport>] = [:]
    /// The hub answered `404` on the overview or the prompts: not on this server.
    private(set) var isAbsent = false
    /// Machines whose switch is being changed, so the toggle shows the change at once.
    private(set) var switching: Set<String> = []

    private let repository: Repository
    /// Whether the paired hub may serve it (`/about` lists it, or does not list its features).
    @ObservationIgnored var isOffered: @MainActor () -> Bool = { true }
    /// Told when a read finds the routes missing, so the capabilities hide the feature.
    @ObservationIgnored var onAbsent: (@MainActor () -> Void)?

    init(repository: Repository) {
        self.repository = repository
    }

    /// Shown at all: offered and not found missing.
    var isAvailable: Bool { isOffered() && !isAbsent }

    /// A session's computer can take a message now, open or not: a closed session is resumed.
    /// One asleep or away gets it at its next poll.
    func canDrive(_ session: SessionSummary?) -> Bool {
        guard isAvailable, let session else { return false }
        return overview?.machine(session.machine)?.ready == true
    }

    func machine(_ name: String) -> RemoteMachine? { overview?.machine(name) }

    func pending(for sessionID: String) -> [RemotePrompt] {
        pending.filter { $0.sessionID == sessionID }.sorted { ($0.createdAt ?? .distantPast) < ($1.createdAt ?? .distantPast) }
    }

    func commands(for sessionID: String) -> [RemoteCommand] { commands[sessionID] ?? [] }

    func rights(for sessionID: String) -> Loadable<SessionRightsReport> { rights[sessionID] ?? .empty }

    // MARK: Reads

    func refreshOverview() async {
        guard isOffered() else { return }
        do throws(APIError) {
            overview = try await repository.client.send(Routes.SessionsRemote.overview())
            overviewError = nil
            isAbsent = false
        } catch {
            if !absent(error) { overviewError = error }
        }
    }

    /// The prompts waiting for the user, on every computer: the badge.
    func refreshPending() async {
        guard isOffered(), !isAbsent else { return }
        do throws(APIError) {
            pending = try await repository.client.send(Routes.SessionsRemote.prompts(state: .pending)).prompts
        } catch {
            _ = absent(error)
        }
    }

    /// A session shown: its messages and its prompts.
    func refresh(session id: String) async {
        guard isOffered(), !isAbsent else { return }
        async let commandsRead = try? repository.client.send(Routes.SessionsRemote.commands(sessionID: id, limit: 20))
        async let promptsRead = try? repository.client.send(Routes.SessionsRemote.prompts(state: .pending, sessionID: id))
        let (found, prompts) = await (commandsRead, promptsRead)
        if let found { commands[id] = found.commands }
        if let prompts { replacePending(prompts.prompts, of: id) }
    }

    func refreshRights(_ sessionID: String) async {
        do throws(APIError) {
            let report = try await repository.client.send(Routes.Sessions.rights(sessionID))
            rights[sessionID] = .fresh(report, at: repository.now())
        } catch {
            rights[sessionID] = .failed(error, lastValue: rights(for: sessionID).value)
        }
    }

    // MARK: Writes

    /// Turns the app's switch for a computer; the overview follows the hub's answer.
    func setEnabled(_ machine: String, _ enabled: Bool) async throws(APIError) {
        switching.insert(machine)
        defer { switching.remove(machine) }
        let answer = try await repository.client.send(Routes.SessionsRemote.setMachine(machine, enabled: enabled)).machine
        var copy = overview ?? RemoteOverview()
        if let index = copy.machines.firstIndex(where: { $0.machine == machine }) {
            copy.machines[index] = answer
        } else {
            copy.machines.append(answer)
        }
        overview = copy
    }

    func send(_ message: RemoteSend, key: String) async throws(APIError) -> RemoteCommand {
        let command = try await repository.client.send(Routes.SessionsRemote.send(message).idempotencyKey(key)).command
        remember(command)
        return command
    }

    func start(_ session: RemoteStart, key: String) async throws(APIError) -> RemoteCommand {
        let command = try await repository.client.send(Routes.SessionsRemote.start(session).idempotencyKey(key)).command
        remember(command)
        return command
    }

    func cancel(_ command: RemoteCommand) async throws(APIError) {
        do throws(APIError) {
            remember(try await repository.client.send(Routes.SessionsRemote.cancel(command.id)).command)
        } catch where error.sessionRemoteRefusal == .finished {
            await refresh(session: command.sessionID)
        }
    }

    func answer(_ prompt: RemotePrompt, _ answer: RemoteAnswer) async throws(APIError) {
        do throws(APIError) {
            _ = try await repository.client.send(Routes.SessionsRemote.answer(prompt.id, answer))
            pending.removeAll { $0.id == prompt.id }
        } catch {
            // Answered elsewhere, expired or canceled meanwhile: it no longer waits.
            if let refusal = error.sessionRemoteRefusal, [.answered, .expired, .canceled].contains(refusal) {
                pending.removeAll { $0.id == prompt.id }
            }
            throw error
        }
        await refresh(session: prompt.sessionID)
    }

    // MARK: Helpers

    private func remember(_ command: RemoteCommand) {
        var list = commands[command.sessionID] ?? []
        if let index = list.firstIndex(where: { $0.id == command.id }) {
            list[index] = command
        } else {
            list.insert(command, at: 0)
        }
        commands[command.sessionID] = list
    }

    private func replacePending(_ prompts: [RemotePrompt], of sessionID: String) {
        pending = (pending.filter { $0.sessionID != sessionID } + prompts)
            .sorted { ($0.createdAt ?? .distantPast) > ($1.createdAt ?? .distantPast) }
    }

    /// `404 not_found` from the hub itself: an older server. Everything of it hides.
    private func absent(_ error: APIError) -> Bool {
        guard error.isNotOnThisServer else { return false }
        isAbsent = true
        overview = nil
        pending = []
        onAbsent?()
        return true
    }
}
