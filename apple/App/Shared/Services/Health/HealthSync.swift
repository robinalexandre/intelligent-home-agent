#if os(iOS)
import Foundation
import HubAPI
import HubCore
import HubHealth
import Observation

extension Notification.Name {
    /// The Health sync read or sent something: the settings screen shows where it stands.
    static let lineupHealthChanged = Notification.Name("lineup.health.changed")
}

/// Apple Health on this iPhone or iPad, sent to the paired hub only (hub-api.md §32). Each type is
/// the person's choice in Réglages › Santé: ticking one asks iOS for read access to it and starts
/// reading, in the background too; unticking one stops it and has the hub forget what it holds.
/// Nothing is read before a type is ticked, and nothing goes anywhere but the hub.
@Observable @MainActor
final class HealthSync {
    private(set) var enabled: [HealthDataType]
    private(set) var lastUpload: Date?
    private(set) var isWorking = false
    @ObservationIgnored private let state = HealthSyncState()
    @ObservationIgnored private let engine: HealthSyncEngine
    @ObservationIgnored private let uploader: HealthUploader
    @ObservationIgnored private var listener: Task<Void, Never>?

    init(client: any HubClientProtocol) {
        let uploader = HealthUploader(client: client)
        self.uploader = uploader
        engine = HealthSyncEngine(state: HealthSyncState(), uploader: uploader) {
            NotificationCenter.default.post(name: .lineupHealthChanged, object: nil)
        }
        enabled = state.enabled
        lastUpload = state.lastUpload
    }

    /// Health exists on this device (an iPhone, an iPad since iPadOS 17).
    static var isAvailable: Bool { HealthSyncEngine.isAvailable }

    /// Whether Réglages offers Santé: not in the demo, and only on a hub that takes it.
    static func offers(_ model: AppModel) -> Bool {
        isAvailable && !model.mode.isMock && model.capabilities.offers(.appleHealth)
    }

    /// At every launch, before any window: a background delivery launches the app and expects
    /// its observers to be there already.
    func start(model: AppModel) {
        guard !model.mode.isMock, case .paired = model.pairing, !model.capabilities.isTurnedOff(.appleHealth) else { return }
        listener = Task { [weak self] in
            for await _ in NotificationCenter.default.notifications(named: .lineupHealthChanged) {
                self?.refresh()
            }
        }
        Task { await engine.resume() }
    }

    func stop() {
        listener?.cancel()
        listener = nil
        Task { await engine.suspend() }
    }

    func isOn(_ type: HealthDataType) -> Bool { enabled.contains(type) }

    /// What the hub takes, for the types it does not know to be left off the screen.
    func offered() async -> [HealthDataType]? {
        try? await uploader.page()?.offered
    }

    /// The tick of a type. Returns whether it is on now.
    @discardableResult
    func set(_ type: HealthDataType, on: Bool) async -> Bool {
        isWorking = true
        defer {
            isWorking = false
            refresh()
        }
        if on { return await engine.enable(type) }
        await engine.disable(type)
        return false
    }

    /// "Tout autoriser": every type the hub takes, behind one iOS permission sheet.
    @discardableResult
    func allowAll(_ types: [HealthDataType]) async -> Bool {
        isWorking = true
        defer {
            isWorking = false
            refresh()
        }
        return await engine.enableAll(types)
    }

    /// Shows the explanatory line at the top of Réglages › Santé once, when it opens by itself.
    var showsIntro = false

    func sendNow() async {
        isWorking = true
        await engine.syncAll()
        isWorking = false
        refresh()
    }

    /// Leaving Health: every type off and the hub told to forget everything.
    func turnOffAll() async {
        isWorking = true
        await engine.disableAll()
        isWorking = false
        refresh()
    }

    /// Unpairing: the hub forgets what it holds while the token still works, and nothing of the
    /// sync stays on this device.
    func forgetPairedData() async {
        guard !enabled.isEmpty else { return }
        await engine.disableAll()
        refresh()
    }

    func refresh() {
        enabled = state.enabled
        lastUpload = state.lastUpload
    }
}
#endif
