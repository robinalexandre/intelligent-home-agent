#if os(iOS)
import Foundation
import HealthKit
import HubAPI
import HubCore

/// Reads the types the person ticked from Apple Health and sends them to the paired hub, in the
/// background: an observer query and background delivery per type wake the app when HealthKit has
/// something new, an anchored query reads only what came after the last upload, and the anchor
/// moves only once the hub took the samples. iPhone and iPad only: the Mac has no Health data.
public actor HealthSyncEngine {
    /// The first read goes back this far; later ones start where the last stopped.
    static let firstLookBack: TimeInterval = 30 * 24 * 3600
    /// An hour is read again for this long: the watch hands over its steps late.
    static let overlap: TimeInterval = 48 * 3600
    static let hour: TimeInterval = 3600
    private static let pageSize = HealthPage.defaultBatch

    public static var isAvailable: Bool { HKHealthStore.isHealthDataAvailable() }

    private let store = HKHealthStore()
    private let state: HealthSyncState
    private let uploader: HealthUploader
    private var observers: [HealthDataType: HKObserverQuery] = [:]
    private var syncing: Set<HealthDataType> = []
    private let changed: @Sendable () -> Void

    /// `changed` is told after every read, so the settings screen can show where it stands.
    public init(state: HealthSyncState, uploader: HealthUploader, changed: @escaping @Sendable () -> Void = {}) {
        self.state = state
        self.uploader = uploader
        self.changed = changed
    }

    /// At every launch, before any window: a background delivery launches the app and expects the
    /// observers to be there. Does nothing for a type the person did not tick.
    public func resume() {
        guard Self.isAvailable else { return }
        for type in state.enabled where observers[type] == nil { observe(type) }
    }

    public func suspend() {
        for query in observers.values { store.stop(query) }
        observers = [:]
    }

    /// The person ticked a type: HealthKit's permission sheet, then the first upload. `false` when
    /// Health is not available or the sheet was dismissed with an error.
    public func enable(_ type: HealthDataType) async -> Bool {
        guard Self.isAvailable else { return false }
        do {
            try await store.requestAuthorization(toShare: [], read: HealthKitMapping.readTypes(type))
        } catch {
            return false
        }
        state.set(type, enabled: true)
        observe(type)
        Task { _ = await sync(type) }
        return true
    }

    /// "Allow all": one permission request for every type (iOS's own sheet lets the person choose
    /// per type), then every switch on and the first upload. iOS never says which reads were
    /// refused: a refused type simply sends nothing.
    public func enableAll(_ types: [HealthDataType]) async -> Bool {
        guard Self.isAvailable, !types.isEmpty else { return false }
        var read: Set<HKObjectType> = []
        for type in types { read.formUnion(HealthKitMapping.readTypes(type)) }
        do {
            try await store.requestAuthorization(toShare: [], read: read)
        } catch {
            return false
        }
        for type in types {
            state.set(type, enabled: true)
            if observers[type] == nil { observe(type) }
        }
        Task { for type in types { _ = await sync(type) } }
        return true
    }

    /// The person unticked a type: the reads stop, and the hub forgets what it holds of it.
    public func disable(_ type: HealthDataType) async {
        if let query = observers.removeValue(forKey: type) { store.stop(query) }
        state.set(type, enabled: false)
        Task { try? await store.disableBackgroundDelivery(for: HealthKitMapping.sampleType(type)) }
        try? await uploader.forget([type])
        changed()
    }

    /// Leaving Health, or unpairing: every type off, the hub told to forget it all.
    public func disableAll() async {
        suspend()
        for type in state.enabled {
            Task { try? await store.disableBackgroundDelivery(for: HealthKitMapping.sampleType(type)) }
        }
        state.forgetAll()
        try? await uploader.forget()
        changed()
    }

    public func syncAll() async {
        for type in state.enabled { _ = await sync(type) }
    }

    // MARK: Reads

    private func observe(_ type: HealthDataType) {
        let sampleType = HealthKitMapping.sampleType(type)
        let query = HKObserverQuery(sampleType: sampleType, predicate: nil) { [weak self] _, completion, error in
            nonisolated(unsafe) let done = completion
            guard error == nil, let self else { return done() }
            Task {
                _ = await self.sync(type)
                done()
            }
        }
        store.execute(query)
        observers[type] = query
        let frequency: HKUpdateFrequency = type.isHourly ? .hourly : .immediate
        Task { try? await store.enableBackgroundDelivery(for: sampleType, frequency: frequency) }
    }

    /// One type, up to now. `false` when the hub did not take it: the next wake-up reads it again.
    @discardableResult
    public func sync(_ type: HealthDataType) async -> Bool {
        guard state.isEnabled(type), syncing.insert(type).inserted else { return true }
        defer {
            syncing.remove(type)
            changed()
        }
        do {
            if type.isHourly { try await syncHourly(type) } else { try await syncAnchored(type) }
            state.setLastUpload(Date())
            return true
        } catch {
            return false
        }
    }

    private func syncHourly(_ type: HealthDataType) async throws {
        let now = Date()
        let since = state.lastRead(type).map { $0.addingTimeInterval(-Self.overlap) } ?? now.addingTimeInterval(-Self.firstLookBack)
        // Whole hours of UTC, so an hour keeps its id when the phone changes time zone.
        let from = Date(timeIntervalSince1970: (since.timeIntervalSince1970 / Self.hour).rounded(.down) * Self.hour)
        guard let quantityType = HealthKitMapping.sampleType(type) as? HKQuantityType else { return }
        let query = HKStatisticsCollectionQueryDescriptor(
            predicate: HKSamplePredicate.quantitySample(
                type: quantityType, predicate: HKQuery.predicateForSamples(withStart: from, end: nil)),
            options: HealthKitMapping.options(type), anchorDate: from, intervalComponents: DateComponents(hour: 1))
        let collection = try await query.result(for: store)
        var samples: [HealthSample] = []
        collection.enumerateStatistics(from: from, to: now) { statistics, _ in
            if let sample = HealthKitMapping.hourly(statistics, as: type) { samples.append(sample) }
        }
        try await uploader.upload(samples)
        state.setLastRead(now, for: type)
    }

    private func syncAnchored(_ type: HealthDataType) async throws {
        let sampleType = HealthKitMapping.sampleType(type)
        var anchor = state.anchor(type).flatMap {
            try? NSKeyedUnarchiver.unarchivedObject(ofClass: HKQueryAnchor.self, from: $0)
        }
        while true {
            let first = HKQuery.predicateForSamples(
                withStart: Date().addingTimeInterval(-Self.firstLookBack), end: nil)
            let query = HKAnchoredObjectQueryDescriptor(
                predicates: [.sample(type: sampleType, predicate: anchor == nil ? first : nil)], anchor: anchor,
                limit: Self.pageSize)
            let result = try await query.result(for: store)
            try await uploader.upload(HealthKitMapping.samples(result.addedSamples, as: type))
            try await uploader.delete(ids: result.deletedObjects.map { $0.uuid.uuidString })
            anchor = result.newAnchor
            if let data = try? NSKeyedArchiver.archivedData(withRootObject: result.newAnchor, requiringSecureCoding: true) {
                state.setAnchor(data, for: type)
            }
            if result.addedSamples.count + result.deletedObjects.count < Self.pageSize { break }
        }
    }
}
#endif
