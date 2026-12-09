import Foundation
import HubAPI
import HubCore
import HubStore
import Observation

/// Programmes, recipes and guides: the list and each guide in full. A13 owns this file; A14 and
/// A15 read it and add what they need in an extension in their own folder.
@Observable @MainActor
final class GuidesStore {
    private(set) var state: Loadable<GuidesResponse> = .empty
    /// Each guide opened, with its recent logs, by id.
    private(set) var guides: [String: Loadable<GuideResponse>] = [:]
    /// The workout saved on the device for each programme, read with `loadSavedRun(for:)`.
    private(set) var savedRuns: [String: RunState] = [:]
    /// When the list and each guide were last fetched, kept through a failure for the offline
    /// banner's "données de 14:32".
    private(set) var listFetchedAt: Date?
    private(set) var guideFetchedAt: [String: Date] = [:]
    /// Guides deleted behind the undo toast, or whose delete waits in the outbox: every list
    /// leaves them out.
    private(set) var hiddenIDs: Set<String> = []
    /// The recipe being edited, as typed, by id: kept here so folding the phone or leaving the
    /// sheet for a moment never loses it (DESIGN §19.5).
    var editDrafts: [String: RecipeDraft] = [:]
    /// The latest request to the assistant and its state, followed until she has answered.
    private(set) var assistantRequest: AssistantRequest?
    /// The `rev` each draft started from, so a save never overwrites a change it has not seen.
    private var editRevisions: [String: String] = [:]
    @ObservationIgnored private var assistantFollower: Task<Void, Never>?
    private let repository: Repository

    init(repository: Repository) {
        self.repository = repository
    }

    func refresh() async {
        await repository.load(.guides, Routes.Guides.list(), current: state) {
            self.state = $0
            if let at = $0.fetchedAt { self.listFetchedAt = at }
        }
    }

    func load(guide id: String) async {
        await repository.load(.guide(id: id), Routes.Guides.get(id), current: guides[id] ?? .empty) {
            self.guides[id] = $0
            if let at = $0.fetchedAt { self.guideFetchedAt[id] = at }
        }
    }

    /// The workout programmes, newest first.
    var workouts: [GuideSummary]? {
        state.value?.guides.filter { $0.kind == .workout }
    }

    /// The guides of a kind, newest first, without those deleted here.
    func summaries(of kind: GuideKind) -> [GuideSummary]? {
        state.value?.guides.filter { $0.kind == kind && !hiddenIDs.contains($0.id) }
    }

    // MARK: Editing a recipe (API §9.1)

    /// What a write became once it left the device.
    enum Outcome: Sendable {
        case sent
        case queued
    }

    func beginEditing(_ guide: Guide) {
        guard editDrafts[guide.id] == nil else { return }
        editDrafts[guide.id] = RecipeDraft(guide)
        editRevisions[guide.id] = guide.rev
    }

    func endEditing(_ id: String) {
        editDrafts[id] = nil
        editRevisions[id] = nil
    }

    /// "Reprendre cette version" after a `412`: the draft starts again from the recipe as it is
    /// now, and saves on its `rev`.
    func restartEditing(from guide: Guide) {
        editDrafts[guide.id] = RecipeDraft(guide)
        editRevisions[guide.id] = guide.rev
    }

    /// Saves the draft on the `rev` it started from. A `412` brings the recipe as it is now: it
    /// is shown beside the draft, and the next save is made against it.
    func save(_ id: String, _ edit: RecipeEdit) async throws(APIError) -> Outcome {
        let rev = editRevisions[id] ?? guide(id)?.rev
        let label = RecipesCopy.outboxEdit(edit.title)
        do throws(APIError) {
            switch try await repository.send(Routes.Guides.update(id, edit, rev: rev), label: label) {
            case .sent(let saved):
                replace(saved.guide)
                endEditing(id)
                await refresh()
                return .sent
            case .queued:
                if var shown = guide(id) {
                    shown.title = edit.title
                    shown.description = edit.description
                    shown.servings = edit.servings
                    shown.durationMinutes = edit.durationMinutes
                    shown.ingredients = edit.ingredients
                    shown.steps = edit.steps
                    replace(shown)
                }
                endEditing(id)
                return .queued
            }
        } catch {
            if let current = error.currentItem(as: Guide.self) {
                replace(current)
                editRevisions[id] = current.rev
            }
            throw error
        }
    }

    private func replace(_ guide: Guide) {
        let logs = recentLogs(guide.id)
        guides[guide.id] = .fresh(GuideResponse(guide: guide, logs: logs), at: repository.now())
    }

    // MARK: Deleting (API §9.1: 30 days in the server's trash)

    /// Hides the guide at once; `commitDelete` sends the delete once the undo toast is gone.
    func hide(_ id: String) { hiddenIDs.insert(id) }

    func unhide(_ id: String) { hiddenIDs.remove(id) }

    /// A queued delete keeps the guide hidden until it leaves the outbox; a refused one puts it
    /// back and throws.
    func commitDelete(_ id: String, title: String) async throws(APIError) {
        do throws(APIError) {
            _ = try await repository.send(Routes.Guides.delete(id, rev: guide(id)?.rev), label: RecipesCopy.outboxDelete(title))
        } catch {
            if error != .notFound { hiddenIDs.remove(id) }
            throw error
        }
    }

    // MARK: Requests to the assistant (API §9.5)

    /// Sends the user's words to the assistant; she answers in WhatsApp, and the recipes she saves come
    /// back with the request's state (or the `guides` silent push).
    func ask(_ text: String, idempotencyKey: String) async throws(APIError) -> Outcome {
        switch try await repository.send(Routes.Assistant.send(text, idempotencyKey: idempotencyKey), label: RecipesCopy.outboxAsk) {
        case .sent(let response):
            assistantRequest = response.request
            follow(response.request.id)
            return .sent
        case .queued:
            return .queued
        }
    }

    /// Reads the request's state every few seconds while the assistant works, for 5 minutes at most,
    /// then reloads the list with what she saved.
    private func follow(_ id: String) {
        assistantFollower?.cancel()
        assistantFollower = Task { [weak self] in
            for _ in 0..<60 {
                try? await Task.sleep(for: .seconds(5))
                guard let self, !Task.isCancelled else { return }
                guard let response = try? await self.repository.client.send(Routes.Assistant.get(id)) else { continue }
                self.assistantRequest = response.request
                if response.request.status.isFinished { break }
            }
            await self?.refresh()
        }
    }

    /// The recipes the latest request brought, once it is done and they are in the list.
    var assistantRecipes: [GuideSummary] {
        guard let request = assistantRequest, request.status == .done else { return [] }
        let saved = Set(request.guides)
        return (state.value?.guides ?? []).filter { saved.contains($0.id) && $0.kind == .recipe }
    }

    func dismissAssistantRequest() {
        assistantFollower?.cancel()
        assistantRequest = nil
    }

    func guide(_ id: String) -> Guide? {
        guides[id]?.value?.guide
    }

    /// A programme's last ten logs, as `GET /guides/{id}` gave them.
    func recentLogs(_ id: String) -> [WorkoutLog] {
        guides[id]?.value?.logs ?? []
    }

    // MARK: The run saved on the device (DESIGN §7.2 "Reprendre")

    /// The saved run of a programme, fitted to the programme as it is now, or nil when there is
    /// none under six hours old.
    func loadSavedRun(for guideID: String) async {
        let run = await repository.stores.local.run(for: guideID, at: HubClock.now)
        let fitted = guide(guideID).flatMap { guide -> RunState? in
            guard let run, guide.sessions.indices.contains(run.session) else { return nil }
            return run.resumed(in: Timeline(guide.sessions[run.session]), sessionCount: guide.sessions.count, at: HubClock.now)
        }
        savedRuns[guideID] = fitted ?? (guide(guideID) == nil ? run : nil)
    }

    /// The saved run of a programme while it is still under six hours old.
    func savedRun(_ guideID: String, at now: Date = HubClock.now) -> RunState? {
        guard let run = savedRuns[guideID], now.timeIntervalSince(run.updated) < RunState.lifetime else { return nil }
        return run
    }

    /// "Recommencer": the saved run is dropped and the session starts over.
    func dropSavedRun(for guideID: String) async {
        savedRuns[guideID] = nil
        try? await repository.stores.local.saveRun(nil, for: guideID)
    }

    #if DEBUG
    /// A run in progress for the screenshots of "Reprendre", without going through the runner.
    func saveRunForScreenshots(_ run: RunState, for guideID: String) async {
        try? await repository.stores.local.saveRun(run, for: guideID)
        await loadSavedRun(for: guideID)
    }
    #endif

    // MARK: Planned sessions (API §9.1)

    /// Read with `refreshSchedule()`; nil until then.
    private(set) var schedule: WorkoutSchedule?
    /// False once the server answered `404`: it plans no sessions (an older one, or the guides
    /// off), and Sport shows no planned sessions.
    private(set) var plansSessions = true

    func refreshSchedule() async {
        do throws(APIError) {
            schedule = try await repository.client.send(Routes.Guides.schedule())
            plansSessions = true
        } catch .notFound {
            plansSessions = false
            schedule = nil
        } catch {
            // Offline or a failure: what was read stays, and the next visit reads again.
        }
    }

    /// Replaces the planned sessions, in the phone's zone.
    func saveSchedule(_ slots: [WorkoutSlot]) async throws(APIError) {
        schedule = try await repository.client.send(Routes.Guides.setSchedule(WorkoutScheduleIn(slots: slots.sorted())))
    }

    /// The session that comes after the latest one done, or the first.
    func nextSession(of guide: Guide, after latest: WorkoutLog?) -> Int {
        guard !guide.sessions.isEmpty else { return 0 }
        guard let latest, let index = guide.sessions.firstIndex(where: { $0.name == latest.session }) else { return 0 }
        return (index + 1) % guide.sessions.count
    }
}
