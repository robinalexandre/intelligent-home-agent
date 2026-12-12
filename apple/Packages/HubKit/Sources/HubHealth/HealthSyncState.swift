import Foundation
import HubCore

/// What the app remembers of its Apple Health sync, on this device only: the types the person
/// ticked, and how far each was read. Nothing of it is a health value.
public struct HealthSyncState: @unchecked Sendable {
    private let defaults: UserDefaults
    private static let enabledKey = "lineup.health.enabled"
    private static let uploadKey = "lineup.health.last-upload"

    public init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
    }

    /// The types the person allowed, in the order of `HealthDataType.allCases`.
    public var enabled: [HealthDataType] {
        let raw = Set(defaults.stringArray(forKey: Self.enabledKey) ?? [])
        return HealthDataType.allCases.filter { raw.contains($0.rawValue) }
    }

    public func isEnabled(_ type: HealthDataType) -> Bool { enabled.contains(type) }

    public func set(_ type: HealthDataType, enabled on: Bool) {
        var types = Set(enabled)
        if on { types.insert(type) } else { types.remove(type) }
        defaults.set(types.map(\.rawValue).sorted(), forKey: Self.enabledKey)
        if !on { forgetProgress(of: type) }
    }

    /// Hourly types: the end of the last read, kept once the hub took it.
    public func lastRead(_ type: HealthDataType) -> Date? {
        defaults.object(forKey: key("read", type)) as? Date
    }

    public func setLastRead(_ date: Date, for type: HealthDataType) {
        defaults.set(date, forKey: key("read", type))
    }

    /// The other types: HealthKit's anchor, archived, kept once the hub took what came before it.
    public func anchor(_ type: HealthDataType) -> Data? { defaults.data(forKey: key("anchor", type)) }

    public func setAnchor(_ data: Data, for type: HealthDataType) { defaults.set(data, forKey: key("anchor", type)) }

    public var lastUpload: Date? { defaults.object(forKey: Self.uploadKey) as? Date }

    public func setLastUpload(_ date: Date) { defaults.set(date, forKey: Self.uploadKey) }

    /// Unpairing, or leaving Health: nothing of it stays.
    public func forgetAll() {
        for type in HealthDataType.allCases { forgetProgress(of: type) }
        defaults.removeObject(forKey: Self.enabledKey)
        defaults.removeObject(forKey: Self.uploadKey)
    }

    private func forgetProgress(of type: HealthDataType) {
        defaults.removeObject(forKey: key("read", type))
        defaults.removeObject(forKey: key("anchor", type))
    }

    private func key(_ kind: String, _ type: HealthDataType) -> String { "lineup.health.\(kind).\(type.rawValue)" }
}
