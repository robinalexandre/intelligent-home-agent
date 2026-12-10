import Foundation
import HubAPI
import HubStore
import WidgetKit
#if os(iOS)
import BackgroundTasks
import UIKit
#endif

/// Background refresh (ARCHITECTURE §8): `BGAppRefreshTask` on iOS, a 5-minute timer and
/// `NSBackgroundActivityScheduler` on macOS. Each run sends the outbox, applies the cache
/// retention, refreshes the overview and reloads the widgets. It stops while the device is
/// not paired.
///
/// The shell makes one call, `start(_:)`, before the app finishes launching (iOS refuses a
/// launch handler registered later): it attaches the model, registers the task, and then
/// schedules by itself each time the app goes to the background (iOS) or once (macOS).
@MainActor
final class BackgroundRefresh {
    /// `$(LINEUP_BUNDLE_ID).refresh`, as listed in Info.plist's `BGTaskSchedulerPermittedIdentifiers`.
    static let taskIdentifier = "\(Bundle.main.bundleIdentifier ?? "lineup").refresh"
    /// iOS decides when to run; this is the earliest it may.
    static let earliestInterval: TimeInterval = 15 * 60
    static let macInterval: TimeInterval = 5 * 60

    private weak var model: AppModel?
    private var registered = false
    private(set) var lastRun: Date?
    private var running = false
    private var observer: (any NSObjectProtocol)?
    #if os(macOS)
    private var timer: Timer?
    private var activity: NSBackgroundActivityScheduler?
    #endif

    /// Attach, register and schedule: the only call the shell makes.
    func start(_ model: AppModel) {
        attach(model)
        register()
        #if os(iOS)
        if observer == nil {
            observer = NotificationCenter.default.addObserver(
                forName: UIApplication.didEnterBackgroundNotification, object: nil, queue: .main
            ) { [weak self] _ in
                MainActor.assumeIsolated { self?.schedule() }
            }
        }
        #else
        schedule()
        #endif
    }

    func attach(_ model: AppModel) {
        self.model = model
    }

    /// The newest instance: a pairing replaces the model, but iOS takes one launch handler per
    /// identifier, registered before the app finishes launching.
    private static weak var current: BackgroundRefresh?
    private static var handlerRegistered = false

    func register() {
        Self.current = self
        guard !registered else { return }
        registered = true
        #if os(iOS)
        guard !Self.handlerRegistered else { return }
        let permitted = Bundle.main.object(forInfoDictionaryKey: "BGTaskSchedulerPermittedIdentifiers") as? [String] ?? []
        guard permitted.contains(Self.taskIdentifier) else { return }
        Self.handlerRegistered = true
        // @Sendable keeps the handler off the main actor: iOS calls it on a background queue, where a
        // closure inferred as @MainActor traps in the runtime's executor check.
        BGTaskScheduler.shared.register(forTaskWithIdentifier: Self.taskIdentifier, using: nil) { @Sendable task in
            nonisolated(unsafe) let task = task
            let work = Task { @MainActor in
                guard let self = Self.current else { return false }
                self.schedule()
                return await self.run()
            }
            task.expirationHandler = { work.cancel() }
            Task {
                let success = await work.value
                task.setTaskCompleted(success: success)
            }
        }
        #endif
    }

    func schedule() {
        #if os(iOS)
        let request = BGAppRefreshTaskRequest(identifier: Self.taskIdentifier)
        request.earliestBeginDate = Date(timeIntervalSinceNow: Self.earliestInterval)
        BGTaskScheduler.shared.submitTaskRequest(request) { _ in }
        #else
        guard timer == nil else { return }
        timer = Timer.scheduledTimer(withTimeInterval: Self.macInterval, repeats: true) { _ in
            Task { @MainActor [weak self] in _ = await self?.run() }
        }
        timer?.tolerance = 30
        let scheduler = NSBackgroundActivityScheduler(identifier: Self.taskIdentifier)
        scheduler.repeats = true
        scheduler.interval = Self.macInterval * 3
        scheduler.tolerance = Self.macInterval
        scheduler.qualityOfService = .utility
        scheduler.schedule { completion in
            Task { @MainActor [weak self] in
                _ = await self?.run()
                completion(.finished)
            }
        }
        activity = scheduler
        #endif
    }

    func stop() {
        #if os(iOS)
        BGTaskScheduler.shared.cancel(taskRequestWithIdentifier: Self.taskIdentifier)
        #else
        timer?.invalidate()
        timer = nil
        activity?.invalidate()
        activity = nil
        #endif
    }

    /// One background run. True when the overview came back fresh.
    @discardableResult
    func run() async -> Bool {
        guard let model, !running, case .paired = model.pairing else { return false }
        running = true
        defer { running = false }
        let stores = model.repository.stores
        let flushed = await stores.outbox.flush(using: model.repository.client, at: model.repository.now)
        if flushed.stoppedBy.map(Self.revokesPairing) == true {
            model.pairing = .revoked
            return false
        }
        await stores.cache.applyRetention(now: model.repository.now())
        guard !Task.isCancelled else { return false }
        await model.overview.refresh()
        if model.overview.state.error.map(Self.revokesPairing) == true {
            model.pairing = .revoked
        }
        WidgetCenter.shared.reloadAllTimelines()
        lastRun = model.repository.now()
        return model.overview.state.isFresh
    }

    /// Only the hub's own `401` revokes; a bare `401` from the proxy does not (ARCHITECTURE §5).
    nonisolated static func revokesPairing(_ error: APIError) -> Bool {
        if case .unauthorized = error { return true }
        return false
    }
}
