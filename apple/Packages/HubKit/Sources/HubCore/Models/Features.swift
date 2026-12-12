import Foundation

/// One optional feature of the hub as `GET /features` lists it (hub-api.md §2.5): whether it
/// is on, whether the app may switch it, and what the server needs otherwise.
public struct FeatureState: Codable, Hashable, Sendable, Identifiable {
    public var name: String
    /// In the language asked (`?lang=fr`).
    public var label: String
    public var setting: String
    public var on: Bool
    /// What `.env` says, before any switch made in the app.
    public var isDefaultOn: Bool
    /// Listed by `GET /about` now.
    public var served: Bool
    public var switchable: Bool
    /// What to set up on the server when the app cannot turn it on.
    public var missing: String?
    /// Part of the change waits for the server's next start.
    public var restartNeeded: Bool
    /// Where it is turned on and off once set up; `nil` from a hub that predates it.
    public var setIn: SetIn?
    /// What it does, in one line. This one and the three below are `nil` from an older hub.
    public var summary: String?
    /// The setup's group it belongs to (`feature_groups.py`), and that group's name.
    public var group: String?
    public var groupLabel: String?
    /// Its page under docs/ (`meals.md`).
    public var doc: String?
    /// Its Configure sheet (hub-api.md §2.8); `nil` from a hub below API level 5, or for a
    /// feature with nothing to set.
    public var configure: FeatureConfigure?
    /// Why the app cannot turn it on, when it cannot (API level 5).
    public var notInApp: String?
    /// What root's supervisor adds to the server for it, when it may (§2.9, API level 6): an
    /// "Add to the server" on the row. `nil` from an older hub or where nothing may be added.
    public var serverAdd: ServerAdd?

    public var id: String { name }

    /// The app's own feature, when it knows it (`kb` is `.knowledge`).
    public var feature: HubFeature? { HubFeature(rawValue: name) }

    public init(
        name: String, label: String, setting: String = "", on: Bool, isDefaultOn: Bool = true, served: Bool,
        switchable: Bool, missing: String? = nil, restartNeeded: Bool = false, setIn: SetIn? = nil,
        summary: String? = nil, group: String? = nil, groupLabel: String? = nil, doc: String? = nil,
        configure: FeatureConfigure? = nil, notInApp: String? = nil, serverAdd: ServerAdd? = nil
    ) {
        self.configure = configure
        self.notInApp = notInApp
        self.serverAdd = serverAdd
        self.name = name
        self.label = label
        self.setting = setting
        self.on = on
        self.isDefaultOn = isDefaultOn
        self.served = served
        self.switchable = switchable
        self.missing = missing
        self.restartNeeded = restartNeeded
        self.setIn = setIn
        self.summary = summary
        self.group = group
        self.groupLabel = groupLabel
        self.doc = doc
    }

    enum CodingKeys: String, CodingKey {
        case name, label, setting, on, served, switchable, missing, group, doc, configure
        case notInApp = "not_in_app"
        case isDefaultOn = "default"
        case restartNeeded = "restart_needed"
        case setIn = "set_in"
        case summary = "description"
        case groupLabel = "group_label"
        case serverAdd = "server_add"
    }

    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        name = try container.decode(String.self, forKey: .name)
        label = try container.decode(String.self, forKey: .label)
        setting = try container.decode(String.self, forKey: .setting)
        on = try container.decode(Bool.self, forKey: .on)
        isDefaultOn = try container.decode(Bool.self, forKey: .isDefaultOn)
        served = try container.decode(Bool.self, forKey: .served)
        switchable = try container.decode(Bool.self, forKey: .switchable)
        missing = try container.decodeIfPresent(String.self, forKey: .missing)
        restartNeeded = try container.decode(Bool.self, forKey: .restartNeeded)
        setIn = try container.decodeIfPresent(SetIn.self, forKey: .setIn)
        summary = try container.decodeIfPresent(String.self, forKey: .summary)
        group = try container.decodeIfPresent(String.self, forKey: .group)
        groupLabel = try container.decodeIfPresent(String.self, forKey: .groupLabel)
        doc = try container.decodeIfPresent(String.self, forKey: .doc)
        configure = try container.decodeIfPresent(FeatureConfigure.self, forKey: .configure)
        notInApp = try container.decodeIfPresent(String.self, forKey: .notInApp)
        // Newer than level 5: a shape this app does not know leaves the row as it was.
        serverAdd = try? container.decodeIfPresent(ServerAdd.self, forKey: .serverAdd)
    }

    /// "Add to the server" on the row: a part the supervisor may add here, of a kind this app
    /// knows.
    public var canAddToServer: Bool { serverAdd?.isAskable == true }

    public enum SetIn: String, LenientEnum {
        /// The list of Réglages › Fonctionnalités, when `switchable`.
        case app
        /// Each device's notification settings (push).
        case device
        /// Only the server's settings.
        case server
        case unknown

        public static let unknownValue = SetIn.unknown
    }

    /// One state the user reads at a glance (hub-api.md §2.5): something `missing` is still to
    /// connect, push is set on each device, anything else is on or off. A hub may serve a
    /// feature without letting the app switch it: that is never "to set up".
    public enum Kind: Sendable, Hashable {
        case on, off, toConnect, onEachDevice
    }

    public var kind: Kind {
        if let missing, !missing.isEmpty { return .toConnect }
        if (setIn ?? (name == "push" ? .device : .app)) == .device { return .onEachDevice }
        return on ? .on : .off
    }

    /// A Configure action on the row: the hub describes a sheet the app may fill here.
    public var hasConfigure: Bool {
        configure?.available == true && kind != .onEachDevice
    }

    /// Off and not set up yet: its switch opens the sheet, saved it turns the feature on.
    public var needsSetup: Bool {
        hasConfigure && configure?.configured == false && !on
    }

    /// A switch only where the app may change it, or set it up first.
    public var hasSwitch: Bool {
        (switchable && (kind == .on || kind == .off)) || hasConfigure
    }

    /// The line under the name when something is missing: what the sheet asks for, why the app
    /// cannot turn it on, or what to do on the server.
    public var neededLine: String? {
        if hasConfigure, configure?.configured == false, let what = configure?.what, !what.isEmpty { return what }
        if let notInApp, !notInApp.isEmpty { return notInApp }
        return missing
    }

    /// Set only in the server's settings: said under its state.
    public var setOnServerOnly: Bool {
        !hasSwitch && setIn == .server && (kind == .on || kind == .off)
    }

    /// What waits for the server's next start, if anything.
    public var pendingRestart: PendingRestart? {
        guard restartNeeded else { return nil }
        if !on { return .stillUsedUntilRestart }
        return served ? .assistantAfterRestart : .showsAfterRestart
    }

    public enum PendingRestart: Sendable, Hashable {
        /// Turned on: it shows once the server starts again.
        case showsAfterRestart
        /// On in the app now; the assistant's own part comes with the next start.
        case assistantAfterRestart
        /// Hidden now; the assistant keeps using it until the next start.
        case stillUsedUntilRestart
    }
}

public struct FeatureList: Codable, Hashable, Sendable {
    public var features: [FeatureState]
    /// Whether a change waits for the server's next start, and whether the app may restart it
    /// (API level 5); `nil` from an older hub.
    public var restart: FeatureRestart?

    public init(features: [FeatureState], restart: FeatureRestart? = nil) {
        self.features = features
        self.restart = restart
    }

    /// The setup's groups, in its order (`src/lineup_agent/feature_groups.py`).
    public static let groupOrder = [
        "learns", "talk", "mail_calendar", "files", "home_car", "health_outdoors", "places", "work_code", "money",
        "web_browser",
    ]

    public struct Group: Hashable, Sendable, Identifiable {
        public var key: String
        /// `nil` when the hub names no group for any feature: one list, no heading.
        public var label: String?
        public var features: [FeatureState]
        public var id: String { key }
    }

    /// The features by group, in the setup's order; in a group, the ones still to connect last.
    /// A feature with no group (an older hub, a feature newer than this app) goes under `other`.
    public func grouped(other: String) -> [Group] {
        var groups: [Group] = []
        for feature in features {
            let key = feature.group ?? ""
            if let at = groups.firstIndex(where: { $0.key == key }) {
                groups[at].features.append(feature)
            } else {
                groups.append(Group(key: key, label: feature.groupLabel, features: [feature]))
            }
        }
        func rank(_ key: String) -> Int {
            if key.isEmpty { return Self.groupOrder.count + 1 }
            return Self.groupOrder.firstIndex(of: key) ?? Self.groupOrder.count
        }
        groups = groups.enumerated().sorted { (rank($0.element.key), $0.offset) < (rank($1.element.key), $1.offset) }.map(\.element)
        for index in groups.indices {
            let ordered = groups[index].features.enumerated().sorted {
                ($0.element.kind == .toConnect ? 1 : 0, $0.offset) < ($1.element.kind == .toConnect ? 1 : 0, $1.offset)
            }
            groups[index].features = ordered.map(\.element)
            if groups[index].key.isEmpty { groups[index].label = groups.count > 1 ? other : nil }
        }
        return groups
    }
}

extension FeatureList.Group {
    /// How many features it holds and how many of them are on, for its folded heading.
    public var counts: (total: Int, on: Int) {
        (features.count, features.filter { $0.kind == .on }.count)
    }
}

/// The search of Réglages › Fonctionnalités: every word typed must be in the feature's name, its
/// line, what it still needs or its group, as the hub wrote them (the user's language), with
/// case and accents ignored (« reves » finds « Rêves de la nuit »).
public enum FeatureSearch {
    public static func fold(_ text: String) -> String {
        text.folding(options: [.caseInsensitive, .diacriticInsensitive, .widthInsensitive], locale: nil)
    }

    public static func words(_ query: String) -> [String] {
        fold(query).split(whereSeparator: \.isWhitespace).map(String.init)
    }

    public static func matches(_ feature: FeatureState, _ query: String) -> Bool {
        let words = words(query)
        guard !words.isEmpty else { return true }
        let haystack = fold(
            [feature.label, feature.name.replacingOccurrences(of: "_", with: " "), feature.summary, feature.missing,
             feature.groupLabel, feature.configure?.what]
                .compactMap { $0 }
                .joined(separator: " "))
        return words.allSatisfy { haystack.contains($0) }
    }

    /// The groups holding a match, each with its matches only; all of them for an empty search.
    public static func filter(_ groups: [FeatureList.Group], _ query: String) -> [FeatureList.Group] {
        guard !words(query).isEmpty else { return groups }
        return groups.compactMap { group in
            var kept = group
            kept.features = group.features.filter { matches($0, query) }
            return kept.features.isEmpty ? nil : kept
        }
    }

    /// What is still to connect, kept by the same search over its name and its group.
    public static func filter(_ items: [ToConnect], _ query: String) -> [ToConnect] {
        let words = words(query)
        guard !words.isEmpty else { return items }
        return items.filter { item in
            let haystack = fold("\(item.label) \(item.groupLabel)")
            return words.allSatisfy { haystack.contains($0) }
        }
    }
}

/// The groups this device keeps open in Réglages › Fonctionnalités, as one stored string (the
/// group keys, comma-separated); all start folded.
public struct OpenFeatureGroups: Hashable, Sendable {
    public private(set) var keys: [String]

    public init(stored: String) {
        keys = stored.split(separator: ",").map(String.init).filter { !$0.isEmpty }
    }

    public var stored: String { keys.joined(separator: ",") }

    public func contains(_ key: String) -> Bool { keys.contains(key) }

    public mutating func toggle(_ key: String) {
        if let at = keys.firstIndex(of: key) { keys.remove(at: at) } else { keys.append(key) }
    }
}

/// The published page of a doc (`meals.md` → https://lineup-agent.tech/docs/meals/).
public enum FeatureDocs {
    public static func url(_ doc: String?) -> URL? {
        guard let doc, !doc.isEmpty else { return nil }
        var name = doc.split(separator: "#", maxSplits: 1).first.map(String.init) ?? doc
        if name.hasSuffix(".md") { name.removeLast(3) }
        guard !name.isEmpty, name.allSatisfy({ $0.isASCII && ($0.isLowercase || $0.isNumber || $0 == "-") }) else { return nil }
        return URL(string: "https://lineup-agent.tech/docs/\(name)/")
    }
}

/// One thing chosen at setup that still needs an account, a key or a login (§2.6).
public struct ToConnect: Codable, Hashable, Sendable, Identifiable {
    public var key: String
    public var label: String
    public var group: String
    public var groupLabel: String
    public var wizard: String?
    public var doc: String

    public var id: String { key }

    public init(key: String, label: String, group: String, groupLabel: String, wizard: String? = nil, doc: String) {
        self.key = key
        self.label = label
        self.group = group
        self.groupLabel = groupLabel
        self.wizard = wizard
        self.doc = doc
    }

    enum CodingKeys: String, CodingKey {
        case key, label, group, wizard, doc
        case groupLabel = "group_label"
    }
}

public struct ToConnectList: Codable, Hashable, Sendable {
    public var count: Int
    public var items: [ToConnect]

    public init(items: [ToConnect]) {
        self.count = items.count
        self.items = items
    }
}

public struct FeatureAnswer: Codable, Hashable, Sendable {
    public var feature: FeatureState

    public init(feature: FeatureState) {
        self.feature = feature
    }
}

public struct FeatureSwitch: Codable, Hashable, Sendable {
    public var on: Bool

    public init(on: Bool) {
        self.on = on
    }
}

extension HubFeature {
    /// The feature an item of the overview belongs to; `nil` for a kind every hub has.
    public init?(attention item: AttentionItem) {
        switch item.kind {
        case .pr, .review, .build, .issue: self = .dev
        case .reminder: self = .reminders
        case .handoff: self = .handoffs
        case .task: self = .tasks
        case .unknown:
            guard item.reason == .estimated else { return nil }
            self = .meals
        }
    }

    /// The feature a `hub://<kind>` link opens (`meals`, `workout`, `note`); `nil` for the
    /// app's own screens (today, timers, pairing).
    public init?(linkKind kind: String) {
        switch kind {
        case "meals": self = .meals
        case "workout", "guide", "log": self = .guides
        case "pr", "review", "run", "issue": self = .dev
        case "deployment": self = .devDeployments
        case "reminder": self = .reminders
        case "handoff": self = .handoffs
        case "session": self = .sessions
        case "note": self = .knowledge
        default: return nil
        }
    }
}

extension Overview {
    /// The overview without what belongs to a feature turned off on the hub, so no section,
    /// card or row of Aujourd'hui leads to a screen that is not there.
    public func offered(_ offers: (HubFeature) -> Bool) -> Overview {
        func kept(_ items: [AttentionItem]) -> [AttentionItem] {
            items.filter { item in HubFeature(attention: item).map(offers) ?? true }
        }
        var copy = self
        copy.attention = kept(attention)
        let removed = attention.filter { item in !copy.attention.contains(item) }
        copy.counts.attention = max(0, counts.attention - removed.count)
        copy.counts.proAttention = max(0, counts.proAttention - removed.filter { $0.space == .pro }.count)
        copy.counts.persoAttention = max(0, counts.persoAttention - removed.filter { $0.space == .perso }.count)
        copy.running = kept(running)
        copy.news = kept(news)
        copy.sinceYesterday = kept(sinceYesterday)
        copy.ready = kept(ready)
        if !offers(.reminders) { copy.today.remindersLater = [] }
        if !offers(.tasks) { copy.today.tasks = [] }
        if !offers(.meals) { copy.today.meals = nil }
        if !offers(.guides) {
            copy.today.lastWorkout = nil
            copy.today.workoutSchedule = nil
        }
        if !offers(.sessions) { copy.recentSessions = [] }
        return copy
    }
}
