import Foundation

/// Opening Réglages › Santé once, the first time the app sees a hub that serves Apple Health (a
/// hub that turned it on later, or one the app was just paired with). Remembered per hub, on
/// this device, so it never comes back after that.
public struct HealthOnboarding: @unchecked Sendable {
    private let defaults: UserDefaults
    private static let key = "lineup.health.onboarded-hubs"

    public init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
    }

    /// `offered`: this device has Health, the hub serves it and this is not the demo. `blocked`:
    /// something else is on screen (onboarding), so it waits for the next time the hub is read.
    public func shouldOffer(host: String, offered: Bool, blocked: Bool) -> Bool {
        offered && !blocked && !host.isEmpty && !seen.contains(host)
    }

    public func markOffered(host: String) {
        defaults.set((seen + [host]).sorted(), forKey: Self.key)
    }

    public func forget(host: String) {
        defaults.set(seen.filter { $0 != host }, forKey: Self.key)
    }

    private var seen: [String] { defaults.stringArray(forKey: Self.key) ?? [] }
}
