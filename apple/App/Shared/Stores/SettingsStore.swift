import Foundation
import HubAPI
import HubCore
import HubStore
import Observation

/// Réglages (DESIGN §9.3): the server's settings (`GET`/`PUT /settings`: Pro groups), the
/// device's preferences (`HubStore.PreferencesStore`), the device-only settings that
/// `Preferences` does not hold yet (`DeviceSettings`), and what Données shows (the outbox,
/// the cache size, the sources and their freshness).
@Observable @MainActor
final class SettingsStore {
    private(set) var state: Loadable<HubSettings> = .empty
    private(set) var preferences = Preferences()
    private(set) var device: DeviceSettings
    /// The overview of every space: the sources' freshness, the session uploads and the meal
    /// targets come with it.
    private(set) var overview: Loadable<Overview> = .empty
    private(set) var outbox: [Outbox.Entry] = []
    /// `nil` until measured.
    private(set) var cacheBytes: Int?
    private(set) var isFlushing = false
    private(set) var isRefreshingSources = false
    private(set) var lastRefresh: RefreshResponse?

    private let repository: Repository

    init(repository: Repository) {
        self.repository = repository
        device = DeviceSettingsStorage.load()
    }

    func refresh() async {
        await repository.load(Routes.settings(), current: state) { self.state = $0 }
    }

    // MARK: Device and local state

    /// Reads what lives on the device: preferences, outbox, cache size.
    func refreshLocal() async {
        preferences = await repository.stores.preferences.value
        outbox = await repository.stores.outbox.all
        let folder = repository.stores.location.cache
        cacheBytes = await Task.detached { SettingsDiskUsage.bytes(in: folder) }.value
    }

    func refreshOverview() async {
        await repository.load(.overview(.all), Routes.overview(space: .all), current: overview) { self.overview = $0 }
    }

    var sources: Sources? { overview.value?.sources }

    /// The server's meal targets, or the defaults it ships with.
    var mealTargets: MealTargets { overview.value?.today.meals?.targets ?? MealTargets() }

    /// Shown at once, then the same change is applied to `preferences.json` on top of what the
    /// file holds (another window may have changed another field since), and the file's value
    /// is shown. A change that reaches the push registration asks for it again.
    func updatePreferences(_ change: @escaping @Sendable (inout Preferences) -> Void) {
        var copy = preferences
        change(&copy)
        guard copy != preferences else { return }
        let before = preferences
        preferences = copy
        let preferencesStore = repository.stores.preferences
        Task {
            try? await preferencesStore.update(change)
            let saved = await preferencesStore.value
            preferences = saved
            pushSync.preferencesChanged(from: before, to: saved)
        }
    }

    // MARK: Push registration

    /// What re-sends `PUT /devices/me/push` once the categories, the Azure DevOps titles or the badge
    /// change, and redraws the badge. `connect(_:)` binds it to `Notifications`.
    let pushSync = PushPreferencesSync()

    func connect(_ notifications: Notifications) {
        guard !pushSync.isConnected else { return }
        pushSync.connect(
            register: { [weak notifications] in notifications?.registerForRemoteNotifications() },
            updateBadge: { [weak notifications] in await notifications?.updateBadge() })
    }

    func updateDevice(_ change: (inout DeviceSettings) -> Void) {
        var copy = device
        change(&copy)
        guard copy != device else { return }
        device = copy
        DeviceSettingsStorage.save(copy)
    }

    // MARK: Pro groups

    /// Replaces the Pro groups (`PUT /settings`), optimistically. Groups are lower-cased,
    /// trimmed and kept once. A refusal reverts the list and throws.
    func setProGroups(_ groups: [String]) async throws(APIError) {
        guard let current = state.value else { return }
        let cleaned = Self.cleanGroups(groups)
        guard cleaned != current.proGroups else { return }
        var optimistic = current
        optimistic.proGroups = cleaned
        state = .fresh(optimistic, at: HubClock.now)
        do {
            let result = try await repository.send(
                Routes.updateSettings(SettingsUpdate(proGroups: cleaned)), label: SettingsCopy.string("settings.outbox.label.groups"))
            if case .sent(let saved) = result { state = .fresh(saved, at: HubClock.now) }
            await refreshLocal()
        } catch {
            state = .fresh(current, at: HubClock.now)
            throw error
        }
    }

    enum ConfidentialList: Sendable {
        case hosts, repos, machines

        func names(in settings: HubSettings) -> [String] {
            switch self {
            case .hosts: settings.proHosts ?? []
            case .repos: settings.proRepos ?? []
            case .machines: settings.proMachines ?? []
            }
        }

        func set(_ names: [String], in settings: inout HubSettings) {
            switch self {
            case .hosts: settings.proHosts = names
            case .repos: settings.proRepos = names
            case .machines: settings.proMachines = names
            }
        }
    }

    /// Replaces one confidential list (`PUT /settings`), optimistically; the hub keeps the
    /// others and writes each name in the form it compares. A refusal reverts and throws.
    func setConfidential(_ list: ConfidentialList, _ names: [String]) async throws(APIError) {
        guard let current = state.value else { return }
        var update = SettingsUpdate(proGroups: current.proGroups)
        switch list {
        case .hosts: update.proHosts = names
        case .repos: update.proRepos = names
        case .machines: update.proMachines = names
        }
        var optimistic = current
        list.set(names, in: &optimistic)
        state = .fresh(optimistic, at: HubClock.now)
        do {
            let result = try await repository.send(
                Routes.updateSettings(update), label: SettingsCopy.string("settings.outbox.label.confidential"))
            if case .sent(let saved) = result { state = .fresh(saved, at: HubClock.now) }
            await refreshLocal()
        } catch {
            state = .fresh(current, at: HubClock.now)
            throw error
        }
    }

    nonisolated static func cleanGroups(_ groups: [String]) -> [String] {
        var seen = Set<String>()
        return groups
            .map { $0.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() }
            .filter { !$0.isEmpty && seen.insert($0).inserted }
    }

    // MARK: Données

    var pendingCount: Int { outbox.filter { !$0.isFailed }.count }
    var failedCount: Int { outbox.filter(\.isFailed).count }

    /// "Envoyer maintenant": sends what is pending, in order.
    @discardableResult
    func flushOutbox() async -> Outbox.FlushResult {
        isFlushing = true
        defer { isFlushing = false }
        let result = await repository.stores.outbox.flush(using: repository.client, at: repository.now)
        await refreshLocal()
        return result
    }

    /// "Réessayer": the entry goes back in the queue at its place, then the queue is sent.
    func retry(_ entry: Outbox.Entry) async {
        try? await repository.stores.outbox.retry(entry.id)
        await flushOutbox()
    }

    /// "Abandonner": the write is dropped for good.
    func abandon(_ entry: Outbox.Entry) async {
        try? await repository.stores.outbox.abandon(entry.id)
        await refreshLocal()
    }

    /// "Vider le cache": every snapshot and image goes; the screens fetch them again.
    func clearCache() async {
        await repository.stores.cache.removeAll()
        overview = .empty
        await refreshLocal()
        await refreshOverview()
    }

    /// "Rafraîchir les sources": `POST /refresh` for every source, then the overview again.
    func refreshSources() async throws(APIError) {
        isRefreshingSources = true
        defer { isRefreshingSources = false }
        let response = try await repository.client.send(Routes.refresh(Source.known))
        lastRefresh = response
        await refreshOverview()
    }
}

// MARK: - Push registration

/// The server pushes by what `PUT /devices/me/push` last carried (categories, Azure DevOps titles,
/// badge). After a change in Réglages the registration is asked again, once for a burst of
/// switches: the system answers with the device token and `Notifications.didRegister(deviceToken:)`
/// sends the registration with the preferences as saved. A badge change also redraws the badge.
@MainActor
final class PushPreferencesSync {
    static let settleDelay: Duration = .milliseconds(800)

    private var register: (@MainActor () -> Void)?
    private var updateBadge: (@MainActor () async -> Void)?
    private var pending: Task<Void, Never>?
    private var badgeChanged = false

    var isConnected: Bool { register != nil }

    func connect(register: @escaping @MainActor () -> Void, updateBadge: @escaping @MainActor () async -> Void) {
        self.register = register
        self.updateBadge = updateBadge
    }

    nonisolated static func reachesServer(_ before: Preferences, _ after: Preferences) -> Bool {
        before.categories != after.categories || before.hideWorkTitles != after.hideWorkTitles || before.badge != after.badge
    }

    func preferencesChanged(from before: Preferences, to after: Preferences) {
        guard Self.reachesServer(before, after) else { return }
        if before.badge != after.badge { badgeChanged = true }
        pending?.cancel()
        pending = Task { [weak self] in
            try? await Task.sleep(for: Self.settleDelay)
            guard !Task.isCancelled, let self else { return }
            self.register?()
            if self.badgeChanged {
                self.badgeChanged = false
                await self.updateBadge?()
            }
        }
    }

    /// Waits for the registration asked last, for tests.
    func settle() async {
        await pending?.value
    }
}

// MARK: - Device-only settings

/// The settings of DESIGN §9.3 that describe this device and that `HubStore.Preferences` does
/// not hold. Each key missing from the stored copy takes its default, so a newer or older
/// build reads it as it is.
struct DeviceSettings: Codable, Hashable, Sendable {
    /// "Au lancement".
    enum LaunchScope: String, Codable, CaseIterable, Sendable {
        case all, pro, perso, lastUsed = "last_used"

        /// The space to open with, given the one used last.
        func scope(lastUsed last: Scope) -> Scope {
            switch self {
            case .all: .all
            case .pro: .pro
            case .perso: .perso
            case .lastUsed: last
            }
        }
    }

    /// "Densité des listes", Mac only.
    enum ListDensity: String, Codable, CaseIterable, Sendable {
        case compact, comfortable
    }

    var launchScope: LaunchScope = .lastUsed
    /// An `AVSpeechSynthesisVoice` identifier; `nil` is the system's French voice.
    var voiceIdentifier: String?
    /// 0.3 to 0.6 (`AVSpeechUtterance` rates); 0.5 is the system's default.
    var voiceRate: Double = DeviceSettings.defaultVoiceRate
    var soundsInSilentMode = true
    var keepScreenOn = true
    var liveActivity = true
    /// Sessions: "Afficher les automatisations" by default.
    var showAutomations = false
    /// Appareils › Position: tells the hub where this iPhone is (LocationService). Off by default.
    var shareLocation = false
    /// Appareils › Position › Suivi régulier: background updates every 100 m or so, for short
    /// trips and a lost phone (LocationService). Off by default: it costs battery.
    var regularTracking = false
    var listDensity: ListDensity = .comfortable
    /// Aujourd'hui's sections, in the order chosen on this device, one per scope (DESIGN §5).
    var todaySections = TodaySectionOrder()

    static let defaultVoiceRate = 0.5
    static let voiceRates: ClosedRange<Double> = 0.3...0.6
    /// "Préparation : 10 s", read-only: the runner's lead-in before the first step.
    static let preparationSeconds = 10

    init() {}

    enum CodingKeys: String, CodingKey {
        case launchScope = "launch_scope"
        case voiceIdentifier = "voice_identifier"
        case voiceRate = "voice_rate"
        case soundsInSilentMode = "sounds_in_silent_mode"
        case keepScreenOn = "keep_screen_on"
        case liveActivity = "live_activity"
        case showAutomations = "show_automations"
        case shareLocation = "share_location"
        case regularTracking = "regular_tracking"
        case listDensity = "list_density"
        case todaySections = "today_sections"
    }

    init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        let d = DeviceSettings()
        launchScope = (try? c.decodeIfPresent(LaunchScope.self, forKey: .launchScope)) ?? d.launchScope
        voiceIdentifier = try? c.decodeIfPresent(String.self, forKey: .voiceIdentifier)
        voiceRate = (try? c.decodeIfPresent(Double.self, forKey: .voiceRate)).flatMap { $0 }
            .map { min(max($0, Self.voiceRates.lowerBound), Self.voiceRates.upperBound) } ?? d.voiceRate
        soundsInSilentMode = (try? c.decodeIfPresent(Bool.self, forKey: .soundsInSilentMode)).flatMap { $0 } ?? d.soundsInSilentMode
        keepScreenOn = (try? c.decodeIfPresent(Bool.self, forKey: .keepScreenOn)).flatMap { $0 } ?? d.keepScreenOn
        liveActivity = (try? c.decodeIfPresent(Bool.self, forKey: .liveActivity)).flatMap { $0 } ?? d.liveActivity
        showAutomations = (try? c.decodeIfPresent(Bool.self, forKey: .showAutomations)).flatMap { $0 } ?? d.showAutomations
        shareLocation = (try? c.decodeIfPresent(Bool.self, forKey: .shareLocation)).flatMap { $0 } ?? d.shareLocation
        regularTracking = (try? c.decodeIfPresent(Bool.self, forKey: .regularTracking)).flatMap { $0 } ?? d.regularTracking
        listDensity = (try? c.decodeIfPresent(ListDensity.self, forKey: .listDensity)).flatMap { $0 } ?? d.listDensity
        todaySections = (try? c.decodeIfPresent(TodaySectionOrder.self, forKey: .todaySections)).flatMap { $0 } ?? d.todaySections
    }
}

/// Where `DeviceSettings` and the Pro lock flag are kept: the app's own defaults, or a
/// throwaway domain in mock mode, previews and tests, so a demo never changes the real device.
/// The demo a person chose (`DemoMode`) has its own domain, wiped when the demo starts and ends,
/// so a switch turned on in the demo (sharing the position) is never on for the real hub.
enum DeviceSettingsStorage {
    static let settingsKey = "lineup.device-settings"
    static let appLockKey = "lineup.app-lock"
    private static let mockSuite = "lineup.mock"
    private static let demoSuite = "lineup.demo"

    static var defaults: UserDefaults {
        if isThrowaway { return throwaway }
        return DemoMode.isOn() ? demo : .standard
    }

    /// `UserDefaults` is documented thread-safe; it is only not marked `Sendable`.
    nonisolated(unsafe) private static let throwaway: UserDefaults = {
        guard let suite = UserDefaults(suiteName: mockSuite) else { return .standard }
        suite.removePersistentDomain(forName: mockSuite)
        return suite
    }()

    nonisolated(unsafe) private static let demo: UserDefaults = UserDefaults(suiteName: demoSuite) ?? .standard

    static func resetDemo() {
        demo.removePersistentDomain(forName: demoSuite)
    }

    static let isThrowaway: Bool = {
        let info = ProcessInfo.processInfo
        if HubMode.from(arguments: info.arguments).isMock { return true }
        return info.environment["XCODE_RUNNING_FOR_PREVIEWS"] == "1" || info.environment["XCTestConfigurationFilePath"] != nil
    }()

    static func load() -> DeviceSettings {
        guard let data = defaults.data(forKey: settingsKey) else { return DeviceSettings() }
        return (try? JSONDecoder().decode(DeviceSettings.self, from: data)) ?? DeviceSettings()
    }

    static func save(_ settings: DeviceSettings) {
        guard let data = try? JSONEncoder().encode(settings) else { return }
        defaults.set(data, forKey: settingsKey)
    }
}

/// The size of a folder on disk, files only.
enum SettingsDiskUsage {
    static func bytes(in folder: URL) -> Int {
        guard let walker = FileManager.default.enumerator(
            at: folder, includingPropertiesForKeys: [.totalFileAllocatedSizeKey, .isRegularFileKey])
        else { return 0 }
        var total = 0
        for case let url as URL in walker {
            guard let values = try? url.resourceValues(forKeys: [.totalFileAllocatedSizeKey, .isRegularFileKey]),
                values.isRegularFile == true
            else { continue }
            total += values.totalFileAllocatedSize ?? 0
        }
        return total
    }
}
